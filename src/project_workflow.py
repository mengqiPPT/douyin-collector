"""真实创业项目节点工作流。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.professional_kb import get_professional_node


ORGANIZATION_FACT_LABELS = {
    "charging_status": "是否已经对外收费",
    "contract_need": "是否需要以项目名义签订合同",
    "invoice_need": "客户是否需要发票",
    "investment_status": "是否准备接受外部投资",
    "cooperation_horizon": "核心成员准备合作多久",
    "real_transactions": "已经完成的真实交易数量",
}


def _require_text(value: object, label: str) -> str:
    text = str(value).strip()
    if not text:
        raise ValueError(f"请填写{label}。")
    return text


def create_project(
    database_path: str | Path,
    user_id: int,
    *,
    name: str,
    description: str,
    member_count: int,
    location: str,
    initial_node_key: str = "organization_form_decision",
) -> int:
    """创建当前项目，并从识别出的学习旅程节点开始。"""
    project_name = _require_text(name, "项目名称")
    project_description = _require_text(description, "项目介绍")
    project_location = _require_text(location, "项目所在城市")
    members = int(member_count)
    if not 1 <= members <= 99:
        raise ValueError("项目成员人数需要在1至99人之间。")
    allowed_initial_nodes = {
        "organization_form_decision",
        "team_governance",
        "company_registration_preparation",
        "market_validation",
    }
    if initial_node_key not in allowed_initial_nodes:
        raise ValueError("项目起始节点不受支持。")
    with closing(connect(database_path)) as connection:
        connection.execute(
            "UPDATE project SET status = '已归档', updated_at = CURRENT_TIMESTAMP "
            "WHERE user_id = ? AND status = '进行中'",
            (user_id,),
        )
        cursor = connection.execute(
            """
            INSERT INTO project(
                user_id, name, description, member_count, location, active_node_key
            )
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                project_name,
                project_description,
                members,
                project_location,
                initial_node_key,
            ),
        )
        project_id = int(cursor.lastrowid)
        connection.execute(
            """
            INSERT INTO project_node_instance(project_id, node_key, sequence)
            VALUES (?, ?, 1)
            """,
            (project_id, initial_node_key),
        )
        connection.commit()
    return project_id


def _hydrate_project(connection: Any, row: Any) -> dict[str, Any]:
    project = dict(row)
    nodes = fetch_all(
        connection,
        """
        SELECT pni.*, jnt.title, jnt.stage, jnt.professional_output
        FROM project_node_instance pni
        JOIN journey_node_template jnt ON jnt.node_key = pni.node_key
        WHERE pni.project_id = ?
        ORDER BY pni.sequence
        """,
        (project["id"],),
    )
    current = next((item for item in nodes if item["status"] == "进行中"), None)
    for node in nodes:
        node["facts"] = fetch_all(
            connection,
            "SELECT fact_key, label, value FROM project_fact WHERE node_instance_id = ? ORDER BY id",
            (node["id"],),
        )
        latest = connection.execute(
            """
            SELECT * FROM professional_task_submission
            WHERE node_instance_id = ?
            ORDER BY revision DESC, id DESC LIMIT 1
            """,
            (node["id"],),
        ).fetchone()
        if latest:
            node["latest_submission"] = dict(latest)
            node["latest_submission"]["deductions"] = json.loads(
                node["latest_submission"].pop("deductions_json")
            )
        else:
            node["latest_submission"] = None
        generic = connection.execute(
            """
            SELECT * FROM project_node_submission
            WHERE node_instance_id = ?
            ORDER BY revision DESC, id DESC LIMIT 1
            """,
            (node["id"],),
        ).fetchone()
        if generic:
            node["latest_node_submission"] = dict(generic)
            node["latest_node_submission"]["content"] = json.loads(
                node["latest_node_submission"].pop("content_json")
            )
            node["latest_node_submission"]["deductions"] = json.loads(
                node["latest_node_submission"].pop("deductions_json")
            )
        else:
            node["latest_node_submission"] = None
        workspace = connection.execute(
            "SELECT * FROM node_workspace WHERE node_instance_id = ?",
            (node["id"],),
        ).fetchone()
        if workspace:
            node["workspace"] = dict(workspace)
            node["workspace"]["form_data"] = json.loads(
                node["workspace"].pop("form_data_json")
            )
            node["workspace"]["checklist"] = json.loads(
                node["workspace"].pop("checklist_json")
            )
        else:
            node["workspace"] = None
    project["nodes"] = nodes
    project["current_node"] = current
    return project


def get_active_project(database_path: str | Path, user_id: int) -> dict[str, Any] | None:
    """读取当前项目、全部节点、草稿和最近一次提交。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT * FROM project
            WHERE user_id = ? AND status = '进行中'
            ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        return _hydrate_project(connection, row) if row else None


def get_latest_project(database_path: str | Path, user_id: int) -> dict[str, Any] | None:
    """当前项目完成后仍可读取最近项目的旅程和成果。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM project WHERE user_id = ? ORDER BY id DESC LIMIT 1",
            (user_id,),
        ).fetchone()
        return _hydrate_project(connection, row) if row else None


