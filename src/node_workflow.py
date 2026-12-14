"""通用专业节点执行、评分、成果与流转。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.node_specs import build_workspace_defaults, get_node_spec, triggered_rule_keys
from src.professional_kb import get_professional_node


def _active_node(
    database_path: str | Path,
    user_id: int,
    project_id: int,
    node_key: str,
) -> dict[str, Any]:
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT pni.*
            FROM project_node_instance pni
            JOIN project p ON p.id = pni.project_id
            WHERE p.id = ? AND p.user_id = ? AND p.status = '进行中'
              AND pni.node_key = ? AND pni.status = '进行中'
            """,
            (project_id, user_id, node_key),
        ).fetchone()
    if row is None:
        raise ValueError("当前项目已经离开这个专业节点，请刷新页面。")
    return dict(row)


def get_or_create_workspace(
    database_path: str | Path,
    user_id: int,
    project: dict[str, Any],
) -> dict[str, Any]:
    """为当前专业节点读取或建立持久化草稿。"""
    node = project.get("current_node")
    if not node:
        raise ValueError("当前项目没有进行中的专业节点。")
    node_key = str(node["node_key"])
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前节点还没有可执行工作区定义。")
    active = _active_node(database_path, user_id, int(project["id"]), node_key)
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM node_workspace WHERE node_instance_id = ?",
            (active["id"],),
        ).fetchone()
        if row is None:
            defaults = build_workspace_defaults(node_key, project)
            checklist = [
                {"key": field["key"], "label": field["label"], "complete": False}
                for field in spec["fields"]
            ]
            connection.execute(
                """
                INSERT INTO node_workspace(project_id, node_instance_id, form_data_json, checklist_json)
                VALUES (?, ?, ?, ?)
                """,
                (
                    project["id"],
                    active["id"],
                    json.dumps(defaults, ensure_ascii=False),
                    json.dumps(checklist, ensure_ascii=False),
                ),
            )
            connection.commit()
            return {"form_data": defaults, "checklist": checklist}
        result = dict(row)
        return {
            "form_data": json.loads(result["form_data_json"]),
            "checklist": json.loads(result["checklist_json"]),
        }


