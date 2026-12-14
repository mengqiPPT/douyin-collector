from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import init_database, list_tables
from src.knowledge_plugins import (
    count_plugin_cards,
    get_knowledge_plugin,
    install_builtin_knowledge_plugins,
    list_knowledge_plugins,
    retrieve_plugin_cards_for_agent,
    search_plugin_cards,
    set_knowledge_plugin_status,
    validate_knowledge_plugins,
)


class Phase15KnowledgePluginTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "plugins.db"
        init_database(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_four_plugins_each_have_more_than_one_thousand_cards(self) -> None:
        self.assertTrue(
            {"knowledge_plugin", "knowledge_plugin_card", "knowledge_plugin_source"}.issubset(
                list_tables(self.db_path)
            )
        )
        plugins = list_knowledge_plugins(self.db_path)
        self.assertEqual(len(plugins), 4)
        self.assertEqual(sum(int(item["card_count"]) for item in plugins), 4800)
        self.assertTrue(all(int(item["card_count"]) >= 1000 for item in plugins))
        self.assertEqual(validate_knowledge_plugins(self.db_path), [])

    def test_install_is_idempotent_and_manifest_is_readable(self) -> None:
        second = install_builtin_knowledge_plugins(self.db_path)
        self.assertTrue(all(not item["changed"] for item in second))
        plugin = get_knowledge_plugin(self.db_path, "company_law")
        self.assertIsNotNone(plugin)
        assert plugin is not None
        self.assertEqual(plugin["manifest"]["version"], "1.0.0")
        self.assertGreaterEqual(len(plugin["categories"]), 5)
        self.assertGreaterEqual(len(plugin["sources"]), 4)

    def test_search_is_bounded_node_aware_and_traceable(self) -> None:
        cards = search_plugin_cards(
            self.db_path,
            plugin_key="company_law",
            query="经营范围",
            node_key="company_registration_preparation",
            limit=12,
        )
        self.assertTrue(cards)
        self.assertLessEqual(len(cards), 12)
        self.assertTrue(all(item["source_title"] and item["source_locator"] for item in cards))
        agent_cards = retrieve_plugin_cards_for_agent(
            self.db_path,
            "经营范围应该怎么核验？",
            "company_registration_preparation",
            limit=8,
        )
        self.assertEqual(len(agent_cards), 8)
        self.assertTrue(any(item["plugin_key"] == "company_law" for item in agent_cards))

    def test_all_cards_are_accessible_through_counted_pages(self) -> None:
        total = count_plugin_cards(
            self.db_path,
            plugin_key="marketing",
            enabled_only=False,
        )
        self.assertEqual(total, 1200)
        first_page = search_plugin_cards(
            self.db_path,
            plugin_key="marketing",
            enabled_only=False,
            limit=12,
            offset=0,
        )
        second_page = search_plugin_cards(
            self.db_path,
            plugin_key="marketing",
            enabled_only=False,
            limit=12,
            offset=12,
        )
        self.assertEqual(len(first_page), 12)
        self.assertEqual(len(second_page), 12)
        self.assertTrue(
            {item["card_key"] for item in first_page}.isdisjoint(
                {item["card_key"] for item in second_page}
            )
        )

    def test_disabled_plugin_is_excluded_from_agent_search(self) -> None:
        set_knowledge_plugin_status(self.db_path, "company_law", False)
        cards = search_plugin_cards(
            self.db_path,
            plugin_key="company_law",
            query="公司",
            enabled_only=True,
        )
        self.assertEqual(cards, [])
        detail = get_knowledge_plugin(self.db_path, "company_law")
        assert detail is not None
        self.assertEqual(detail["status"], "已停用")


if __name__ == "__main__":
    unittest.main()
