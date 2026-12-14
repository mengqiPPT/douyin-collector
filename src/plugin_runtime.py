"""Harness 式能力插件运行时。

主软件仍以学习旅程为内核；模型、功能 Agent 与数据知识通过统一插件清单贡献能力。
运行时只装载仓库内置、经过测试的 Python 贡献，外部知识插件仍然只读取数据清单。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable


PLUGIN_KINDS = {"kernel", "model_provider", "agent"}


@dataclass(frozen=True)
class PluginManifest:
    key: str
    name: str
    kind: str
    version: str
    description: str
    capabilities: tuple[str, ...]
    depends_on: tuple[str, ...] = ()
    required: bool = False


@dataclass(frozen=True)
class ModelProviderContribution:
    aliases: tuple[str, ...]
    api_key_setting: str
    base_url_setting: str
    model_setting: str
    default_base_url: str
    default_model: str
    minimum_temperature: float | None = None

    def normalize_temperature(self, value: float) -> float:
        if self.minimum_temperature is not None and value < self.minimum_temperature:
            return self.minimum_temperature
        return value


@dataclass(frozen=True)
class AgentContribution:
    responsibility: str


@dataclass(frozen=True)
class RegisteredPlugin:
    manifest: PluginManifest
    contribution: Any


class PluginRuntime:
    """小型有序插件容器，提供依赖检查与可逆挂载。"""

    def __init__(self) -> None:
        self._plugins: dict[str, RegisteredPlugin] = {}

    def mount(self, manifest: PluginManifest, contribution: Any = None) -> None:
        if not manifest.key.strip():
            raise ValueError("插件 key 不能为空。")
        if manifest.kind not in PLUGIN_KINDS:
            raise ValueError(f"不支持的插件类型：{manifest.kind}")
        if manifest.key in self._plugins:
            raise ValueError(f"插件已挂载：{manifest.key}")
        missing = [key for key in manifest.depends_on if key not in self._plugins]
        if missing:
            raise ValueError(f"插件 {manifest.key} 缺少依赖：{', '.join(missing)}")
        self._plugins[manifest.key] = RegisteredPlugin(manifest, contribution)

    def unmount(self, key: str) -> RegisteredPlugin:
        plugin = self.get(key)
        if plugin.manifest.required:
            raise ValueError(f"必需插件不能卸载：{key}")
        dependents = [
            item.manifest.key
            for item in self._plugins.values()
            if key in item.manifest.depends_on
        ]
        if dependents:
            raise ValueError(f"插件 {key} 仍被依赖：{', '.join(dependents)}")
        return self._plugins.pop(key)

    def get(self, key: str) -> RegisteredPlugin:
        try:
            return self._plugins[key]
        except KeyError as exc:
            raise KeyError(f"没有找到插件：{key}") from exc

    def list(self, kind: str | None = None) -> list[RegisteredPlugin]:
        plugins = list(self._plugins.values())
        return plugins if kind is None else [item for item in plugins if item.manifest.kind == kind]


def _manifest(
    key: str,
    name: str,
    kind: str,
    description: str,
    capabilities: Iterable[str],
    *,
    depends_on: Iterable[str] = (),
    required: bool = False,
) -> PluginManifest:
    return PluginManifest(
        key=key,
        name=name,
        kind=kind,
        version="1.0.0",
        description=description,
        capabilities=tuple(capabilities),
        depends_on=tuple(depends_on),
        required=required,
    )


def build_default_runtime() -> PluginRuntime:
    runtime = PluginRuntime()
    runtime.mount(
        _manifest(
            "core.learning_journey",
            "学习旅程内核",
            "kernel",
            "保存项目节点、成果证据、质量修订与成长验证，是主软件不可移除的核心。",
            ("journey.route", "artifact.persist", "growth.verify"),
            required=True,
        )
    )

    providers = (
        (
            "model.offline",
            "离线专业模式",
            "无外部模型时使用专业规则与数据底座，保证学习旅程仍可推进。",
            ModelProviderContribution(
                aliases=("offline", "none", "disabled", "离线"),
                api_key_setting="",
                base_url_setting="LLM_BASE_URL",
                model_setting="LLM_MODEL",
                default_base_url="https://api.openai.com/v1",
                default_model="offline-rules",
            ),
        ),
        (
            "model.zhipu",
            "智谱 GLM",
            "通过智谱 OpenAI 兼容接口提供结构化提取与项目教练生成。",
            ModelProviderContribution(
                aliases=("zhipu", "glm", "智谱", "智谱 glm"),
                api_key_setting="ZHIPU_API_KEY",
                base_url_setting="ZHIPU_BASE_URL",
                model_setting="ZHIPU_MODEL",
                default_base_url="https://open.bigmodel.cn/api/paas/v4",
                default_model="glm-4.7-flash",
                minimum_temperature=0.01,
            ),
        ),
        (
            "model.qwen",
            "阿里云千问",
            "通过 DashScope OpenAI 兼容接口提供结构化提取与项目教练生成。",
            ModelProviderContribution(
                aliases=("qwen", "dashscope", "千问", "阿里云千问"),
                api_key_setting="DASHSCOPE_API_KEY",
                base_url_setting="DASHSCOPE_BASE_URL",
                model_setting="DASHSCOPE_MODEL",
                default_base_url="https://dashscope.aliyuncs.com/compatible-mode/v1",
                default_model="qwen-plus",
            ),
        ),
        (
            "model.custom",
            "OpenAI 兼容服务",
            "接入其他实现 Chat Completions 协议的模型服务。",
            ModelProviderContribution(
                aliases=("custom", "openai", "openai compatible", "openai 兼容服务"),
                api_key_setting="LLM_API_KEY",
                base_url_setting="LLM_BASE_URL",
                model_setting="LLM_MODEL",
                default_base_url="https://api.openai.com/v1",
                default_model="gpt-4.1-mini",
            ),
        ),
    )
    for key, name, description, contribution in providers:
        runtime.mount(
            _manifest(
                key,
                name,
                "model_provider",
                description,
                ("llm.chat.completions", "llm.json.extract"),
                depends_on=("core.learning_journey",),
            ),
            contribution,
        )

    agents = (
        (
            "agent.journey_orchestrator",
            "journey_orchestrator",
            "学习旅程主控 Agent",
            "识别当前节点、选择功能 Agent，并确保结果写回学习旅程。",
            ("agent.route", "journey.writeback"),
        ),
        (
            "agent.project_understanding",
            "project_understanding",
            "项目理解 Agent",
            "从普通话描述和已填事实中形成项目上下文与信息缺口。",
            ("project.context", "fact.gap"),
        ),
        (
            "agent.professional_knowledge",
            "professional_knowledge",
            "专业知识 Agent",
            "从专业数据底座检索适用知识、来源和使用边界。",
            ("knowledge.retrieve", "source.trace"),
        ),
        (
            "agent.task_coach",
            "task_coach",
            "任务教练 Agent",
            "把专业问题拆成当前能够完成的步骤、模板和证据要求。",
            ("task.decompose", "evidence.require"),
        ),
        (
            "agent.evidence_evaluation",
            "evidence_evaluation",
            "证据评价 Agent",
            "依据可观察成果和规则给出扣分事实与修复方法。",
            ("evidence.evaluate", "score.repair"),
        ),
        (
            "agent.growth_verification",
            "growth_verification",
            "成长验证 Agent",
            "比较修订前后成果，确认问题是否解决并建议下一节点。",
            ("growth.compare", "journey.advance"),
        ),
    )
    for plugin_key, agent_key, name, responsibility, capabilities in agents:
        dependencies = ["core.learning_journey"]
        if agent_key != "journey_orchestrator":
            dependencies.append("agent.journey_orchestrator")
        runtime.mount(
            _manifest(
                plugin_key,
                name,
                "agent",
                responsibility,
                capabilities,
                depends_on=dependencies,
            ),
            AgentContribution(responsibility=responsibility),
        )
    return runtime


_DEFAULT_RUNTIME = build_default_runtime()


def get_plugin_runtime() -> PluginRuntime:
    return _DEFAULT_RUNTIME


def get_model_provider(key_or_alias: str) -> RegisteredPlugin:
    requested = str(key_or_alias).strip().lower()
    for plugin in _DEFAULT_RUNTIME.list("model_provider"):
        contribution = plugin.contribution
        if plugin.manifest.key.lower() == requested or requested in contribution.aliases:
            return plugin
    return _DEFAULT_RUNTIME.get("model.custom")


def list_agent_plugins() -> list[RegisteredPlugin]:
    return _DEFAULT_RUNTIME.list("agent")


def list_capability_plugins(
    *,
    active_model_key: str,
    llm_enabled: bool,
    include_development_providers: bool = True,
) -> list[dict[str, Any]]:
    """返回可安全展示的插件目录，不包含贡献对象或密钥。"""
    result: list[dict[str, Any]] = []
    for plugin in _DEFAULT_RUNTIME.list():
        manifest = plugin.manifest
        if not include_development_providers and manifest.key == "model.offline":
            continue
        if manifest.kind == "model_provider":
            active = manifest.key == active_model_key
            status = "运行中" if active else "待命"
            if active and not llm_enabled and manifest.key != "model.offline":
                status = "待配置密钥"
        else:
            status = "运行中"
        result.append(
            {
                "key": manifest.key,
                "name": manifest.name,
                "kind": manifest.kind,
                "version": manifest.version,
                "description": manifest.description,
                "capabilities": list(manifest.capabilities),
                "depends_on": list(manifest.depends_on),
                "required": manifest.required,
                "status": status,
            }
        )
    return result
