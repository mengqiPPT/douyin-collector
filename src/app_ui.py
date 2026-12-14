"""创学智伴 Streamlit 页面。"""

from __future__ import annotations

import json
from html import escape
from typing import Any

import streamlit as st

from src.agent_system import (
    agent_registry,
    list_agent_runs,
    list_conversation_messages,
    save_message_as_artifact,
)
from src.config import Settings, get_configured_model_settings
from src.intake import (
    PROJECT_TRACK_KEY,
    TRACK_DEFINITIONS,
    confirm_intake,
    get_or_create_intake,
    run_intake_conversation_turn,
    visible_intake_fields,
)
from src.node_specs import get_node_spec
from src.node_workflow import (
    get_node_revision_growth,
    list_project_artifacts,
    project_completion_summary,
)
from src.llm import test_llm_connection
from src.rich_input import AttachmentPayload, prepare_rich_input
from src.plugin_runtime import list_capability_plugins
from src.knowledge_plugins import (
    count_plugin_cards,
    get_knowledge_plugin,
    list_knowledge_plugins,
    search_plugin_cards,
    set_knowledge_plugin_status,
    validate_knowledge_plugins,
)
from src.professional_kb import (
    get_professional_node,
    list_professional_sources,
    validate_professional_knowledge_base,
)
from src.project_workflow import (
    archive_active_project,
    create_project,
    get_active_project,
    get_latest_project,
    list_user_projects,
    save_organization_facts,
    submit_organization_decision,
)
from src.repository import get_user_profile, update_user_profile
from src.workspace_interview import (
    confirm_workspace_interview,
    get_or_create_workspace_interview,
    run_workspace_conversation_turn,
)


def _facts_as_dict(node: dict[str, Any]) -> dict[str, str]:
    return {item["fact_key"]: item["value"] for item in node.get("facts", [])}


def _organization_defaults(project: dict[str, Any], node: dict[str, Any]) -> dict[str, str]:
    facts = _facts_as_dict(node)
    recommended_route = (
        "申请设立经营主体"
        if node.get("decision_key") == "prepare_entity"
        else "继续作为项目团队"
    )
    consensus = (
        "当前为个人项目；后续增加核心成员时，重新确认角色、投入和成果归属。"
        if int(project["member_count"]) == 1
        else "核心成员需要分别确认当前路线，并记录个人投入、职责、不同意见和后续责任人。"
    )
    return {
        "route": recommended_route,
        "facts": (
            f"项目“{project['name']}”位于{project['location']}，有{project['member_count']}名核心成员。"
            f"目前{facts.get('charging_status', '尚未确认收费情况')}，合同需求为“{facts.get('contract_need', '未确认')}”，"
            f"开票需求为“{facts.get('invoice_need', '未确认')}”，已完成{facts.get('real_transactions', '0')}笔真实交易。"
        ),
        "comparison": (
            "继续以团队运行可以先验证需求和协作方式，但必须明确成员分工与成果归属；"
            "设立经营主体可以承接正式交易，但需要核验登记、出资、经营范围和持续维护责任。"
        ),
        "consensus": consensus,
        "checks": (
            "通过全国经营主体登记注册服务网核验所在地办理入口、经营范围和现行材料；"
            "涉及法律、税务事项时向所在地登记机关或专业人员确认。"
        ),
        "risks": (
            "如果项目开始持续收费、签订合同、需要开票或接受投资，将重新评估组织形式；"
            "下一步按照当前选择完成团队治理或经营主体设立准备。"
        ),
    }


def _render_score(submission: dict[str, Any], *, advanced: bool = False) -> None:
    st.subheader("本次成果评价", icon=":material/fact_check:")
    columns = st.columns(3)
    columns[0].metric("提交基础分", f"{submission['base_score']}分")
    columns[1].metric("质量扣分", f"-{submission['deduction_points']}分")
    columns[2].metric("当前得分", f"{submission['final_score']}分")
    if submission["status"] == "已完成":
        message = "当前成果已经达到节点要求。" if not advanced else "当前成果已经达到节点要求，学习旅程进入下一步。"
        st.success(message, icon=":material/task_alt:")
    else:
        st.warning("成果已经提交并获得基础满分；以下质量缺口产生扣分，修订后重新提交可以恢复。")
    for deduction in submission.get("deductions", []):
        with st.container(border=True):
            st.markdown(f"**-{deduction['points']}分 · {deduction['title']}**")
            st.write(deduction["reason"])
            st.caption(f"恢复方法：{deduction['repair']}")


def _render_professional_basis(package: dict[str, Any]) -> None:
    with st.expander("专业依据与使用边界", icon=":material/menu_book:"):
        for item in package.get("knowledge", []):
            st.markdown(f"**{item['title']}** · {item['domain_name']}")
            st.write(item["summary"])
            st.caption(f"项目中怎么用：{item['application_guidance']}")
            if item["caution"]:
                st.caption(f"边界：{item['caution']}")
            if item["source_url"]:
                st.markdown(f"[查看来源：{item['source_title']}]({item['source_url']})")


