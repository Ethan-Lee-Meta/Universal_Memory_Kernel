from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List

import sqlite3

from ..core.schemas import SearchMode
from .search_service import search_chunks


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def estimate_tokens(text: str) -> int:
    """
    Deterministic, conservative token estimator.

    NOTE: Do NOT use whitespace tokenization; Gate uses a huge single-token string ("X"*20000)
    to force budget failure. We need length-based estimation.
    """
    if not text:
        return 0
    n = len(text)
    non_ascii = sum(1 for ch in text if ord(ch) > 127)
    ascii_n = n - non_ascii
    # ~4 chars/token for ASCII; ~2 chars/token for non-ASCII.
    return (ascii_n + 3) // 4 + (non_ascii + 1) // 2


@dataclass(frozen=True)
class BudgetExceeded(Exception):
    required: int
    available: int


def _section_token_estimate(section: Dict[str, Any]) -> int:
    if "token_estimate" in section and section["token_estimate"] is not None:
        try:
            return int(section["token_estimate"])
        except (TypeError, ValueError):
            return 0
    content = section.get("content")
    if isinstance(content, str):
        return estimate_tokens(content)
    return 0


def _build_contextpack_simple(
    *,
    sections: List[Dict[str, Any]],
    policy: Dict[str, Any],
    budget: Dict[str, Any],
) -> Dict[str, Any]:
    max_tokens = int((budget or {}).get("max_tokens") or 0)
    total_tokens = sum(_section_token_estimate(s) for s in sections)
    if max_tokens and total_tokens > max_tokens:
        raise BudgetExceeded(required=total_tokens, available=max_tokens)
    pack = {"sections": sections}
    allocations = []
    for idx, section in enumerate(sections):
        section_id = section.get("id") or section.get("title") or f"section_{idx}"
        tokens = _section_token_estimate(section)
        allocations.append({
            "section": section_id,
            "budget_tokens": tokens,
            "used_tokens": tokens,
        })
    report = {
        "budget": {
            "max_tokens": max_tokens,
            "estimated_tokens": total_tokens,
        },
        "allocations": allocations,
        "selected": [],
        "trimmed": [],
        "degraded": False,
        "degraded_reasons": [],
        "token_estimator_version": "heuristic-len-v1",
        "stats": {
            "candidates_total": 0,
            "selected_total": 0,
            "token_estimate_total": total_tokens,
        },
    }
    digest_payload = _canonical_json(pack) + _canonical_json(report) + _canonical_json(policy or {})
    digest = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()
    return {"digest": digest, "report": report, "pack": pack}


