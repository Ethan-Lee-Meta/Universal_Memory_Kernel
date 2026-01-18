"""
Search router (Strictly aligned with OpenAPI v2 + Contract Addendum)
"""
from typing import Any, Dict, List
from fastapi import APIRouter, Request, Response

from ..core.schemas import (
    SearchRequest, SearchEnvelope, SearchData, SearchDebug, SearchMode, ObjectType
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope
from ..db.conn import connect
from ..services.search_service import search_chunks, search_item_versions, search_card_versions

router = APIRouter(prefix="/v1", tags=["Retrieval"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

@router.post("/search", response_model=SearchEnvelope)
def search(request: Request, body: SearchRequest):
    """Search objects"""
    rid = _request_id(request)
    s = load_settings()
    umk_root = s.umk_root

    vector_enabled = bool(s.vector_enabled)
    mode = body.options.mode
    degraded = False
    degraded_reasons: List[Dict[str, Any]] = []
    mode_effective = mode.value

    if mode == SearchMode.vector and not vector_enabled:
        return error_envelope(
            rid,
            "UMK_ERR_NOT_ENABLED",
            "Vector search capability not available",
            status_code=501,
        )

    if mode in (SearchMode.hybrid, SearchMode.deep) and not vector_enabled:
        degraded = True
        mode_effective = SearchMode.lex.value
        degraded_reasons.append({
            "code": "VECTOR_DISABLED_FALLBACK_TO_LEX",
            "message": "Vector search disabled; falling back to lex-only.",
            "effect": "mode_effective=lex",
        })

    if mode == SearchMode.deep and not s.deep_retrieve_enabled:
        degraded = True
        mode_effective = SearchMode.lex.value
        degraded_reasons.append({
            "code": "DEEP_RETRIEVE_DISABLED_FALLBACK_TO_LEX",
            "message": "Deep retrieve disabled; falling back to lex-only.",
            "effect": "mode_effective=lex",
        })

    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)

    run_id = f"run_{ulid()}"
    try:
        top_k = body.options.top_k
        mode_for_query = SearchMode(mode_effective)
        object_types = body.filters.object_types or []
        kinds = body.filters.kinds or []
        scope = body.filters.scope
        time_range = None
        if body.filters.time is not None:
            time_range = body.filters.time.model_dump(by_alias=True)

        include_chunk = (not object_types) or (ObjectType.chunk in object_types)
        include_item_version = ObjectType.item_version in object_types
        include_item = (ObjectType.item in object_types) and not include_item_version
        include_card_version = ObjectType.card_version in object_types
        include_card = (ObjectType.card in object_types) and not include_card_version
        include_entity = ObjectType.entity in object_types

        if mode == SearchMode.vector and object_types and ObjectType.chunk not in object_types:
            return error_envelope(
                rid,
                "UMK_ERR_NOT_ENABLED",
                "Vector search only supported for chunks",
                status_code=501,
            )

        results = []
        if include_chunk:
            if scope:
                degraded = True
                degraded_reasons.append({
                    "code": "SCOPE_FILTER_UNSUPPORTED_FOR_CHUNK",
                    "message": "Scope filter not supported for chunk search; skipping chunks.",
                    "effect": "chunk_results=empty",
                })
            else:
                search_payload = search_chunks(
                    con,
                    umk_root=umk_root,
                    project_id=body.project_id,
                    workspace_id=body.workspace_id,
                    query=body.query,
                    mode=mode_for_query,
                    top_k=top_k,
                    vector_enabled=vector_enabled,
                    kinds=kinds,
                    time_range=time_range,
                )
                results.extend(search_payload["results"])

        if include_item or include_item_version:
            if mode_for_query == SearchMode.vector:
                degraded = True
                degraded_reasons.append({
                    "code": "VECTOR_MODE_ONLY_CHUNK",
                    "message": "Vector mode only supported for chunk search; item results skipped.",
                    "effect": "item_results=empty",
                })
            else:
                item_payload = search_item_versions(
                    con,
                    project_id=body.project_id,
                    workspace_id=body.workspace_id,
                    query=body.query,
                    top_k=top_k,
                    kinds=kinds,
                    scope=scope,
                    time_range=time_range,
                    return_type=ObjectType.item_version if include_item_version else ObjectType.item,
                )
                results.extend(item_payload["results"])

        if include_card or include_card_version:
            if mode_for_query == SearchMode.vector:
                degraded = True
                degraded_reasons.append({
                    "code": "VECTOR_MODE_ONLY_CHUNK",
                    "message": "Vector mode only supported for chunk search; card results skipped.",
                    "effect": "card_results=empty",
                })
            elif scope:
                degraded = True
                degraded_reasons.append({
                    "code": "SCOPE_FILTER_UNSUPPORTED_FOR_CARD",
                    "message": "Scope filter not supported for card search; skipping cards.",
                    "effect": "card_results=empty",
                })
            else:
                card_payload = search_card_versions(
                    con,
                    project_id=body.project_id,
                    workspace_id=body.workspace_id,
                    query=body.query,
                    top_k=top_k,
                    kinds=kinds,
                    time_range=time_range,
                    return_type=ObjectType.card_version if include_card_version else ObjectType.card,
                )
                results.extend(card_payload["results"])

        if include_entity:
            degraded = True
            if not s.graph_enabled:
                degraded_reasons.append({
                    "code": "GRAPH_DISABLED",
                    "message": "Graph expansion is disabled; entity search skipped.",
                    "effect": "entity_results=empty",
                })
            else:
                degraded_reasons.append({
                    "code": "GRAPH_NOT_IMPLEMENTED",
                    "message": "Graph search is not implemented; entity results empty.",
                    "effect": "entity_results=empty",
                })

        results.sort(key=lambda r: (-float(r["score"]["final"]), str(r["object"]["id"])))
        results = results[:top_k]

        debug = None
        if body.options.include_debug:
            debug = SearchDebug(
                degraded=degraded,
                degraded_reasons=degraded_reasons,
                mode_effective=mode_effective,
                caps={
                    "vector_search": vector_enabled,
                    "graph": bool(s.graph_enabled),
                    "temporal": bool(s.temporal_enabled),
                },
                top_k_effective=top_k,
            )
    finally:
        con.close()

    return SearchEnvelope(
        request_id=rid,
        data=SearchData(
            run_id=run_id,
            results=results,
            debug=debug,
        ),
    )
