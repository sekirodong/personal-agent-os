"""P0-1 扫描项目识别技能。

读取 ``hermes/experience/projects/*.md``，用技能词表匹配，写入
``work_skills`` 与 ``skill_evidence``（evidence_type='project'），并输出
``logs/skill_scan_YYYYMMDD.json``。

用法::

    python agent_os/scan_project_skills.py
    python agent_os/scan_project_skills.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import date

try:  # 支持 python -m agent_os.xxx 与 python agent_os/xxx.py 两种跑法
    from . import common
except ImportError:  # pragma: no cover - 脚本方式运行
    import common  # type: ignore[no-redef]

TASK_NAME = "scan_project_skills"


def _sentence_with(text: str, needle: str, limit: int = 160) -> str:
    """取出包含 needle 的那一句，压成一行。"""
    for sentence in re.split(r"[。\n]", text):
        if needle.lower() in sentence.lower():
            clean = re.sub(r"\s+", " ", sentence).strip(" |*->`")
            return clean[:limit]
    return ""


def scan(dry_run: bool = False) -> dict:
    common.ensure_dirs()
    if not common.PROJECTS_DIR.exists():
        raise FileNotFoundError(f"项目目录不存在：{common.PROJECTS_DIR}")

    files = list(common.iter_files(common.PROJECTS_DIR, suffixes=(".md",)))
    conn = common.connect()
    started_at = time.perf_counter()

    payload: dict = {
        "task": TASK_NAME,
        "date": date.today().isoformat(),
        "projects_dir": str(common.PROJECTS_DIR),
        "files_scanned": [f.name for f in files],
        "skills_found": {},
        "new_evidence": 0,
        "files": {},
        "file_errors": {},
    }

    try:
        for path in files:
            savepoint = f"scan_file_{len(payload['files'])}"
            conn.execute(f"SAVEPOINT {savepoint}")
            try:
                text = common.read_text(path)
                hits = common.extract_skill_mentions(text)
                file_skills = sorted({name for name, _ in hits})
                file_new_evidence = 0

                for skill_name, needle in hits:
                    spec = common.SKILL_BY_NAME[skill_name]
                    skill_id = common.upsert_skill(conn, spec.name, spec.category)
                    inserted = common.add_evidence(
                        conn,
                        skill_id,
                        evidence_type="project",
                        title=path.stem,
                        description=_sentence_with(text, needle),
                        file_path=str(path.relative_to(common.ROOT)),
                        complexity=1,
                        quality=3,
                    )
                    file_new_evidence += int(inserted)
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                payload["files"][path.name] = file_skills
                payload["new_evidence"] += file_new_evidence
                for skill_name in file_skills:
                    payload["skills_found"][skill_name] = payload["skills_found"].get(skill_name, 0) + 1
            except Exception as exc:  # noqa: BLE001 - a bad note must not stop the scan
                conn.execute(f"ROLLBACK TO SAVEPOINT {savepoint}")
                conn.execute(f"RELEASE SAVEPOINT {savepoint}")
                payload["files"].pop(path.name, None)
                payload["file_errors"][str(path)] = f"{type(exc).__name__}: {exc}"

        if dry_run:
            conn.rollback()
        else:
            common.recompute_skill_counts(conn)

        payload["skills_found"] = dict(
            sorted(payload["skills_found"].items(), key=lambda kv: (-kv[1], kv[0]))
        )
        payload["skills_count"] = len(payload["skills_found"])
        payload["files_count"] = len(files)
        elapsed = time.perf_counter() - started_at
        payload["elapsed_seconds"] = round(elapsed, 3)
        common.ensure_dirs()
        log_path = common.LOGS_DIR / f"skill_scan_{date.today():%Y%m%d}.json"
        log_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        payload["log_file"] = str(log_path)

        if not dry_run:
            status = "partial" if payload["file_errors"] else "success"
            common.record_automation(conn, TASK_NAME, status, payload["files_count"], elapsed)

        print(f"✅ 扫描项目 {len(files)} 个，命中技能 {payload['skills_count']} 个，"
              f"新增证据 {payload['new_evidence']} 条")
        if payload["file_errors"]:
            print(f"⚠️ 有 {len(payload['file_errors'])} 个文件读取失败，已继续扫描其余文件")
        for name, count in list(payload["skills_found"].items())[:12]:
            print(f"   - {name:<20} 出现在 {count} 个项目")
        print(f"📄 日志：{log_path}")
        return payload

    except Exception as exc:  # noqa: BLE001 - 记录失败后原样抛出
        conn.rollback()
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="扫描项目文档识别技能关键词")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写库")
    args = parser.parse_args(argv)
    try:
        result = scan(dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    return 0 if result else 0


if __name__ == "__main__":
    raise SystemExit(main())
