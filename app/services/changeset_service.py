from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path
from typing import Any, Dict, List, Tuple

from ..services.fs_contract import safe_path_join
from ..services.files import atomic_write_json


def compute_state_digest(workspace_root: Path) -> str:
    h = hashlib.sha256()
    if not workspace_root.exists():
        return f"sha256:{h.hexdigest()}"
    files = sorted([p for p in workspace_root.rglob("*") if p.is_file()])
    for path in files:
        rel = path.relative_to(workspace_root).as_posix()
        h.update(rel.encode("utf-8"))
        h.update(b"\0")
        h.update(path.read_bytes())
        h.update(b"\0")
    return f"sha256:{h.hexdigest()}"


def _pointer_parts(path: str) -> List[str]:
    if not path.startswith("/"):
        raise ValueError("patch path must start with '/'")
    parts = path.lstrip("/").split("/") if path != "/" else []
    return [p.replace("~1", "/").replace("~0", "~") for p in parts]


def _resolve_parent(doc: Any, parts: List[str]) -> Tuple[Any, str]:
    if not parts:
        return doc, ""
    cur = doc
    for part in parts[:-1]:
        if isinstance(cur, list):
            idx = int(part)
            cur = cur[idx]
        else:
            cur = cur.setdefault(part, {})
    return cur, parts[-1]


def _apply_patch(doc: Any, ops: List[Dict[str, Any]]) -> Any:
    for op in ops:
        action = op.get("op")
        path = op.get("path", "")
        parts = _pointer_parts(path)
        parent, key = _resolve_parent(doc, parts)

        if action in ("add", "replace"):
            value = op.get("value")
            if isinstance(parent, list):
                if key == "-":
                    parent.append(value)
                else:
                    parent[int(key)] = value
            else:
                parent[key] = value
        elif action == "remove":
            if isinstance(parent, list):
                del parent[int(key)]
            else:
                parent.pop(key, None)
        else:
            raise ValueError(f"Unsupported patch op: {action}")
    return doc


def validate_diff(diff: Dict[str, Any]) -> Dict[str, Any]:
    if not isinstance(diff, dict):
        raise ValueError("diff must be object")
    file_ops = diff.get("file_ops") or []
    if not isinstance(file_ops, list):
        raise ValueError("diff.file_ops must be array")
    db_ops = diff.get("db_ops") or []
    if not isinstance(db_ops, list):
        raise ValueError("diff.db_ops must be array")

    for op in file_ops:
        if not isinstance(op, dict):
            raise ValueError("file_ops entries must be objects")
        if op.get("op") not in ("write", "delete", "patch_json"):
            raise ValueError("file_ops.op must be write|delete|patch_json")
        path = str(op.get("path") or "")
        if not path:
            raise ValueError("file_ops.path required")
        if path.startswith("/") or path.startswith("\\") or ".." in path.replace("\\", "/").split("/"):
            raise ValueError("file_ops.path must be relative and not escape")
        if op["op"] == "write":
            if not (op.get("content_text") or op.get("content_json") is not None):
                raise ValueError("file_ops.write requires content_text or content_json")
        if op["op"] == "patch_json":
            patch = op.get("patch") or {}
            if patch.get("format") != "UMK_JSON_PATCH_V1":
                raise ValueError("patch.format must be UMK_JSON_PATCH_V1")
            if not isinstance(patch.get("ops"), list):
                raise ValueError("patch.ops must be array")

    for op in db_ops:
        if not isinstance(op, dict):
            raise ValueError("db_ops entries must be objects")
        if op.get("op") != "note":
            raise ValueError("db_ops.op must be note")
        key = str(op.get("key") or "")
        if not key:
            raise ValueError("db_ops.key required")
        if "value" not in op:
            raise ValueError("db_ops.value required")

    return {
        "file_ops": file_ops,
        "db_ops": db_ops,
        "base_state_digest": diff.get("base_state_digest"),
    }


def apply_file_ops(
    *,
    umk_root: Path,
    project_id: str,
    workspace_id: str,
    changeset_id: str,
    file_ops: List[Dict[str, Any]],
) -> Path:
    workspace_root = umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id
    backup_dir = umk_root / "staging" / "undo" / changeset_id
    backup_dir.mkdir(parents=True, exist_ok=True)
    manifest: List[Dict[str, Any]] = []

    for op in file_ops:
        rel_path = op["path"]
        target = safe_path_join(workspace_root, rel_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        existed = target.exists()
        if existed:
            backup_path = backup_dir / rel_path
            backup_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(target, backup_path)
        manifest.append({"path": rel_path, "existed": existed})

        if op["op"] == "delete":
            if target.exists():
                target.unlink()
            continue

        if op["op"] == "write":
            if op.get("content_text") is not None:
                target.write_text(str(op.get("content_text")), encoding="utf-8")
            else:
                atomic_write_json(target, op.get("content_json"))
            continue

        if op["op"] == "patch_json":
            if target.exists():
                data = json.loads(target.read_text(encoding="utf-8") or "{}")
            else:
                data = {}
            patch = op.get("patch") or {}
            data = _apply_patch(data, patch.get("ops") or [])
            atomic_write_json(target, data)
            continue

    atomic_write_json(backup_dir / "manifest.json", {"files": manifest})
    return backup_dir


def undo_file_ops(
    *,
    umk_root: Path,
    project_id: str,
    workspace_id: str,
    changeset_id: str,
) -> None:
    workspace_root = umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id
    backup_dir = umk_root / "staging" / "undo" / changeset_id
    manifest_path = backup_dir / "manifest.json"
    if not manifest_path.exists():
        return
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")).get("files", [])
    for entry in manifest:
        rel_path = entry.get("path")
        if not rel_path:
            continue
        target = safe_path_join(workspace_root, rel_path)
        backup_path = backup_dir / rel_path
        if entry.get("existed"):
            if backup_path.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(backup_path, target)
        else:
            if target.exists():
                target.unlink()
