"""P0-4 生成技能仪表盘。

从 ``agent_os.db`` 读取技能与证据，生成 Markdown 报告：
``reports/skills_dashboard_YYYYMMDD.md``（同时刷新 ``skills_dashboard_latest.md``）。

用法::

    python agent_os/generate_skills_dashboard.py
    python agent_os/generate_skills_dashboard.py --out reports/custom.md
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, datetime

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "generate_skills_dashboard"


def _collect(conn) -> dict:
    skills = conn.execute(
        """
        SELECT ws.*,
               (SELECT COUNT(*) FROM skill_evidence se WHERE se.skill_id = ws.id) AS ev_total
        FROM work_skills ws
        ORDER BY ws.proficiency_level DESC, ws.evidence_count DESC, ws.skill_name
        """
    ).fetchall()

    by_type = conn.execute(
        "SELECT evidence_type AS t, COUNT(*) AS c FROM skill_evidence GROUP BY evidence_type ORDER BY c DESC"
    ).fetchall()
    by_category = conn.execute(
        """
        SELECT ws.category AS cat,
               COUNT(DISTINCT ws.id) AS skills,
               COUNT(se.id) AS evidence
        FROM work_skills ws LEFT JOIN skill_evidence se ON se.skill_id = ws.id
        GROUP BY ws.category ORDER BY skills DESC
        """
    ).fetchall()
    recent_evidence = conn.execute(
        """
        SELECT ws.skill_name AS name, MAX(se.date_created) AS last_date,
               COUNT(*) AS n
        FROM skill_evidence se JOIN work_skills ws ON ws.id = se.skill_id
        WHERE se.date_created >= date('now', '-30 days')
        GROUP BY ws.id ORDER BY last_date DESC, n DESC LIMIT 10
        """
    ).fetchall()
    recent_learning = conn.execute(
        """
        SELECT ws.skill_name AS name, ls.session_date, ls.activity_type,
               ls.duration_minutes, ls.notes, ls.progress_rating
        FROM learning_sessions ls
        LEFT JOIN work_skills ws ON ws.id = ls.skill_id
        ORDER BY ls.session_date DESC, ls.id DESC LIMIT 10
        """
    ).fetchall()
    per_skill_types = conn.execute(
        """
        SELECT skill_id, evidence_type, COUNT(*) AS c
        FROM skill_evidence GROUP BY skill_id, evidence_type
        """
    ).fetchall()

    types_map: dict[int, dict[str, int]] = {}
    for row in per_skill_types:
        types_map.setdefault(row["skill_id"], {})[row["evidence_type"]] = row["c"]

    return {
        "skills": skills,
        "by_type": by_type,
        "by_category": by_category,
        "recent_evidence": recent_evidence,
        "recent_learning": recent_learning,
        "types_map": types_map,
    }


def _display_level(row) -> tuple[float, bool]:
    stored = float(row["proficiency_level"] or 0)
    if stored > 0:
        return stored, False
    estimated = common.effective_level(
        int(row["ev_total"] or 0),
        days_since_last_use=common.days_since(row["last_used"]),
        has_production=bool(row["practice_projects"]),
    )
    return estimated, True


def render(conn) -> tuple[str, dict]:
    data = _collect(conn)
    today = date.today().isoformat()
    lines: list[str] = [
        f"# 技能仪表盘 - {today}",
        "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ 数据源：`agent_os.db`",
        "",
    ]

    skills = data["skills"]
    scored = [(row, *_display_level(row)) for row in skills]
    ranked = sorted(scored, key=lambda item: (-item[1], -int(item[0]["ev_total"] or 0)))[:10]

    lines += ["## 📊 技能掌握度 Top 10", ""]
    if ranked:
        for idx, (row, level, estimated) in enumerate(ranked, 1):
            mark = "（估算）" if estimated else ""
            lines.append(
                f"{idx}. {common.pad_display(row['skill_name'], 18)} {common.bar(level)} {level:.1f}/5 "
                f"｜证据 {row['ev_total']} 条 {mark}"
            )
    else:
        lines.append("_暂无数据，请先运行 scan_project_skills.py 与 import_resume_skills.py_")
    lines.append("")

    lines += ["## 🎯 证据最丰富的技能", ""]
    richest = sorted(skills, key=lambda r: -int(r["ev_total"] or 0))[:6]
    for idx, row in enumerate([r for r in richest if int(r["ev_total"] or 0) > 0], 1):
        kinds = data["types_map"].get(row["id"], {})
        kind_text = "、".join(f"{k}×{v}" for k, v in sorted(kinds.items()))
        lines.append(f"{idx}. {row['skill_name']} —— {row['ev_total']} 条（{kind_text or '—'}）")
    if not any(int(r["ev_total"] or 0) > 0 for r in richest):
        lines.append("_暂无证据_")
    lines.append("")

    lines += ["## 📚 最近学习记录", ""]
    if data["recent_learning"]:
        for row in data["recent_learning"]:
            skill = row["name"] or "未关联技能"
            notes = f"：{row['notes']}" if row["notes"] else ""
            lines.append(
                f"- {row['session_date']} · {skill} · {row['activity_type']} · "
                f"{row['duration_minutes']} 分钟{notes}"
            )
    else:
        lines.append("- 数据库暂无学习记录")
    lines.append("")

    lines += ["## 🧾 最近 30 天更新的技能证据", ""]
    if data["recent_evidence"]:
        for row in data["recent_evidence"]:
            lines.append(f"- {row['name']}（{row['n']} 条，最近 {row['last_date']}）")
    else:
        lines.append("- 无")
    lines.append("")

    lines += ["## 📈 技能分布", ""]
    if data["by_category"]:
        for row in data["by_category"]:
            lines.append(f"- {row['cat']}：{row['skills']} 项技能 / {row['evidence']} 条证据")
    else:
        lines.append("- 无")
    lines.append("")

    lines += ["## 🗂 证据来源", ""]
    if data["by_type"]:
        for row in data["by_type"]:
            lines.append(f"- {row['t']}：{row['c']} 条")
    else:
        lines.append("- 无")
    lines.append("")

    weak = [r for r in skills if int(r["ev_total"] or 0) <= 1]
    lines += ["## ⚠️ 证据不足（≤1 条）的技能", ""]
    if weak:
        lines.append("、".join(r["skill_name"] for r in weak[:25]))
        if len(weak) > 25:
            lines.append(f"…共 {len(weak)} 个")
        lines += ["", "> 建议为这些技能补一个小项目或一段代码，再跑一次扫描脚本。"]
    else:
        lines.append("- 无")
    lines.append("")

    total_evidence = sum(int(r["ev_total"] or 0) for r in skills)
    summary = {
        "date": today,
        "skills": len(skills),
        "evidence": total_evidence,
        "top": [{"name": r["skill_name"], "level": lv, "evidence": int(r["ev_total"] or 0)} for r, lv, _ in ranked],
        "weak_count": len(weak),
    }
    return "\n".join(lines) + "\n", summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成技能仪表盘报告")
    parser.add_argument("--out", default=None, help="自定义输出路径（相对项目根目录）")
    args = parser.parse_args(argv)

    common.ensure_dirs()
    conn = common.connect()
    try:
        with common.Timer() as timer:
            content, summary = render(conn)
            out = (
                common.ROOT / args.out
                if args.out
                else common.REPORTS_DIR / f"skills_dashboard_{date.today():%Y%m%d}.md"
            )
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(content, encoding="utf-8")
            latest = common.REPORTS_DIR / "skills_dashboard_latest.md"
            latest.write_text(content, encoding="utf-8")

        payload = {"task": TASK_NAME, "elapsed_seconds": round(timer.elapsed, 3), "report": str(out), **summary}
        log_path = common.log_payload(TASK_NAME, payload)
        common.record_automation(conn, TASK_NAME, "success", summary["skills"], timer.elapsed)

        print(f"✅ 仪表盘已生成：{out}")
        print(f"   技能 {summary['skills']} 个 / 证据 {summary['evidence']} 条 / 证据不足 {summary['weak_count']} 个")
        print(f"📄 日志：{log_path}")
        return 0
    except Exception as exc:  # noqa: BLE001
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
