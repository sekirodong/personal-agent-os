"""P0-3 从简历提取技能导入数据库。

解析 ``hermes/周泽东_AI开发实习_简历.md`` 的「技术能力」表格与「个人简介」，
把识别到的技能写入 ``work_skills``，证据类型记为 ``resume``。

用法::

    python agent_os/import_resume_skills.py
    python agent_os/import_resume_skills.py --dry-run
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from datetime import date
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "import_resume_skills"

TABLE_ROW_RE = re.compile(r"^\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$")
HEADING_RE = re.compile(r"^#{1,6}\s*(.+?)\s*#*\s*$")


def _skill_section_lines(text: str) -> list[tuple[str, str]]:
    """读取技能小节中的 Markdown 表格行、列表项和普通文本行。"""
    lines = text.splitlines()
    start: int | None = None
    for idx, line in enumerate(lines):
        match = HEADING_RE.match(line.strip())
        if not match:
            continue
        heading = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]", "", match.group(1)).lower()
        if any(word in heading for word in ("技能", "技术能力", "技术栈", "skill", "stack")):
            start = idx + 1
            break
    if start is None:
        return []

    result: list[tuple[str, str]] = []
    for raw in lines[start:]:
        if re.match(r"^#{1,6}\s", raw):
            break
        line = raw.strip()
        if not line or set(line) <= {"-", ":", "|", " "}:
            continue
        table = TABLE_ROW_RE.match(line)
        if table:
            label, value = (part.strip() for part in table.groups())
            if label.lower() in {"方向", "技能", "类别", "category", "skill"}:
                continue
            result.append((label, value))
            continue
        line = re.sub(r"^(?:[-*+]\s+|\d+[.)、]\s+)", "", line)
        if line.startswith("|"):
            continue
        if ":" in line or "：" in line:
            label, value = re.split(r"[:：]", line, maxsplit=1)
            result.append((label.strip(), value.strip()))
        else:
            result.append(("技能清单", line))
    return result


def _summary_block(text: str) -> str:
    section = re.search(r"^##\s*个人简介\s*$(.*?)(?=^##\s|\Z)", text, re.MULTILINE | re.DOTALL)
    return section.group(1).strip() if section else ""


def import_resume(resume: Path, dry_run: bool = False) -> dict:
    if not resume.exists():
        raise FileNotFoundError(f"简历不存在：{resume}")
    text = common.read_text(resume)
    conn = common.connect()
    started_at = time.perf_counter()

    payload: dict = {
        "task": TASK_NAME,
        "date": date.today().isoformat(),
        "resume": str(resume),
        "rows": {},
        "skills": {},
        "unmatched": {},
        "new_evidence": 0,
    }

    try:
        for label, cell in _skill_section_lines(text):
            items = [item.strip(" ·*`•") for item in re.split(r"[、,，;；/|]", cell) if item.strip()]
            payload["rows"][label] = items
            for item in items:
                specs = common.find_skills(item)
                if not specs:
                    payload["unmatched"].setdefault(label, []).append(item)
                    continue
                for spec in specs:
                    skill_id = common.upsert_skill(conn, spec.name, spec.category)
                    inserted = common.add_evidence(
                        conn,
                        skill_id,
                        evidence_type="resume",
                        title=f"简历·技术能力·{label}",
                        description=item,
                        file_path=str(resume.relative_to(common.ROOT)),
                        quality=4,
                    )
                    payload["new_evidence"] += int(inserted)
                    payload["skills"][spec.name] = payload["skills"].get(spec.name, 0) + 1

        summary = _summary_block(text) if not payload["rows"] else ""
        if summary:
            for spec in common.find_skills(summary):
                skill_id = common.upsert_skill(conn, spec.name, spec.category)
                inserted = common.add_evidence(
                    conn,
                    skill_id,
                    evidence_type="resume",
                    title="简历·个人简介",
                    description=re.sub(r"\s+", " ", summary)[:400],
                    file_path=str(resume.relative_to(common.ROOT)),
                    quality=3,
                )
                payload["new_evidence"] += int(inserted)
                payload["skills"][spec.name] = payload["skills"].get(spec.name, 0) + 1

        if dry_run:
            conn.rollback()
        else:
            common.recompute_skill_counts(conn)

        payload["skills"] = dict(sorted(payload["skills"].items(), key=lambda kv: (-kv[1], kv[0])))
        payload["skills_count"] = len(payload["skills"])
        elapsed = time.perf_counter() - started_at
        payload["elapsed_seconds"] = round(elapsed, 3)
        log_path = common.log_payload(TASK_NAME, payload)
        payload["log_file"] = str(log_path)
        if not dry_run:
            common.record_automation(conn, TASK_NAME, "success", payload["skills_count"], elapsed)

        print(f"✅ 简历解析：{len(payload['rows'])} 个方向 / {payload['skills_count']} 个技能 / "
              f"新增证据 {payload['new_evidence']} 条")
        for name, count in list(payload["skills"].items())[:15]:
            print(f"   - {name:<20} ×{count}")
        if payload["unmatched"]:
            print("⚠️ 未识别条目（可在 common.SKILL_SPECS 补别名）：")
            for label, items in payload["unmatched"].items():
                print(f"   [{label}] {'、'.join(items)}")
        print(f"📄 日志：{log_path}")
        return payload

    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="从简历提取技能入库")
    parser.add_argument("--resume", type=Path, default=common.RESUME_FILE)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        import_resume(args.resume, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
