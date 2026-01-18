"""
UMK (Universal Memory Kernel) - Main Application Entry Point

This module initializes the FastAPI application and registers all routers.
Core endpoint logic has been extracted to individual router modules.
"""
from __future__ import annotations

import time
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from .core.config import load_settings
from .core.logging import (
    setup_logging, get_logger, get_metrics_collector,
    set_request_id, start_request_timer, get_request_duration_ms, RequestMetrics
)
from .core.response import error_envelope
from .core.timeutil import iso_utc_now
from .db.migrate import migrate
from .db.pool import init_pool, close_pool
from .services.fs_contract import ensure_umk_root_layout, recover_staging

# Import all routers
from .routers import (
    system_router,
    projects_router,
    policies_router,
    sources_router,
    search_router,
    contextpacks_router,
    governance_router,
    runs_router,
    changesets_router,
    capsules_router,
    cache_router,
    evaluations_router,
    replay_router,
)

# Setup structured logging
setup_logging(json_format=True, level="INFO")
logger = get_logger("umk.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager for startup/shutdown."""
    # Startup
    logger.info("UMK starting up...")
    s = load_settings()
    logger.info(f"UMK_ROOT: {s.umk_root}")
    
    # Ensure directory structure
    ensure_umk_root_layout(s.umk_root)
    
    # Run migrations
    db_path = migrate(s.umk_root)
    logger.info(f"Database migrated: {db_path}")
    
    # Initialize connection pool
    init_pool(db_path, min_connections=2, max_connections=10)
    
    # Recover from incomplete operations
    recovered = recover_staging(s.umk_root)
    if recovered:
        logger.info(f"Recovered {len(recovered)} items from previous incomplete operations")
    
    # Initialize Plugins
    from .plugins import init_plugins
    init_plugins()
    logger.info("UMK plugins initialized")
    
    logger.info("UMK startup complete")
    
    yield  # Application runs here
    
    # Shutdown
    logger.info("UMK shutting down...")
    close_pool()
    logger.info("Connection pool closed")


# Create FastAPI application
app = FastAPI(
    title="UMK (Universal Memory Kernel)",
    description="Universal Memory Kernel - A robust memory management system",
    version="2.0.0",
    lifespan=lifespan,
)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    import traceback
    err_msg = "".join(traceback.format_exception(None, exc, exc.__traceback__))
    import traceback
    err_msg = "".join(traceback.format_exception(None, exc, exc.__traceback__))
    print(f"!!! GLOBAL EXCEPTION CAUGHT !!!\n{err_msg}")
    try:
        with open("debug_error.log", "a", encoding="utf-8") as f:
            f.write(f"Global Error: {exc}\n{err_msg}\n")
    except Exception as e:
        print(f"Failed to write log: {e}")
    
    return error_envelope(
        "srv-fatal",
        "UMK_ERR_INTERNAL",
        "Internal Server Error",
        status_code=500,
        details={"trace": str(exc)}
    )


def _is_public_path(path: str) -> bool:
    if path in ("/", "/docs", "/openapi.json", "/redoc"):
        return True
    return path.startswith("/v1/health") or path.startswith("/v1/capabilities") or path.startswith("/v1/metrics")


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """Optional bearer auth enforcement when enabled by config."""
    s = load_settings()
    if s.auth_enabled and not _is_public_path(request.url.path):
        auth_header = (request.headers.get("Authorization") or "").strip()
        expected = f"Bearer {s.auth_token}" if s.auth_token else ""
        if not auth_header or (expected and auth_header != expected):
            return error_envelope(
                (request.headers.get("X-Request-Id") or "srv-auth").strip(),
                "UMK_ERR_FORBIDDEN",
                "Authorization required",
                status_code=403,
                details={"reason": "INVALID_OR_MISSING_TOKEN"},
            )
    return await call_next(request)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    """Handle Validation Errors strictly as per Envelope spec"""
    rid = (request.headers.get("X-Request-Id") or "srv-validation").strip()
    
    # Construct detailed error dict
    details = {}
    for error in exc.errors():
        loc = ".".join(str(x) for x in error["loc"])
        details[loc] = error["msg"]

    return error_envelope(
        rid,
        "UMK_ERR_VALIDATION",
        "Request validation failed",
        status_code=400,
        details=details,
    )


# Request/Response middleware for metrics and logging
@app.middleware("http")
async def metrics_middleware(request: Request, call_next):
    """Middleware to track request metrics and set context."""
    start_time = time.perf_counter()
    
    # Extract request ID
    rid = (request.headers.get("X-Request-Id") or "").strip()
    if not rid:
        from .core.ids import ulid
        rid = f"srv-{ulid()}"
    
    set_request_id(rid)
    start_request_timer()
    
    # Process request
    try:
        response = await call_next(request)
    except Exception as e:
        print(f"!!! MIDDLEWARE EXCEPTION !!! {e}")
        import traceback
        traceback.print_exc()
        raise e
    
    # Calculate duration
    duration_ms = (time.perf_counter() - start_time) * 1000
    
    # Set response headers
    response.headers["X-Request-Id"] = rid
    response.headers["X-Response-Time-Ms"] = str(round(duration_ms, 2))
    
    # Record metrics
    collector = get_metrics_collector()
    collector.record_request(RequestMetrics(
        endpoint=request.url.path,
        method=request.method,
        status_code=response.status_code,
        duration_ms=duration_ms,
        request_id=rid,
        timestamp=iso_utc_now(),
    ))
    
    # Log request
    logger.info(
        f"{request.method} {request.url.path} -> {response.status_code}",
        extra={"duration_ms": round(duration_ms, 2), "status": response.status_code}
    )
    
    return response


# Register all routers
app.include_router(system_router)
app.include_router(projects_router)
app.include_router(policies_router)
app.include_router(sources_router)
app.include_router(search_router)
app.include_router(contextpacks_router)
app.include_router(governance_router)
app.include_router(runs_router)
app.include_router(changesets_router)
app.include_router(capsules_router)
app.include_router(cache_router)
app.include_router(evaluations_router)
app.include_router(replay_router)


