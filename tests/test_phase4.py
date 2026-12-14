from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.db import connect, ensure_demo_user, init_database
from src.models import LearningRecordInput
from src.review import run_basic_review


class Phase4PathTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_path_is_an_executable_task_not_course_recommendation(self) -> None:
        record = LearningRecordInput(
            stage="目标澄清",
            current_task="提出社区服务项目想法",
            learning_process="记录了服务对象和初步设想。",
            achievement="形成一页项目设想。",
            reflection="缺少真实用户反馈，不足以判断需求；下一步需要调研。",
        )
        result = run_basic_review(self.db_path, self.user_id, record)
        path = result.learning_path
        self.assertIsNotNone(path)
        assert path is not None
        self.assertGreaterEqual(len(path["action_steps"]), 4)
        self.assertTrue(path["expected_output"])
        self.assertTrue(path["success_criteria"])
        flattened = "".join(path["action_steps"])
        self.assertNotIn("推荐课程", flattened)
        self.assertTrue(any(word in flattened for word in ("访谈", "成果", "测试", "复盘")))

    def test_path_is_saved_with_diagnosis(self) -> None:
        record = LearningRecordInput(
            stage="成果形成",
            current_task="制作项目成果",
            learning_process="完成一版文字方案。",
            achievement="形成方案文档。",
            reflection="成果不可测试，缺少真实场景验证。",
        )
        result = run_basic_review(self.db_path, self.user_id, record)
        with closing(connect(self.db_path)) as connection:
            row = connection.execute(
                "SELECT diagnosis_id, expected_output, status FROM learning_path WHERE id = ?",
                (result.path_id,),
            ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], result.diagnosis_id)
        self.assertTrue(row[1])
        self.assertEqual(row[2], "待开始")


if __name__ == "__main__":
    unittest.main()
