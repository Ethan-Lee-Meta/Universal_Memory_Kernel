"""
ChangeSets router (Strictly aligned with OpenAPI v2 + Contract Addendum)
"""
import json
import os
from pathlib import Path
from typing import Any, Dict, List

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    CreateDraftChangeSetRequest, CreateDraftChangeSetEnvelope, CreateDraftChangeSetData,
    ListChangeSetsEnvelope, ApplyChangeSetEnvelope, UndoLastChangeSetEnvelope,
    ChangeSetStatus, Page
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope, success_envelope
from ..core.timeutil import iso_utc_now
from ..db.conn import connect
from ..dependencies import get_idempotency_key
from ..services.changeset_service import compute_state_digest, validate_diff, apply_file_ops, undo_file_ops
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.lock_service import acquire_workspace_lock, release_workspace_lock
from ..services.run_service import record_run

# --- DEBUG LOGGER ---
import logging
debug_logger = logging.getLogger("umk.debug.changesets")
debug_logger.setLevel(logging.INFO)
debug_log_path = os.environ.get("UMK_CHANGESET_DEBUG_LOG", "logs/umk_debug_changesets.log")
Path(debug_log_path).parent.mkdir(parents=True, exist_ok=True)
debug_handler = logging.FileHandler(debug_log_path, encoding="utf-8")
debug_logger.addHandler(debug_handler)
# --------------------

router = APIRouter(prefix="/v1", tags=["ChangeSets"])


def _error(rid: str, code: str, message: str, status_code: int, details: dict = {}) -> JSONResponse:
    return error_envelope(
        rid,
        code,
        message,
        status_code=status_code,
        details=details,
        retryable=status_code >= 500,
    )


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


