"""
Cache router (Strictly aligned with OpenAPI v2) - DB-backed metadata
"""
import json
import hashlib
import datetime as dt
import sqlite3
from typing import List, Optional
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    CreateCacheArtifactRequest, CreateCacheArtifactEnvelope, CreateCacheArtifactData,
    ListCacheArtifactsEnvelope, ListCacheArtifactsData, CacheArtifact, Page,
    GetCacheArtifactEnvelope, DeleteCacheArtifactEnvelope, DeleteCacheArtifactData,
    CacheStatus, CacheType, CacheStorageBackend
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now, iso_to_int
from ..services.files import atomic_write_json
from pathlib import Path
from ..core.response import error_envelope
from ..db.conn import connect
from ..core.response import success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.run_service import record_run

router = APIRouter(prefix="/v2", tags=["Cache"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

def _parse_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(int(cursor), 0)
    except ValueError:
        return 0

def _error(rid: str, code: str, message: str, status_code: int, details: dict = {}) -> JSONResponse:
    return error_envelope(
        rid,
        code,
        message,
        status_code=status_code,
        details=details,
        retryable=status_code >= 500,
    )

def _get_cache_dir(s) -> Path:
    p = s.umk_root / "cache_store"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _cache_key(basis) -> str:
    return f"{basis.kind}:{basis.value}"


def _iso_after_seconds(seconds: int) -> str:
    now = dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc)
    future = now + dt.timedelta(seconds=int(seconds))
    return future.isoformat().replace("+00:00", "Z")


def _artifact_from_row(row) -> Optional[CacheArtifact]:
    if not row:
        return None
    payload = {}
    try:
        payload = json.loads(row["payload_json"] or "{}")
    except Exception:
        payload = {}
    if payload:
        if payload.get("status") != row["status"]:
            payload["status"] = row["status"]
        try:
            return CacheArtifact(**payload)
        except Exception:
            pass
    # Fallback: minimal reconstruction
    return None

@router.post("/cache_artifacts", response_model=CreateCacheArtifactEnvelope)
def create_cache_artifact(request: Request, body: CreateCacheArtifactRequest):
    """Create a cache artifact (Register)"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    s = load_settings()
    store = _get_cache_dir(s)

    # Idempotency check
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createCacheArtifact",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp
        cache_key = _cache_key(body.basis)
        kind = body.cache_type.value if hasattr(body.cache_type, "value") else str(body.cache_type)

        # Compute simple digest of the basis
        basis_str = json.dumps(body.basis.model_dump(), sort_keys=True, separators=(",", ":"))
        inputs_digest = f"sha256:{hashlib.sha256(basis_str.encode()).hexdigest()}"

        existing = con.execute(
            """
            SELECT artifact_id, status, payload_json
            FROM cache_artifact
            WHERE project_id=? AND workspace_id=? AND kind=? AND cache_key=? AND digest=?
            """,
            (body.project_id, body.workspace_id, kind, cache_key, inputs_digest),
        ).fetchone()
        if existing:
            artifact = _artifact_from_row(existing)
            if not artifact:
                return _error(rid, "UMK_ERR_INTERNAL", "Cache artifact decode failed", 500)
            payload = success_envelope(
                rid,
                CreateCacheArtifactData(
                    run_id=artifact.created_run_id,
                    artifact=artifact,
                ).model_dump(),
            )
            store_idempotency(
                con,
                project_id=body.project_id,
                workspace_id=body.workspace_id,
                operation_id="createCacheArtifact",
                idempotency_key=idem_key,
                request_hash=request_hash,
                status_code=200,
                response_payload=payload,
            )
            con.commit()
            return JSONResponse(content=payload)

        artifact_id = f"cache_{ulid()}"
        run_id = f"run_{ulid()}"
        now = iso_utc_now()
        expires_at = _iso_after_seconds(body.ttl_seconds) if body.ttl_seconds else None

        artifact = CacheArtifact(
            artifact_id=artifact_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            model_id=body.model_id,
            cache_type=body.cache_type,
            status=CacheStatus.active,
            inputs_digest=inputs_digest,
            policy_digest="sha256:default",
            created_run_id=run_id,
            created_at=iso_to_int(now),
            storage_backend=CacheStorageBackend.file,
            storage_ref=f"cache_store/{artifact_id}",
            size_bytes=1024,
            ttl_seconds=body.ttl_seconds,
        )

        payload_json = json.dumps(artifact.model_dump(), ensure_ascii=False)
        try:
            con.execute(
                """
                INSERT INTO cache_artifact(
                    artifact_id, project_id, workspace_id, kind, cache_key, digest,
                    status, payload_json, payload_relpath, created_at, expires_at
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?);
                """,
                (
                    artifact_id,
                    body.project_id,
                    body.workspace_id,
                    kind,
                    cache_key,
                    inputs_digest,
                    artifact.status.value,
                    payload_json,
                    artifact.storage_ref,
                    now,
                    expires_at,
                ),
            )
        except sqlite3.IntegrityError:
            existing = con.execute(
                """
                SELECT artifact_id, status, payload_json
                FROM cache_artifact
                WHERE project_id=? AND workspace_id=? AND kind=? AND cache_key=? AND digest=?
                """,
                (body.project_id, body.workspace_id, kind, cache_key, inputs_digest),
            ).fetchone()
            artifact = _artifact_from_row(existing)
            if not artifact:
                return _error(rid, "UMK_ERR_INTERNAL", "Cache artifact decode failed", 500)
            payload = success_envelope(
                rid,
                CreateCacheArtifactData(
                    run_id=artifact.created_run_id,
                    artifact=artifact,
                ).model_dump(),
            )
            store_idempotency(
                con,
                project_id=body.project_id,
                workspace_id=body.workspace_id,
                operation_id="createCacheArtifact",
                idempotency_key=idem_key,
                request_hash=request_hash,
                status_code=200,
                response_payload=payload,
            )
            con.commit()
            return JSONResponse(content=payload)

        meta_path = store / f"{artifact_id}.json"
        atomic_write_json(meta_path, artifact.model_dump())

        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="cache_create",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=body.model_dump(),
            output_payload={"artifact_id": artifact_id},
        )
        con.commit()

        payload = success_envelope(
            rid,
            CreateCacheArtifactData(
                run_id=run_id,
                artifact=artifact,
            ).model_dump(),
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createCacheArtifact",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()

@router.get("/cache_artifacts", response_model=ListCacheArtifactsEnvelope)
def list_cache_artifacts(
    request: Request,
    project_id: str,
    workspace_id: str,
    limit: int = 50,
    cursor: str = None,
    sort: str = "created_at:desc",
):
    """List cache artifacts"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        order_field = "created_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("created_at", "artifact_id"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"
        offset = _parse_cursor(cursor)
        rows = con.execute(
            f"SELECT artifact_id, status, payload_json, created_at FROM cache_artifact "
            f"WHERE project_id=? AND workspace_id=? "
            f"ORDER BY {order_field} {order_dir} LIMIT ? OFFSET ?",
            (project_id, workspace_id, limit + 1, offset),
        ).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        items: List[CacheArtifact] = []
        for row in rows:
            artifact = _artifact_from_row(row)
            if artifact:
                items.append(artifact)
        next_cursor = str(offset + limit) if has_more else None
        return ListCacheArtifactsEnvelope(
            request_id=rid,
            data=ListCacheArtifactsData(
                items=items,
                page=Page(
                    limit=limit,
                    cursor=cursor,
                    next_cursor=next_cursor,
                    has_more=has_more,
                ),
            ),
        )
    finally:
        con.close()


@router.get("/cache_artifacts/{artifact_id}", response_model=GetCacheArtifactEnvelope)
def get_cache_artifact(artifact_id: str, request: Request):
    """Get a cache artifact"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        row = con.execute(
            "SELECT artifact_id, status, payload_json FROM cache_artifact WHERE artifact_id=?",
            (artifact_id,),
        ).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Cache artifact not found", 404)
        artifact = _artifact_from_row(row)
        if not artifact:
            return _error(rid, "UMK_ERR_INTERNAL", "Cache artifact decode failed", 500)
        return GetCacheArtifactEnvelope(request_id=rid, data=artifact)
    finally:
        con.close()

@router.delete("/cache_artifacts/{artifact_id}", response_model=DeleteCacheArtifactEnvelope)
def delete_cache_artifact(artifact_id: str, request: Request):
    """Delete (invalidate) cache artifact"""
    rid = _request_id(request)
    s = load_settings()
    store = _get_cache_dir(s)

    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        row = con.execute(
            "SELECT payload_json FROM cache_artifact WHERE artifact_id=?",
            (artifact_id,),
        ).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Cache artifact not found", 404)
        try:
            payload = json.loads(row["payload_json"] or "{}")
        except Exception:
            payload = {}
        payload["status"] = CacheStatus.deleted.value
        con.execute(
            "UPDATE cache_artifact SET status=?, payload_json=? WHERE artifact_id=?",
            (CacheStatus.deleted.value, json.dumps(payload, ensure_ascii=False), artifact_id),
        )
        con.commit()
        meta_path = store / f"{artifact_id}.json"
        if meta_path.exists():
            atomic_write_json(meta_path, payload)
        return DeleteCacheArtifactEnvelope(
            request_id=rid,
            data=DeleteCacheArtifactData(
                artifact_id=artifact_id,
                status=CacheStatus.deleted,
            ),
        )
    finally:
        con.close()