def build_contextpack(
    con: sqlite3.Connection | None = None,
    *,
    umk_root=None,
    project_id: str | None = None,
    workspace_id: str | None = None,
    policy_id: str | None = None,
    policy_digest: str | None = None,
    task: Dict[str, Any] | None = None,
    query: str | None = None,
    max_tokens: int | None = None,
    options: Dict[str, Any] | None = None,
    vector_enabled: bool = False,
    deep_enabled: bool = False,
    graph_enabled: bool = False,
    sections: List[Dict[str, Any]] | None = None,
    policy: Dict[str, Any] | None = None,
    budget: Dict[str, Any] | None = None,
) -> Dict[str, Any]:
    """
    Minimal, Gate-aligned ContextPack builder.

    Goals:
    - Deterministic digest (exclude run_id/contextpack_id/timestamps)
    - Required report keys for strict runner
    - Budget enforcement: exceed => raise BudgetExceeded
    """
    if con is None:
        if sections is None:
            sections = []
        return _build_contextpack_simple(
            sections=sections,
            policy=policy or {},
            budget=budget or {},
        )

    task = task or {}
    options = options or {}
    query = query or ""
    max_tokens = int(max_tokens or 0)

    task_mode_raw = task.get("mode", "")
    if isinstance(task_mode_raw, Enum):
        task_mode = task_mode_raw.value
    else:
        task_mode = str(task_mode_raw or "")
    if not task_mode:
        task_mode = "general"
    instruction = str(task.get("instruction", "") or "")
    constraints = task.get("constraints") or []
    tooling_needed = bool(task.get("tooling_needed", False))

    degraded = False
    degraded_reasons: List[Dict[str, Any]] = []

    deep_requested = bool((options.get("deep_retrieve") or {}).get("enabled"))
    graph_requested = bool((options.get("graph_expand") or {}).get("enabled"))

    if deep_requested and not deep_enabled:
        degraded = True
        degraded_reasons.append({
            "code": "DEEP_RETRIEVE_DISABLED_FALLBACK_TO_LEX",
            "message": "Deep retrieve is disabled; falling back to lex-only retrieval.",
            "effect": "mode_effective=lex",
        })
    if graph_requested and not graph_enabled:
        degraded = True
        degraded_reasons.append({
            "code": "GRAPH_DISABLED",
            "message": "Graph expansion is disabled; skipping graph expansion.",
            "effect": "graph_expand=disabled",
        })

    mode = SearchMode.lex
    if deep_requested and deep_enabled:
        mode = SearchMode.deep
    elif vector_enabled:
        mode = SearchMode.hybrid

    if mode in (SearchMode.hybrid, SearchMode.deep) and not vector_enabled:
        degraded = True
        degraded_reasons.append({
            "code": "VECTOR_DISABLED_FALLBACK_TO_LEX",
            "message": "Vector search is disabled; falling back to lex-only retrieval.",
            "effect": "mode_effective=lex",
        })
        mode = SearchMode.lex

    search_payload = search_chunks(
        con,
        umk_root=umk_root,
        project_id=project_id,
        workspace_id=workspace_id,
        query=query,
        mode=mode,
        top_k=12,
        vector_enabled=vector_enabled,
        time_range=None,
    )
    results = search_payload["results"]

    task_tokens = estimate_tokens(instruction) + estimate_tokens(query)
    for c in constraints:
        task_tokens += estimate_tokens(str(c))
    if task_tokens > int(max_tokens):
        raise BudgetExceeded(required=int(task_tokens), available=int(max_tokens))

    evidence_budget = max(0, int(max_tokens) - int(task_tokens))
    evidence_used = 0
    selected_items: List[Dict[str, Any]] = []
    trimmed: List[Dict[str, Any]] = []

    for rank, result in enumerate(results, start=1):
        snippet = str(result.get("snippet") or "")
        token_cost = estimate_tokens(snippet)
        if evidence_used + token_cost > evidence_budget:
            trimmed.append({
                "object": result.get("object"),
                "score": result.get("score"),
                "reason": "OVER_BUDGET_SECTION",
            })
            continue

        item = dict(result)
        item["rank"] = rank
        item["origin"] = result.get("origin") or "retrieval"
        item["section"] = "evidence"
        item["why"] = "WITHIN_BUDGET"
        selected_items.append(item)
        evidence_used += token_cost

    # Minimal but stable pack schema with budgets and trim enforcement.
    pack = {
        "sections": [
            {
                "id": "task",
                "title": "Task",
                "token_budget": int(task_tokens),
                "token_used": int(task_tokens),
                "items": [{
                    "mode": task_mode,
                    "instruction": instruction,
                    "tooling_needed": tooling_needed,
                    "constraints": constraints,
                    "origin": "system",
                    "source_refs": [],
                }],
            },
            {
                "id": "evidence",
                "title": "Evidence",
                "token_budget": int(evidence_budget),
                "token_used": int(evidence_used),
                "items": selected_items,
            },
        ]
    }

    # Required report keys for strict runner
    report = {
        "policy_digest": policy_digest,
        "budget": {"max_tokens": int(max_tokens), "estimated_tokens": int(task_tokens + evidence_used)},
        "allocations": [
            {"section": "task", "budget_tokens": int(task_tokens), "used_tokens": int(task_tokens)},
            {"section": "evidence", "budget_tokens": int(evidence_budget), "used_tokens": int(evidence_used)},
        ],
        "selected": [{
            "object": it["object"],
            "score": it["score"],
            "source_refs": it["source_refs"],
            "section": it.get("section", "evidence"),
            "why": it.get("why", "WITHIN_BUDGET"),
        } for it in selected_items],
        "trimmed": [{
            "object": it.get("object"),
            "score": it.get("score"),
            "reason": it.get("reason"),
            "section": "evidence",
        } for it in trimmed],
        "degraded": bool(degraded),
        "degraded_reasons": degraded_reasons,
        "token_estimator_version": "heuristic-len-v1",
        "stats": {
            "candidates_total": len(results),
            "selected_total": len(selected_items),
            "token_estimate_total": int(task_tokens + evidence_used),
        },
    }

    digest_payload = _canonical_json(pack) + _canonical_json(report) + str(policy_digest)
    digest = hashlib.sha256(digest_payload.encode("utf-8")).hexdigest()
    return {"digest": digest, "report": report, "pack": pack}
