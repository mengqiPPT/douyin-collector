from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.config import Settings
from src.agent_system import list_agent_runs
from src.db import create_session_user, ensure_demo_user, init_database
from src.intake import (
    confirm_intake,
    get_or_create_intake,
    run_intake_conversation_turn,
    run_intake_turn,
)
from src.project_workflow import (
    create_project,
    delete_project,
    get_active_project,
    get_latest_project,
    save_organization_facts,
    submit_organization_decision,
)
from src.workspace_interview import (
    confirm_workspace_interview,
    get_or_create_workspace_interview,
    is_help_request,
    run_workspace_conversation_turn,
    run_workspace_interview_turn,
)


class Phase16ConversationalIntakeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "intake.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)
        self.settings = Settings(
            database_path=self.db_path,
            llm_api_key="",
            llm_base_url="https://example.invalid/v1",
            llm_model="offline-rules",
            llm_provider="离线专业模式",
            app_mode="development",
            llm_plugin_key="model.offline",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_one_conversation_collects_only_the_facts_needed_for_team_route(self) -> None:
        intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫校园二手交易，准备帮助校内学生发布和交易闲置物品，主要在武汉开展，"
            "有3名核心成员。目前尚未收费，暂不需要正式合同，不需要开票，没有投资计划，"
            "先合作一个学期，还没有完成真实交易。",
        )
        self.assertEqual(intake["status"], "待确认")
        self.assertEqual(intake["completed_count"], 3)
        self.assertEqual(intake["total_count"], 3)
        self.assertEqual(intake["data"]["project_track"], "team")
        project_id = confirm_intake(self.settings, self.user_id, int(intake["id"]))
        project = get_active_project(self.db_path, self.user_id)
        self.assertEqual(project_id, project["id"])
        self.assertEqual(project["name"], "校园二手交易")
        self.assertEqual(project["current_node"]["node_key"], "team_governance")
        self.assertEqual(len(project["current_node"]["facts"]), 0)

    def test_interview_asks_only_for_the_next_missing_fact(self) -> None:
        first = get_or_create_intake(self.db_path, self.user_id)
        self.assertEqual(first["completed_count"], 0)
        second = run_intake_turn(self.settings, self.user_id, "项目叫星火校园服务")
        self.assertEqual(second["data"]["name"], "星火校园服务")
        self.assertIn("帮助谁", second["messages"][-1]["content"])

    def test_trigger_routing_uses_project_team_and_company_paths(self) -> None:
        project_intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫校园失物招领，想帮助学生更快找回遗失物品。",
        )
        self.assertEqual(project_intake["data"]["project_track"], "project")
        project_id = confirm_intake(
            self.settings, self.user_id, int(project_intake["id"])
        )
        self.assertEqual(
            get_active_project(self.db_path, self.user_id)["current_node"]["node_key"],
            "market_validation",
        )
        delete_project(self.db_path, self.user_id, project_id)

        team_intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫社区助老，想帮助老人学习使用智能手机，我们三名成员一起做。",
        )
        self.assertEqual(team_intake["data"]["project_track"], "team")
        team_id = confirm_intake(self.settings, self.user_id, int(team_intake["id"]))
        self.assertEqual(
            get_active_project(self.db_path, self.user_id)["current_node"]["node_key"],
            "team_governance",
        )
        delete_project(self.db_path, self.user_id, team_id)

        company_intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫青禾设计，准备注册公司承接品牌设计业务，主要在武汉办理。",
        )
        self.assertEqual(company_intake["data"]["project_track"], "company")
        company_id = confirm_intake(
            self.settings, self.user_id, int(company_intake["id"])
        )
        self.assertEqual(
            get_active_project(self.db_path, self.user_id)["current_node"]["node_key"],
            "company_registration_preparation",
        )
        delete_project(self.db_path, self.user_id, company_id)
        self.assertIsNone(get_latest_project(self.db_path, self.user_id))

    def test_final_entry_auto_creates_project_when_minimum_facts_are_ready(self) -> None:
        result = run_intake_conversation_turn(
            self.settings,
            self.user_id,
            "项目叫校园失物招领，想帮助校内学生更快找回遗失物品。",
        )
        self.assertEqual(result["kind"], "project_created")
        project = get_active_project(self.db_path, self.user_id)
        self.assertIsNotNone(project)
        self.assertEqual(project["name"], "校园失物招领")
        self.assertEqual(project["current_node"]["node_key"], "market_validation")
        self.assertEqual(
            list_agent_runs(self.db_path, int(project["id"]))[0]["trigger_type"],
            "项目建档与路径启动",
        )

    @patch("src.intake.request_chat_completion_group")
    def test_question_before_project_is_answered_without_forcing_intake(self, mocked) -> None:
        mocked.return_value = (
            "**直接结论**\n先验证持续收费和签约需求，再决定主体形式。",
            "",
            ["阿里云千问"],
        )
        result = run_intake_conversation_turn(
            self.settings,
            self.user_id,
            "什么时候需要注册公司？请说明判断条件。",
        )
        self.assertEqual(result["kind"], "help")
        self.assertIsNone(result["project_id"])
        self.assertIn("直接结论", result["intake"]["messages"][-1]["content"])
        self.assertIsNone(get_active_project(self.db_path, self.user_id))

    @patch("src.intake.retrieve_plugin_cards_for_agent", return_value=[])
    @patch("src.intake.request_chat_completion_group")
    def test_intake_followup_uses_current_visitors_topic_and_history(self, chat, cards) -> None:
        chat.return_value = ("先记录真实的换书行为。", "", ["测试模型"])
        first = "我们是三人学生团队，想做教材交换，怎么验证需求？"
        run_intake_conversation_turn(self.settings, self.user_id, first)
        self.assertEqual(cards.call_args.args[2], "market_validation")
        followup = "那下一步怎么做？"
        result = run_intake_conversation_turn(self.settings, self.user_id, followup)
        self.assertEqual(
            chat.call_args.args[1][1:],
            [
                {"role": "user", "content": first},
                {"role": "assistant", "content": chat.return_value[0]},
                {"role": "user", "content": followup},
            ],
        )
        self.assertEqual(result["intake"]["completed_count"], 0)
        run_intake_conversation_turn(self.settings, self.user_id, "做完访谈，团队该怎么分工？")
        self.assertEqual(cards.call_args.args[2], "team_governance")
        run_intake_conversation_turn(self.settings, self.user_id, followup)
        self.assertEqual(cards.call_args.args[2], "team_governance")

        other = create_session_user(self.db_path)
        run_intake_conversation_turn(self.settings, other, "我们团队怎么定价？")
        self.assertEqual(cards.call_args.args[2], "business_model_validation")
        self.assertEqual(len(chat.call_args.args[1]), 2)

    def test_one_input_distinguishes_questions_from_project_facts(self) -> None:
        intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫社区助老，有3名核心成员，准备帮助老人使用智能手机。",
        )
        confirm_intake(self.settings, self.user_id, int(intake["id"]))
        project = get_active_project(self.db_path, self.user_id)
        before = get_or_create_workspace_interview(self.db_path, self.user_id, project)

        self.assertTrue(is_help_request("团队应该怎么分工？"))
        self.assertTrue(
            is_help_request(
                "如果后续开始收费、签正式合同和给客户开发票，我们什么时候需要考虑注册公司？请说明判断条件。"
            )
        )
        self.assertFalse(is_help_request("张同学负责访谈，李同学负责产品，王同学负责财务。"))
        help_result = run_workspace_conversation_turn(
            self.settings,
            self.user_id,
            project,
            "团队应该怎么分工？",
        )
        after_help = get_or_create_workspace_interview(self.db_path, self.user_id, project)
        self.assertEqual(help_result["kind"], "help")
        self.assertEqual(after_help["data"], before["data"])
        self.assertEqual(after_help["missing_keys"], before["missing_keys"])

        collection_result = run_workspace_conversation_turn(
            self.settings,
            self.user_id,
            project,
            "张同学每周投入十小时负责访谈，李同学负责产品，王同学负责财务。",
        )
        self.assertEqual(collection_result["kind"], "collection")
        self.assertTrue(collection_result["interview"]["data"]["member_inputs"])
        runs = list_agent_runs(self.db_path, int(project["id"]))
        self.assertEqual(runs[0]["trigger_type"], "项目事实后台整理")
        self.assertGreaterEqual(len(runs[0]["steps"]), 2)

    def test_company_question_inside_team_node_is_answered_not_collected(self) -> None:
        intake = run_intake_turn(
            self.settings,
            self.user_id,
            "项目叫校园教材循环站，有3名核心成员，准备帮助学生循环使用闲置教材。",
        )
        confirm_intake(self.settings, self.user_id, int(intake["id"]))
        project = get_active_project(self.db_path, self.user_id)
        before = get_or_create_workspace_interview(self.db_path, self.user_id, project)

        result = run_workspace_conversation_turn(
            self.settings,
            self.user_id,
            project,
            "如果以后收费、签合同和开发票，我们什么时候需要注册公司？请说明判断条件。",
        )

        after = get_or_create_workspace_interview(self.db_path, self.user_id, project)
        self.assertEqual(result["kind"], "help")
        self.assertIn("登记", result["result"]["content"])
        self.assertEqual(after["data"], before["data"])
        self.assertEqual(list_agent_runs(self.db_path, int(project["id"]))[0]["trigger_type"], "项目教练对话")

    @patch("src.intake.request_json_completion_group")
    def test_model_extraction_is_validated_before_being_saved(self, mocked: unittest.mock.Mock) -> None:
        settings = self.settings.__class__(
            database_path=self.db_path,
            llm_api_key="test-only",
            llm_base_url="https://example.invalid/v1",
            llm_model="mock-model",
            llm_provider="模拟模型",
            app_mode="competition",
        )
        mocked.return_value = (
            [
                (
                    settings,
                    {
                        "facts": {
                            "name": "社区助老服务",
                            "member_count": 0,
                            "unknown_secret": "不能保存",
                        },
                        "acknowledgement": "我明白这是一个社区服务项目。",
                    },
                )
            ],
            "",
        )
        intake = run_intake_turn(settings, self.user_id, "我们想做社区助老服务")
        self.assertEqual(intake["data"]["name"], "社区助老服务")
        self.assertNotIn("member_count", intake["data"])
        self.assertNotIn("unknown_secret", intake["data"])

    def test_later_professional_node_is_completed_by_conversation_not_blank_form(self) -> None:
        project_id = create_project(
            self.db_path,
            self.user_id,
            name="校园循环项目",
            description="帮助学生循环使用闲置教材",
            member_count=3,
            location="武汉",
        )
        save_organization_facts(
            self.db_path,
            self.user_id,
            project_id,
            {
                "charging_status": "尚未收费",
                "contract_need": "暂不需要",
                "invoice_need": "暂不需要",
                "investment_status": "没有计划",
                "cooperation_horizon": "先合作一个学期",
                "real_transactions": "0",
            },
        )
        submit_organization_decision(
            self.db_path,
            self.user_id,
            project_id,
            selected_route="继续作为项目团队",
            facts_summary="项目位于武汉，共有三名成员，目前没有收费、合同、开票、投资和真实交易，仍处于早期验证阶段。",
            comparison="团队形式便于快速验证需求和协作，公司形式适合稳定交易但会增加登记、维护、出资和治理责任。",
            member_consensus="三名成员已经确认先按项目团队推进，两周后根据真实交易和合作情况再次讨论组织形式。",
            official_checks="已经记录后续需通过所在地登记机关入口核验的事项，并保留核验日期和结果。",
            risks_and_next_step="先明确分工、决策、成果归属与退出办法，再开展真实市场验证并保留原始证据。",
        )
        project = get_active_project(self.db_path, self.user_id)
        self.assertEqual(project["current_node"]["node_key"], "team_governance")
        interview = get_or_create_workspace_interview(self.db_path, self.user_id, project)
        self.assertEqual(interview["completed_count"], 0)
        answers = (
            "张同学每周投入十小时负责用户访谈和运营，李同学每周投入八小时负责产品，王同学负责财务和合作，三人都希望形成可持续项目。",
            "张同学交付访谈记录和运营计划，李同学交付产品原型，王同学交付收支记录，每周日晚共同检查。",
            "方向变化、超过五百元的支出和对外合作都由负责人提出，三人讨论并至少两人同意后执行。",
            "账号由团队共管，文档和代码进入共享空间，客户资料限制访问，每周记录每个人的实际贡献。",
            "退出需提前两周通知，完成账号、资料和任务交接，费用按记录结算，未完成事项指定接手人。",
            "目前没有重大分歧，计划在两周后的周日晚复核投入时间和职责执行情况。",
            "章程已确认",
        )
        for answer in answers:
            interview = run_workspace_interview_turn(
                self.settings, self.user_id, project, answer
            )
        self.assertEqual(interview["status"], "待确认")
        result = confirm_workspace_interview(
            self.settings, self.user_id, project, int(interview["id"])
        )
        self.assertEqual(result["status"], "已完成")
        advanced = get_active_project(self.db_path, self.user_id)
        self.assertEqual(advanced["current_node"]["node_key"], "market_validation")


if __name__ == "__main__":
    unittest.main()
