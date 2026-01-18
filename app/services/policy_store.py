from __future__ import annotations

from typing import Any, Dict, Tuple

DEFAULT_PROJECT_ID = "proj_global"
DEFAULT_WORKSPACE_ID = "ws_global"
DEFAULT_POLICY_TYPE = "pack"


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
