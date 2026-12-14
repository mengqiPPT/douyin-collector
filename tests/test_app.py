from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

from streamlit.testing.v1 import AppTest

from src.project_workflow import get_active_project


class StreamlitAppTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.previous_db = os.environ.get("JOURNEY_DB_PATH")
        self.previous_provider = os.environ.get("AI_PROVIDER")
        self.previous_mode = os.environ.get("APP_MODE")
        self.previous_ai_required = os.environ.get("AI_REQUIRED")
        os.environ["JOURNEY_DB_PATH"] = str(Path(self.temp_dir.name) / "app-test.db")
        os.environ["AI_PROVIDER"] = "offline"
        os.environ["APP_MODE"] = "competition"
        os.environ["AI_REQUIRED"] = "false"
        self.app_path = Path(__file__).resolve().parent.parent / "app.py"

    def tearDown(self) -> None:
        if self.previous_db is None:
            os.environ.pop("JOURNEY_DB_PATH", None)
        else:
            os.environ["JOURNEY_DB_PATH"] = self.previous_db
        if self.previous_provider is None:
            os.environ.pop("AI_PROVIDER", None)
        else:
            os.environ["AI_PROVIDER"] = self.previous_provider
        if self.previous_mode is None:
            os.environ.pop("APP_MODE", None)
        else:
            os.environ["APP_MODE"] = self.previous_mode
        if self.previous_ai_required is None:
            os.environ.pop("AI_REQUIRED", None)
        else:
            os.environ["AI_REQUIRED"] = self.previous_ai_required
        self.temp_dir.cleanup()

    def _create_project_in_app(self) -> AppTest:
        app = AppTest.from_file(str(self.app_path)).run(timeout=20)
        message = (
            "项目叫校园二手交易，准备帮助校内学生发布和交易闲置物品，主要在武汉开展，"
            "有3名核心成员。目前尚未收费，暂不需要正式合同，不需要开票，没有投资计划，"
            "先合作一个学期，还没有完成真实交易。"
        )
        app.chat_input(key="project_intake_chat_input").set_value(message).run(timeout=20)
        self.assertEqual(len(app.exception), 0)
        return app

    def test_first_screen_explains_one_real_job(self) -> None:
        app = AppTest.from_file(str(self.app_path)).run(timeout=20)
        self.assertEqual(len(app.exception), 0)
        self.assertIn("创学智伴", [item.value for item in app.title])
        self.assertTrue(any("描述你正在做的项目" in item.placeholder for item in app.chat_input))
        self.assertEqual(len(app.pills), 0)
        self.assertEqual(len(app.text_input), 0)
        self.assertEqual(len(app.radio), 0)
        self.assertFalse(any("v0." in item.value for item in app.caption))

    def test_project_conversation_routes_directly_to_team_work(self) -> None:
        app = self._create_project_in_app()
        self.assertIn("创学智伴", [item.value for item in app.title])
        self.assertTrue(any("建立创始团队权责与协作机制" in item.value for item in app.caption))
        self.assertTrue(any("说说进展、提出问题" in item.placeholder for item in app.chat_input))
        project = get_active_project(Path(os.environ["JOURNEY_DB_PATH"]), 1)
        self.assertIsNotNone(project)
        assert project is not None
        self.assertEqual(project["name"], "校园二手交易")

    def test_triggered_route_opens_conversational_professional_task(self) -> None:
        app = self._create_project_in_app()
        self.assertIn("创学智伴", [item.value for item in app.title])
        project = get_active_project(Path(os.environ["JOURNEY_DB_PATH"]), 1)
        assert project is not None
        self.assertEqual(project["current_node"]["node_key"], "team_governance")
        self.assertFalse(any(item.value == "对话" for item in app.markdown))
        self.assertNotIn("专业依据与使用边界", [item.label for item in app.expander])
        self.assertFalse(any(item.label.startswith("专业知识与当前任务") for item in app.expander))
        self.assertEqual(len(app.pills), 0)
        self.assertTrue(any("说说进展、提出问题" in item.placeholder for item in app.chat_input))
        self.assertEqual(
            sum("说说进展、提出问题" in item.placeholder for item in app.chat_input),
            1,
        )
        self.assertTrue(any(item.key == "delete_recent_project_1" for item in app.button))


if __name__ == "__main__":
    unittest.main()
