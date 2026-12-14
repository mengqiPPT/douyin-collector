from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.db import connect, ensure_demo_user, init_database
from src.diagnosis import diagnose
from src.models import LearningRecordInput
from src.parser import parse_learning_record
from src.review import run_basic_review


SAMPLE = LearningRecordInput(
    stage="场景实践",
    current_task="为社区早餐项目开展用户需求调研",
    learning_process="团队分工访谈了3名潜在用户，整理需求并讨论产品方案。",
    achievement="形成一份用户访谈记录和早餐服务初步方案。",
    reflection="样本数量不够，缺少不同年龄用户的反馈；下一步需要补充访谈。",
)


class Phase1ReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_parser_returns_required_structure(self) -> None:
        parsed = parse_learning_record(SAMPLE)
        self.assertEqual(set(parsed.to_dict()), {"task", "action", "achievement", "problem", "reflection"})
        self.assertIn("样本数量不够", parsed.problem)

    def test_diagnosis_has_basis_for_every_judgement(self) -> None:
        result = diagnose(parse_learning_record(SAMPLE))
        self.assertTrue(result.strengths)
        self.assertTrue(result.gaps)
        for item in result.strengths + result.gaps:
            self.assertTrue(item.basis.strip())
            self.assertGreaterEqual(item.score, 0)
            self.assertLessEqual(item.score, 100)

    def test_basic_review_persists_full_report(self) -> None:
        result = run_basic_review(self.db_path, self.user_id, SAMPLE)
        self.assertGreater(result.record_id, 0)
        self.assertIn("优先改进方向", result.report["summary"])
        with closing(connect(self.db_path)) as connection:
            counts = {
                table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in ("learning_record", "diagnosis", "learning_state", "report")
            }
        self.assertEqual(counts["learning_record"], 1)
        self.assertEqual(counts["diagnosis"], 1)
        self.assertEqual(counts["report"], 1)
        self.assertGreater(counts["learning_state"], 0)


if __name__ == "__main__":
    unittest.main()
