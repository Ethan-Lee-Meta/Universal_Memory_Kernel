from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, Tuple

from ..core.timeutil import iso_utc_now

DEFAULT_PROJECT_ID = "proj_global"
DEFAULT_WORKSPACE_ID = "ws_global"
DEFAULT_POLICY_TYPE = "pack"
DEFAULT_POLICY_VERSION = "1.0"
DEFAULT_POLICY_CONTENT = {"pack": {"mode": "generic"}, "version": DEFAULT_POLICY_VERSION}


def resolve_policy_scope(project_id: str | None, workspace_id: str | None) -> Tuple[str, str]:
    return project_id or DEFAULT_PROJECT_ID, workspace_id or DEFAULT_WORKSPACE_ID


def derive_policy_type(content: Dict[str, Any]) -> str:
    for key in ("type", "policy_type"):
        value = content.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    if "mode" in content:
        return DEFAULT_POLICY_TYPE
    return DEFAULT_POLICY_TYPE


def derive_policy_name(policy_id: str, content: Dict[str, Any]) -> str:
    name = content.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    return policy_id


def fetch_policy(con, policy_id: str, project_id: str, workspace_id: str):
    row = con.execute(
        "SELECT * FROM policy WHERE policy_id=? AND project_id=? AND workspace_id=?",
        (policy_id, project_id, workspace_id),
    ).fetchone()
    if row:
        return row
    if project_id != DEFAULT_PROJECT_ID or workspace_id != DEFAULT_WORKSPACE_ID:
        return con.execute(
            "SELECT * FROM policy WHERE policy_id=? AND project_id=? AND workspace_id=?",
            (policy_id, DEFAULT_PROJECT_ID, DEFAULT_WORKSPACE_ID),
        ).fetchone()
    return None


def ensure_policy_row(
    con,
    policy_id: str,
    project_id: str,
    workspace_id: str,
    *,
    content: Dict[str, Any] | None = None,
    version: str = DEFAULT_POLICY_VERSION,
    policy_type: str = DEFAULT_POLICY_TYPE,
    name: str | None = None,
    active: bool = True,
) -> None:
    existing = con.execute(
        "SELECT 1 FROM policy WHERE policy_id=?",
        (policy_id,),
    ).fetchone()
    if existing:
        return
    payload = content or DEFAULT_POLICY_CONTENT
    content_json = json.dumps(payload, ensure_ascii=False, sort_keys=True)
    policy_digest = f"sha256:{hashlib.sha256(content_json.encode()).hexdigest()}"
    now = iso_utc_now()
    policy_name = name or policy_id
    is_active = 1 if active else 0
    if is_active:
        active_row = con.execute(
            "SELECT 1 FROM policy WHERE project_id=? AND workspace_id=? AND type=? AND is_active=1",
            (project_id, workspace_id, policy_type),
        ).fetchone()
        if active_row:
            is_active = 0
    con.execute(
        """INSERT INTO policy(
               policy_id, project_id, workspace_id, name, type, version,
               policy_json, policy_digest, is_active, created_at, updated_at
           ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(policy_id) DO NOTHING;
        """,
        (
            policy_id,
            project_id,
            workspace_id,
            policy_name,
            policy_type,
            version,
            content_json,
            policy_digest,
            is_active,
            now,
            now,
        ),
    )
