"""
Policies router (Strictly aligned with OpenAPI v2)
"""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    UpsertPolicyRequest, UpsertPolicyEnvelope, UpsertPolicyData,
    ListPoliciesEnvelope, ListPoliciesData, Policy, Page, GetPolicyEnvelope
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now
from ..db.conn import connect
from ..core.response import error_envelope, success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.policy_store import resolve_policy_scope, derive_policy_type, derive_policy_name
import json
import hashlib
from ..services.files import atomic_write_json

router = APIRouter(prefix="/v1", tags=["Policies"])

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

@router.post("/policies", response_model=UpsertPolicyEnvelope)
def upsert_policy(request: Request, body: UpsertPolicyRequest):
    """Create or update a policy"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    scope_project_id, scope_workspace_id = resolve_policy_scope(None, None)
    
    # Compute digest
    policy_bytes = json.dumps(body.content, sort_keys=True, separators=(",", ":")).encode("utf-8")
    policy_digest = f"sha256:{hashlib.sha256(policy_bytes).hexdigest()}"
    policy_type = derive_policy_type(body.content)
    policy_name = derive_policy_name(body.policy_id, body.content)
    now = iso_utc_now()
    
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=scope_project_id,
            workspace_id=scope_workspace_id,
            operation_id="upsertPolicy",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        con.execute(
            "UPDATE policy SET is_active=0, updated_at=? WHERE project_id=? AND workspace_id=? AND type=? AND is_active=1;",
            (now, scope_project_id, scope_workspace_id, policy_type),
        )
        con.execute(
            """INSERT INTO policy(
                   policy_id, project_id, workspace_id, name, type, version,
                   policy_json, policy_digest, is_active, created_at, updated_at
               ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(policy_id) DO UPDATE SET
               project_id=excluded.project_id,
               workspace_id=excluded.workspace_id,
               name=excluded.name,
               type=excluded.type,
               version=excluded.version,
               policy_json=excluded.policy_json,
               policy_digest=excluded.policy_digest,
               is_active=excluded.is_active,
               updated_at=excluded.updated_at;""",
            (
                body.policy_id,
                scope_project_id,
                scope_workspace_id,
                policy_name,
                policy_type,
                body.version,
                json.dumps(body.content, ensure_ascii=False),
                policy_digest,
                1,
                now,
                now,
            ),
        )
        policy_dir = s.umk_root / "policies"
        policy_dir.mkdir(parents=True, exist_ok=True)
        policy_path = policy_dir / f"{body.policy_id}.json"
        atomic_write_json(
            policy_path,
            {
                "policy_id": body.policy_id,
                "project_id": scope_project_id,
                "workspace_id": scope_workspace_id,
                "name": policy_name,
                "type": policy_type,
                "version": body.version,
                "policy_digest": policy_digest,
                "content": body.content,
            },
        )
        con.commit()
    finally:
        con.close()
        
    payload = success_envelope(
        rid,
        UpsertPolicyData(
            policy_id=body.policy_id,
            policy_digest=policy_digest,
        ).model_dump(),
    )
    con = connect(db_path)
    try:
        store_idempotency(
            con,
            project_id=scope_project_id,
            workspace_id=scope_workspace_id,
            operation_id="upsertPolicy",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
    finally:
        con.close()
    return JSONResponse(content=payload)

@router.get("/policies", response_model=ListPoliciesEnvelope)
def list_policies(request: Request, limit: int = 50, cursor: str = None, sort: str = "updated_at:desc"):
    """List policies"""
    rid = _request_id(request)
    scope_project_id, scope_workspace_id = resolve_policy_scope(None, None)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        order_field = "updated_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("policy_id", "created_at", "updated_at"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"
        offset = _parse_cursor(cursor)
        rows = con.execute(
            f"SELECT policy_id, version, policy_digest, policy_json FROM policy "
            f"WHERE project_id=? AND workspace_id=? "
            f"ORDER BY {order_field} {order_dir} LIMIT ? OFFSET ?",
            (scope_project_id, scope_workspace_id, limit + 1, offset),
        ).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        
        items = []
        for r in rows:
            items.append(Policy(
                policy_id=r["policy_id"],
                version=r["version"],
                policy_digest=r["policy_digest"],
                content=json.loads(r["policy_json"])
            ))
            
        next_cursor = str(offset + limit) if has_more else None
        return ListPoliciesEnvelope(
            request_id=rid,
            data=ListPoliciesData(
                items=items,
                page=Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more)
            )
        )
    finally:
        con.close()

@router.get("/policies/{policy_id}", response_model=GetPolicyEnvelope)
def get_policy(policy_id: str, request: Request):
    """Get policy"""
    rid = _request_id(request)
    scope_project_id, scope_workspace_id = resolve_policy_scope(None, None)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        row = con.execute(
            "SELECT policy_id, version, policy_digest, policy_json FROM policy WHERE policy_id=? AND project_id=? AND workspace_id=?",
            (policy_id, scope_project_id, scope_workspace_id)
        ).fetchone()
        
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Policy not found", 404)
            
        return GetPolicyEnvelope(
            request_id=rid,
            data=Policy(
                policy_id=row["policy_id"],
                version=row["version"],
                policy_digest=row["policy_digest"],
                content=json.loads(row["policy_json"])
            )
        )
    finally:
        con.close()
