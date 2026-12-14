"""对话式项目建档：自然语言输入、结构化事实收集与首节点启动。"""

from __future__ import annotations

import json
import re
from contextlib import closing
from pathlib import Path
from typing import Any

from src.config import Settings
from src.conversation_intent import is_help_request, knowledge_node_for_question
from src.db import connect, fetch_all
from src.knowledge_plugins import retrieve_plugin_cards_for_agent
from src.llm import (
    ai_service_unavailable,
    request_chat_completion_group,
    request_json_completion_group,
    require_ai_services,
)
from src.project_workflow import create_project, get_active_project


INTAKE_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "key": "name",
        "label": "项目名称",
        "question": "先给这个项目起一个暂定名称吧，怎么叫都可以，后面还能改。",
    },
    {
        "key": "description",
        "label": "项目要做什么",
        "question": "请像跟同学介绍一样，说说这个项目准备帮助谁、解决什么问题。",
    },
    {
        "key": "member_count",
        "label": "核心成员",
        "question": "现在真正会持续参与这个项目的核心成员有几名？只算会承担任务的人。",
    },
    {
        "key": "location",
        "label": "开展城市",
        "question": "如果准备注册经营主体，主要打算在哪个城市办理？",
    },
)

FIELD_MAP = {item["key"]: item for item in INTAKE_FIELDS}
PROJECT_TRACK_KEY = "project_track"
TRACK_DEFINITIONS: dict[str, dict[str, Any]] = {
    "project": {
        "label": "项目验证",
        "summary": "先确认真实需求和解决方案，不提前讨论公司或团队制度。",
        "required": (),
        "initial_node_key": "market_validation",
        "icon": "experiment",
    },
    "team": {
        "label": "团队协作",
        "summary": "先讲清成员分工、决策、成果归属和退出方式。",
        "required": ("member_count",),
        "initial_node_key": "team_governance",
        "icon": "groups",
    },
    "company": {
        "label": "公司设立",
        "summary": "直接进入主体类型、登记材料、股东出资和经营边界。",
        "required": ("location",),
        "initial_node_key": "company_registration_preparation",
        "icon": "corporate_fare",
    },
}
CORE_KEYS = ("name", "description")
WELCOME = (
    "你好，我会陪你把真实项目一步步说清楚。先不用填表，也不用一次把所有情况讲完。"
    "请用自己的话说：你准备做什么？如果已经确定要组团队或注册公司，也顺便告诉我。"
)


def _chinese_number(value: str) -> int | None:
    text = value.strip()
    if text.isdigit():
        return int(text)
    digits = {"零": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5,
              "六": 6, "七": 7, "八": 8, "九": 9}
    if text == "十":
        return 10
    if "十" in text:
        left, _, right = text.partition("十")
        tens = digits.get(left, 1) if left else 1
        ones = digits.get(right, 0) if right else 0
        return tens * 10 + ones
    return digits.get(text)


def _clean_short_answer(text: str) -> str:
    cleaned = re.sub(r"^(?:是|就是|目前是|现在是|我们是|大概是)[:：，,\s]*", "", text.strip())
    return cleaned.rstrip("。！!？?").strip()


