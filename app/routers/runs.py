"""
Runs router (Strictly aligned with OpenAPI v2)
"""
import json
from typing import Any, Dict, List

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import GetRunEnvelope, ListDecisionsEnvelope, ListDecisionsData, Page
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope
from ..db.conn import connect

router = APIRouter(prefix="/v1", tags=["Governance"])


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


def _parse_cursor(cursor: str | None) -> int:
    if not cursor:
        return 0
    try:
        return max(int(cursor), 0)
    except ValueError:
        return 0


@router.get("/runs/{run_id}", response_model=GetRunEnvelope)
def get_run(run_id: str, request: Request):
    """Get a run record"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        row = con.execute("SELECT * FROM run WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Run not found", 404)
        data = dict(row)
        for key in ("input_json", "output_json", "error_json"):
            try:
                data[key] = json.loads(data.get(key) or "{}")
            except Exception:
                data[key] = {}
        return GetRunEnvelope(request_id=rid, data=data)
    finally:
        con.close()


@router.get("/runs/{run_id}/decisions", response_model=ListDecisionsEnvelope)
def list_decisions(run_id: str, request: Request, limit: int = 50, cursor: str = None, sort: str = "created_at:desc"):
    """List decisions for a run"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        order_field = "created_at"
        order_dir = "DESC"
        if sort:
            parts = sort.split(":")
            if parts[0] in ("created_at", "decision_id"):
                order_field = parts[0]
            if len(parts) > 1 and parts[1].lower() == "asc":
                order_dir = "ASC"
        offset = _parse_cursor(cursor)
        rows = con.execute(
            f"SELECT * FROM decision WHERE run_id=? ORDER BY {order_field} {order_dir} LIMIT ? OFFSET ?",
            (run_id, limit + 1, offset),
        ).fetchall()
        has_more = len(rows) > limit
        if has_more:
            rows = rows[:limit]
        items: List[Dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            try:
                item["candidate_json"] = json.loads(item.get("candidate_json") or "{}")
            except Exception:
                item["candidate_json"] = {}
            try:
                item["match_json"] = json.loads(item.get("match_json") or "{}")
            except Exception:
                item["match_json"] = {}
            try:
                item["conflicts_json"] = json.loads(item.get("conflicts_json") or "[]")
            except Exception:
                item["conflicts_json"] = []
            try:
                item["evidence_refs_json"] = json.loads(item.get("evidence_refs_json") or "[]")
            except Exception:
                item["evidence_refs_json"] = []
            items.append(item)

        next_cursor = str(offset + limit) if has_more else None
        return ListDecisionsEnvelope(
            request_id=rid,
            data=ListDecisionsData(
                items=items,
                page=Page(limit=limit, cursor=cursor, next_cursor=next_cursor, has_more=has_more),
            ),
        )
    finally:
        con.close()
