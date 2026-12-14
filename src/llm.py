"""OpenAI 兼容 API：叙事增强与项目教练对话。"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from src.config import Settings
from src.plugin_runtime import ModelProviderContribution, get_model_provider


SYSTEM_PROMPT = """你是教育学习复盘报告助手。只能依据输入中的结构化学习记录、证据诊断和任务路径写作。
不得新增事实、能力分数或证据，不得把系统改成问答机器人。输出简洁中文，指出本轮学习主线、证据充分处、证据缺口和下一步任务。
只返回 JSON：{"narrative": "..."}。"""


def require_ai_service(settings: Settings) -> None:
    """参赛运行必须有真实模型服务，不能用规则伪装成 AI。"""
    if settings.ai_required and not settings.llm_enabled:
        raise ValueError(
            "AI 服务尚未配置，当前不能继续对话。请由部署方检查模型 API 配置；学生不需要自行申请密钥。"
        )


def selected_model_settings(
    primary: Settings,
    requested: list[Settings] | None = None,
) -> list[Settings]:
    candidates = requested or [primary]
    selected: list[Settings] = []
    seen: set[str] = set()
    for item in candidates:
        if not item.llm_enabled or item.llm_plugin_key in seen:
            continue
        seen.add(item.llm_plugin_key)
        selected.append(item)
    return selected


def require_ai_services(
    primary: Settings,
    requested: list[Settings] | None = None,
) -> list[Settings]:
    selected = selected_model_settings(primary, requested)
    if primary.ai_required and not selected:
        raise ValueError(
            "AI 服务尚未配置，当前不能继续对话。请由部署方检查模型 API 配置；学生不需要自行申请密钥。"
        )
    return selected


def ai_service_unavailable(error: str) -> ValueError:
    reason = str(error).strip() or "模型没有返回有效结果"
    return ValueError(
        f"AI 服务暂不可用（{reason}）。本轮没有生成替代回答，也没有保存推测内容，请稍后重试。"
    )


def _provider_contribution(settings: Settings) -> ModelProviderContribution:
    plugin = get_model_provider(settings.llm_plugin_key)
    contribution = plugin.contribution
    if not isinstance(contribution, ModelProviderContribution):
        raise RuntimeError(f"模型插件没有提供适配器：{plugin.manifest.key}")
    return contribution


def build_chat_request(
    settings: Settings,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.2,
    response_format: dict[str, str] | None = None,
) -> tuple[Request, dict[str, Any]]:
    """由当前 Provider 插件构造请求，便于协议级测试且不暴露密钥。"""
    provider = _provider_contribution(settings)
    payload: dict[str, Any] = {
        "model": settings.llm_model,
        "temperature": provider.normalize_temperature(temperature),
        "messages": messages,
    }
    if response_format:
        payload["response_format"] = response_format
    request = Request(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    return request, payload


def _response_text(body: dict[str, Any]) -> str:
    content = body["choices"][0]["message"]["content"]
    if isinstance(content, list):
        content = "".join(
            str(item.get("text", "")) if isinstance(item, dict) else str(item)
            for item in content
        )
    return str(content).strip()


def request_chat_completion(
    settings: Settings,
    messages: list[dict[str, Any]],
    *,
    temperature: float = 0.2,
    timeout: int = 45,
    response_format: dict[str, str] | None = None,
) -> tuple[str | None, str]:
    """调用 OpenAI 兼容 Chat Completions；失败时返回可显示的安全原因。"""
    if not settings.llm_enabled:
        return None, f"{settings.llm_provider}尚未配置 API 密钥"
    request, _ = build_chat_request(
        settings,
        messages,
        temperature=temperature,
        response_format=response_format,
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        text = _response_text(body)
        if not text:
            return None, "模型返回了空内容"
        return text, ""
    except HTTPError as exc:
        return None, f"API 返回 HTTP {exc.code}"
    except URLError:
        return None, "无法连接模型服务"
    except TimeoutError:
        return None, "模型响应超时"
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return None, "模型返回格式无法解析"


def request_chat_completion_group(
    primary: Settings,
    messages: list[dict[str, Any]],
    *,
    requested: list[Settings] | None = None,
    timeout: int = 45,
) -> tuple[str | None, str, list[str]]:
    """并行调用单个或多个 Provider；多个成功结果再由主模型归并。"""
    selected = require_ai_services(primary, requested)
    if not selected:
        return None, "没有可用的在线模型", []
    responses: list[tuple[Settings, str]] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(len(selected), 4)) as executor:
        futures = {
            executor.submit(
                request_chat_completion,
                item,
                messages,
                timeout=timeout,
            ): item
            for item in selected
        }
        for future in as_completed(futures):
            item = futures[future]
            try:
                content, error = future.result()
            except Exception:
                content, error = None, "模型调用异常"
            if content:
                responses.append((item, content))
            else:
                errors.append(f"{item.llm_provider}：{error or '没有返回内容'}")
    order = {item.llm_plugin_key: index for index, item in enumerate(selected)}
    responses.sort(key=lambda pair: order.get(pair[0].llm_plugin_key, 999))
    if not responses:
        return None, "；".join(errors) or "所有模型均未返回有效结果", []
    names = [item.llm_provider for item, _ in responses]
    if len(responses) == 1:
        return responses[0][1], "；".join(errors), names

    synthesis_messages: list[dict[str, Any]] = [
        {
            "role": "system",
            "content": (
                "你是多模型协同的主答整合器。只整合给定候选回答，不新增项目事实；"
                "消除重复和冲突，保留具体步骤、证据要求、专业边界与来源提醒。"
                "直接输出一份自然、完整的中文回答，不提及候选编号。"
            ),
        },
        {
            "role": "user",
            "content": json.dumps(
                {
                    "candidate_answers": [
                        {"provider": item.llm_provider, "answer": content}
                        for item, content in responses
                    ]
                },
                ensure_ascii=False,
            ),
        },
    ]
    synthesis, synthesis_error = request_chat_completion(
        responses[0][0],
        synthesis_messages,
        temperature=0.1,
        timeout=timeout,
    )
    if synthesis:
        return synthesis, "；".join(errors), names
    combined = "\n\n".join(
        f"**{item.llm_provider}**\n\n{content}" for item, content in responses
    )
    fallback_error = "；".join(part for part in [*errors, synthesis_error] if part)
    return combined, fallback_error, names


def request_json_completion(
    settings: Settings,
    messages: list[dict[str, str]],
    *,
    timeout: int = 45,
) -> tuple[dict[str, Any] | None, str]:
    """请求严格 JSON，并兼容模型偶尔返回 Markdown 代码围栏的情况。"""
    content, error = request_chat_completion(
        settings,
        messages,
        temperature=0.1,
        timeout=timeout,
    )
    if content is None:
        return None, error
    candidate = content.strip()
    if candidate.startswith("```"):
        lines = candidate.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        candidate = "\n".join(lines).strip()
    try:
        parsed = json.loads(candidate)
    except json.JSONDecodeError:
        start = candidate.find("{")
        end = candidate.rfind("}")
        if start < 0 or end <= start:
            return None, "模型没有返回可解析的 JSON"
        try:
            parsed = json.loads(candidate[start : end + 1])
        except json.JSONDecodeError:
            return None, "模型没有返回可解析的 JSON"
    if not isinstance(parsed, dict):
        return None, "模型返回的 JSON 不是对象"
    return parsed, ""


def request_json_completion_group(
    primary: Settings,
    messages: list[dict[str, Any]],
    *,
    requested: list[Settings] | None = None,
    timeout: int = 45,
) -> tuple[list[tuple[Settings, dict[str, Any]]], str]:
    """并行提取结构化事实；业务层继续执行白名单与取值校验。"""
    selected = require_ai_services(primary, requested)
    parsed_results: list[tuple[Settings, dict[str, Any]]] = []
    errors: list[str] = []
    with ThreadPoolExecutor(max_workers=min(len(selected), 4)) as executor:
        futures = {
            executor.submit(
                request_json_completion,
                item,
                messages,
                timeout=timeout,
            ): item
            for item in selected
        }
        for future in as_completed(futures):
            item = futures[future]
            try:
                parsed, error = future.result()
            except Exception:
                parsed, error = None, "模型调用异常"
            if parsed is not None:
                parsed_results.append((item, parsed))
            else:
                errors.append(f"{item.llm_provider}：{error or '没有返回有效 JSON'}")
    order = {item.llm_plugin_key: index for index, item in enumerate(selected)}
    parsed_results.sort(key=lambda pair: order.get(pair[0].llm_plugin_key, 999))
    return parsed_results, "；".join(errors)


def request_qwen_audio_transcription(
    settings: Settings,
    audio_data_url: str,
    *,
    timeout: int = 60,
) -> tuple[str | None, str]:
    """按千问 OpenAI 兼容协议把录音转成文字。"""
    if settings.llm_plugin_key != "model.qwen":
        return None, "当前没有配置千问语音识别 Provider"
    request = Request(
        f"{settings.llm_base_url.rstrip('/')}/chat/completions",
        data=json.dumps(
            {
                "model": settings.asr_model,
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "input_audio",
                                "input_audio": {"data": audio_data_url},
                            }
                        ],
                    }
                ],
                "stream": False,
                "asr_options": {"enable_itn": True},
            },
            ensure_ascii=False,
        ).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {settings.llm_api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            text = _response_text(json.loads(response.read().decode("utf-8")))
        return (text, "") if text else (None, "语音识别返回了空内容")
    except HTTPError as exc:
        return None, f"语音识别 API 返回 HTTP {exc.code}"
    except URLError:
        return None, "无法连接语音识别服务"
    except TimeoutError:
        return None, "语音识别超时"
    except (KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError):
        return None, "语音识别结果无法解析"


def request_qwen_image_description(
    settings: Settings,
    image_data_url: str,
    instruction: str,
    *,
    timeout: int = 60,
) -> tuple[str | None, str]:
    """按千问 OpenAI 兼容协议读取图片中的项目信息与证据。"""
    if settings.llm_plugin_key != "model.qwen":
        return None, "当前没有配置千问视觉 Provider"
    return request_chat_completion(
        Settings(
            database_path=settings.database_path,
            llm_api_key=settings.llm_api_key,
            llm_base_url=settings.llm_base_url,
            llm_model=settings.vision_model,
            llm_provider=settings.llm_provider,
            app_mode=settings.app_mode,
            llm_plugin_key=settings.llm_plugin_key,
            ai_required=settings.ai_required,
            asr_model=settings.asr_model,
            vision_model=settings.vision_model,
        ),
        [
            {
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_data_url}},
                    {"type": "text", "text": instruction},
                ],
            }
        ],
        temperature=0.1,
        timeout=timeout,
    )


def test_llm_connection(settings: Settings) -> tuple[bool, str]:
    """用最小请求验证当前模型配置，返回可直接展示的结果。"""
    content, error = request_chat_completion(
        settings,
        [
            {"role": "system", "content": "只回复：连接成功"},
            {"role": "user", "content": "测试当前模型连接。"},
        ],
        temperature=0,
        timeout=20,
    )
    if content is None:
        return False, error
    return True, f"模型已响应：{content[:80]}"


def enhance_report(settings: Settings, report: dict[str, Any]) -> dict[str, Any]:
    """API 可用时增加叙事摘要；证据规则报告始终保持可追溯。"""

    if not settings.llm_enabled:
        return report
    parsed, error = request_json_completion(
        settings,
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps(report, ensure_ascii=False)},
        ],
        timeout=25,
    )
    narrative = str((parsed or {}).get("narrative", "")).strip()
    if narrative:
        return {**report, "ai_narrative": narrative, "analysis_mode": "证据规则 + 大模型叙事增强"}
    return {
        **report,
        "analysis_mode": f"证据规则（AI 叙事未生成：{error or '模型没有返回有效结果'}）",
    }
