"""学习记录结构化解析。"""

from __future__ import annotations

import re

from src.models import LearningRecordInput, ParsedRecord


PROBLEM_MARKERS = ("问题", "不足", "困难", "欠缺", "未能", "缺少", "不够", "卡在", "仍需")


def _compact(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def _extract_problem(reflection: str) -> str:
    sentences = [part.strip() for part in re.split(r"[。！？;；\n]", reflection) if part.strip()]
    matched = [sentence for sentence in sentences if any(marker in sentence for marker in PROBLEM_MARKERS)]
    if matched:
        return "；".join(matched[:2])
    return "尚未明确描述困难，需在下一轮记录中补充阻碍与原因。"


def parse_learning_record(record: LearningRecordInput) -> ParsedRecord:
    """把表单输入转为执行说明书规定的五字段结构。"""

    record.validate()
    return ParsedRecord(
        task=_compact(record.current_task),
        action=_compact(record.learning_process),
        achievement=_compact(record.achievement),
        problem=_extract_problem(record.reflection),
        reflection=_compact(record.reflection),
    )
