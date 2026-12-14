from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import ensure_demo_user, init_database
from src.models import RoadmapInput
from src.roadmap import (
    build_roadmap_plan,
    create_roadmap,
    get_active_roadmap,
    roadmap_progress,
    set_task_completion,
)


class Phase8RoadmapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "roadmap.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)
        self.input = RoadmapInput(
            goal="6周内验证社区早餐服务是否值得继续",
            current_situation="已经形成项目想法，但还没有访谈真实用户",
            duration_weeks=6,
            weekly_hours=4,
            focus_ability="市场分析能力",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_plan_has_five_complete_milestones(self) -> None:
        plan = build_roadmap_plan(self.input)
        self.assertEqual([item["stage"] for item in plan["milestones"]], [
            "目标澄清", "场景实践", "成果形成", "反思改进", "成长验证"
        ])
        self.assertEqual(plan["milestones"][-1]["week_end"], 6)
        self.assertTrue(all(len(item["tasks"]) == 3 for item in plan["milestones"]))
        self.assertTrue(all(item["expected_output"] for item in plan["milestones"]))
        self.assertTrue(all(item["success_criteria"] for item in plan["milestones"]))

    def test_create_and_read_active_roadmap(self) -> None:
        first_id = create_roadmap(self.db_path, self.user_id, self.input)
        roadmap = get_active_roadmap(self.db_path, self.user_id)
        self.assertIsNotNone(roadmap)
        assert roadmap is not None
        self.assertEqual(roadmap["id"], first_id)
        self.assertEqual(len(roadmap["milestones"]), 5)
        self.assertEqual(roadmap["current_milestone"]["stage"], "目标澄清")
        self.assertEqual(len(roadmap["current_milestone"]["tasks"]), 3)

        second_id = create_roadmap(self.db_path, self.user_id, self.input)
        self.assertNotEqual(first_id, second_id)
        self.assertEqual(get_active_roadmap(self.db_path, self.user_id)["id"], second_id)

    def test_task_completion_updates_real_progress(self) -> None:
        create_roadmap(self.db_path, self.user_id, self.input)
        roadmap = get_active_roadmap(self.db_path, self.user_id)
        assert roadmap is not None
        first_task = roadmap["current_milestone"]["tasks"][0]
        set_task_completion(self.db_path, self.user_id, first_task["id"], True)

        updated = get_active_roadmap(self.db_path, self.user_id)
        assert updated is not None
        progress = roadmap_progress(updated)
        self.assertEqual(progress["completed_tasks"], 1)
        self.assertEqual(progress["total_tasks"], 3)
        self.assertAlmostEqual(progress["task_ratio"], 1 / 3)


if __name__ == "__main__":
    unittest.main()
