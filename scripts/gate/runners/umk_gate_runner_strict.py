#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
UMK Python Gate Runner (STRICT, Contract-Locked)
- Enforces Contract Lock Addendum v1.0 in --strict mode:
  - EnvelopeBase required keys
  - Error code semantics (UMK_ERR_NOT_ENABLED, UMK_ERR_CONFLICT, etc.)
  - Search debug.degraded semantics
  - Capsule DTO canonical fields + merge non-overwrite rule (draft changeset)
  - ChangeSet.diff locked structure
  - workspace_lock enforcement (if table present; strict requires it)

Outputs evidence to out_dir:
  gate_report.json, env.json, responses/, db/, fs/, tmp/

Note:
- Requires server UMK_ROOT to match --umk-root for filesystem checks.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import hashlib
import json
import os
import pathlib
import random
import sqlite3
import sys
import time
import traceback
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


# -------------------------
# Utilities
# -------------------------

def utc_ts() -> str:
    return dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")

def iso_utc_now() -> str:
    return dt.datetime.utcnow().replace(tzinfo=dt.timezone.utc).isoformat().replace("+00:00", "Z")

def sha256_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def sha256_file(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()

def ensure_dir(p: pathlib.Path) -> None:
    p.mkdir(parents=True, exist_ok=True)

def json_dump(path: pathlib.Path, obj: Any) -> None:
    path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")

def json_load(path: pathlib.Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))

def short(s: str, n: int = 400) -> str:
    s = s.replace("\n", "\\n")
    return s if len(s) <= n else s[:n] + "..."

def is_2xx(code: int) -> bool:
    return 200 <= code < 300

def is_4xx(code: int) -> bool:
    return 400 <= code < 500

def is_5xx(code: int) -> bool:
    return 500 <= code < 600


# -------------------------
# Artifacts
# -------------------------

@dataclass
class ArtifactPaths:
    out_dir: pathlib.Path
    responses: pathlib.Path
    db: pathlib.Path
    fs: pathlib.Path
    tmp: pathlib.Path

    def init(self) -> None:
        ensure_dir(self.out_dir)
        ensure_dir(self.responses)
        ensure_dir(self.db)
        ensure_dir(self.fs)
        ensure_dir(self.tmp)

def write_env(paths: ArtifactPaths, base_url: str, umk_root: str, db_path: str) -> None:
    json_dump(paths.out_dir / "env.json", {
        "run_ts": utc_ts(),
        "base_url": base_url,
        "umk_root": umk_root,
        "db_path": db_path,
        "python": sys.version,
        "platform": sys.platform,
    })


# -------------------------
# HTTP Client (stdlib)
# -------------------------

@dataclass
class HttpResponse:
    status: int
    headers: Dict[str, str]
    body_bytes: bytes
    json_obj: Optional[Dict[str, Any]]

    def envelope_request_id(self) -> str:
        if self.json_obj and isinstance(self.json_obj.get("request_id"), str):
            return self.json_obj["request_id"]
        return ""

    def envelope_has_shape(self) -> bool:
        if not self.json_obj or not isinstance(self.json_obj, dict):
            return False
        return "request_id" in self.json_obj and "data" in self.json_obj and "error" in self.json_obj

    def error_obj(self) -> Dict[str, Any]:
        if self.json_obj and isinstance(self.json_obj.get("error"), dict):
            return self.json_obj["error"]
        return {}

    def error_code(self) -> str:
        return str(self.error_obj().get("code", ""))

    def error_message(self) -> str:
        return str(self.error_obj().get("message", ""))

    def data(self) -> Dict[str, Any]:
        if self.json_obj and isinstance(self.json_obj.get("data"), dict):
            return self.json_obj["data"]
        return {}

class HttpClient:
    def __init__(self, base_url: str, paths: ArtifactPaths, timeout_sec: int = 30):
        self.base_url = base_url.rstrip("/")
        self.paths = paths
        self.timeout_sec = timeout_sec

    def _request_id(self) -> str:
        return f"gate-{utc_ts()}-{random.randint(1000,9999)}"

    def get(self, gate: str, name: str, path_with_query: str) -> HttpResponse:
        url = self.base_url + path_with_query
        req_id = self._request_id()
        req = urllib.request.Request(url, method="GET", headers={"X-Request-Id": req_id})
        return self._do_request(gate, name, req, body=None)

    def post(self, gate: str, name: str, path: str, body: Dict[str, Any],
             idempotency_key: Optional[str] = None) -> HttpResponse:
        url = self.base_url + path
        req_id = self._request_id()
        headers = {"Content-Type": "application/json", "X-Request-Id": req_id}
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(url, method="POST", headers=headers, data=data)
        return self._do_request(gate, name, req, body=data)

    def _do_request(self, gate: str, name: str, req: urllib.request.Request, body: Optional[bytes]) -> HttpResponse:
        (self.paths.responses / f"{gate}_{name}_request.json").write_bytes(body or b"")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                status = resp.getcode()
                headers = {k.lower(): v for k, v in resp.headers.items()}
                b = resp.read()
        except urllib.error.HTTPError as e:
            status = e.code
            headers = {k.lower(): v for k, v in (e.headers.items() if e.headers else [])}
            b = e.read() if hasattr(e, "read") else b""
        except Exception as e:
            (self.paths.responses / f"{gate}_{name}_exception.txt").write_text(
                "".join(traceback.format_exception(e)), encoding="utf-8"
            )
            raise

        (self.paths.responses / f"{gate}_{name}_response.json").write_bytes(b)

        js = None
        try:
            js = json.loads(b.decode("utf-8")) if b else None
        except Exception:
            js = None

        return HttpResponse(status=status, headers=headers, body_bytes=b, json_obj=js)


