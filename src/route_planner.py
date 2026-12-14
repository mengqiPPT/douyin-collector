"""阶段检查点的路线选项生成、存取与执行。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.models import ReviewResult


def build_route_options(result: ReviewResult, roadmap: dict[str, Any]) -> list[dict[str, Any]]:
    """依据阶段诊断生成三条有明确取舍的下一步路线。"""
    current = roadmap["current_milestone"]
    next_milestone = next(
        (
            item
            for item in roadmap["milestones"]
            if int(item["sequence"]) == int(current["sequence"]) + 1
        ),
        None,
    )
    weakest = min(result.diagnosis.gaps, key=lambda item: item.score)
    other_gaps = [item for item in result.diagnosis.gaps if item.ability != weakest.ability]
    alternate_ability = other_gaps[0].ability if other_gaps else roadmap["focus_ability"]
    learning_path = result.learning_path or {}
    reinforce_steps = list(learning_path.get("action_steps", []))
    if not reinforce_steps:
        reinforce_steps = [
            f"补充一份与{weakest.ability}有关的原始成果或反馈。",
            "对照阶段验收标准说明证据仍缺少什么。",
            "完成一次补充行动并记录结果。",
        ]

    if next_milestone:
        advance_title = f"按计划进入{next_milestone['stage']}"
        advance_description = next_milestone["objective"]
        advance_output = next_milestone["expected_output"]
        advance_steps = [task["description"] for task in next_milestone["tasks"]]
        advance_stage = next_milestone["stage"]
        advance_minutes = sum(int(task["estimated_minutes"]) for task in next_milestone["tasks"])
        advance_workload = f"约{max(1, round(advance_minutes / 60))}小时"
    else:
        advance_title = "完成本轮学习旅程"
        advance_description = "整理五个阶段的关键成果，形成最终成长结论。"
        advance_output = "完整学习档案与下一轮目标"
        advance_steps = ["整理关键成果", "比较前后证据", "写出下一轮目标与理由"]
        advance_stage = current["stage"]
        advance_workload = "约2小时"

    recommend_reinforce = float(weakest.score) < 55
    options = [
        {
            "option_key": "reinforce",
            "title": "补强关键证据",
            "description": f"留在{current['stage']}，先解决最影响判断的证据缺口。",
            "workload": "约2–3小时",
            "expected_output": learning_path.get("expected_output", "一份补充证据与改进记录"),
            "reason": f"{weakest.conclusion}。{weakest.basis}",
            "target_stage": current["stage"],
            "target_ability": weakest.ability,
            "action_steps": reinforce_steps,
            "recommended": recommend_reinforce,
        },
        {
            "option_key": "advance",
            "title": advance_title,
            "description": advance_description,
            "workload": advance_workload,
            "expected_output": advance_output,
            "reason": (
                "当前最低能力证据已经达到基础推进阈值，可以在下一阶段继续补充证据。"
                if not recommend_reinforce
                else "如果你确认本阶段成果已经满足验收标准，可以选择推进，但需要承担证据不足的风险。"
            ),
            "target_stage": advance_stage,
            "target_ability": roadmap["focus_ability"],
            "action_steps": advance_steps,
            "recommended": not recommend_reinforce,
        },
        {
            "option_key": "refocus",
            "title": f"调整学习重点：{alternate_ability}",
            "description": "保持长期目标不变，把下一轮的能力训练重点切换到另一个明显缺口。",
            "workload": "约1–2小时",
            "expected_output": f"一份{alternate_ability}基线与专项行动记录",
            "reason": f"本轮诊断同时发现{alternate_ability}证据不足，调整重点可以避免只强化单一能力。",
            "target_stage": current["stage"],
            "target_ability": alternate_ability,
            "action_steps": [
                f"回看本轮与{alternate_ability}有关的证据缺口。",
                f"为{alternate_ability}设置一个可观察指标。",
                "完成一次专项行动并保留原始成果。",
            ],
            "recommended": False,
        },
    ]
    return options


def save_route_options(
    database_path: str | Path,
    user_id: int,
    roadmap_id: int,
    milestone_id: int,
    record_id: int,
    options: list[dict[str, Any]],
) -> None:
    """保存一次检查点的全部路线选项。"""
    if len(options) < 2:
        raise ValueError("检查点至少需要两个路线选项。")
    with closing(connect(database_path)) as connection:
        owner = connection.execute(
            "SELECT 1 FROM learning_roadmap WHERE id = ? AND user_id = ?",
            (roadmap_id, user_id),
        ).fetchone()
        if owner is None:
            raise ValueError("学习方案不存在或不属于当前学习者。")
        for option in options:
            connection.execute(
                """
                INSERT OR IGNORE INTO route_option(
                    roadmap_id, milestone_id, record_id, option_key, title, description,
                    workload, expected_output, reason, target_stage, target_ability,
                    action_steps_json, recommended
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    roadmap_id,
                    milestone_id,
                    record_id,
                    option["option_key"],
                    option["title"],
                    option["description"],
                    option["workload"],
                    option["expected_output"],
                    option["reason"],
                    option["target_stage"],
                    option["target_ability"],
                    json.dumps(option["action_steps"], ensure_ascii=False),
                    int(bool(option["recommended"])),
                ),
            )
        connection.commit()


