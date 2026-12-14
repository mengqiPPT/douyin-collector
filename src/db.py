"""SQLite 数据层与初始化逻辑。"""

from __future__ import annotations

import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Iterable


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    learner_type TEXT NOT NULL DEFAULT '成人创业项目学习者',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS learning_record (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    current_task TEXT NOT NULL,
    learning_process TEXT NOT NULL,
    achievement TEXT NOT NULL,
    reflection TEXT NOT NULL,
    parsed_json TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL,
    evidence_type TEXT NOT NULL,
    content TEXT NOT NULL,
    ability TEXT NOT NULL,
    dimension TEXT NOT NULL,
    confidence REAL NOT NULL CHECK (confidence >= 0 AND confidence <= 1),
    source_excerpt TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (record_id) REFERENCES learning_record(id)
);

CREATE TABLE IF NOT EXISTS learning_state (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    record_id INTEGER NOT NULL,
    ability TEXT NOT NULL,
    level INTEGER NOT NULL CHECK (level BETWEEN 1 AND 3),
    score REAL NOT NULL CHECK (score >= 0 AND score <= 100),
    rationale TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (record_id) REFERENCES learning_record(id)
);

CREATE TABLE IF NOT EXISTS diagnosis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id INTEGER NOT NULL UNIQUE,
    strengths_json TEXT NOT NULL,
    gaps_json TEXT NOT NULL,
    analysis_json TEXT NOT NULL,
    suggestions_json TEXT NOT NULL,
    evidence_links_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (record_id) REFERENCES learning_record(id)
);

CREATE TABLE IF NOT EXISTS learning_path (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    diagnosis_id INTEGER NOT NULL,
    focus_ability TEXT NOT NULL,
    title TEXT NOT NULL,
    action_steps_json TEXT NOT NULL,
    expected_output TEXT NOT NULL,
    success_criteria_json TEXT NOT NULL,
    resource_ids_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待开始',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (diagnosis_id) REFERENCES diagnosis(id)
);

CREATE TABLE IF NOT EXISTS verification (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    previous_record_id INTEGER NOT NULL,
    current_record_id INTEGER NOT NULL,
    improvements_json TEXT NOT NULL,
    remaining_gaps_json TEXT NOT NULL,
    next_stage_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (previous_record_id) REFERENCES learning_record(id),
    FOREIGN KEY (current_record_id) REFERENCES learning_record(id)
);

CREATE TABLE IF NOT EXISTS report (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    record_id INTEGER NOT NULL,
    diagnosis_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    content_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (record_id) REFERENCES learning_record(id),
    FOREIGN KEY (diagnosis_id) REFERENCES diagnosis(id)
);

