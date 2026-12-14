from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import ensure_demo_user, init_database
from src.journey import get_journey_snapshot
from src.models import LearningRecordInput
from src.repository import get_user_profile, reset_user_journey, update_user_profile
from src.review import run_full_review


class ProfileSettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "settings.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_profile_can_be_updated(self) -> None:
        update_user_profile(self.db_path, self.user_id, "小林", "社区项目学习者")
        profile = get_user_profile(self.db_path, self.user_id)
        self.assertEqual(profile["name"], "小林")
        self.assertEqual(profile["learner_type"], "社区项目学习者")

    def test_reset_clears_journey_but_keeps_profile(self) -> None:
        record = LearningRecordInput(
            stage="目标澄清",
            current_task="明确调研目标",
            learning_process="完成访谈提纲并开展两次访谈。",
            achievement="形成两份访谈记录。",
            reflection="样本数量不足，下一步补充不同年龄用户。",
        )
        run_full_review(self.db_path, self.user_id, record)
        self.assertEqual(len(get_journey_snapshot(self.db_path, self.user_id)["records"]), 1)

        reset_user_journey(self.db_path, self.user_id)

        snapshot = get_journey_snapshot(self.db_path, self.user_id)
        self.assertEqual(snapshot["records"], [])
        self.assertEqual(snapshot["evidence"], [])
        self.assertEqual(snapshot["paths"], [])
        self.assertEqual(get_user_profile(self.db_path, self.user_id)["name"], "学习者一号")


if __name__ == "__main__":
    unittest.main()
