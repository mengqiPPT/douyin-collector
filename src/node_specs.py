"""专业项目节点的可执行工作区定义。"""

from __future__ import annotations

from typing import Any


NODE_SPECS: dict[str, dict[str, Any]] = {
    "team_governance": {
        "short_goal": "和全部核心成员确认分工、决策、成果归属与退出办法",
        "estimated_minutes": 35,
        "decision_label": "本轮团队结论",
        "decision_options": ("章程已确认", "存在重大分歧"),
        "fields": (
            {
                "key": "member_inputs",
                "label": "1. 每名成员的投入与角色预期",
                "type": "textarea",
                "height": 150,
                "placeholder": "分别写明每名成员预计投入的时间、资源、主要职责和希望获得的回报。",
            },
            {
                "key": "roles_and_deliverables",
                "label": "2. 角色、任务与交付物",
                "type": "textarea",
                "height": 130,
                "placeholder": "谁负责用户、产品、运营、财务或技术？每项工作交付什么？",
            },
            {
                "key": "decision_rights",
                "label": "3. 重大事项如何决策",
                "type": "textarea",
                "height": 130,
                "placeholder": "至少说明方向变化、费用支出、对外合作三类事项由谁提出、谁参与、如何决定。",
            },
            {
                "key": "ownership_and_records",
                "label": "4. 成果归属与贡献记录",
                "type": "textarea",
                "height": 120,
                "placeholder": "说明账号、文档、代码、客户资料和阶段成果如何保管与使用。",
            },
            {
                "key": "exit_mechanism",
                "label": "5. 退出、减少投入和交接办法",
                "type": "textarea",
                "height": 130,
                "placeholder": "写明提前通知、资料交接、未完成任务、成果使用和争议处理。",
            },
            {
                "key": "open_conflicts",
                "label": "6. 尚未解决的分歧与处理期限",
                "type": "textarea",
                "height": 100,
                "placeholder": "没有分歧也要记录“目前无重大分歧”，并写明复核日期。",
            },
        ),
        "coach_prompts": (
            "团队怎么分工？",
            "决策权怎么定？",
            "成员退出怎么办？",
        ),
    },
    "company_registration_preparation": {
        "short_goal": "形成可以拿去核验的设立材料准备包",
        "estimated_minutes": 45,
        "decision_label": "本轮材料状态",
        "decision_options": ("材料齐备并完成专业核验", "需要补充或咨询"),
        "fields": (
            {
                "key": "registration_location",
                "label": "1. 拟登记地区",
                "type": "text",
                "placeholder": "例如：湖北省武汉市洪山区",
            },
            {
                "key": "entity_type",
                "label": "2. 拟设立主体类型",
                "type": "select",
                "options": ("有限责任公司", "个体工商户", "暂不确定，需要比较"),
            },
            {
                "key": "proposed_name",
                "label": "3. 名称备选与核验状态",
                "type": "textarea",
                "height": 100,
                "placeholder": "至少准备三个名称，并记录是否通过官方名称申报系统核验。",
            },
            {
                "key": "business_scope",
                "label": "4. 实际业务与经营范围草案",
                "type": "textarea",
                "height": 140,
                "placeholder": "先用普通话写清实际做什么，再记录官方系统生成或核验的经营范围表述和许可事项。",
            },
            {
                "key": "shareholders_capital",
                "label": "5. 股东与出资计划",
                "type": "textarea",
                "height": 150,
                "placeholder": "逐人写明金额、比例、出资方式、期限、资金来源和无法按期履行时的处理。",
            },
            {
                "key": "address_and_governance",
                "label": "6. 住所、法定代表人和治理人员",
                "type": "textarea",
                "height": 130,
                "placeholder": "记录住所证明现状，以及法定代表人、董事、监事或经理候选安排。",
            },
            {
                "key": "official_verification",
                "label": "7. 官方核验记录",
                "type": "textarea",
                "height": 150,
                "placeholder": "记录官方入口、核验日期、查询结果，以及仍需向登记、税务或专业人员确认的问题。",
            },
            {
                "key": "materials_and_owners",
                "label": "8. 材料清单、负责人和状态",
                "type": "textarea",
                "height": 150,
                "placeholder": "逐项列出申请书、章程、主体资格、任职文件、住所材料等，由谁负责，目前缺什么。",
            },
        ),
        "coach_prompts": (
            "公司还是个体？",
            "经营范围应该怎么写？",
            "股东出资怎么定？",
            "我缺哪些材料？",
        ),
    },
    "market_validation": {
        "short_goal": "用一次真实实验判断最危险的市场假设",
        "estimated_minutes": 40,
        "decision_label": "本轮市场结论",
        "decision_options": ("假设获得支持", "假设未获支持"),
        "fields": (
            {
                "key": "target_customer",
                "label": "1. 本轮只验证哪一类顾客",
                "type": "textarea",
                "height": 100,
                "placeholder": "写具体场景、行为特征、当前替代方案，不要只写“学生”或“年轻人”。",
            },
            {
                "key": "riskiest_assumption",
                "label": "2. 风险最高、最需要先验证的假设",
                "type": "textarea",
                "height": 110,
                "placeholder": "例如：每周至少有20名本校学生愿意发布可当面交易的闲置教材。",
            },
            {
                "key": "experiment_plan",
                "label": "3. 要做什么真实实验",
                "type": "textarea",
                "height": 130,
                "placeholder": "说明对象、人数、时间、场景、行动、负责人和记录方式。",
            },
            {
                "key": "pass_threshold",
                "label": "4. 行动前确定的通过与不通过阈值",
                "type": "textarea",
                "height": 100,
                "placeholder": "例如：接触30人，至少10人留下联系方式且3人完成真实发布。",
            },
            {
                "key": "raw_evidence",
                "label": "5. 原始证据",
                "type": "textarea",
                "height": 160,
                "placeholder": "粘贴匿名访谈原话、观察记录、试用行为、交易数量或文件名称，不要只写总结。",
            },
            {
                "key": "result_summary",
                "label": "6. 结果与阈值比较",
                "type": "textarea",
                "height": 120,
                "placeholder": "实际完成多少？哪些行为出现或没有出现？与事先阈值有什么差距？",
            },
            {
                "key": "decision_basis",
                "label": "7. 继续、修改或停止的依据",
                "type": "textarea",
                "height": 120,
                "placeholder": "逐条说明证据如何支持本轮决定，以及下一轮要改什么。",
            },
        ),
        "coach_prompts": (
            "怎么找访谈对象？",
            "什么才算真实市场证据？",
            "实验阈值怎么定？",
        ),
    },
    "business_model_validation": {
        "short_goal": "把商业模式的关键判断和真实证据对应起来",
        "estimated_minutes": 45,
        "decision_label": "本轮模式结论",
        "decision_options": ("商业模式初步成立", "仍需继续验证"),
        "fields": (
            {
                "key": "target_customer",
                "label": "1. 目标顾客与使用场景",
                "type": "textarea",
                "height": 110,
                "placeholder": "写清是谁、在什么情况下、为什么会行动，以及现在如何解决。",
            },
            {
                "key": "value_proposition",
                "label": "2. 价值主张与已有证据",
                "type": "textarea",
                "height": 130,
                "placeholder": "说明解决什么问题，并引用访谈、试用或交易证据。",
            },
            {
                "key": "channels_relationships",
                "label": "3. 获客渠道与顾客关系",
                "type": "textarea",
                "height": 120,
                "placeholder": "顾客在哪里被触达、如何第一次使用、如何持续回来？",
            },
            {
                "key": "revenue_model",
                "label": "4. 收入或回报方式",
                "type": "textarea",
                "height": 110,
                "placeholder": "谁为哪项价值付费或提供资源？价格或回报假设来自什么证据？",
            },
            {
                "key": "cost_structure",
                "label": "5. 关键成本与可承担范围",
                "type": "textarea",
                "height": 110,
                "placeholder": "列出获客、履约、人员、场地、技术和合规成本，并说明当前能否承担。",
            },
            {
                "key": "resources_activities_partners",
                "label": "6. 关键资源、活动与合作方",
                "type": "textarea",
                "height": 120,
                "placeholder": "哪些必须自己做，哪些可以合作，谁负责获得关键资源？",
            },
            {
                "key": "model_evidence",
                "label": "7. 已有证据与证据缺口",
                "type": "textarea",
                "height": 150,
                "placeholder": "分别标注已验证、只有弱证据、尚未验证的关键判断。",
            },
            {
                "key": "next_experiment",
                "label": "8. 下一轮风险最高的验证实验",
                "type": "textarea",
                "height": 140,
                "placeholder": "写明假设、对象、行动、阈值、负责人和完成时间。",
            },
        ),
        "coach_prompts": (
            "画布先填什么？",
            "收入模式怎么验证？",
            "模式成立了吗？",
        ),
    },
}


