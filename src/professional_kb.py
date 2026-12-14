"""专业知识数据底座的初始化、检索与完整性校验。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.professional_seed import (
    DEDUCTION_RULES,
    DOMAINS,
    KNOWLEDGE_UNITS,
    NODES,
    NODE_KNOWLEDGE_LINKS,
    NODE_TOOL_LINKS,
    SOURCES,
    TASKS,
    TOOLS,
)


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _id_for(connection, table: str, key_column: str, key: str) -> int:
    row = connection.execute(
        f"SELECT id FROM {table} WHERE {key_column} = ?",
        (key,),
    ).fetchone()
    if row is None:
        raise ValueError(f"{table} 中不存在 {key_column}={key}")
    return int(row["id"])


def seed_professional_knowledge_base(database_path: str | Path) -> None:
    """幂等写入首批专业领域、来源、知识、节点、工具和任务规则。"""
    with closing(connect(database_path)) as connection:
        for domain in DOMAINS:
            connection.execute(
                """
                INSERT INTO professional_domain(domain_key, name, description)
                VALUES (:domain_key, :name, :description)
                ON CONFLICT(domain_key) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description
                """,
                domain,
            )

        for source in SOURCES:
            connection.execute(
                """
                INSERT INTO professional_source(
                    source_key, source_type, title, authors, publisher, publication_year,
                    edition, isbn, url, jurisdiction, effective_date, checked_at,
                    copyright_note, status
                ) VALUES (
                    :source_key, :source_type, :title, :authors, :publisher, :publication_year,
                    :edition, :isbn, :url, :jurisdiction, :effective_date, :checked_at,
                    :copyright_note, :status
                )
                ON CONFLICT(source_key) DO UPDATE SET
                    source_type = excluded.source_type,
                    title = excluded.title,
                    authors = excluded.authors,
                    publisher = excluded.publisher,
                    publication_year = excluded.publication_year,
                    edition = excluded.edition,
                    isbn = excluded.isbn,
                    url = excluded.url,
                    jurisdiction = excluded.jurisdiction,
                    effective_date = excluded.effective_date,
                    checked_at = excluded.checked_at,
                    copyright_note = excluded.copyright_note,
                    status = excluded.status,
                    updated_at = CURRENT_TIMESTAMP
                """,
                source,
            )

        for unit in KNOWLEDGE_UNITS:
            payload = dict(unit)
            payload["domain_id"] = _id_for(
                connection, "professional_domain", "domain_key", payload.pop("domain_key")
            )
            payload["source_id"] = _id_for(
                connection, "professional_source", "source_key", payload.pop("source_key")
            )
            payload["valid_to"] = None
            payload["reviewed_at"] = next(
                item["checked_at"] for item in SOURCES if item["source_key"] == unit["source_key"]
            )
            connection.execute(
                """
                INSERT INTO professional_knowledge(
                    knowledge_key, domain_id, source_id, title, knowledge_type, summary,
                    application_guidance, caution, source_locator, jurisdiction,
                    valid_from, valid_to, reviewed_at
                ) VALUES (
                    :knowledge_key, :domain_id, :source_id, :title, :knowledge_type, :summary,
                    :application_guidance, :caution, :source_locator, :jurisdiction,
                    :valid_from, :valid_to, :reviewed_at
                )
                ON CONFLICT(knowledge_key) DO UPDATE SET
                    domain_id = excluded.domain_id,
                    source_id = excluded.source_id,
                    title = excluded.title,
                    knowledge_type = excluded.knowledge_type,
                    summary = excluded.summary,
                    application_guidance = excluded.application_guidance,
                    caution = excluded.caution,
                    source_locator = excluded.source_locator,
                    jurisdiction = excluded.jurisdiction,
                    valid_from = excluded.valid_from,
                    valid_to = excluded.valid_to,
                    reviewed_at = excluded.reviewed_at,
                    review_status = '已复核',
                    updated_at = CURRENT_TIMESTAMP
                """,
                payload,
            )

        for tool in TOOLS:
            payload = {
                **tool,
                "domain_id": _id_for(
                    connection, "professional_domain", "domain_key", tool["domain_key"]
                ),
                "source_id": _id_for(
                    connection, "professional_source", "source_key", tool["source_key"]
                ),
                "instructions_json": _json(tool["instructions"]),
                "template_json": _json(tool["template"]),
            }
            connection.execute(
                """
                INSERT INTO professional_tool(
                    tool_key, domain_id, source_id, name, purpose,
                    instructions_json, template_json
                ) VALUES (
                    :tool_key, :domain_id, :source_id, :name, :purpose,
                    :instructions_json, :template_json
                )
                ON CONFLICT(tool_key) DO UPDATE SET
                    domain_id = excluded.domain_id,
                    source_id = excluded.source_id,
                    name = excluded.name,
                    purpose = excluded.purpose,
                    instructions_json = excluded.instructions_json,
                    template_json = excluded.template_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                payload,
            )

        for node in NODES:
            payload = {
                **node,
                "trigger_conditions_json": _json(node["trigger_conditions"]),
            }
            connection.execute(
                """
                INSERT INTO journey_node_template(
                    node_key, title, stage, decision_question,
                    trigger_conditions_json, professional_output
                ) VALUES (
                    :node_key, :title, :stage, :decision_question,
                    :trigger_conditions_json, :professional_output
                )
                ON CONFLICT(node_key) DO UPDATE SET
                    title = excluded.title,
                    stage = excluded.stage,
                    decision_question = excluded.decision_question,
                    trigger_conditions_json = excluded.trigger_conditions_json,
                    professional_output = excluded.professional_output,
                    status = '启用',
                    updated_at = CURRENT_TIMESTAMP
                """,
                payload,
            )

        for node_key, knowledge_key, role, sequence in NODE_KNOWLEDGE_LINKS:
            connection.execute(
                """
                INSERT INTO node_knowledge_link(node_id, knowledge_id, role, sequence)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(node_id, knowledge_id) DO UPDATE SET
                    role = excluded.role,
                    sequence = excluded.sequence,
                    required = 1
                """,
                (
                    _id_for(connection, "journey_node_template", "node_key", node_key),
                    _id_for(connection, "professional_knowledge", "knowledge_key", knowledge_key),
                    role,
                    sequence,
                ),
            )

        for node_key, tool_key, sequence in NODE_TOOL_LINKS:
            connection.execute(
                """
                INSERT INTO node_tool_link(node_id, tool_id, sequence)
                VALUES (?, ?, ?)
                ON CONFLICT(node_id, tool_id) DO UPDATE SET
                    sequence = excluded.sequence,
                    required = 1
                """,
                (
                    _id_for(connection, "journey_node_template", "node_key", node_key),
                    _id_for(connection, "professional_tool", "tool_key", tool_key),
                    sequence,
                ),
            )

        for task in TASKS:
            payload = {
                **task,
                "node_id": _id_for(
                    connection, "journey_node_template", "node_key", task["node_key"]
                ),
                "evidence_requirements_json": _json(task["evidence_requirements"]),
                "next_node_rules_json": _json(task["next_node_rules"]),
            }
            connection.execute(
                """
                INSERT INTO professional_task_template(
                    task_key, node_id, title, instruction, expected_output,
                    evidence_requirements_json, base_score, next_node_rules_json
                ) VALUES (
                    :task_key, :node_id, :title, :instruction, :expected_output,
                    :evidence_requirements_json, :base_score, :next_node_rules_json
                )
                ON CONFLICT(task_key) DO UPDATE SET
                    node_id = excluded.node_id,
                    title = excluded.title,
                    instruction = excluded.instruction,
                    expected_output = excluded.expected_output,
                    evidence_requirements_json = excluded.evidence_requirements_json,
                    base_score = excluded.base_score,
                    next_node_rules_json = excluded.next_node_rules_json,
                    status = '启用',
                    updated_at = CURRENT_TIMESTAMP
                """,
                payload,
            )

        for (
            task_key,
            rule_key,
            title,
            condition_description,
            deduction_points,
            evidence_requirement,
            repair_guidance,
        ) in DEDUCTION_RULES:
            connection.execute(
                """
                INSERT INTO task_deduction_rule(
                    task_id, rule_key, title, condition_description,
                    deduction_points, evidence_requirement, repair_guidance
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_id, rule_key) DO UPDATE SET
                    title = excluded.title,
                    condition_description = excluded.condition_description,
                    deduction_points = excluded.deduction_points,
                    evidence_requirement = excluded.evidence_requirement,
                    repair_guidance = excluded.repair_guidance
                """,
                (
                    _id_for(connection, "professional_task_template", "task_key", task_key),
                    rule_key,
                    title,
                    condition_description,
                    deduction_points,
                    evidence_requirement,
                    repair_guidance,
                ),
            )
        connection.commit()


