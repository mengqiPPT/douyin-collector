"""Markdown 知识库加载与匹配。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from src.config import PROJECT_ROOT


SECTION_PATTERN = re.compile(r"^##\s+([^\s]+)\s+(.+)$")
FIELD_PATTERN = re.compile(r"^-\s+([a-z_]+):\s*(.*)$")


def load_markdown_kb(path: str | Path) -> list[dict[str, str]]:
    records: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        section = SECTION_PATTERN.match(line)
        if section:
            if current:
                records.append(current)
            current = {"_section_id": section.group(1), "_title": section.group(2)}
            continue
        field = FIELD_PATTERN.match(line)
        if field and current is not None:
            current[field.group(1)] = field.group(2).strip()
    if current:
        records.append(current)
    return records


@dataclass(frozen=True)
class KnowledgeBase:
    tasks: list[dict[str, str]]
    rubrics: list[dict[str, str]]
    resources: list[dict[str, str]]
    cases: list[dict[str, str]]

    @classmethod
    def load(cls, kb_dir: str | Path | None = None) -> "KnowledgeBase":
        root = Path(kb_dir) if kb_dir else PROJECT_ROOT / "kb"
        return cls(
            tasks=load_markdown_kb(root / "task_kb.md"),
            rubrics=load_markdown_kb(root / "rubric_kb.md"),
            resources=load_markdown_kb(root / "resource_kb.md"),
            cases=load_markdown_kb(root / "case_kb.md"),
        )

    def tasks_for_ability(self, ability: str) -> list[dict[str, str]]:
        return [item for item in self.tasks if item.get("required_ability") == ability]

    def resources_for_ability(self, ability: str) -> list[dict[str, str]]:
        return [item for item in self.resources if item.get("ability") == ability]

    def rubric_for_ability(self, ability: str) -> list[dict[str, str]]:
        matched = [item for item in self.rubrics if item.get("ability_name") == ability]
        return sorted(matched, key=lambda item: int(item.get("level", "0")))

    def cases_for_ability(self, ability: str) -> list[dict[str, str]]:
        return [item for item in self.cases if item.get("ability") == ability]
