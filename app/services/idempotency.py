from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Optional, Tuple

from fastapi.responses import JSONResponse

from ..core.response import error_envelope
from ..core.timeutil import iso_utc_now


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _hash_payload(payload: Any) -> str:
    data = _canonical_json(payload).encode("utf-8")
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def check_idempotency(
    con,
    *,
    project_id: str,
    workspace_id: str,
    operation_id: str,
    idempotency_key: Optional[str],
    request_payload: Dict[str, Any],
    request_id: str,
) -> Tuple[Optional[JSONResponse], Optional[str]]:
    if not idempotency_key:
        return None, None

    request_hash = _hash_payload(request_payload)
    row = con.execute(
        """
        SELECT request_hash, response_json, status_code
        FROM idempotency_record
        WHERE project_id=? AND workspace_id=? AND operation_id=? AND idempotency_key=?
        """,
        (project_id, workspace_id, operation_id, idempotency_key),
    ).fetchone()

    if row:
        if row["request_hash"] != request_hash:
            return (
                error_envelope(
                    request_id,
                    "UMK_ERR_CONFLICT",
                    "Idempotency key payload mismatch",
                    status_code=409,
                    details={"conflict": "IDEMPOTENCY_KEY_MISMATCH"},
                ),
                None,
            )
        response = json.loads(row["response_json"])
        meta = response.get("meta") or {}
        meta["idempotency_replayed"] = True
        response["meta"] = meta
        return JSONResponse(status_code=int(row["status_code"]), content=response), None

    return None, request_hash


def store_idempotency(
    con,
    *,
    project_id: str,
    workspace_id: str,
    operation_id: str,
    idempotency_key: Optional[str],
    request_hash: Optional[str],
    status_code: int,
    response_payload: Dict[str, Any],
) -> None:
    if not idempotency_key or not request_hash:
        return
    con.execute(
        """
        INSERT INTO idempotency_record(
            project_id, workspace_id, operation_id, idempotency_key,
            request_hash, status_code, response_json, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?);
        """,
        (
            project_id,
            workspace_id,
            operation_id,
            idempotency_key,
            request_hash,
            int(status_code),
            json.dumps(response_payload, ensure_ascii=False),
            iso_utc_now(),
        ),
    )
