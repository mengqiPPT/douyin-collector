"""学习旅程图、证据图谱与档案所需的数据聚合。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all


def _decode(value: str | None, fallback: Any) -> Any:
    if not value:
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


def get_journey_snapshot(database_path: str | Path, user_id: int) -> dict[str, Any]:
    with closing(connect(database_path)) as connection:
        records = fetch_all(
            connection,
            """
            SELECT lr.*, r.summary AS report_summary
            FROM learning_record lr
            LEFT JOIN report r ON r.record_id = lr.id
            WHERE lr.user_id = ? ORDER BY lr.id
            """,
            (user_id,),
        )
        evidence = fetch_all(
            connection,
            """
            SELECT e.* FROM evidence e
            JOIN learning_record lr ON lr.id = e.record_id
            WHERE lr.user_id = ? ORDER BY e.id
            """,
            (user_id,),
        )
        states = fetch_all(
            connection,
            "SELECT * FROM learning_state WHERE user_id = ? ORDER BY record_id, ability",
            (user_id,),
        )
        paths = fetch_all(
            connection,
            "SELECT * FROM learning_path WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        )
        verifications = fetch_all(
            connection,
            "SELECT * FROM verification WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        )
        reports = fetch_all(
            connection,
            "SELECT * FROM report WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        )

    for path in paths:
        path["action_steps"] = _decode(path.pop("action_steps_json"), [])
        path["success_criteria"] = _decode(path.pop("success_criteria_json"), [])
        path["resource_ids"] = _decode(path.pop("resource_ids_json"), [])
    for item in verifications:
        item["improvements"] = _decode(item.pop("improvements_json"), [])
        item["remaining_gaps"] = _decode(item.pop("remaining_gaps_json"), [])
        item["next_stage"] = _decode(item.pop("next_stage_json"), {})
    for report in reports:
        report["content"] = _decode(report.pop("content_json"), {})

    latest_record_id = int(records[-1]["id"]) if records else None
    latest_states = [item for item in states if int(item["record_id"]) == latest_record_id]
    dimensions: dict[str, int] = {}
    for item in evidence:
        dimensions[item["dimension"]] = dimensions.get(item["dimension"], 0) + 1
    return {
        "records": records,
        "evidence": evidence,
        "states": states,
        "latest_states": latest_states,
        "paths": paths,
        "verifications": verifications,
        "reports": reports,
        "evidence_dimensions": dimensions,
    }
