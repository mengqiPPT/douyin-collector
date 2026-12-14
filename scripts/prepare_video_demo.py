"""为 10 分钟参赛录屏准备相互独立、可随时重置的演示数据库。"""

from __future__ import annotations

import argparse
import shutil
import sys
from datetime import datetime
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.db import ensure_demo_user, init_database
from src.node_workflow import submit_node_workspace
from src.project_workflow import create_project


DATA_DIR = PROJECT_ROOT / "data"
BACKUP_DIR = PROJECT_ROOT / "versions" / "video-demo-db-backups"
STAGE_DATABASES = {
    "start": DATA_DIR / "video_demo_start.db",
    "review": DATA_DIR / "video_demo_review.db",
}


def _backup_existing(path: Path) -> Path | None:
    if not path.exists():
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = BACKUP_DIR / f"{path.stem}_{timestamp}{path.suffix}"
    shutil.copy2(path, backup)
    return backup


def _reset_database(path: Path, *, force: bool) -> Path | None:
    if not path.exists():
        return None
    if not force:
        raise FileExistsError(
            f"{path} 已存在。若要重置，请增加 --force；旧文件会先备份。"
        )
    backup = _backup_existing(path)
    path.unlink()
    return backup


def _prepare_start(path: Path) -> dict[str, object]:
    init_database(path)
    user_id = ensure_demo_user(path, "录屏演示者")
    return {
        "stage": "start",
        "database": path,
        "user_id": user_id,
        "description": "空白建项场景：从自然对话开始创建项目并触发团队路线。",
    }


def _prepare_review(path: Path) -> dict[str, object]:
    init_database(path)
    user_id = ensure_demo_user(path, "录屏演示者")
    project_id = create_project(
        path,
        user_id,
        name="校园教材循环站",
        description=(
            "面向校内学生回收闲置教材，通过线上登记和线下自提完成再流转，"
            "解决毕业季教材浪费和买卖信息分散的问题。"
        ),
        member_count=3,
        location="湖北省武汉市",
        initial_node_key="team_governance",
    )
    first_submission = submit_node_workspace(
        path,
        user_id,
        project_id,
        "team_governance",
        decision="章程已确认",
        form_data={
            "member_inputs": "A、B、C三名成员共同完成项目，具体投入时间与阶段回报以后再定。",
            "roles_and_deliverables": (
                "A负责联系回收点并形成供应清单；B负责登记表和数据维护；"
                "C负责宣传、定价测试和线下交付，每周汇总一次完成情况。"
            ),
            "decision_rights": "重要事项大家商量决定。",
            "ownership_and_records": (
                "项目账号由B保管，文件进入共享目录；用户记录、宣传素材和阶段成果"
                "按日期归档，并记录每名成员的实际贡献。"
            ),
            "exit_mechanism": "成员退出时提前说一声。",
            "open_conflicts": "目前无重大分歧，计划一周后复核分工、投入时间和交付进度。",
        },
    )
    if first_submission["status"] != "待修改":
        raise RuntimeError("复盘场景没有生成预期的可修复扣分。")
    return {
        "stage": "review",
        "database": path,
        "user_id": user_id,
        "project_id": project_id,
        "revision": first_submission["revision"],
        "score": first_submission["final_score"],
        "description": "修订复盘场景：已保存一次存在三项可修复缺口的团队章程。",
    }


def prepare(stage: str, *, force: bool) -> list[dict[str, object]]:
    selected = list(STAGE_DATABASES) if stage == "all" else [stage]
    results: list[dict[str, object]] = []
    for name in selected:
        path = STAGE_DATABASES[name]
        backup = _reset_database(path, force=force)
        result = _prepare_start(path) if name == "start" else _prepare_review(path)
        result["backup"] = backup
        results.append(result)
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage",
        choices=("start", "review", "all"),
        default="all",
        help="start=空白建项；review=带一次待修订成果；all=同时准备两者。",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="重置已存在的演示数据库；执行前自动备份旧文件。",
    )
    args = parser.parse_args()
    try:
        results = prepare(args.stage, force=args.force)
    except FileExistsError as exc:
        raise SystemExit(str(exc)) from exc

    for result in results:
        print(f"[{result['stage']}] {result['description']}")
        print(f"数据库：{result['database']}")
        if result.get("score") is not None:
            print(f"预置第1版得分：{result['score']}，状态：待修改")
        if result.get("backup"):
            print(f"原数据库备份：{result['backup']}")


if __name__ == "__main__":
    main()
