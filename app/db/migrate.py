from __future__ import annotations
import sqlite3
from pathlib import Path
from .conn import connect
from ..core.timeutil import iso_utc_now

def ensure_dir(p: Path) -> None:
    p.mkdir(parents=True, exist_ok=True)

def migrate(umk_root: Path) -> Path:
    """Ensure db exists and apply migrations under <repo>/migrations/.

    Returns db_path.
    """
    db_dir = umk_root / "db"
    ensure_dir(db_dir)
    db_path = db_dir / "umk.sqlite3"

    # Always connect through our helper to enforce pragmas
    con = connect(db_path)
    try:
        con.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL);")
        # discover migrations from repo-local folder
        repo_root = Path(__file__).resolve().parents[2]  # .../app/db -> repo root
        mig_dir = repo_root / "migrations"
        if not mig_dir.exists():
            raise RuntimeError(f"migrations dir not found: {mig_dir}")

        # applied versions
        cur = con.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations;")
        current = int(cur.fetchone()[0] or 0)

        files = sorted([p for p in mig_dir.glob("*.sql") if p.name[:4].isdigit()])
        for p in files:
            ver = int(p.name[:4])
            if ver <= current:
                continue
            sql = p.read_text(encoding="utf-8")
            con.executescript(sql)
            con.execute("INSERT INTO schema_migrations(version, applied_at) VALUES(?, ?);", (ver, iso_utc_now()))
            current = ver
        con.commit()
    finally:
        con.close()
    return db_path
