"""
Structured Logging Module for UMK.
Provides JSON-formatted logs with request context, duration tracking, and metrics.
"""
from __future__ import annotations
import json
import logging
import time
import sys
from pathlib import Path
from contextvars import ContextVar
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from functools import wraps

# Context variables for request tracking
_request_id: ContextVar[str] = ContextVar("request_id", default="")
_request_start: ContextVar[float] = ContextVar("request_start", default=0.0)


def get_request_id() -> str:
    """Get current request ID from context."""
    return _request_id.get()


def set_request_id(rid: str) -> None:
    """Set request ID in context."""
    _request_id.set(rid)


def get_request_duration_ms() -> float:
    """Get duration since request start in milliseconds."""
    start = _request_start.get()
    if start <= 0:
        return 0.0
    return (time.perf_counter() - start) * 1000


def start_request_timer() -> None:
    """Start request timer."""
    _request_start.set(time.perf_counter())


@dataclass
class LogRecord:
    """Structured log record."""
    ts: str
    level: str
    logger: str
    msg: str
    request_id: str = ""
    duration_ms: float = 0.0
    extra: Dict[str, Any] = field(default_factory=dict)
    
    def to_json(self) -> str:
        d = asdict(self)
        # Remove empty fields
        d = {k: v for k, v in d.items() if v or k in ("msg", "level")}
        return json.dumps(d, ensure_ascii=False, default=str)


class StructuredFormatter(logging.Formatter):
    """JSON formatter for structured logging."""
    
    def format(self, record: logging.LogRecord) -> str:
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat()
        
        # Extract extra fields
        extra = {}
        for key in record.__dict__:
            if key not in (
                "name", "msg", "args", "created", "filename", "funcName",
                "levelname", "levelno", "lineno", "module", "msecs",
                "pathname", "process", "processName", "relativeCreated",
                "stack_info", "exc_info", "exc_text", "thread", "threadName",
                "message", "asctime"
            ):
                extra[key] = record.__dict__[key]
        
        log_record = LogRecord(
            ts=ts,
            level=record.levelname.lower(),
            logger=record.name,
            msg=record.getMessage(),
            request_id=get_request_id(),
            duration_ms=round(get_request_duration_ms(), 2) if get_request_id() else 0.0,
            extra=extra if extra else {},
        )
        
        return log_record.to_json()


class ConsoleFormatter(logging.Formatter):
    """Human-readable console formatter with colors."""
    
    COLORS = {
        "DEBUG": "\033[36m",     # Cyan
        "INFO": "\033[32m",      # Green
        "WARNING": "\033[33m",   # Yellow
        "ERROR": "\033[31m",     # Red
        "CRITICAL": "\033[35m",  # Magenta
    }
    RESET = "\033[0m"
    
    def format(self, record: logging.LogRecord) -> str:
        color = self.COLORS.get(record.levelname, "")
        ts = datetime.fromtimestamp(record.created, tz=timezone.utc).strftime("%H:%M:%S")
        
        rid = get_request_id()
        rid_str = f" [{rid[:16]}]" if rid else ""
        
        return f"{ts} {color}{record.levelname:7}{self.RESET}{rid_str} {record.name}: {record.getMessage()}"


