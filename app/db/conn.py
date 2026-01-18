from __future__ import annotations
import sqlite3
import logging
from pathlib import Path
from contextlib import contextmanager
from typing import Generator

logger = logging.getLogger("umk.db")

def connect(db_path: Path) -> sqlite3.Connection:
    """Create a new database connection with required pragmas."""
    con = sqlite3.connect(str(db_path), timeout=30.0)
    con.row_factory = sqlite3.Row
    # Required pragmas (per SSOT):
    # - journal_mode=WAL (persistent)
    # - foreign_keys=ON (per-connection)
    try:
        con.execute("PRAGMA journal_mode=WAL;")
    except sqlite3.OperationalError as exc:
        logger.warning("Failed to enable WAL journal_mode (%s); falling back to DELETE", exc)
        con.execute("PRAGMA journal_mode=DELETE;")
    con.execute("PRAGMA synchronous=NORMAL;")
    con.execute("PRAGMA foreign_keys=ON;")
    con.execute("PRAGMA busy_timeout=5000;")
    return con


@contextmanager
def db_session(db_path: Path) -> Generator[sqlite3.Connection, None, None]:
    """
    Context manager for database connections with automatic commit/rollback.
    
    Usage:
        with db_session(db_path) as con:
            con.execute(...)
        # Commits on success, rolls back on exception
    """
    con = connect(db_path)
    try:
        yield con
        con.commit()
    except Exception as e:
        con.rollback()
        logger.error(f"Database error, rolled back: {e}")
        raise
    finally:
        con.close()


def check_db_health(db_path: Path) -> dict:
    """
    Check database health for /v1/health deep check.
    Returns dict with status and diagnostics.
    """
    result = {"reachable": False, "wal_mode": False, "fk_enabled": False}
    try:
        con = connect(db_path)
        try:
            result["reachable"] = True
            wal = con.execute("PRAGMA journal_mode;").fetchone()
            result["wal_mode"] = wal and str(wal[0]).upper() == "WAL"
            fk = con.execute("PRAGMA foreign_keys;").fetchone()
            result["fk_enabled"] = fk and int(fk[0]) == 1
        finally:
            con.close()
    except Exception as e:
        result["error"] = str(e)
    return result
