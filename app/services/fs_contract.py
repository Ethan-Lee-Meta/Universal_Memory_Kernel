from __future__ import annotations
import json, os
import logging
from pathlib import Path
from typing import Any, Dict, List

from ..core.timeutil import iso_utc_now

logger = logging.getLogger("umk.fs")


def ensure_umk_root_layout(umk_root: Path) -> None:
    """Create the minimal UMK_ROOT directory structure."""
    for p in [
        umk_root / "db",
        umk_root / "canonical",
        umk_root / "sources",
        umk_root / "index" / "lex",
        umk_root / "index" / "vec",
        umk_root / "index" / "graph",
        umk_root / "index" / "temporal",
        umk_root / "capsules" / "exports",
        umk_root / "capsules" / "imports",
        umk_root / "logs",
        umk_root / "cache" / "artifacts",
        umk_root / "replay" / "snapshots",
        umk_root / "staging",  # For two-phase commit
    ]:
        p.mkdir(parents=True, exist_ok=True)


def atomic_write_json(path: Path, obj: Dict[str, Any]) -> None:
    """Atomically write JSON to a file using temp + fsync + rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    data = json.dumps(obj, ensure_ascii=False, indent=2).encode("utf-8")
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        # Clean up temp file on failure
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass
        raise


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> None:
    """Atomically write text to a file using temp + fsync + rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    data = content.encode(encoding)
    try:
        with tmp.open("wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        if tmp.exists():
            try:
                tmp.unlink()
            except Exception:
                pass
        raise


def init_workspace_state(umk_root: Path, project_id: str, workspace_id: str) -> Path:
    """Initialize the workspace state file if it doesn't exist."""
    state_path = umk_root / "canonical" / "projects" / project_id / "workspaces" / workspace_id / "state" / "current_state.json"
    if not state_path.exists():
        atomic_write_json(state_path, {
            "project_id": project_id,
            "workspace_id": workspace_id,
            "created_at": iso_utc_now(),
            "state_version": 1,
        })
    return state_path


def recover_staging(umk_root: Path) -> List[str]:
    """
    Recover from incomplete operations on startup.
    
    Cleans up:
    - .tmp files (incomplete atomic writes)
    - .undo_bak files without corresponding applied changeset
    - staging directory contents
    
    Returns list of recovered/cleaned items for logging.
    """
    recovered = []
    
    # Clean up staging directory
    staging_dir = umk_root / "staging"
    if staging_dir.exists():
        for item in staging_dir.iterdir():
            try:
                if item.is_file():
                    item.unlink()
                    recovered.append(f"staging file: {item.name}")
                elif item.is_dir():
                    import shutil
                    shutil.rmtree(item)
                    recovered.append(f"staging dir: {item.name}")
            except Exception as e:
                logger.warning(f"Failed to clean staging item {item}: {e}")
    
    # Clean up .tmp files in canonical
    canonical_dir = umk_root / "canonical"
    if canonical_dir.exists():
        for tmp_file in canonical_dir.rglob("*.tmp"):
            try:
                tmp_file.unlink()
                recovered.append(f"tmp file: {tmp_file}")
            except Exception as e:
                logger.warning(f"Failed to clean tmp file {tmp_file}: {e}")
    
    # Log .undo_bak files (don't auto-delete, may need manual review)
    for bak_file in canonical_dir.rglob("*.undo_bak"):
        logger.info(f"Found orphan backup file (may need review): {bak_file}")
        recovered.append(f"orphan backup: {bak_file}")
    
    if recovered:
        logger.info(f"Startup recovery cleaned {len(recovered)} items")
    
    return recovered


def safe_path_join(base: Path, relative: str) -> Path:
    """
    Safely join a base path with a relative path, preventing directory traversal.
    
    Raises ValueError if the resulting path escapes the base.
    """
    # Normalize and validate
    relative = relative.replace("\\", "/")
    if relative.startswith("/") or ".." in relative.split("/"):
        raise ValueError(f"Invalid path: {relative}")
    
    result = (base / relative).resolve()
    base_resolved = base.resolve()
    
    # Ensure result is under base
    try:
        result.relative_to(base_resolved)
    except ValueError:
        raise ValueError(f"Path escapes base directory: {relative}")
    
    return result
