"""核心业务数据结构。"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class LearningRecordInput:
    stage: str
    current_task: str
    learning_process: str
    achievement: str
    reflection: str

    def validate(self) -> None:
        values = asdict(self)
        missing = [name for name, value in values.items() if not str(value).strip()]
        if missing:
            raise ValueError(f"以下学习记录字段不能为空：{', '.join(missing)}")


@dataclass(frozen=True)
class RoadmapInput:
    goal: str
    current_situation: str
    duration_weeks: int
    weekly_hours: int
    focus_ability: str

    def validate(self) -> None:
        if not self.goal.strip():
            raise ValueError("学习目标不能为空。")
        if not self.current_situation.strip():
            raise ValueError("请说明目前已经做到哪一步。")
        if not 5 <= int(self.duration_weeks) <= 12:
            raise ValueError("学习周期需要设置为5至12周。")
        if not 1 <= int(self.weekly_hours) <= 40:
            raise ValueError("每周投入时间需要设置为1至40小时。")
        if not self.focus_ability.strip():
            raise ValueError("请选择希望重点提升的能力。")


@dataclass(frozen=True)
class ParsedRecord:
    task: str
    action: str
    achievement: str
    problem: str
    reflection: str

    def to_dict(self) -> dict[str, str]:
        return asdict(self)


@dataclass(frozen=True)
class EvidenceItem:
    evidence_type: str
    content: str
    ability: str
    dimension: str
    confidence: float
    source_excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DiagnosticItem:
    ability: str
    conclusion: str
    basis: str
    score: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DiagnosisResult:
    strengths: list[DiagnosticItem] = field(default_factory=list)
    gaps: list[DiagnosticItem] = field(default_factory=list)
    analysis: list[str] = field(default_factory=list)
    suggestions: list[str] = field(default_factory=list)
    evidence_links: dict[str, list[int]] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "strengths": [item.to_dict() for item in self.strengths],
            "gaps": [item.to_dict() for item in self.gaps],
            "analysis": self.analysis,
            "suggestions": self.suggestions,
            "evidence_links": self.evidence_links,
        }


@dataclass(frozen=True)
class ReviewResult:
    record_id: int
    diagnosis_id: int
    report_id: int
    parsed: ParsedRecord
    diagnosis: DiagnosisResult
    report: dict[str, Any]
    path_id: int | None = None
    learning_path: dict[str, Any] | None = None
    verification_id: int | None = None
    verification: dict[str, Any] | None = None