def _normalize_value(key: str, value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if key == "member_count":
        number = _chinese_number(text)
        if number is None:
            match = re.search(r"(\d+|[一二三四五六七八九十两]+)", text)
            number = _chinese_number(match.group(1)) if match else None
        return str(number) if number is not None and 1 <= number <= 99 else None
    cleaned = _clean_short_answer(text)
    if key == "name":
        return cleaned[:80]
    if key == "location":
        cleaned = re.sub(r"^(?:在|位于|主要在)", "", cleaned)
        return cleaned[:80]
    return cleaned[:1000]


def _detect_track(text: str) -> str | None:
    compact = re.sub(r"\s+", "", text)
    company_text = re.sub(
        r"(?:暂时|目前|现在)?(?:不|没)(?:打算|准备|需要|考虑)?(?:注册|成立|开办|开)?(?:一家)?公司",
        "",
        compact,
    )
    company_text = re.sub(
        r"(?:暂不|不|没有|尚未|还没)(?:需要|准备|考虑)?(?:正式)?(?:合同|开票|发票|融资|投资)",
        "",
        company_text,
    )
    company_patterns = (
        r"注册(?:一家)?公司", r"成立(?:一家)?公司", r"开(?:一家)?公司",
        r"(?:办|申请|办理)营业执照", r"经营主体", r"个体工商户",
        r"股东", r"法人", r"需要开票", r"准备开票", r"已经开票",
        r"准备融资", r"接受投资", r"签(?:正式)?合同", r"需要(?:正式)?合同",
    )
    company_triggered = any(re.search(pattern, company_text) for pattern in company_patterns)
    if company_triggered:
        return "company"
    if any(word in compact for word in (
        "一个人做", "自己做", "个人项目", "暂时没有团队", "普通项目",
        "只是项目", "先做项目验证",
    )):
        return "project"
    if any(word in compact for word in (
        "团队", "成员", "合伙", "搭档", "一起做", "共同创业", "共同完成",
        "同学一起", "朋友一起", "分工",
    )):
        return "team"
    return None


def _deterministic_extract(message: str, current_key: str | None) -> dict[str, str]:
    text = message.strip()
    found: dict[str, str] = {}
    patterns = {
        "name": r"项目(?:叫做|叫|名为|名称是)\s*[“\"']?([^，。,；;\n]{2,40})",
        "description": r"(?:准备|想要|想|计划|打算)(?:做|开展|提供|开发|建立)?\s*(.+?)(?=，(?:主要在|位于|有|共|目前)|。|$)",
        "location": r"(?:主要在|位于|在)\s*([\u4e00-\u9fa5]{2,12}?)(?=开展|进行|办理|注册|，|。|$)",
        "member_count": r"(?:有|共|目前有)?\s*(\d+|[一二三四五六七八九十两]+)\s*(?:名|个)?(?:核心)?成员",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, text)
        if match:
            value = _normalize_value(key, match.group(1))
            if value is not None:
                found[key] = value

    track = _detect_track(text)
    if track:
        found[PROJECT_TRACK_KEY] = track

    if "name" not in found:
        idea_match = re.search(
            r"(?:想|准备|计划|打算)(?:先)?(?:做|开展|发起|开发|建立|运营)(?:一个|个)?\s*([^，。,；;\n]{2,36})",
            text,
        )
        if idea_match:
            candidate = idea_match.group(1).strip()
            if len(candidate) <= 36:
                found["name"] = candidate[:80]

    if current_key and current_key not in found:
        use_as_direct_answer = current_key != "name" or (
            len(text) <= 30
            and not any(word in text for word in ("想做", "准备", "计划", "打算", "团队", "公司", "项目是"))
        )
        if use_as_direct_answer:
            value = _normalize_value(current_key, text)
            if value is not None:
                found[current_key] = value
    return found


def intake_required_keys(data: dict[str, str]) -> tuple[str, ...]:
    track = str(data.get(PROJECT_TRACK_KEY, "project"))
    definition = TRACK_DEFINITIONS.get(track, TRACK_DEFINITIONS["project"])
    return (*CORE_KEYS, *definition["required"])


def visible_intake_fields(data: dict[str, str]) -> list[dict[str, Any]]:
    required = set(intake_required_keys(data))
    return [field for field in INTAKE_FIELDS if field["key"] in required]


def _missing_keys(data: dict[str, str]) -> list[str]:
    return [key for key in intake_required_keys(data) if not str(data.get(key, "")).strip()]


def _insert_message(connection: Any, interview_id: int, role: str, content: str, mode: str) -> None:
    connection.execute(
        "INSERT INTO guided_interview_message(interview_id, role, content, mode) VALUES (?, ?, ?, ?)",
        (interview_id, role, content.strip(), mode),
    )


def get_or_create_intake(database_path: str | Path, user_id: int) -> dict[str, Any]:
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT * FROM guided_interview
            WHERE user_id = ? AND interview_type = 'project_intake'
              AND status IN ('进行中', '待确认')
            ORDER BY id DESC LIMIT 1
            """,
            (user_id,),
        ).fetchone()
        if row is None:
            cursor = connection.execute(
                "INSERT INTO guided_interview(user_id, interview_type) VALUES (?, 'project_intake')",
                (user_id,),
            )
            interview_id = int(cursor.lastrowid)
            _insert_message(connection, interview_id, "assistant", WELCOME, "系统引导")
            connection.commit()
        else:
            interview_id = int(row["id"])
    return get_intake(database_path, user_id, interview_id)


def get_intake(database_path: str | Path, user_id: int, interview_id: int) -> dict[str, Any]:
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM guided_interview WHERE id = ? AND user_id = ?",
            (interview_id, user_id),
        ).fetchone()
        if row is None:
            raise ValueError("没有找到当前项目访谈。")
        result = dict(row)
        result["data"] = json.loads(result.pop("data_json"))
        result["messages"] = fetch_all(
            connection,
            "SELECT role, content, mode, created_at FROM guided_interview_message WHERE interview_id = ? ORDER BY id",
            (interview_id,),
        )
    result["missing_keys"] = _missing_keys(result["data"])
    required_keys = intake_required_keys(result["data"])
    result["completed_count"] = len(required_keys) - len(result["missing_keys"])
    result["total_count"] = len(required_keys)
    return result


def _ai_extract(
    settings: Settings,
    data: dict[str, str],
    message: str,
    next_key: str | None,
    model_settings: list[Settings] | None = None,
) -> tuple[dict[str, str], str, str]:
    selected = require_ai_services(settings, model_settings)
    if not selected:
        return {}, "", "规则引导"
    allowed = {item["key"]: item.get("options", "自由文本") for item in INTAKE_FIELDS}
    allowed[PROJECT_TRACK_KEY] = tuple(TRACK_DEFINITIONS)
    system = f"""你是创学智伴的项目访谈 Agent。把非专业学生的话提取为项目事实，不得猜测或补造。
只返回 JSON 对象：{{"facts": {{...}}, "acknowledgement": "一句自然、简短的回应"}}。
    facts 只能使用这些键和取值约束：{json.dumps(allowed, ensure_ascii=False)}。
没有被学生明确表达的字段不要返回。member_count 返回1至99的整数。
project_track 只有在学生明确谈到公司设立或多人协作时才返回；普通项目想法返回 project。
当前已收集：{json.dumps(data, ensure_ascii=False)}。
当前最需要确认的字段：{next_key or '信息已齐'}。"""
    parsed_results, error = request_json_completion_group(
        settings,
        [{"role": "system", "content": system}, {"role": "user", "content": message}],
        requested=selected,
        timeout=35,
    )
    if not parsed_results:
        if settings.ai_required:
            raise ai_service_unavailable(error)
        return {}, "", "规则引导"
    normalized: dict[str, str] = {}
    acknowledgement = ""
    providers: list[str] = []
    for provider_settings, parsed in parsed_results:
        providers.append(provider_settings.llm_provider)
        facts = parsed.get("facts", {})
        if isinstance(facts, dict):
            for key, raw in facts.items():
                if key == PROJECT_TRACK_KEY:
                    candidate = str(raw).strip()
                    if candidate in TRACK_DEFINITIONS:
                        normalized.setdefault(key, candidate)
                    continue
                if key not in FIELD_MAP:
                    continue
                value = _normalize_value(key, raw)
                if value is not None:
                    normalized.setdefault(key, value)
        if not acknowledgement:
            acknowledgement = str(parsed.get("acknowledgement", "")).strip()[:240]
    return normalized, acknowledgement, " + ".join(providers)


def run_intake_turn(
    settings: Settings,
    user_id: int,
    message: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
) -> dict[str, Any]:
    text = str(message).strip()
    if not text:
        raise ValueError("请告诉我一点项目的真实情况。")
    require_ai_services(settings, model_settings)
    intake = get_or_create_intake(settings.database_path, user_id)
    if intake["status"] == "待确认":
        current_key = None
    else:
        current_key = intake["missing_keys"][0] if intake["missing_keys"] else None
    rule_updates = _deterministic_extract(text, current_key)
    ai_updates, acknowledgement, mode = _ai_extract(
        settings,
        intake["data"],
        f"{text}\n\n{context}".strip(),
        current_key,
        model_settings,
    )
    updates = {**ai_updates, **rule_updates}
    if PROJECT_TRACK_KEY not in intake["data"] and PROJECT_TRACK_KEY not in updates:
        updates[PROJECT_TRACK_KEY] = "project"
    merged = {**intake["data"], **updates}
    missing = _missing_keys(merged)
    status = "待确认" if not missing else "进行中"
    collected_labels = [FIELD_MAP[key]["label"] for key in updates if key in FIELD_MAP]
    if status == "待确认":
        track = TRACK_DEFINITIONS[str(merged.get(PROJECT_TRACK_KEY, "project"))]
        reply = (
            (acknowledgement + "\n\n" if acknowledgement else "")
            + f"我判断这个项目先走“{track['label']}”路线：{track['summary']}"
            + "\n\n后台已经整理出启动这条路线必需的信息，请核对后生成学习旅程。"
        )
    else:
        next_field = FIELD_MAP[missing[0]]
        if acknowledgement:
            lead = acknowledgement
        elif collected_labels:
            lead = "我已经记下：" + "、".join(collected_labels) + "。"
        else:
            lead = "这句话里暂时没有识别到可以确认的项目事实，我们换一种更具体的问法。"
        reply = f"{lead}\n\n{next_field['question']}"

    with closing(connect(settings.database_path)) as connection:
        _insert_message(connection, int(intake["id"]), "user", text, "学生输入")
        _insert_message(connection, int(intake["id"]), "assistant", reply, mode)
        connection.execute(
            """
            UPDATE guided_interview
            SET data_json = ?, status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (json.dumps(merged, ensure_ascii=False), status, int(intake["id"]), user_id),
        )
        connection.commit()
    return get_intake(settings.database_path, user_id, int(intake["id"]))


