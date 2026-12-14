from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.agent_system import list_agent_runs, list_conversation_messages, run_project_coach
from src.config import Settings
from src.db import ensure_demo_user, init_database
from src.intake import get_or_create_intake, run_intake_turn
from src.plugin_runtime import list_capability_plugins
from src.project_workflow import create_project, get_active_project
from src.workspace_interview import run_workspace_conversation_turn


class ApiRequiredCompetitionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "api-required.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _settings(self, api_key: str = "test-only") -> Settings:
        return Settings(
            database_path=self.db_path,
            llm_api_key=api_key,
            llm_base_url="https://example.invalid/v1",
            llm_model="mock-model",
            llm_provider="模拟模型",
            app_mode="competition",
            llm_plugin_key="model.custom",
            ai_required=True,
        )

    def test_missing_api_blocks_both_conversation_entry_points(self) -> None:
        settings = self._settings(api_key="")
        with self.assertRaisesRegex(ValueError, "AI 服务尚未配置"):
            run_intake_turn(settings, self.user_id, "我想做一个校园项目")
        with self.assertRaisesRegex(ValueError, "AI 服务尚未配置"):
            run_workspace_conversation_turn(settings, self.user_id, {}, "我该怎么办？")

    @patch("src.intake.request_json_completion_group")
    def test_failed_intake_api_does_not_save_fake_reply(self, mocked) -> None:
        mocked.return_value = ([], "API 返回 HTTP 429")
        before = get_or_create_intake(self.db_path, self.user_id)
        with self.assertRaisesRegex(ValueError, "HTTP 429"):
            run_intake_turn(self._settings(), self.user_id, "项目叫校园循环")
        after = get_or_create_intake(self.db_path, self.user_id)
        self.assertEqual(after["data"], before["data"])
        self.assertEqual(after["messages"], before["messages"])

    @patch("src.agent_system.request_chat_completion_group")
    def test_failed_coach_api_records_failure_without_assistant_answer(self, mocked) -> None:
        mocked.return_value = (None, "模型响应超时", [])
        project_id = create_project(
            self.db_path,
            self.user_id,
            name="校园循环",
            description="帮助学生循环使用闲置教材",
            member_count=1,
            location="武汉",
        )
        project = get_active_project(self.db_path, self.user_id)
        assert project is not None
        with self.assertRaisesRegex(ValueError, "模型响应超时"):
            run_project_coach(self._settings(), self.user_id, project, "我下一步怎么做？")
        messages = list_conversation_messages(
            self.db_path,
            project_id,
            int(project["current_node"]["id"]),
        )
        self.assertEqual([message["role"] for message in messages], ["user"])
        runs = list_agent_runs(self.db_path, project_id)
        self.assertEqual(runs[0]["status"], "失败")
        self.assertEqual(runs[0]["steps"][-1]["status"], "失败")

    def test_competition_catalog_hides_offline_provider(self) -> None:
        catalog = list_capability_plugins(
            active_model_key="model.zhipu",
            llm_enabled=True,
            include_development_providers=False,
        )
        self.assertNotIn("model.offline", {item["key"] for item in catalog})


if __name__ == "__main__":
    unittest.main()
