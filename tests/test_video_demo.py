import json
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from scripts.prepare_video_demo import _prepare_review, _prepare_start
from src.config import Settings
from src.db import connect, ensure_demo_user, init_database
from src.intake import confirm_intake, run_intake_turn
from src.project_workflow import get_active_project


DEMO_MESSAGE = (
    "项目名称是校园教材循环站，准备面向校内学生回收闲置教材，再通过线上登记和线下自提完成流转，"
    "解决毕业季教材浪费和买卖信息分散的问题。现在有3名核心成员，先以团队形式在武汉市高校试运行，"
    "暂时不注册公司。"
)


def _offline_settings(database_path: Path) -> Settings:
    return Settings(
        database_path=database_path,
        llm_api_key="",
        llm_base_url="",
        llm_model="",
        llm_provider="离线测试",
        app_mode="development",
        llm_plugin_key="model.offline",
        ai_required=False,
    )


class VideoDemoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_stages_are_isolated_and_review_is_repairable(self) -> None:
        start_path = self.root / "start.db"
        review_path = self.root / "review.db"

        _prepare_start(start_path)
        review = _prepare_review(review_path)

        with closing(connect(start_path)) as connection:
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM project").fetchone()[0], 0
            )
        with closing(connect(review_path)) as connection:
            submission = connection.execute(
                "SELECT final_score, status, deductions_json FROM project_node_submission"
            ).fetchone()

        self.assertEqual(review["score"], 6)
        self.assertEqual(submission["final_score"], 6)
        self.assertEqual(submission["status"], "待修改")
        self.assertEqual(len(json.loads(submission["deductions_json"])), 3)

    def test_recording_message_triggers_team_journey(self) -> None:
        database_path = self.root / "intake.db"
        init_database(database_path)
        user_id = ensure_demo_user(database_path)
        settings = _offline_settings(database_path)

        intake = run_intake_turn(settings, user_id, DEMO_MESSAGE, model_settings=[])

        self.assertEqual(intake["data"]["project_track"], "team")
        self.assertEqual(intake["data"]["member_count"], "3")
        self.assertEqual(intake["missing_keys"], [])

        confirm_intake(settings, user_id, int(intake["id"]))
        project = get_active_project(database_path, user_id)

        self.assertIsNotNone(project)
        self.assertEqual(project["name"], "校园教材循环站")
        self.assertEqual(project["current_node"]["node_key"], "team_governance")


if __name__ == "__main__":
    unittest.main()
