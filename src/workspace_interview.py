"""把专业节点表单转换为可持续保存的引导式对话。"""

from __future__ import annotations

import json
import re
from contextlib import closing
from pathlib import Path
from typing import Any

from src.config import Settings
from src.conversation_intent import is_help_request
from src.db import connect, fetch_all
from src.llm import ai_service_unavailable, request_json_completion_group, require_ai_services
from src.node_specs import get_node_spec
from src.node_workflow import get_or_create_workspace, save_workspace, submit_node_workspace


def _field_question(field: dict[str, Any]) -> str:
    label = re.sub(r"^\d+[.、]\s*", "", str(field["label"]))
    if field.get("type") == "select":
        return f"接下来确认“{label}”。你可以选择：{'、'.join(field['options'])}。"
    example = str(field.get("placeholder", "")).strip()
    return f"接下来聊“{label}”。{example}"


def _missing(spec: dict[str, Any], data: dict[str, str]) -> list[str]:
    keys = [field["key"] for field in spec["fields"]]
    missing = [key for key in keys if not str(data.get(key, "")).strip()]
    if not str(data.get("_decision", "")).strip():
        missing.append("_decision")
    return missing


def _normalize_field(field: dict[str, Any], value: object) -> str | None:
    text = str(value).strip() if value is not None else ""
    if not text:
        return None
    if field.get("type") == "select":
        for option in field["options"]:
            if text == option or option in text:
                return str(option)
        return None
    return text[:3000]


def _insert_message(connection: Any, interview_id: int, role: str, content: str, mode: str) -> None:
    connection.execute(
        "INSERT INTO guided_interview_message(interview_id, role, content, mode) VALUES (?, ?, ?, ?)",
        (interview_id, role, content.strip(), mode),
    )


def _hydrate(database_path: str | Path, user_id: int, interview_id: int) -> dict[str, Any]:
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT * FROM guided_interview WHERE id = ? AND user_id = ?",
            (interview_id, user_id),
        ).fetchone()
        if row is None:
            raise ValueError("没有找到当前节点访谈。")
        result = dict(row)
        result["data"] = json.loads(result.pop("data_json"))
        result["messages"] = fetch_all(
            connection,
            "SELECT role, content, mode, created_at FROM guided_interview_message WHERE interview_id = ? ORDER BY id",
            (interview_id,),
        )
    spec = get_node_spec(str(result.get("interview_type", "")).removeprefix("node_workspace:"))
    if spec is None:
        raise ValueError("当前专业节点缺少访谈定义。")
    result["missing_keys"] = _missing(spec, result["data"])
    result["total_count"] = len(spec["fields"]) + 1
    result["completed_count"] = result["total_count"] - len(result["missing_keys"])
    return result


