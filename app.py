"""创学智伴：以真实项目为主线的多智能体学习旅程工作台。"""

from __future__ import annotations

import streamlit as st

from src.app_ui import (
    render_agent_center,
    render_artifacts,
    render_journey,
    render_knowledge,
    render_settings,
    render_workspace,
)
from src.config import get_settings
from src.db import create_session_user, init_database
from src.project_workflow import delete_project, get_active_project, get_latest_project


BRAND_MARK = "assets/brand/chuangxue-mark.png"
BRAND_WORDMARK = "assets/brand/chuangxue-wordmark.png"


st.set_page_config(
    page_title="创学智伴 · 真实项目学习旅程",
    page_icon=BRAND_MARK,
    layout="wide",
    initial_sidebar_state="expanded",
)
st.logo(BRAND_WORDMARK, size="large", icon_image=BRAND_MARK)
st.html(
    """
    <style>
      :root {
        --cx-ink: #18211e;
        --cx-muted: #8a928e;
        --cx-line: #e9ecea;
        --cx-soft: #f7f8f7;
        --cx-green: #2f6f55;
      }
      [data-testid="stSidebar"] {
        min-width: 17.5rem;
        max-width: 17.5rem;
      }
      [data-testid="stSidebarContent"] {
        padding: .95rem .8rem .8rem;
      }
      [data-testid="stSidebarNav"] { display: none; }
      [data-testid="stLogo"] img { max-height: 2.05rem; width: auto; }
      [data-testid="stMainBlockContainer"] {
        max-width: none;
        padding: 0 1.85rem 9.25rem;
      }
      [data-testid="stHeader"] { background: transparent; }
      [data-testid="stBottom"] {
        background: rgba(255, 255, 255, .96);
        border-top: 0;
        box-shadow: none;
      }
      .st-key-harness_primary_nav a,
      .st-key-harness_plugin_nav a {
        border: 1px solid var(--cx-line);
        border-radius: 0.6rem;
        min-height: 2.55rem;
        transition: background .2s ease, border-color .2s ease, transform .2s ease;
      }
      .st-key-harness_primary_nav a {
        background: #fff;
      }
      .st-key-harness_primary_nav a:hover,
      .st-key-harness_plugin_nav a:hover {
        background: #fff;
        border-color: #ccd6d0;
        transform: translateY(-1px);
      }
      .st-key-harness_plugin_nav a {
        border-color: transparent;
        background: transparent;
      }
      .st-key-harness_workspace_links a {
        border-radius: 0.45rem;
        min-height: 2.15rem;
      }
      .st-key-harness_recent_project {
        background: #ecefed;
        border-radius: 0.45rem;
        padding: .35rem .45rem .45rem;
      }
      .st-key-harness_recent_project a {
        min-height: 2.1rem;
        border-radius: .4rem;
      }
      .st-key-harness_page_header {
        min-height: 3.8rem;
        padding: 1.05rem .15rem .7rem;
        border-bottom: 1px solid var(--cx-line);
      }
      .st-key-harness_page_header p { margin: 0; }
      .st-key-harness_page_header [data-testid="stCaptionContainer"] {
        color: var(--cx-muted);
      }
      .st-key-harness_toolbar {
        max-width: 58rem;
        margin: 0 auto;
        padding: .65rem 0 .25rem;
      }
      .st-key-harness_subnav {
        min-height: 2.65rem;
        border-bottom: 1px solid var(--cx-line);
      }
      .st-key-harness_subnav a {
        min-height: 2.55rem;
        padding: .25rem .2rem .55rem;
        border-radius: 0;
        color: var(--cx-muted);
      }
      .st-key-harness_subnav [data-testid="stMarkdownContainer"] p {
        min-height: 2.55rem;
        margin: 0;
        padding: .45rem .2rem .5rem;
        color: var(--cx-green);
        border-bottom: 2px solid var(--cx-green);
        font-weight: 650;
      }
      .st-key-harness_chat_stream {
        max-width: 58rem;
        margin: 0 auto;
        padding: 2rem 0 1.5rem;
      }
      .st-key-harness_chat_stream [data-testid="stChatMessage"] {
        background: transparent;
        padding: .65rem 0 1rem;
      }
      .st-key-harness_empty_state {
        max-width: 62rem;
        margin: 32vh auto 0;
      }
      .st-key-harness_brand_lockup {
        min-height: 3rem;
        margin-bottom: .5rem;
      }
      .st-key-harness_brand_lockup h1 {
        font-size: 1.9rem;
        line-height: 1.15;
        margin: 0;
      }
      .st-key-harness_empty_state h1,
      .st-key-harness_empty_state h2,
      .st-key-harness_empty_state h3 {
        letter-spacing: -0.035em;
        text-wrap: balance;
      }
      .st-key-harness_composer_shell {
        max-width: 62rem;
        margin: 0 auto;
        padding: .35rem 0 .2rem;
      }
      .st-key-harness_composer_context {
        padding: 0 .6rem .45rem;
      }
      .st-key-harness_composer_context > [data-testid="stElementContainer"],
      .st-key-harness_composer_context > [data-testid="stLayoutWrapper"] {
        width: fit-content !important;
        flex: 0 0 auto !important;
      }
      .st-key-harness_composer_context button {
        min-height: 1.8rem;
        padding-top: .15rem;
        padding-bottom: .15rem;
        border: 0;
        color: #5f6864;
        background: transparent;
      }
      .st-key-harness_composer_shell [data-testid="stChatInput"] {
        min-height: 7.15rem;
        border: 1px solid #e2e6e3;
        border-radius: 1.15rem;
        box-shadow: 0 12px 34px rgba(31, 42, 37, .07);
        background: #fff;
        transition: border-color .2s ease, box-shadow .2s ease;
      }
      .st-key-harness_composer_shell [data-testid="stChatInput"]:focus-within {
        border-color: #cbd6d0;
        box-shadow: 0 15px 38px rgba(31, 42, 37, .1);
      }
      .st-key-harness_composer_shell textarea {
        min-height: 6.2rem !important;
        padding-top: .9rem !important;
        padding-bottom: 2.65rem !important;
      }
      @media (max-width: 900px) {
        [data-testid="stSidebar"] { min-width: 15.5rem; max-width: 15.5rem; }
        [data-testid="stMainBlockContainer"] { padding: .8rem 1rem 8rem; }
        .st-key-harness_empty_state { margin-top: 18vh; }
      }
    </style>
    """
)

