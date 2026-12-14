from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.db import connect, ensure_demo_user, init_database
from src.journey import get_journey_snapshot
from src.models import LearningRecordInput
from src.review import run_full_review


class Phase5VerificationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_two_rounds_create_growth_verification_and_archive(self) -> None:
        first = LearningRecordInput(
            stage="目标澄清",
            current_task="确定社区早餐项目主题",
            learning_process="记录项目想法。",
            achievement="形成一页初步设想。",
            reflection="缺少用户证据，无法判断需求。",
        )
        second = LearningRecordInput(
            stage="成长验证",
            current_task="验证社区早餐项目的用户需求",
            learning_process="团队分工访谈5名用户，分析需求并调整服务方案。",
            achievement="完成5份访谈记录、需求清单和新版服务流程。",
            reflection="用户证据比上一轮完整，但老年用户样本仍不足；下一步补充访谈并测试。",
        )
        first_result = run_full_review(self.db_path, self.user_id, first)
        self.assertIsNone(first_result.verification_id)
        second_result = run_full_review(self.db_path, self.user_id, second)
        self.assertIsNotNone(second_result.verification_id)
        assert second_result.verification is not None
        self.assertTrue(second_result.verification["improvements"])

        snapshot = get_journey_snapshot(self.db_path, self.user_id)
        self.assertEqual(len(snapshot["records"]), 2)
        self.assertEqual(len(snapshot["verifications"]), 1)
        self.assertGreaterEqual(len(snapshot["evidence"]), 10)
        self.assertTrue(snapshot["latest_states"])

        with closing(connect(self.db_path)) as connection:
            previous_path_status = connection.execute(
                "SELECT status FROM learning_path WHERE id = ?", (first_result.path_id,)
            ).fetchone()[0]
        self.assertEqual(previous_path_status, "已验证")


if __name__ == "__main__":
    unittest.main()
