from __future__ import annotations

import json
import datetime as dt
from typing import Any, Dict, List, Tuple, Optional

from ..core.schemas import ObjectType, SearchMode
from ..services.lex_search import (
    lex_search_chunks,
    lex_search_item_versions,
    lex_search_card_versions,
    load_chunk_rows,
)
from ..services.vector_store import get_vector_store, get_embedding_service


def _normalize_lex_scores(lex_hits: List[Tuple[str, float, str]]) -> Dict[str, float]:
    # FTS rank: lower is better. Convert to a positive score then normalize.
    if not lex_hits:
        return {}
    raw = {cid: (1.0 / (1.0 + max(0.0, score))) for cid, score, _ in lex_hits}
    vals = list(raw.values())
    min_v, max_v = min(vals), max(vals)
    if max_v == min_v:
        return {cid: 1.0 for cid in raw}
    return {cid: (v - min_v) / (max_v - min_v) for cid, v in raw.items()}


def _normalize_vec_scores(vec_hits: List[Tuple[str, float]]) -> Dict[str, float]:
    if not vec_hits:
        return {}
    raw = {cid: float(score) for cid, score in vec_hits}
    vals = list(raw.values())
    min_v, max_v = min(vals), max(vals)
    if max_v == min_v:
        return {cid: 1.0 for cid in raw}
    return {cid: (v - min_v) / (max_v - min_v) for cid, v in raw.items()}


def _parse_created_at(value: Any) -> float:
    if not value:
        return 0.0
    try:
        dt_val = dt.datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt_val.timestamp()
    except Exception:
        return 0.0


def _time_bounds(time_range: Optional[Dict[str, Any]]) -> Tuple[Optional[dt.datetime], Optional[dt.datetime]]:
    if not time_range:
        return None, None
    time_from = None
    time_to = None
    raw_from = time_range.get("from")
    raw_to = time_range.get("to")
    if raw_from:
        try:
            time_from = dt.datetime.fromisoformat(str(raw_from).replace("Z", "+00:00"))
        except Exception:
            time_from = None
    if raw_to:
        try:
            time_to = dt.datetime.fromisoformat(str(raw_to).replace("Z", "+00:00"))
        except Exception:
            time_to = None
    return time_from, time_to


