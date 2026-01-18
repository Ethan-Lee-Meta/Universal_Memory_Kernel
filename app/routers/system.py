"""
System router - Health, Capabilities, Metrics (Strictly aligned with OpenAPI v2)
"""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    HealthEnvelope, HealthData,
    CapabilitiesEnvelope, CapabilitiesData,
    MetricsEnvelope, MetricsData, Histogram
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.timeutil import iso_utc_now
from ..db.conn import connect
from ..core.response import error_envelope

router = APIRouter(prefix="/v1", tags=["Meta"])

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

@router.get("/health", response_model=HealthEnvelope)
def health_check(request: Request):
    """Health check"""
    rid = _request_id(request)
    s = load_settings()
    
    db_status = {"connected": False, "mode": "unknown"}
    try:
        db_path = s.umk_root / "db" / "umk.sqlite3"
        if db_path.exists():
            con = connect(db_path)
            con.execute("SELECT 1").fetchone()
            con.close()
            db_status = {"connected": True, "path": str(db_path)}
        else:
            db_status = {"connected": False, "error": "file_not_found"}
    except Exception as e:
        db_status = {"connected": False, "error": str(e)}

    return HealthEnvelope(
        request_id=rid,
        data=HealthData(
            status="ok",
            version="2.0.0",
            db=db_status,
            storage={"root": str(s.umk_root)}
        )
    )

@router.get("/capabilities", response_model=CapabilitiesEnvelope)
def get_capabilities(request: Request):
    """Runtime capabilities"""
    rid = _request_id(request)
    s = load_settings()

    def _table_exists(con, name: str) -> bool:
        row = con.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
            (name,),
        ).fetchone()
        return bool(row)

    db_path = s.umk_root / "db" / "umk.sqlite3"
    graph_tables = False
    temporal_fields = False
    if db_path.exists():
        con = connect(db_path)
        try:
            graph_tables = _table_exists(con, "memory_card") and _table_exists(con, "memory_card_link")
            temporal_fields = _table_exists(con, "temporal_event")
        finally:
            con.close()

    # Determine supported based on installed libraries and config.
    features = {
        "sources": {
            "ingest_supported_types": ["file", "text", "chat"],
            "register_only_types": ["url", "pdf"],
        },
        "lex_fts5": True,  # SQLite usually has FTS5
        "vector_search": bool(s.vector_enabled),
        "hybrid_search": True,
        "llm_extractor": False,
        "rules_extractor": True,
        "graph": {"tables": bool(graph_tables), "enabled": bool(s.graph_enabled)},
        "temporal": {"fields": bool(temporal_fields), "enabled": bool(s.temporal_enabled)},
        "scheduler": {"enabled": bool(getattr(s, "scheduler_enabled", False))},
        "metrics": {"enabled": bool(s.metrics_enabled)},
        "activation_cache": {"enabled": bool(s.activation_cache_enabled)},
        "capsule": {"format_versions": ["v1_zip", "v2_capsule"]},
    }

    return CapabilitiesEnvelope(
        request_id=rid,
        data=CapabilitiesData(
            version="2.0.0",
            local_mode=True,
            features=features
        )
    )

@router.get("/metrics", response_model=MetricsEnvelope)
def get_metrics(request: Request):
    """Metrics JSON"""
    rid = _request_id(request)
    
    # Mock metrics for V2 skeleton
    # Real implementation would pull from a metrics registry
    return MetricsEnvelope(
        request_id=rid,
        data=MetricsData(
            counters={"requests_total": 0},
            gauges={"active_connections": 0},
            histograms={
                "search_latency_ms": Histogram(p50=0, p95=0, p99=0, count=0),
                "contextpack_latency_ms": Histogram(p50=0, p95=0, p99=0, count=0),
                "cache_build_latency_ms": Histogram(p50=0, p95=0, p99=0, count=0)
            }
        )
    )
