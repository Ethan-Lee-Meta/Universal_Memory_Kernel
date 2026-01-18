from __future__ import annotations

import json
from typing import Any, Dict, List

from ..core.timeutil import iso_utc_now


def record_run(
    con,
    *,
    run_id: str,
    project_id: str,
    workspace_id: str,
    kind: str,
    status: str,
    request_id: str,
    idempotency_key: str | None,
    input_payload: Dict[str, Any],
    output_payload: Dict[str, Any],
    policy_digest: str = "",
    error_payload: Dict[str, Any] | None = None,
    latency_ms: int = 0,
    started_at: str | None = None,
    finished_at: str | None = None,
) -> None:
    now = iso_utc_now()
    started = started_at or now
    finished = finished_at or now
    error_json = json.dumps(error_payload or {}, ensure_ascii=False)
    con.execute(
        """
        INSERT INTO run(run_id, project_id, workspace_id, kind, status, request_id,
                        idempotency_key, policy_digest, input_json, output_json, error_json,
                        started_at, finished_at, latency_ms)
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?);
        """,
        (
            run_id,
            project_id,
            workspace_id,
            kind,
            status,
            request_id,
            idempotency_key,
            policy_digest,
            json.dumps(input_payload, ensure_ascii=False),
            json.dumps(output_payload, ensure_ascii=False),
            error_json,
            started,
            finished,
            int(latency_ms),
        ),
    )


def record_decisions(
    con,
    *,
    run_id: str,
    project_id: str,
    workspace_id: str,
    decisions: List[Dict[str, Any]],
) -> None:
    now = iso_utc_now()
    for decision in decisions:
        candidate = decision.get("candidate") or {}
        raw_candidate_type = candidate.get("type") or "item"
        candidate_type = raw_candidate_type.value if hasattr(raw_candidate_type, "value") else str(raw_candidate_type)
        raw_action = decision.get("decision") or "noop"
        action = raw_action.value if hasattr(raw_action, "value") else str(raw_action)
        match_json = decision.get("match") or {}
        conflicts = decision.get("conflicts") or []
        evidence_refs = decision.get("evidence_refs")
        if evidence_refs is None:
            evidence_refs = [{"chunk_id": cid, "weight": 1.0} for cid in decision.get("result_refs", [])]
        con.execute(
            """
            INSERT INTO decision(decision_id, run_id, project_id, workspace_id, candidate_type,
                                 candidate_json, match_json, action, reason, conflicts_json,
                                 evidence_refs_json, requires_approval, created_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?);
            """,
            (
                decision.get("decision_id"),
                run_id,
                project_id,
                workspace_id,
                candidate_type,
                json.dumps(candidate, ensure_ascii=False),
                json.dumps(match_json, ensure_ascii=False),
                action,
                decision.get("reason", "") or "",
                json.dumps(conflicts, ensure_ascii=False),
                json.dumps(evidence_refs, ensure_ascii=False),
                1 if decision.get("requires_approval") else 0,
                now,
            ),
        )