def search_chunks(
    con,
    *,
    umk_root,
    project_id: str,
    workspace_id: str,
    query: str,
    mode: SearchMode,
    top_k: int,
    vector_enabled: bool,
    kinds: Optional[List[str]] = None,
    time_range: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    lex_hits: List[Tuple[str, float, str]] = []
    vec_hits: List[Tuple[str, float]] = []
    multiplier = 3 if mode == SearchMode.deep else 2

    if mode in (SearchMode.lex, SearchMode.hybrid, SearchMode.deep):
        lex_hits = lex_search_chunks(
            con,
            project_id,
            workspace_id,
            query,
            top_k * multiplier,
            kinds=kinds,
        )

    if mode in (SearchMode.vector, SearchMode.hybrid, SearchMode.deep) and vector_enabled:
        emb_svc = get_embedding_service()
        vec_store = get_vector_store(umk_root)
        if emb_svc.is_available():
            query_vec = emb_svc.embed(query)
            vec_hits = [(h[0], h[1]) for h in vec_store.search(query_vec, top_k=top_k * multiplier)]

    lex_scores = _normalize_lex_scores(lex_hits)
    vec_scores = _normalize_vec_scores(vec_hits)

    scores: Dict[str, Dict[str, float]] = {}
    snippets: Dict[str, str] = {}

    for cid, score, snip in lex_hits:
        scores.setdefault(cid, {"lex": 0.0, "vec": 0.0})
        scores[cid]["lex"] = lex_scores.get(cid, 0.0)
        snippets[cid] = snip

    for cid, score in vec_hits:
        scores.setdefault(cid, {"lex": 0.0, "vec": 0.0})
        scores[cid]["vec"] = vec_scores.get(cid, 0.0)

    final_results: List[Tuple[str, float, float, float]] = []
    for cid, s_dict in scores.items():
        lex_s = s_dict["lex"]
        vec_s = s_dict["vec"]
        if mode == SearchMode.lex:
            final_s = lex_s
        elif mode == SearchMode.vector:
            final_s = vec_s
        else:
            final_s = (lex_s * 0.5) + (vec_s * 0.5)
        final_results.append((cid, float(final_s), float(lex_s), float(vec_s)))

    chunk_ids = [r[0] for r in final_results]
    rows = load_chunk_rows(con, chunk_ids)

    final_results.sort(
        key=lambda x: (-x[1], -_parse_created_at(rows.get(x[0], {}).get("created_at")), str(x[0]))
    )
    final_results = final_results[:top_k]

    results = []
    time_from, time_to = _time_bounds(time_range)

    for cid, final_s, lex_s, vec_s in final_results:
        row = rows.get(cid, {})
        if kinds:
            if row.get("source_type") not in kinds:
                continue
        created_at = row.get("created_at")
        if (time_from or time_to) and created_at:
            try:
                created_dt = dt.datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            except Exception:
                created_dt = None
            if created_dt:
                if time_from and created_dt < time_from:
                    continue
                if time_to and created_dt > time_to:
                    continue
        locator = {}
        try:
            locator = json.loads(row.get("locator_json", "{}") or "{}")
        except Exception:
            locator = {}
        snippet = snippets.get(cid) or str(row.get("content_text", ""))[:200]
        results.append({
            "object": {"type": ObjectType.chunk, "id": cid},
            "score": {"lex": lex_s, "vec": vec_s, "rerank": 0.0, "final": final_s},
            "source_refs": [{
                "source_id": str(row.get("source_id", "")),
                "chunk_id": cid,
                "locator": locator,
            }],
            "snippet": snippet,
            "origin": "retrieval",
        })

    return {
        "results": results,
        "lex_hits": len(lex_hits),
        "vec_hits": len(vec_hits),
    }


def _load_item_source_refs(con, version_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    if not version_ids:
        return {}
    placeholders = ",".join(["?"] * len(version_ids))
    sql = f"""
    SELECT l.version_id, c.source_id, c.chunk_id, c.locator_json
    FROM memory_item_link l
    JOIN evidence_chunk c ON l.chunk_id = c.chunk_id
    WHERE l.version_id IN ({placeholders})
    """
    cur = con.execute(sql, tuple(version_ids))
    refs: Dict[str, List[Dict[str, Any]]] = {}
    for row in cur.fetchall():
        locator = {}
        try:
            locator = json.loads(row[3] or "{}")
        except Exception:
            locator = {}
        refs.setdefault(row[0], []).append({
            "source_id": row[1],
            "chunk_id": row[2],
            "locator": locator,
        })
    return refs


def _load_card_source_refs(con, version_ids: List[str]) -> Dict[str, List[Dict[str, Any]]]:
    if not version_ids:
        return {}
    placeholders = ",".join(["?"] * len(version_ids))
    sql = f"""
    SELECT l.card_version_id, c.source_id, c.chunk_id, c.locator_json
    FROM memory_card_link l
    JOIN evidence_chunk c ON l.target_id = c.chunk_id
    WHERE l.target_type = 'chunk' AND l.card_version_id IN ({placeholders})
    """
    cur = con.execute(sql, tuple(version_ids))
    refs: Dict[str, List[Dict[str, Any]]] = {}
    for row in cur.fetchall():
        locator = {}
        try:
            locator = json.loads(row[3] or "{}")
        except Exception:
            locator = {}
        refs.setdefault(row[0], []).append({
            "source_id": row[1],
            "chunk_id": row[2],
            "locator": locator,
        })
    return refs


def search_item_versions(
    con,
    *,
    project_id: str,
    workspace_id: str,
    query: str,
    top_k: int,
    kinds: Optional[List[str]] = None,
    scope: Optional[str] = None,
    time_range: Optional[Dict[str, Any]] = None,
    return_type: ObjectType = ObjectType.item,
) -> Dict[str, Any]:
    hits = lex_search_item_versions(
        con,
        project_id,
        workspace_id,
        query,
        top_k,
        kinds=kinds,
        scope=scope,
    )
    lex_hits = [(h["version_id"], h["score"], h["snippet"]) for h in hits]
    lex_scores = _normalize_lex_scores(lex_hits)

    time_from, time_to = _time_bounds(time_range)
    source_refs = _load_item_source_refs(con, [h["version_id"] for h in hits])
    results = []
    for h in hits:
        created_at = h.get("created_at")
        if (time_from or time_to) and created_at:
            try:
                created_dt = dt.datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            except Exception:
                created_dt = None
            if created_dt:
                if time_from and created_dt < time_from:
                    continue
                if time_to and created_dt > time_to:
                    continue
        lex_s = lex_scores.get(h["version_id"], 0.0)
        target_id = h["version_id"] if return_type == ObjectType.item_version else h["item_id"]
        refs = source_refs.get(h["version_id"], [])
        results.append({
            "object": {"type": return_type, "id": target_id},
            "score": {"lex": lex_s, "vec": 0.0, "rerank": 0.0, "final": lex_s},
            "source_refs": refs,
            "snippet": h.get("snippet", ""),
            "origin": "retrieval",
        })

    results.sort(key=lambda r: (-float(r["score"]["final"]), str(r["object"]["id"])))
    return {"results": results[:top_k], "lex_hits": len(hits)}


def search_card_versions(
    con,
    *,
    project_id: str,
    workspace_id: str,
    query: str,
    top_k: int,
    kinds: Optional[List[str]] = None,
    time_range: Optional[Dict[str, Any]] = None,
    return_type: ObjectType = ObjectType.card,
) -> Dict[str, Any]:
    hits = lex_search_card_versions(
        con,
        project_id,
        workspace_id,
        query,
        top_k,
        kinds=kinds,
    )
    lex_hits = [(h["version_id"], h["score"], h["snippet"]) for h in hits]
    lex_scores = _normalize_lex_scores(lex_hits)

    time_from, time_to = _time_bounds(time_range)
    source_refs = _load_card_source_refs(con, [h["version_id"] for h in hits])
    results = []
    for h in hits:
        created_at = h.get("created_at")
        if (time_from or time_to) and created_at:
            try:
                created_dt = dt.datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
            except Exception:
                created_dt = None
            if created_dt:
                if time_from and created_dt < time_from:
                    continue
                if time_to and created_dt > time_to:
                    continue
        lex_s = lex_scores.get(h["version_id"], 0.0)
        target_id = h["version_id"] if return_type == ObjectType.card_version else h["card_id"]
        refs = source_refs.get(h["version_id"], [])
        results.append({
            "object": {"type": return_type, "id": target_id},
            "score": {"lex": lex_s, "vec": 0.0, "rerank": 0.0, "final": lex_s},
            "source_refs": refs,
            "snippet": h.get("snippet", ""),
            "origin": "retrieval",
        })

    results.sort(key=lambda r: (-float(r["score"]["final"]), str(r["object"]["id"])))
    return {"results": results[:top_k], "lex_hits": len(hits)}
