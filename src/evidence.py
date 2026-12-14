"""从学习记录构建可追溯的能力证据。"""

from __future__ import annotations

from dataclasses import dataclass

from src.models import EvidenceItem, ParsedRecord


@dataclass(frozen=True)
class EvidenceRule:
    ability: str
    dimension: str
    keywords: tuple[str, ...]


EVIDENCE_RULES = (
    EvidenceRule("市场分析能力", "行为", ("用户", "访谈", "需求", "市场", "竞品", "调研")),
    EvidenceRule("项目执行能力", "作品", ("计划", "执行", "完成", "迭代", "方案", "测试", "验证")),
    EvidenceRule("团队协作能力", "团队", ("团队", "协作", "分工", "讨论", "成员", "共同")),
    EvidenceRule("创新创业能力", "战略", ("创新", "创业", "商业", "价值", "产品", "服务", "模式")),
    EvidenceRule("反思改进能力", "成长", ("反思", "改进", "不足", "原因", "调整", "优化", "下一步")),
)


def _excerpt(text: str, limit: int = 96) -> str:
    compact = " ".join(text.split())
    return compact if len(compact) <= limit else compact[:limit].rstrip() + "…"


def build_evidence(parsed: ParsedRecord) -> list[EvidenceItem]:
    """为每个能力维度产生正向证据或明确的证据缺口。"""

    fields = (
        ("学习任务", parsed.task),
        ("学习行为", parsed.action),
        ("学习成果", parsed.achievement),
        ("问题反思", f"{parsed.problem} {parsed.reflection}"),
    )
    evidence: list[EvidenceItem] = []
    for rule in EVIDENCE_RULES:
        matched_fields: list[tuple[str, str, list[str]]] = []
        for label, text in fields:
            matched = [keyword for keyword in rule.keywords if keyword in text]
            if matched:
                matched_fields.append((label, text, matched))

        if matched_fields:
            label, text, matched = max(matched_fields, key=lambda item: len(item[2]))
            evidence.append(
                EvidenceItem(
                    evidence_type=label,
                    content=f"{label}中记录了与{rule.ability}相关的“{'、'.join(matched[:4])}”行为或成果。",
                    ability=rule.ability,
                    dimension=rule.dimension,
                    confidence=min(0.95, 0.62 + 0.08 * len(matched_fields) + 0.04 * len(matched)),
                    source_excerpt=_excerpt(text),
                )
            )
        else:
            evidence.append(
                EvidenceItem(
                    evidence_type="证据缺口",
                    content=f"本轮记录未出现可核验的{rule.ability}行为或成果。",
                    ability=rule.ability,
                    dimension=rule.dimension,
                    confidence=0.82,
                    source_excerpt=_excerpt(f"任务：{parsed.task}；成果：{parsed.achievement}"),
                )
            )
    return evidence