settings = get_settings()


@st.cache_resource(show_spinner=False)
def _initialize_database(path: str) -> str:
    """Seed the shared knowledge base once per server process."""
    init_database(path)
    return path


_initialize_database(str(settings.database_path))
if "visitor_user_id" not in st.session_state:
    st.session_state["visitor_user_id"] = create_session_user(settings.database_path)
user_id = st.session_state["visitor_user_id"]


def workspace_page() -> None:
    render_workspace(
        settings,
        user_id,
        navigation={"journey": journey_link, "agents": agents_link},
    )


def journey_page() -> None:
    render_journey(settings, user_id)


def artifacts_page() -> None:
    render_artifacts(settings, user_id)


def agents_page() -> None:
    render_agent_center(settings, user_id)


def knowledge_page() -> None:
    render_knowledge(settings, user_id)


def settings_page() -> None:
    render_settings(settings, user_id)


@st.dialog("删除最近项目", icon=":material/delete:")
def confirm_project_deletion(project_id: int, project_name: str) -> None:
    st.write(f"将永久删除“{project_name}”的学习旅程、对话、成果和评分。")
    st.caption("如果只是不再继续，开发模式中仍可选择归档；删除后无法恢复。")
    if st.button(
        "确认删除",
        type="primary",
        icon=":material/delete_forever:",
        width="stretch",
        key=f"confirm_delete_project_{project_id}",
    ):
        delete_project(settings.database_path, user_id, project_id)
        st.session_state.pop("knowledge_selected_plugin", None)
        st.rerun()


workspace_link = st.Page(
    workspace_page,
    title="项目对话",
    icon=":material/add_comment:",
    default=True,
)
journey_link = st.Page(journey_page, title="学习旅程", icon=":material/route:")
artifacts_link = st.Page(artifacts_page, title="成果档案", icon=":material/folder_open:")
agents_link = st.Page(agents_page, title="协作记录", icon=":material/account_tree:")
knowledge_link = st.Page(knowledge_page, title="插件", icon=":material/extension:")
all_pages = [workspace_link, journey_link, artifacts_link, agents_link, knowledge_link]
if not settings.competition_mode:
    settings_link = st.Page(settings_page, title="设置与状态", icon=":material/settings:")
    all_pages.append(settings_link)

page = st.navigation(all_pages, position="hidden")

with st.sidebar:
    with st.container(key="harness_primary_nav"):
        st.page_link(workspace_link, label="项目对话", icon=":material/add_comment:", width="stretch")
    with st.container(key="harness_plugin_nav"):
        st.page_link(knowledge_link, label="插件", icon=":material/extension:", width="stretch")
    st.caption("工作区")
    with st.container(key="harness_workspace_links", gap="small"):
        st.page_link(journey_link, label="学习旅程", icon=":material/route:", width="stretch")
        st.page_link(artifacts_link, label="成果档案", icon=":material/folder_open:", width="stretch")
        st.page_link(agents_link, label="协作记录", icon=":material/account_tree:", width="stretch")
    project = get_active_project(settings.database_path, user_id) or get_latest_project(
        settings.database_path,
        user_id,
    )
    if project:
        st.space("small")
        st.caption("当前项目" if project["status"] == "进行中" else "最近项目")
        with st.container(key="harness_recent_project"):
            st.page_link(
                workspace_link,
                label=str(project["name"]),
                icon=":material/folder:",
                width="stretch",
            )
            if project.get("current_node"):
                st.caption(project["current_node"]["title"])
            else:
                st.caption(f"项目状态：{project['status']}")
            with st.popover("项目操作", icon=":material/more_horiz:", width="stretch"):
                if st.button(
                    "删除",
                    icon=":material/delete:",
                    help="删除这个项目",
                    key=f"delete_recent_project_{project['id']}",
                ):
                    confirm_project_deletion(int(project["id"]), str(project["name"]))
    if not settings.competition_mode:
        st.space("small")
        st.page_link(settings_link, label="设置", icon=":material/settings:", width="stretch")
        st.caption("开发模式 · v0.24.0")

page.run()
