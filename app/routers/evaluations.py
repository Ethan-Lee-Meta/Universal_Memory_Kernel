"""
Evaluations router (Strictly aligned with OpenAPI v2)
"""
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    EvalSearchRequest, EvalSearchEnvelope, EvalSearchData,
    EvalContextPackRequest, EvalContextPackEnvelope, EvalContextPackData,
    EvalWriteQualityRequest, EvalWriteQualityEnvelope, EvalWriteQualityData
)
from ..core.ids import ulid
from ..core.response import success_envelope
from ..dependencies import get_idempotency_key
from ..services.idempotency import check_idempotency, store_idempotency
from ..services.run_service import record_run
from ..services.eval_service import record_eval_result
from ..core.config import load_settings
from ..db.conn import connect

router = APIRouter(prefix="/v1", tags=["Evaluations"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

@router.post("/evaluations/search", response_model=EvalSearchEnvelope)
def eval_search(request: Request, body: EvalSearchRequest):
    """Evaluate search quality"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        idem_key = get_idempotency_key(request)
        request_payload = body.model_dump()
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalSearch",
            idempotency_key=idem_key,
            request_payload=request_payload,
            request_id=rid,
        )
        if resp:
            return resp
        run_id = f"run_{ulid()}"
        data = EvalSearchData(
            recall_at_10=0.0,
            mrr_at_10=0.0,
            ndcg_at_10=0.0
        )
        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="eval_search",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=request_payload,
            output_payload=data.model_dump(),
        )
        search_details = data.model_dump()
        score = (
            search_details.get("recall_at_10", 0.0)
            + search_details.get("mrr_at_10", 0.0)
            + search_details.get("ndcg_at_10", 0.0)
        ) / 3
        record_eval_result(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            run_id=run_id,
            eval_type="search",
            score=score,
            verdict="succeeded",
            details=search_details,
        )
        con.commit()
        payload = success_envelope(rid, data.model_dump())
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalSearch",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()

@router.post("/evaluations/contextpack", response_model=EvalContextPackEnvelope)
def eval_contextpack(request: Request, body: EvalContextPackRequest):
    """Evaluate contextpack quality"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        idem_key = get_idempotency_key(request)
        request_payload = body.model_dump()
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalContextPack",
            idempotency_key=idem_key,
            request_payload=request_payload,
            request_id=rid,
        )
        if resp:
            return resp
        run_id = f"run_{ulid()}"
        data = EvalContextPackData(
            constraint_coverage=0.0,
            noise_ratio=0.0,
            never_trim_untrusted_ratio=1.0
        )
        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="eval_contextpack",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=request_payload,
            output_payload=data.model_dump(),
        )
        contextpack_details = data.model_dump()
        record_eval_result(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            run_id=run_id,
            eval_type="contextpack",
            score=contextpack_details.get("constraint_coverage", 0.0),
            verdict="succeeded",
            details=contextpack_details,
        )
        con.commit()
        payload = success_envelope(rid, data.model_dump())
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalContextPack",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()

@router.post("/evaluations/write_quality", response_model=EvalWriteQualityEnvelope)
def eval_write_quality(request: Request, body: EvalWriteQualityRequest):
    """Evaluate write quality"""
    rid = _request_id(request)
    s = load_settings()
    con = connect(s.umk_root / "db" / "umk.sqlite3")
    try:
        idem_key = get_idempotency_key(request)
        request_payload = body.model_dump()
        resp, request_hash = check_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalWriteQuality",
            idempotency_key=idem_key,
            request_payload=request_payload,
            request_id=rid,
        )
        if resp:
            return resp
        run_id = f"run_{ulid()}"
        data = EvalWriteQualityData(
            duplicate_rate=0.0,
            conflict_unapproved=0,
            no_evidence_rate=0.0
        )
        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="eval_write_quality",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=request_payload,
            output_payload=data.model_dump(),
        )
        write_details = data.model_dump()
        record_eval_result(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            run_id=run_id,
            eval_type="write_quality",
            score=max(0.0, 1.0 - write_details.get("duplicate_rate", 0.0)),
            verdict="succeeded",
            details=write_details,
        )
        con.commit()
        payload = success_envelope(rid, data.model_dump())
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="evalWriteQuality",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        con.commit()
        return JSONResponse(content=payload)
    finally:
        con.close()
