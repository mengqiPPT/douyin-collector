"""根据诊断与知识库生成动态学习任务路径。"""

from __future__ import annotations

from typing import Any

from src.knowledge import KnowledgeBase
from src.models import DiagnosisResult


def plan_learning_path(diagnosis: DiagnosisResult, knowledge: KnowledgeBase) -> dict[str, Any]:
    if not diagnosis.gaps:
        raise ValueError("缺少能力诊断，无法生成学习路径。")

    focus = min(diagnosis.gaps, key=lambda item: item.score)
    tasks = knowledge.tasks_for_ability(focus.ability)
    resources = knowledge.resources_for_ability(focus.ability)
    rubrics = knowledge.rubric_for_ability(focus.ability)
    if not tasks or not resources:
        raise ValueError(f"知识库中缺少{focus.ability}对应的任务或干预资源。")

    task = tasks[0]
    resource = resources[0]
    current_level = 1 if focus.score < 55 else 2 if focus.score < 80 else 3
    target_level = min(3, current_level + 1)
    target_rubric = next((item for item in rubrics if int(item["level"]) == target_level), rubrics[-1])

    return {
        "focus_ability": focus.ability,
        "title": task["task_name"],
        "stage": task["stage"],
        "reason": f"诊断显示：{focus.conclusion}。{focus.basis}",
        "action_steps": [
            f"回看本轮与{focus.ability}相关的证据和证据缺口。",
            task["task_description"],
            f"提交成果：{task['expected_output']}。",
            f"按验证标准检查结果：{resource['success_criteria']}。",
        ],
        "expected_output": task["expected_output"],
        "success_criteria": [resource["success_criteria"], target_rubric["evidence_requirement"]],
        "target_level": target_level,
        "target_criterion": target_rubric["criterion"],
        "resource_ids": [resource["resource_id"]],
        "recommended_resources": [resource["recommended_resource"]],
    }
