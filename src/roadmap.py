"""长期学习方案生成与持久化。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.models import RoadmapInput


STAGES = ("目标澄清", "场景实践", "成果形成", "反思改进", "成长验证")
FOCUS_ABILITIES = (
    "市场分析能力",
    "项目执行能力",
    "团队协作能力",
    "创新创业能力",
    "反思改进能力",
)


def _week_allocations(duration_weeks: int) -> list[int]:
    allocations = [1, 1, 1, 1, 1]
    priority = (1, 2, 3, 4, 0)
    for index in range(duration_weeks - len(allocations)):
        allocations[priority[index % len(priority)]] += 1
    return allocations


def _milestone_templates(roadmap: RoadmapInput) -> list[dict[str, Any]]:
    goal = roadmap.goal.strip()
    focus = roadmap.focus_ability.strip()
    weekly_minutes = roadmap.weekly_hours * 60
    task_minutes = max(30, weekly_minutes // 3)
    return [
        {
            "stage": "目标澄清",
            "title": "把目标变成可验证的问题",
            "objective": f"围绕“{goal}”明确服务对象、当前基线和最终成功标准。",
            "expected_output": "一页目标定义与学习基线说明",
            "success_criteria": ["目标对象和问题可以用一句话说明", "至少包含一个可核验的成功指标"],
            "tasks": [
                ("明确对象与问题", f"写清“{goal}”面向谁、解决什么具体问题。", "一条目标问题陈述", "包含对象、场景和问题"),
                ("记录当前基线", f"结合当前情况“{roadmap.current_situation.strip()}”列出已有成果与缺口。", "一份基线清单", "已有成果和主要缺口均有记录"),
                ("确定成功标准", f"为{focus}和项目目标各设置一个可观察指标。", "一组成功指标", "指标能通过成果或反馈验证"),
            ],
        },
        {
            "stage": "场景实践",
            "title": "在真实场景中收集证据",
            "objective": f"围绕“{goal}”开展真实用户、团队或项目行动，积累{focus}证据。",
            "expected_output": "真实行动记录与证据清单",
            "success_criteria": ["至少完成一次真实场景行动", "记录对象、过程、结果和原始反馈"],
            "tasks": [
                ("设计实践任务", "确定行动对象、步骤、时间和记录方式。", "一份实践任务单", "任务包含对象、步骤和截止时间"),
                ("完成真实行动", f"在真实项目中执行任务，并重点记录与{focus}有关的行为。", "过程记录或原始材料", "至少保留一份可追溯原始证据"),
                ("整理关键发现", "区分事实、判断和仍待验证的假设。", "关键发现清单", "每条判断能够对应原始记录"),
            ],
        },
        {
            "stage": "成果形成",
            "title": "形成可以测试的最小成果",
            "objective": f"把“{goal}”转化为可展示、可试用或可评价的阶段成果。",
            "expected_output": "最小成果与测试记录",
            "success_criteria": ["成果能够被他人实际查看或试用", "至少获得一次来自真实对象的反馈"],
            "tasks": [
                ("定义最小成果", "只保留最能验证核心目标的功能或内容。", "最小成果范围说明", "范围能在当前周期内完成"),
                ("制作并展示成果", "完成一个可演示版本，并保留版本或过程记录。", "可演示的阶段成果", "他人能够理解并完成一次体验"),
                ("开展一次测试", "邀请真实对象体验，记录接受、疑问和失败点。", "测试观察与反馈记录", "反馈包含原话或可核验行为"),
            ],
        },
        {
            "stage": "反思改进",
            "title": "依据证据完成一次改进",
            "objective": f"使用前一阶段证据识别“{goal}”中的关键问题，并实施调整。",
            "expected_output": "问题分析、改进版本与取舍说明",
            "success_criteria": ["问题判断引用具体证据", "改进前后存在可比较的版本或结果"],
            "tasks": [
                ("定位关键问题", "从反馈中选择一个影响最大的具体问题。", "问题与证据对应表", "问题至少对应一条原始证据"),
                ("提出改进假设", f"说明问题原因，以及需要如何运用{focus}进行调整。", "原因与改进假设", "假设包含原因、动作和预期变化"),
                ("实施并记录改进", "完成一个新版成果，记录与旧版的具体差异。", "新版成果与版本对比", "至少说明一项保留和一项调整"),
            ],
        },
        {
            "stage": "成长验证",
            "title": "验证成果与能力变化",
            "objective": f"比较前后证据，判断“{goal}”和{focus}是否取得真实进展。",
            "expected_output": "前后对比与下一轮学习结论",
            "success_criteria": ["使用同一标准比较前后结果", "明确已达成、未达成和下一步"],
            "tasks": [
                ("重新执行关键测试", "使用与前一轮相同或可比的方式再次测试。", "新一轮测试记录", "测试条件和评价标准可比较"),
                ("比较前后证据", f"对比项目结果与{focus}表现，说明变化及其依据。", "前后证据对比表", "每个变化结论都引用具体材料"),
                ("形成下一轮决定", "判断继续、补强或调整方向，并写出理由。", "下一轮行动决定", "决定包含理由、任务和预期成果"),
            ],
        },
    ]


def build_roadmap_plan(roadmap: RoadmapInput) -> dict[str, Any]:
    """生成完整、确定性的五阶段长期学习方案。"""
    roadmap.validate()
    allocations = _week_allocations(int(roadmap.duration_weeks))
    templates = _milestone_templates(roadmap)
    milestones: list[dict[str, Any]] = []
    week_cursor = 1
    for sequence, (template, weeks) in enumerate(zip(templates, allocations), 1):
        week_end = week_cursor + weeks - 1
        tasks = []
        task_minutes = max(30, int(roadmap.weekly_hours) * 60 * weeks // 3)
        for position, (title, description, output, criterion) in enumerate(template["tasks"], 1):
            tasks.append(
                {
                    "position": position,
                    "title": title,
                    "description": description,
                    "estimated_minutes": task_minutes,
                    "expected_output": output,
                    "success_criteria": criterion,
                }
            )
        milestones.append(
            {
                "sequence": sequence,
                "stage": template["stage"],
                "title": template["title"],
                "objective": template["objective"],
                "week_start": week_cursor,
                "week_end": week_end,
                "expected_output": template["expected_output"],
                "success_criteria": template["success_criteria"],
                "status": "进行中" if sequence == 1 else "待开始",
                "tasks": tasks,
            }
        )
        week_cursor = week_end + 1
    return {
        "goal": roadmap.goal.strip(),
        "current_situation": roadmap.current_situation.strip(),
        "duration_weeks": int(roadmap.duration_weeks),
        "weekly_hours": int(roadmap.weekly_hours),
        "focus_ability": roadmap.focus_ability.strip(),
        "milestones": milestones,
    }


def create_roadmap(database_path: str | Path, user_id: int, roadmap: RoadmapInput) -> int:
    """创建一份新的进行中路线，并归档该学习者此前的路线。"""
    plan = build_roadmap_plan(roadmap)
    with closing(connect(database_path)) as connection:
        connection.execute(
            "UPDATE learning_roadmap SET status = '已归档', updated_at = CURRENT_TIMESTAMP "
            "WHERE user_id = ? AND status = '进行中'",
            (user_id,),
        )
        cursor = connection.execute(
            """
            INSERT INTO learning_roadmap(
                user_id, goal, current_situation, duration_weeks, weekly_hours, focus_ability
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                plan["goal"],
                plan["current_situation"],
                plan["duration_weeks"],
                plan["weekly_hours"],
                plan["focus_ability"],
            ),
        )
        roadmap_id = int(cursor.lastrowid)
        for milestone in plan["milestones"]:
            milestone_cursor = connection.execute(
                """
                INSERT INTO roadmap_milestone(
                    roadmap_id, sequence, stage, title, objective, week_start, week_end,
                    expected_output, success_criteria_json, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    roadmap_id,
                    milestone["sequence"],
                    milestone["stage"],
                    milestone["title"],
                    milestone["objective"],
                    milestone["week_start"],
                    milestone["week_end"],
                    milestone["expected_output"],
                    json.dumps(milestone["success_criteria"], ensure_ascii=False),
                    milestone["status"],
                ),
            )
            milestone_id = int(milestone_cursor.lastrowid)
            for task in milestone["tasks"]:
                connection.execute(
                    """
                    INSERT INTO roadmap_task(
                        milestone_id, position, title, description, estimated_minutes,
                        expected_output, success_criteria
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        milestone_id,
                        task["position"],
                        task["title"],
                        task["description"],
                        task["estimated_minutes"],
                        task["expected_output"],
                        task["success_criteria"],
                    ),
                )
        connection.commit()
    return roadmap_id


