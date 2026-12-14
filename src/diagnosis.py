"""Phase 1 基础诊断规则，结论始终携带输入依据。"""

from __future__ import annotations

from dataclasses import dataclass

from src.models import DiagnosticItem, DiagnosisResult, EvidenceItem, ParsedRecord


@dataclass(frozen=True)
class AbilityRule:
    ability: str
    keywords: tuple[str, ...]
    suggestion: str


ABILITY_RULES = (
    AbilityRule("市场分析能力", ("用户", "访谈", "需求", "市场", "竞品", "调研"), "补充真实用户材料，并把发现转化为明确判断。"),
    AbilityRule("项目执行能力", ("计划", "执行", "完成", "迭代", "方案", "测试", "验证"), "把下一步拆成有期限、有产出的项目任务。"),
    AbilityRule("团队协作能力", ("团队", "协作", "分工", "讨论", "成员", "共同"), "记录分工、协作过程与个人贡献证据。"),
    AbilityRule("创新创业能力", ("创新", "创业", "商业", "价值", "产品", "服务", "模式"), "将创意放入真实场景，用成果和反馈验证价值。"),
    AbilityRule("反思改进能力", ("反思", "改进", "不足", "原因", "调整", "优化"), "说明问题原因、改进动作和下一轮验证标准。"),
)


def _excerpt(text: str, limit: int = 72) -> str:
    normalized = text.strip()
    return normalized if len(normalized) <= limit else normalized[:limit].rstrip() + "…"


def _score(rule: AbilityRule, parsed: ParsedRecord) -> tuple[float, list[str]]:
    fields = {
        "任务": parsed.task,
        "行动": parsed.action,
        "成果": parsed.achievement,
        "问题": parsed.problem,
        "反思": parsed.reflection,
    }
    hits: list[str] = []
    for label, text in fields.items():
        matched = [keyword for keyword in rule.keywords if keyword in text]
        if matched:
            hits.append(f"{label}中出现“{'、'.join(matched[:3])}”")
    score = min(92.0, 38.0 + len(hits) * 14.0)
    if rule.ability == "反思改进能力" and len(parsed.reflection) >= 35:
        score = min(94.0, score + 12.0)
        hits.append("反思内容达到可分析长度")
    return score, hits


def diagnose(
    parsed: ParsedRecord,
    evidence: list[EvidenceItem] | None = None,
    evidence_links: dict[str, list[int]] | None = None,
) -> DiagnosisResult:
    strengths: list[DiagnosticItem] = []
    gaps: list[DiagnosticItem] = []
    analysis: list[str] = []
    suggestions: list[str] = []

    evidence_by_ability = {item.ability: item for item in (evidence or [])}
    links = evidence_links or {}

    for rule in ABILITY_RULES:
        score, hits = _score(rule, parsed)
        evidence_item = evidence_by_ability.get(rule.ability)
        evidence_basis = ""
        if evidence_item:
            evidence_basis = f"证据：{evidence_item.content} 原文：{evidence_item.source_excerpt}"
        if hits:
            basis = evidence_basis or ("；".join(hits) + f"。成果描述：{_excerpt(parsed.achievement)}")
            item = DiagnosticItem(
                ability=rule.ability,
                conclusion=f"已表现出{rule.ability}相关行为",
                basis=basis,
                score=score,
            )
            strengths.append(item)
        else:
            basis = evidence_basis or f"当前任务、行动与成果中未记录可识别的{rule.ability}行为或成果。"
            item = DiagnosticItem(
                ability=rule.ability,
                conclusion=f"{rule.ability}的有效记录仍不足",
                basis=basis,
                score=38.0,
            )
            gaps.append(item)
            suggestions.append(rule.suggestion)

    if parsed.problem.startswith("尚未明确描述困难"):
        analysis.append("本轮反思尚未明确问题与成因，后续诊断的精度会受到限制。")
        suggestions.append("下一次提交时补充一个具体问题、产生原因和已尝试的解决动作。")
    else:
        analysis.append(f"学习者识别到的问题是：{parsed.problem}")

    if not gaps:
        weakest = min(strengths, key=lambda item: item.score)
        gaps.append(
            DiagnosticItem(
                ability=weakest.ability,
                conclusion=f"{weakest.ability}已有表现，但需要更强成果验证",
                basis=f"现有记录有相关行为，但尚需外部反馈或可核验成果进一步证明。{weakest.basis}",
                score=max(45.0, weakest.score - 12.0),
            )
        )
        suggestions.append(next(rule.suggestion for rule in ABILITY_RULES if rule.ability == weakest.ability))

    strengths = sorted(strengths, key=lambda item: item.score, reverse=True)[:3]
    gaps = sorted(gaps, key=lambda item: item.score)[:3]
    return DiagnosisResult(
        strengths=strengths,
        gaps=gaps,
        analysis=analysis,
        suggestions=list(dict.fromkeys(suggestions))[:4],
        evidence_links=links,
    )
