from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.db import connect, init_database
from src.professional_kb import (
    get_professional_node,
    list_professional_sources,
    search_professional_knowledge,
    seed_professional_knowledge_base,
    validate_professional_knowledge_base,
)


class Phase12ProfessionalKnowledgeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _count(self, table: str) -> int:
        with closing(connect(self.db_path)) as connection:
            return int(connection.execute(f"SELECT COUNT(*) AS value FROM {table}").fetchone()["value"])

    def test_seed_contains_sources_knowledge_nodes_tools_and_rules(self) -> None:
        self.assertEqual(self._count("professional_domain"), 5)
        self.assertGreaterEqual(self._count("professional_source"), 9)
        self.assertGreaterEqual(self._count("professional_knowledge"), 11)
        self.assertGreaterEqual(self._count("journey_node_template"), 4)
        self.assertGreaterEqual(self._count("professional_tool"), 4)
        self.assertGreaterEqual(self._count("professional_task_template"), 4)
        self.assertGreaterEqual(self._count("task_deduction_rule"), 12)

    def test_seed_is_idempotent(self) -> None:
        before = {
            table: self._count(table)
            for table in (
                "professional_source",
                "professional_knowledge",
                "journey_node_template",
                "professional_task_template",
                "task_deduction_rule",
            )
        }
        seed_professional_knowledge_base(self.db_path)
        after = {table: self._count(table) for table in before}
        self.assertEqual(before, after)

    def test_organization_node_returns_complete_professional_package(self) -> None:
        node = get_professional_node(self.db_path, "organization_form_decision")
        self.assertIsNotNone(node)
        assert node is not None
        self.assertTrue(node["trigger_conditions"])
        self.assertGreaterEqual(len(node["knowledge"]), 3)
        self.assertEqual(len(node["tools"]), 1)
        self.assertEqual(len(node["tasks"]), 1)
        task = node["tasks"][0]
        self.assertEqual(task["base_score"], 10)
        self.assertGreaterEqual(len(task["evidence_requirements"]), 4)
        self.assertGreaterEqual(len(task["deduction_rules"]), 3)
        self.assertIn("继续作为项目团队", task["next_node_rules"])
        self.assertIn("申请设立经营主体", task["next_node_rules"])

    def test_legal_sources_are_versioned_and_traceable(self) -> None:
        official_sources = [
            source
            for source in list_professional_sources(self.db_path)
            if source["source_type"] in {"法律法规", "官方指南"}
        ]
        self.assertGreaterEqual(len(official_sources), 4)
        for source in official_sources:
            self.assertEqual(source["jurisdiction"], "中华人民共和国")
            self.assertTrue(source["checked_at"])
            self.assertTrue(source["url"].startswith("https://"))

    def test_search_filters_by_domain_and_keyword(self) -> None:
        results = search_professional_knowledge(
            self.db_path,
            domain_key="economic_law",
            query="经营范围",
        )
        self.assertTrue(results)
        self.assertTrue(all(item["domain_key"] == "economic_law" for item in results))
        self.assertTrue(any("经营范围" in item["title"] for item in results))

    def test_integrity_validation_passes(self) -> None:
        self.assertEqual(validate_professional_knowledge_base(self.db_path), [])


if __name__ == "__main__":
    unittest.main()
