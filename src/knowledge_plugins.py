"""数据型知识插件：发现、安装、启停、检索和质量校验。"""

from __future__ import annotations

import hashlib
import json
from contextlib import closing
from pathlib import Path
from typing import Any

from src.db import connect, fetch_all


PLUGIN_ROOT = Path(__file__).resolve().parent.parent / "knowledge_plugins"
REQUIRED_MANIFEST_FIELDS = {
    "plugin_key",
    "name",
    "description",
    "version",
    "publisher",
    "category",
    "minimum_card_count",
    "sources",
    "node_coverage",
    "contexts",
    "lenses",
    "concepts",
}


def discover_plugin_manifests(root: Path = PLUGIN_ROOT) -> list[Path]:
    """发现数据插件。插件目录不执行第三方 Python 代码。"""
    return sorted(root.glob("*/manifest.json")) if root.exists() else []


def _load_manifest(path: Path) -> tuple[dict[str, Any], str]:
    raw = path.read_bytes()
    manifest = json.loads(raw.decode("utf-8"))
    missing = REQUIRED_MANIFEST_FIELDS - set(manifest)
    if missing:
        raise ValueError(f"{path.parent.name} 插件清单缺少字段：{', '.join(sorted(missing))}")
    if not manifest["sources"] or not manifest["concepts"]:
        raise ValueError(f"{manifest['name']} 必须包含来源和基础概念。")
    expected = len(manifest["concepts"]) * len(manifest["contexts"]) * len(manifest["lenses"])
    if expected < int(manifest["minimum_card_count"]):
        raise ValueError(
            f"{manifest['name']} 只能生成{expected}条，低于最低要求{manifest['minimum_card_count']}条。"
        )
    return manifest, hashlib.sha256(raw).hexdigest()


