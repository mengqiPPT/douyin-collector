from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.agent_system import (
    list_agent_runs,
    list_conversation_messages,
    run_project_coach,
    save_message_as_artifact,
)
from src.config import Settings
from src.db import ensure_demo_user, init_database, list_tables
from src.node_workflow import (
    get_node_revision_growth,
    get_or_create_workspace,
    list_project_artifacts,
    save_workspace,
    submit_node_workspace,
)
from src.professional_kb import get_professional_node
from src.project_workflow import (
    create_project,
    get_active_project,
    get_latest_project,
    save_organization_facts,
    submit_organization_decision,
)


class Phase13BMultiAgentWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)
        self.project_id = create_project(
            self.db_path,
            self.user_id,
            name="校园循环书柜",
            description="回收并撮合校内二手教材交易",
            member_count=3,
            location="武汉",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def _reach_team_node(self) -> dict:
        save_organization_facts(
            self.db_path,
            self.user_id,
            self.project_id,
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
            self.project_id,
            selected_route="继续作为项目团队",
            facts_summary="项目位于武汉，有三名成员，目前没有收费、合同、开票、融资和真实交易，仍处于早期验证阶段。",
            comparison="团队运行有利于低成本验证需求，但要明确分工和成果归属；设立经营主体可承接交易，但现在会增加登记与维护负担。",
            member_consensus="三名成员同意先作为团队运行一个学期，并共同完成团队章程和市场验证。",
            official_checks="已记录全国经营主体登记注册服务网，出现正式交易时向所在地登记机关核验。",
            risks_and_next_step="出现持续收费、合同、开票或融资需求时重新判断；下一步完成团队章程。",
        )
        project = get_active_project(self.db_path, self.user_id)
        assert project is not None
        return project

    def test_schema_and_business_model_node_are_complete(self) -> None:
        expected = {
            "node_workspace",
            "project_node_submission",
            "agent_run",
            "agent_step",
            "conversation",
            "chat_message",
            "project_artifact",
        }
        self.assertTrue(expected.issubset(list_tables(self.db_path)))
        package = get_professional_node(self.db_path, "business_model_validation")
        self.assertIsNotNone(package)
        assert package is not None
        self.assertTrue(package["knowledge"])
        self.assertTrue(package["tools"])
        self.assertTrue(package["tasks"])
        self.assertTrue(package["tasks"][0]["deduction_rules"])

    def test_generic_node_draft_scoring_repair_and_advance(self) -> None:
        project = self._reach_team_node()
        workspace = get_or_create_workspace(self.db_path, self.user_id, project)
        self.assertIn("member_inputs", workspace["form_data"])

        weak_data = {
            "member_inputs": "三个人一起做。",
            "roles_and_deliverables": "甲负责运营，乙负责产品，丙负责用户。",
            "decision_rights": "大家商量。",
            "ownership_and_records": "资料放共享目录。",
            "exit_mechanism": "以后再说。",
            "open_conflicts": "目前没有记录。",
        }
        save_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "team_governance",
            weak_data,
        )
        weak = submit_node_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "team_governance",
            decision="章程已确认",
            form_data=weak_data,
        )
        self.assertEqual(weak["base_score"], 10)
        self.assertGreater(weak["deduction_points"], 0)
        self.assertFalse(weak["advanced"])

        strong_data = {
            "member_inputs": "甲每周投入8小时负责渠道和客户记录；乙每周投入10小时负责产品流程；丙每周投入6小时负责访谈和财务台账，三人分别确认角色与回报预期。",
            "roles_and_deliverables": "甲每周交付渠道清单，乙交付可测试流程，丙交付访谈原始记录；每项成果均有唯一负责人和周五截止时间。",
            "decision_rights": "方向变化由三人共同讨论并至少两人同意；单笔超过500元支出需要全员同意；对外合作由负责人提案并书面记录。",
            "ownership_and_records": "账号由两人共同保管，文档进入共享目录，代码和客户资料仅用于本项目，贡献按每周交付记录。",
            "exit_mechanism": "成员退出提前14天通知，完成账号、资料和任务交接；未完成事项重新分配，成果使用和费用结算形成书面确认。",
            "open_conflicts": "目前无重大分歧；团队约定每月最后一个周五复核投入、角色和未解决事项。",
        }
        repaired = submit_node_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "team_governance",
            decision="章程已确认",
            form_data=strong_data,
        )
        self.assertEqual(repaired["final_score"], 10)
        self.assertTrue(repaired["advanced"])
        project = get_active_project(self.db_path, self.user_id)
        assert project is not None
        self.assertEqual(project["current_node"]["node_key"], "market_validation")
        artifacts = list_project_artifacts(self.db_path, self.project_id)
        self.assertEqual(len(artifacts), 3)
        self.assertEqual(artifacts[0]["status"], "已验证")
        team_node = next(node for node in project["nodes"] if node["node_key"] == "team_governance")
        growth = get_node_revision_growth(self.db_path, team_node["id"])
        assert growth is not None
        self.assertEqual(growth["revision_count"], 2)
        self.assertGreater(growth["score_delta"], 0)
        self.assertTrue(growth["resolved"])

    def test_offline_agents_persist_context_steps_chat_and_note(self) -> None:
        project = self._reach_team_node()
        settings = Settings(
            database_path=self.db_path,
            llm_api_key="",
            llm_base_url="https://example.invalid/v1",
            llm_model="offline-rules",
            llm_provider="离线专业模式",
            app_mode="development",
            llm_plugin_key="model.offline",
        )
        result = run_project_coach(
            settings,
            self.user_id,
            project,
            "团队成员中途退出怎么办？",
        )
        self.assertEqual(result["mode"], "离线专业模式")
        self.assertIn("退出", result["content"])
        messages = list_conversation_messages(
            self.db_path,
            self.project_id,
            project["current_node"]["id"],
        )
        self.assertEqual([item["role"] for item in messages], ["user", "assistant"])
        runs = list_agent_runs(self.db_path, self.project_id)
        self.assertEqual(runs[0]["status"], "已完成")
        self.assertGreaterEqual(len(runs[0]["steps"]), 4)
        artifact_id = save_message_as_artifact(
            self.db_path,
            self.project_id,
            project["current_node"]["id"],
            result["message_id"],
            "退出机制建议",
        )
        self.assertGreater(artifact_id, 0)
        self.assertEqual(list_project_artifacts(self.db_path, self.project_id)[0]["artifact_type"], "项目教练笔记")

    def test_company_market_business_path_can_finish_project(self) -> None:
        save_organization_facts(
            self.db_path,
            self.user_id,
            self.project_id,
            {
                "charging_status": "已经收费",
                "contract_need": "明确需要",
                "invoice_need": "明确需要",
                "investment_status": "没有计划",
                "cooperation_horizon": "准备长期经营",
                "real_transactions": "8",
            },
        )
        submit_organization_decision(
            self.db_path,
            self.user_id,
            self.project_id,
            selected_route="申请设立经营主体",
            facts_summary="项目位于武汉，共有三名成员，已完成八笔收费交易，客户明确提出合同和开票要求，成员准备长期经营。",
            comparison="继续以团队运行无法稳定承接合同和开票；设立经营主体会增加登记与维护责任，但更符合当前持续交易需要。",
            member_consensus="三名成员已经记录投入与角色，原则上同意进入设立准备，最终股东与出资仍需书面确认。",
            official_checks="已记录全国经营主体登记注册服务网和武汉市登记入口，准备核验名称、经营范围、材料和办理日期。",
            risks_and_next_step="不把教学清单当成最终法律意见；下一步完成设立准备包并咨询所在地登记机关。",
        )

        company = {
            "registration_location": "湖北省武汉市洪山区",
            "entity_type": "有限责任公司",
            "proposed_name": "准备三个与循环教材服务有关的名称，最终名称以官方名称申报系统核验结果为准。",
            "business_scope": "实际业务包括二手教材信息服务和线下撮合；已通过官方经营范围查询入口形成草案，并把可能涉及许可的事项单独标记。",
            "shareholders_capital": "甲拟认缴3万元、乙2万元、丙1万元，均以货币出资并在章程约定期限内完成；三人已评估资金来源和履行能力。",
            "address_and_governance": "拟使用洪山区合规场地并核验住所材料；甲拟任法定代表人，乙负责运营，丙负责财务资料，任职安排待全员确认。",
            "official_verification": "2026-10-13通过全国经营主体登记注册服务网和武汉市官方入口核验名称、经营范围与材料，税务和住所细节仍待窗口确认。",
            "materials_and_owners": "甲负责申请书和名称，乙负责章程与任职文件，丙负责股东资格、住所和出资资料；每项均记录完成状态和复核日期。",
        }
        result = submit_node_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "company_registration_preparation",
            decision="材料齐备并完成专业核验",
            form_data=company,
        )
        self.assertTrue(result["advanced"])

        market = {
            "target_customer": "本校每学期需要购买专业教材、愿意当面验书并希望比新书节省费用的大一至大三学生。",
            "riskiest_assumption": "一周内接触30名目标学生，至少10人愿意留下联系方式并有3人完成真实教材发布。",
            "experiment_plan": "甲在两个班级群招募，乙组织线下验书，丙匿名记录原话、发布和成交行为，实验持续七天。",
            "pass_threshold": "接触30人，至少10人留下联系方式、3人真实发布；少于2人发布即判定当前假设未获支持。",
            "raw_evidence": "保存30名接触对象的匿名编号、8条访谈原话、12人联系方式、5条真实发布记录和2笔当面交易截图编号。",
            "result_summary": "实际12人留下联系方式、5人发布、2人完成交易；发布超过阈值，但交易转化仍需下一轮观察。",
            "decision_basis": "目标顾客和发布意愿获得支持，因此进入商业模式验证；下一轮重点验证撮合服务的收费意愿和履约成本。",
        }
        result = submit_node_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "market_validation",
            decision="假设获得支持",
            form_data=market,
        )
        self.assertTrue(result["advanced"])

        model = {
            "target_customer": "本校需要在一周内买到指定专业教材、愿意当面验书且重视价格透明的大一至大三学生。",
            "value_proposition": "帮助学生快速找到可当面验书的同校教材；已有5条发布、2笔交易和8条访谈原话作为初步证据。",
            "channels_relationships": "通过班级群和课程社群触达，首次使用由校园大使协助，交易后邀请评价并提醒下学期回收。",
            "revenue_model": "先验证每笔成功交易收取2元服务费，由买卖双方选择一方支付；下一轮用真实报价测试付费意愿。",
            "cost_structure": "主要成本为校园大使时间、内容审核和线下纠纷处理；当前每周预算200元，可承担小规模验证。",
            "resources_activities_partners": "团队维护信息与规则，班级群管理员协助触达，线下自提点作为潜在合作方，甲负责合作推进。",
            "model_evidence": "顾客和发布需求已有访谈、发布与交易证据；收费意愿只有弱证据，复购、纠纷成本和规模化渠道尚未验证，已经逐项标记证据来源和缺口。",
            "next_experiment": "未来七天向10名有明确交易意向的学生展示2元服务费，至少4人接受且完成2笔付费交易；甲负责并保存报价记录。",
        }
        result = submit_node_workspace(
            self.db_path,
            self.user_id,
            self.project_id,
            "business_model_validation",
            decision="商业模式初步成立",
            form_data=model,
        )
        self.assertTrue(result["project_completed"])
        self.assertIsNone(get_active_project(self.db_path, self.user_id))
        latest = get_latest_project(self.db_path, self.user_id)
        assert latest is not None
        self.assertEqual(latest["status"], "已完成")
        self.assertEqual(len(latest["nodes"]), 4)
        self.assertTrue(all(node["status"] == "已完成" for node in latest["nodes"]))


if __name__ == "__main__":
    unittest.main()
