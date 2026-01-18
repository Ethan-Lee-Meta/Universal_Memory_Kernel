"""
Shared dependencies for UMK routers.
Provides common utilities like request ID extraction and database access.
"""
from __future__ import annotations
import logging
from typing import Optional
from fastapi import Request, Response

from .core.ids import ulid
from .core.config import load_settings
from .core.logging import set_request_id, start_request_timer, get_logger

logger = get_logger("umk.deps")


def get_request_id(request: Request) -> str:
    """
    Extract or generate request ID from request headers.
    Per Contract Lock Addendum: X-Request-Id is optional; if present must be echoed.
    """
    rid = (request.headers.get("X-Request-Id") or "").strip()
    if not rid:
        rid = f"srv-{ulid()}"
    # Set in context for logging
    set_request_id(rid)
    start_request_timer()
    return rid


def get_idempotency_key(request: Request) -> Optional[str]:
    """Extract idempotency key from request headers."""
    key = (request.headers.get("Idempotency-Key") or "").strip()
    return key if key else None


def get_db_path():
    """Get database path from settings."""
    s = load_settings()
    return s.umk_root / "db" / "umk.sqlite3"


def get_umk_root():
    """Get UMK root path from settings."""
    return load_settings().umk_root
