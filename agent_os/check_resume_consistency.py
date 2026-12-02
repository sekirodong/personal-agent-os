"""P1-9 检查简历与项目证据的一致性。

把简历里声称的技能，与项目文档 / 代码扫描产生的证据对比，输出
``reports/resume_consistency_check.md``：

- ✅ 一致：简历写了，项目/代码里也有证据
- ⚠️ 仅简历：简历写了，但没有项目或代码证据（面试容易被追问）
- 💡 仅项目：项目里有，简历没写（可以补进简历）

用法::

    python agent_os/check_resume_consistency.py
"""

from __future__ import annotations

import argparse
import sys
from datetime import datetime

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "check_resume_consistency"


def collect(conn) -> dict:
    rows = conn.execute(
        """
        SELECT ws.id, ws.skill_name, ws.category, ws.proficiency_level,
               SUM(CASE WHEN se.evidence_type = 'resume' THEN 1 ELSE 0 END) AS resume_n,
               SUM(CASE WHEN se.evidence_type = 'project' THEN 1 ELSE 0 END) AS project_n,
               SUM(CASE WHEN se.evidence_type = 'code' THEN 1 ELSE 0 END) AS code_n,
               SUM(CASE WHEN se.evidence_type NOT IN ('resume','project','code') THEN 1 ELSE 0 END) AS other_n
        FROM work_skills ws LEFT JOIN skill_evidence se ON se.skill_id = ws.id
        GROUP BY ws.id ORDER BY ws.skill_name
        """
    ).fetchall()

    consistent, resume_only, project_only = [], [], []
    for row in rows:
        claimed = int(row["resume_n"] or 0) > 0
        backed = int(row["project_n"] or 0) + int(row["code_n"] or 0) > 0
        item = {
            "name": row["skill_name"],
            "category": row["category"],
            "level": row["proficiency_level"],
            "resume": int(row["resume_n"] or 0),
            "project": int(row["project_n"] or 0),
            "code": int(row["code_n"] or 0),
            "other": int(row["other_n"] or 0),
        }
        if claimed and backed:
            consistent.append(item)
        elif claimed:
            resume_only.append(item)
        elif backed:
            project_only.append(item)

    return {"consistent": consistent, "resume_only": resume_only, "project_only": project_only}


def render(data: dict) -> str:
    lines = [
        f"# 简历一致性检查 - {datetime.now():%Y-%m-%d}",
        "",
        "> 判定口径：简历证据 = `evidence_type='resume'`；落地证据 = `project`（项目文档）或 `code`（代码扫描）。",
        "",
        f"## ✅ 一致（{len(data['consistent'])} 项）",
        "",
        "| 技能 | 等级 | 简历 | 项目 | 代码 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in data["consistent"]:
        lines.append(
            f"| {item['name']} | {item['level']} | {item['resume']} | {item['project']} | {item['code']} |"
        )
    if not data["consistent"]:
        lines.append("| — | — | — | — | — |")

    lines += [
        "",
        f"## ⚠️ 仅简历声称、缺落地证据（{len(data['resume_only'])} 项）",
        "",
    ]
    if data["resume_only"]:
        lines += ["| 技能 | 等级 | 建议 |", "| --- | --- | --- |"]
        for item in data["resume_only"]:
            lines.append(f"| {item['name']} | {item['level']} | 补一个小项目或一段可运行代码，再跑 `scan_code_skills.py` |")
        lines += ["", "> 这些是面试最容易被追问的点：要么补证据，要么弱化表述。"]
    else:
        lines.append("- 无，很好。")

    lines += [
        "",
        f"## 💡 项目里有、简历没写（{len(data['project_only'])} 项）",
        "",
    ]
    if data["project_only"]:
        lines += ["| 技能 | 项目证据 | 代码证据 | 建议 |", "| --- | --- | --- | --- |"]
        for item in data["project_only"]:
            lines.append(
                f"| {item['name']} | {item['project']} | {item['code']} | 考虑加进简历「技术能力」 |"
            )
    else:
        lines.append("- 无")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="检查简历与项目证据一致性")
    parser.add_argument("--out", default=None, help="输出路径（默认 reports/resume_consistency_check.md）")
    args = parser.parse_args(argv)

    conn = common.connect()
    try:
        with common.Timer() as timer:
            data = collect(conn)
            content = render(data)
            out = common.ROOT / args.out if args.out else common.REPORTS_DIR / "resume_consistency_check.md"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(content, encoding="utf-8")
        common.record_automation(conn, TASK_NAME, "success", sum(len(v) for v in data.values()), timer.elapsed)
    except Exception as exc:  # noqa: BLE001
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    log_path = common.log_payload(TASK_NAME, {"task": TASK_NAME, "report": str(out),
                                              "counts": {k: len(v) for k, v in data.items()}})
    print(f"✅ 一致性报告：{out}")
    print(f"   一致 {len(data['consistent'])} / 仅简历 {len(data['resume_only'])} / 仅项目 {len(data['project_only'])}")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