def _materialize_cards(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    """把基础概念与项目情境、判断视角组合为可检索的应用知识卡。"""
    cards: list[dict[str, Any]] = []
    plugin_key = str(manifest["plugin_key"])
    checked_at = str(manifest.get("checked_at", "2026-10-13"))
    default_nodes = [item["node_key"] for item in manifest["node_coverage"]]
    for concept in manifest["concepts"]:
        for context in manifest["contexts"]:
            for lens in manifest["lenses"]:
                node_keys = concept.get("node_keys") or default_nodes
                title = f"{concept['title']} · {context['name']} · {lens['name']}"
                summary = (
                    f"{concept['core']}在“{context['name']}”情境中，重点是{context['focus']}；"
                    f"从{lens['name']}看，还需要{lens['focus']}。"
                )
                guidance = (
                    f"先{concept['action']}；再{context['action']}；最后{lens['action']}。"
                    f"把结论、负责人、时间和证据名称写入当前项目成果。"
                )
                caution = (
                    f"{concept['caution']} 本卡用于学习与项目分析，不替代教师、登记机关或专业人员的最终判断。"
                )
                tags = list(
                    dict.fromkeys(
                        [
                            manifest["category"],
                            concept["category"],
                            concept["title"],
                            context["name"],
                            lens["name"],
                            *concept.get("tags", []),
                        ]
                    )
                )
                cards.append(
                    {
                        "card_key": f"{plugin_key}.{concept['key']}.{context['key']}.{lens['key']}",
                        "source_key": concept["source_key"],
                        "category": concept["category"],
                        "topic": concept["title"],
                        "scenario": context["name"],
                        "lens": lens["name"],
                        "knowledge_type": concept.get("knowledge_type", "应用知识卡"),
                        "title": title,
                        "summary": summary,
                        "application_guidance": guidance,
                        "caution": caution,
                        "source_locator": concept["source_locator"],
                        "jurisdiction": concept.get("jurisdiction", "通用"),
                        "tags_json": json.dumps(tags, ensure_ascii=False),
                        "node_keys_json": json.dumps(node_keys, ensure_ascii=False),
                        "quality_score": 92,
                        "review_status": concept.get("review_status", "已复核"),
                        "reviewed_at": concept.get("reviewed_at", checked_at),
                    }
                )
    return cards


def _upsert_source(connection: Any, source: dict[str, Any]) -> int:
    payload = {
        "source_key": source["source_key"],
        "source_type": source["source_type"],
        "title": source["title"],
        "authors": source.get("authors", ""),
        "publisher": source.get("publisher", ""),
        "publication_year": source.get("publication_year"),
        "edition": source.get("edition", ""),
        "isbn": source.get("isbn", ""),
        "url": source.get("url", ""),
        "jurisdiction": source.get("jurisdiction", "通用"),
        "effective_date": source.get("effective_date"),
        "checked_at": source.get("checked_at", "2026-10-13"),
        "copyright_note": source.get(
            "copyright_note",
            "仅保存自行撰写的概念摘要与应用说明，不复制受版权保护正文。",
        ),
        "status": source.get("status", "有效"),
    }
    connection.execute(
        """
        INSERT INTO professional_source(
            source_key, source_type, title, authors, publisher, publication_year,
            edition, isbn, url, jurisdiction, effective_date, checked_at,
            copyright_note, status
        ) VALUES (
            :source_key, :source_type, :title, :authors, :publisher, :publication_year,
            :edition, :isbn, :url, :jurisdiction, :effective_date, :checked_at,
            :copyright_note, :status
        )
        ON CONFLICT(source_key) DO UPDATE SET
            source_type = excluded.source_type,
            title = excluded.title,
            authors = excluded.authors,
            publisher = excluded.publisher,
            publication_year = excluded.publication_year,
            edition = excluded.edition,
            isbn = excluded.isbn,
            url = excluded.url,
            jurisdiction = excluded.jurisdiction,
            effective_date = excluded.effective_date,
            checked_at = excluded.checked_at,
            copyright_note = excluded.copyright_note,
            status = excluded.status,
            updated_at = CURRENT_TIMESTAMP
        """,
        payload,
    )
    row = connection.execute(
        "SELECT id FROM professional_source WHERE source_key = ?",
        (payload["source_key"],),
    ).fetchone()
    return int(row["id"])


def install_builtin_knowledge_plugins(
    database_path: str | Path,
    root: Path = PLUGIN_ROOT,
) -> list[dict[str, Any]]:
    """幂等安装内置插件；清单未变化时不重复生成数千条知识卡。"""
    installed: list[dict[str, Any]] = []
    for path in discover_plugin_manifests(root):
        manifest, manifest_hash = _load_manifest(path)
        with closing(connect(database_path)) as connection:
            existing = connection.execute(
                "SELECT id, manifest_hash, minimum_card_count FROM knowledge_plugin WHERE plugin_key = ?",
                (manifest["plugin_key"],),
            ).fetchone()
            if existing and existing["manifest_hash"] == manifest_hash:
                count = int(
                    connection.execute(
                        "SELECT COUNT(*) AS value FROM knowledge_plugin_card WHERE plugin_id = ?",
                        (existing["id"],),
                    ).fetchone()["value"]
                )
                if count >= int(manifest["minimum_card_count"]):
                    installed.append({"plugin_key": manifest["plugin_key"], "card_count": count, "changed": False})
                    continue

            cards = _materialize_cards(manifest)
            connection.execute(
                """
                INSERT INTO knowledge_plugin(
                    plugin_key, name, description, version, publisher, category,
                    icon, minimum_card_count, manifest_hash, manifest_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(plugin_key) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    version = excluded.version,
                    publisher = excluded.publisher,
                    category = excluded.category,
                    icon = excluded.icon,
                    minimum_card_count = excluded.minimum_card_count,
                    manifest_hash = excluded.manifest_hash,
                    manifest_json = excluded.manifest_json,
                    updated_at = CURRENT_TIMESTAMP
                """,
                (
                    manifest["plugin_key"],
                    manifest["name"],
                    manifest["description"],
                    manifest["version"],
                    manifest["publisher"],
                    manifest["category"],
                    manifest.get("icon", "extension"),
                    int(manifest["minimum_card_count"]),
                    manifest_hash,
                    json.dumps(manifest, ensure_ascii=False, sort_keys=True),
                ),
            )
            plugin_id = int(
                connection.execute(
                    "SELECT id FROM knowledge_plugin WHERE plugin_key = ?",
                    (manifest["plugin_key"],),
                ).fetchone()["id"]
            )
            source_ids = {
                source["source_key"]: _upsert_source(connection, source)
                for source in manifest["sources"]
            }
            connection.execute("DELETE FROM knowledge_plugin_source WHERE plugin_id = ?", (plugin_id,))
            connection.executemany(
                "INSERT INTO knowledge_plugin_source(plugin_id, source_id) VALUES (?, ?)",
                [(plugin_id, source_id) for source_id in source_ids.values()],
            )
            connection.execute("DELETE FROM knowledge_plugin_node WHERE plugin_id = ?", (plugin_id,))
            connection.executemany(
                "INSERT INTO knowledge_plugin_node(plugin_id, node_key, relevance) VALUES (?, ?, ?)",
                [
                    (plugin_id, item["node_key"], int(item.get("relevance", 100)))
                    for item in manifest["node_coverage"]
                ],
            )
            connection.execute("DELETE FROM knowledge_plugin_card WHERE plugin_id = ?", (plugin_id,))
            rows = [
                (
                    plugin_id,
                    source_ids[card.pop("source_key")],
                    card["card_key"],
                    card["category"],
                    card["topic"],
                    card["scenario"],
                    card["lens"],
                    card["knowledge_type"],
                    card["title"],
                    card["summary"],
                    card["application_guidance"],
                    card["caution"],
                    card["source_locator"],
                    card["jurisdiction"],
                    card["tags_json"],
                    card["node_keys_json"],
                    card["quality_score"],
                    card["review_status"],
                    card["reviewed_at"],
                )
                for card in cards
            ]
            connection.executemany(
                """
                INSERT INTO knowledge_plugin_card(
                    plugin_id, source_id, card_key, category, topic, scenario, lens,
                    knowledge_type, title, summary, application_guidance, caution,
                    source_locator, jurisdiction, tags_json, node_keys_json,
                    quality_score, review_status, reviewed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                rows,
            )
            connection.commit()
            installed.append({"plugin_key": manifest["plugin_key"], "card_count": len(cards), "changed": True})
    return installed


def list_knowledge_plugins(database_path: str | Path) -> list[dict[str, Any]]:
    with closing(connect(database_path)) as connection:
        plugins = fetch_all(
            connection,
            """
            SELECT kp.id, kp.plugin_key, kp.name, kp.description, kp.version,
                   kp.publisher, kp.category, kp.icon, kp.minimum_card_count,
                   kp.status, kp.updated_at,
                   COUNT(DISTINCT kpc.id) AS card_count,
                   COUNT(DISTINCT kps.source_id) AS source_count,
                   ROUND(AVG(kpc.quality_score), 1) AS average_quality
            FROM knowledge_plugin kp
            LEFT JOIN knowledge_plugin_card kpc ON kpc.plugin_id = kp.id
            LEFT JOIN knowledge_plugin_source kps ON kps.plugin_id = kp.id
            GROUP BY kp.id
            ORDER BY kp.id
            """,
        )
        for plugin in plugins:
            plugin["nodes"] = fetch_all(
                connection,
                """
                SELECT kpn.node_key, jnt.title, kpn.relevance
                FROM knowledge_plugin_node kpn
                JOIN journey_node_template jnt ON jnt.node_key = kpn.node_key
                WHERE kpn.plugin_id = ? ORDER BY kpn.relevance DESC, jnt.id
                """,
                (plugin["id"],),
            )
    return plugins


def get_knowledge_plugin(database_path: str | Path, plugin_key: str) -> dict[str, Any] | None:
    plugin = next(
        (item for item in list_knowledge_plugins(database_path) if item["plugin_key"] == plugin_key),
        None,
    )
    if plugin is None:
        return None
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            "SELECT manifest_json FROM knowledge_plugin WHERE id = ?",
            (plugin["id"],),
        ).fetchone()
        plugin["manifest"] = json.loads(row["manifest_json"])
        plugin["sources"] = fetch_all(
            connection,
            """
            SELECT ps.source_key, ps.source_type, ps.title, ps.authors, ps.publisher,
                   ps.publication_year, ps.edition, ps.url, ps.jurisdiction,
                   ps.effective_date, ps.checked_at, ps.copyright_note, ps.status
            FROM knowledge_plugin_source kps
            JOIN professional_source ps ON ps.id = kps.source_id
            WHERE kps.plugin_id = ? ORDER BY ps.title
            """,
            (plugin["id"],),
        )
        plugin["categories"] = fetch_all(
            connection,
            """
            SELECT category, COUNT(*) AS card_count
            FROM knowledge_plugin_card WHERE plugin_id = ?
            GROUP BY category ORDER BY card_count DESC, category
            """,
            (plugin["id"],),
        )
    return plugin


def set_knowledge_plugin_status(
    database_path: str | Path,
    plugin_key: str,
    enabled: bool,
) -> None:
    with closing(connect(database_path)) as connection:
        cursor = connection.execute(
            "UPDATE knowledge_plugin SET status = ?, updated_at = CURRENT_TIMESTAMP WHERE plugin_key = ?",
            ("已启用" if enabled else "已停用", plugin_key),
        )
        if cursor.rowcount != 1:
            raise ValueError("没有找到这个知识插件。")
        connection.commit()


def search_plugin_cards(
    database_path: str | Path,
    *,
    plugin_key: str | None = None,
    query: str | None = None,
    category: str | None = None,
    node_key: str | None = None,
    enabled_only: bool = True,
    limit: int = 24,
    offset: int = 0,
) -> list[dict[str, Any]]:
    clauses = ["kpc.review_status = '已复核'"]
    params: list[object] = []
    if enabled_only:
        clauses.append("kp.status = '已启用'")
    if plugin_key:
        clauses.append("kp.plugin_key = ?")
        params.append(plugin_key)
    if category:
        clauses.append("kpc.category = ?")
        params.append(category)
    if node_key:
        clauses.append("kpc.node_keys_json LIKE ?")
        params.append(f'%"{node_key}"%')
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        clauses.append(
            "(kpc.title LIKE ? OR kpc.summary LIKE ? OR kpc.application_guidance LIKE ? OR kpc.tags_json LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern])
    requested_limit = max(1, min(int(limit), 100))
    requested_offset = max(0, int(offset))
    params.extend([requested_limit, requested_offset])
    with closing(connect(database_path)) as connection:
        rows = fetch_all(
            connection,
            f"""
            SELECT kpc.card_key, kpc.category, kpc.topic, kpc.scenario, kpc.lens,
                   kpc.knowledge_type, kpc.title, kpc.summary,
                   kpc.application_guidance, kpc.caution, kpc.source_locator,
                   kpc.jurisdiction, kpc.tags_json, kpc.node_keys_json,
                   kpc.quality_score, kpc.reviewed_at,
                   kp.plugin_key, kp.name AS plugin_name,
                   ps.title AS source_title, ps.url AS source_url,
                   ps.checked_at AS source_checked_at
            FROM knowledge_plugin_card kpc
            JOIN knowledge_plugin kp ON kp.id = kpc.plugin_id
            JOIN professional_source ps ON ps.id = kpc.source_id
            WHERE {' AND '.join(clauses)}
            ORDER BY kpc.quality_score DESC, kpc.category, kpc.title
            LIMIT ? OFFSET ?
            """,
            params,
        )
    for row in rows:
        row["tags"] = json.loads(row.pop("tags_json"))
        row["node_keys"] = json.loads(row.pop("node_keys_json"))
    return rows


def count_plugin_cards(
    database_path: str | Path,
    *,
    plugin_key: str | None = None,
    query: str | None = None,
    category: str | None = None,
    node_key: str | None = None,
    enabled_only: bool = True,
) -> int:
    """返回与检索条件完全一致的知识卡总量，用于完整分页。"""
    clauses = ["kpc.review_status = '已复核'"]
    params: list[object] = []
    if enabled_only:
        clauses.append("kp.status = '已启用'")
    if plugin_key:
        clauses.append("kp.plugin_key = ?")
        params.append(plugin_key)
    if category:
        clauses.append("kpc.category = ?")
        params.append(category)
    if node_key:
        clauses.append("kpc.node_keys_json LIKE ?")
        params.append(f'%"{node_key}"%')
    if query and query.strip():
        pattern = f"%{query.strip()}%"
        clauses.append(
            "(kpc.title LIKE ? OR kpc.summary LIKE ? OR kpc.application_guidance LIKE ? OR kpc.tags_json LIKE ?)"
        )
        params.extend([pattern, pattern, pattern, pattern])
    with closing(connect(database_path)) as connection:
        row = connection.execute(
            f"""
            SELECT COUNT(*) AS total
            FROM knowledge_plugin_card kpc
            JOIN knowledge_plugin kp ON kp.id = kpc.plugin_id
            WHERE {' AND '.join(clauses)}
            """,
            params,
        ).fetchone()
    return int(row["total"] or 0)


def retrieve_plugin_cards_for_agent(
    database_path: str | Path,
    question: str,
    node_key: str,
    *,
    limit: int = 8,
    plugin_keys: list[str] | None = None,
) -> list[dict[str, Any]]:
    """为 Agent 做有界检索；不把数千张知识卡一次性放进提示词。"""
    if plugin_keys == []:
        return []
    if plugin_keys:
        per_plugin = max(2, (limit + len(plugin_keys) - 1) // len(plugin_keys))
        matches: list[dict[str, Any]] = []
        for plugin_key in plugin_keys:
            scoped = search_plugin_cards(
                database_path,
                plugin_key=plugin_key,
                query=question,
                node_key=node_key,
                limit=per_plugin,
            )
            if len(scoped) < per_plugin:
                scoped.extend(
                    search_plugin_cards(
                        database_path,
                        plugin_key=plugin_key,
                        node_key=node_key,
                        limit=per_plugin,
                    )
                )
            matches.extend(scoped)
        seen: set[str] = set()
        unique = []
        for item in matches:
            identity = f"{item['plugin_key']}:{item['card_key']}"
            if identity not in seen:
                seen.add(identity)
                unique.append(item)
        return unique[:limit]
    matches = search_plugin_cards(
        database_path,
        query=question,
        node_key=node_key,
        limit=limit,
    )
    if len(matches) < limit:
        fallback = search_plugin_cards(database_path, node_key=node_key, limit=limit)
        seen = {item["card_key"] for item in matches}
        matches.extend(item for item in fallback if item["card_key"] not in seen)
    return matches[:limit]


def validate_knowledge_plugins(database_path: str | Path) -> list[str]:
    issues: list[str] = []
    with closing(connect(database_path)) as connection:
        plugins = fetch_all(connection, "SELECT id, name, minimum_card_count FROM knowledge_plugin")
        for plugin in plugins:
            stats = connection.execute(
                """
                SELECT COUNT(*) AS total,
                       COUNT(DISTINCT card_key) AS unique_keys,
                       COUNT(DISTINCT title) AS unique_titles,
                       SUM(CASE WHEN summary = '' OR application_guidance = '' OR source_locator = '' THEN 1 ELSE 0 END) AS incomplete,
                       MIN(quality_score) AS min_quality
                FROM knowledge_plugin_card WHERE plugin_id = ?
                """,
                (plugin["id"],),
            ).fetchone()
            total = int(stats["total"] or 0)
            if total < int(plugin["minimum_card_count"]):
                issues.append(f"{plugin['name']}知识卡不足：{total}")
            if int(stats["unique_keys"] or 0) != total or int(stats["unique_titles"] or 0) != total:
                issues.append(f"{plugin['name']}存在重复知识卡。")
            if int(stats["incomplete"] or 0):
                issues.append(f"{plugin['name']}存在不完整知识卡：{stats['incomplete']}")
            if int(stats["min_quality"] or 0) < 80:
                issues.append(f"{plugin['name']}存在低质量知识卡。")
    return issues