def get_node_spec(node_key: str) -> dict[str, Any] | None:
    """返回可执行节点定义。"""
    return NODE_SPECS.get(node_key)


def build_workspace_defaults(node_key: str, project: dict[str, Any]) -> dict[str, str]:
    """只带入已经存在的项目事实，不虚构专业结论。"""
    defaults = {field["key"]: "" for field in NODE_SPECS[node_key]["fields"]}
    if node_key == "company_registration_preparation":
        defaults["registration_location"] = str(project.get("location", ""))
        defaults["entity_type"] = "暂不确定，需要比较"
        defaults["official_verification"] = "尚未核验。待记录官方入口、核验日期、查询结果和待咨询事项。"
    elif node_key == "team_governance":
        defaults["member_inputs"] = f"当前共有{project.get('member_count', 1)}名核心成员，尚待每名成员分别填写投入与角色预期。"
    elif node_key == "market_validation":
        defaults["target_customer"] = ""
    elif node_key == "business_model_validation":
        defaults["target_customer"] = ""
    return defaults


def triggered_rule_keys(node_key: str, data: dict[str, str]) -> list[str]:
    """用可观察字段缺口触发数据底座中的扣分规则。"""
    value = lambda key: str(data.get(key, "")).strip()
    if node_key == "team_governance":
        return [
            rule
            for triggered, rule in (
                (len(value("member_inputs")) < 50 or "尚待" in value("member_inputs"), "missing_member_input"),
                (len(value("decision_rights")) < 35, "unclear_decision_rights"),
                (len(value("exit_mechanism")) < 35, "no_exit_rule"),
            )
            if triggered
        ]
    if node_key == "company_registration_preparation":
        verification = value("official_verification")
        return [
            rule
            for triggered, rule in (
                (len(verification) < 50 or "尚未核验" in verification, "outdated_materials"),
                (len(value("shareholders_capital")) < 50, "capital_unrealistic"),
                (len(value("business_scope")) < 40, "scope_unverified"),
            )
            if triggered
        ]
    if node_key == "market_validation":
        return [
            rule
            for triggered, rule in (
                (len(value("raw_evidence")) < 50, "no_original_evidence"),
                (len(value("pass_threshold")) < 25, "threshold_after_result"),
                (len(value("decision_basis")) < 40, "decision_unsupported"),
            )
            if triggered
        ]
    if node_key == "business_model_validation":
        customer = value("target_customer")
        return [
            rule
            for triggered, rule in (
                (len(customer) < 35 or customer in {"所有人", "年轻人", "企业", "学生"}, "customer_too_broad"),
                (len(value("model_evidence")) < 50, "model_without_evidence"),
                (len(value("next_experiment")) < 45, "no_next_experiment"),
            )
            if triggered
        ]
    return []
