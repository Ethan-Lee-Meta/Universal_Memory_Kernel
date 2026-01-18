from __future__ import annotations

import datetime as dt
from typing import Optional

from ..core.timeutil import iso_utc_now


def _parse_iso(ts: str) -> Optional[dt.datetime]:
    if not ts:
        return None
    try:
        return dt.datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except Exception:
        return None


def acquire_workspace_lock(
    con,
    *,
    project_id: str,
    workspace_id: str,
    lock_name: str,
    owner: str,
    lease_seconds: int = 30,
) -> bool:
    now = dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc)
    lease_until = now + dt.timedelta(seconds=lease_seconds)
    row = con.execute(
        """
        SELECT locked_by, lease_until FROM workspace_lock
        WHERE project_id=? AND workspace_id=? AND lock_name=?
        """,
        (project_id, workspace_id, lock_name),
    ).fetchone()

    if row:
        until = _parse_iso(row["lease_until"])
        if until and until > now and row["locked_by"] != owner:
            return False

    con.execute(
        """
        INSERT INTO workspace_lock(project_id, workspace_id, lock_name, locked_by, lease_until, created_at, updated_at, released_at)
        VALUES(?,?,?,?,?,?,?,?)
        ON CONFLICT(project_id, workspace_id, lock_name)
        DO UPDATE SET locked_by=excluded.locked_by,
                      lease_until=excluded.lease_until,
                      updated_at=excluded.updated_at,
                      released_at=NULL;
        """,
        (
            project_id,
            workspace_id,
            lock_name,
            owner,
            lease_until.isoformat().replace("+00:00", "Z"),
            iso_utc_now(),
            iso_utc_now(),
            None,
        ),
    )
    return True


def release_workspace_lock(
    con,
    *,
    project_id: str,
    workspace_id: str,
    lock_name: str,
    owner: str | None,
) -> None:
    if owner:
        con.execute(
            """
            DELETE FROM workspace_lock
            WHERE project_id=? AND workspace_id=? AND lock_name=? AND locked_by=?;
            """,
            (project_id, workspace_id, lock_name, owner),
        )
    else:
        con.execute(
            """
            DELETE FROM workspace_lock
            WHERE project_id=? AND workspace_id=? AND lock_name=?;
            """,
            (project_id, workspace_id, lock_name),
        )