def _run_intake_help_turn(
    settings: Settings,
    user_id: int,
    message: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
) -> dict[str, Any]:
    """在项目尚未建立时也先回答明确问题，不用建档问题打断用户。"""
    selected = require_ai_services(settings, model_settings)
    intake = get_or_create_intake(settings.database_path, user_id)
    # 只使用当前访谈最近三轮，限制长消息反复传给模型的成本。
    history = [
        {"role": item["role"], "content": item["content"][:1200]}
        for item in intake["messages"][-6:]
        if item["role"] in {"user", "assistant"} and item["mode"] != "系统引导"
    ]
    node_key = "market_validation"
    for turn in history:
        if turn["role"] == "user":
            node_key = knowledge_node_for_question(turn["content"], node_key)
    node_key = knowledge_node_for_question(message, node_key)
    cards = retrieve_plugin_cards_for_agent(
        settings.database_path,
        message,
        node_key,
        limit=6,
    )
    knowledge = [
        {
            "plugin": card["plugin_name"],
            "title": card["title"],
            "summary": card["summary"],
            "application": card["application_guidance"],
            "boundary": card["caution"],
            "source": card["source_title"],
        }
        for card in cards
    ]
    system = f"""你是“创学智伴”的项目启动顾问。用户还没有完成项目建档，但明确提出了问题。
必须先给有用答案，禁止用反问或建档问题代替回答。使用“直接结论、判断条件、现在怎么做、需要保存的证据”四段结构，行动步骤控制在3至5步。
信息不足时给出分层建议并标注暂定条件；最多在结尾列出一个可选补充信息，不得连续追问。
涉及登记、法律、税务或政策时，说明应以所在地官方入口和专业意见为准。不得虚构用户项目事实。
结合前文回答追问，不把之前的建议当作已发生的事实。区分用户证据和建议，未验证的数量或阈值要注明是可调整的示例。
按实际先后顺序安排任务，不虚构日期、访谈原话或调查结果。回答控制在450字以内。
可用的专业知识卡：{json.dumps(knowledge, ensure_ascii=False)}"""
    user_content = message
    if context:
        user_content += f"\n\n本轮附件或语音补充信息：\n{context}"
    response, error, used_models = request_chat_completion_group(
        settings,
        [{"role": "system", "content": system}, *history, {"role": "user", "content": user_content}],
        requested=selected,
    )
    if response is None:
        raise ai_service_unavailable(error)
    mode = " + ".join(used_models) or "在线模型"
    with closing(connect(settings.database_path)) as connection:
        _insert_message(connection, int(intake["id"]), "user", message, "学生咨询")
        _insert_message(connection, int(intake["id"]), "assistant", response, f"{mode} + 专业数据底座")
        connection.execute(
            "UPDATE guided_interview SET updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (intake["id"],),
        )
        connection.commit()
    return get_intake(settings.database_path, user_id, int(intake["id"]))