def get_active_roadmap(database_path: str | Path, user_id: int) -> dict[str, Any] | None:
    """读取当前路线，并返回嵌套的里程碑与短期任务。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM learning_roadmap WHERE user_id = ? AND status IN ('进行中', '已完成') "
            "ORDER BY CASE status WHEN '进行中' THEN 0 ELSE 1 END, id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        if row is None:
            return None
        result = dict(row)
        milestones = fetch_all(
            connection,
            "SELECT * FROM roadmap_milestone WHERE roadmap_id = ? ORDER BY sequence",
            (result["id"],),
        )
        for milestone in milestones:
            milestone["success_criteria"] = json.loads(milestone.pop("success_criteria_json"))
            milestone["tasks"] = fetch_all(
                connection,
                "SELECT * FROM roadmap_task WHERE milestone_id = ? ORDER BY position, id",
                (milestone["id"],),
            )
    result["milestones"] = milestones
    result["current_milestone"] = next(
        (item for item in milestones if item["status"] == "进行中"),
        None,
    )
    return result


def set_task_completion(
    database_path: str | Path,
    user_id: int,
    task_id: int,
    completed: bool,
) -> None:
    """更新当前学习者路线中的一项短期任务。"""
    status = "已完成" if completed else "待完成"
    completed_at = "CURRENT_TIMESTAMP" if completed else "NULL"
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            f"""
            UPDATE roadmap_task
            SET status = ?, completed_at = {completed_at}
            WHERE id = ? AND milestone_id IN (
                SELECT rm.id
                FROM roadmap_milestone rm
                JOIN learning_roadmap lr ON lr.id = rm.roadmap_id
                WHERE lr.user_id = ? AND lr.status = '进行中'
            )
            """,
            (status, task_id, user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("当前学习方案中不存在这项任务。")
        connection.commit()


def roadmap_progress(roadmap: dict[str, Any]) -> dict[str, int | float]:
    """计算已验证阶段和当前行动的真实完成度。"""
    milestones = roadmap.get("milestones", [])
    completed_milestones = sum(1 for item in milestones if item["status"] == "已完成")
    current = roadmap.get("current_milestone")
    tasks = current.get("tasks", []) if current else []
    completed_tasks = sum(1 for item in tasks if item["status"] == "已完成")
    return {
        "completed_milestones": completed_milestones,
        "total_milestones": len(milestones),
        "journey_ratio": completed_milestones / len(milestones) if milestones else 0.0,
        "completed_tasks": completed_tasks,
        "total_tasks": len(tasks),
        "task_ratio": completed_tasks / len(tasks) if tasks else 0.0,
    }
