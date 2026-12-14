"""Phase 1 学习复盘编排。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from src.diagnosis import diagnose
from src.evidence import build_evidence
from src.knowledge import KnowledgeBase
from src.llm import enhance_report
from src.config import get_settings
from src.models import LearningRecordInput, ReviewResult
from src.parser import parse_learning_record
from src.path_planner import plan_learning_path
from src.repository import (
    get_states_for_record,
    get_user_records,
    save_diagnosis,
    save_evidence,
    save_learning_path,
    save_learning_record,
    save_learning_states,
    save_report,
    save_verification,
)
from src.verification import verify_growth


def build_report(record: LearningRecordInput, parsed, diagnosis) -> dict[str, Any]:
    strongest = diagnosis.strengths[0].ability if diagnosis.strengths else "尚待识别"
    priority = diagnosis.gaps[0].ability if diagnosis.gaps else "持续巩固"
    return {
        "title": f"{record.stage}学习复盘报告",
        "summary": f"本轮围绕“{parsed.task}”展开，当前相对优势为{strongest}，优先改进方向为{priority}。",
        "learning_record": parsed.to_dict(),
        "strengths": [item.to_dict() for item in diagnosis.strengths],
        "gaps": [item.to_dict() for item in diagnosis.gaps],
        "analysis": diagnosis.analysis,
        "suggestions": diagnosis.suggestions,
    }


def run_basic_review(
    database_path: str | Path,
    user_id: int,
    record: LearningRecordInput,
) -> ReviewResult:
    parsed = parse_learning_record(record)
    record_id = save_learning_record(database_path, user_id, record, parsed)
    evidence = build_evidence(parsed)
    evidence_links = save_evidence(database_path, record_id, evidence)
    diagnosis = diagnose(parsed, evidence=evidence, evidence_links=evidence_links)
    diagnosis_id = save_diagnosis(database_path, record_id, diagnosis)
    save_learning_states(database_path, user_id, record_id, diagnosis)
    learning_path = plan_learning_path(diagnosis, KnowledgeBase.load())
    path_id = save_learning_path(database_path, user_id, diagnosis_id, learning_path)
    report = build_report(record, parsed, diagnosis)
    report["learning_path"] = learning_path
    report = enhance_report(get_settings(database_path), report)
    report_id = save_report(database_path, user_id, record_id, diagnosis_id, report)
    return ReviewResult(
        record_id=record_id,
        diagnosis_id=diagnosis_id,
        report_id=report_id,
        parsed=parsed,
        diagnosis=diagnosis,
        report=report,
        path_id=path_id,
        learning_path=learning_path,
    )


def run_full_review(
    database_path: str | Path,
    user_id: int,
    record: LearningRecordInput,
) -> ReviewResult:
    result = run_basic_review(database_path, user_id, record)
    records = get_user_records(database_path, user_id)
    previous = next((item for item in records if int(item["id"]) != result.record_id), None)
    if previous is None or result.learning_path is None:
        return result

    previous_states = get_states_for_record(database_path, int(previous["id"]))
    current_states = get_states_for_record(database_path, result.record_id)
    verification = verify_growth(previous_states, current_states, result.learning_path)
    verification_id = save_verification(
        database_path,
        user_id,
        int(previous["id"]),
        result.record_id,
        verification,
    )
    return ReviewResult(
        record_id=result.record_id,
        diagnosis_id=result.diagnosis_id,
        report_id=result.report_id,
        parsed=result.parsed,
        diagnosis=result.diagnosis,
        report=result.report,
        path_id=result.path_id,
        learning_path=result.learning_path,
        verification_id=verification_id,
        verification=verification,
    )
