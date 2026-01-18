from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Tuple

from ..core.ids import ulid
from ..core.schemas import CandidateType, DecisionType, RiskLevel, ConflictRef, ObjectType
from ..core.timeutil import iso_utc_now
from ..plugins import get_registry
from ..services.search_service import search_item_versions


def _canonical_json(payload: Dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _resolve_extractor_name(policy_row: Dict[str, Any]) -> Optional[str]:
    try:
        raw_policy = policy_row["policy_json"]
    except Exception:
        raw_policy = None
    try:
        policy_json = json.loads(raw_policy or "{}")
    except Exception:
        return None
    for key in ("extractor_plugin", "extractor"):
        value = policy_json.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def extract_candidates(
    con,
    *,
    policy_row: Dict[str, Any],
    chunk_rows: List[Dict[str, Any]],
) -> List[Dict[str, Any]]:
    registry = get_registry()
    extractor_name = _resolve_extractor_name(policy_row)
    ext_plugin = registry.get_extractor(extractor_name) if extractor_name else None
    if not ext_plugin:
        ext_plugin = registry.get_extractor("coding_extractor") or registry.get_extractor("novel_extractor")

    candidates: List[Dict[str, Any]] = []
    for row in chunk_rows:
        chunk_text = row.get("content_text") or ""
        chunk_id = row.get("chunk_id")
        source_id = row.get("source_id")
        extracted_items = []
        if ext_plugin:
            extracted_items = ext_plugin.extract(chunk_text, {"source_id": source_id})
        else:
            extracted_items = [{"type": "raw_note", "summary": chunk_text[:80]}]

        for item in extracted_items:
            item_type = str(item.get("type") or "item")
            if item_type in CandidateType._value2member_map_:
                candidate_type = CandidateType(item_type)
            else:
                candidate_type = CandidateType.item

            stable_key = str(
                item.get("stable_key")
                or item.get("name")
                or item.get("title")
                or f"{item_type}:{chunk_id}"
            )
            payload_text = str(
                item.get("payload_text")
                or item.get("summary")
                or item.get("title")
                or item.get("name")
                or ""
            )
            if not payload_text:
                payload_text = json.dumps(item, ensure_ascii=False)

            candidates.append({
                "candidate_type": candidate_type,
                "kind": str(item.get("kind") or item_type),
                "scope": str(item.get("scope") or "global"),
                "stable_key": stable_key,
                "payload": item,
                "payload_text": payload_text,
                "evidence_refs": [{"chunk_id": chunk_id, "weight": 1.0}],
            })

    return candidates


def match_candidates(
    con,
    *,
    project_id: str,
    workspace_id: str,
    candidates: List[Dict[str, Any]],
    top_k: int = 5,
) -> List[Dict[str, Any]]:
    matches: List[Dict[str, Any]] = []
    for candidate in candidates:
        query_text = candidate["payload_text"] or candidate["stable_key"]
        search_payload = search_item_versions(
            con,
            project_id=project_id,
            workspace_id=workspace_id,
            query=query_text,
            top_k=top_k,
            kinds=[candidate["kind"]],
            scope=candidate["scope"],
            time_range=None,
            return_type=ObjectType.item_version,
        )
        results = []
        for r in search_payload.get("results", []):
            obj = r.get("object") or {}
            obj_type = obj.get("type")
            if hasattr(obj_type, "value"):
                obj_type = obj_type.value
            results.append({
                "object": {"type": obj_type, "id": obj.get("id")},
                "score": r.get("score"),
            })
        matches.append({
            "query": query_text,
            "results": results,
        })
    return matches


def decide_candidates(
    con,
    *,
    project_id: str,
    workspace_id: str,
    candidates: List[Dict[str, Any]],
    matches: List[Dict[str, Any]],
) -> Tuple[List[Dict[str, Any]], bool]:
    decisions: List[Dict[str, Any]] = []
    requires_approval_any = False
    now = iso_utc_now()

    for candidate, match in zip(candidates, matches):
        stable_key = candidate["stable_key"]
        kind = candidate["kind"]
        scope = candidate["scope"]
        existing = con.execute(
            """
            SELECT item_id, current_version_id
            FROM memory_item
            WHERE project_id=? AND workspace_id=? AND kind=? AND stable_key=? AND scope=?
            """,
            (project_id, workspace_id, kind, stable_key, scope),
        ).fetchone()

        action = DecisionType.add
        item_id = f"item_{ulid()}"
        supersedes_version_id = None
        conflicts: List[ConflictRef] = []
        reason = "new candidate"

        if existing:
            action = DecisionType.update
            item_id = existing["item_id"]
            current_version_id = existing["current_version_id"]
            payload_match = False
            evidence_match = False
            if current_version_id:
                row_version = con.execute(
                    "SELECT payload_json FROM memory_item_version WHERE version_id=?",
                    (current_version_id,),
                ).fetchone()
                if row_version:
                    try:
                        current_payload = json.loads(row_version["payload_json"] or "{}")
                    except Exception:
                        current_payload = {}
                    payload_match = _canonical_json(current_payload) == _canonical_json(candidate["payload"])
                if payload_match:
                    link = con.execute(
                        "SELECT 1 FROM memory_item_link WHERE version_id=? AND chunk_id=? LIMIT 1",
                        (current_version_id, candidate["evidence_refs"][0]["chunk_id"]),
                    ).fetchone()
                    evidence_match = bool(link)

            if payload_match and evidence_match:
                action = DecisionType.noop
                reason = "equivalent payload and evidence"
            else:
                supersedes_version_id = current_version_id
                if payload_match and not evidence_match:
                    reason = "payload matches; new evidence link"
                else:
                    conflicts.append(ConflictRef(code="PAYLOAD_MISMATCH", detail="payload differs from current"))
                    reason = "payload differs from current"

        risk_level = RiskLevel.low if action in (DecisionType.add, DecisionType.noop) else RiskLevel.normal
        requires_approval = bool(conflicts)
        requires_approval_any = requires_approval_any or requires_approval

        decisions.append({
            "candidate": {"type": candidate["candidate_type"], "stable_key": stable_key},
            "decision": action,
            "risk_level": risk_level,
            "requires_approval": requires_approval,
            "evidence_refs": candidate["evidence_refs"],
            "conflicts": conflicts,
            "target_ids": [item_id] if action != DecisionType.noop else [],
            "result_refs": [ref["chunk_id"] for ref in candidate["evidence_refs"]],
            "reason": reason,
            "match": match,
            "item_id": item_id,
            "supersedes_version_id": supersedes_version_id,
            "payload": candidate["payload"],
            "payload_text": candidate["payload_text"],
            "kind": kind,
            "scope": scope,
            "created_at": now,
        })

    return decisions, requires_approval_any


def commit_decisions(
    con,
    *,
    project_id: str,
    workspace_id: str,
    run_id: str,
    decisions: List[Dict[str, Any]],
    dry_run: bool,
    create_changeset: bool,
) -> Optional[str]:
    if dry_run:
        if not create_changeset:
            return None
        changeset_id = f"cs_{ulid()}"
        diff = {
            "file_ops": [],
            "db_ops": [{
                "op": "note",
                "key": "memorize_decisions",
                "value": str(len(decisions)),
            }],
            "base_state_digest": None,
        }
        con.execute(
            """
            INSERT INTO changeset(changeset_id, project_id, workspace_id, summary, status, diff_json, created_at)
            VALUES(?,?,?,?,?,?,?);
            """,
            (
                changeset_id,
                project_id,
                workspace_id,
                "memorize (draft)",
                "draft",
                json.dumps(diff, ensure_ascii=False),
                iso_utc_now(),
            ),
        )
        for op in diff.get("db_ops", []):
            con.execute(
                """
                INSERT INTO changeset_op(op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at)
                VALUES(?,?,?,?,?,?,?,?);
                """,
                (
                    f"op_{ulid()}",
                    changeset_id,
                    project_id,
                    workspace_id,
                    op.get("op"),
                    op.get("key"),
                    json.dumps(op, ensure_ascii=False),
                    iso_utc_now(),
                ),
            )
        return changeset_id

    changeset_id = None
    if create_changeset:
        changeset_id = f"cs_{ulid()}"
        diff = {
            "file_ops": [],
            "db_ops": [{
                "op": "note",
                "key": "memorize_decisions",
                "value": str(len(decisions)),
            }],
            "base_state_digest": None,
        }
        con.execute(
            """
            INSERT INTO changeset(changeset_id, project_id, workspace_id, summary, status, diff_json, created_at)
            VALUES(?,?,?,?,?,?,?);
            """,
            (
                changeset_id,
                project_id,
                workspace_id,
                "memorize",
                "draft",
                json.dumps(diff, ensure_ascii=False),
                iso_utc_now(),
            ),
        )
        for op in diff.get("db_ops", []):
            con.execute(
                """
                INSERT INTO changeset_op(op_id, changeset_id, project_id, workspace_id, op_kind, target, payload_json, created_at)
                VALUES(?,?,?,?,?,?,?,?);
                """,
                (
                    f"op_{ulid()}",
                    changeset_id,
                    project_id,
                    workspace_id,
                    op.get("op"),
                    op.get("key"),
                    json.dumps(op, ensure_ascii=False),
                    iso_utc_now(),
                ),
            )

    for decision in decisions:
        action = decision["decision"]
        if action == DecisionType.noop:
            continue

        item_id = decision["item_id"]
        now = iso_utc_now()
        if action == DecisionType.add:
            con.execute(
                """
                INSERT INTO memory_item(item_id, project_id, workspace_id, kind, scope, stable_key,
                                        status, current_version_id, created_at, updated_at)
                VALUES(?,?,?,?,?,?,?,?,?,?);
                """,
                (
                    item_id,
                    project_id,
                    workspace_id,
                    decision["kind"],
                    decision["scope"],
                    decision["candidate"]["stable_key"],
                    "active",
                    None,
                    now,
                    now,
                ),
            )

        version_id = f"ver_{ulid()}"
        con.execute(
            """
            INSERT INTO memory_item_version(
                version_id, item_id, project_id, workspace_id, op,
                payload_json, payload_text, confidence, validity_json,
                evidence_refs_json, supersedes_version_id,
                risk_level, requires_approval, created_at, created_run_id
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?);
            """,
            (
                version_id,
                item_id,
                project_id,
                workspace_id,
                action.value,
                json.dumps(decision["payload"], ensure_ascii=False),
                decision["payload_text"],
                1.0,
                "{}",
                json.dumps(decision["evidence_refs"], ensure_ascii=False),
                decision["supersedes_version_id"],
                decision["risk_level"].value,
                1 if decision["requires_approval"] else 0,
                now,
                run_id,
            ),
        )
        for ref in decision["evidence_refs"]:
            con.execute(
                """
                INSERT INTO memory_item_link(version_id, chunk_id, weight, note)
                VALUES(?,?,?,?);
                """,
                (
                    version_id,
                    ref["chunk_id"],
                    float(ref.get("weight", 1.0)),
                    None,
                ),
            )
        con.execute(
            "UPDATE memory_item SET current_version_id=?, updated_at=? WHERE item_id=?;",
            (version_id, now, item_id),
        )

    return changeset_id
