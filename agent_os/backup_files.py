"""P0-5 备份关键文件。

打包到 ``backups/backup_YYYYMMDD_HHMMSS.tar.gz``，默认包含：

- ``agent_os.db``（用 SQLite 在线备份，避免锁库）
- ``hermes/*.md``（简历等）、``hermes/experience/``（项目报告）
- ``hermes/repos/vault/.obsidian/workspace.json``（若存在）
- ``hermes/repos/vault_index.json``（知识库索引）
- ``reports/``（各类报告）
- ``agent_os/*.py``、``tasks_mvp.sql``（脚本本身）

默认保留全部备份；只有显式传入 ``--keep`` 时才清理旧归档。

用法::

    python agent_os/backup_files.py
    python agent_os/backup_files.py --keep 12 --out D:/backups
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tarfile
from datetime import date, datetime
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "backup_files"


def _snapshot_db(dest: Path) -> None:
    """用 SQLite backup API 做一致性快照。"""
    src = sqlite3.connect(common.DB_PATH)
    try:
        dst = sqlite3.connect(dest)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _collect_files() -> list[Path]:
    files: list[Path] = []
    hermes = common.ROOT / "hermes"
    if hermes.exists():
        files += [p for p in hermes.glob("*.md") if p.is_file()]
        experience = hermes / "experience"
        if experience.exists():
            files += [
                p for p in experience.rglob("*")
                if p.is_file()
                and not any(part in common.SKIP_DIR_NAMES for part in p.relative_to(experience).parts[:-1])
            ]
    if common.VAULT_INDEX.exists():
        files.append(common.VAULT_INDEX)
    if common.WORKSPACE_FILE.exists():
        files.append(common.WORKSPACE_FILE)
    if common.REPORTS_DIR.exists():
        files += [p for p in common.REPORTS_DIR.glob("*.md") if p.is_file()]
    files += [p for p in (common.ROOT / "agent_os").glob("*.py")]
    if common.SCHEMA_PATH.exists():
        files.append(common.SCHEMA_PATH)
    # 去重 + 只保留存在的文件
    unique: list[Path] = []
    seen: set[str] = set()
    for path in files:
        key = str(path.resolve()).lower()
        if key not in seen and path.is_file():
            seen.add(key)
            unique.append(path)
    return unique


def backup(out_dir: Path, keep: int | None = None) -> dict:
    if keep is not None and keep < 1:
        raise ValueError("keep 必须大于等于 1；不传时不会删除旧备份")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    archive = out_dir / f"backup_{stamp}.tar.gz"

    db_snapshot = out_dir / f".agent_os_{stamp}.db"
    entries: list[str] = []

    try:
        with common.Timer() as timer:
            if common.DB_PATH.exists():
                _snapshot_db(db_snapshot)

            with tarfile.open(archive, "w:gz") as tar:
                for path in _collect_files():
                    arcname = path.relative_to(common.ROOT).as_posix()
                    tar.add(path, arcname=arcname)
                    entries.append(arcname)
                if db_snapshot.exists():
                    tar.add(db_snapshot, arcname="agent_os.db")
                    entries.append("agent_os.db")
    except Exception:
        archive.unlink(missing_ok=True)
        raise
    finally:
        db_snapshot.unlink(missing_ok=True)

    # Retention is opt-in so a normal backup never deletes older user data.
    removed: list[str] = []
    if keep is not None:
        existing = sorted(out_dir.glob("backup_*.tar.gz"), key=lambda p: p.stat().st_mtime, reverse=True)
        for stale in existing[keep:]:
            removed.append(stale.name)
            stale.unlink(missing_ok=True)

    size = archive.stat().st_size if archive.exists() else 0
    return {
        "archive": str(archive),
        "size_bytes": size,
        "size_human": common.human_size(size),
        "entries": entries,
        "files": len(entries),
        "removed_old": removed,
        "elapsed_seconds": round(timer.elapsed, 3),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="备份简历/数据库/报告到 tar.gz")
    parser.add_argument("--out", default=None, help="输出目录（默认 backups/）")
    parser.add_argument("--keep", type=int, default=None, help="显式清理旧备份并只保留最近 N 份（默认不清理）")
    args = parser.parse_args(argv)

    out_dir = Path(args.out) if args.out else common.BACKUPS_DIR
    conn = common.connect()
    try:
        result = backup(out_dir, keep=args.keep)
    except Exception as exc:  # noqa: BLE001
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        print(f"❌ 备份失败：{exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    payload = {"task": TASK_NAME, "date": date.today().isoformat(), **result}
    common.ensure_dirs()
    log_path = common.LOGS_DIR / f"backup_{date.today():%Y%m%d}.log"
    with log_path.open("a", encoding="utf-8") as stream:
        stream.write(
            f"{datetime.now().isoformat(timespec='seconds')} "
            f"archive={result['archive']} size={result['size_bytes']} files={result['files']}\n"
        )
        for entry in result["entries"]:
            stream.write(f"  - {entry}\n")
        if result["removed_old"]:
            stream.write(f"  removed_old={json.dumps(result['removed_old'], ensure_ascii=False)}\n")
    conn = common.connect()
    try:
        common.record_automation(conn, TASK_NAME, "success", result["files"], result["elapsed_seconds"])
    finally:
        conn.close()

    print(f"✅ 备份完成：{result['archive']}（{result['size_human']}，{result['files']} 个文件）")
    if result["removed_old"]:
        print(f"🧹 已清理旧备份：{', '.join(result['removed_old'])}")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
