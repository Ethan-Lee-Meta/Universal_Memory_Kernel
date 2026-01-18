"""
Replay router (Strictly aligned with OpenAPI v2) - DB-backed metadata
"""
import json
import hashlib
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    CreateReplaySnapshotRequest, CreateReplaySnapshotEnvelope, CreateReplaySnapshotData,
    ReplaySnapshot, GetReplaySnapshotEnvelope
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now, iso_to_int
from ..services.files import atomic_write_json
from pathlib import Path
from ..core.response import error_envelope
from ..core.response import success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.run_service import record_run
from ..db.conn import connect

router = APIRouter(prefix="/v2", tags=["Replay"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

def _error(rid: str, code: str, message: str, status_code: int, details: dict = {}) -> JSONResponse:
    return error_envelope(
        rid,
        code,
        message,
        status_code=status_code,
        details=details,
        retryable=status_code >= 500,
    )

def _get_replay_dir(s) -> Path:
    p = s.umk_root / "replay_store"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _snapshot_from_row(row) -> ReplaySnapshot:
    manifest = {}
    try:
        manifest = json.loads(row["manifest_json"] or "{}")
    except Exception:
        manifest = {}
    basis = manifest.get("basis") or {}
    outputs = manifest.get("outputs") or {}
    digest = manifest.get("digest") or ""
    resolved_run_id = manifest.get("resolved_run_id")
    return ReplaySnapshot(
        snapshot_id=row["snapshot_id"],
        project_id=row["project_id"],
        workspace_id=row["workspace_id"],
        basis=basis,
        resolved_run_id=resolved_run_id,
        outputs=outputs,
        digest=digest,
        created_at=iso_to_int(row["created_at"]),
    )

@router.post("/replay", response_model=CreateReplaySnapshotEnvelope)
def create_snapshot(request: Request, body: CreateReplaySnapshotRequest):
    """Create a replay snapshot"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    s = load_settings()
    store = _get_replay_dir(s)
    
    snapshot_id = f"sn_{ulid()}"
    run_id = f"run_{ulid()}"
    now = iso_utc_now()
    
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createReplaySnapshot",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        # Create simple snapshot record
        basis_type_raw = body.basis.type.value if hasattr(body.basis.type, "value") else str(body.basis.type)
        resolved_run_id = body.basis.value if basis_type_raw == "run_id" else None
        snapshot = ReplaySnapshot(
            snapshot_id=snapshot_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            basis=body.basis.model_dump(),
            resolved_run_id=resolved_run_id,
            outputs={"snapshot_ref": f"replay_store/{snapshot_id}"},
            digest=f"sha256:{hashlib.sha256(snapshot_id.encode()).hexdigest()}",
            created_at=iso_to_int(now)
        )
        basis_type = "run" if basis_type_raw == "run_id" else "timestamp"
        manifest_json = json.dumps(
            {
                "basis": body.basis.model_dump(),
                "include": body.include.model_dump(),
                "outputs": snapshot.outputs,
                "digest": snapshot.digest,
                "resolved_run_id": snapshot.resolved_run_id,
            },
            ensure_ascii=False,
        )
        con.execute(
            """
            INSERT INTO replay_snapshot(
                snapshot_id, project_id, workspace_id, basis_type, basis_ref,
                manifest_json, created_at, created_run_id
            ) VALUES(?,?,?,?,?,?,?,?);
            """,
            (
                snapshot_id,
                body.project_id,
                body.workspace_id,
                basis_type,
                body.basis.value,
                manifest_json,
                now,
                run_id,
            ),
        )

        meta_path = store / f"{snapshot_id}.json"
        atomic_write_json(meta_path, snapshot.model_dump())

        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="replay_snapshot",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=body.model_dump(),
            output_payload={"snapshot_id": snapshot_id},
        )
        con.commit()

        payload = success_envelope(
            rid,
            CreateReplaySnapshotData(run_id=run_id, snapshot=snapshot).model_dump(),
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createReplaySnapshot",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()

@router.get("/replay/{snapshot_id}", response_model=GetReplaySnapshotEnvelope)
def get_snapshot(snapshot_id: str, request: Request):
    """Get snapshot"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        row = con.execute(
            "SELECT * FROM replay_snapshot WHERE snapshot_id=?",
            (snapshot_id,),
        ).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Snapshot not found", 404)
        snapshot = _snapshot_from_row(row)
        return GetReplaySnapshotEnvelope(request_id=rid, data=snapshot)
    except Exception as e:
        return _error(rid, "UMK_ERR_INTERNAL", str(e), 500)
    finally:
        con.close()
