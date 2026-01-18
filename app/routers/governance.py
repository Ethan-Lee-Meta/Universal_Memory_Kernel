"""
Governance router (Strictly aligned with OpenAPI v2 + Contract Addendum)
"""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    MemorizeRequest, MemorizeEnvelope, MemorizeData, Decision, DecisionType, RiskLevel, CandidateType
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope, success_envelope
from ..db.conn import connect
from ..dependencies import get_idempotency_key
from ..services.memorize_service import (
    extract_candidates,
    match_candidates,
    decide_candidates,
    commit_decisions,
)
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.run_service import record_run, record_decisions
from ..services.policy_store import fetch_policy

router = APIRouter(prefix="/v1", tags=["Governance"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

def _error(rid: str, code: str, message: str, status_code: int, details: dict = {}) -> JSONResponse:
    return error_envelope(
        rid,
        code,
        message,
        status_code=status_code,
        details=details,
        retryable=status_code >= 500,
    )


@router.post("/memorize", response_model=MemorizeEnvelope)
def memorize(request: Request, body: MemorizeRequest):
    """Memorize pipeline"""
    rid = _request_id(request)
    s = load_settings()
    db_path = s.umk_root / "db" / "umk.sqlite3"
    con = connect(db_path)
    
    try:
        idem_key = get_idempotency_key(request)
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="memorize",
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
            return _error(rid, "UMK_ERR_NOT_FOUND", "Project not found", 404)
        if not con.execute(
            "SELECT 1 FROM workspace WHERE workspace_id=? AND project_id=?",
            (body.workspace_id, body.project_id),
        ).fetchone():
            return _error(rid, "UMK_ERR_NOT_FOUND", "Workspace not found", 404)

        policy_row = fetch_policy(con, body.policy_id, body.project_id, body.workspace_id)
        if not policy_row:
            return _error(rid, "UMK_ERR_NOT_FOUND", "Policy not found", 404)

        chunk_ids = list(body.inputs.chunk_ids or [])
        if body.inputs.source_ids:
            placeholders = ",".join(["?"] * len(body.inputs.source_ids))
            src_rows = con.execute(
                f"SELECT chunk_id FROM evidence_chunk WHERE source_id IN ({placeholders})",
                tuple(body.inputs.source_ids),
            ).fetchall()
            chunk_ids.extend([r["chunk_id"] for r in src_rows])
        chunk_ids = list(dict.fromkeys(chunk_ids))

        rows = []
        if chunk_ids:
            placeholders = ",".join(["?"] * len(chunk_ids))
            rows = con.execute(
                f"SELECT chunk_id, content_text, source_id FROM evidence_chunk WHERE chunk_id IN ({placeholders})",
                tuple(chunk_ids),
            ).fetchall()
        chunk_rows = [dict(r) for r in rows]

        run_id = f"run_{ulid()}"
        candidates = extract_candidates(con, policy_row=policy_row, chunk_rows=chunk_rows)
        matches = match_candidates(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            candidates=candidates,
        )
        decision_dicts, requires_approval_any = decide_candidates(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            candidates=candidates,
            matches=matches,
        )

        decisions: List[Decision] = []
        decision_payloads: List[dict] = []
        for d in decision_dicts:
            decision_obj = Decision(
                candidate=d["candidate"],
                decision=d["decision"],
                risk_level=d["risk_level"],
                requires_approval=d["requires_approval"],
                evidence_refs=d["evidence_refs"],
                conflicts=d["conflicts"],
                target_ids=d["target_ids"],
                result_refs=d["result_refs"],
                reason=d["reason"],
            )
            decisions.append(decision_obj)
            payload = decision_obj.model_dump(mode="json")
            payload["decision_id"] = f"dec_{ulid()}"
            payload["match"] = d.get("match") or {}
            decision_payloads.append(payload)

        if not decisions:
             # If no chunks or extraction failed, return a noop decision to be safe
             refs = list(body.inputs.chunk_ids or [])
             evidence_refs = [{"chunk_id": rid, "weight": 1.0} for rid in refs]
             noop_decision = Decision(
                 candidate={"type": CandidateType.item, "stable_key": "noop"},
                 decision=DecisionType.noop,
                 risk_level=RiskLevel.low,
                 requires_approval=False,
                 evidence_refs=evidence_refs,
                 conflicts=[],
                 target_ids=[],
                 result_refs=refs,
                 reason="No content extracted",
             )
             decisions.append(noop_decision)
             payload = noop_decision.model_dump(mode="json")
             payload["decision_id"] = f"dec_{ulid()}"
             payload["match"] = {"query": "", "results": []}
             decision_payloads.append(payload)

        changeset_id = commit_decisions(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            run_id=run_id,
            decisions=decision_dicts,
            dry_run=body.dry_run,
            create_changeset=requires_approval_any,
        )

        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="memorize",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=body.model_dump(),
            output_payload={"changeset_id": changeset_id},
            policy_digest=policy_row["policy_digest"],
        )
        record_decisions(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            decisions=decision_payloads,
        )
        con.commit()

        payload = success_envelope(
            rid,
            MemorizeData(
                run_id=run_id,
                status="succeeded",
                decisions=decisions,
                changeset_id=changeset_id,
            ).model_dump(),
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="memorize",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        return JSONResponse(content=payload)
    except Exception as e:
        return _error(rid, "UMK_ERR_INTERNAL", str(e), 500)
    finally:
        con.close()