# -------------------------
# DB Helper
# -------------------------

class Db:
    def __init__(self, db_path: pathlib.Path, paths: ArtifactPaths):
        self.db_path = db_path
        self.paths = paths

    def connect(self) -> sqlite3.Connection:
        con = sqlite3.connect(str(self.db_path))
        con.row_factory = sqlite3.Row
        return con

    def pragma(self) -> Dict[str, Any]:
        with self.connect() as con:
            cur = con.cursor()
            journal = cur.execute("PRAGMA journal_mode;").fetchone()[0]
            fk = cur.execute("PRAGMA foreign_keys;").fetchone()[0]
            return {"journal_mode": journal, "foreign_keys": fk}

    def table_exists(self, name: str) -> bool:
        with self.connect() as con:
            cur = con.cursor()
            row = cur.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?;", (name,)).fetchone()
            return bool(row)

    def query_rows(self, sql: str, args: Tuple[Any, ...] = ()) -> List[sqlite3.Row]:
        with self.connect() as con:
            cur = con.cursor()
            return cur.execute(sql, args).fetchall()

    def query_scalar(self, sql: str, args: Tuple[Any, ...] = ()) -> Any:
        rows = self.query_rows(sql, args)
        return rows[0][0] if rows else None

    def try_exec(self, sql: str, args: Tuple[Any, ...] = ()) -> Tuple[bool, str]:
        try:
            with self.connect() as con:
                con.execute(sql, args)
                con.commit()
            return True, "ok"
        except Exception as e:
            return False, str(e)

    def save_json(self, name: str, obj: Any) -> None:
        json_dump(self.paths.db / name, obj)


# -------------------------
# Gate Report
# -------------------------

@dataclass
class GateResult:
    gate_id: str
    status: str  # PASS/FAIL/SKIP
    note: str
    details: Dict[str, Any]

class GateReport:
    def __init__(self, out_dir: pathlib.Path):
        self.path = out_dir / "gate_report.json"
        self.doc = {"run_ts": utc_ts(), "results": []}

    def add(self, r: GateResult) -> None:
        self.doc["results"].append({
            "gate_id": r.gate_id,
            "status": r.status,
            "note": r.note,
            "details": r.details,
        })
        self.path.write_text(json.dumps(self.doc, ensure_ascii=False, indent=2), encoding="utf-8")


# -------------------------
# Runner State
# -------------------------

