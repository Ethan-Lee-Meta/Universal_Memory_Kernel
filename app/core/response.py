from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi.responses import JSONResponse

from .schemas import ErrorObject, Meta


def _meta_payload(meta: Optional[Meta]) -> Optional[Dict[str, Any]]:
    if not meta:
        return None
    return meta.model_dump()


def success_envelope(request_id: str, data: Any, meta: Optional[Meta] = None) -> Dict[str, Any]:
    payload = {
        "request_id": request_id,
        "data": data,
        "error": {},
    }
    meta_payload = _meta_payload(meta)
    if meta_payload is not None:
        payload["meta"] = meta_payload
    return payload


def error_envelope(
    request_id: str,
    code: str,
    message: str,
    *,
    status_code: int,
    details: Optional[Dict[str, Any]] = None,
    retryable: bool = False,
    meta: Optional[Meta] = None,
) -> JSONResponse:
    err = ErrorObject(
        code=code,
        message=message,
        details=details or {},
        retryable=retryable,
    ).model_dump()
    payload = {
        "request_id": request_id,
        "data": {},
        "error": err,
    }
    meta_payload = _meta_payload(meta)
    if meta_payload is not None:
        payload["meta"] = meta_payload
    return JSONResponse(status_code=status_code, content=payload)
