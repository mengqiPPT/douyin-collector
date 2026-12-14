"""学习旅程业务数据存取。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all
from src.models import DiagnosisResult, EvidenceItem, LearningRecordInput, ParsedRecord


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def save_learning_record(
    database_path: str | Path,
    user_id: int,
    record: LearningRecordInput,
    parsed: ParsedRecord,
) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO learning_record(
                user_id, stage, current_task, learning_process, achievement, reflection, parsed_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                record.stage,
                record.current_task,
                record.learning_process,
                record.achievement,
                record.reflection,
                _json(parsed.to_dict()),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_diagnosis(database_path: str | Path, record_id: int, result: DiagnosisResult) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO diagnosis(
                record_id, strengths_json, gaps_json, analysis_json, suggestions_json, evidence_links_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                record_id,
                _json([item.to_dict() for item in result.strengths]),
                _json([item.to_dict() for item in result.gaps]),
                _json(result.analysis),
                _json(result.suggestions),
                _json(result.evidence_links),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_evidence(
    database_path: str | Path,
    record_id: int,
    evidence_items: list[EvidenceItem],
) -> dict[str, list[int]]:
    links: dict[str, list[int]] = {}
    with closing(connect(database_path)) as connection:
        for item in evidence_items:
            cursor = connection.execute(
                """
                INSERT INTO evidence(
                    record_id, evidence_type, content, ability, dimension, confidence, source_excerpt
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record_id,
                    item.evidence_type,
                    item.content,
                    item.ability,
                    item.dimension,
                    item.confidence,
                    item.source_excerpt,
                ),
            )
            links.setdefault(item.ability, []).append(int(cursor.lastrowid))
        connection.commit()
    return links


def save_learning_states(
    database_path: str | Path,
    user_id: int,
    record_id: int,
    diagnosis: DiagnosisResult,
) -> None:
    items = diagnosis.strengths + diagnosis.gaps
    with closing(connect(database_path)) as connection:
        for item in items:
            level = 1 if item.score < 55 else 2 if item.score < 80 else 3
            connection.execute(
                """
                INSERT INTO learning_state(user_id, record_id, ability, level, score, rationale)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, record_id, item.ability, level, item.score, item.basis),
            )
        connection.commit()


def save_report(
    database_path: str | Path,
    user_id: int,
    record_id: int,
    diagnosis_id: int,
    report: dict[str, Any],
) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO report(user_id, record_id, diagnosis_id, title, summary, content_json)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (user_id, record_id, diagnosis_id, report["title"], report["summary"], _json(report)),
        )
        connection.commit()
        return int(cursor.lastrowid)


def save_learning_path(
    database_path: str | Path,
    user_id: int,
    diagnosis_id: int,
    path: dict[str, Any],
) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO learning_path(
                user_id, diagnosis_id, focus_ability, title, action_steps_json,
                expected_output, success_criteria_json, resource_ids_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                diagnosis_id,
                path["focus_ability"],
                path["title"],
                _json(path["action_steps"]),
                path["expected_output"],
                _json(path["success_criteria"]),
                _json(path["resource_ids"]),
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def get_user_records(database_path: str | Path, user_id: int) -> list[dict]:
    with closing(connect(database_path)) as connection:
        return fetch_all(
            connection,
            "SELECT * FROM learning_record WHERE user_id = ? ORDER BY id DESC",
            (user_id,),
        )


def get_user_profile(database_path: str | Path, user_id: int) -> dict:
    """读取学习者的基础档案。"""
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT id, name, learner_type, created_at FROM user WHERE id = ?",
            (user_id,),
        ).fetchone()
    if row is None:
        raise ValueError("学习者档案不存在。")
    return dict(row)


def update_user_profile(
    database_path: str | Path,
    user_id: int,
    name: str,
    learner_type: str,
) -> None:
    """更新学习者名称与学习类型。"""
    clean_name = name.strip()
    clean_type = learner_type.strip()
    if not clean_name or not clean_type:
        raise ValueError("学习者名称和学习类型不能为空。")
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            "UPDATE user SET name = ?, learner_type = ? WHERE id = ?",
            (clean_name, clean_type, user_id),
        )
        if cursor.rowcount != 1:
            raise ValueError("学习者档案不存在。")
        connection.commit()


def reset_user_journey(database_path: str | Path, user_id: int) -> None:
    """清空指定学习者的旅程数据，保留学习者档案。"""
    with closing(connect(database_path)) as connection:
        record_filter = "SELECT id FROM learning_record WHERE user_id = ?"
        connection.execute("DELETE FROM learning_roadmap WHERE user_id = ?", (user_id,))
        connection.execute("DELETE FROM report WHERE user_id = ?", (user_id,))
        connection.execute("DELETE FROM verification WHERE user_id = ?", (user_id,))
        connection.execute("DELETE FROM learning_path WHERE user_id = ?", (user_id,))
        connection.execute(
            f"DELETE FROM diagnosis WHERE record_id IN ({record_filter})",
            (user_id,),
        )
        connection.execute("DELETE FROM learning_state WHERE user_id = ?", (user_id,))
        connection.execute(
            f"DELETE FROM evidence WHERE record_id IN ({record_filter})",
            (user_id,),
        )
        connection.execute("DELETE FROM learning_record WHERE user_id = ?", (user_id,))
        connection.commit()


def get_states_for_record(database_path: str | Path, record_id: int) -> list[dict]:
    with closing(connect(database_path)) as connection:
        return fetch_all(
            connection,
            "SELECT * FROM learning_state WHERE record_id = ? ORDER BY ability",
            (record_id,),
        )


def save_verification(
    database_path: str | Path,
    user_id: int,
    previous_record_id: int,
    current_record_id: int,
    verification: dict[str, Any],
) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO verification(
                user_id, previous_record_id, current_record_id,
                improvements_json, remaining_gaps_json, next_stage_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                user_id,
                previous_record_id,
                current_record_id,
                _json(verification["improvements"]),
                _json(verification["remaining_gaps"]),
                _json(verification["next_stage"]),
            ),
        )
        connection.execute(
            """
            UPDATE learning_path
            SET status = '已验证', completed_at = CURRENT_TIMESTAMP
            WHERE diagnosis_id = (
                SELECT id FROM diagnosis WHERE record_id = ?
            ) AND status != '已验证'
            """,
            (previous_record_id,),
        )
        connection.commit()
        return int(cursor.lastrowid)
