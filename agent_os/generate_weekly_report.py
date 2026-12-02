"""P1-8 生成周报。

汇总本周（周一到周日）的：任务完成情况、技能/证据增长、Git 提交、
知识库笔记更新、自动化任务执行情况，输出
``reports/weekly_report_YYYYWW.md``。

用法::

    python agent_os/generate_weekly_report.py
    python agent_os/generate_weekly_report.py --weeks-ago 1   # 补上一周的周报
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, datetime, timedelta

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "generate_weekly_report"

GIT_REPOS = (".", "hermes", "hermes/repos/vault")


def week_bounds(weeks_ago: int = 0) -> tuple[date, date]:
    today = date.today()
    monday = today - timedelta(days=today.weekday()) - timedelta(weeks=weeks_ago)
    return monday, monday + timedelta(days=6)


def _git(repo: str, args: list[str]) -> tuple[bool, str]:
    path = common.ROOT / repo
    if not (path / ".git").exists():
        return False, ""
    try:
        proc = subprocess.run(
            ["git", "-C", str(path), *args],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30,
        )
        return proc.returncode == 0, proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False, ""


def collect(conn, start: date, end: date) -> dict:
    s, e = start.isoformat(), end.isoformat()

    tasks_created = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE DATE(created_at) BETWEEN ? AND ?", (s, e)
    ).fetchone()[0]
    tasks_done = conn.execute(
        "SELECT COUNT(*) FROM tasks WHERE completed_at IS NOT NULL AND DATE(completed_at) BETWEEN ? AND ?",
        (s, e),
    ).fetchone()[0]
    tasks_open = conn.execute("SELECT COUNT(*) FROM tasks WHERE status != 'done'").fetchone()[0]

    new_skills = conn.execute(
        "SELECT skill_name, category FROM work_skills WHERE DATE(created_at) BETWEEN ? AND ? ORDER BY id",
        (s, e),
    ).fetchall()
    new_evidence = conn.execute(
        "SELECT ws.skill_name AS name, se.evidence_type AS type, COUNT(*) AS n "
        "FROM skill_evidence se JOIN work_skills ws ON ws.id = se.skill_id "
        "WHERE se.date_created BETWEEN ? AND ? GROUP BY ws.skill_name, se.evidence_type "
        "ORDER BY n DESC",
        (s, e),
    ).fetchall()
    automation = conn.execute(
        "SELECT task_name, status, items_processed, execution_time FROM automation_log "
        "WHERE DATE(ran_at) BETWEEN ? AND ? ORDER BY ran_at DESC",
        (s, e),
    ).fetchall()

    commits: dict[str, list[str]] = {}
    for repo in GIT_REPOS:
        ok, out = _git(repo, ["log", f"--since={s} 00:00", f"--until={e} 23:59", "--pretty=format:%h %ad %s", "--date=short"])
        if ok and out:
            commits[repo] = out.splitlines()

    vault_notes: list[str] = []
    if common.VAULT_INDEX.exists():
        try:
            index = json.loads(common.VAULT_INDEX.read_text(encoding="utf-8"))
            vault_notes = [
                entry["path"]
                for entry in index.get("entries", [])
                if entry.get("modified_at", "")[:10] >= s
            ]
        except (json.JSONDecodeError, OSError):
            vault_notes = []

    return {
        "start": s, "end": e,
        "tasks_created": tasks_created, "tasks_done": tasks_done, "tasks_open": tasks_open,
        "new_skills": [dict(r) for r in new_skills],
        "new_evidence": [dict(r) for r in new_evidence],
        "automation": [dict(r) for r in automation],
        "commits": commits,
        "vault_notes": vault_notes,
    }


def render(data: dict) -> str:
    start, end = data["start"], data["end"]
    iso_year, iso_week, _ = date.fromisoformat(start).isocalendar()
    lines = [
        f"# 周报 - {iso_year} 年第 {iso_week} 周（{start} ~ {end}）",
        "",
        f"> 生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ 数据源：agent_os.db / git / vault_index.json",
        "",
        "## 📋 任务完成情况",
        "",
        f"- 本周新建：{data['tasks_created']} 个",
        f"- 本周完成：{data['tasks_done']} 个",
        f"- 当前未完成：{data['tasks_open']} 个",
        "",
        "## 🎯 技能成长",
        "",
    ]
    if data["new_skills"]:
        lines.append("- 新增技能：" + "、".join(f"{s['skill_name']}({s['category']})" for s in data["new_skills"]))
    else:
        lines.append("- 新增技能：无")
    if data["new_evidence"]:
        lines.append("- 本周新增证据：")
        for item in data["new_evidence"][:12]:
            lines.append(f"  - {item['name']}（{item['type']} ×{item['n']}）")
    else:
        lines.append("- 本周新增证据：无")
    lines.append("")

    lines += ["## 💻 代码活动", ""]
    has_commits = False
    for repo, commits in data["commits"].items():
        has_commits = True
        lines.append(f"### {repo}（{len(commits)} 次提交）")
        for line in commits[:8]:
            lines.append(f"- `{line}`")
        if len(commits) > 8:
            lines.append(f"- …共 {len(commits)} 次")
        lines.append("")
    if not has_commits:
        lines += ["- 本周没有 Git 提交（或仓库不在工作区内）", ""]

    lines += ["## 📚 知识库", ""]
    if data["vault_notes"]:
        lines.append(f"- 本周更新笔记 {len(data['vault_notes'])} 篇：")
        for path in data["vault_notes"][:10]:
            lines.append(f"  - {path}")
        if len(data["vault_notes"]) > 10:
            lines.append(f"  - …共 {len(data['vault_notes'])} 篇")
    else:
        lines.append("- 本周没有笔记更新（或尚未运行 sync_obsidian_index.py）")
    lines.append("")

    lines += ["## 🤖 自动化任务", ""]
    if data["automation"]:
        for item in data["automation"][:15]:
            flag = "✅" if item["status"] == "success" else "❌"
            lines.append(f"- {flag} {item['task_name']}：处理 {item['items_processed']} 项，"
                         f"耗时 {item['execution_time']}s")
    else:
        lines.append("- 本周没有自动化执行记录")
    lines.append("")

    lines += [
        "## 🎓 下周计划",
        "",
        "- [ ] 补充证据不足（≤1 条）的技能",
        "- [ ] 跑一次 `scan_code_skills.py` 让代码证据进入统计",
        "- [ ] 简历/项目描述与证据对齐",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成周报")
    parser.add_argument("--weeks-ago", type=int, default=0, help="0=本周，1=上周")
    args = parser.parse_args(argv)

    start, end = week_bounds(args.weeks_ago)
    iso_year, iso_week, _ = start.isocalendar()
    out = common.REPORTS_DIR / f"weekly_report_{iso_year}{iso_week:02d}.md"

    conn = common.connect()
    try:
        with common.Timer() as timer:
            data = collect(conn, start, end)
            content = render(data)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(content, encoding="utf-8")
        log_path = common.log_payload(
            TASK_NAME,
            {
                "task": TASK_NAME,
                "range": [start.isoformat(), end.isoformat()],
                "report": str(out),
                **{k: v for k, v in data.items() if k != "commits"},
            },
        )
        common.record_automation(conn, TASK_NAME, "success", len(content.splitlines()), timer.elapsed)
    except Exception as exc:  # noqa: BLE001
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    print(f"✅ 周报已生成：{out}")
    print(f"   提交 {sum(len(v) for v in data['commits'].values())} 次 / 新增证据 "
          f"{sum(i['n'] for i in data['new_evidence'])} 条 / 笔记更新 {len(data['vault_notes'])} 篇")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