def save_workspace(
    database_path: str | Path,
    user_id: int,
    project_id: int,
    node_key: str,
    form_data: dict[str, str],
) -> dict[str, Any]:
    """保存草稿并返回真实填写进度。"""
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前节点没有工作区定义。")
    active = _active_node(database_path, user_id, project_id, node_key)
    normalized = {
        field["key"]: str(form_data.get(field["key"], "")).strip()
        for field in spec["fields"]
    }
    checklist = [
        {
            "key": field["key"],
            "label": field["label"],
            "complete": bool(normalized[field["key"]]),
        }
        for field in spec["fields"]
    ]
    with closing(connect(database_path)) as connection:
        connection.execute(
            """
            INSERT INTO node_workspace(project_id, node_instance_id, form_data_json, checklist_json)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(node_instance_id) DO UPDATE SET
                form_data_json = excluded.form_data_json,
                checklist_json = excluded.checklist_json,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                project_id,
                active["id"],
                json.dumps(normalized, ensure_ascii=False),
                json.dumps(checklist, ensure_ascii=False),
            ),
        )
        connection.execute(
            "UPDATE project SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (project_id,),
        )
        connection.commit()
    completed = sum(1 for item in checklist if item["complete"])
    return {
        "form_data": normalized,
        "checklist": checklist,
        "completed": completed,
        "total": len(checklist),
    }


def evaluate_node_submission(
    database_path: str | Path,
    node_key: str,
    form_data: dict[str, str],
) -> dict[str, Any]:
    """依据节点任务的可观察规则计算可修复扣分。"""
    package = get_professional_node(database_path, node_key)
    if package is None or not package["tasks"]:
        raise ValueError("当前节点的专业任务没有正确初始化。")
    rules = {
        item["rule_key"]: item
        for item in package["tasks"][0]["deduction_rules"]
    }
    deductions: list[dict[str, Any]] = []
    for rule_key in triggered_rule_keys(node_key, form_data):
        rule = rules.get(rule_key)
        if rule is None:
            raise ValueError(f"节点扣分规则缺失：{rule_key}")
        deductions.append(
            {
                "rule_key": rule_key,
                "title": rule["title"],
                "points": int(rule["deduction_points"]),
                "reason": rule["condition_description"],
                "repair": rule["repair_guidance"],
            }
        )
    base_score = int(package["tasks"][0]["base_score"])
    deduction_points = sum(item["points"] for item in deductions)
    return {
        "base_score": base_score,
        "deduction_points": deduction_points,
        "final_score": max(0, base_score - deduction_points),
        "deductions": deductions,
        "status": "已完成" if not deductions else "待修改",
    }


def submit_node_workspace(
    database_path: str | Path,
    user_id: int,
    project_id: int,
    node_key: str,
    *,
    decision: str,
    form_data: dict[str, str],
) -> dict[str, Any]:
    """提交节点成果；达标后依据知识底座规则流转到下一节点。"""
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前节点没有可提交的工作区。")
    normalized = {
        field["key"]: str(form_data.get(field["key"], "")).strip()
        for field in spec["fields"]
    }
    missing = [field["label"] for field in spec["fields"] if not normalized[field["key"]]]
    if missing:
        raise ValueError(f"请先完成：{'、'.join(missing[:3])}。")
    selected_decision = str(decision).strip()
    if selected_decision not in spec["decision_options"]:
        raise ValueError("请选择当前节点提供的结论。")
    active = _active_node(database_path, user_id, project_id, node_key)
    save_workspace(database_path, user_id, project_id, node_key, normalized)
    package = get_professional_node(database_path, node_key)
    if package is None or not package["tasks"]:
        raise ValueError("当前节点专业任务包尚未初始化。")
    task = package["tasks"][0]
    evaluation = evaluate_node_submission(database_path, node_key, normalized)
    next_node_key = str(task["next_node_rules"].get(selected_decision, node_key))

    with closing(connect(database_path)) as connection:
        revision = int(
            connection.execute(
                "SELECT COALESCE(MAX(revision), 0) + 1 AS value FROM project_node_submission WHERE node_instance_id = ?",
                (active["id"],),
            ).fetchone()["value"]
        )
        cursor = connection.execute(
            """
            INSERT INTO project_node_submission(
                project_id, node_instance_id, task_template_id, decision, content_json,
                base_score, deduction_points, final_score, deductions_json, status, revision
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                active["id"],
                task["id"],
                selected_decision,
                json.dumps(normalized, ensure_ascii=False),
                evaluation["base_score"],
                evaluation["deduction_points"],
                evaluation["final_score"],
                json.dumps(evaluation["deductions"], ensure_ascii=False),
                evaluation["status"],
                revision,
            ),
        )
        submission_id = int(cursor.lastrowid)
        artifact_revision = int(
            connection.execute(
                """
                SELECT COALESCE(MAX(revision), 0) + 1 AS value
                FROM project_artifact
                WHERE node_instance_id = ? AND artifact_type = ?
                """,
                (active["id"], package["professional_output"]),
            ).fetchone()["value"]
        )
        connection.execute(
            """
            INSERT INTO project_artifact(
                project_id, node_instance_id, artifact_type, title, content_json,
                status, revision, score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                active["id"],
                package["professional_output"],
                f"{package['professional_output']} · 第{revision}次提交",
                json.dumps(
                    {
                        "decision": selected_decision,
                        "fields": normalized,
                        "submission_id": submission_id,
                    },
                    ensure_ascii=False,
                ),
                "已验证" if evaluation["status"] == "已完成" else "已提交",
                artifact_revision,
                evaluation["final_score"],
            ),
        )

        advanced = False
        project_completed = False
        if evaluation["status"] == "已完成" and next_node_key != node_key:
            connection.execute(
                """
                UPDATE project_node_instance
                SET status = '已完成', decision_key = ?, decision_title = ?,
                    rationale = ?, completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    selected_decision,
                    selected_decision,
                    f"节点成果第{revision}次提交达到当前专业任务要求。",
                    active["id"],
                ),
            )
            if next_node_key == "project_completed":
                connection.execute(
                    """
                    UPDATE project
                    SET status = '已完成', active_node_key = 'project_completed',
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (project_id,),
                )
                project_completed = True
            else:
                next_sequence = int(active["sequence"]) + 1
                connection.execute(
                    """
                    INSERT INTO project_node_instance(project_id, node_key, sequence, status)
                    VALUES (?, ?, ?, '进行中')
                    ON CONFLICT(project_id, node_key) DO UPDATE SET
                        status = '进行中', sequence = excluded.sequence,
                        started_at = CURRENT_TIMESTAMP, completed_at = NULL
                    """,
                    (project_id, next_node_key, next_sequence),
                )
                connection.execute(
                    """
                    UPDATE project
                    SET active_node_key = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?
                    """,
                    (next_node_key, project_id),
                )
                advanced = True
        else:
            connection.execute(
                "UPDATE project SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (project_id,),
            )
        connection.commit()

    return {
        **evaluation,
        "decision": selected_decision,
        "next_node_key": next_node_key,
        "advanced": advanced,
        "project_completed": project_completed,
        "revision": revision,
    }


def list_project_artifacts(
    database_path: str | Path,
    project_id: int,
) -> list[dict[str, Any]]:
    with closing(connect(database_path)) as connection:
        rows = fetch_all(
            connection,
            """
            SELECT pa.*, jnt.title AS node_title
            FROM project_artifact pa
            LEFT JOIN project_node_instance pni ON pni.id = pa.node_instance_id
            LEFT JOIN journey_node_template jnt ON jnt.node_key = pni.node_key
            WHERE pa.project_id = ?
            ORDER BY pa.updated_at DESC, pa.id DESC
            """,
            (project_id,),
        )
    for row in rows:
        row["content"] = json.loads(row.pop("content_json"))
    return rows


def get_node_revision_growth(
    database_path: str | Path,
    node_instance_id: int,
) -> dict[str, Any] | None:
    """比较同一节点最近两次提交，呈现真实修订带来的成长。"""
    with closing(connect(database_path)) as connection:
        rows = fetch_all(
            connection,
            """
            SELECT revision, final_score, deductions_json, status, submitted_at
            FROM professional_task_submission
            WHERE node_instance_id = ?
            UNION ALL
            SELECT revision, final_score, deductions_json, status, submitted_at
            FROM project_node_submission
            WHERE node_instance_id = ?
            ORDER BY revision
            """,
            (node_instance_id, node_instance_id),
        )
    if not rows:
        return None
    revisions: list[dict[str, Any]] = []
    for row in rows:
        deductions = json.loads(row.pop("deductions_json"))
        row["deductions"] = deductions
        row["deduction_keys"] = [item["rule_key"] for item in deductions]
        revisions.append(row)
    result: dict[str, Any] = {
        "revision_count": len(revisions),
        "latest": revisions[-1],
        "previous": revisions[-2] if len(revisions) > 1 else None,
        "score_delta": 0,
        "resolved": [],
        "new_gaps": [],
    }
    if len(revisions) > 1:
        previous = revisions[-2]
        latest = revisions[-1]
        previous_map = {item["rule_key"]: item for item in previous["deductions"]}
        latest_map = {item["rule_key"]: item for item in latest["deductions"]}
        result["score_delta"] = int(latest["final_score"]) - int(previous["final_score"])
        result["resolved"] = [
            item["title"] for key, item in previous_map.items() if key not in latest_map
        ]
        result["new_gaps"] = [
            item["title"] for key, item in latest_map.items() if key not in previous_map
        ]
    return result


def project_completion_summary(
    database_path: str | Path,
    project_id: int,
) -> dict[str, int]:
    with closing(connect(database_path)) as connection:
        node_counts = connection.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN status = '已完成' THEN 1 ELSE 0 END) AS completed
            FROM project_node_instance WHERE project_id = ?
            """,
            (project_id,),
        ).fetchone()
        artifact_count = connection.execute(
            "SELECT COUNT(*) AS value FROM project_artifact WHERE project_id = ?",
            (project_id,),
        ).fetchone()["value"]
        message_count = connection.execute(
            """
            SELECT COUNT(*) AS value FROM chat_message cm
            JOIN conversation c ON c.id = cm.conversation_id
            WHERE c.project_id = ?
            """,
            (project_id,),
        ).fetchone()["value"]
    return {
        "total_nodes": int(node_counts["total"] or 0),
        "completed_nodes": int(node_counts["completed"] or 0),
        "artifacts": int(artifact_count),
        "messages": int(message_count),
    }