CREATE TABLE IF NOT EXISTS learning_roadmap (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    goal TEXT NOT NULL,
    current_situation TEXT NOT NULL,
    duration_weeks INTEGER NOT NULL CHECK (duration_weeks BETWEEN 5 AND 12),
    weekly_hours INTEGER NOT NULL CHECK (weekly_hours BETWEEN 1 AND 40),
    focus_ability TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '进行中',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS roadmap_milestone (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roadmap_id INTEGER NOT NULL,
    sequence INTEGER NOT NULL,
    stage TEXT NOT NULL,
    title TEXT NOT NULL,
    objective TEXT NOT NULL,
    week_start INTEGER NOT NULL,
    week_end INTEGER NOT NULL,
    expected_output TEXT NOT NULL,
    success_criteria_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待开始',
    completed_at TEXT,
    FOREIGN KEY (roadmap_id) REFERENCES learning_roadmap(id) ON DELETE CASCADE,
    UNIQUE (roadmap_id, sequence)
);

CREATE TABLE IF NOT EXISTS roadmap_task (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    milestone_id INTEGER NOT NULL,
    position INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    estimated_minutes INTEGER NOT NULL CHECK (estimated_minutes > 0),
    expected_output TEXT NOT NULL,
    success_criteria TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '待完成',
    completed_at TEXT,
    FOREIGN KEY (milestone_id) REFERENCES roadmap_milestone(id) ON DELETE CASCADE,
    UNIQUE (milestone_id, position)
);

CREATE TABLE IF NOT EXISTS route_option (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    roadmap_id INTEGER NOT NULL,
    milestone_id INTEGER NOT NULL,
    record_id INTEGER NOT NULL,
    option_key TEXT NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    workload TEXT NOT NULL,
    expected_output TEXT NOT NULL,
    reason TEXT NOT NULL,
    target_stage TEXT NOT NULL,
    target_ability TEXT NOT NULL,
    action_steps_json TEXT NOT NULL,
    recommended INTEGER NOT NULL DEFAULT 0 CHECK (recommended IN (0, 1)),
    selected INTEGER NOT NULL DEFAULT 0 CHECK (selected IN (0, 1)),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    selected_at TEXT,
    FOREIGN KEY (roadmap_id) REFERENCES learning_roadmap(id) ON DELETE CASCADE,
    FOREIGN KEY (milestone_id) REFERENCES roadmap_milestone(id) ON DELETE CASCADE,
    FOREIGN KEY (record_id) REFERENCES learning_record(id),
    UNIQUE (record_id, option_key)
);

CREATE TABLE IF NOT EXISTS professional_domain (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    domain_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS professional_source (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key TEXT NOT NULL UNIQUE,
    source_type TEXT NOT NULL CHECK (source_type IN ('著作', '法律法规', '官方指南', '研究资料')),
    title TEXT NOT NULL,
    authors TEXT NOT NULL,
    publisher TEXT NOT NULL,
    publication_year INTEGER,
    edition TEXT NOT NULL DEFAULT '',
    isbn TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL,
    jurisdiction TEXT NOT NULL DEFAULT '通用',
    effective_date TEXT,
    checked_at TEXT NOT NULL,
    copyright_note TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '有效' CHECK (status IN ('有效', '待复核', '已失效')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS professional_knowledge (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    knowledge_key TEXT NOT NULL UNIQUE,
    domain_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    knowledge_type TEXT NOT NULL,
    summary TEXT NOT NULL,
    application_guidance TEXT NOT NULL,
    caution TEXT NOT NULL DEFAULT '',
    source_locator TEXT NOT NULL DEFAULT '',
    jurisdiction TEXT NOT NULL DEFAULT '通用',
    valid_from TEXT,
    valid_to TEXT,
    review_status TEXT NOT NULL DEFAULT '已复核' CHECK (review_status IN ('已复核', '待复核', '已失效')),
    reviewed_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (domain_id) REFERENCES professional_domain(id),
    FOREIGN KEY (source_id) REFERENCES professional_source(id)
);

CREATE TABLE IF NOT EXISTS professional_tool (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    tool_key TEXT NOT NULL UNIQUE,
    domain_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    purpose TEXT NOT NULL,
    instructions_json TEXT NOT NULL,
    template_json TEXT NOT NULL,
    version TEXT NOT NULL DEFAULT '1.0',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (domain_id) REFERENCES professional_domain(id),
    FOREIGN KEY (source_id) REFERENCES professional_source(id)
);

CREATE TABLE IF NOT EXISTS journey_node_template (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    node_key TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    stage TEXT NOT NULL,
    decision_question TEXT NOT NULL,
    trigger_conditions_json TEXT NOT NULL,
    professional_output TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS node_knowledge_link (
    node_id INTEGER NOT NULL,
    knowledge_id INTEGER NOT NULL,
    role TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    required INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
    PRIMARY KEY (node_id, knowledge_id),
    FOREIGN KEY (node_id) REFERENCES journey_node_template(id) ON DELETE CASCADE,
    FOREIGN KEY (knowledge_id) REFERENCES professional_knowledge(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS node_tool_link (
    node_id INTEGER NOT NULL,
    tool_id INTEGER NOT NULL,
    sequence INTEGER NOT NULL,
    required INTEGER NOT NULL DEFAULT 1 CHECK (required IN (0, 1)),
    PRIMARY KEY (node_id, tool_id),
    FOREIGN KEY (node_id) REFERENCES journey_node_template(id) ON DELETE CASCADE,
    FOREIGN KEY (tool_id) REFERENCES professional_tool(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS professional_task_template (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_key TEXT NOT NULL UNIQUE,
    node_id INTEGER NOT NULL,
    title TEXT NOT NULL,
    instruction TEXT NOT NULL,
    expected_output TEXT NOT NULL,
    evidence_requirements_json TEXT NOT NULL,
    base_score INTEGER NOT NULL DEFAULT 10 CHECK (base_score > 0),
    next_node_rules_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '启用' CHECK (status IN ('启用', '停用')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (node_id) REFERENCES journey_node_template(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS task_deduction_rule (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id INTEGER NOT NULL,
    rule_key TEXT NOT NULL,
    title TEXT NOT NULL,
    condition_description TEXT NOT NULL,
    deduction_points INTEGER NOT NULL CHECK (deduction_points > 0),
    evidence_requirement TEXT NOT NULL,
    repair_guidance TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (task_id, rule_key),
    FOREIGN KEY (task_id) REFERENCES professional_task_template(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    member_count INTEGER NOT NULL CHECK (member_count BETWEEN 1 AND 99),
    location TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '进行中' CHECK (status IN ('进行中', '已完成', '已归档')),
    active_node_key TEXT NOT NULL DEFAULT 'organization_form_decision',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS guided_interview (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    project_id INTEGER,
    node_instance_id INTEGER,
    interview_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '进行中' CHECK (status IN ('进行中', '待确认', '已完成', '已放弃')),
    data_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS guided_interview_message (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    interview_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    mode TEXT NOT NULL DEFAULT '规则引导',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (interview_id) REFERENCES guided_interview(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_node_instance (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_key TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT '进行中' CHECK (status IN ('进行中', '已完成', '待开始')),
    decision_key TEXT,
    decision_title TEXT,
    rationale TEXT,
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    UNIQUE (project_id, node_key),
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_key) REFERENCES journey_node_template(node_key)
);

CREATE TABLE IF NOT EXISTS project_fact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER NOT NULL,
    fact_key TEXT NOT NULL,
    label TEXT NOT NULL,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (node_instance_id, fact_key),
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS professional_task_submission (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER NOT NULL,
    task_template_id INTEGER NOT NULL,
    selected_route TEXT NOT NULL,
    facts_summary TEXT NOT NULL,
    comparison TEXT NOT NULL,
    member_consensus TEXT NOT NULL,
    official_checks TEXT NOT NULL,
    risks_and_next_step TEXT NOT NULL,
    base_score INTEGER NOT NULL DEFAULT 10 CHECK (base_score > 0),
    deduction_points INTEGER NOT NULL DEFAULT 0 CHECK (deduction_points >= 0),
    final_score INTEGER NOT NULL CHECK (final_score >= 0),
    deductions_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('待修改', '已完成')),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE CASCADE,
    FOREIGN KEY (task_template_id) REFERENCES professional_task_template(id)
);

CREATE TABLE IF NOT EXISTS node_workspace (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER NOT NULL UNIQUE,
    form_data_json TEXT NOT NULL DEFAULT '{}',
    checklist_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS project_node_submission (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER NOT NULL,
    task_template_id INTEGER NOT NULL,
    decision TEXT NOT NULL,
    content_json TEXT NOT NULL,
    base_score INTEGER NOT NULL DEFAULT 10 CHECK (base_score > 0),
    deduction_points INTEGER NOT NULL DEFAULT 0 CHECK (deduction_points >= 0),
    final_score INTEGER NOT NULL CHECK (final_score >= 0),
    deductions_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL CHECK (status IN ('待修改', '已完成')),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    submitted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE CASCADE,
    FOREIGN KEY (task_template_id) REFERENCES professional_task_template(id)
);

CREATE TABLE IF NOT EXISTS agent_run (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER,
    trigger_type TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '运行中' CHECK (status IN ('运行中', '已完成', '失败')),
    execution_mode TEXT NOT NULL DEFAULT '离线专业模式',
    summary TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS agent_step (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL,
    agent_key TEXT NOT NULL,
    agent_name TEXT NOT NULL,
    sequence INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT '运行中' CHECK (status IN ('运行中', '已完成', '失败', '跳过')),
    input_summary TEXT NOT NULL DEFAULT '',
    output_summary TEXT NOT NULL DEFAULT '',
    started_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    completed_at TEXT,
    FOREIGN KEY (run_id) REFERENCES agent_run(id) ON DELETE CASCADE,
    UNIQUE (run_id, sequence)
);

CREATE TABLE IF NOT EXISTS conversation (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER,
    title TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '进行中' CHECK (status IN ('进行中', '已归档')),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS chat_message (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    run_id INTEGER,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant', 'system')),
    content TEXT NOT NULL,
    sources_json TEXT NOT NULL DEFAULT '[]',
    actions_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (conversation_id) REFERENCES conversation(id) ON DELETE CASCADE,
    FOREIGN KEY (run_id) REFERENCES agent_run(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS project_artifact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id INTEGER NOT NULL,
    node_instance_id INTEGER,
    source_message_id INTEGER,
    artifact_type TEXT NOT NULL,
    title TEXT NOT NULL,
    content_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT '草稿' CHECK (status IN ('草稿', '已提交', '已验证')),
    revision INTEGER NOT NULL DEFAULT 1 CHECK (revision > 0),
    score INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (project_id) REFERENCES project(id) ON DELETE CASCADE,
    FOREIGN KEY (node_instance_id) REFERENCES project_node_instance(id) ON DELETE SET NULL,
    FOREIGN KEY (source_message_id) REFERENCES chat_message(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS knowledge_plugin (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_key TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL,
    version TEXT NOT NULL,
    publisher TEXT NOT NULL,
    category TEXT NOT NULL,
    icon TEXT NOT NULL DEFAULT 'extension',
    minimum_card_count INTEGER NOT NULL DEFAULT 1000 CHECK (minimum_card_count > 0),
    status TEXT NOT NULL DEFAULT '已启用' CHECK (status IN ('已启用', '已停用')),
    manifest_hash TEXT NOT NULL,
    manifest_json TEXT NOT NULL,
    installed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS knowledge_plugin_source (
    plugin_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    PRIMARY KEY (plugin_id, source_id),
    FOREIGN KEY (plugin_id) REFERENCES knowledge_plugin(id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES professional_source(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS knowledge_plugin_node (
    plugin_id INTEGER NOT NULL,
    node_key TEXT NOT NULL,
    relevance INTEGER NOT NULL DEFAULT 100 CHECK (relevance BETWEEN 0 AND 100),
    PRIMARY KEY (plugin_id, node_key),
    FOREIGN KEY (plugin_id) REFERENCES knowledge_plugin(id) ON DELETE CASCADE,
    FOREIGN KEY (node_key) REFERENCES journey_node_template(node_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS knowledge_plugin_card (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    plugin_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    card_key TEXT NOT NULL UNIQUE,
    category TEXT NOT NULL,
    topic TEXT NOT NULL,
    scenario TEXT NOT NULL,
    lens TEXT NOT NULL,
    knowledge_type TEXT NOT NULL,
    title TEXT NOT NULL,
    summary TEXT NOT NULL,
    application_guidance TEXT NOT NULL,
    caution TEXT NOT NULL,
    source_locator TEXT NOT NULL,
    jurisdiction TEXT NOT NULL DEFAULT '通用',
    tags_json TEXT NOT NULL,
    node_keys_json TEXT NOT NULL,
    quality_score INTEGER NOT NULL CHECK (quality_score BETWEEN 0 AND 100),
    review_status TEXT NOT NULL DEFAULT '已复核' CHECK (review_status IN ('已复核', '待复核', '已失效')),
    reviewed_at TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (plugin_id) REFERENCES knowledge_plugin(id) ON DELETE CASCADE,
    FOREIGN KEY (source_id) REFERENCES professional_source(id)
);

CREATE INDEX IF NOT EXISTS idx_record_user ON learning_record(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_evidence_record ON evidence(record_id);
CREATE INDEX IF NOT EXISTS idx_state_user ON learning_state(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_path_user ON learning_path(user_id, status);
CREATE INDEX IF NOT EXISTS idx_roadmap_user ON learning_roadmap(user_id, status);
CREATE INDEX IF NOT EXISTS idx_milestone_roadmap ON roadmap_milestone(roadmap_id, sequence);
CREATE INDEX IF NOT EXISTS idx_roadmap_task_milestone ON roadmap_task(milestone_id, position);
CREATE INDEX IF NOT EXISTS idx_route_option_roadmap ON route_option(roadmap_id, record_id, selected);
CREATE INDEX IF NOT EXISTS idx_professional_knowledge_domain ON professional_knowledge(domain_id, review_status);
CREATE INDEX IF NOT EXISTS idx_professional_knowledge_source ON professional_knowledge(source_id);
CREATE INDEX IF NOT EXISTS idx_task_template_node ON professional_task_template(node_id, status);
CREATE INDEX IF NOT EXISTS idx_node_knowledge_sequence ON node_knowledge_link(node_id, sequence);
CREATE INDEX IF NOT EXISTS idx_node_tool_sequence ON node_tool_link(node_id, sequence);
CREATE INDEX IF NOT EXISTS idx_project_user ON project(user_id, status, updated_at);
CREATE INDEX IF NOT EXISTS idx_guided_interview_user ON guided_interview(user_id, interview_type, status, updated_at);
CREATE INDEX IF NOT EXISTS idx_guided_message_interview ON guided_interview_message(interview_id, created_at);
CREATE INDEX IF NOT EXISTS idx_project_node_project ON project_node_instance(project_id, sequence);
CREATE INDEX IF NOT EXISTS idx_project_fact_node ON project_fact(node_instance_id, fact_key);
CREATE INDEX IF NOT EXISTS idx_submission_project ON professional_task_submission(project_id, submitted_at);
CREATE INDEX IF NOT EXISTS idx_generic_submission_node ON project_node_submission(node_instance_id, revision);
CREATE INDEX IF NOT EXISTS idx_agent_run_project ON agent_run(project_id, started_at);
CREATE INDEX IF NOT EXISTS idx_agent_step_run ON agent_step(run_id, sequence);
CREATE INDEX IF NOT EXISTS idx_conversation_project ON conversation(project_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_chat_message_conversation ON chat_message(conversation_id, created_at);
CREATE INDEX IF NOT EXISTS idx_artifact_project ON project_artifact(project_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_knowledge_plugin_status ON knowledge_plugin(status, category);
CREATE INDEX IF NOT EXISTS idx_plugin_card_plugin ON knowledge_plugin_card(plugin_id, review_status);
CREATE INDEX IF NOT EXISTS idx_plugin_card_category ON knowledge_plugin_card(plugin_id, category, topic);
CREATE INDEX IF NOT EXISTS idx_plugin_card_title ON knowledge_plugin_card(title);
CREATE UNIQUE INDEX IF NOT EXISTS idx_active_roadmap_user
ON learning_roadmap(user_id) WHERE status = '进行中';
"""


REQUIRED_TABLES = {
    "user",
    "learning_record",
    "evidence",
    "learning_state",
    "diagnosis",
    "learning_path",
    "verification",
    "report",
    "learning_roadmap",
    "roadmap_milestone",
    "roadmap_task",
    "route_option",
    "professional_domain",
    "professional_source",
    "professional_knowledge",
    "professional_tool",
    "journey_node_template",
    "node_knowledge_link",
    "node_tool_link",
    "professional_task_template",
    "task_deduction_rule",
    "project",
    "guided_interview",
    "guided_interview_message",
    "project_node_instance",
    "project_fact",
    "professional_task_submission",
    "node_workspace",
    "project_node_submission",
    "agent_run",
    "agent_step",
    "conversation",
    "chat_message",
    "project_artifact",
    "knowledge_plugin",
    "knowledge_plugin_source",
    "knowledge_plugin_node",
    "knowledge_plugin_card",
}


def connect(database_path: str | Path) -> sqlite3.Connection:
    path = Path(database_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_database(database_path: str | Path) -> None:
    with closing(connect(database_path)) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(SCHEMA)
        connection.commit()
    from src.professional_kb import seed_professional_knowledge_base
    from src.knowledge_plugins import install_builtin_knowledge_plugins

    seed_professional_knowledge_base(database_path)
    install_builtin_knowledge_plugins(database_path)


def list_tables(database_path: str | Path) -> set[str]:
    with closing(connect(database_path)) as connection:
        rows = connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
    return {row["name"] for row in rows}


def ensure_demo_user(database_path: str | Path, name: str = "学习者一号") -> int:
    with closing(connect(database_path)) as connection:
        existing = connection.execute("SELECT id FROM user ORDER BY id LIMIT 1").fetchone()
        if existing:
            return int(existing["id"])
        cursor = connection.execute("INSERT INTO user(name) VALUES (?)", (name,))
        connection.commit()
        return int(cursor.lastrowid)


def create_session_user(database_path: str | Path) -> int:
    """Create a separate learner record for each public demo browser session."""
    with closing(connect(database_path)) as connection:
        cursor = connection.execute("INSERT INTO user(name) VALUES (?)", ("访客",))
        connection.commit()
        return int(cursor.lastrowid)


def fetch_all(connection: sqlite3.Connection, query: str, params: Iterable[object] = ()) -> list[dict]:
    return [dict(row) for row in connection.execute(query, tuple(params)).fetchall()]