def list_user_projects(database_path: str | Path, user_id: int) -> list[dict[str, Any]]:
    with closing(connect(database_path)) as connection:
        return fetch_all(
            connection,
            """
            SELECT id, name, description, location, member_count, status,
                   active_node_key, created_at, updated_at
            FROM project WHERE user_id = ? ORDER BY id DESC
            """,
            (user_id,),
        )


def delete_project(
    database_path: str | Path,
    user_id: int,
    project_id: int,
) -> None:
    """删除用户明确选中的项目及其级联数据。"""
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            "DELETE FROM project WHERE id = ? AND user_id = ?",
            (int(project_id), int(user_id)),
        )
        if cursor.rowcount != 1:
            raise ValueError("没有找到要删除的项目。")
        connection.commit()


def analyze_organization_facts(facts: dict[str, str]) -> dict[str, str]:
    """依据可观察事实给出当前阶段建议，不代替法律或登记决定。"""
    charging = facts.get("charging_status", "")
    contract = facts.get("contract_need", "")
    invoice = facts.get("invoice_need", "")
    investment = facts.get("investment_status", "")
    transactions_text = facts.get("real_transactions", "0")
    try:
        transactions = max(0, int(transactions_text))
    except (TypeError, ValueError):
        transactions = 0

    company_signals: list[str] = []
    if charging == "已经收费":
        company_signals.append("项目已经产生对外收费")
    if contract == "明确需要":
        company_signals.append("项目已经存在正式签约需要")
    if invoice == "明确需要":
        company_signals.append("客户已经提出开票需要")
    if investment == "正在准备":
        company_signals.append("项目正在准备接受外部投资")
    if transactions >= 3:
        company_signals.append(f"项目已经完成{transactions}笔真实交易")

    early_signals = (
        charging == "尚未收费"
        and contract == "暂不需要"
        and invoice == "暂不需要"
        and investment == "没有计划"
        and transactions == 0
    )
    if len(company_signals) >= 2:
        return {
            "decision_key": "prepare_entity",
            "decision_title": "开始准备经营主体设立",
            "rationale": "；".join(company_signals)
            + "。这说明项目已出现持续对外经营信号，应进入设立准备，但具体主体类型和登记事项仍需通过所在地官方入口核验。",
        }
    if early_signals:
        return {
            "decision_key": "stay_team",
            "decision_title": "先以项目团队完成真实验证",
            "rationale": "项目尚未收费，也没有明确签约、开票、融资和真实交易需求。当前先建立团队权责并验证市场，可以避免过早承担设立和持续维护成本。",
        }
    return {
        "decision_key": "verify_conditions",
        "decision_title": "先补齐关键条件，再决定是否设立主体",
        "rationale": "项目已经出现部分经营信号，但不足以直接得出结论。先核验真实交易、合同、开票、成员承诺和所在地登记要求，再完成组织形式决策。",
    }


