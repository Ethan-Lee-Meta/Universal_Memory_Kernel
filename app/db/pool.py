"""
Database Connection Pool for UMK.
Provides connection pooling with context manager support.
"""
from __future__ import annotations
import sqlite3
import logging
import threading
from contextlib import contextmanager
from pathlib import Path
from queue import Queue, Empty
from typing import Generator, Optional

logger = logging.getLogger("umk.db.pool")


class ConnectionPool:
    """
    SQLite connection pool with thread-safe connection management.
    
    Uses a queue-based pool to reuse connections across requests.
    """
    
    def __init__(
        self,
        db_path: Path,
        min_connections: int = 2,
        max_connections: int = 10,
        timeout: float = 30.0
    ):
        self.db_path = db_path
        self.min_connections = min_connections
        self.max_connections = max_connections
        self.timeout = timeout
        
        self._pool: Queue[sqlite3.Connection] = Queue(maxsize=max_connections)
        self._size = 0
        self._lock = threading.Lock()
        self._closed = False
        
        # Pre-create minimum connections
        for _ in range(min_connections):
            self._create_connection()
    
    def _create_connection(self) -> sqlite3.Connection:
        """Create a new database connection with proper pragmas."""
        con = sqlite3.connect(str(self.db_path), timeout=self.timeout)
        con.row_factory = sqlite3.Row
        # Required pragmas (per SSOT)
        con.execute("PRAGMA journal_mode=WAL;")
        con.execute("PRAGMA synchronous=NORMAL;")
        con.execute("PRAGMA foreign_keys=ON;")
        con.execute("PRAGMA busy_timeout=5000;")
        return con
    
    def get_connection(self) -> sqlite3.Connection:
        """Get a connection from the pool."""
        if self._closed:
            raise RuntimeError("Connection pool is closed")
        
        try:
            # Try to get from pool first
            con = self._pool.get_nowait()
            # Validate connection
            try:
                con.execute("SELECT 1;")
                return con
            except sqlite3.Error:
                # Connection is bad, create new one
                logger.warning("Stale connection detected, creating new one")
                with self._lock:
                    self._size -= 1
        except Empty:
            pass
        
        # Create new connection if under limit
        with self._lock:
            if self._size < self.max_connections:
                con = self._create_connection()
                self._size += 1
                logger.debug(f"Created new connection, pool size: {self._size}")
                return con
        
        # Wait for available connection
        try:
            con = self._pool.get(timeout=self.timeout)
            return con
        except Empty:
            raise RuntimeError(f"Connection pool exhausted (max={self.max_connections})")
    
    def return_connection(self, con: sqlite3.Connection) -> None:
        """Return a connection to the pool."""
        if self._closed:
            con.close()
            return
        
        try:
            # Rollback any uncommitted transaction
            con.rollback()
            self._pool.put_nowait(con)
        except Exception:
            # Pool is full, close the connection
            con.close()
            with self._lock:
                self._size -= 1
    
    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection, None, None]:
        """Context manager for getting a connection."""
        con = self.get_connection()
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            self.return_connection(con)
    
    def close(self) -> None:
        """Close all connections in the pool."""
        self._closed = True
        while True:
            try:
                con = self._pool.get_nowait()
                con.close()
            except Empty:
                break
        with self._lock:
            self._size = 0
        logger.info("Connection pool closed")
    
    def stats(self) -> dict:
        """Get pool statistics."""
        return {
            "db_path": str(self.db_path),
            "pool_size": self._size,
            "available": self._pool.qsize(),
            "max_connections": self.max_connections,
            "closed": self._closed,
        }


# Global pool instance
_pool: Optional[ConnectionPool] = None
_pool_lock = threading.Lock()


def init_pool(db_path: Path, **kwargs) -> ConnectionPool:
    """Initialize the global connection pool."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
        _pool = ConnectionPool(db_path, **kwargs)
        logger.info(f"Connection pool initialized: {db_path}")
        return _pool


def get_pool() -> ConnectionPool:
    """Get the global connection pool."""
    if _pool is None:
        raise RuntimeError("Connection pool not initialized. Call init_pool() first.")
    return _pool


def close_pool() -> None:
    """Close the global connection pool."""
    global _pool
    with _pool_lock:
        if _pool is not None:
            _pool.close()
            _pool = None


@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    """
    Convenience context manager for database access.
    
    Usage:
        with get_db() as con:
            con.execute(...)
    """
    pool = get_pool()
    with pool.connection() as con:
        yield con
