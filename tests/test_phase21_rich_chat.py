from __future__ import annotations

import tempfile
import unittest
import io
import zipfile
from pathlib import Path
from unittest.mock import patch

from src.agent_system import run_project_coach
from src.config import Settings
from src.db import ensure_demo_user, init_database
from src.knowledge_plugins import retrieve_plugin_cards_for_agent
from src.llm import request_chat_completion_group
from src.project_workflow import create_project, get_active_project
from src.rich_input import AttachmentPayload, prepare_rich_input


class Phase21RichChatTests(unittest.TestCase):
    def _model(self, provider: str, plugin_key: str) -> Settings:
        return Settings(
            database_path=Path("unused.db"),
            llm_api_key="test-key",
            llm_base_url="https://example.invalid/v1",
            llm_model=f"{provider}-model",
            llm_provider=provider,
            llm_plugin_key=plugin_key,
            ai_required=True,
        )

    @patch("src.llm.request_chat_completion")
    def test_multi_model_mode_calls_each_provider_and_synthesizes(self, mocked) -> None:
        qwen = self._model("阿里云千问", "model.qwen")
        zhipu = self._model("智谱 GLM", "model.zhipu")

        def answer(settings, messages, **kwargs):
            if "多模型协同" in str(messages[0].get("content", "")):
                return "这是汇总后的可执行答案。", ""
            return f"{settings.llm_provider}的候选答案", ""

        mocked.side_effect = answer
        content, error, providers = request_chat_completion_group(
            qwen,
            [{"role": "user", "content": "团队怎么分工？"}],
            requested=[qwen, zhipu],
        )
        self.assertEqual(content, "这是汇总后的可执行答案。")
        self.assertEqual(error, "")
        self.assertEqual(providers, ["阿里云千问", "智谱 GLM"])
        self.assertEqual(mocked.call_count, 3)

    def test_text_attachment_is_hidden_context_not_chat_noise(self) -> None:
        result = prepare_rich_input(
            "帮我看看这份访谈。",
            files=[
                AttachmentPayload(
                    name="访谈.txt",
                    mime_type="text/plain",
                    data="三位学生都希望增加校内二手书交换。".encode("utf-8"),
                )
            ],
            model_settings=[],
        )
        self.assertIn("已添加附件：访谈.txt", result.message)
        self.assertNotIn("三位学生", result.message)
        self.assertIn("三位学生", result.context)

    @patch("src.rich_input.request_qwen_audio_transcription")
    def test_rejects_too_many_attachments_before_processing(self, mocked_audio) -> None:
        files = [AttachmentPayload(f"{index}.txt", "text/plain", b"x") for index in range(6)]
        with self.assertRaisesRegex(ValueError, "最多上传 5 个附件"):
            prepare_rich_input(
                "检查附件",
                files=files,
                audio=AttachmentPayload("voice.wav", "audio/wav", b"RIFF-test"),
                model_settings=[self._model("阿里云千问", "model.qwen")],
            )
        mocked_audio.assert_not_called()

    def test_rejects_compressed_word_bomb(self) -> None:
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.writestr("word/document.xml", b"x" * (4 * 1024 * 1024 + 1))
        file = AttachmentPayload("oversized.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", buffer.getvalue())
        with self.assertRaisesRegex(ValueError, "Word 正文过大"):
            prepare_rich_input("检查附件", files=[file])

    def test_corrupt_pdf_has_readable_error(self) -> None:
        file = AttachmentPayload("broken.pdf", "application/pdf", b"not a pdf")
        with self.assertRaisesRegex(ValueError, "PDF 无法解析"):
            prepare_rich_input("检查附件", files=[file])

    @patch("src.rich_input.request_qwen_audio_transcription")
    def test_voice_input_uses_qwen_transcription(self, mocked) -> None:
        qwen = self._model("阿里云千问", "model.qwen")
        mocked.return_value = ("我们三个人准备做校园回收项目。", "")
        result = prepare_rich_input(
            "",
            audio=AttachmentPayload("语音.wav", "audio/wav", b"RIFF-test"),
            model_settings=[qwen],
        )
        self.assertTrue(result.used_voice)
        self.assertEqual(result.message, "我们三个人准备做校园回收项目。")
        mocked.assert_called_once()

    def test_expert_switch_limits_retrieval_to_selected_plugin(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "plugins.db"
            init_database(database_path)
            cards = retrieve_plugin_cards_for_agent(
                database_path,
                "团队怎么分工和退出？",
                "team_governance",
                plugin_keys=["team_management"],
            )
            self.assertTrue(cards)
            self.assertEqual({card["plugin_key"] for card in cards}, {"team_management"})
            self.assertEqual(
                retrieve_plugin_cards_for_agent(
                    database_path,
                    "团队怎么分工？",
                    "team_governance",
                    plugin_keys=[],
                ),
                [],
            )

    @patch("src.agent_system.request_chat_completion_group")
    def test_knowledge_switch_off_removes_knowledge_and_sources(self, mocked) -> None:
        mocked.return_value = ("只依据项目事实给出的回答。", "", ["阿里云千问"])
        with tempfile.TemporaryDirectory() as directory:
            database_path = Path(directory) / "coach.db"
            init_database(database_path)
            user_id = ensure_demo_user(database_path)
            create_project(
                database_path,
                user_id,
                name="校园循环",
                description="回收闲置教材",
                member_count=3,
                location="武汉",
                initial_node_key="team_governance",
            )
            project = get_active_project(database_path, user_id)
            assert project is not None
            model = self._model("阿里云千问", "model.qwen")
            model = Settings(**{**model.__dict__, "database_path": database_path})
            result = run_project_coach(
                model,
                user_id,
                project,
                "团队怎么分工？",
                model_settings=[model],
                knowledge_plugin_keys=[],
            )
            self.assertEqual(result["sources"], [])
            system_prompt = mocked.call_args.args[1][0]["content"]
            self.assertIn("已复核知识摘要：\n[]", system_prompt)
            self.assertIn("应用知识卡", system_prompt)


if __name__ == "__main__":
    unittest.main()