@router.get("/changesets", response_model=ListChangeSetsEnvelope)
def list_changesets(
    request: Request,
    project_id: str,
    workspace_id: str,
    status: str = None,
    limit: int = 50,
    cursor: str = None,
    sort: str = "created_at:desc",
):
    """List changesets"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        order_field = "created_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("created_at", "applied_at", "status"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"

        params = [project_id, workspace_id]
        where = "project_id=? AND workspace_id=?"
        if status:
            where += " AND status=?"
            params.append(status)

        offset = _parse_cursor(cursor)
        sql = f"""
        SELECT changeset_id, project_id, workspace_id, summary, status, created_at, applied_at, applied_run_id
        FROM changeset
        WHERE {where}
        ORDER BY {order_field} {order_dir}
        LIMIT ? OFFSET ?
        """
        params.extend([limit + 1, offset])
        rows = con.execute(sql, tuple(params)).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        items = [dict(r) for r in rows]
        next_cursor = str(offset + limit) if has_more else None
        return ListChangeSetsEnvelope(
            request_id=rid,
            data={
                "items": items,
                "page": Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more),
            },
        )
    finally:
        con.close()


@router.post("/changesets", response_model=CreateDraftChangeSetEnvelope)
def create_draft(request: Request, body: CreateDraftChangeSetRequest):
    """Create draft changeset"""
    debug_logger.info(f"create_draft called. Body: {body.model_dump_json()}")
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        idem_key = get_idempotency_key(request)
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createDraftChangeSet",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        try:
            diff = validate_diff(body.diff)
        except ValueError as e:
            return _error(rid, "UMK_ERR_VALIDATION", str(e), 400)

        changeset_id = f"cs_{ulid()}"
        con.execute(
            """
            INSERT INTO changeset(changeset_id, project_id, workspace_id, summary, status, diff_json, created_at)
            VALUES(?,?,?,?,?,?,?);
            """,
            (
                changeset_id,
                body.project_id,
                body.workspace_id,
                body.summary,
                ChangeSetStatus.draft.value,
                json.dumps(diff, ensure_ascii=False),
                iso_utc_now(),
            ),
        )
        for op in diff.get("file_ops", []):
            con.execute(
                """
                INSERT INTO changeset_op(op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at)
                VALUES(?,?,?,?,?,?,?,?);
                """,
                (
                    f"op_{ulid()}",
                    changeset_id,
                    body.project_id,
                    body.workspace_id,
                    op.get("op"),
                    op.get("path"),
                    json.dumps(op, ensure_ascii=False),
                    iso_utc_now(),
                ),
            )
        for op in diff.get("db_ops", []):
            con.execute(
                """
                INSERT INTO changeset_op(op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at)
                VALUES(?,?,?,?,?,?,?,?);
                """,
                (
                    f"op_{ulid()}",
                    changeset_id,
                    body.project_id,
                    body.workspace_id,
                    op.get("op"),
                    op.get("key"),
                    json.dumps(op, ensure_ascii=False),
                    iso_utc_now(),
                ),
            )
        con.commit()

        payload = success_envelope(
            rid,
            {
                "changeset_id": changeset_id,
                "status": ChangeSetStatus.draft.value,
            },
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="createDraftChangeSet",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        return JSONResponse(content=payload)
    except Exception as e:
        debug_logger.exception("create_draft failed with exception")
        raise e
    finally:
        con.close()


@router.post("/changesets/{changeset_id}/apply", response_model=ApplyChangeSetEnvelope)
def apply_changeset(changeset_id: str, request: Request):
    """Apply changeset"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    lock_owner = f"apply_{ulid()}"
    row = None
    committed = False
    try:
        row = con.execute(
            "SELECT * FROM changeset WHERE changeset_id=?",
            (changeset_id,),
        ).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Changeset not found", 404)

        project_id = row["project_id"]
        workspace_id = row["workspace_id"]
        idem_key = get_idempotency_key(request)
        resp, request_hash = check_idempotency(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            operation_id="applyChangeSet",
            idempotency_key=idem_key,
            request_payload={"changeset_id": changeset_id},
            request_id=rid,
        )
        if resp:
            return resp

        if row["status"] not in (ChangeSetStatus.draft.value, ChangeSetStatus.approved.value):
            return _error(rid, "UMK_ERR_CONFLICT", "Changeset not in draft/approved state", 409)

        diff = json.loads(row["diff_json"] or "{}")
        try:
            diff = validate_diff(diff)
        except ValueError as e:
            return _error(rid, "UMK_ERR_CONFLICT", str(e), 409)

        if not acquire_workspace_lock(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            lock_name="apply_undo",
            owner=lock_owner,
        ):
            release_workspace_lock(
                con,
                project_id=project_id,
                workspace_id=workspace_id,
                lock_name="apply_undo",
                owner=None,
            )
            if not acquire_workspace_lock(
                con,
                project_id=project_id,
                workspace_id=workspace_id,
                lock_name="apply_undo",
                owner=lock_owner,
            ):
                return _error(rid, "UMK_ERR_CONFLICT", "Workspace locked", 409)

        workspace_root = s.umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id
        state_before = compute_state_digest(workspace_root)
        base_digest = diff.get("base_state_digest")
        if base_digest and base_digest != state_before:
            return _error(
                rid,
                "UMK_ERR_CONFLICT",
                "State digest mismatch",
                409,
                {"expected": base_digest, "actual": state_before},
            )

        try:
            apply_file_ops(
                umk_root=s.umk_root,
                project_id=project_id,
                workspace_id=workspace_id,
                changeset_id=changeset_id,
                file_ops=diff.get("file_ops", []),
            )
        except ValueError as e:
            return _error(rid, "UMK_ERR_CONFLICT", str(e), 409)
        state_after = compute_state_digest(workspace_root)
        run_id = f"run_{ulid()}"

        con.execute(
            """
            UPDATE changeset
            SET status=?, applied_at=?, applied_run_id=?
            WHERE changeset_id=?;
            """,
            (ChangeSetStatus.applied.value, iso_utc_now(), run_id, changeset_id),
        )
        record_run(
            con,
            run_id=run_id,
            project_id=project_id,
            workspace_id=workspace_id,
            kind="changeset_apply",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload={"changeset_id": changeset_id},
            output_payload={"state_digest_before": state_before, "state_digest_after": state_after},
        )
        con.commit()
        committed = True

        payload = success_envelope(
            rid,
            {
                "run_id": run_id,
                "changeset_id": changeset_id,
                "status": "applied",
                "state_digest_before": state_before,
                "state_digest_after": state_after,
            },
        )
        store_idempotency(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            operation_id="applyChangeSet",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        return JSONResponse(content=payload)
    finally:
        if not committed:
            try:
                con.rollback()
            except Exception:
                pass
        release_workspace_lock(
            con,
            project_id=row["project_id"] if row else "",
            workspace_id=row["workspace_id"] if row else "",
            lock_name="apply_undo",
            owner=lock_owner,
        )
        try:
            con.commit()
        except Exception:
            pass
        con.close()


@router.post("/projects/{project_id}/workspaces/{workspace_id}/undo_last", response_model=UndoLastChangeSetEnvelope)
def undo_last(project_id: str, workspace_id: str, request: Request):
    """Undo last changeset"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    lock_owner = f"undo_{ulid()}"
    committed = False
    try:
        idem_key = get_idempotency_key(request)
        resp, request_hash = check_idempotency(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            operation_id="undoLastChangeSet",
            idempotency_key=idem_key,
            request_payload={"project_id": project_id, "workspace_id": workspace_id},
            request_id=rid,
        )
        if resp:
            return resp

        row = con.execute(
            """
            SELECT * FROM changeset
            WHERE project_id=? AND workspace_id=? AND status=?
            ORDER BY applied_at DESC LIMIT 1;
            """,
            (project_id, workspace_id, ChangeSetStatus.applied.value),
        ).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "No applied changeset to undo", 404)

        if not acquire_workspace_lock(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            lock_name="apply_undo",
            owner=lock_owner,
        ):
            return _error(rid, "UMK_ERR_CONFLICT", "Workspace locked", 409)

        changeset_id = row["changeset_id"]
        undo_file_ops(
            umk_root=s.umk_root,
            project_id=project_id,
            workspace_id=workspace_id,
            changeset_id=changeset_id,
        )
        workspace_root = s.umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id
        state_after = compute_state_digest(workspace_root)
        run_id = f"run_{ulid()}"

        con.execute(
            "UPDATE changeset SET status=? WHERE changeset_id=?;",
            (ChangeSetStatus.undone.value, changeset_id),
        )
        con.execute(
            """
            INSERT INTO undo_record(undo_id, project_id, workspace_id, changeset_id, run_id, status, created_at)
            VALUES(?,?,?,?,?,?,?);
            """,
            (
                f"undo_{ulid()}",
                project_id,
                workspace_id,
                changeset_id,
                run_id,
                "applied",
                iso_utc_now(),
            ),
        )
        record_run(
            con,
            run_id=run_id,
            project_id=project_id,
            workspace_id=workspace_id,
            kind="changeset_undo",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload={"changeset_id": changeset_id},
            output_payload={"state_digest_after": state_after},
        )
        con.commit()
        committed = True

        payload = success_envelope(
            rid,
            {
                "run_id": run_id,
                "undone_changeset_id": changeset_id,
                "status": "applied",
                "state_digest_after": state_after,
            },
        )
        store_idempotency(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            operation_id="undoLastChangeSet",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        return JSONResponse(content=payload)
    finally:
        if not committed:
            try:
                con.rollback()
            except Exception:
                pass
        release_workspace_lock(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            lock_name="apply_undo",
            owner=lock_owner,
        )
        try:
            con.commit()
        except Exception:
            pass
        con.close()
