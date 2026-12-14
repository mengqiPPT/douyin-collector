"""学习旅程主控智能体与功能 Agent 协作。"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.config import Settings
from src.db import connect, fetch_all
from src.llm import ai_service_unavailable, request_chat_completion_group, require_ai_services
from src.knowledge_plugins import retrieve_plugin_cards_for_agent
from src.node_specs import get_node_spec
from src.plugin_runtime import AgentContribution, list_agent_plugins
from src.professional_kb import get_professional_node


AGENTS = {
    plugin.manifest.key.removeprefix("agent."): {
        "plugin_key": plugin.manifest.key,
        "name": plugin.manifest.name,
        "responsibility": plugin.contribution.responsibility,
        "version": plugin.manifest.version,
        "capabilities": plugin.manifest.capabilities,
    }
    for plugin in list_agent_plugins()
    if isinstance(plugin.contribution, AgentContribution)
}


def _conversation_id(
    database_path: str | Path,
    project_id: int,
    node_instance_id: int | None,
    node_title: str,
) -> int:
    with closing(connect(database_path)) as connection:
        if node_instance_id is None:
            row = connection.execute(
                """
                SELECT id FROM conversation
                WHERE project_id = ? AND node_instance_id IS NULL AND status = '进行中'
                ORDER BY id DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
        else:
            row = connection.execute(
                """
                SELECT id FROM conversation
                WHERE project_id = ? AND node_instance_id = ? AND status = '进行中'
                ORDER BY id DESC LIMIT 1
                """,
                (project_id, node_instance_id),
            ).fetchone()
        if row:
            return int(row["id"])
        cursor = connection.execute(
            """
            INSERT INTO conversation(project_id, node_instance_id, title)
            VALUES (?, ?, ?)
            """,
            (project_id, node_instance_id, f"项目教练 · {node_title}"),
        )
        connection.commit()
        return int(cursor.lastrowid)


def list_conversation_messages(
    database_path: str | Path,
    project_id: int,
    node_instance_id: int | None,
    *,
    limit: int = 50,
) -> list[dict[str, Any]]:
    with closing(connect(database_path)) as connection:
        if node_instance_id is None:
            conversation = connection.execute(
                """
                SELECT id FROM conversation
                WHERE project_id = ? AND node_instance_id IS NULL AND status = '进行中'
                ORDER BY id DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
        else:
            conversation = connection.execute(
                """
                SELECT id FROM conversation
                WHERE project_id = ? AND node_instance_id = ? AND status = '进行中'
                ORDER BY id DESC LIMIT 1
                """,
                (project_id, node_instance_id),
            ).fetchone()
        if conversation is None:
            return []
        rows = fetch_all(
            connection,
            """
            SELECT * FROM (
                SELECT * FROM chat_message
                WHERE conversation_id = ?
                ORDER BY id DESC LIMIT ?
            ) ORDER BY id
            """,
            (conversation["id"], limit),
        )
    for row in rows:
        row["sources"] = json.loads(row.pop("sources_json"))
        row["actions"] = json.loads(row.pop("actions_json"))
    return rows


def _add_message(
    connection: Any,
    conversation_id: int,
    role: str,
    content: str,
    *,
    run_id: int | None = None,
    sources: list[dict[str, str]] | None = None,
    actions: list[dict[str, str]] | None = None,
) -> int:
    cursor = connection.execute(
        """
        INSERT INTO chat_message(
            conversation_id, run_id, role, content, sources_json, actions_json
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            run_id,
            role,
            content,
            json.dumps(sources or [], ensure_ascii=False),
            json.dumps(actions or [], ensure_ascii=False),
        ),
    )
    connection.execute(
        "UPDATE conversation SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        (conversation_id,),
    )
    return int(cursor.lastrowid)


def _start_run(
    database_path: str | Path,
    project_id: int,
    node_instance_id: int | None,
    trigger_type: str,
    mode: str,
) -> int:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            """
            INSERT INTO agent_run(
                project_id, node_instance_id, trigger_type, execution_mode
            ) VALUES (?, ?, ?, ?)
            """,
            (project_id, node_instance_id, trigger_type, mode),
        )
        connection.commit()
        return int(cursor.lastrowid)