def get_or_create_workspace_interview(
    database_path: str | Path,
    user_id: int,
    project: dict[str, Any],
) -> dict[str, Any]:
    node = project.get("current_node") or {}
    node_key = str(node.get("node_key", ""))
    node_id = int(node["id"])
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前专业节点暂不支持对话式完成。")
    interview_type = f"node_workspace:{node_key}"
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            """
            SELECT id FROM guided_interview
            WHERE user_id = ? AND project_id = ? AND node_instance_id = ?
              AND interview_type = ? AND status IN ('进行中', '待确认')
            ORDER BY id DESC LIMIT 1
            """,
            (user_id, int(project["id"]), node_id, interview_type),
        ).fetchone()
        if row:
            interview_id = int(row["id"])
        else:
            workspace = get_or_create_workspace(database_path, user_id, project)
            completed_keys = {
                str(item["key"])
                for item in workspace["checklist"]
                if bool(item.get("complete"))
            }
            data = {
                field["key"]: str(workspace["form_data"].get(field["key"], ""))
                if field["key"] in completed_keys
                else ""
                for field in spec["fields"]
            }
            cursor = connection.execute(
                """
                INSERT INTO guided_interview(
                    user_id, project_id, node_instance_id, interview_type, data_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, int(project["id"]), node_id, interview_type, json.dumps(data, ensure_ascii=False)),
            )
            interview_id = int(cursor.lastrowid)
            missing = _missing(spec, data)
            first = missing[0]
            if first == "_decision":
                question = f"资料已经有基础内容。请选择本轮结论：{'、'.join(spec['decision_options'])}。"
            else:
                field = next(item for item in spec["fields"] if item["key"] == first)
                question = _field_question(field)
            _insert_message(
                connection,
                interview_id,
                "assistant",
                "我会一次只问一个现实问题，并把回答自动整理进成果草稿。不会写专业术语也没关系。\n\n" + question,
                "系统引导",
            )
            connection.commit()
    return _hydrate(database_path, user_id, interview_id)


def _ai_updates(
    settings: Settings,
    spec: dict[str, Any],
    data: dict[str, str],
    message: str,
    current_key: str,
    model_settings: list[Settings] | None = None,
) -> tuple[dict[str, str], str, str]:
    selected = require_ai_services(settings, model_settings)
    if not selected:
        return {}, "", "规则引导"
    fields = {
        field["key"]: {
            "label": field["label"],
            "options": field.get("options", "自由文本"),
        }
        for field in spec["fields"]
    }
    fields["_decision"] = {
        "label": spec["decision_label"],
        "options": spec["decision_options"],
    }
    prompt = f"""你是创学智伴的专业任务访谈 Agent。学生不需要使用专业语言。
从学生原话中提取可以写入成果草稿的内容，不得补造事实。只返回 JSON：
{{"updates": {{"字段键": "内容"}}, "acknowledgement": "一句简短回应"}}。
允许字段：{json.dumps(fields, ensure_ascii=False)}
已有草稿：{json.dumps(data, ensure_ascii=False)}
当前正在确认：{current_key}
如果学生是在提问且没有提供事实，updates 返回空对象。"""
    parsed_results, error = request_json_completion_group(
        settings,
        [{"role": "system", "content": prompt}, {"role": "user", "content": message}],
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
    field_map = {field["key"]: field for field in spec["fields"]}
    decision_field = {"type": "select", "options": spec["decision_options"]}
    for provider_settings, parsed in parsed_results:
        providers.append(provider_settings.llm_provider)
        raw_updates = parsed.get("updates", {})
        if isinstance(raw_updates, dict):
            for key, raw in raw_updates.items():
                field = decision_field if key == "_decision" else field_map.get(key)
                if field is None:
                    continue
                value = _normalize_field(field, raw)
                if value is not None:
                    normalized.setdefault(key, value)
        if not acknowledgement:
            acknowledgement = str(parsed.get("acknowledgement", "")).strip()[:240]
    return normalized, acknowledgement, " + ".join(providers)


def run_workspace_interview_turn(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    message: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
) -> dict[str, Any]:
    text = str(message).strip()
    if not text:
        raise ValueError("请说说当前真实情况；不知道也可以直接说不知道。")
    require_ai_services(settings, model_settings)
    node_key = str(project["current_node"]["node_key"])
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前节点缺少访谈定义。")
    interview = get_or_create_workspace_interview(settings.database_path, user_id, project)
    current_key = interview["missing_keys"][0] if interview["missing_keys"] else ""
    field_map = {field["key"]: field for field in spec["fields"]}
    decision_field = {"type": "select", "options": spec["decision_options"]}
    updates: dict[str, str] = {}
    correction = re.search(r"第\s*(\d+)\s*项(?:改成|修改为|是)\s*(.+)", text)
    if correction:
        index = int(correction.group(1)) - 1
        if 0 <= index < len(spec["fields"]):
            field = spec["fields"][index]
            value = _normalize_field(field, correction.group(2))
            if value is not None:
                updates[field["key"]] = value
    elif current_key:
        field = decision_field if current_key == "_decision" else field_map[current_key]
        value = _normalize_field(field, text)
        if value is not None:
            updates[current_key] = value
    ai_message = text + (f"\n\n本轮附件补充信息：\n{context}" if context else "")
    ai_updates, acknowledgement, mode = _ai_updates(
        settings, spec, interview["data"], ai_message, current_key, model_settings
    )
    updates.update(ai_updates)
    merged = {**interview["data"], **updates}
    missing = _missing(spec, merged)
    status = "待确认" if not missing else "进行中"
    if not missing:
        reply = (
            (acknowledgement + "\n\n" if acknowledgement else "")
            + "这一节点需要的内容已经收集完整。请展开“后台收集”核对；需要修改时，直接说“第几项改成什么”。"
        )
    else:
        if acknowledgement:
            lead = acknowledgement
        elif updates:
            labels = [
                spec["decision_label"] if key == "_decision" else field_map[key]["label"].split(". ", 1)[-1]
                for key in updates
                if key == "_decision" or key in field_map
            ]
            lead = "已在后台记录：" + "、".join(labels) + "。"
        else:
            lead = "这段话没有被当成确定的项目事实保存。"
        reply = (
            f"{lead}\n\n"
            f"后台还有 {len(missing)} 项待逐步整理，不需要现在一次答完。"
            "你可以继续讲实际进展，也可以直接问我下一步怎么做。"
        )

    form_data = {field["key"]: str(merged.get(field["key"], "")) for field in spec["fields"]}
    save_workspace(settings.database_path, user_id, int(project["id"]), node_key, form_data)
    with closing(connect(settings.database_path)) as connection:
        _insert_message(connection, int(interview["id"]), "user", text, "学生输入")
        _insert_message(connection, int(interview["id"]), "assistant", reply, mode)
        connection.execute(
            """
            UPDATE guided_interview
            SET data_json = ?, status = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (json.dumps(merged, ensure_ascii=False), status, int(interview["id"]), user_id),
        )
        connection.commit()
    from src.agent_system import record_workspace_collection_run

    record_workspace_collection_run(
        settings.database_path,
        project,
        text,
        updated_keys=list(updates),
        remaining_count=len(missing),
        model_label=mode,
    )
    return _hydrate(settings.database_path, user_id, int(interview["id"]))


