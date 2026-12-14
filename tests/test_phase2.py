from __future__ import annotations

import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from src.db import connect, ensure_demo_user, init_database
from src.models import LearningRecordInput
from src.review import run_basic_review


class Phase2EvidenceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_every_diagnosis_item_links_to_persisted_evidence(self) -> None:
        record = LearningRecordInput(
            stage="成果形成",
            current_task="验证校园二手交易服务的用户需求",
            learning_process="团队分工访谈用户，并根据反馈调整服务方案。",
            achievement="完成访谈记录、需求清单和一版服务流程。",
            reflection="访谈对象不够多，尚未验证交易流程；下一步补充测试。",
        )
        result = run_basic_review(self.db_path, self.user_id, record)
        with closing(connect(self.db_path)) as connection:
            saved_ids = {row[0] for row in connection.execute("SELECT id FROM evidence").fetchall()}

        judged_items = result.diagnosis.strengths + result.diagnosis.gaps
        self.assertTrue(judged_items)
        for item in judged_items:
            links = result.diagnosis.evidence_links.get(item.ability, [])
            self.assertTrue(links, item.ability)
            self.assertTrue(set(links).issubset(saved_ids))
            self.assertIn("证据", item.basis)

    def test_missing_behavior_becomes_explicit_evidence_gap(self) -> None:
        record = LearningRecordInput(
            stage="目标澄清",
            current_task="确定项目主题",
            learning_process="独立记录了一个初步想法。",
            achievement="形成项目主题草稿。",
            reflection="目前问题不明确，仍需补充真实场景信息。",
        )
        run_basic_review(self.db_path, self.user_id, record)
        with closing(connect(self.db_path)) as connection:
            gap_count = connection.execute(
                "SELECT COUNT(*) FROM evidence WHERE evidence_type = '证据缺口'"
            ).fetchone()[0]
        self.assertGreater(gap_count, 0)


if __name__ == "__main__":
    unittest.main()