def _record_step(
    database_path: str | Path,
    run_id: int,
    sequence: int,
    agent_key: str,
    input_summary: str,
    output_summary: str,
    *,
    status: str = "已完成",
) -> None:
    agent = AGENTS[agent_key]
    with closing(connect(database_path)) as connection:
        connection.execute(
            """
            INSERT INTO agent_step(
                run_id, agent_key, agent_name, sequence, status,
                input_summary, output_summary, completed_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            """,
            (
                run_id,
                agent_key,
                agent["name"],
                sequence,
                status,
                input_summary,
                output_summary,
            ),
        )
        connection.commit()


def _finish_run(
    database_path: str | Path,
    run_id: int,
    summary: str,
    *,
    status: str = "已完成",
) -> None:
    with closing(connect(database_path)) as connection:
        connection.execute(
            """
            UPDATE agent_run
            SET status = ?, summary = ?, completed_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (status, summary, run_id),
        )
        connection.commit()


def record_workspace_collection_run(
    database_path: str | Path,
    project: dict[str, Any],
    message: str,
    *,
    updated_keys: list[str],
    remaining_count: int,
    model_label: str,
) -> int:
    """把后台事实整理也记入多智能体协作记录，而不只记录问答。"""
    node = project.get("current_node") or {}
    node_instance_id = int(node["id"]) if node.get("id") else None
    run_id = _start_run(
        database_path,
        int(project["id"]),
        node_instance_id,
        "项目事实后台整理",
        f"{model_label or '规则校验'} + 学习旅程内核",
    )
    _record_step(
        database_path,
        run_id,
        1,
        "journey_orchestrator",
        "识别本轮是项目事实还是专业求助",
        "本轮属于项目事实更新，已交给项目理解 Agent；没有把它当成普通问答丢弃。",
    )
    saved = "、".join(updated_keys) if updated_keys else "无新增确定字段"
    _record_step(
        database_path,
        run_id,
        2,
        "project_understanding",
        str(message).strip()[:300],
        f"已校验并更新：{saved}；仍有{remaining_count}项可在后续对话中自然补充。",
    )
    if updated_keys:
        _record_step(
            database_path,
            run_id,
            3,
            "evidence_evaluation",
            "检查是否为学生明确表达的可追溯事实",
            "已写入当前节点成果草稿；未明确表达的内容没有补造。",
        )
    _finish_run(database_path, run_id, "本轮项目事实已同步到成果草稿与学习旅程。")
    return run_id


def record_project_creation_run(
    database_path: str | Path,
    project: dict[str, Any],
    *,
    track_label: str,
    confirmed_fact_count: int,
) -> int:
    """记录项目从自然语言建档到首个学习节点的真实协作过程。"""
    node = project.get("current_node") or {}
    node_instance_id = int(node["id"]) if node.get("id") else None
    run_id = _start_run(
        database_path,
        int(project["id"]),
        node_instance_id,
        "项目建档与路径启动",
        "主控智能体 + 项目理解 Agent + 学习旅程内核",
    )
    _record_step(
        database_path,
        run_id,
        1,
        "project_understanding",
        "从自然语言中提取项目名称、对象、问题和触发条件",
        f"已确认{confirmed_fact_count}项启动事实，项目“{project['name']}”已经写入正式项目库。",
    )
    _record_step(
        database_path,
        run_id,
        2,
        "journey_orchestrator",
        f"根据项目事实判断学习路线：{track_label}",
        f"已启动首个节点“{node.get('title', '待确认')}”，后续对话将持续回写学习旅程。",
    )
    _record_step(
        database_path,
        run_id,
        3,
        "task_coach",
        "生成首节点的当前任务与证据要求",
        "项目已经可在项目对话、学习旅程、成果档案和协作记录中追踪。",
    )
    _finish_run(database_path, run_id, "项目已建立并进入首个专业学习节点。")
    return run_id


def _project_context(project: dict[str, Any]) -> str:
    node = project.get("current_node") or {}
    facts = "；".join(
        f"{item['label']}：{item['value']}" for item in node.get("facts", [])
    )
    workspace = node.get("workspace") or {}
    workspace_data = workspace.get("form_data", {})
    filled = "；".join(
        f"{key}：{value}" for key, value in workspace_data.items() if str(value).strip()
    )
    return (
        f"项目名称：{project['name']}\n"
        f"项目描述：{project['description']}\n"
        f"所在地：{project['location']}\n"
        f"核心成员：{project['member_count']}人\n"
        f"当前节点：{node.get('title', '未确定')}\n"
        f"已有项目事实：{facts or '暂无'}\n"
        f"当前工作区草稿：{filled or '暂无'}"
    )


def _source_list(
    package: dict[str, Any] | None,
    plugin_cards: list[dict[str, Any]] | None = None,
) -> list[dict[str, str]]:
    seen: set[str] = set()
    sources: list[dict[str, str]] = []
    for knowledge in (package or {}).get("knowledge", []):
        url = str(knowledge.get("source_url", ""))
        key = f"{knowledge.get('source_title', '')}|{url}"
        if key in seen:
            continue
        seen.add(key)
        sources.append(
            {
                "title": str(knowledge.get("source_title", knowledge.get("title", "来源"))),
                "url": url,
                "checked_at": str(knowledge.get("source_checked_at", "")),
            }
        )
    for card in plugin_cards or []:
        url = str(card.get("source_url", ""))
        key = f"{card.get('source_title', '')}|{url}"
        if key in seen:
            continue
        seen.add(key)
        sources.append(
            {
                "title": f"{card.get('plugin_name', '知识插件')} · {card.get('source_title', '来源')}",
                "url": url,
                "checked_at": str(card.get("source_checked_at", "")),
            }
        )
    return sources[:8]


def _knowledge_node_for_question(question: str, current_node_key: str) -> str:
    """按问题触发专业知识域，允许在团队节点咨询公司、市场等跨节点问题。"""
    text = str(question)
    routes = (
        (
            "company_registration_preparation",
            ("公司", "注册", "营业执照", "经营范围", "股东", "出资", "法人", "开票", "发票", "税务", "正式合同"),
        ),
        (
            "team_governance",
            ("团队", "成员", "分工", "决策权", "退出", "交接", "成果归属", "贡献"),
        ),
        (
            "market_validation",
            ("市场", "用户访谈", "顾客", "需求验证", "竞品", "样本", "实验阈值"),
        ),
        (
            "business_model_validation",
            ("商业模式", "收入", "成本", "渠道", "定价", "价值主张", "盈利"),
        ),
    )
    for node_key, keywords in routes:
        if any(keyword in text for keyword in keywords):
            return node_key
    return current_node_key


def _offline_reply(
    project: dict[str, Any],
    prompt: str,
    package: dict[str, Any] | None,
    plugin_cards: list[dict[str, Any]] | None = None,
) -> str:
    node = project.get("current_node") or {}
    node_key = str(node.get("node_key", ""))
    question = prompt.strip()
    if node_key == "company_registration_preparation":
        if "经营范围" in question:
            answer = (
                "先不要直接复制别人的经营范围。先用普通话列出实际业务：卖什么或提供什么服务、通过什么渠道、是否涉及许可；"
                "再到所在地经营主体登记官方入口匹配规范表述，把许可项目单独标出。"
            )
            next_step = "在工作区第4项写出三条真实业务，再记录一次官方查询结果。"
        elif any(word in question for word in ("股东", "出资", "股权")):
            answer = (
                "先分开讨论贡献、决策权和出资，不要只按人数平均。每名成员至少写明认缴金额、出资方式、期限、资金来源、"
                "预计投入时间和无法履行时的处理，再让全部成员确认。"
            )
            next_step = "让每名拟任股东独立填写金额、期限和实际履行能力，再汇总到第5项。"
        elif any(word in question for word in ("材料", "缺", "注册")):
            answer = (
                "当前需要先确定登记地区和主体类型，然后按名称、经营范围、股东出资、住所、治理人员、申请材料七组核验。"
                "不同地区在线流程可能不同，最终以所在地登记机关入口为准。"
            )
            next_step = "先完成工作区第1、2、7项；核验后再填写材料清单，避免使用过期模板。"
        else:
            answer = "设立准备不是一次性填完表格，而是把需要决定、需要官方核验、需要成员确认的事项分开处理。"
            next_step = "先确认拟登记地区和主体类型；如果不知道主体类型，直接描述收费、开票、用工和责任需求。"
    elif node_key == "team_governance":
        if "退出" in question:
            answer = "退出条款至少覆盖提前通知、账号和资料交接、未完成任务、成果使用、费用结算和争议处理。"
            next_step = "在第5项写出一个成员下周退出时，团队实际要完成的交接步骤。"
        elif any(word in question for word in ("分工", "职责")):
            answer = "先按成果分工，不按职位名称分工。每项职责都要对应负责人、交付物、截止时间和需要协作的人。"
            next_step = "列出未来两周最重要的三项交付物，再为每项确定唯一负责人。"
        else:
            answer = "团队章程的价值是把成员预期差异提前暴露，而不是写漂亮口号。每名成员应先独立填写，再共同确认。"
            next_step = "先让每名核心成员分别写投入时间、主要职责和退出预期。"
    elif node_key == "market_validation":
        if "阈值" in question:
            answer = "阈值必须在行动前确定，并与真实行为有关。比起“大家觉得不错”，更应使用留下联系方式、试用、支付或转介绍数量。"
            next_step = "写清接触多少人、至少多少人完成什么行为，低于多少就修改假设。"
        elif any(word in question for word in ("证据", "访谈")):
            answer = "有效证据应能追溯到真实对象和原始行为，包括匿名原话、观察记录、试用过程、订单或交易数据。总结不能替代原始记录。"
            next_step = "先保存三条匿名原话或一次真实行为记录，再写结论。"
        else:
            answer = "一次只验证一个风险最高的假设。先确定目标顾客和判断阈值，再选择访谈、观察、试用或交易实验。"
            next_step = "把“用户会喜欢”改写成一个能够在一周内被证伪的具体假设。"
    elif node_key == "business_model_validation":
        if "收入" in question:
            answer = "收入模式要回答谁付费、为什么付费、按什么计价、何时付费，并用真实报价、预售或交易意愿验证。"
            next_step = "选择一种收费方式，找三名目标顾客进行报价或预售测试。"
        else:
            answer = "商业模式画布不是九个想法的集合。先完成目标顾客、价值主张、收入、成本和证据，再补渠道与关键资源。"
            next_step = "标出当前最没有证据的一项，并把它变成下一轮实验。"
    else:
        answer = "我会依据当前项目事实比较团队运行与设立经营主体，不要求你先掌握专业术语。"
        next_step = "描述项目是否收费、签约、开票、接受投资以及已经发生的真实交易。"

    evidence = "本轮需要保留：填写内容、成员确认或官方查询记录。"
    boundary = "涉及登记、税务和法律结论时，以所在地官方入口或专业人员的最终意见为准。"
    if package and package.get("tasks"):
        evidence = "本轮需要保留：" + "、".join(package["tasks"][0]["evidence_requirements"][:4]) + "。"
    plugin_hint = ""
    if plugin_cards:
        card = plugin_cards[0]
        plugin_hint = (
            f"\n\n**知识插件提示（{card['plugin_name']}）：** {card['summary']} "
            f"{card['application_guidance']}"
        )
    return f"{answer}\n\n**现在只做这一步：** {next_step}\n\n**证据要求：** {evidence}{plugin_hint}\n\n{boundary}"


def _system_prompt(
    project: dict[str, Any],
    package: dict[str, Any] | None,
    plugin_cards: list[dict[str, Any]] | None = None,
) -> str:
    knowledge = []
    task = ""
    if package:
        knowledge = [
            {
                "title": item["title"],
                "summary": item["summary"],
                "application": item["application_guidance"],
                "caution": item["caution"],
                "source": item["source_title"],
            }
            for item in package.get("knowledge", [])
        ]
        if package.get("tasks"):
            task = json.dumps(package["tasks"][0], ensure_ascii=False)
    plugin_knowledge = [
        {
            "plugin": item["plugin_name"],
            "title": item["title"],
            "summary": item["summary"],
            "application": item["application_guidance"],
            "caution": item["caution"],
            "source": item["source_title"],
            "locator": item["source_locator"],
        }
        for item in plugin_cards or []
    ]
    return f"""你是“创学智伴”的项目教练 Agent，服务于真实创业项目学习旅程，不是开放式闲聊机器人。

你的职责：只围绕当前项目和当前专业节点，帮助非专业学生理解问题、完成任务、形成可保存证据。不得虚构项目事实，不得代替登记机关、律师、税务人员或教师作最终结论。

回答要求：
1. 必须先回答，再补充条件；禁止用连续反问代替答案。信息不全时也要给出分层建议，并明确哪些是暂定判断。
2. 使用固定结构：“直接结论”“判断条件”“现在怎么做”“需要保存的证据”。行动步骤控制在3至5步。
3. 使用普通话解释专业词，答案必须具体到当前项目，而不是只说原则。
4. 只有一个缺失事实会实质改变结论时，才可在结尾列出“如需进一步判断，请补充：……”，不得连续追问。
5. 涉及时效性法律、登记或税务内容，明确官方核验边界。
6. 不展示内部思维链，不声称调用了没有调用的工具，总长度控制在900字以内。

当前项目：
{_project_context(project)}

当前专业任务：
{task or '尚未形成任务'}

已复核知识摘要：
{json.dumps(knowledge, ensure_ascii=False)}

本次从已启用知识插件检索到的应用知识卡（只使用相关卡，不把整个库当成提示词）：
{json.dumps(plugin_knowledge, ensure_ascii=False)}
"""


def run_project_coach(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    prompt: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
    knowledge_plugin_keys: list[str] | None = None,
) -> dict[str, Any]:
    """主控 Agent 调度项目理解、知识检索和任务教练，保存全过程。"""
    question = str(prompt).strip()
    if not question:
        raise ValueError("请输入你现在卡住的问题。")
    selected_models = require_ai_services(settings, model_settings)
    node = project.get("current_node") or {}
    node_instance_id = int(node["id"]) if node.get("id") else None
    node_key = str(node.get("node_key", ""))
    node_title = str(node.get("title", "项目整体问题"))
    knowledge_node_key = _knowledge_node_for_question(question, node_key)
    package = (
        get_professional_node(settings.database_path, knowledge_node_key)
        if knowledge_node_key
        else None
    )
    knowledge_enabled = knowledge_plugin_keys != []
    prompt_package = package
    if package is not None and not knowledge_enabled:
        prompt_package = {**package, "knowledge": []}
    plugin_cards = (
        retrieve_plugin_cards_for_agent(
            settings.database_path,
            question,
            knowledge_node_key,
            limit=8,
            plugin_keys=knowledge_plugin_keys,
        )
        if node_key
        else []
    )
    conversation_id = _conversation_id(
        settings.database_path,
        int(project["id"]),
        node_instance_id,
        node_title,
    )
    model_label = " + ".join(item.llm_provider for item in selected_models)
    mode = f"{model_label} + 专业数据底座" if selected_models else "离线专业模式"
    run_id = _start_run(
        settings.database_path,
        int(project["id"]),
        node_instance_id,
        "项目教练对话",
        mode,
    )
    with closing(connect(settings.database_path)) as connection:
        _add_message(connection, conversation_id, "user", question, run_id=run_id)
        connection.commit()

    _record_step(
        settings.database_path,
        run_id,
        1,
        "journey_orchestrator",
        "学生在当前节点提出问题",
        f"路由到{AGENTS['project_understanding']['name']}、{AGENTS['professional_knowledge']['name']}和{AGENTS['task_coach']['name']}。",
    )
    _record_step(
        settings.database_path,
        run_id,
        2,
        "project_understanding",
        question,
        f"已读取项目“{project['name']}”、{project['member_count']}名成员、所在地{project['location']}和当前节点“{node_title}”。",
    )
    knowledge_count = len(prompt_package.get("knowledge", [])) if prompt_package else 0
    plugin_names = sorted({item["plugin_name"] for item in plugin_cards})
    _record_step(
        settings.database_path,
        run_id,
        3,
        "professional_knowledge",
        f"围绕问题触发“{knowledge_node_key or node_title}”专业数据底座",
        (
            f"节点内置知识{knowledge_count}条；从{'、'.join(plugin_names) or '已启用插件'}"
            f"检索到{len(plugin_cards)}张相关知识卡，共{len(_source_list(package, plugin_cards))}个可追溯来源。"
        ),
    )

    messages = list_conversation_messages(
        settings.database_path,
        int(project["id"]),
        node_instance_id,
        limit=10,
    )
    api_messages = [
        {"role": "system", "content": _system_prompt(project, prompt_package, plugin_cards)}
    ]
    api_messages.extend(
        {"role": item["role"], "content": item["content"]}
        for item in messages
        if item["role"] in {"user", "assistant"}
    )
    if context:
        for item in reversed(api_messages):
            if item["role"] == "user":
                item["content"] += f"\n\n本轮附件或语音补充信息：\n{context}"
                break
    response, api_error, used_models = request_chat_completion_group(
        settings,
        api_messages,
        requested=selected_models,
    )
    if response is None:
        if settings.ai_required:
            _record_step(
                settings.database_path,
                run_id,
                4,
                "task_coach",
                "请求真实模型生成当前节点指导",
                f"模型服务调用失败：{api_error or '没有返回有效结果'}。未生成替代回答。",
                status="失败",
            )
            _finish_run(
                settings.database_path,
                run_id,
                "AI 服务调用失败，本轮未生成回答。",
                status="失败",
            )
            raise ai_service_unavailable(api_error)
        response = _offline_reply(project, question, prompt_package, plugin_cards)
        actual_mode = "离线专业模式"
        step_output = "已依据节点任务、专业知识与规则生成可执行指导。"
        if api_error and settings.llm_enabled:
            step_output += f" API 已安全降级：{api_error}。"
    else:
        used_label = " + ".join(used_models) or model_label
        actual_mode = f"{used_label} + 专业数据底座"
        step_output = f"已使用 {used_label} 生成项目内指导，并保留专业来源。"
    _record_step(
        settings.database_path,
        run_id,
        4,
        "task_coach",
        "把回答约束为当前节点的一个可执行动作",
        step_output,
    )

    if any(word in question for word in ("检查", "评分", "扣分", "证据", "提交")):
        _record_step(
            settings.database_path,
            run_id,
            5,
            "evidence_evaluation",
            "学生询问成果或评价",
            "已提醒使用当前任务的证据要求与可修复扣分规则；正式分数只在提交成果后生成。",
        )
    if any(word in question for word in ("修改", "相比", "提升", "恢复", "进步")):
        _record_step(
            settings.database_path,
            run_id,
            6,
            "growth_verification",
            "学生询问修订或成长变化",
            "修订后将比较相邻版本的扣分项、证据和节点状态。",
        )

    sources = _source_list(prompt_package, plugin_cards)
    actions = [
        {"key": "open_workspace", "label": "回到当前任务"},
        {"key": "view_sources", "label": "查看专业依据"},
        {"key": "save_note", "label": "保存为学习笔记"},
    ]
    with closing(connect(settings.database_path)) as connection:
        message_id = _add_message(
            connection,
            conversation_id,
            "assistant",
            response,
            run_id=run_id,
            sources=sources,
            actions=actions,
        )
        connection.execute(
            "UPDATE agent_run SET execution_mode = ? WHERE id = ?",
            (actual_mode, run_id),
        )
        connection.commit()
    _finish_run(settings.database_path, run_id, "项目教练已形成当前节点的可执行指导。")
    return {
        "run_id": run_id,
        "message_id": message_id,
        "content": response,
        "sources": sources,
        "actions": actions,
        "mode": actual_mode,
    }


def save_message_as_artifact(
    database_path: str | Path,
    project_id: int,
    node_instance_id: int | None,
    message_id: int,
    title: str,
) -> int:
    """把教练回答保存成项目学习笔记，进入成果档案。"""
    with closing(connect(database_path)) as connection:
        message = connection.execute(
            "SELECT content FROM chat_message WHERE id = ? AND role = 'assistant'",
            (message_id,),
        ).fetchone()
        if message is None:
            raise ValueError("没有找到可以保存的项目教练回答。")
        revision = int(
            connection.execute(
                "SELECT COALESCE(MAX(revision), 0) + 1 AS value FROM project_artifact WHERE project_id = ? AND artifact_type = '项目教练笔记'",
                (project_id,),
            ).fetchone()["value"]
        )
        cursor = connection.execute(
            """
            INSERT INTO project_artifact(
                project_id, node_instance_id, source_message_id, artifact_type,
                title, content_json, status, revision
            ) VALUES (?, ?, ?, '项目教练笔记', ?, ?, '草稿', ?)
            """,
            (
                project_id,
                node_instance_id,
                message_id,
                str(title).strip() or "项目教练建议",
                json.dumps({"content": message["content"]}, ensure_ascii=False),
                revision,
            ),
        )
        connection.commit()
        return int(cursor.lastrowid)


def list_agent_runs(
    database_path: str | Path,
    project_id: int,
    *,
    limit: int = 20,
) -> list[dict[str, Any]]:
    with closing(connect(database_path)) as connection:
        runs = fetch_all(
            connection,
            """
            SELECT ar.*, jnt.title AS node_title
            FROM agent_run ar
            LEFT JOIN project_node_instance pni ON pni.id = ar.node_instance_id
            LEFT JOIN journey_node_template jnt ON jnt.node_key = pni.node_key
            WHERE ar.project_id = ?
            ORDER BY ar.id DESC LIMIT ?
            """,
            (project_id, limit),
        )
        for run in runs:
            run["steps"] = fetch_all(
                connection,
                """
                SELECT agent_key, agent_name, sequence, status,
                       input_summary, output_summary, started_at, completed_at
                FROM agent_step WHERE run_id = ? ORDER BY sequence
                """,
                (run["id"],),
            )
    return runs


def agent_registry() -> list[dict[str, str]]:
    return [
        {
            "key": key,
            "plugin_key": value["plugin_key"],
            "name": value["name"],
            "responsibility": value["responsibility"],
            "version": value["version"],
        }
        for key, value in AGENTS.items()
    ]
