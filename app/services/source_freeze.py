from __future__ import annotations
import hashlib
import json
from pathlib import Path
from typing import Tuple
from .fs_contract import atomic_write_json

def freeze_source_text(
    umk_root: Path,
    source_id: str,
    project_id: str,
    workspace_id: str,
    uri: str,
    title: str,
    content_text: str,
    captured_at: str,
) -> Tuple[str, int, str, str]:
    """Freezes source to disk and returns (hash, size, raw_rel, man_rel)."""
    
    source_dir = umk_root / "sources" / source_id
    source_dir.mkdir(parents=True, exist_ok=True)
    
    content_bytes = content_text.encode("utf-8")
    h = hashlib.sha256(content_bytes).hexdigest()
    size = len(content_bytes)
    
    raw_rel = f"sources/{source_id}/raw.txt"
    man_rel = f"sources/{source_id}/manifest.json"
    
    raw_path = umk_root / raw_rel
    raw_path.write_bytes(content_bytes)
    
    manifest = {
        "source_id": source_id,
        "project_id": project_id,
        "workspace_id": workspace_id,
        "uri": uri,
        "title": title,
        "content_hash": h,
        "size_bytes": size,
        "captured_at": captured_at,
        "format_version": "v1"
    }
    
    atomic_write_json(umk_root / man_rel, manifest)
    
    return h, size, raw_rel, man_rel
