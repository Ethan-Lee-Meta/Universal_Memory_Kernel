from __future__ import annotations

import json

from ..core.ids import ulid
from ..core.timeutil import iso_utc_now


def record_eval_result(
    con,
    *,
    project_id: str,
    workspace_id: str,
    run_id: str,
    eval_type: str,
    score: float,
    verdict: str,
    details: dict | None = None,
    target_type: str = "run",
    target_id: str | None = None,
) -> None:
    """Persist an immutable evaluation result record."""
    eval_id = f"eval_{ulid()}"
    created_at = iso_utc_now()
    target_id = target_id or run_id
    details_json = json.dumps(details or {}, ensure_ascii=False)
    con.execute(
        """
        INSERT INTO eval_result(eval_id, project_id, workspace_id, run_id,
                                 eval_type, target_type, target_id, score,
                                 verdict, details_json, created_at)
        VALUES(?,?,?,?,?,?,?,?,?,?,?);
        """,
        (
            eval_id,
            project_id,
            workspace_id,
            run_id,
            eval_type,
            target_type,
            target_id,
            float(score),
            verdict,
            details_json,
            created_at,
        ),
    )
