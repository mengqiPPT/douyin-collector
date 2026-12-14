"""项目配置。"""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass
from pathlib import Path

from src.plugin_runtime import ModelProviderContribution, get_model_provider


PROJECT_ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    """运行配置，环境变量均为可选。"""

    database_path: Path
    llm_api_key: str
    llm_base_url: str
    llm_model: str
    llm_provider: str = "离线"
    app_mode: str = "competition"
    llm_plugin_key: str = "model.custom"
    ai_required: bool = False
    asr_model: str = "qwen3-asr-flash"
    vision_model: str = "qwen3-vl-plus"

    @property
    def llm_enabled(self) -> bool:
        return bool(self.llm_api_key.strip())

    @property
    def competition_mode(self) -> bool:
        return self.app_mode == "competition"


def _local_secrets() -> dict[str, object]:
    """读取未纳入版本控制的本机 secrets；环境变量始终优先。"""
    path = PROJECT_ROOT / ".streamlit" / "secrets.toml"
    if not path.exists():
        return {}
    try:
        with path.open("rb") as handle:
            parsed = tomllib.load(handle)
    except (OSError, tomllib.TOMLDecodeError):
        return {}
    ai = parsed.get("ai", {})
    merged = dict(parsed)
    if isinstance(ai, dict):
        merged.update(ai)
    return merged


def _setting(name: str, secrets: dict[str, object], default: str = "") -> str:
    value = os.getenv(name)
    if value is not None:
        return value.strip()
    secret = secrets.get(name)
    return str(secret).strip() if secret is not None else default


def _boolean_setting(
    name: str,
    secrets: dict[str, object],
    *,
    default: bool,
) -> bool:
    value = _setting(name, secrets, "true" if default else "false").lower()
    return value in {"1", "true", "yes", "on", "是", "启用"}


def get_settings(database_path: str | Path | None = None) -> Settings:
    secrets = _local_secrets()
    configured_path = database_path or _setting("JOURNEY_DB_PATH", secrets)
    db_path = Path(configured_path) if configured_path else PROJECT_ROOT / "data" / "journey.db"
    app_mode = _setting("APP_MODE", secrets, "competition").lower()
    requested_provider = _setting("AI_PROVIDER", secrets, "auto").lower()
    if requested_provider == "auto":
        requested_provider = next(
            (
                alias
                for alias, key_name in (
                    ("zhipu", "ZHIPU_API_KEY"),
                    ("qwen", "DASHSCOPE_API_KEY"),
                    ("custom", "LLM_API_KEY"),
                )
                if _setting(key_name, secrets)
            ),
            "offline",
        )
    plugin = get_model_provider(requested_provider)
    contribution = plugin.contribution
    if not isinstance(contribution, ModelProviderContribution):
        raise RuntimeError(f"模型插件没有提供适配器：{plugin.manifest.key}")
    api_key = (
        _setting(contribution.api_key_setting, secrets)
        if contribution.api_key_setting
        else ""
    )
    base_url = _setting(
        contribution.base_url_setting,
        secrets,
        contribution.default_base_url,
    )
    model = _setting(
        contribution.model_setting,
        secrets,
        contribution.default_model,
    )
    provider = plugin.manifest.name
    if plugin.manifest.key == "model.custom":
        provider = _setting("LLM_PROVIDER_NAME", secrets, provider)
    return Settings(
        database_path=db_path,
        llm_api_key=api_key,
        llm_base_url=base_url.rstrip("/"),
        llm_model=model,
        llm_provider=provider,
        app_mode=app_mode,
        llm_plugin_key=plugin.manifest.key,
        ai_required=_boolean_setting(
            "AI_REQUIRED",
            secrets,
            default=app_mode == "competition",
        ),
        asr_model=_setting("QWEN_ASR_MODEL", secrets, "qwen3-asr-flash"),
        vision_model=_setting("QWEN_VISION_MODEL", secrets, "qwen3-vl-plus"),
    )


def get_configured_model_settings(
    database_path: str | Path | None = None,
) -> list[Settings]:
    """返回部署方已经配置密钥的在线模型，不向前端暴露密钥值。"""
    primary = get_settings(database_path)
    if primary.llm_plugin_key == "model.offline":
        return []
    secrets = _local_secrets()
    app_mode = primary.app_mode
    ordered_aliases = [
        primary.llm_plugin_key,
        "zhipu",
        "qwen",
        "custom",
    ]
    result: list[Settings] = []
    seen: set[str] = set()
    for alias in ordered_aliases:
        plugin = get_model_provider(alias)
        if plugin.manifest.key in seen or plugin.manifest.key == "model.offline":
            continue
        seen.add(plugin.manifest.key)
        contribution = plugin.contribution
        if not isinstance(contribution, ModelProviderContribution):
            continue
        api_key = (
            _setting(contribution.api_key_setting, secrets)
            if contribution.api_key_setting
            else ""
        )
        if not api_key:
            continue
        provider = plugin.manifest.name
        if plugin.manifest.key == "model.custom":
            provider = _setting("LLM_PROVIDER_NAME", secrets, provider)
        result.append(
            Settings(
                database_path=primary.database_path,
                llm_api_key=api_key,
                llm_base_url=_setting(
                    contribution.base_url_setting,
                    secrets,
                    contribution.default_base_url,
                ).rstrip("/"),
                llm_model=_setting(
                    contribution.model_setting,
                    secrets,
                    contribution.default_model,
                ),
                llm_provider=provider,
                app_mode=app_mode,
                llm_plugin_key=plugin.manifest.key,
                ai_required=primary.ai_required,
                asr_model=_setting("QWEN_ASR_MODEL", secrets, "qwen3-asr-flash"),
                vision_model=_setting("QWEN_VISION_MODEL", secrets, "qwen3-vl-plus"),
            )
        )
    return result
