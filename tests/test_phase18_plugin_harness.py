from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from src.agent_system import agent_registry
from src.config import Settings, get_settings
from src.llm import build_chat_request, request_chat_completion
from src.plugin_runtime import (
    PluginManifest,
    PluginRuntime,
    build_default_runtime,
    list_capability_plugins,
)


class _FakeResponse:
    def __init__(self, body: dict) -> None:
        self.body = body

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *_: object) -> None:
        return None

    def read(self) -> bytes:
        return json.dumps(self.body, ensure_ascii=False).encode("utf-8")


class Phase18PluginHarnessTests(unittest.TestCase):
    def test_default_runtime_contains_kernel_providers_and_agents(self) -> None:
        runtime = build_default_runtime()
        self.assertEqual(len(runtime.list("kernel")), 1)
        self.assertEqual(len(runtime.list("model_provider")), 4)
        self.assertEqual(len(runtime.list("agent")), 6)
        catalog = list_capability_plugins(
            active_model_key="model.qwen",
            llm_enabled=True,
        )
        active = [item for item in catalog if item["status"] == "运行中"]
        self.assertTrue(any(item["key"] == "model.qwen" for item in active))
        self.assertFalse(any("api_key" in item for item in catalog))

    def test_runtime_validates_dependencies_and_reversible_unmount(self) -> None:
        runtime = PluginRuntime()
        child = PluginManifest(
            key="agent.child",
            name="测试子插件",
            kind="agent",
            version="1.0.0",
            description="测试",
            capabilities=("test.child",),
            depends_on=("core.test",),
        )
        with self.assertRaises(ValueError):
            runtime.mount(child)
        core = PluginManifest(
            key="core.test",
            name="测试内核",
            kind="kernel",
            version="1.0.0",
            description="测试",
            capabilities=("test.core",),
        )
        runtime.mount(core)
        runtime.mount(child)
        with self.assertRaises(ValueError):
            runtime.unmount("core.test")
        self.assertEqual(runtime.unmount("agent.child").manifest.key, "agent.child")
        self.assertEqual(runtime.unmount("core.test").manifest.key, "core.test")

    def test_provider_plugin_selects_qwen_from_private_configuration(self) -> None:
        clean_keys = {
            "AI_PROVIDER": "qwen",
            "DASHSCOPE_API_KEY": "test-secret",
            "DASHSCOPE_BASE_URL": "https://example.invalid/compatible-mode/v1/",
            "DASHSCOPE_MODEL": "qwen-test",
        }
        with patch.dict(os.environ, clean_keys, clear=False), patch(
            "src.config._local_secrets", return_value={}
        ):
            settings = get_settings(Path("test.db"))
        self.assertEqual(settings.llm_plugin_key, "model.qwen")
        self.assertEqual(settings.llm_provider, "阿里云千问")
        self.assertEqual(settings.llm_model, "qwen-test")
        self.assertEqual(settings.llm_base_url, "https://example.invalid/compatible-mode/v1")

    def test_zhipu_plugin_builds_protocol_request_and_clamps_temperature(self) -> None:
        settings = Settings(
            database_path=Path("test.db"),
            llm_api_key="test-secret",
            llm_base_url="https://example.invalid/v4/",
            llm_model="glm-test",
            llm_provider="智谱 GLM",
            llm_plugin_key="model.zhipu",
        )
        request, payload = build_chat_request(
            settings,
            [{"role": "user", "content": "连接测试"}],
            temperature=0,
        )
        self.assertEqual(request.full_url, "https://example.invalid/v4/chat/completions")
        self.assertEqual(payload["temperature"], 0.01)
        self.assertEqual(payload["model"], "glm-test")
        self.assertNotIn("test-secret", json.dumps(payload, ensure_ascii=False))
        self.assertEqual(request.get_header("Authorization"), "Bearer test-secret")

    @patch("src.llm.urlopen")
    def test_provider_response_is_parsed_without_network(self, mocked_urlopen) -> None:
        mocked_urlopen.return_value = _FakeResponse(
            {"choices": [{"message": {"content": [{"text": "连接"}, {"text": "成功"}]}}]}
        )
        settings = Settings(
            database_path=Path("test.db"),
            llm_api_key="test-secret",
            llm_base_url="https://example.invalid/v1",
            llm_model="qwen-test",
            llm_provider="阿里云千问",
            llm_plugin_key="model.qwen",
        )
        content, error = request_chat_completion(
            settings,
            [{"role": "user", "content": "测试"}],
            timeout=3,
        )
        self.assertEqual(content, "连接成功")
        self.assertEqual(error, "")
        mocked_urlopen.assert_called_once()

    def test_agent_registry_is_contributed_by_plugins(self) -> None:
        agents = agent_registry()
        self.assertEqual(len(agents), 6)
        self.assertTrue(all(item["plugin_key"].startswith("agent.") for item in agents))
        self.assertIn("journey_orchestrator", {item["key"] for item in agents})

    def test_plugin_center_switches_between_knowledge_and_capabilities(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            database_path = str(Path(temp_dir) / "plugin-ui.db")
            script = f"""
from src.app_ui import render_knowledge
from src.config import get_settings
from src.db import ensure_demo_user, init_database

settings = get_settings({database_path!r})
init_database(settings.database_path)
user_id = ensure_demo_user(settings.database_path)
render_knowledge(settings, user_id)
"""
            app = AppTest.from_string(script).run(timeout=30)
            self.assertEqual(len(app.exception), 0)
            self.assertIn("插件中心", [item.value for item in app.title])
            app.segmented_control(key="plugin_center_view").set_value("能力插件").run(
                timeout=30
            )
            self.assertEqual(len(app.exception), 0)
            headings = [item.value for item in app.subheader]
            self.assertIn("学习旅程内核", headings)
            self.assertIn("模型服务", headings)
            self.assertIn("功能智能体", headings)


if __name__ == "__main__":
    unittest.main()