def run_workspace_conversation_turn(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    message: str,
    *,
    context: str = "",
    model_settings: list[Settings] | None = None,
    knowledge_plugin_keys: list[str] | None = None,
) -> dict[str, Any]:
    """在同一输入框中分流事实采集与专业求助。"""
    text = str(message).strip()
    if not text:
        raise ValueError("请说说你的真实情况，或者直接问现在不懂的地方。")
    require_ai_services(settings, model_settings)
    if is_help_request(text):
        from src.agent_system import run_project_coach

        result = run_project_coach(
            settings,
            user_id,
            project,
            text,
            context=context,
            model_settings=model_settings,
            knowledge_plugin_keys=knowledge_plugin_keys,
        )
        return {"kind": "help", "result": result}
    interview = run_workspace_interview_turn(
        settings,
        user_id,
        project,
        text,
        context=context,
        model_settings=model_settings,
    )
    return {"kind": "collection", "interview": interview}


def confirm_workspace_interview(
    settings: Settings,
    user_id: int,
    project: dict[str, Any],
    interview_id: int,
) -> dict[str, Any]:
    interview = _hydrate(settings.database_path, user_id, interview_id)
    if interview["missing_keys"]:
        raise ValueError("成果草稿还没有收集完整。")
    node_key = str(project["current_node"]["node_key"])
    spec = get_node_spec(node_key)
    if spec is None:
        raise ValueError("当前节点缺少访谈定义。")
    form_data = {field["key"]: str(interview["data"][field["key"]]) for field in spec["fields"]}
    result = submit_node_workspace(
        settings.database_path,
        user_id,
        int(project["id"]),
        node_key,
        decision=str(interview["data"]["_decision"]),
        form_data=form_data,
    )
    with closing(connect(settings.database_path)) as connection:
        connection.execute(
            """
            UPDATE guided_interview
            SET status = '已完成', completed_at = CURRENT_TIMESTAMP,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ? AND user_id = ?
            """,
            (interview_id, user_id),
        )
        connection.commit()
    return result