def list_professional_sources(database_path: str | Path) -> list[dict[str, Any]]:
    """返回全部可追溯来源，法律与指南按核验日期优先。"""
    with closing(connect(database_path)) as connection:
        return fetch_all(
            connection,
            """
            SELECT source_key, source_type, title, authors, publisher, publication_year,
                   edition, isbn, url, jurisdiction, effective_date, checked_at,
                   copyright_note, status
            FROM professional_source
            ORDER BY CASE source_type
                WHEN '法律法规' THEN 1 WHEN '官方指南' THEN 2 ELSE 3 END,
                publication_year DESC, title
            """,
        )


def get_professional_node(database_path: str | Path, node_key: str) -> dict[str, Any] | None:
    """按项目节点返回知识、工具、任务、扣分规则和来源。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM journey_node_template WHERE node_key = ? AND status = '启用'",
            (node_key,),
        ).fetchone()
        if row is None:
            return None
        node = dict(row)
        node["trigger_conditions"] = json.loads(node.pop("trigger_conditions_json"))
        node["knowledge"] = fetch_all(
            connection,
            """
            SELECT pk.knowledge_key, pk.title, pk.knowledge_type, pk.summary,
                   pk.application_guidance, pk.caution, pk.source_locator,
                   pk.jurisdiction, pk.valid_from, pk.valid_to, pk.review_status,
                   pk.reviewed_at, pd.domain_key, pd.name AS domain_name,
                   ps.source_key, ps.source_type, ps.title AS source_title,
                   ps.authors AS source_authors, ps.edition AS source_edition,
                   ps.url AS source_url, ps.checked_at AS source_checked_at,
                   nkl.role, nkl.sequence, nkl.required
            FROM node_knowledge_link nkl
            JOIN professional_knowledge pk ON pk.id = nkl.knowledge_id
            JOIN professional_domain pd ON pd.id = pk.domain_id
            JOIN professional_source ps ON ps.id = pk.source_id
            WHERE nkl.node_id = ? AND pk.review_status = '已复核'
            ORDER BY nkl.sequence, pk.id
            """,
            (node["id"],),
        )
        tools = fetch_all(
            connection,
            """
            SELECT pt.tool_key, pt.name, pt.purpose, pt.instructions_json,
                   pt.template_json, pt.version, pd.name AS domain_name,
                   ps.title AS source_title, ps.url AS source_url,
                   ntl.sequence, ntl.required
            FROM node_tool_link ntl
            JOIN professional_tool pt ON pt.id = ntl.tool_id
            JOIN professional_domain pd ON pd.id = pt.domain_id
            JOIN professional_source ps ON ps.id = pt.source_id
            WHERE ntl.node_id = ?
            ORDER BY ntl.sequence, pt.id
            """,
            (node["id"],),
        )
        for tool in tools:
            tool["instructions"] = json.loads(tool.pop("instructions_json"))
            tool["template"] = json.loads(tool.pop("template_json"))
        node["tools"] = tools

        tasks = fetch_all(
            connection,
            """
            SELECT * FROM professional_task_template
            WHERE node_id = ? AND status = '启用'
            ORDER BY id
            """,
            (node["id"],),
        )
        for task in tasks:
            task["evidence_requirements"] = json.loads(task.pop("evidence_requirements_json"))
            task["next_node_rules"] = json.loads(task.pop("next_node_rules_json"))
            task["deduction_rules"] = fetch_all(
                connection,
                """
                SELECT rule_key, title, condition_description, deduction_points,
                       evidence_requirement, repair_guidance
                FROM task_deduction_rule
                WHERE task_id = ?
                ORDER BY id
                """,
                (task["id"],),
            )
        node["tasks"] = tasks
        return node


def search_professional_knowledge(
    database_path: str | Path,
    *,
    domain_key: str | None = None,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """按专业领域和关键词检索已复核知识单元。"""
    clauses = ["pk.review_status = '已复核'"]
    params: list[object] = []
    if domain_key:
        clauses.append("pd.domain_key = ?")
        params.append(domain_key)
    if query and query.strip():
        clauses.append(
            "(pk.title LIKE ? OR pk.summary LIKE ? OR pk.application_guidance LIKE ?)"
        )
        pattern = f"%{query.strip()}%"
        params.extend([pattern, pattern, pattern])
    with closing(connect(database_path)) as connection:
        return fetch_all(
            connection,
            f"""
            SELECT pk.knowledge_key, pk.title, pk.knowledge_type, pk.summary,
                   pk.application_guidance, pk.caution, pk.jurisdiction,
                   pk.valid_from, pk.reviewed_at, pd.domain_key, pd.name AS domain_name,
                   ps.title AS source_title, ps.url AS source_url, ps.checked_at
            FROM professional_knowledge pk
            JOIN professional_domain pd ON pd.id = pk.domain_id
            JOIN professional_source ps ON ps.id = pk.source_id
            WHERE {' AND '.join(clauses)}
            ORDER BY pd.name, pk.title
            """,
            params,
        )


def validate_professional_knowledge_base(database_path: str | Path) -> list[str]:
    """返回数据底座完整性问题；空列表表示通过。"""
    issues: list[str] = []
    with closing(connect(database_path)) as connection:
        orphan_counts = {
            "无来源知识": connection.execute(
                """
                SELECT COUNT(*) AS value FROM professional_knowledge pk
                LEFT JOIN professional_source ps ON ps.id = pk.source_id
                WHERE ps.id IS NULL
                """
            ).fetchone()["value"],
            "无知识节点": connection.execute(
                """
                SELECT COUNT(*) AS value FROM journey_node_template jn
                LEFT JOIN node_knowledge_link nkl ON nkl.node_id = jn.id
                WHERE jn.status = '启用' AND nkl.node_id IS NULL
                """
            ).fetchone()["value"],
            "无任务节点": connection.execute(
                """
                SELECT COUNT(*) AS value FROM journey_node_template jn
                LEFT JOIN professional_task_template pt ON pt.node_id = jn.id AND pt.status = '启用'
                WHERE jn.status = '启用' AND pt.id IS NULL
                """
            ).fetchone()["value"],
            "无扣分规则任务": connection.execute(
                """
                SELECT COUNT(*) AS value FROM professional_task_template pt
                LEFT JOIN task_deduction_rule dr ON dr.task_id = pt.id
                WHERE pt.status = '启用' AND dr.id IS NULL
                """
            ).fetchone()["value"],
        }
        for label, count in orphan_counts.items():
            if int(count):
                issues.append(f"{label}：{count}")

        stale_legal = connection.execute(
            """
            SELECT COUNT(*) AS value
            FROM professional_knowledge pk
            JOIN professional_source ps ON ps.id = pk.source_id
            WHERE ps.source_type IN ('法律法规', '官方指南')
              AND (pk.jurisdiction = '通用' OR pk.reviewed_at = '' OR ps.checked_at = '')
            """
        ).fetchone()["value"]
        if int(stale_legal):
            issues.append(f"法律或官方知识缺少适用地区或复核日期：{stale_legal}")
    return issues