def _combined_workspace_messages(
    interview: dict[str, Any],
    professional_messages: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """把后台采集与专业回答合并成用户看到的一条会话。"""
    combined: list[dict[str, Any]] = []
    for index, message in enumerate(interview["messages"]):
        combined.append(
            {
                **message,
                "message_id": None,
                "sources": [],
                "sort_index": index,
            }
        )
    offset = len(combined)
    for index, message in enumerate(professional_messages):
        combined.append(
            {
                **message,
                "message_id": int(message["id"]),
                "sort_index": offset + index,
            }
        )
    return sorted(
        combined,
        key=lambda item: (
            str(item.get("created_at", "")),
            0 if item.get("role") == "user" else 1,
            int(item["sort_index"]),
        ),
    )


def _run_workspace_prompt(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    prompt: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
    knowledge_plugin_keys: list[str] | None = None,
) -> None:
    with st.status(":shimmer[正在理解并整理]", type="compact") as status:
        try:
            result = run_workspace_conversation_turn(
                settings,
                user_id,
                project,
                prompt,
                context=context,
                model_settings=model_settings,
                knowledge_plugin_keys=knowledge_plugin_keys,
            )
            label = "已经回答并保留专业依据" if result["kind"] == "help" else "已在后台更新成果与学习旅程"
            status.update(label=label, state="complete")
            st.rerun()
        except ValueError as exc:
            status.update(label="这次没有保存", state="error")
            st.error(str(exc))


def _provider_label(settings: Settings) -> str:
    return {
        "qwen": "阿里云千问",
        "zhipu": "智谱 GLM",
        "custom": "兼容模型",
    }.get(settings.llm_provider, settings.llm_provider)


def _chat_capability_controls(
    settings: Settings,
    *,
    key_prefix: str,
    show_knowledge: bool,
    button_label: str = "标准模式",
) -> tuple[list[Settings], list[str] | None]:
    models = get_configured_model_settings(settings.database_path)
    if not models:
        models = [settings]
    model_by_label = {_provider_label(item): item for item in models}
    default_label = _provider_label(models[0])
    selected_models = [models[0]]
    selected_plugins: list[str] | None = None
    with st.popover(
        button_label,
        icon=":material/account_tree:",
        help="模型、专家与知识库",
    ):
        st.caption("选择本轮由一个模型回答，或让多个模型并行分析后汇总。")
        mode = st.segmented_control(
            "模型调用方式",
            ("单模型", "多模型协同"),
            default="单模型",
            key=f"{key_prefix}_model_mode",
            width="stretch",
        )
        if mode == "多模型协同":
            labels = st.multiselect(
                "参与模型",
                tuple(model_by_label),
                default=tuple(model_by_label),
                key=f"{key_prefix}_multi_models",
            )
            selected_models = [model_by_label[label] for label in labels] or [models[0]]
        else:
            label = st.selectbox(
                "本轮模型",
                tuple(model_by_label),
                index=list(model_by_label).index(default_label),
                key=f"{key_prefix}_single_model",
            )
            selected_models = [model_by_label[str(label)]]

        if show_knowledge:
            enabled = st.toggle(
                "调用专业知识库",
                value=True,
                key=f"{key_prefix}_knowledge_enabled",
            )
            if enabled:
                plugins = [
                    item
                    for item in list_knowledge_plugins(settings.database_path)
                    if item.get("status") == "已启用"
                ]
                plugin_by_name = {str(item["name"]): str(item["plugin_key"]) for item in plugins}
                names = st.multiselect(
                    "本轮专家 / 专家团",
                    tuple(plugin_by_name),
                    placeholder="不选则由系统自动判断",
                    key=f"{key_prefix}_experts",
                )
                selected_plugins = [plugin_by_name[name] for name in names] or None
            else:
                selected_plugins = []
    return selected_models, selected_plugins


def _chat_submission(submission: Any, model_settings: list[Settings]) -> tuple[str, str]:
    text = str(getattr(submission, "text", submission) or "").strip()
    files = []
    for uploaded in getattr(submission, "files", ()) or ():
        files.append(
            AttachmentPayload(
                name=str(uploaded.name),
                mime_type=str(uploaded.type or "application/octet-stream"),
                data=uploaded.getvalue(),
            )
        )
    audio = getattr(submission, "audio", None)
    audio_payload = None
    if audio is not None:
        audio_payload = AttachmentPayload(
            name=str(getattr(audio, "name", "语音输入.wav")),
            mime_type=str(getattr(audio, "type", "audio/wav") or "audio/wav"),
            data=audio.getvalue(),
        )
    result = prepare_rich_input(
        text,
        files=files,
        audio=audio_payload,
        model_settings=model_settings,
    )
    return result.message, result.context


def _bottom_chat_input(
    settings: Settings,
    *,
    key_prefix: str,
    placeholder: str,
    show_knowledge: bool,
    pinned: bool = True,
    context_label: str = "新项目",
) -> tuple[Any, list[Settings], list[str] | None]:
    host = st.bottom if pinned else st.container()
    with host:
        with st.container(key="harness_composer_shell"):
            with st.container(
                key="harness_composer_context",
                horizontal=True,
                vertical_alignment="center",
                gap="small",
            ):
                st.caption(f":material/folder: {context_label}")
                selected_models, selected_plugins = _chat_capability_controls(
                    settings,
                    key_prefix=key_prefix,
                    show_knowledge=show_knowledge,
                )
            submission = st.chat_input(
                placeholder,
                key=f"{key_prefix}_chat_input",
                accept_file="multiple",
                file_type=["txt", "md", "pdf", "docx", "csv", "json", "jpg", "jpeg", "png", "webp"],
                accept_audio=True,
                audio_sample_rate=16000,
                submit_mode="disable",
            )
    return submission, selected_models, selected_plugins


def _render_intake_status(settings: Settings, user_id: int, intake: dict[str, Any]) -> None:
    track_key = str(intake["data"].get(PROJECT_TRACK_KEY, "project"))
    track = TRACK_DEFINITIONS.get(track_key, TRACK_DEFINITIONS["project"])
    st.caption(track["summary"])
    st.progress(
        intake["completed_count"] / intake["total_count"],
        text=f"已整理 {intake['completed_count']}/{intake['total_count']} 项",
    )
    for field in visible_intake_fields(intake["data"]):
        value = str(intake["data"].get(field["key"], "")).strip()
        if field["key"] == "member_count" and value:
            value += " 人"
        icon = ":material/check_circle:" if value else ":material/radio_button_unchecked:"
        st.markdown(f"{icon} **{field['label']}** · {value or '待确认'}")
    st.caption("系统只保存你明确说过的事实；路线不对时可以直接在对话中纠正。")
    if intake["status"] == "待确认":
        if st.button(
            "生成学习旅程",
            type="primary",
            icon=":material/route:",
            width="stretch",
            key="confirm_project_intake",
        ):
            try:
                confirm_intake(settings, user_id, int(intake["id"]))
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def _render_create_project(settings: Settings, user_id: int, latest: dict[str, Any] | None) -> None:
    intake = get_or_create_intake(settings.database_path, user_id)
    has_user_message = any(item["role"] == "user" for item in intake["messages"])
    submission = None
    selected_models: list[Settings] = [settings]

    if not has_user_message:
        with st.container(key="harness_empty_state", horizontal_alignment="center"):
            with st.container(
                key="harness_brand_lockup",
                horizontal=True,
                vertical_alignment="center",
                horizontal_alignment="center",
                gap="small",
            ):
                st.image("assets/brand/chuangxue-mark.png", width=42, alt="创学智伴")
                st.title("创学智伴")
            submission, selected_models, _ = _bottom_chat_input(
                settings,
                key_prefix="project_intake",
                placeholder="描述你正在做的项目、遇到的问题，或添加已有材料",
                show_knowledge=False,
                pinned=False,
                context_label="新项目",
            )
    else:
        with st.container(
            key="harness_page_header",
            horizontal=True,
            vertical_alignment="center",
            gap="small",
        ):
            st.markdown("**项目建档对话**")
            st.caption("标准模式")
        _, center, _ = st.columns([1, 6, 1], gap="large")
        with center:
            with st.container(
                key="harness_toolbar",
                horizontal=True,
                vertical_alignment="center",
                horizontal_alignment="distribute",
            ):
                st.caption("创学智伴 · 项目建档对话")
                with st.popover(
                    f"已整理 {intake['completed_count']}/{intake['total_count']}",
                    icon=":material/data_check:",
                ):
                    _render_intake_status(settings, user_id, intake)
            with st.container(key="harness_chat_stream"):
                for message in intake["messages"]:
                    avatar = ":material/person:" if message["role"] == "user" else "assets/brand/chuangxue-mark.png"
                    with st.chat_message(message["role"], avatar=avatar):
                        st.markdown(message["content"])
        submission, selected_models, _ = _bottom_chat_input(
            settings,
            key_prefix="project_intake",
            placeholder="继续补充项目情况，或上传已有材料",
            show_knowledge=False,
            context_label="项目建档",
        )

    if submission:
        with st.status(":shimmer[正在理解并整理项目事实]", type="compact") as status:
            try:
                prompt, context = _chat_submission(submission, selected_models)
                result = run_intake_conversation_turn(
                    settings,
                    user_id,
                    prompt,
                    context=context,
                    model_settings=selected_models,
                )
                label = {
                    "help": "已经先回答你的问题",
                    "project_created": "项目已建立，学习旅程已经开始",
                }.get(result["kind"], "项目上下文已更新")
                status.update(label=label, state="complete")
                st.rerun()
            except ValueError as exc:
                status.update(label="这次没有保存", state="error")
                st.error(str(exc))


def _render_organization_facts(settings: Settings, user_id: int, project: dict[str, Any]) -> None:
    st.subheader("先回答6个现实问题", icon=":material/fact_check:")
    st.write("这里不考专业术语。主控 Agent 只根据已经发生的事实，判断先做团队治理还是进入经营主体设立准备。")
    with st.form("organization_fact_form"):
        charging = st.segmented_control(
            "项目是否已经向外部客户收费？",
            ("尚未收费", "准备收费", "已经收费"),
            default="尚未收费",
            required=True,
            key="fact_charging_status",
        )
        contract = st.segmented_control(
            "现在是否需要以项目名义签正式合同？",
            ("暂不需要", "还不确定", "明确需要"),
            default="暂不需要",
            required=True,
            key="fact_contract_need",
        )
        invoice = st.segmented_control(
            "客户是否已经提出开票要求？",
            ("暂不需要", "还不确定", "明确需要"),
            default="暂不需要",
            required=True,
            key="fact_invoice_need",
        )
        investment = st.segmented_control(
            "项目是否准备接受外部投资？",
            ("没有计划", "正在讨论", "正在准备"),
            default="没有计划",
            required=True,
            key="fact_investment_status",
        )
        horizon = st.segmented_control(
            "核心成员准备合作多久？",
            ("完成一次作业", "先合作一个学期", "准备长期经营"),
            default="先合作一个学期",
            required=True,
            key="fact_cooperation_horizon",
        )
        transactions = st.number_input(
            "已经完成多少笔真实交易？",
            min_value=0,
            max_value=100000,
            value=0,
            step=1,
            key="fact_real_transactions",
        )
        submitted = st.form_submit_button(
            "让主控智能体分析当前路线",
            type="primary",
            icon=":material/analytics:",
            width="stretch",
            key="save_project_facts",
        )
    if submitted:
        try:
            save_organization_facts(
                settings.database_path,
                user_id,
                int(project["id"]),
                {
                    "charging_status": str(charging),
                    "contract_need": str(contract),
                    "invoice_need": str(invoice),
                    "investment_status": str(investment),
                    "cooperation_horizon": str(horizon),
                    "real_transactions": str(int(transactions)),
                },
            )
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def _render_organization_decision(settings: Settings, user_id: int, project: dict[str, Any]) -> None:
    node = project["current_node"]
    package = get_professional_node(settings.database_path, "organization_form_decision")
    if package is None:
        st.error("组织形式专业任务没有正确初始化。")
        return
    st.subheader(node["decision_title"], icon=":material/account_tree:")
    st.write(node["rationale"])
    st.caption("这是学习建议，不代替登记机关、律师或税务专业人员的最终意见。")
    _render_professional_basis(package)
    defaults = _organization_defaults(project, node)
    latest = node.get("latest_submission")
    if latest:
        defaults = {
            "route": latest["selected_route"],
            "facts": latest["facts_summary"],
            "comparison": latest["comparison"],
            "consensus": latest["member_consensus"],
            "checks": latest["official_checks"],
            "risks": latest["risks_and_next_step"],
        }
        _render_score(latest)
    st.info("系统已经根据事实形成草稿。你需要核对、修改，并与核心成员确认。", icon=":material/edit_note:")
    with st.form("organization_decision_submission"):
        selected_route = st.segmented_control(
            "当前阶段选择",
            ("继续作为项目团队", "申请设立经营主体"),
            default=defaults["route"],
            required=True,
            key="submission_route",
        )
        facts_summary = st.text_area("1. 项目当前事实", value=defaults["facts"], height=120, key="submission_facts")
        comparison = st.text_area("2. 两条路线的比较", value=defaults["comparison"], height=130, key="submission_comparison")
        member_consensus = st.text_area("3. 成员意见与责任", value=defaults["consensus"], height=110, key="submission_consensus")
        official_checks = st.text_area("4. 官方核验事项", value=defaults["checks"], height=120, key="submission_checks")
        risks = st.text_area("5. 风险与下一步", value=defaults["risks"], height=120, key="submission_risks")
        submitted = st.form_submit_button(
            "提交成果并进入下一节点",
            type="primary",
            icon=":material/task_alt:",
            width="stretch",
            key="submit_organization_task",
        )
    if submitted:
        try:
            submit_organization_decision(
                settings.database_path,
                user_id,
                int(project["id"]),
                selected_route=str(selected_route),
                facts_summary=facts_summary,
                comparison=comparison,
                member_consensus=member_consensus,
                official_checks=official_checks,
                risks_and_next_step=risks,
            )
            st.rerun()
        except ValueError as exc:
            st.error(str(exc))


def _render_workspace_collection(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    interview: dict[str, Any],
    spec: dict[str, Any],
) -> None:
    st.progress(
        interview["completed_count"] / interview["total_count"],
        text=f"后台已整理 {interview['completed_count']}/{interview['total_count']} 项",
    )
    st.caption("只记录你明确表达的事实，没有说过的内容不会自动补造。")
    for index, field in enumerate(spec["fields"], 1):
        value = str(interview["data"].get(field["key"], "")).strip()
        icon = ":material/check_circle:" if value else ":material/radio_button_unchecked:"
        st.markdown(f"{icon} **{index}. {field['label'].split('. ', 1)[-1]}**")
        if value:
            st.caption(value)
    decision = str(interview["data"].get("_decision", "")).strip()
    decision_icon = ":material/check_circle:" if decision else ":material/radio_button_unchecked:"
    st.markdown(f"{decision_icon} **{spec['decision_label']}**")
    if decision:
        st.caption(decision)
    if interview["status"] == "待确认":
        if st.button(
            "提交成果并检查质量",
            type="primary",
            icon=":material/task_alt:",
            width="stretch",
            key=f"confirm_workspace_interview_{project['current_node']['node_key']}",
        ):
            try:
                result = confirm_workspace_interview(
                    settings, user_id, project, int(interview["id"])
                )
                st.session_state["last_submission_result"] = result
                st.rerun()
            except ValueError as exc:
                st.error(str(exc))


def _render_workspace_task(
    package: dict[str, Any],
    spec: dict[str, Any],
    node: dict[str, Any],
) -> None:
    task = package["tasks"][0]
    st.markdown(f"**{task['title']}**")
    st.write(task["instruction"])
    st.markdown(f"**完成后得到：** {task['expected_output']}")
    st.caption(f"预计 {spec['estimated_minutes']} 分钟 · 提交即获得基础分，质量缺口可修订恢复。")
    _render_professional_basis(package)
    if package.get("tools"):
        tool = package["tools"][0]
        with st.expander(f"工具 · {tool['name']}", icon=":material/build:"):
            st.write(tool["purpose"])
            for index, instruction in enumerate(tool["instructions"], 1):
                st.write(f"{index}. {instruction}")
    latest = node.get("latest_node_submission")
    if latest:
        _render_score(latest)


def _render_generic_workspace(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    navigation: dict[str, Any] | None = None,
) -> None:
    node = project["current_node"]
    node_key = str(node["node_key"])
    spec = get_node_spec(node_key)
    package = get_professional_node(settings.database_path, node_key)
    if spec is None or package is None:
        st.error("当前节点缺少可执行定义，请检查专业数据底座。")
        return
    interview = get_or_create_workspace_interview(settings.database_path, user_id, project)
    node_id = int(node["id"])
    professional_messages = list_conversation_messages(
        settings.database_path,
        int(project["id"]),
        node_id,
        limit=40,
    )
    messages = _combined_workspace_messages(interview, professional_messages)
    completed_nodes = sum(1 for item in project["nodes"] if item["status"] == "已完成")
    total_nodes = len(project["nodes"])
    has_user_message = any(message["role"] == "user" for message in messages)
    if has_user_message:
        with st.container(
            key="harness_page_header",
            horizontal=True,
            vertical_alignment="center",
            gap="small",
        ):
            st.markdown(f"**{project['name']}**")
            st.caption("标准模式")
        with st.container(
            key="harness_subnav",
            horizontal=True,
            vertical_alignment="center",
            gap="medium",
        ):
            st.markdown("对话")
            if navigation:
                st.page_link(
                    navigation["journey"],
                    label="学习旅程",
                    icon=":material/route:",
                )
                st.page_link(
                    navigation["agents"],
                    label="协作记录",
                    icon=":material/account_tree:",
                )
        _, center, _ = st.columns([1, 6, 1], gap="large")
        with center:
            with st.container(
                key="harness_toolbar",
                horizontal=True,
                vertical_alignment="center",
                horizontal_alignment="right",
                gap="small",
            ):
                with st.popover(
                    f"节点 {completed_nodes + 1}/{total_nodes}",
                    icon=":material/data_check:",
                ):
                    _render_workspace_collection(settings, user_id, project, interview, spec)
                with st.popover("当前任务", icon=":material/assignment:"):
                    _render_workspace_task(package, spec, node)
    if not has_user_message:
        with st.container(key="harness_empty_state", horizontal_alignment="center"):
            with st.container(
                key="harness_brand_lockup",
                horizontal=True,
                vertical_alignment="center",
                horizontal_alignment="center",
                gap="small",
            ):
                st.image("assets/brand/chuangxue-mark.png", width=42, alt="创学智伴")
                st.title("创学智伴")
            submission, selected_models, selected_plugins = _bottom_chat_input(
                settings,
                key_prefix=f"workspace_{node_key}",
                placeholder="说说进展、提出问题，或添加项目材料",
                show_knowledge=True,
                pinned=False,
                context_label=str(project["name"]),
            )
    else:
        with center:
            with st.container(key="harness_chat_stream"):
                for message in messages:
                    avatar = ":material/person:" if message["role"] == "user" else "assets/brand/chuangxue-mark.png"
                    with st.chat_message(message["role"], avatar=avatar):
                        st.markdown(message["content"])
                        if message["role"] == "assistant" and message.get("sources"):
                            with st.expander("专业来源", icon=":material/source:"):
                                for source in message["sources"]:
                                    label = source["title"]
                                    if source.get("checked_at"):
                                        label += f" · 复核于{source['checked_at']}"
                                    if source.get("url"):
                                        st.markdown(f"- [{label}]({source['url']})")
                                    else:
                                        st.write(f"- {label}")
                        if message["role"] == "assistant" and message.get("message_id"):
                            if st.button(
                                "保存为学习笔记",
                                icon=":material/bookmark_add:",
                                key=f"save_workspace_message_{message['message_id']}",
                            ):
                                save_message_as_artifact(
                                    settings.database_path,
                                    int(project["id"]),
                                    node_id,
                                    int(message["message_id"]),
                                    f"对话中的专业建议 · {node['title']}",
                                )
                                st.toast("已保存到成果档案。", icon=":material/check_circle:")
        submission, selected_models, selected_plugins = _bottom_chat_input(
            settings,
            key_prefix=f"workspace_{node_key}",
            placeholder="继续对话，或添加文件、图片和语音",
            show_knowledge=True,
            context_label=str(project["name"]),
        )
    if submission:
        try:
            prompt, context = _chat_submission(submission, selected_models)
            _run_workspace_prompt(
                settings,
                user_id,
                project,
                prompt,
                context=context,
                model_settings=selected_models,
                knowledge_plugin_keys=selected_plugins,
            )
        except ValueError as exc:
            st.error(str(exc))


def render_workspace(
    settings: Settings,
    user_id: int,
    navigation: dict[str, Any] | None = None,
) -> None:
    project = get_active_project(settings.database_path, user_id)
    latest = get_latest_project(settings.database_path, user_id)
    if project is None:
        _render_create_project(settings, user_id, latest)
        return
    node = project["current_node"]
    if node and node["node_key"] == "organization_form_decision":
        st.caption(f"{project['name']} · {project['location']} · {project['member_count']}名核心成员")
        st.title(node["title"])
        if node.get("decision_title"):
            _render_organization_decision(settings, user_id, project)
        else:
            _render_organization_facts(settings, user_id, project)
    elif node:
        _render_generic_workspace(settings, user_id, project, navigation=navigation)
    else:
        with st.container(key="harness_empty_state", horizontal_alignment="center"):
            st.image("assets/brand/chuangxue-mark.png", width=64, alt="创学智伴")
            st.title("这段项目旅程已经完成", text_alignment="center")
            st.caption("成果、修订与成长记录仍保存在成果档案中。", text_alignment="center")


def render_agent_center(settings: Settings, user_id: int) -> None:
    project = get_active_project(settings.database_path, user_id) or get_latest_project(settings.database_path, user_id)
    st.title("智能体协作")
    registry = agent_registry()
    st.dataframe(
        [
            {
                "智能体": item["name"],
                "负责内容": item["responsibility"],
                "能力插件": f"{item['plugin_key']} · v{item['version']}",
            }
            for item in registry
        ],
        hide_index=True,
        width="stretch",
        alt="当前学习旅程启用的功能智能体插件",
    )
    if project is None:
        st.info("建立项目后，这里会显示真实的 Agent 执行记录。")
        return
    runs = list_agent_runs(settings.database_path, int(project["id"]))
    st.subheader("真实执行记录", icon=":material/history:")
    if not runs:
        st.info("还没有执行记录。在项目工作台的同一会话中提问后，这里会显示后台协作步骤。")
        return
    for run in runs:
        with st.expander(
            f"#{run['id']} · {run['trigger_type']} · {run['execution_mode']} · {run['status']}",
            icon=":material/account_tree:",
        ):
            st.caption(f"节点：{run.get('node_title') or '项目整体'} · 开始：{run['started_at']}")
            for step in run["steps"]:
                state = "complete" if step["status"] in {"已完成", "跳过"} else "error" if step["status"] == "失败" else "running"
                with st.status(step["agent_name"], state=state, type="step"):
                    st.write(step["output_summary"])
            st.markdown(f"**本轮结果：** {run['summary']}")


def render_journey(settings: Settings, user_id: int) -> None:
    project = get_active_project(settings.database_path, user_id) or get_latest_project(settings.database_path, user_id)
    st.title("学习旅程")
    if project is None:
        st.info("建立真实项目后，这里会记录节点、决定、成果和修订。")
        return
    summary = project_completion_summary(settings.database_path, int(project["id"]))
    columns = st.columns(4)
    columns[0].metric("项目状态", project["status"])
    columns[1].metric("已完成节点", str(summary["completed_nodes"]))
    columns[2].metric("成果版本", str(summary["artifacts"]))
    columns[3].metric("教练消息", str(summary["messages"]))
    st.write(project["description"])
    for node in project["nodes"]:
        with st.container(border=True):
            color = "green" if node["status"] == "已完成" else "primary" if node["status"] == "进行中" else "gray"
            icon = ":material/check_circle:" if node["status"] == "已完成" else ":material/location_on:"
            st.badge(node["status"], icon=icon, color=color)
            st.subheader(f"{node['sequence']}. {node['title']}")
            st.caption(f"专业阶段：{node['stage']} · 成果：{node['professional_output']}")
            if node.get("decision_title"):
                st.markdown(f"**本节点决定：** {node['decision_title']}")
            submission = node.get("latest_submission") or node.get("latest_node_submission")
            if submission:
                st.write(f"最近提交：第{submission['revision']}版 · {submission['final_score']}分 · {submission['status']}")
                if submission.get("deductions"):
                    st.caption("待修复：" + "、".join(item["title"] for item in submission["deductions"]))
                growth = get_node_revision_growth(settings.database_path, int(node["id"]))
                if growth and growth["previous"]:
                    delta = int(growth["score_delta"])
                    st.metric(
                        "最近一次修订成长",
                        f"第{growth['latest']['revision']}版",
                        delta=f"{delta:+d}分",
                    )
                    if growth["resolved"]:
                        st.success("已修复：" + "、".join(growth["resolved"]), icon=":material/trending_up:")
                    if growth["new_gaps"]:
                        st.warning("新出现的缺口：" + "、".join(growth["new_gaps"]))


def _artifact_markdown(artifact: dict[str, Any]) -> str:
    lines = [f"# {artifact['title']}", "", f"状态：{artifact['status']}", f"得分：{artifact.get('score') or '未评分'}", ""]
    content = artifact["content"]
    if "decision" in content:
        lines.extend([f"## 结论", "", str(content["decision"]), ""])
    fields = content.get("fields", {})
    if fields:
        lines.extend(["## 成果内容", ""])
        lines.extend(f"### {key}\n\n{value}\n" for key, value in fields.items())
    if "content" in content:
        lines.extend(["## 对话学习笔记", "", str(content["content"])])
    return "\n".join(lines)


def render_artifacts(settings: Settings, user_id: int) -> None:
    project = get_active_project(settings.database_path, user_id) or get_latest_project(settings.database_path, user_id)
    st.title("成果档案")
    if project is None:
        st.info("完成或保存一个项目成果后，这里会形成可下载档案。")
        return
    artifacts = list_project_artifacts(settings.database_path, int(project["id"]))
    if not artifacts:
        st.info("当前还没有成果。回到项目工作台继续对话、提交任务或保存专业回答。")
        return
    for artifact in artifacts:
        with st.expander(
            f"{artifact['title']} · {artifact['status']}",
            icon=":material/description:",
        ):
            st.caption(f"节点：{artifact.get('node_title') or '项目整体'} · 版本：{artifact['revision']} · 更新时间：{artifact['updated_at']}")
            if artifact.get("score") is not None:
                st.metric("成果得分", f"{artifact['score']}分")
            st.json(artifact["content"], expanded=1)
            st.download_button(
                "下载 Markdown",
                data=_artifact_markdown(artifact),
                file_name=f"artifact-{artifact['id']}.md",
                mime="text/markdown",
                icon=":material/download:",
                key=f"download_artifact_{artifact['id']}",
            )


def render_knowledge(settings: Settings, user_id: int) -> None:
    project = get_active_project(settings.database_path, user_id) or get_latest_project(
        settings.database_path,
        user_id,
    )
    node_options = {
        "全部节点": None,
        "组织形式决策": "organization_form_decision",
        "团队治理": "team_governance",
        "经营主体设立准备": "company_registration_preparation",
        "市场验证": "market_validation",
        "商业模式验证": "business_model_validation",
    }
    plugins = list_knowledge_plugins(settings.database_path)
    selected_key = st.session_state.get("knowledge_selected_plugin")
    plugin = get_knowledge_plugin(settings.database_path, selected_key) if selected_key else None

    if plugin is None:
        st.title("插件中心")
        center_view = st.segmented_control(
            "插件类型",
            ("知识插件", "能力插件"),
            default="知识插件",
            key="plugin_center_view",
            label_visibility="collapsed",
        )
        if center_view == "能力插件":
            capability_plugins = list_capability_plugins(
                active_model_key=settings.llm_plugin_key,
                llm_enabled=settings.llm_enabled,
                include_development_providers=not settings.ai_required,
            )
            running = sum(1 for item in capability_plugins if item["status"] == "运行中")
            metrics = st.columns(4)
            metrics[0].metric("能力插件", str(len(capability_plugins)))
            metrics[1].metric("正在运行", str(running))
            metrics[2].metric(
                "功能 Agent",
                str(sum(1 for item in capability_plugins if item["kind"] == "agent")),
            )
            metrics[3].metric(
                "模型适配器",
                str(sum(1 for item in capability_plugins if item["kind"] == "model_provider")),
            )
            st.info(
                "这里采用 Harness 式能力组合：插件声明能力和依赖，再由学习旅程按当前节点调度。"
                "只有仓库内置并经过测试的代码插件可以执行，外部知识包仍然只读取数据。",
                icon=":material/account_tree:",
            )
            labels = {
                "kernel": ("学习旅程内核", ":material/route:"),
                "model_provider": ("模型服务", ":material/hub:"),
                "agent": ("功能智能体", ":material/smart_toy:"),
            }
            for kind in ("kernel", "model_provider", "agent"):
                title, icon = labels[kind]
                st.subheader(title, icon=icon)
                items = [item for item in capability_plugins if item["kind"] == kind]
                columns = st.columns(2, gap="large")
                for index, item in enumerate(items):
                    with columns[index % 2].container(border=True, height="stretch"):
                        color = "green" if item["status"] == "运行中" else "gray"
                        st.badge(item["status"], color=color)
                        st.markdown(f"**{item['name']}**")
                        st.write(item["description"])
                        st.caption("能力：" + " · ".join(item["capabilities"]))
                        dependency = "、".join(item["depends_on"]) or "无"
                        st.caption(f"{item['key']} · v{item['version']} · 依赖：{dependency}")
            return

        st.subheader("专业知识插件", icon=":material/extension:")
        enabled = sum(1 for item in plugins if item["status"] == "已启用")
        total_cards = sum(int(item["card_count"]) for item in plugins)
        total_sources = sum(int(item["source_count"]) for item in plugins)
        metrics = st.columns(4)
        metrics[0].metric("已安装插件", str(len(plugins)))
        metrics[1].metric("正在启用", str(enabled))
        metrics[2].metric("应用知识卡", f"{total_cards:,}")
        metrics[3].metric("来源连接", str(total_sources))
        st.info(
            "Agent 不会一次读取全部知识。主控会根据当前项目、节点和问题，只检索少量高相关知识卡。",
            icon=":material/hub:",
        )
        columns = st.columns(2, gap="large")
        for index, item in enumerate(plugins):
            with columns[index % 2].container(border=True, height="stretch"):
                status_color = "green" if item["status"] == "已启用" else "gray"
                st.badge(item["status"], icon=":material/power_settings_new:", color=status_color)
                st.subheader(item["name"], icon=f":material/{item['icon']}:")
                st.write(item["description"])
                compact = st.columns(3)
                compact[0].metric("知识卡", f"{int(item['card_count']):,}")
                compact[1].metric("来源", str(item["source_count"]))
                compact[2].metric("质量", f"{item['average_quality']}")
                node_titles = "、".join(node["title"] for node in item["nodes"])
                st.caption(f"接入节点：{node_titles}")
                st.caption(f"v{item['version']} · {item['publisher']}")
                if st.button(
                    "进入插件",
                    icon=":material/arrow_forward:",
                    width="stretch",
                    key=f"open_plugin_{item['plugin_key']}",
                ):
                    st.session_state["knowledge_selected_plugin"] = item["plugin_key"]
                    st.rerun()
        with st.expander("插件接入规范", icon=":material/extension:"):
            st.write(
                "每个知识插件由 manifest.json 描述，不执行第三方代码；安装时校验版本、来源、最低容量、"
                "重复知识、空内容、节点覆盖和质量分。新增插件不会改变学习旅程主架构。"
            )
        return

    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("返回插件中心", icon=":material/arrow_back:", key="back_plugin_center"):
            st.session_state.pop("knowledge_selected_plugin", None)
            st.rerun()
        st.caption(f"知识插件 / {plugin['name']}")
    st.title(plugin["name"], icon=f":material/{plugin['icon']}:")
    st.write(plugin["description"])
    enabled_value = plugin["status"] == "已启用"
    current_enabled = st.toggle(
        "允许主控智能体检索此插件",
        value=enabled_value,
        key=f"plugin_enabled_{plugin['plugin_key']}",
    )
    if current_enabled != enabled_value:
        set_knowledge_plugin_status(settings.database_path, plugin["plugin_key"], current_enabled)
        st.toast("插件状态已更新。", icon=":material/check_circle:")
        st.rerun()
    header_metrics = st.columns(4)
    header_metrics[0].metric("知识卡", f"{int(plugin['card_count']):,}")
    header_metrics[1].metric("分类", str(len(plugin["categories"])))
    header_metrics[2].metric("来源", str(plugin["source_count"]))
    header_metrics[3].metric("版本", plugin["version"])
    view = st.segmented_control(
        "插件视图",
        ("知识检索", "分类地图", "来源与边界"),
        default="知识检索",
        key=f"plugin_view_{plugin['plugin_key']}",
        label_visibility="collapsed",
    )

    if view == "知识检索":
        filter_column, result_column = st.columns([0.75, 2.25], gap="large")
        with filter_column:
            st.subheader("检索范围", icon=":material/filter_list:")
            query = st.text_input(
                "关键词",
                type="search",
                placeholder="例如：股东出资、定价、团队退出",
                key=f"plugin_query_{plugin['plugin_key']}",
            )
            category_labels = ["全部分类", *[item["category"] for item in plugin["categories"]]]
            selected_category = st.selectbox(
                "知识分类",
                category_labels,
                key=f"plugin_category_{plugin['plugin_key']}",
            )
            node_labels = list(node_options)
            selected_node = st.selectbox(
                "学习旅程节点",
                node_labels,
                index=0,
                key=f"plugin_node_all_v17_{plugin['plugin_key']}",
            )
            st.caption("默认查看全部知识卡；需要时再按分类、节点或关键词缩小范围。")
        page_size = 12
        total_cards = count_plugin_cards(
            settings.database_path,
            plugin_key=plugin["plugin_key"],
            query=query,
            category=None if selected_category == "全部分类" else selected_category,
            node_key=node_options[selected_node],
            enabled_only=False,
        )
        total_pages = max(1, (total_cards + page_size - 1) // page_size)
        page_key = f"plugin_page_{plugin['plugin_key']}"
        if int(st.session_state.get(page_key, 1)) > total_pages:
            st.session_state[page_key] = 1
        with result_column:
            st.subheader(f"知识卡 · 共{total_cards:,}条", icon=":material/search:")
            page = st.pagination(
                total_pages,
                key=page_key,
                width="stretch",
                persist_state="page",
            )
            cards = search_plugin_cards(
                settings.database_path,
                plugin_key=plugin["plugin_key"],
                query=query,
                category=None if selected_category == "全部分类" else selected_category,
                node_key=node_options[selected_node],
                enabled_only=False,
                limit=page_size,
                offset=(page - 1) * page_size,
            )
            if total_cards:
                start = (page - 1) * page_size + 1
                end = min(page * page_size, total_cards)
                st.caption(f"正在查看第 {start}–{end} 条 · 第 {page}/{total_pages} 页")
            if not cards:
                st.info("当前条件没有结果。清空关键词或选择“全部节点”即可查看完整知识库。")
            for card in cards:
                with st.container(border=True):
                    with st.container(horizontal=True):
                        st.badge(card["category"], color="gray")
                        st.badge(card["scenario"], color="blue")
                        st.badge(card["lens"], color="green")
                    st.subheader(card["title"])
                    st.write(card["summary"])
                    detail = st.expander("项目用法、边界与来源", icon=":material/menu_book:")
                    with detail:
                        st.markdown(f"**怎么用：** {card['application_guidance']}")
                        st.caption(f"边界：{card['caution']}")
                        st.caption(
                            f"来源定位：{card['source_title']} · {card['source_locator']} · 复核于{card['reviewed_at']}"
                        )
                        if card["source_url"]:
                            st.markdown(f"[打开来源]({card['source_url']})")
    elif view == "分类地图":
        st.subheader("分类容量", icon=":material/account_tree:")
        st.dataframe(
            plugin["categories"],
            hide_index=True,
            width="stretch",
            alt=f"{plugin['name']}插件的知识分类与知识卡数量",
            column_config={
                "category": st.column_config.TextColumn("知识分类", pinned=True),
                "card_count": st.column_config.NumberColumn("知识卡", format="%d张"),
            },
        )
        st.subheader("接入学习旅程")
        st.dataframe(
            plugin["nodes"],
            hide_index=True,
            width="stretch",
            alt=f"{plugin['name']}插件接入的学习旅程节点",
            column_config={
                "node_key": None,
                "title": st.column_config.TextColumn("节点"),
                "relevance": st.column_config.ProgressColumn("相关度", min_value=0, max_value=100),
            },
        )
    else:
        st.warning(
            "著作只用于提炼概念框架和通用方法，不保存受版权保护正文；法律、登记和用工内容必须以现行官方来源复核。",
            icon=":material/copyright:",
        )
        for source in plugin["sources"]:
            with st.container(border=True):
                st.badge(source["source_type"], color="gray")
                st.subheader(source["title"])
                st.caption(
                    f"{source['authors']} · {source['publisher']} · {source.get('edition') or '版本未标注'} · "
                    f"复核于{source['checked_at']}"
                )
                st.write(source["copyright_note"])
                if source["url"]:
                    st.markdown(f"[打开来源]({source['url']})")


@st.dialog("归档当前项目", icon=":material/archive:")
def _confirm_archive(settings: Settings, user_id: int) -> None:
    st.write("归档不会删除项目事实、对话、成果或评分。")
    if st.button("确认归档", type="primary", icon=":material/archive:", width="stretch"):
        archive_active_project(settings.database_path, user_id)
        st.rerun()


def render_settings(settings: Settings, user_id: int) -> None:
    st.title("设置与运行状态")
    profile = get_user_profile(settings.database_path, user_id)
    left, right = st.columns(2, gap="large")
    with left:
        st.subheader("学习者信息", icon=":material/person:")
        with st.form("profile_form"):
            name = st.text_input("显示名称", value=profile["name"])
            learner_type = st.text_input("学习者类型", value=profile["learner_type"])
            submitted = st.form_submit_button("保存", type="primary", icon=":material/save:")
        if submitted:
            try:
                update_user_profile(settings.database_path, user_id, name, learner_type)
                st.toast("学习者信息已保存。", icon=":material/check_circle:")
            except ValueError as exc:
                st.error(str(exc))
    with right:
        st.subheader("AI 连接", icon=":material/hub:")
        if settings.llm_enabled:
            st.success(f"已启用 {settings.llm_provider} + 专业数据底座", icon=":material/cloud_done:")
        elif settings.ai_required:
            st.error("参赛模式要求真实 AI 服务；当前配置不完整，对话已暂停。")
        else:
            st.warning("开发测试模式未连接模型服务。")
        st.text_input("服务", value=settings.llm_provider, disabled=True)
        st.text_input("Provider 插件", value=settings.llm_plugin_key, disabled=True)
        st.text_input("模型", value=settings.llm_model, disabled=True)
        st.text_input("API 地址", value=settings.llm_base_url, disabled=True)
        st.caption("密钥只从环境变量或本机 secrets.toml 读取，不会保存到源码、SQLite 或回滚包。")
        if settings.llm_enabled and st.button(
            "测试模型连接",
            icon=":material/network_check:",
            key="test_llm_connection",
        ):
            with st.spinner("正在发送最小测试请求……"):
                connected, detail = test_llm_connection(settings)
            if connected:
                st.success(detail, icon=":material/check_circle:")
            else:
                st.error(f"连接失败：{detail}")
    issues = validate_professional_knowledge_base(settings.database_path)
    plugin_issues = validate_knowledge_plugins(settings.database_path)
    plugins = list_knowledge_plugins(settings.database_path)
    sources = list_professional_sources(settings.database_path)
    st.subheader("数据底座状态", icon=":material/database:")
    columns = st.columns(4)
    columns[0].metric("专业来源", str(len(sources)))
    columns[1].metric("知识插件", str(len(plugins)))
    columns[2].metric("插件知识卡", f"{sum(int(item['card_count']) for item in plugins):,}")
    columns[3].metric("完整性问题", str(len(issues) + len(plugin_issues)))
    all_issues = [*issues, *plugin_issues]
    if all_issues:
        for issue in all_issues:
            st.error(issue)
    else:
        st.success(
            "节点、插件、来源、知识卡、工具、任务和评价规则关联完整。",
            icon=":material/verified:",
        )
    st.caption(f"运行数据库：{settings.database_path.name}")
    project = get_active_project(settings.database_path, user_id)
    if project:
        st.subheader("项目管理", icon=":material/folder_managed:")
        st.write(f"当前项目：{project['name']}")
        if st.button("归档并建立新项目", icon=":material/archive:"):
            _confirm_archive(settings, user_id)
    projects = list_user_projects(settings.database_path, user_id)
    if projects:
        with st.expander("历史项目"):
            st.dataframe(projects, hide_index=True, width="stretch")
