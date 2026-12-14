from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import ensure_demo_user, init_database
from src.models import LearningRecordInput, RoadmapInput
from src.roadmap import create_roadmap, get_active_roadmap
from src.review import run_full_review
from src.route_planner import (
    build_route_options,
    get_pending_route_options,
    save_route_options,
    select_route_option,
)


class Phase10RouteChoiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "routes.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)
        create_roadmap(
            self.db_path,
            self.user_id,
            RoadmapInput(
                goal="验证校园旧物交换项目",
                current_situation="已经有项目想法，尚未验证",
                duration_weeks=6,
                weekly_hours=4,
                focus_ability="市场分析能力",
            ),
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _create_options(self) -> tuple[dict, list[dict]]:
        roadmap = get_active_roadmap(self.db_path, self.user_id)
        assert roadmap is not None
        result = run_full_review(
            self.db_path,
            self.user_id,
            LearningRecordInput(
                stage="目标澄清",
                current_task="把目标变成可验证的问题",
                learning_process="小组讨论目标用户，整理当前问题和计划。",
                achievement="形成目标定义、当前基线和两个验证指标。",
                reflection="仍缺少真实用户证据，下一步需要开展访谈并验证需求。",
            ),
        )
        options = build_route_options(result, roadmap)
        save_route_options(
            self.db_path,
            self.user_id,
            roadmap["id"],
            roadmap["current_milestone"]["id"],
            result.record_id,
            options,
        )
        return roadmap, get_pending_route_options(self.db_path, self.user_id)

    def test_checkpoint_provides_three_concrete_options(self) -> None:
        _, options = self._create_options()
        self.assertEqual({item["option_key"] for item in options}, {"reinforce", "advance", "refocus"})
        self.assertEqual(sum(1 for item in options if item["recommended"]), 1)
        self.assertTrue(all(item["reason"] for item in options))
        self.assertTrue(all(item["action_steps"] for item in options))
        self.assertTrue(all(item["expected_output"] for item in options))

    def test_advance_moves_to_next_milestone(self) -> None:
        _, options = self._create_options()
        advance = next(item for item in options if item["option_key"] == "advance")
        select_route_option(self.db_path, self.user_id, advance["id"])

        roadmap = get_active_roadmap(self.db_path, self.user_id)
        assert roadmap is not None
        self.assertEqual(roadmap["milestones"][0]["status"], "已完成")
        self.assertEqual(roadmap["current_milestone"]["stage"], "场景实践")
        self.assertEqual(get_pending_route_options(self.db_path, self.user_id), [])

    def test_reinforce_adds_new_tasks_without_advancing(self) -> None:
        roadmap, options = self._create_options()
        original_count = len(roadmap["current_milestone"]["tasks"])
        reinforce = next(item for item in options if item["option_key"] == "reinforce")
        select_route_option(self.db_path, self.user_id, reinforce["id"])

        updated = get_active_roadmap(self.db_path, self.user_id)
        assert updated is not None
        self.assertEqual(updated["current_milestone"]["stage"], "目标澄清")
        self.assertGreater(len(updated["current_milestone"]["tasks"]), original_count)


if __name__ == "__main__":
    unittest.main()