@dataclass
class GateState:
    policy_general: str = "policy_gate_general"
    policy_coding: str = "policy_gate_coding"
    policy_novel: str = "policy_gate_novel"
    project_id: str = ""
    ws_coding: str = ""
    ws_novel: str = ""
    source_id_coding: str = ""
    ctx_id_coding: str = ""
    ctx_digest_coding: str = ""
    run_id_memorize: str = ""
    capsule_path: str = ""

    cap_vector: bool = False
    cap_hybrid: bool = True
    cap_graph: bool = False
    cap_temporal: bool = False
    cap_scheduler: bool = False
    cap_metrics: bool = True
    cap_activation_cache: bool = False

    def to_json(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    @staticmethod
    def from_json(d: Dict[str, Any]) -> "GateState":
        return GateState(**d)

def save_state(paths: ArtifactPaths, state: GateState) -> None:
    json_dump(paths.tmp / "gate_state.json", state.to_json())

def load_state(paths: ArtifactPaths) -> GateState:
    p = paths.tmp / "gate_state.json"
    if not p.exists():
        return GateState()
    return GateState.from_json(json_load(p))


# -------------------------
# Fixtures
# -------------------------

FIX_CODING_DOC = """# Coding Fixture
Function: FOO_FUNC(x: int) -> int
Location: src/app/main.py:42
ErrorCode: E1234
Build:
- pytest -q
Notes:
FOO_FUNC should return 123 when x=1.
"""

FIX_STACKTRACE = """Traceback (most recent call last):
  File "src/app/main.py", line 42, in FOO_FUNC
    raise ValueError("E1234: bad input")
ValueError: E1234: bad input
"""


# -------------------------
# Failures
# -------------------------

class GateFailure(Exception):
    pass


# -------------------------
# Runner
# -------------------------

class Runner:
    def __init__(self, base_url: str, umk_root: pathlib.Path, out_dir: pathlib.Path,
                 strict: bool, continue_on_fail: bool, timeout_sec: int):
        self.paths = ArtifactPaths(
            out_dir=out_dir,
            responses=out_dir / "responses",
            db=out_dir / "db",
            fs=out_dir / "fs",
            tmp=out_dir / "tmp",
        )
        self.paths.init()

        self.strict = strict
        self.continue_on_fail = continue_on_fail

        self.http = HttpClient(base_url=base_url, paths=self.paths, timeout_sec=timeout_sec)

        self.umk_root = umk_root
        self.db_path = umk_root / "db" / "umk.sqlite3"
        self.db = Db(self.db_path, self.paths)

        self.report = GateReport(out_dir=self.paths.out_dir)
        self.state = load_state(self.paths)

        write_env(self.paths, base_url=base_url, umk_root=str(umk_root), db_path=str(self.db_path))

    # -------------------------
    # Assertion helpers
    # -------------------------

    def _assert_envelope(self, resp: HttpResponse, gate: str, step: str) -> None:
        if not resp.envelope_has_shape():
            raise GateFailure(f"{gate}:{step} missing envelope keys (request_id,data,error)")
        if self.strict and not resp.envelope_request_id():
            raise GateFailure(f"{gate}:{step} missing request_id")

        # on success: error must be {}
        if is_2xx(resp.status):
            if resp.json_obj and isinstance(resp.json_obj.get("error"), dict) and resp.json_obj["error"] != {}:
                raise GateFailure(f"{gate}:{step} success but error is non-empty")

        # on error: data must be {}
        if not is_2xx(resp.status):
            if resp.json_obj and isinstance(resp.json_obj.get("data"), dict) and resp.json_obj["data"] != {}:
                raise GateFailure(f"{gate}:{step} error but data is non-empty")

    def _assert_2xx(self, resp: HttpResponse, gate: str, step: str) -> None:
        self._assert_envelope(resp, gate, step)
        if not is_2xx(resp.status):
            raise GateFailure(f"{gate}:{step} expected 2xx got {resp.status} "
                              f"err={resp.error_code()} msg={resp.error_message()} "
                              f"body={short(resp.body_bytes.decode('utf-8','replace'))}")

    def _assert_status(self, resp: HttpResponse, expected: int, gate: str, step: str, code: Optional[str] = None) -> None:
        self._assert_envelope(resp, gate, step)
        if resp.status != expected:
            raise GateFailure(f"{gate}:{step} expected {expected} got {resp.status} "
                              f"err={resp.error_code()} msg={resp.error_message()} "
                              f"body={short(resp.body_bytes.decode('utf-8','replace'))}")
        if self.strict and code is not None and resp.error_code() != code:
            raise GateFailure(f"{gate}:{step} expected error.code={code} got {resp.error_code()}")

    def _canonical_state_file(self, workspace_id: str) -> pathlib.Path:
        if not self.state.project_id:
            raise GateFailure("project_id missing in runner state")
        return self.umk_root / "canonical" / "projects" / self.state.project_id / "workspaces" / workspace_id / "state" / "current_state.json"

    def _save_fs_hash(self, gate: str, label: str, path: pathlib.Path) -> None:
        if not path.exists():
            json_dump(self.paths.fs / f"{gate}_{label}.json", {"exists": False, "path": str(path)})
            return
        json_dump(self.paths.fs / f"{gate}_{label}.json", {"exists": True, "path": str(path), "sha256": sha256_file(path), "bytes": path.stat().st_size})

    def _workspace_lock_checks(self, run_id: str, gate: str, step: str) -> None:
        # Strict requires workspace_lock table and either run_event OR lock details in API data
        if not self.db.table_exists("workspace_lock"):
            raise GateFailure(f"{gate}:{step} strict requires workspace_lock table (missing)")

        rows = self.db.query_rows(
            "SELECT locked_by, lease_until FROM workspace_lock WHERE project_id=? AND workspace_id=? AND lock_name='apply_undo';",
            (self.state.project_id, self.state.ws_coding),
        )
        if not rows:
            raise GateFailure(f"{gate}:{step} workspace_lock row missing for apply_undo")

        # If run_event exists, require acquire/release events
        if self.db.table_exists("run_event"):
            ev = self.db.query_rows(
                "SELECT event FROM run_event WHERE run_id=? AND event IN ('LOCK_ACQUIRE','LOCK_RELEASE');",
                (run_id,),
            )
            evs = {r["event"] for r in ev}
            if "LOCK_ACQUIRE" not in evs or "LOCK_RELEASE" not in evs:
                raise GateFailure(f"{gate}:{step} missing run_event LOCK_ACQUIRE/LOCK_RELEASE for run_id={run_id}")

    # -------------------------
    # Gate report helpers
    # -------------------------

    def _pass(self, gate_id: str, note: str, details: Dict[str, Any]) -> None:
        self.report.add(GateResult(gate_id, "PASS", note, details))

    def _fail(self, gate_id: str, note: str, details: Dict[str, Any]) -> None:
        self.report.add(GateResult(gate_id, "FAIL", note, details))
        if not self.continue_on_fail:
            raise GateFailure(note)

    def _skip(self, gate_id: str, note: str, details: Dict[str, Any]) -> None:
        self.report.add(GateResult(gate_id, "SKIP", note, details))

    # -------------------------
    # Run all
    # -------------------------

    def run_all(self) -> None:
        gates = [
            self.g0_bootstrap,
            self.g1_ingest_evidence,
            self.g2_retrieval_strict,
            self.g3_contextpack_strict,
            self.g4_governance_strict,
            self.g5_changeset_apply_undo_strict,
            self.g6_capsule_strict,
            self.g7_scheduler_async_ingest,
            self.g8_cache_replay_optional,
            self.g9_eval_observability_strict,
            self.g10_security_minimal,
        ]
        for g in gates:
            try:
                g()
                save_state(self.paths, self.state)
            except GateFailure as e:
                self._fail(g.__name__, str(e), {"exception": str(e)})
            except Exception as e:
                self._fail(g.__name__, "unexpected exception", {"exception": str(e), "trace": traceback.format_exc()})

    # -------------------------
    # G0
    # -------------------------

    def g0_bootstrap(self) -> None:
        gate = "G0"
        h = self.http.get(gate, "health", "/v1/health")
        self._assert_2xx(h, gate, "health")

        cap = self.http.get(gate, "capabilities", "/v1/capabilities")
        self._assert_2xx(cap, gate, "capabilities")

        feats = cap.data().get("features", {})
        self.state.cap_vector = bool(feats.get("vector_search", False))
        self.state.cap_hybrid = bool(feats.get("hybrid_search", True))
        self.state.cap_graph = bool(feats.get("graph", False))
        self.state.cap_temporal = bool(feats.get("temporal", False))
        self.state.cap_scheduler = bool(feats.get("scheduler", False))
        self.state.cap_metrics = bool(feats.get("metrics", True))
        self.state.cap_activation_cache = bool(feats.get("activation_cache", False))

        if not self.db_path.exists():
            raise GateFailure(f"{gate}: DB missing at {self.db_path}")
        pr = self.db.pragma()
        self.db.save_json(f"{gate}_db_pragmas.json", pr)
        if str(pr.get("journal_mode", "")).lower() != "wal":
            raise GateFailure("PRAGMA journal_mode must be WAL")
        if int(pr.get("foreign_keys", 0)) != 1:
            raise GateFailure("PRAGMA foreign_keys must be ON")

        # upsert policies
        for pid, mode in [
            (self.state.policy_general, "general"),
            (self.state.policy_coding, "coding"),
            (self.state.policy_novel, "novel"),
        ]:
            r = self.http.post(gate, f"policy_{pid}", "/v1/policies", {
                "policy_id": pid,
                "version": "1.0",
                "content": {"pack": {"name": pid, "mode": mode}, "notes": "gate policy"},
            })
            self._assert_2xx(r, gate, f"policy_{pid}")

        pj = self.http.post(gate, "create_project", "/v1/projects", {
            "name": "UMK Gate Project",
            "domain": "general",
            "default_policy_id": self.state.policy_general,
        })
        self._assert_2xx(pj, gate, "create_project")
        self.state.project_id = pj.data().get("project_id", "")
        if not self.state.project_id:
            raise GateFailure("missing project_id")

        def create_ws(name: str, policy_id: str) -> str:
            w = self.http.post(gate, f"ws_{name}", f"/v1/projects/{self.state.project_id}/workspaces", {
                "name": name,
                "mode": "interactive",
                "branch_label": None,
                "default_policy_id": policy_id,
            })
            self._assert_2xx(w, gate, f"ws_{name}")
            wsid = w.data().get("workspace_id", "")
            if not wsid:
                raise GateFailure(f"missing workspace_id for {name}")
            return wsid

        self.state.ws_coding = create_ws("ws_coding_gate", self.state.policy_coding)
        self.state.ws_novel = create_ws("ws_novel_gate", self.state.policy_novel)

        # canonical init
        s1 = self._canonical_state_file(self.state.ws_coding)
        s2 = self._canonical_state_file(self.state.ws_novel)
        if not s1.exists() or not s2.exists():
            raise GateFailure("workspace create must initialize canonical state/current_state.json")

        self._pass(f"{gate}-001", "bootstrap ok", {
            "project_id": self.state.project_id,
            "ws_coding": self.state.ws_coding,
            "ws_novel": self.state.ws_novel,
            "capabilities": feats,
        })

    # -------------------------
    # G1
    # -------------------------

    def g1_ingest_evidence(self) -> None:
        gate = "G1"
        s = self.http.post(gate, "add_source", "/v1/sources", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "type": "text",
            "uri": "fixtures/coding_doc.md",
            "title": "coding_doc",
            "content_text": FIX_CODING_DOC,
        })
        self._assert_2xx(s, gate, "add_source")
        self.state.source_id_coding = s.data().get("source_id", "")
        if not self.state.source_id_coding:
            raise GateFailure("missing source_id")

        ing = self.http.post(gate, "ingest_sync", f"/v1/sources/{self.state.source_id_coding}/ingest", {
            "options": {"max_chars": 2400, "overlap_chars": 200, "language_hint": "auto"},
            "async": False,
        })
        self._assert_2xx(ing, gate, "ingest_sync")
        st = ing.data().get("status", "")
        if st not in ("succeeded", "queued", "failed"):
            raise GateFailure(f"unexpected ingest status: {st}")

        # source freeze directory
        src_dir = self.umk_root / "sources" / self.state.source_id_coding
        if not (src_dir.exists() and (src_dir / "manifest.json").exists()):
            raise GateFailure("source must be frozen with manifest.json under UMK_ROOT/sources/{source_id}")

        # chunks
        q = urllib.parse.urlencode({
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "source_id": self.state.source_id_coding,
            "limit": 50,
        })
        chunks = []
        for _ in range(20):
            lst = self.http.get(gate, "list_chunks", f"/v1/chunks?{q}")
            self._assert_2xx(lst, gate, "list_chunks")
            items = lst.data().get("items", [])
            if isinstance(items, list) and items:
                chunks = items
                break
            time.sleep(0.5)
        if not chunks:
            raise GateFailure("expected chunks after ingest")

        # immutability checks (DB triggers)
        ok_u, _ = self.db.try_exec("UPDATE evidence_chunk SET token_estimate=token_estimate+1 WHERE source_id=? LIMIT 1;", (self.state.source_id_coding,))
        ok_d, _ = self.db.try_exec("DELETE FROM evidence_chunk WHERE source_id=? LIMIT 1;", (self.state.source_id_coding,))
        if ok_u or ok_d:
            raise GateFailure("evidence_chunk must be immutable (UPDATE/DELETE must fail)")

        # lex search hit
        sr = self.http.post(gate, "search_lex", "/v1/search", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "query": "FOO_FUNC",
            "filters": {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None},
            "options": {"mode": "lex", "top_k": 5, "include_debug": True},
        })
        self._assert_2xx(sr, gate, "search_lex")
        if not sr.data().get("results", []):
            raise GateFailure("lex search returned 0 results")

        self._pass(f"{gate}-001", "ingest+evidence ok", {"source_id": self.state.source_id_coding, "chunks": len(chunks)})

    # -------------------------
    # G2 (STRICT)
    # -------------------------

    def g2_retrieval_strict(self) -> None:
        gate = "G2"
        # isolation
        iso = self.http.post(gate, "isolation", "/v1/search", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_novel,
            "query": "FOO_FUNC",
            "filters": {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None},
            "options": {"mode": "lex", "top_k": 5, "include_debug": True},
        })
        self._assert_2xx(iso, gate, "isolation")
        if iso.data().get("results"):
            raise GateFailure("workspace isolation failed (novel hit coding content)")

        # hybrid: if vector disabled => must include debug.degraded and reason code
        hy = self.http.post(gate, "hybrid", "/v1/search", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "query": "FOO_FUNC",
            "filters": {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None},
            "options": {"mode": "hybrid", "top_k": 5, "include_debug": True},
        })
        self._assert_2xx(hy, gate, "hybrid")

        dbg = hy.data().get("debug", {})
        if self.strict:
            if not isinstance(dbg, dict):
                raise GateFailure("search must include data.debug when include_debug=true")
            if not self.state.cap_vector:
                if dbg.get("degraded") is not True:
                    raise GateFailure("hybrid with vector disabled must set debug.degraded=true")
                reasons = dbg.get("degraded_reasons", [])
                codes = [r.get("code") for r in reasons if isinstance(r, dict)]
                if "VECTOR_DISABLED_FALLBACK_TO_LEX" not in codes:
                    raise GateFailure("missing degraded reason VECTOR_DISABLED_FALLBACK_TO_LEX")

        # vector-only: if vector disabled => 501 UMK_ERR_NOT_ENABLED
        vr = self.http.post(gate, "vector", "/v1/search", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "query": "FOO_FUNC",
            "filters": {"object_types": ["chunk"], "kinds": [], "scope": None, "time": None},
            "options": {"mode": "vector", "top_k": 5, "include_debug": True},
        })
        if not self.state.cap_vector:
            self._assert_status(vr, 501, gate, "vector_not_enabled", code="UMK_ERR_NOT_ENABLED")
        else:
            self._assert_2xx(vr, gate, "vector_enabled")

        self._pass(f"{gate}-001", "retrieval strict ok", {"vector_enabled": self.state.cap_vector})

    # -------------------------
    # G3 (STRICT)
    # -------------------------

    def g3_contextpack_strict(self) -> None:
        gate = "G3"
        body = {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "task": {"mode": "coding", "instruction": "Use evidence reproducibly.", "constraints": [], "tooling_needed": True},
            "query": "FOO_FUNC",
            "policy_id": self.state.policy_coding,
            "budget": {"max_tokens": 1200},
            "options": {"deep_retrieve": {"enabled": False, "max_rounds": 2}, "graph_expand": {"enabled": False, "hops": 1}},
        }
        r1 = self.http.post(gate, "ctx1", "/v1/contextpacks", body)
        self._assert_2xx(r1, gate, "ctx1")

        d = r1.data()
        for k in ("run_id", "contextpack_id", "digest", "report"):
            if not d.get(k):
                raise GateFailure(f"contextpack response missing {k}")

        rep = d.get("report", {})
        for k in ("policy_digest", "budget", "selected", "trimmed", "degraded", "degraded_reasons", "token_estimator_version"):
            if k not in rep:
                raise GateFailure(f"contextpack.report missing key: {k}")

        self.state.ctx_id_coding = d["contextpack_id"]
        self.state.ctx_digest_coding = d["digest"]

        # digest stability
        r2 = self.http.post(gate, "ctx2", "/v1/contextpacks", body)
        self._assert_2xx(r2, gate, "ctx2")
        if r2.data().get("digest") != self.state.ctx_digest_coding:
            raise GateFailure("contextpack digest drift")

        # budget exceed must fail
        big = "X" * 20000
        bad = dict(body)
        bad["task"] = {"mode": "coding", "instruction": "test", "constraints": [big], "tooling_needed": True}
        bad["budget"] = {"max_tokens": 256}
        rb = self.http.post(gate, "ctx_budget_fail", "/v1/contextpacks", bad)
        if is_2xx(rb.status):
            raise GateFailure("budget exceed unexpectedly succeeded")
        if self.strict and rb.error_code() not in ("UMK_ERR_VALIDATION", "UMK_ERR_CONFLICT"):
            raise GateFailure(f"budget exceed error.code must be UMK_ERR_VALIDATION/UMK_ERR_CONFLICT, got {rb.error_code()}")

        self._pass(f"{gate}-001", "contextpack strict ok", {"contextpack_id": self.state.ctx_id_coding, "digest": self.state.ctx_digest_coding})

    # -------------------------
    # G4 (STRICT)
    # -------------------------

    def g4_governance_strict(self) -> None:
        gate = "G4"
        state_file = self._canonical_state_file(self.state.ws_coding)
        h0 = sha256_file(state_file)

        r = self.http.post(gate, "memorize", "/v1/memorize", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "inputs": {"source_ids": [self.state.source_id_coding], "chunk_ids": [], "messages": [{"role": "user", "content": "Remember FOO_FUNC and E1234."}]},
            "policy_id": self.state.policy_coding,
            "dry_run": True,
            "async": False,
        })
        self._assert_2xx(r, gate, "memorize")
        run_id = r.data().get("run_id", "")
        if not run_id:
            raise GateFailure("memorize must return run_id")
        self.state.run_id_memorize = run_id

        # canonical must not change
        h1 = sha256_file(state_file)
        if h1 != h0:
            raise GateFailure("dry_run memorize changed canonical state file")

        # decisions constraints
        decisions = r.data().get("decisions", [])
        if not isinstance(decisions, list) or not decisions:
            raise GateFailure("memorize must return non-empty decisions")
        for dec in decisions:
            if not str(dec.get("reason", "")).strip():
                raise GateFailure("decision.reason empty")
            ev = dec.get("evidence_refs", [])
            if not isinstance(ev, list) or (len(ev) == 0 and dec.get("candidate", {}).get("origin") != "system"):
                raise GateFailure("decision must include evidence_refs")

        self._pass(f"{gate}-001", "governance strict ok", {"run_id": run_id, "decisions": len(decisions)})

    # -------------------------
    # G5 (STRICT)
    # -------------------------

    def g5_changeset_apply_undo_strict(self) -> None:
        gate = "G5"
        state_file = self._canonical_state_file(self.state.ws_coding)
        h0 = sha256_file(state_file)

        # create changeset with locked diff
        cur = {}
        try:
            cur = json.loads(state_file.read_text(encoding="utf-8") or "{}")
        except Exception:
            cur = {}
        cur["gate_marker"] = "G5_APPLIED"
        cur["gate_ts"] = iso_utc_now()

        cs = self.http.post(gate, "create_cs", "/v1/changesets", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "summary": "G5 apply/undo test",
            "diff": {
                "file_ops": [{"op": "write", "path": "state/current_state.json", "content_json": cur}],
                "db_ops": [{"op": "note", "key": "gate", "value": "G5"}],
                "base_state_digest": None
            }
        })
        self._assert_2xx(cs, gate, "create_cs")
        cs_id = cs.data().get("changeset_id", "")
        if not cs_id:
            raise GateFailure("create changeset must return changeset_id")

        # apply: strict requires run_id and digest fields
        ap = self.http.post(gate, "apply", f"/v1/changesets/{cs_id}/apply", {})
        self._assert_2xx(ap, gate, "apply")
        apd = ap.data()
        for k in ("run_id", "changeset_id", "status"):
            if not apd.get(k):
                raise GateFailure(f"apply response missing {k}")
        if apd.get("status") != "applied":
            raise GateFailure("apply must return status=applied")

        h1 = sha256_file(state_file)
        if h1 == h0:
            raise GateFailure("apply did not change canonical state file")

        if self.strict:
            self._workspace_lock_checks(run_id=str(apd["run_id"]), gate=gate, step="apply_lock")

        # undo: strict requires run_id
        un = self.http.post(gate, "undo", f"/v1/projects/{self.state.project_id}/workspaces/{self.state.ws_coding}/undo_last", {})
        self._assert_2xx(un, gate, "undo")
        und = un.data()
        if not und.get("run_id"):
            raise GateFailure("undo response missing run_id")

        h2 = sha256_file(state_file)
        if h2 != h0:
            raise GateFailure("undo_last did not restore canonical state file")

        if self.strict:
            self._workspace_lock_checks(run_id=str(und["run_id"]), gate=gate, step="undo_lock")

        # illegal path changeset must be rejected at apply
        bad = self.http.post(gate, "create_cs_bad", "/v1/changesets", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "summary": "illegal path",
            "diff": {"file_ops": [{"op": "write", "path": "../escape.json", "content_json": {"x": 1}}], "db_ops": []}
        })
        self._assert_2xx(bad, gate, "create_cs_bad")
        bid = bad.data().get("changeset_id", "")
        if not bid:
            raise GateFailure("bad changeset must return changeset_id")

        bad_apply = self.http.post(gate, "apply_bad", f"/v1/changesets/{bid}/apply", {})
        if is_2xx(bad_apply.status):
            raise GateFailure("illegal path apply unexpectedly succeeded")
        if self.strict and bad_apply.error_code() not in ("UMK_ERR_FORBIDDEN", "UMK_ERR_CONFLICT", "UMK_ERR_VALIDATION"):
            raise GateFailure(f"illegal path apply wrong error.code: {bad_apply.error_code()}")

        self._pass(f"{gate}-001", "changeset strict ok", {"changeset_id": cs_id})

    # -------------------------
    # G6 (STRICT Capsule)
    # -------------------------

    def g6_capsule_strict(self) -> None:
        gate = "G6"
        # export canonical DTO only
        exp = self.http.post(gate, "export", "/v1/capsules/export", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "include": {"sources": True, "indexes": False, "cache": False, "replay": False},
            "security": {"signed": False, "encrypted": False},
            "format_version": "v1_zip"
        })
        self._assert_2xx(exp, gate, "export")
        cap_path = exp.data().get("capsule_path", "")
        if not cap_path:
            raise GateFailure("export response missing capsule_path")
        self.state.capsule_path = cap_path
        p = pathlib.Path(cap_path)
        if not p.exists():
            raise GateFailure(f"capsule file not found: {p}")

        # verify manifest & hashes
        with zipfile.ZipFile(str(p), "r") as z:
            if "manifest.json" not in z.namelist():
                raise GateFailure("capsule missing manifest.json")
            m = json.loads(z.read("manifest.json").decode("utf-8"))
            if m.get("format") != "UMK_CAPSULE":
                raise GateFailure("manifest.format must be UMK_CAPSULE")
            entries = m.get("entries", [])
            if not isinstance(entries, list) or len(entries) < 3:
                raise GateFailure("manifest.entries too small")
            for e in entries[:3]:
                data = z.read(e["path"])
                if sha256_bytes(data) != e["sha256"]:
                    raise GateFailure(f"manifest hash mismatch for {e['path']}")

        # import reject -> 409 conflict required in strict
        rej = self.http.post(gate, "import_reject", "/v1/capsules/import", {
            "capsule_path": cap_path,
            "conflict_policy": "reject",
            "security": {"verify_signature": False, "decrypt": False}
        })
        self._assert_status(rej, 409, gate, "import_reject", code="UMK_ERR_CONFLICT")

        # rename must succeed and return id_map
        ren = self.http.post(gate, "import_rename", "/v1/capsules/import", {
            "capsule_path": cap_path,
            "conflict_policy": "rename",
            "security": {"verify_signature": False, "decrypt": False}
        })
        self._assert_2xx(ren, gate, "import_rename")
        if "id_map" not in ren.data():
            raise GateFailure("import rename must return id_map")

        # merge must not overwrite canonical; must return merge_proposal.changeset_id OR conflict 409
        state_file = self._canonical_state_file(self.state.ws_coding)
        h_before = sha256_file(state_file)
        mg = self.http.post(gate, "import_merge", "/v1/capsules/import", {
            "capsule_path": cap_path,
            "conflict_policy": "merge",
            "security": {"verify_signature": False, "decrypt": False}
        })
        if is_2xx(mg.status):
            h_after = sha256_file(state_file)
            if h_after != h_before:
                raise GateFailure("merge import must not modify canonical directly")
            mp = mg.data().get("merge_proposal", {})
            csid = mp.get("changeset_id", "")
            if not csid:
                raise GateFailure("merge import must return merge_proposal.changeset_id")
        else:
            self._assert_status(mg, 409, gate, "import_merge_conflict", code="UMK_ERR_CONFLICT")

        self._pass(f"{gate}-001", "capsule strict ok", {"capsule_path": cap_path})

    # -------------------------
    # G7
    # -------------------------

    def g7_scheduler_async_ingest(self) -> None:
        gate = "G7"
        s = self.http.post(gate, "add_source_stack", "/v1/sources", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "type": "text",
            "uri": "fixtures/stacktrace.txt",
            "title": "stacktrace",
            "content_text": FIX_STACKTRACE,
        })
        self._assert_2xx(s, gate, "add_source_stack")
        sid = s.data().get("source_id", "")
        if not sid:
            raise GateFailure("missing stacktrace source_id")

        ing = self.http.post(gate, "ingest_async", f"/v1/sources/{sid}/ingest", {
            "options": {"max_chars": 2400, "overlap_chars": 200, "language_hint": "auto"},
            "async": True
        })
        self._assert_2xx(ing, gate, "ingest_async")

        d = ing.data()
        status = d.get("status", "")
        job_id = d.get("job_id", None)
        if self.state.cap_scheduler and status == "queued" and not job_id:
            raise GateFailure("scheduler enabled: ingest_async queued must return job_id")

        self._pass(f"{gate}-001", "scheduler ok", {"scheduler_enabled": self.state.cap_scheduler, "status": status, "job_id": job_id})

    # -------------------------
    # G8
    # -------------------------

    def g8_cache_replay_optional(self) -> None:
        gate = "G8"
        if not self.state.cap_activation_cache:
            self._skip(f"{gate}-000", "activation_cache disabled", {})
            return
        if not self.state.ctx_digest_coding:
            raise GateFailure("missing ctx_digest_coding")

        ca = self.http.post(gate, "cache_create", "/v2/cache_artifacts", {
            "project_id": self.state.project_id,
            "workspace_id": self.state.ws_coding,
            "model_id": "gate-model",
            "cache_type": "prefix_cache",
            "basis": {"kind": "contextpack_digest", "value": self.state.ctx_digest_coding},
            "ttl_seconds": 3600,
            "invalidation_policy": {"mode": "on_canonical_change"}
        })
        self._assert_2xx(ca, gate, "cache_create")
        art = ca.data().get("artifact", {})
        if not art.get("artifact_id"):
            raise GateFailure("cache_create missing artifact_id")

        if self.state.run_id_memorize:
            rr = self.http.post(gate, "replay_create", "/v2/replay", {
                "project_id": self.state.project_id,
                "workspace_id": self.state.ws_coding,
                "basis": {"type": "run_id", "value": self.state.run_id_memorize},
                "include": {"items": True, "cards": True, "contextpacks": True, "cache_refs": True}
            })
            self._assert_2xx(rr, gate, "replay_create")
            snap = rr.data().get("snapshot", {})
            sid = snap.get("snapshot_id", "")
            if not sid:
                raise GateFailure("replay_create missing snapshot_id")
            rg = self.http.get(gate, "replay_get", f"/v2/replay/{sid}")
            self._assert_2xx(rg, gate, "replay_get")

        self._pass(f"{gate}-001", "cache/replay ok", {"artifact_id": art.get("artifact_id")})

    # -------------------------
    # G9
    # -------------------------

    def g9_eval_observability_strict(self) -> None:
        gate = "G9"
        req = {"project_id": self.state.project_id, "workspace_id": self.state.ws_coding}

        ec = self.http.post(gate, "eval_contextpack", "/v1/evaluations/contextpack", req)
        self._assert_2xx(ec, gate, "eval_contextpack")
        if self.strict:
            if "constraint_coverage" not in ec.data() or "noise_ratio" not in ec.data():
                raise GateFailure("eval_contextpack must return constraint_coverage and noise_ratio")

        ew = self.http.post(gate, "eval_write_quality", "/v1/evaluations/write_quality", req)
        self._assert_2xx(ew, gate, "eval_write_quality")

        m = self.http.get(gate, "metrics", "/v1/metrics")
        if self.state.cap_metrics:
            self._assert_2xx(m, gate, "metrics")

        self._pass(f"{gate}-001", "eval/metrics ok", {"metrics_status": m.status})

    # -------------------------
    # G10
    # -------------------------

    def g10_security_minimal(self) -> None:
        gate = "G10"
        path = f"/v1/projects/{self.state.project_id}/workspaces/{self.state.ws_coding}/undo_last"
        u1 = self.http.post(gate, "undo1", path, {})
        self._assert_envelope(u1, gate, "undo1")
        u2 = self.http.post(gate, "undo2", path, {})
        self._assert_envelope(u2, gate, "undo2")
        if is_5xx(u1.status) or is_5xx(u2.status):
            raise GateFailure(f"undo robustness failed: {u1.status}, {u2.status}")
        self._pass(f"{gate}-001", "security minimal ok", {"undo1": u1.status, "undo2": u2.status})


# -------------------------
# CLI
# -------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", required=True)
    ap.add_argument("--umk-root", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--strict", action="store_true")
    ap.add_argument("--continue-on-fail", action="store_true")
    ap.add_argument("--timeout-sec", type=int, default=30)

    args = ap.parse_args()
    base_url = args.base_url.rstrip("/")
    umk_root = pathlib.Path(args.umk_root).expanduser().resolve()
    out_dir = pathlib.Path(args.out_dir).expanduser().resolve()

    if not umk_root.exists():
        print(f"[FATAL] UMK_ROOT not found: {umk_root}", file=sys.stderr)
        return 2

    r = Runner(
        base_url=base_url,
        umk_root=umk_root,
        out_dir=out_dir,
        strict=bool(args.strict),
        continue_on_fail=bool(args.continue_on_fail),
        timeout_sec=int(args.timeout_sec),
    )
    r.run_all()

    rep = json_load(out_dir / "gate_report.json")
    failed = [x for x in rep.get("results", []) if x.get("status") == "FAIL"]
    if failed:
        print(f"[DONE] FAILURES={len(failed)} Report={out_dir/'gate_report.json'}", file=sys.stderr)
        return 1

    print(f"[DONE] ALL PASSED Report={out_dir/'gate_report.json'}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
