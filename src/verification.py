"""成长验证：比较相邻两轮学习状态与证据。"""

from __future__ import annotations

from typing import Any


def verify_growth(
    previous_states: list[dict[str, Any]],
    current_states: list[dict[str, Any]],
    current_path: dict[str, Any],
) -> dict[str, Any]:
    previous = {item["ability"]: item for item in previous_states}
    current = {item["ability"]: item for item in current_states}
    improvements: list[dict[str, Any]] = []
    remaining_gaps: list[dict[str, Any]] = []

    for ability, current_item in current.items():
        previous_item = previous.get(ability)
        previous_score = float(previous_item["score"]) if previous_item else 0.0
        current_score = float(current_item["score"])
        delta = round(current_score - previous_score, 1)
        if previous_item and delta >= 5:
            improvements.append(
                {
                    "ability": ability,
                    "previous_score": previous_score,
                    "current_score": current_score,
                    "delta": delta,
                    "conclusion": f"{ability}较上一轮提升{delta:.0f}分。",
                    "basis": current_item["rationale"],
                }
            )
        if current_score < 80:
            remaining_gaps.append(
                {
                    "ability": ability,
                    "current_score": current_score,
                    "gap": "当前证据尚未达到稳定、充分的三级表现。",
                    "basis": current_item["rationale"],
                }
            )

    if improvements:
        summary = f"本轮有{len(improvements)}项能力获得新证据支持并呈现提升。"
    else:
        summary = "本轮尚未出现达到验证阈值的能力提升，需要继续积累可核验成果。"

    return {
        "summary": summary,
        "improvements": sorted(improvements, key=lambda item: item["delta"], reverse=True),
        "remaining_gaps": sorted(remaining_gaps, key=lambda item: item["current_score"]),
        "next_stage": {
            "stage": current_path.get("stage", "反思改进"),
            "task": current_path["title"],
            "focus_ability": current_path["focus_ability"],
            "expected_output": current_path["expected_output"],
        },
    }