def get_pending_route_options(database_path: str | Path, user_id: int) -> list[dict[str, Any]]:
    """读取最近一次尚未做出选择的检查点选项。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT ro.record_id
            FROM route_option ro
            JOIN learning_roadmap lr ON lr.id = ro.roadmap_id
            WHERE lr.user_id = ? AND lr.status = '进行中'
            GROUP BY ro.record_id
            HAVING SUM(ro.selected) = 0
            ORDER BY ro.record_id DESC
            LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if row is None:
            return []
        options = fetch_all(
            connection,
            "SELECT * FROM route_option WHERE record_id = ? ORDER BY recommended DESC, id",
            (row["record_id"],),
        )
    for option in options:
        option["action_steps"] = json.loads(option.pop("action_steps_json"))
        option["recommended"] = bool(option["recommended"])
        option["selected"] = bool(option["selected"])
    return options


def select_route_option(database_path: str | Path, user_id: int, option_id: int) -> None:
    """执行学生选择，并更新里程碑、任务或重点能力。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT ro.*, rm.sequence
            FROM route_option ro
            JOIN roadmap_milestone rm ON rm.id = ro.milestone_id
            JOIN learning_roadmap lr ON lr.id = ro.roadmap_id
            WHERE ro.id = ? AND lr.user_id = ? AND lr.status = '进行中'
            """,
            (option_id, user_id),
        ).fetchone()
        if row is None:
            raise ValueError("路线选项不存在或已经失效。")
        option = dict(row)
        already_selected = connection.execute(
            "SELECT 1 FROM route_option WHERE record_id = ? AND selected = 1",
            (option["record_id"],),
        ).fetchone()
        if already_selected:
            raise ValueError("这个检查点已经完成路线选择。")

        connection.execute(
            "UPDATE route_option SET selected = 1, selected_at = CURRENT_TIMESTAMP WHERE id = ?",
            (option_id,),
        )
        if option["option_key"] == "advance":
            connection.execute(
                "UPDATE roadmap_milestone SET status = '已完成', completed_at = CURRENT_TIMESTAMP WHERE id = ?",
                (option["milestone_id"],),
            )
            next_row = connection.execute(
                "SELECT id FROM roadmap_milestone WHERE roadmap_id = ? AND sequence = ?",
                (option["roadmap_id"], int(option["sequence"]) + 1),
            ).fetchone()
            if next_row:
                connection.execute(
                    "UPDATE roadmap_milestone SET status = '进行中' WHERE id = ?",
                    (next_row["id"],),
                )
            else:
                connection.execute(
                    "UPDATE learning_roadmap SET status = '已完成', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (option["roadmap_id"],),
                )
        else:
            if option["option_key"] == "refocus":
                connection.execute(
                    "UPDATE learning_roadmap SET focus_ability = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                    (option["target_ability"], option["roadmap_id"]),
                )
            max_position = connection.execute(
                "SELECT COALESCE(MAX(position), 0) AS value FROM roadmap_task WHERE milestone_id = ?",
                (option["milestone_id"],),
            ).fetchone()["value"]
            action_steps = json.loads(option["action_steps_json"])
            for offset, action in enumerate(action_steps, 1):
                connection.execute(
                    """
                    INSERT INTO roadmap_task(
                        milestone_id, position, title, description, estimated_minutes,
                        expected_output, success_criteria
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        option["milestone_id"],
                        int(max_position) + offset,
                        f"路线行动 {offset}",
                        action,
                        45,
                        option["expected_output"],
                        "形成可追溯成果，并能说明它如何回应当前证据缺口",
                    ),
                )
        connection.commit()
