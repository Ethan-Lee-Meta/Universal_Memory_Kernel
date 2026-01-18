"""
ContextPacks router (Strictly aligned with OpenAPI v2 + Contract Addendum)
"""
import json
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse

from ..core.schemas import (
    BuildContextPackRequest, BuildContextPackEnvelope, BuildContextPackData
)
from ..core.config import load_settings
from ..core.ids import ulid
from ..core.response import error_envelope
from ..core.response import success_envelope
from ..db.conn import connect
from ..services.contextpack_builder import build_contextpack as build_contextpack_service, BudgetExceeded
from ..services.policy_store import fetch_policy
from ..services.idempotency import check_idempotency, store_idempotency
from ..dependencies import get_idempotency_key
from ..core.timeutil import iso_utc_now
from ..services.run_service import record_run

router = APIRouter(prefix="/v1", tags=["Context"])

def _request_id(req: Request) -> str:
    rid = (req.headers.get("X-Request-Id") or "").strip()
    return rid if rid else f"srv-{ulid()}"

@router.post("/contextpacks", response_model=BuildContextPackEnvelope)
def build_contextpack(request: Request, body: BuildContextPackRequest):
    """Build a ContextPack"""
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
            operation_id="buildContextPack",
            idempotency_key=idem_key,
            request_payload=body.model_dump(),
            request_id=rid,
        )
        if resp:
            return resp

        policy_row = fetch_policy(con, body.policy_id, body.project_id, body.workspace_id)
        if not policy_row:
            return error_envelope(rid, "UMK_ERR_NOT_FOUND", "Policy not found", status_code=404)

        run_id = f"run_{ulid()}"
        contextpack_id = f"ctx_{ulid()}"
        built = build_contextpack_service(
            con,
            umk_root=s.umk_root,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            policy_id=body.policy_id,
            policy_digest=policy_row["policy_digest"],
            task=body.task.model_dump(),
            query=body.query,
            max_tokens=body.budget.max_tokens,
            options=body.options.model_dump(),
            vector_enabled=bool(s.vector_enabled),
            deep_enabled=bool(s.deep_retrieve_enabled),
            graph_enabled=bool(s.graph_enabled),
        )

        record_run(
            con,
            run_id=run_id,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            kind="contextpack",
            status="succeeded",
            request_id=rid,
            idempotency_key=idem_key,
            input_payload=body.model_dump(),
            output_payload={"contextpack_id": contextpack_id, "digest": built["digest"]},
            policy_digest=policy_row["policy_digest"],
        )
        task_mode = body.task.mode.value if hasattr(body.task.mode, "value") else str(body.task.mode)
        budget_payload = {
            "max_tokens": int(body.budget.max_tokens),
            "estimated_tokens": int(built["report"].get("budget", {}).get("estimated_tokens", 0)),
            "allocations": built["report"].get("allocations", []),
        }
        con.execute(
            """
            INSERT INTO context_pack(contextpack_id, run_id, project_id, workspace_id, digest,
                                     report_json, content_json, created_at,
                                     task_type, query_text, budget_json, pack_json, pack_digest)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?);
            """,
            (
                contextpack_id,
                run_id,
                body.project_id,
                body.workspace_id,
                built["digest"],
                json.dumps(built["report"], ensure_ascii=False),
                json.dumps(built["pack"], ensure_ascii=False),
                iso_utc_now(),
                task_mode,
                body.query,
                json.dumps(budget_payload, ensure_ascii=False),
                json.dumps(built["pack"], ensure_ascii=False),
                built["digest"],
            ),
        )
        con.commit()

        payload = success_envelope(
            rid,
            BuildContextPackData(
                run_id=run_id,
                contextpack_id=contextpack_id,
                digest=built["digest"],
                pack=built["pack"],
                report=built["report"],
            ).model_dump(),
        )
        store_idempotency(
            con,
            project_id=body.project_id,
            workspace_id=body.workspace_id,
            operation_id="buildContextPack",
            idempotency_key=idem_key,
            request_hash=request_hash,
            status_code=200,
            response_payload=payload,
        )
        return JSONResponse(content=payload)
    except BudgetExceeded as e:
        return error_envelope(
            rid,
            "UMK_ERR_VALIDATION",
            "Budget exceeded",
            status_code=400,
            details={"required": e.required, "available": e.available},
        )
    except Exception as e:
        return error_envelope(rid, "UMK_ERR_INTERNAL", str(e), status_code=500)
    finally:
        con.close()
