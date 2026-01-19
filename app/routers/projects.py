"""
Projects router (Strictly aligned with OpenAPI v2)
"""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    CreateProjectRequest, CreateProjectEnvelope, CreateProjectData,
    CreateWorkspaceRequest, CreateWorkspaceEnvelope, CreateWorkspaceData,
    ListProjectsEnvelope, ListProjectsData, Project, Page
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now, iso_to_int
from ..db.conn import connect
from ..core.response import error_envelope, success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.policy_store import DEFAULT_PROJECT_ID, DEFAULT_WORKSPACE_ID, ensure_policy_row

router = APIRouter(prefix="/v1", tags=["Projects"])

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


def _insert_default_capabilities(con, project_id: str, workspace_id: str, settings) -> None:
    now = iso_utc_now()
    caps = [
        ("lex_enabled", 1),
        ("vector_enabled", 1 if settings.vector_enabled else 0),
        ("graph_enabled", 1 if settings.graph_enabled else 0),
        ("temporal_enabled", 1 if settings.temporal_enabled else 0),
        ("deep_retrieve_enabled", 1 if settings.deep_retrieve_enabled else 0),
        ("cache_enabled", 1 if settings.cache_enabled else 0),
        ("replay_enabled", 1 if settings.replay_enabled else 0),
        ("metrics_enabled", 1 if settings.metrics_enabled else 0),
        ("activation_cache_enabled", 1 if settings.activation_cache_enabled else 0),
        ("scheduler_enabled", 0),
    ]
    con.executemany(
        "INSERT OR REPLACE INTO capability_state(project_id, workspace_id, key, value, updated_at) VALUES(?,?,?,?,?);",
        [(project_id, workspace_id, key, value, now) for key, value in caps],
    )

@router.post("/projects", response_model=CreateProjectEnvelope)
def create_project(request: Request, body: CreateProjectRequest):
    """Create a new project."""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    
    project_id = f"proj_{ulid()}"
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id="global",
            workspace_id="global",
            operation_id="createProject",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        now = iso_utc_now()
        # Ensure default_policy_id is handled (maybe verified blindly for now)
        con.execute(
            "INSERT INTO project(project_id, name, domain, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?);",
            (project_id, body.name, body.domain.value, body.default_policy_id, now, now),
        )
        ensure_policy_row(
            con,
            body.default_policy_id,
            DEFAULT_PROJECT_ID,
            DEFAULT_WORKSPACE_ID,
        )
        con.commit()
    except Exception as e:
        return _error(rid, "UMK_ERR_INTERNAL", str(e), 500)
    finally:
        con.close()
    
    # Create canonical root for project
    (s.umk_root / "canonical" / "projects" / project_id).mkdir(parents=True, exist_ok=True)
    
    payload = success_envelope(
        rid,
        CreateProjectData(
            project_id=project_id,
            created_at=iso_to_int(now),
        ).model_dump(),
    )
    con = connect(db_path)
    try:
        store_idempotency(
            con,
            project_id="global",
            workspace_id="global",
            operation_id="createProject",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
    finally:
        con.close()
    return JSONResponse(content=payload)

@router.get("/projects", response_model=ListProjectsEnvelope)
def list_projects(request: Request, limit: int = 50, cursor: str = None, sort: str = "created_at:desc"):
    """List projects"""
    rid = _request_id(request)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        order_field = "created_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("created_at", "name"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"
        offset = _parse_cursor(cursor)
        rows = con.execute(
            f"SELECT project_id, name, domain, default_policy_id, created_at FROM project "
            f"WHERE project_id != ? "
            f"ORDER BY {order_field} {order_dir} LIMIT ? OFFSET ?",
            (DEFAULT_PROJECT_ID, limit + 1, offset),
        ).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        
        items = []
        for r in rows:
            items.append(Project(
                project_id=r["project_id"],
                name=r["name"],
                domain=r["domain"],
                default_policy_id=r["default_policy_id"] or "",
                created_at=iso_to_int(r["created_at"])
            ))
            
        next_cursor = str(offset + limit) if has_more else None
        return ListProjectsEnvelope(
            request_id=rid,
            data=ListProjectsData(
                items=items,
                page=Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more)
            )
        )
    finally:
        con.close()

@router.post("/projects/{project_id}/workspaces", response_model=CreateWorkspaceEnvelope)
def create_workspace(project_id: str, request: Request, body: CreateWorkspaceRequest):
    """Create a workspace within a project"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    
    workspace_id = f"ws_{ulid()}"
    s = load_settings()
    
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=project_id,
            workspace_id="global",
            operation_id="createWorkspace",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        # Check project existence
        project_row = con.execute(
            "SELECT domain FROM project WHERE project_id=?",
            (project_id,)
        ).fetchone()
        if not project_row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Project not found", 404)
        
        now = iso_utc_now()
        domain = project_row["domain"] or "general"
        kind = domain if domain in ["coding", "novel"] else "generic"
        con.execute(
            "INSERT INTO workspace(workspace_id, project_id, name, kind, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?);",
            (workspace_id, project_id, body.name, kind, body.default_policy_id, now, now)
        )
        _insert_default_capabilities(con, project_id, workspace_id, s)
        con.commit()
    except Exception as e:
        return _error(rid, "UMK_ERR_INTERNAL", str(e), 500)
    finally:
        con.close()

    # Create canonical shell
    ws_dir = s.umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id / "state"
    ws_dir.mkdir(parents=True, exist_ok=True)
    
    # Init empty state
    (ws_dir / "current_state.json").write_text("{}")
    
    payload = success_envelope(
        rid,
        CreateWorkspaceData(workspace_id=workspace_id).model_dump(),
    )
    con = connect(db_path)
    try:
        store_idempotency(
            con,
            project_id=project_id,
            workspace_id="global",
            operation_id="createWorkspace",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
    finally:
        con.close()
    return JSONResponse(content=payload)

