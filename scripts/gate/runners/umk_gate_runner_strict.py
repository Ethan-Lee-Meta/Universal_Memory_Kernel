#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import sqlite3
import time
import urllib.request
import urllib.error
from datetime import datetime
from pathlib import Path
from typing import List, Tuple, Dict, Optional


def _request(method, url, body=None, headers=None):
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            raw_bytes = resp.read()
            text = raw_bytes.decode("utf-8", errors="replace")
            try:
                payload = json.loads(text) if text else {}
            except Exception:
                payload = {"raw": text}
            resp_headers = dict(resp.headers.items())
            return resp.status, payload, text, resp_headers
    except urllib.error.HTTPError as e:
        raw_bytes = e.read()
        text = raw_bytes.decode("utf-8", errors="replace")
        try:
            payload = json.loads(text) if text else {}
        except Exception:
            payload = {"raw": text}
        resp_headers = dict(e.headers.items()) if e.headers else {}
        return e.code, payload, text, resp_headers


def _write_json(path: Path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def _write_text(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _headers():
    headers = {"Content-Type": "application/json"}
    token = os.environ.get("UMK_GATE_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--umk-root", default=None)
    ap.add_argument("--out-dir", default=None)
    ap.add_argument("--gate", action="append", default=[])
    args = ap.parse_args()

    base = args.base_url.rstrip("/")
    run_ts = time.strftime("%Y%m%d_%H%M%SZ", time.gmtime())
    default_out_dir = Path("out") / run_ts
    out_dir = Path(args.out_dir) if args.out_dir else default_out_dir
    responses_dir = out_dir / "responses"
    fs_dir = out_dir / "fs"
    db_dir = out_dir / "db"
    tmp_dir = out_dir / "tmp"
    logs_dir = out_dir / "logs"
    for directory in (out_dir, responses_dir, fs_dir, db_dir, tmp_dir, logs_dir):
        directory.mkdir(parents=True, exist_ok=True)
    
    # Ensure immediate feedback
    print(f"Gate runner initialized. Output dir: {out_dir}", flush=True)
    log_file = logs_dir / "gate.log"
    log_file.write_text(f"Gate runner started at {run_ts}\n", encoding="utf-8")

    report = {"run_ts": run_ts, "gates": []}
    state = {}

    def record(
        gate_id,
        step,
        status,
        payload,
        raw_text: Optional[str] = None,
        resp_headers: Optional[Dict[str, str]] = None,
    ):
        msg = f"[{gate_id}] {step}: {status}"
        print(msg, flush=True)
        with open(log_file, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
        report["gates"].append({"gate": gate_id, "step": step, "status": status})
        _write_json(responses_dir / f"{gate_id}_{step}.json", payload)
        if resp_headers is not None:
            _write_json(responses_dir / f"{gate_id}_{step}.headers.json", resp_headers)
        if raw_text is None:
            raw_text = json.dumps(payload, ensure_ascii=False, indent=2)
        http_lines = [f"HTTP/1.1 {status}"]
        if resp_headers:
            for key, value in resp_headers.items():
                http_lines.append(f"{key}: {value}")
        http_lines.append("")
        http_lines.append(raw_text)
        _write_text(responses_dir / f"{gate_id}_{step}.http", "\n".join(http_lines))

    def should_run(gate_id: str) -> bool:
        if not args.gate:
            return True
        return gate_id in args.gate

    headers = _headers()
    umk_root = args.umk_root or os.environ.get("UMK_ROOT", "").strip()
    db_path = None
    if umk_root:
        db_path = Path(umk_root) / "db" / "umk.sqlite3"

    def _validate_caps_shape(payload: dict) -> List[str]:
        errors: List[str] = []
        data = payload.get("data") or {}
        features = data.get("features")
        if not isinstance(features, dict):
            return ["features missing or not an object"]
        bool_keys = ["lex_fts5", "vector_search", "hybrid_search", "llm_extractor", "rules_extractor"]
        for key in bool_keys:
            if key not in features or not isinstance(features.get(key), bool):
                errors.append(f"features.{key} missing or not boolean")
        sources = features.get("sources")
        if not isinstance(sources, dict):
            errors.append("features.sources missing or not object")
        object_keys = ["graph", "temporal", "scheduler", "metrics", "activation_cache", "capsule"]
        for key in object_keys:
            if key not in features or not isinstance(features.get(key), dict):
                errors.append(f"features.{key} missing or not object")
        graph = features.get("graph") or {}
        if "tables" not in graph or "enabled" not in graph:
            errors.append("features.graph must include tables/enabled")
        temporal = features.get("temporal") or {}
        if "fields" not in temporal or "enabled" not in temporal:
            errors.append("features.temporal must include fields/enabled")
        scheduler = features.get("scheduler") or {}
        if "enabled" not in scheduler:
            errors.append("features.scheduler must include enabled")
        metrics = features.get("metrics") or {}
        if "enabled" not in metrics:
            errors.append("features.metrics must include enabled")
        activation_cache = features.get("activation_cache") or {}
        if "enabled" not in activation_cache:
            errors.append("features.activation_cache must include enabled")
        capsule = features.get("capsule") or {}
        if "format_versions" not in capsule:
            errors.append("features.capsule must include format_versions")
        return errors

    def _dry_run_db_clean(project_id: str, workspace_id: str) -> Tuple[bool, dict]:
        if not db_path or not db_path.exists():
            return True, {"skipped": True, "reason": "db_not_available"}
        con = sqlite3.connect(str(db_path))
        try:
            con.row_factory = sqlite3.Row
            counts = {}
            row = con.execute(
                "SELECT COUNT(*) AS c FROM memory_item WHERE project_id=? AND workspace_id=?",
                (project_id, workspace_id),
            ).fetchone()
            counts["memory_item"] = int(row["c"]) if row else 0
            row = con.execute(
                "SELECT COUNT(*) AS c FROM memory_item_version WHERE project_id=? AND workspace_id=?",
                (project_id, workspace_id),
            ).fetchone()
            counts["memory_item_version"] = int(row["c"]) if row else 0
            row = con.execute(
                """
                SELECT COUNT(*) AS c
                FROM memory_item_link l
                JOIN memory_item_version v ON l.version_id = v.version_id
                WHERE v.project_id=? AND v.workspace_id=?
                """,
                (project_id, workspace_id),
            ).fetchone()
            counts["memory_item_link"] = int(row["c"]) if row else 0
            ok = all(counts.get(t, 0) == 0 for t in counts)
            return ok, {"skipped": False, "counts": counts}
        finally:
            con.close()

    if should_run("G0_HEALTH"):
        status, payload, raw_text, resp_headers = _request("GET", f"{base}/v1/health", headers=headers)
        record("G0_HEALTH", "health", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if should_run("G0_METRICS"):
        status, payload, raw_text, resp_headers = _request("GET", f"{base}/v1/metrics", headers=headers)
        record("G0_METRICS", "metrics", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if should_run("G1_CAPS"):
        status, payload, raw_text, resp_headers = _request("GET", f"{base}/v1/capabilities", headers=headers)
        record("G1_CAPS", "caps", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        errors = _validate_caps_shape(payload)
        if errors:
            record("G1_CAPS", "caps_shape", 500, {"errors": errors})
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["caps"] = payload.get("data", {}).get("features", {})
        state["activation_cache_enabled"] = bool((state["caps"].get("activation_cache") or {}).get("enabled", False))

    if should_run("G2_PROJECT"):
        body = {"name": f"Gate Project {run_ts}", "domain": "general", "default_policy_id": "default"}
        headers["Idempotency-Key"] = f"gate-project-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/projects", body=body, headers=headers)
        record("G2_PROJECT", "create_project", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["project_id"] = payload.get("data", {}).get("project_id")

    if should_run("G3_WORKSPACE"):
        body = {"name": "Gate Workspace", "mode": "interactive", "default_policy_id": "default"}
        headers["Idempotency-Key"] = f"gate-workspace-{run_ts}"
        status, payload, raw_text, resp_headers = _request(
            "POST",
            f"{base}/v1/projects/{state['project_id']}/workspaces",
            body=body,
            headers=headers,
        )
        record("G3_WORKSPACE", "create_workspace", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["workspace_id"] = payload.get("data", {}).get("workspace_id")

    if should_run("G2_POLICY"):
        body = {"policy_id": f"gate_policy_{run_ts}", "version": "1.0", "content": {"mode": "general"}}
        headers["Idempotency-Key"] = f"gate-policy-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/policies", body=body, headers=headers)
        record("G2_POLICY", "upsert_policy", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["policy_id"] = body["policy_id"]

    if should_run("G4_SOURCE"):
        body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "type": "text",
            "uri": "gate://source",
            "title": "Gate Source",
            "content_text": "UMK gate test content with function def foo(): pass",
        }
        headers["Idempotency-Key"] = f"gate-source-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/sources", body=body, headers=headers)
        record("G4_SOURCE", "add_source", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["source_id"] = payload.get("data", {}).get("source_id")

    if should_run("G5_INGEST"):
        body = {"options": {"max_chars": 500, "overlap_chars": 50, "language_hint": "auto"}, "async": False}
        headers["Idempotency-Key"] = f"gate-ingest-{run_ts}"
        status, payload, raw_text, resp_headers = _request(
            "POST",
            f"{base}/v1/sources/{state['source_id']}/ingest",
            body=body,
            headers=headers,
        )
        record("G5_INGEST", "ingest_source", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if should_run("G6_CHUNKS"):
        status, payload, raw_text, resp_headers = _request(
            "GET",
            f"{base}/v1/chunks?project_id={state['project_id']}&workspace_id={state['workspace_id']}&limit=10",
            headers=headers,
        )
        record("G6_CHUNKS", "list_chunks", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if should_run("G7_SEARCH"):
        def assert_debug(payload: dict, require_degraded: bool = False, require_reason: Optional[str] = None) -> bool:
            dbg = (payload.get("data") or {}).get("debug")
            if not isinstance(dbg, dict):
                return False
            for key in ("degraded", "degraded_reasons", "mode_effective", "caps"):
                if key not in dbg:
                    return False
            caps = dbg.get("caps") or {}
            if not isinstance(caps, dict):
                return False
            for cap_key in ("vector_search", "graph", "temporal"):
                if cap_key not in caps:
                    return False
            if require_degraded and not bool(dbg.get("degraded")):
                return False
            if require_reason:
                reasons = dbg.get("degraded_reasons") or []
                codes = [entry.get("code") for entry in reasons if isinstance(entry, dict)]
                if require_reason not in codes:
                    return False
            return True

        base_filters = {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None}
        default_body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "query": "function",
            "filters": base_filters,
            "options": {"mode": "lex", "top_k": 5, "include_debug": True},
        }
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/search", body=default_body, headers=headers)
        record("G7_SEARCH", "search_lex", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        if not assert_debug(payload):
            _write_json(out_dir / "gate_report.json", report)
            return 1

        vector_enabled = state.get("caps", {}).get("vector_search", False)
        hybrid_enabled = state.get("caps", {}).get("hybrid_search", False)
        if not vector_enabled and hybrid_enabled:
            body = json.loads(json.dumps(default_body))
            body["options"]["mode"] = "hybrid"
            status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/search", body=body, headers=headers)
            record("G7_SEARCH", "search_hybrid_degrade", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1
            if not assert_debug(payload, require_degraded=True, require_reason="VECTOR_DISABLED_FALLBACK_TO_LEX"):
                _write_json(out_dir / "gate_report.json", report)
                return 1

        def run_search_variant(
            step_suffix,
            filters,
            mode,
            expect_status=200,
            require_degraded=False,
            require_reason: Optional[str] = None,
        ):
            body = {
                "project_id": state["project_id"],
                "workspace_id": state["workspace_id"],
                "query": "gate",
                "filters": filters,
                "options": {"mode": mode, "top_k": 5, "include_debug": True},
            }
            status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/search", body=body, headers=headers)
            record("G7_SEARCH", step_suffix, status, payload, raw_text, resp_headers)
            if status != expect_status:
                _write_json(out_dir / "gate_report.json", report)
                return None
            if expect_status == 200:
                if not assert_debug(payload, require_degraded=require_degraded, require_reason=require_reason):
                    _write_json(out_dir / "gate_report.json", report)
                    return None
            elif expect_status == 501:
                if (payload.get("error") or {}).get("code") != "UMK_ERR_NOT_ENABLED":
                    _write_json(out_dir / "gate_report.json", report)
                    return None
            return payload

        def assert_result_types(payload, allowed_types):
            results = payload.get("data", {}).get("results") or []
            if not results:
                return True
            for result in results:
                obj_type = (result.get("object") or {}).get("type")
                if obj_type and obj_type not in allowed_types:
                    _write_json(out_dir / "gate_report.json", report)
                    return False
            return True

        iso_now = datetime.utcnow().replace(microsecond=0).isoformat() + "Z"
        search_variants = [
            ("search_chunk_scope", {"object_types": ["chunk"], "kinds": [], "scope": state["workspace_id"], "time": None}, "lex"),
            ("search_chunk_time", {"object_types": ["chunk"], "kinds": [], "scope": None, "time": {"from": iso_now, "to": None}}, "lex"),
        ]
        if vector_enabled:
            search_variants.append(("search_vector_chunk", {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None}, "vector"))
        if hybrid_enabled:
            search_variants.append(("search_hybrid_chunk", {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None}, "hybrid"))

        for variant_name, filters, mode in search_variants:
            expected_status = 200
            require_degraded = False
            require_reason = None
            if mode == "vector" and not vector_enabled:
                expected_status = 501
            if mode == "hybrid" and not vector_enabled:
                require_degraded = True
                require_reason = "VECTOR_DISABLED_FALLBACK_TO_LEX"
            payload = run_search_variant(
                variant_name,
                filters,
                mode,
                expect_status=expected_status,
                require_degraded=require_degraded,
                require_reason=require_reason,
            )
            if payload is None:
                return 1
            if expected_status == 200 and filters.get("object_types"):
                if not assert_result_types(payload, set(filters["object_types"])):
                    return 1

    if should_run("G8_CONTEXTPACK"):
        body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "task": {"mode": "general", "instruction": "Summarize", "constraints": [], "tooling_needed": False},
            "query": "UMK gate",
            "policy_id": state.get("policy_id") or "default",
            "budget": {"max_tokens": 512},
            "options": {"deep_retrieve": {"enabled": False, "max_rounds": 1}, "graph_expand": {"enabled": False, "hops": 1}},
        }
        headers["Idempotency-Key"] = f"gate-contextpack-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/contextpacks", body=body, headers=headers)
        record("G8_CONTEXTPACK", "contextpack", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        contextpack_body = json.loads(json.dumps(body))
        data = payload.get("data", {})
        digest1 = data.get("digest")
        report_info = data.get("report") or {}
        policy_digest = report_info.get("policy_digest")
        required_report = [
            "budget",
            "selected",
            "trimmed",
            "policy_digest",
            "degraded",
            "degraded_reasons",
            "token_estimator_version",
        ]
        missing_report = [k for k in required_report if k not in report_info]
        if missing_report:
            record("G8_CONTEXTPACK", "report_missing", 500, {"missing": missing_report})
            _write_json(out_dir / "gate_report.json", report)
            return 1
        if not digest1 or not policy_digest:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        sections = (data.get("pack") or {}).get("sections") or []
        for section in sections:
            for item in section.get("items", []):
                if item.get("section") == "evidence":
                    refs = item.get("source_refs") or []
                    if not refs:
                        _write_json(out_dir / "gate_report.json", report)
                        return 1

        headers["Idempotency-Key"] = f"gate-contextpack-repro-{run_ts}"
        status2, payload2, raw_text2, resp_headers2 = _request("POST", f"{base}/v1/contextpacks", body=contextpack_body, headers=headers)
        record("G8_CONTEXTPACK", "contextpack_repro", status2, payload2, raw_text2, resp_headers2)
        if status2 != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        digest2 = payload2.get("data", {}).get("digest")
        if digest1 != digest2:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if should_run("G9_MEMORIZE"):
        body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "inputs": {"source_ids": [], "chunk_ids": [], "messages": []},
            "policy_id": state.get("policy_id") or "default",
            "dry_run": True,
            "async": False,
        }
        headers["Idempotency-Key"] = f"gate-memorize-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/memorize", body=body, headers=headers)
        record("G9_MEMORIZE", "memorize", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        state["last_run_id"] = (payload.get("data") or {}).get("run_id")
        if not state.get("last_run_id"):
            _write_json(out_dir / "gate_report.json", report)
            return 1
        ok, details = _dry_run_db_clean(state["project_id"], state["workspace_id"])
        record("G9_MEMORIZE", "dry_run_db", 200 if ok else 500, details)
        if not ok:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        if db_path and db_path.exists():
            con = sqlite3.connect(str(db_path))
            con.row_factory = sqlite3.Row
            row = con.execute(
                "SELECT run_id, policy_digest FROM run WHERE project_id=? AND workspace_id=? AND kind='memorize' ORDER BY started_at DESC LIMIT 1;",
                (state["project_id"], state["workspace_id"]),
            ).fetchone()
            con.close()
            proof = {
                "memorize_run": row["run_id"] if row else None,
                "policy_digest": row["policy_digest"] if row else None,
            }
            _write_json(db_dir / "memorize_policy_digest.json", proof)
            if not row or not row["policy_digest"]:
                _write_json(out_dir / "gate_report.json", report)
                return 1

    if should_run("G10_CHANGESET"):
        diff = {
            "file_ops": [{
                "op": "write",
                "path": "state/current_state.json",
                "content_json": {"gate": True},
            }],
            "db_ops": [],
        }
        body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "summary": "gate changeset",
            "diff": diff,
        }
        headers["Idempotency-Key"] = f"gate-changeset-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/changesets", body=body, headers=headers)
        record("G10_CHANGESET", "create_changeset", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        cs_id = payload.get("data", {}).get("changeset_id")

        headers["Idempotency-Key"] = f"gate-apply-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/changesets/{cs_id}/apply", headers=headers)
        record("G10_CHANGESET", "apply_changeset", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

        data_apply = payload.get("data") or {}
        for required in ("run_id", "changeset_id", "status", "state_digest_before", "state_digest_after"):
            if not data_apply.get(required):
                _write_json(out_dir / "gate_report.json", report)
                return 1
        state["last_run_id"] = data_apply.get("run_id") or state.get("last_run_id")

        headers["Idempotency-Key"] = f"gate-undo-{run_ts}"
        status, payload, raw_text, resp_headers = _request(
            "POST",
            f"{base}/v1/projects/{state['project_id']}/workspaces/{state['workspace_id']}/undo_last",
            headers=headers,
        )
        record("G10_CHANGESET", "undo_last", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        data_undo = payload.get("data") or {}
        for required in ("run_id", "undone_changeset_id", "status", "state_digest_after"):
            if not data_undo.get(required):
                _write_json(out_dir / "gate_report.json", report)
                return 1
        state["last_run_id"] = data_undo.get("run_id") or state.get("last_run_id")
        if db_path and db_path.exists():
            con = sqlite3.connect(str(db_path))
            con.row_factory = sqlite3.Row
            cs_row = con.execute(
                "SELECT status, applied_run_id FROM changeset WHERE changeset_id=?;",
                (cs_id,),
            ).fetchone()
            undo_row = con.execute(
                "SELECT undo_id, status FROM undo_record WHERE changeset_id=? ORDER BY created_at DESC LIMIT 1;",
                (cs_id,),
            ).fetchone()
            lock_row = con.execute(
                "SELECT locked_by, lease_until FROM workspace_lock WHERE project_id=? AND workspace_id=? AND lock_name='apply_undo';",
                (state["project_id"], state["workspace_id"]),
            ).fetchone()
            proof = {
                "changeset_status": cs_row["status"] if cs_row else None,
                "undo_status": undo_row["status"] if undo_row else None,
                "undo_id": undo_row["undo_id"] if undo_row else None,
                "workspace_lock_locked_by": lock_row["locked_by"] if lock_row else None,
                "workspace_lock_lease_until": lock_row["lease_until"] if lock_row else None,
            }
            _write_json(db_dir / f"changeset_{cs_id}_proof.json", proof)
            con.close()
            if not cs_row or cs_row["status"] != "undone":
                _write_json(out_dir / "gate_report.json", report)
                return 1
            if not undo_row or undo_row["status"] != "applied":
                _write_json(out_dir / "gate_report.json", report)
                return 1
            if lock_row and (lock_row["locked_by"] is not None or lock_row["lease_until"] is not None):
                _write_json(out_dir / "gate_report.json", report)
                return 1

    if should_run("G11_CACHE"):
        if not state.get("activation_cache_enabled", False):
            record("G11_CACHE", "skipped", 200, {"skipped": True, "reason": "activation_cache_disabled"})
        else:
            body = {
                "project_id": state["project_id"],
                "workspace_id": state["workspace_id"],
                "model_id": "local",
                "cache_type": "kv_cache",
                "basis": {"kind": "policy_digest", "value": "sha256:demo"},
                "ttl_seconds": 60,
                "invalidation_policy": {},
            }
            headers["Idempotency-Key"] = f"gate-cache-{run_ts}"
            status, payload, raw_text, resp_headers = _request("POST", f"{base}/v2/cache_artifacts", body=body, headers=headers)
            record("G11_CACHE", "create_cache", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1
            artifact_id = payload.get("data", {}).get("artifact", {}).get("artifact_id")

            status, payload, raw_text, resp_headers = _request(
                "GET",
                f"{base}/v2/cache_artifacts?project_id={state['project_id']}&workspace_id={state['workspace_id']}",
                headers=headers,
            )
            record("G11_CACHE", "list_cache", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1

            status, payload, raw_text, resp_headers = _request("GET", f"{base}/v2/cache_artifacts/{artifact_id}", headers=headers)
            record("G11_CACHE", "get_cache", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1

            status, payload, raw_text, resp_headers = _request("DELETE", f"{base}/v2/cache_artifacts/{artifact_id}", headers=headers)
            record("G11_CACHE", "delete_cache", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1
            if db_path and db_path.exists():
                con = sqlite3.connect(str(db_path))
                con.row_factory = sqlite3.Row
                row = con.execute(
                    "SELECT artifact_id, status FROM cache_artifact WHERE artifact_id=?;",
                    (artifact_id,),
                ).fetchone()
                con.close()
                proof = {"artifact_id": artifact_id, "status": row["status"] if row else None}
                _write_json(db_dir / f"cache_{artifact_id}_status.json", proof)
                if not row or row["status"] != "deleted":
                    _write_json(out_dir / "gate_report.json", report)
                    return 1

    if should_run("G12_REPLAY"):
        if not state.get("activation_cache_enabled", False):
            record("G12_REPLAY", "skipped", 200, {"skipped": True, "reason": "activation_cache_disabled"})
        else:
            if not state.get("last_run_id"):
                _write_json(out_dir / "gate_report.json", report)
                return 1
            body = {
                "project_id": state["project_id"],
                "workspace_id": state["workspace_id"],
                "basis": {"type": "run_id", "value": state["last_run_id"]},
                "include": {"items": True, "cards": True, "contextpacks": True, "cache_refs": True},
            }
            headers["Idempotency-Key"] = f"gate-replay-{run_ts}"
            status, payload, raw_text, resp_headers = _request("POST", f"{base}/v2/replay", body=body, headers=headers)
            record("G12_REPLAY", "create_replay", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1
            snapshot_id = payload.get("data", {}).get("snapshot", {}).get("snapshot_id")

            status, payload, raw_text, resp_headers = _request("GET", f"{base}/v2/replay/{snapshot_id}", headers=headers)
            record("G12_REPLAY", "get_replay", status, payload, raw_text, resp_headers)
            if status != 200:
                _write_json(out_dir / "gate_report.json", report)
                return 1

    if should_run("G13_CAPSULE"):
        body = {
            "project_id": state["project_id"],
            "workspace_id": state["workspace_id"],
            "include": {"sources": False, "indexes": False, "cache": False, "replay": False},
            "security": {"signed": False, "encrypted": False},
            "format_version": "v1_zip",
        }
        headers["Idempotency-Key"] = f"gate-export-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/capsules/export", body=body, headers=headers)
        record("G13_CAPSULE", "export_capsule", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        export_payload = payload
        capsule_path = export_payload.get("data", {}).get("capsule_path")

        body = {
            "capsule_path": capsule_path,
            "conflict_policy": "rename",
            "security": {"verify_signature": False, "decrypt": False},
        }
        headers["Idempotency-Key"] = f"gate-import-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/capsules/import", body=body, headers=headers)
        record("G13_CAPSULE", "import_capsule", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1
        manifest_digest = export_payload.get("data", {}).get("manifest_digest")
        capsule_file = Path(capsule_path) if capsule_path else None
        if not manifest_digest or not capsule_file or not capsule_file.exists():
            _write_json(out_dir / "gate_report.json", report)
            return 1
        capsule_hash = hashlib.sha256(capsule_file.read_bytes()).hexdigest()
        _write_json(
            fs_dir / "capsule_manifest_digest.json",
            {
                "capsule_path": capsule_path,
                "manifest_digest": manifest_digest,
                "file_sha256": capsule_hash,
            },
        )

        conflict_body = {
            "capsule_path": capsule_path,
            "conflict_policy": "reject",
            "security": {"verify_signature": False, "decrypt": False},
        }
        headers["Idempotency-Key"] = f"gate-import-conflict-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/capsules/import", body=conflict_body, headers=headers)
        record("G13_CAPSULE", "import_conflict", status, payload, raw_text, resp_headers)
        error_code = (payload.get("error") or {}).get("code")
        if status != 409 or error_code != "UMK_ERR_CONFLICT":
            _write_json(out_dir / "gate_report.json", report)
            return 1
        _write_json(
            fs_dir / "capsule_conflict.json",
            {
                "capsule_path": capsule_path,
                "status": status,
                "error_code": error_code,
                "error": payload.get("error"),
            },
        )

    if should_run("G14_EVAL"):
        body = {"project_id": state["project_id"], "workspace_id": state["workspace_id"], "k": 10}
        headers["Idempotency-Key"] = f"gate-eval-search-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/evaluations/search", body=body, headers=headers)
        record("G14_EVAL", "eval_search", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

        body = {"project_id": state["project_id"], "workspace_id": state["workspace_id"]}
        headers["Idempotency-Key"] = f"gate-eval-context-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/evaluations/contextpack", body=body, headers=headers)
        record("G14_EVAL", "eval_contextpack", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

        headers["Idempotency-Key"] = f"gate-eval-write-{run_ts}"
        status, payload, raw_text, resp_headers = _request("POST", f"{base}/v1/evaluations/write_quality", body=body, headers=headers)
        record("G14_EVAL", "eval_write_quality", status, payload, raw_text, resp_headers)
        if status != 200:
            _write_json(out_dir / "gate_report.json", report)
            return 1

    if db_path and db_path.exists():
        con = sqlite3.connect(str(db_path))
        con.row_factory = sqlite3.Row
        desired_types = ["search", "contextpack", "write_quality"]
        rows = con.execute(
            "SELECT eval_type, COUNT(*) AS cnt FROM eval_result WHERE project_id=? AND workspace_id=? AND eval_type IN (?,?,?) GROUP BY eval_type;",
            (state["project_id"], state["workspace_id"], *desired_types),
        ).fetchall()
        con.close()
        counts = {row["eval_type"]: row["cnt"] for row in rows}
        proof = {eval_type: counts.get(eval_type, 0) for eval_type in desired_types}
        _write_json(db_dir / "eval_results.json", proof)
        if any(count == 0 for count in proof.values()):
            _write_json(out_dir / "gate_report.json", report)
            return 1

    _write_json(out_dir / "gate_report.json", report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
