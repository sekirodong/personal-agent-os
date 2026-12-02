"""P2-13 职位匹配度分析。

把 JD（职位描述）跟你的技能库对比，给出匹配度与补强建议。
只用规则匹配，不调用大模型，结果可复现。

用法::

    python agent_os/analyze_job_match.py --jd jd.txt --title "字节跳动 AI开发实习"
    python agent_os/analyze_job_match.py --jd jd.txt --out reports/job_match_x.md
"""

from __future__ import annotations

import argparse
import re
import sys
from datetime import datetime

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "analyze_job_match"


def _skill_rows(conn) -> dict[str, dict]:
    rows = conn.execute(
        """
        SELECT ws.skill_name AS name, ws.proficiency_level AS level,
               SUM(CASE WHEN se.evidence_type = 'project' THEN 1 ELSE 0 END) AS project,
               SUM(CASE WHEN se.evidence_type = 'code' THEN 1 ELSE 0 END) AS code,
               SUM(CASE WHEN se.evidence_type = 'resume' THEN 1 ELSE 0 END) AS resume,
               COUNT(se.id) AS total
        FROM work_skills ws LEFT JOIN skill_evidence se ON se.skill_id = ws.id
        GROUP BY ws.id
        """
    ).fetchall()
    return {row["name"]: dict(row) for row in rows}


def analyze(conn, jd_text: str, title: str) -> dict:
    jd_skills = [spec.name for spec in common.find_skills(jd_text)]
    owned = _skill_rows(conn)

    matched, partial, missing = [], [], []
    for name in jd_skills:
        row = owned.get(name)
        if not row or int(row["total"] or 0) == 0:
            missing.append(name)
        elif int(row["project"] or 0) + int(row["code"] or 0) > 0:
            matched.append(row)
        else:
            partial.append(row)

    total = len(jd_skills) or 1
    score = (len(matched) + 0.5 * len(partial)) / total * 100
    return {
        "title": title,
        "jd_skills": jd_skills,
        "matched": matched,
        "partial": partial,
        "missing": missing,
        "match_percent": round(score, 1),
        "extra_skills": [
            row for name, row in owned.items()
            if name not in jd_skills and int(row["total"] or 0) > 0
        ],
    }


def render(result: dict) -> str:
    def stars(level) -> str:
        level = float(level or 0)
        full = int(round(level))
        return "★" * min(full, 5) + "☆" * max(0, 5 - min(full, 5))

    lines = [
        f"# 职位匹配度报告 - {result['title']}",
        "",
        f"> 生成时间：{datetime.now():%Y-%m-%d %H:%M} ｜ JD 中识别到技能 {len(result['jd_skills'])} 项",
        "",
        f"## 匹配度：{result['match_percent']}%",
        "",
        f"### ✅ 完全匹配（{len(result['matched'])} 项）",
        "",
    ]
    for row in sorted(result["matched"], key=lambda r: -int(r["total"] or 0)):
        lines.append(f"- {row['name']} {stars(row['level'])}（项目 {row['project']} / 代码 {row['code']}）")
    if not result["matched"]:
        lines.append("- 无")

    lines += ["", f"### ⚠️ 部分匹配（{len(result['partial'])} 项，只有简历自述）", ""]
    for row in result["partial"]:
        lines.append(f"- {row['name']} {stars(row['level'])}（建议补项目证据）")
    if not result["partial"]:
        lines.append("- 无")

    lines += ["", f"### ❌ 缺失（{len(result['missing'])} 项）", ""]
    for name in result["missing"]:
        lines.append(f"- {name}")
    if not result["missing"]:
        lines.append("- 无")

    lines += ["", "## 建议行动", ""]
    if result["missing"]:
        lines.append(f"1. 优先补：{'、'.join(result['missing'][:5])}（做一个最小可运行 demo 即可）")
    if result["partial"]:
        lines.append(f"2. 给这些技能补项目证据：{'、'.join(r['name'] for r in result['partial'][:5])}")
    lines.append("3. 针对 JD 调整简历关键词顺序，把匹配度高的技能前置")
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="分析 JD 与技能库的匹配度")
    parser.add_argument("--jd", required=True, help="JD 文本文件路径")
    parser.add_argument("--title", default="未命名职位", help="职位名称")
    parser.add_argument("--out", default=None, help="输出报告路径")
    args = parser.parse_args(argv)

    jd_path = common.ROOT / args.jd
    if not jd_path.exists():
        print(f"❌ JD 文件不存在：{jd_path}", file=sys.stderr)
        return 1
    jd_text = common.read_text(jd_path)

    conn = common.connect()
    try:
        result = analyze(conn, jd_text, args.title)
        content = render(result)
        default_name = f"job_match_{datetime.now():%Y%m%d_%H%M}.md"
        out = common.ROOT / args.out if args.out else common.REPORTS_DIR / default_name
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(content, encoding="utf-8")
        common.record_automation(conn, TASK_NAME, "success", len(result["jd_skills"]), 0)
    except Exception as exc:  # noqa: BLE001
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()

    log_path = common.log_payload(TASK_NAME, {"task": TASK_NAME, "report": str(out),
                                              "match_percent": result["match_percent"],
                                              "jd_skills": result["jd_skills"]})
    print(f"✅ 匹配度 {result['match_percent']}%：完全 {len(result['matched'])} / "
          f"部分 {len(result['partial'])} / 缺失 {len(result['missing'])}")
    print(f"📄 报告：{out}")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