def run_intake_conversation_turn(
    settings: Settings,
    user_id: int,
    message: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
) -> dict[str, Any]:
    """项目入口统一处理咨询与建档；信息齐全后自动建立学习旅程。"""
    if is_help_request(message):
        intake = _run_intake_help_turn(
            settings,
            user_id,
            message,
            context=context,
            model_settings=model_settings,
        )
        return {"kind": "help", "intake": intake, "project_id": None}
    intake = run_intake_turn(
        settings,
        user_id,
        message,
        context=context,
        model_settings=model_settings,
    )
    if intake["status"] != "待确认":
        return {"kind": "collection", "intake": intake, "project_id": None}
    project_id = confirm_intake(settings, user_id, int(intake["id"]))
    return {"kind": "project_created", "intake": intake, "project_id": project_id}


def confirm_intake(settings: Settings, user_id: int, interview_id: int) -> int:
    intake = get_intake(settings.database_path, user_id, interview_id)
    if intake["missing_keys"]:
        raise ValueError("还有信息没有确认，暂时不能建立学习旅程。")
    data = intake["data"]
    track_key = str(data.get(PROJECT_TRACK_KEY, "project"))
    track = TRACK_DEFINITIONS.get(track_key, TRACK_DEFINITIONS["project"])
    project_id = create_project(
        settings.database_path,
        user_id,
        name=data["name"],
        description=data["description"],
        member_count=int(data.get("member_count", "1")),
        location=data.get("location", "后续按节点确认"),
        initial_node_key=str(track["initial_node_key"]),
    )
    with closing(connect(settings.database_path)) as connection:
        connection.execute(
            """
            UPDATE guided_interview
            SET project_id = ?, status = '已完成', completed_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (project_id, interview_id, user_id),
        )
        connection.commit()
    project = get_active_project(settings.database_path, user_id)
    if project is not None:
        from src.agent_system import record_project_creation_run

        record_project_creation_run(
            settings.database_path,
            project,
            track_label=str(track["label"]),
            confirmed_fact_count=len(intake_required_keys(data)),
        )
    return project_id
