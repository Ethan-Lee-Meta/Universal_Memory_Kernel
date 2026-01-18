"""
Capsules router (Strictly aligned with OpenAPI v2 + Contract Addendum)
"""
from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path
from typing import Dict, List

from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    ExportCapsuleRequest, ExportCapsuleEnvelope, ExportCapsuleData,
    ImportCapsuleRequest, ImportCapsuleEnvelope, ConflictPolicy
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope, success_envelope
from ..core.timeutil import iso_utc_now
from ..db.conn import connect
from ..dependencies import get_idempotency_key
from ..services.changeset_service import compute_state_digest, validate_diff
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.run_service import record_run

router = APIRouter(prefix="/v1", tags=["Capsules"])


def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"


def _sha256_bytes(data: bytes) -> str:
    return f"sha256:{hashlib.sha256(data).hexdigest()}"


def _manifest_digest(manifest: Dict) -> str:
    b = json.dumps(manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return _sha256_bytes(b)


def _fileset_digest(entries: List[Dict[str, str]]) -> str:
    h = hashlib.sha256()
    for entry in sorted(entries, key=lambda e: e["path"]):
        h.update(entry["path"].encode("utf-8"))
        h.update(b"\0")
        h.update(entry["sha256"].encode("utf-8"))
        h.update(b"\0")
    return f"sha256:{h.hexdigest()}"


def _safe_zip_member(name: str) -> bool:
    if name.startswith("/") or name.startswith("\\"):
        return False
    if ".." in name.replace("\\", "/").split("/"):
        return False
    return True


def _collect_files(root: Path, prefix: str) -> List[Dict[str, str]]:
    entries: List[Dict[str, str]] = []
    if not root.exists():
        return entries
    for path in sorted([p for p in root.rglob("*") if p.is_file()]):
        rel = path.relative_to(root).as_posix()
        entry_path = f"{prefix}/{rel}" if prefix else rel
        data = path.read_bytes()
        entries.append({
            "path": entry_path,
            "bytes": len(data),
            "sha256": _sha256_bytes(data),
            "source_path": str(path),
        })
    return entries


@router.post("/capsules/export", response_model=ExportCapsuleEnvelope)
def export_capsule(request: Request, body: ExportCapsuleRequest):
    """Export capsule"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="exportCapsule",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        if not con.execute(
            "SELECT 1 FROM project WHERE project_id=?",
            (body.project_id,),
        ).fetchone():
            return error_envelope(rid, "UMK_ERR_NOT_FOUND", "Project not found", status_code=404)
        if not con.execute(
            "SELECT 1 FROM workspace WHERE workspace_id=? AND project_id=?",
            (body.workspace_id, body.project_id),
        ).fetchone():
            return error_envelope(rid, "UMK_ERR_NOT_FOUND", "Workspace not found", status_code=404)

        capsule_id = f"cap_{ulid()}"
        created_at = iso_utc_now()
        ws_root = s.umk_root / "canonical" / "projects" / body.project_id / "workspaces" / body.workspace_id

        entries = _collect_files(ws_root, f"canonical/projects/{body.project_id}/workspaces/{body.workspace_id}")
        if body.include.get("sources"):
            src_root = s.umk_root / "sources"
            entries.extend(_collect_files(src_root, "sources"))

        manifest = {
            "format": "UMK_CAPSULE",
            "format_version": "1.0",
            "capsule_id": capsule_id,
            "created_at": created_at,
            "exporter": {"name": "umk", "version": "2.0.0"},
            "scope": {
                "project_id": body.project_id,
                "workspace_ids": [body.workspace_id],
                "export_kind": "workspace",
                "include_sources": bool(body.include.get("sources")),
                "include_indexes": bool(body.include.get("indexes")),
                "include_cache": bool(body.include.get("cache")),
                "include_replay": bool(body.include.get("replay")),
            },
            "policy": {"policy_digest": "", "pack_name": ""},
            "state": {
                "base_state_digest": compute_state_digest(ws_root),
                "fileset_digest": "",
            },
            "entries": [
                {
                    "path": e["path"],
                    "role": "canonical" if e["path"].startswith("canonical/") else "source",
                    "content_type": "application/json" if e["path"].endswith(".json") else "text/plain",
                    "bytes": e["bytes"],
                    "sha256": e["sha256"],
                }
                for e in entries
            ],
            "meta": {"export_mode": "logical_dump", "tables": [], "row_counts": {}},
            "limits": {"max_total_bytes": 0, "max_entry_bytes": 0, "max_entries": 0},
            "security": {
                "signed": bool(body.security.get("signed")),
                "encrypted": bool(body.security.get("encrypted")),
                "signature_alg": "",
                "encryption_alg": "",
            },
        }
        manifest["state"]["fileset_digest"] = _fileset_digest(manifest["entries"])
        manifest_digest = _manifest_digest(manifest)

        export_dir = s.umk_root / "capsules" / "exports"
        export_dir.mkdir(parents=True, exist_ok=True)
        capsule_path = export_dir / f"{capsule_id}.zip"

        with zipfile.ZipFile(capsule_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            for entry in entries:
                zf.write(entry["source_path"], arcname=entry["path"])

        run_id = f"run_{ulid()}"
        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="capsule_export",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=body.model_dump(),
            output_payload={"capsule_id": capsule_id, "manifest_digest": manifest_digest},
        )
        con.commit()

        payload = success_envelope(
            rid,
            ExportCapsuleData(
                run_id=run_id,
                capsule_path=str(capsule_path),
                manifest_digest=manifest_digest,
            ).model_dump(),
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="exportCapsule",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()


@router.post("/capsules/import", response_model=ImportCapsuleEnvelope)
def import_capsule(request: Request, body: ImportCapsuleRequest):
    """Import capsule"""
    rid = _request_id(request)
    idem_key = get_idempotency_key(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        resp, request_hash = check_idempotency(
            con,
            project_id="global",
            workspace_id="global",
            operation_id="importCapsule",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        capsule_path = Path(body.capsule_path)
        if not capsule_path.exists():
            return error_envelope(rid, "UMK_ERR_NOT_FOUND", "Capsule not found", status_code=404)

        with zipfile.ZipFile(capsule_path, "r") as zf:
            if "manifest.json" not in zf.namelist():
                return error_envelope(rid, "UMK_ERR_VALIDATION", "manifest.json missing", status_code=400)
            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            if manifest.get("format") != "UMK_CAPSULE":
                return error_envelope(rid, "UMK_ERR_VALIDATION", "Unsupported format", status_code=400)
            if manifest.get("format_version") != "1.0":
                return error_envelope(rid, "UMK_ERR_VALIDATION", "Unsupported format version", status_code=400)

            conflicts = []
            entries = manifest.get("entries") or []
            id_map = {"project_id": {}, "workspace_id": {}}
            scope = manifest.get("scope") or {}
            project_id = scope.get("project_id")
            workspace_ids = scope.get("workspace_ids") or []
            workspace_id = workspace_ids[0] if workspace_ids else None

            if not project_id or not workspace_id:
                return error_envelope(rid, "UMK_ERR_VALIDATION", "Scope missing project/workspace", status_code=400)

            project_exists = con.execute("SELECT 1 FROM project WHERE project_id=?", (project_id,)).fetchone()
            workspace_exists = con.execute(
                "SELECT 1 FROM workspace WHERE workspace_id=? AND project_id=?",
                (workspace_id, project_id),
            ).fetchone()

            if project_exists and body.conflict_policy == ConflictPolicy.reject:
                return error_envelope(rid, "UMK_ERR_CONFLICT", "Project already exists", status_code=409)
            if workspace_exists and body.conflict_policy == ConflictPolicy.reject:
                return error_envelope(rid, "UMK_ERR_CONFLICT", "Workspace already exists", status_code=409)

            if (project_exists or workspace_exists) and body.conflict_policy == ConflictPolicy.rename:
                new_project_id = f"proj_{ulid()}"
                new_workspace_id = f"ws_{ulid()}"
                id_map["project_id"][project_id] = new_project_id
                id_map["workspace_id"][workspace_id] = new_workspace_id
                project_id = new_project_id
                workspace_id = new_workspace_id
                con.execute(
                    "INSERT INTO project(project_id, name, domain, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?);",
                    (project_id, f"Imported {project_id}", "general", "default", iso_utc_now(), iso_utc_now()),
                )
                con.execute(
                    "INSERT INTO workspace(workspace_id, project_id, name, kind, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?);",
                    (workspace_id, project_id, f"Imported {workspace_id}", "generic", "default", iso_utc_now(), iso_utc_now()),
                )

            if not project_exists and not id_map["project_id"]:
                con.execute(
                    "INSERT INTO project(project_id, name, domain, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?);",
                    (project_id, f"Imported {project_id}", "general", "default", iso_utc_now(), iso_utc_now()),
                )
                con.execute(
                    "INSERT INTO workspace(workspace_id, project_id, name, kind, default_policy_id, created_at, updated_at) VALUES(?,?,?,?,?,?,?);",
                    (workspace_id, project_id, f"Imported {workspace_id}", "generic", "default", iso_utc_now(), iso_utc_now()),
                )

            file_ops = []
            for entry in entries:
                path = entry.get("path")
                if not path or not _safe_zip_member(path):
                    return error_envelope(rid, "UMK_ERR_VALIDATION", "Invalid entry path", status_code=400)
                data = zf.read(path)
                if _sha256_bytes(data) != entry.get("sha256"):
                    return error_envelope(rid, "UMK_ERR_CONFLICT", "Entry hash mismatch", status_code=409)

                if path.startswith("canonical/projects/"):
                    parts = path.split("/")
                    parts[2] = project_id
                    parts[4] = workspace_id
                    target_rel = "/".join(parts[1:])
                    workspace_rel = "/".join(parts[5:]) if len(parts) > 5 else ""
                    target_path = s.umk_root / "canonical" / target_rel
                    if target_path.exists() and body.conflict_policy == ConflictPolicy.reject:
                        conflicts.append({"type": "file", "key": target_rel, "resolution": "rejected"})
                        return error_envelope(rid, "UMK_ERR_CONFLICT", "File conflict", status_code=409)
                    if body.conflict_policy == ConflictPolicy.merge:
                        if not workspace_rel:
                            continue
                        file_ops.append({
                            "op": "write",
                            "path": workspace_rel,
                            "content_text": data.decode("utf-8", errors="ignore"),
                        })
                        continue
                    target_path.parent.mkdir(parents=True, exist_ok=True)
                    target_path.write_bytes(data)

            merge_proposal = None
            if body.conflict_policy == ConflictPolicy.merge and file_ops:
                try:
                    diff = validate_diff({"file_ops": file_ops, "db_ops": []})
                except ValueError as e:
                    return error_envelope(rid, "UMK_ERR_VALIDATION", str(e), status_code=400)
                changeset_id = f"cs_{ulid()}"
                con.execute(
                    """
                    INSERT INTO changeset(changeset_id, project_id, workspace_id, summary, status, diff_json, created_at)
                    VALUES(?,?,?,?,?,?,?);
                    """,
                    (changeset_id, project_id, workspace_id, "capsule_merge", "draft", json.dumps(diff), iso_utc_now()),
                )
                merge_proposal = {"changeset_id": changeset_id}

            run_id = f"run_{ulid()}"
            record_run(
                con,
                run_id=run_id,
                project_id=project_id,
                workspace_id=workspace_id,
                kind="capsule_import",
                status="succeeded",
                request_id=rid,
                idempotency_key=idem_key,
                input_payload=body.model_dump(),
                output_payload={"project_id": project_id, "workspace_id": workspace_id},
            )
            con.commit()

            payload = success_envelope(
                rid,
                {
                    "run_id": run_id,
                    "status": "partial" if merge_proposal else "succeeded",
                    "conflict_policy": body.conflict_policy.value,
                    "id_map": id_map,
                    "conflicts": conflicts,
                    "stats": {"files": len(entries), "rows": {}},
                    "warnings": [],
                    "merge_proposal": merge_proposal,
                },
            )
            store_idempotency(
                con,
                project_id="global",
                workspace_id="global",
                operation_id="importCapsule",
                idempotency_key=idem_key,
                request_hash=request_hash,
                status_code=200,
                response_payload=payload,
            )
            con.commit()
            return JSONResponse(content=payload)
    finally:
        con.close()