def save_organization_facts(
    database_path: str | Path,
    user_id: int,
    project_id: int,
    facts: dict[str, str],
) -> dict[str, str]:
    """保存组织形式事实，并形成当前阶段建议。"""
    missing = [key for key in ORGANIZATION_FACT_LABELS if not str(facts.get(key, "")).strip()]
    if missing:
        raise ValueError("请回答全部项目事实问题。")
    analysis = analyze_organization_facts(facts)
    with closing(connect(database_path)) as connection:
        node = connection.execute(
            """
            SELECT pni.id
            FROM project_node_instance pni
            JOIN project p ON p.id = pni.project_id
            WHERE p.id = ? AND p.user_id = ? AND p.status = '进行中'
              AND pni.node_key = 'organization_form_decision' AND pni.status = '进行中'
            """,
            (project_id, user_id),
        ).fetchone()
        if node is None:
            raise ValueError("当前项目不在组织形式判断阶段。")
        node_id = int(node["id"])
        for key, label in ORGANIZATION_FACT_LABELS.items():
            connection.execute(
                """
                INSERT INTO project_fact(project_id, node_instance_id, fact_key, label, value)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(node_instance_id, fact_key) DO UPDATE SET
                    label = excluded.label,
                    value = excluded.value,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (project_id, node_id, key, label, str(facts[key]).strip()),
            )
        connection.execute(
            """
            UPDATE project_node_instance
            SET decision_key = ?, decision_title = ?, rationale = ?
            WHERE id = ?
            """,
            (
                analysis["decision_key"],
                analysis["decision_title"],
                analysis["rationale"],
                node_id,
            ),
        )
        connection.execute(
            "UPDATE project SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (project_id,),
        )
        connection.commit()
    return analysis


def _rule_map(package: dict[str, Any]) -> dict[str, dict[str, Any]]:
    task = package["tasks"][0]
    return {item["rule_key"]: item for item in task["deduction_rules"]}


def evaluate_organization_submission(
    package: dict[str, Any],
    *,
    facts_summary: str,
    comparison: str,
    official_checks: str,
) -> dict[str, Any]:
    """以10分为基础，根据可观察缺口生成可修复扣分。"""
    rules = _rule_map(package)
    deductions: list[dict[str, Any]] = []
    checks = (
        (len(facts_summary.strip()) < 40, "missing_facts"),
        (len(comparison.strip()) < 40, "single_option"),
        (len(official_checks.strip()) < 15, "no_verification"),
    )
    for triggered, rule_key in checks:
        if triggered:
            rule = rules[rule_key]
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


def submit_organization_decision(
    database_path: str | Path,
    user_id: int,
    project_id: int,
    *,
    selected_route: str,
    facts_summary: str,
    comparison: str,
    member_consensus: str,
    official_checks: str,
    risks_and_next_step: str,
) -> dict[str, Any]:
    """保存组织形式决策成果；满分时完成节点并进入下一节点。"""
    route = _require_text(selected_route, "当前选择")
    facts_text = _require_text(facts_summary, "项目事实")
    comparison_text = _require_text(comparison, "路线比较")
    consensus_text = _require_text(member_consensus, "成员意见")
    checks_text = _require_text(official_checks, "官方核验事项")
    risks_text = _require_text(risks_and_next_step, "风险和下一步")
    if route not in {"继续作为项目团队", "申请设立经营主体"}:
        raise ValueError("请选择系统提供的项目路线。")

    package = get_professional_node(database_path, "organization_form_decision")
    if package is None or not package["tasks"]:
        raise ValueError("组织形式专业任务包尚未初始化。")
    evaluation = evaluate_organization_submission(
        package,
        facts_summary=facts_text,
        comparison=comparison_text,
        official_checks=checks_text,
    )
    with closing(connect(database_path)) as connection:
        node = connection.execute(
            """
            SELECT pni.id
            FROM project_node_instance pni
            JOIN project p ON p.id = pni.project_id
            WHERE p.id = ? AND p.user_id = ? AND p.status = '进行中'
              AND pni.node_key = 'organization_form_decision' AND pni.status = '进行中'
            """,
            (project_id, user_id),
        ).fetchone()
        if node is None:
            raise ValueError("当前项目已经离开组织形式决策节点。")
        node_id = int(node["id"])
        revision_row = connection.execute(
            "SELECT COALESCE(MAX(revision), 0) + 1 AS value FROM professional_task_submission WHERE node_instance_id = ?",
            (node_id,),
        ).fetchone()
        task_template_id = int(package["tasks"][0]["id"])
        revision = int(revision_row["value"])
        cursor = connection.execute(
            """
            INSERT INTO professional_task_submission(
                project_id, node_instance_id, task_template_id, selected_route,
                facts_summary, comparison, member_consensus, official_checks,
                risks_and_next_step, base_score, deduction_points, final_score,
                deductions_json, status, revision
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                node_id,
                task_template_id,
                route,
                facts_text,
                comparison_text,
                consensus_text,
                checks_text,
                risks_text,
                evaluation["base_score"],
                evaluation["deduction_points"],
                evaluation["final_score"],
                json.dumps(evaluation["deductions"], ensure_ascii=False),
                evaluation["status"],
                revision,
            ),
        )
        submission_id = int(cursor.lastrowid)
        connection.execute(
            """
            INSERT INTO project_artifact(
                project_id, node_instance_id, artifact_type, title, content_json,
                status, revision, score
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                project_id,
                node_id,
                package["professional_output"],
                f"{package['professional_output']} · 第{revision}次提交",
                json.dumps(
                    {
                        "decision": route,
                        "fields": {
                            "项目当前事实": facts_text,
                            "两条路线比较": comparison_text,
                            "成员意见与责任": consensus_text,
                            "官方核验事项": checks_text,
                            "风险与下一步": risks_text,
                        },
                        "submission_id": submission_id,
                    },
                    ensure_ascii=False,
                ),
                "已验证" if evaluation["status"] == "已完成" else "已提交",
                revision,
                evaluation["final_score"],
            ),
        )
        if evaluation["status"] == "已完成":
            next_node_key = (
                "team_governance"
                if route == "继续作为项目团队"
                else "company_registration_preparation"
            )
            connection.execute(
                """
                UPDATE project_node_instance
                SET status = '已完成', decision_key = ?, decision_title = ?,
                    completed_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (
                    "stay_team" if route == "继续作为项目团队" else "prepare_entity",
                    route,
                    node_id,
                ),
            )
            connection.execute(
                """
                INSERT INTO project_node_instance(project_id, node_key, sequence, status)
                VALUES (?, ?, 2, '进行中')
                ON CONFLICT(project_id, node_key) DO UPDATE SET status = '进行中'
                """,
                (project_id, next_node_key),
            )
            connection.execute(
                """
                UPDATE project
                SET active_node_key = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                (next_node_key, project_id),
            )
        else:
            connection.execute(
                "UPDATE project SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (project_id,),
            )
        connection.commit()
    return evaluation


def archive_active_project(database_path: str | Path, user_id: int) -> None:
    """归档当前项目，不删除项目事实、成果和评分记录。"""
    with closing(connect(database_path)) as connection:
        connection.execute(
            "UPDATE project SET status = '已归档', updated_at = CURRENT_TIMESTAMP "
            "WHERE user_id = ? AND status = '进行中'",
            (user_id,),
        )
        connection.commit()
