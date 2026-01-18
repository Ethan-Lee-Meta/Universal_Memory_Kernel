from __future__ import annotations
from typing import Any, Dict, Optional
from fastapi import Response

def ok(request_id: str, data: Dict[str, Any], response: Optional[Response] = None) -> Dict[str, Any]:
    if response is not None:
        response.headers["X-Request-Id"] = request_id
    return {"request_id": request_id, "data": data, "error": {}}

def err(request_id: str, code: str, message: str, status_code: int,
        details: Optional[Dict[str, Any]] = None, retryable: bool = False,
        response: Optional[Response] = None) -> Dict[str, Any]:
    if response is not None:
        response.headers["X-Request-Id"] = request_id
        response.status_code = status_code
    return {
        "request_id": request_id,
        "data": {},
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "retryable": bool(retryable),
        },
    }