def setup_logging(
    json_format: bool = True,
    level: str = "INFO",
    log_file: Optional[str] = None
) -> None:
    """
    Configure structured logging for the application.
    
    Args:
        json_format: Use JSON format (True) or human-readable (False)
        level: Log level (DEBUG, INFO, WARNING, ERROR)
        log_file: Optional file path for log output
    """
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    
    # Remove existing handlers
    for handler in root.handlers[:]:
        root.removeHandler(handler)
    
    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    if json_format:
        console_handler.setFormatter(StructuredFormatter())
    else:
        console_handler.setFormatter(ConsoleFormatter())
    root.addHandler(console_handler)
    
    # File handler (always JSON)
    if log_file:
        Path(log_file).parent.mkdir(parents=True, exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(StructuredFormatter())
        root.addHandler(file_handler)


def get_logger(name: str) -> logging.Logger:
    """Get a logger with the given name."""
    return logging.getLogger(name)


# Metrics tracking
@dataclass
class RequestMetrics:
    """Metrics for a single request."""
    endpoint: str
    method: str
    status_code: int
    duration_ms: float
    request_id: str
    timestamp: str


class MetricsCollector:
    """Simple in-memory metrics collector."""
    
    def __init__(self, max_size: int = 10000):
        self.max_size = max_size
        self._requests: list[RequestMetrics] = []
        self._counters: Dict[str, int] = {}
        self._histograms: Dict[str, list[float]] = {}
    
    def record_request(self, metrics: RequestMetrics) -> None:
        """Record a request metric."""
        self._requests.append(metrics)
        if len(self._requests) > self.max_size:
            self._requests = self._requests[-self.max_size:]
        
        # Update counters
        key = f"{metrics.method}_{metrics.endpoint}_{metrics.status_code}"
        self._counters[key] = self._counters.get(key, 0) + 1
        
        # Update histograms
        hist_key = f"{metrics.method}_{metrics.endpoint}_duration"
        if hist_key not in self._histograms:
            self._histograms[hist_key] = []
        self._histograms[hist_key].append(metrics.duration_ms)
        if len(self._histograms[hist_key]) > 1000:
            self._histograms[hist_key] = self._histograms[hist_key][-1000:]
    
    def get_summary(self) -> Dict[str, Any]:
        """Get metrics summary."""
        total_requests = len(self._requests)
        if total_requests == 0:
            return {"total_requests": 0}
        
        # Calculate aggregates
        durations = [r.duration_ms for r in self._requests]
        avg_duration = sum(durations) / len(durations)
        
        # Status code distribution
        status_dist: Dict[str, int] = {}
        for r in self._requests:
            code_group = f"{r.status_code // 100}xx"
            status_dist[code_group] = status_dist.get(code_group, 0) + 1
        
        # Endpoint stats
        endpoint_stats: Dict[str, Dict[str, Any]] = {}
        for r in self._requests:
            key = f"{r.method} {r.endpoint}"
            if key not in endpoint_stats:
                endpoint_stats[key] = {"count": 0, "total_ms": 0.0}
            endpoint_stats[key]["count"] += 1
            endpoint_stats[key]["total_ms"] += r.duration_ms
        
        for key in endpoint_stats:
            stats = endpoint_stats[key]
            stats["avg_ms"] = round(stats["total_ms"] / stats["count"], 2)
            del stats["total_ms"]
        
        return {
            "total_requests": total_requests,
            "avg_duration_ms": round(avg_duration, 2),
            "status_distribution": status_dist,
            "endpoints": endpoint_stats,
        }
    
    def increment(self, counter_name: str, value: int = 1) -> None:
        """Increment a counter."""
        self._counters[counter_name] = self._counters.get(counter_name, 0) + value
    
    def get_counter(self, counter_name: str) -> int:
        """Get counter value."""
        return self._counters.get(counter_name, 0)


# Global metrics collector
_metrics_collector: Optional[MetricsCollector] = None


def get_metrics_collector() -> MetricsCollector:
    """Get or create the global metrics collector."""
    global _metrics_collector
    if _metrics_collector is None:
        _metrics_collector = MetricsCollector()
    return _metrics_collector


def log_duration(logger: logging.Logger, msg: str):
    """Decorator to log function duration."""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                result = func(*args, **kwargs)
                duration_ms = (time.perf_counter() - start) * 1000
                logger.info(f"{msg} completed", extra={"func_duration_ms": round(duration_ms, 2)})
                return result
            except Exception as e:
                duration_ms = (time.perf_counter() - start) * 1000
                logger.error(f"{msg} failed: {e}", extra={"func_duration_ms": round(duration_ms, 2)})
                raise
        return wrapper
    return decorator
