from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from src.db import ensure_demo_user, init_database
from src.project_workflow import (
    analyze_organization_facts,
    create_project,
    get_active_project,
    save_organization_facts,
    submit_organization_decision,
)


class Phase13ProjectWorkflowTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "journey.db"
        init_database(self.db_path)
        self.user_id = ensure_demo_user(self.db_path)
        self.project_id = create_project(
            self.db_path,
            self.user_id,
            name="校园二手交易",
            description="帮助学生发布和交易闲置物品",
            member_count=3,
            location="武汉",
        )

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_new_project_starts_at_organization_decision(self) -> None:
        project = get_active_project(self.db_path, self.user_id)
        self.assertIsNotNone(project)
        assert project is not None
        self.assertEqual(project["name"], "校园二手交易")
        self.assertEqual(project["current_node"]["node_key"], "organization_form_decision")
        self.assertEqual(project["current_node"]["facts"], [])

    def test_fact_analysis_distinguishes_team_and_entity_signals(self) -> None:
        team = analyze_organization_facts(
            {
                "charging_status": "尚未收费",
                "contract_need": "暂不需要",
                "invoice_need": "暂不需要",
                "investment_status": "没有计划",
                "real_transactions": "0",
            }
        )
        entity = analyze_organization_facts(
            {
                "charging_status": "已经收费",
                "contract_need": "明确需要",
                "invoice_need": "明确需要",
                "investment_status": "没有计划",
                "real_transactions": "6",
            }
        )
        self.assertEqual(team["decision_key"], "stay_team")
        self.assertEqual(entity["decision_key"], "prepare_entity")

    def test_submission_starts_at_full_score_and_applies_repairable_deductions(self) -> None:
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
        weak = submit_organization_decision(
            self.db_path,
            self.user_id,
            self.project_id,
            selected_route="继续作为项目团队",
            facts_summary="还没开始。",
            comparison="团队简单。",
            member_consensus="大家同意。",
            official_checks="以后再查。",
            risks_and_next_step="先做市场验证。",
        )
        self.assertEqual(weak["base_score"], 10)
        self.assertGreater(weak["deduction_points"], 0)
        self.assertEqual(weak["status"], "待修改")

        repaired = submit_organization_decision(
            self.db_path,
            self.user_id,
            self.project_id,
            selected_route="继续作为项目团队",
            facts_summary="项目位于武汉，有三名成员，目前没有收费、合同、开票、融资和真实交易，仍处于早期验证阶段。",
            comparison="团队运行有利于低成本验证需求，但需要明确分工和成果归属；设立经营主体能够承接交易，但当前会增加登记和持续维护负担。",
            member_consensus="三名成员同意先作为团队运行一个学期，并共同完成市场验证和团队章程。",
            official_checks="通过全国经营主体登记注册服务网核验经营范围和办理入口，出现正式交易时再咨询所在地登记机关。",
            risks_and_next_step="出现持续收费、合同、开票或融资需求时重新判断；下一步完成团队章程。",
        )
        self.assertEqual(repaired["final_score"], 10)
        self.assertEqual(repaired["deductions"], [])
        project = get_active_project(self.db_path, self.user_id)
        assert project is not None
        self.assertEqual(project["current_node"]["node_key"], "team_governance")
        self.assertEqual(project["nodes"][0]["status"], "已完成")


if __name__ == "__main__":
    unittest.main()
