from __future__ import annotations

import unittest

from src.knowledge import KnowledgeBase


class Phase3KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.kb = KnowledgeBase.load()

    def test_all_knowledge_bases_load(self) -> None:
        self.assertGreaterEqual(len(self.kb.tasks), 5)
        self.assertGreaterEqual(len(self.kb.rubrics), 15)
        self.assertGreaterEqual(len(self.kb.resources), 5)
        self.assertGreaterEqual(len(self.kb.cases), 2)

    def test_market_ability_has_task_rubric_resource_and_case(self) -> None:
        ability = "市场分析能力"
        self.assertTrue(self.kb.tasks_for_ability(ability))
        self.assertEqual(len(self.kb.rubric_for_ability(ability)), 3)
        self.assertTrue(self.kb.resources_for_ability(ability))
        self.assertTrue(self.kb.cases_for_ability(ability))

    def test_task_fields_match_execution_specification(self) -> None:
        required = {
            "task_id",
            "task_name",
            "stage",
            "learning_goal",
            "task_description",
            "expected_output",
            "required_ability",
        }
        for task in self.kb.tasks:
            self.assertTrue(required.issubset(task), task.get("_section_id"))


if __name__ == "__main__":
    unittest.main()
