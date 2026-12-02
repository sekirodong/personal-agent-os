"""P2-12 自动评估技能等级（0-5）。

评分口径（与 DSH_TASKS_PLAN.md 一致，做了可解释化）：

- 证据数量：每条 +0.5
- 代码量：证据里的 .py 文件合计 >100 行 +0.5，>500 行 +1.0
- 落地项目：有 project 类证据且证据数 ≥2，+1.0
- 近期使用：最近 90 天内有证据，+0.5

最终四舍五入到 0.5 粒度，封顶 5.0，写回 ``work_skills.proficiency_level``
（列是 INTEGER，因此存的是向下取整后的整数，详细分值写进日志）。

用法::

    python agent_os/auto_level_skills.py
    python agent_os/auto_level_skills.py --dry-run
"""

from __future__ import annotations

import argparse
import sys
from datetime import date

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "auto_level_skills"


def _count_lines(path: str | None) -> int:
    if not path:
        return 0
    file = common.ROOT / path
    if not file.is_file() or file.suffix.lower() != ".py":
        return 0
    try:
        return sum(1 for _ in file.open(encoding="utf-8", errors="ignore"))
    except OSError:
        return 0


TYPE_WEIGHTS = {
    "project": 0.5,      # 真实项目产出，权重最高
    "work_sample": 0.5,
    "code": 0.5,         # 代码扫描命中
    "course": 0.4,
    "certification": 0.4,
    "resume": 0.25,      # 简历自述，只算轻量佐证
}
DEFAULT_WEIGHT = 0.3


def score_skill(row, evidence: list) -> tuple[float, dict]:
    """返回 (分值, 明细)。评分完全由证据推导，重复执行结果稳定。"""
    code_lines = sum(_count_lines(e["file_path"]) for e in evidence)
    has_project = any(e["evidence_type"] == "project" for e in evidence)
    days = common.days_since(row["last_used"])

    by_type: dict[str, int] = {}
    evidence_score = 0.0
    for item in evidence:
        kind = item["evidence_type"]
        by_type[kind] = by_type.get(kind, 0) + 1
    # 递减收益：同类证据最多按 4 条计分，避免「同一项目里 20 个文件」直接拉满
    for kind, count in by_type.items():
        evidence_score += TYPE_WEIGHTS.get(kind, DEFAULT_WEIGHT) * min(count, 4)

    detail = {
        "evidence": round(evidence_score, 3),
        "by_type": by_type,
        "code_lines": code_lines,
        "code": 0.0,
        "project": 0.0,
        "recency": 0.0,
        "days_since": days,
        "evidence_count": len(evidence),
    }
    if code_lines > 500:
        detail["code"] = 1.0
    elif code_lines > 100:
        detail["code"] = 0.5
    # 至少 2 条项目类证据才算“落地”
    if has_project and by_type.get("project", 0) >= 2:
        detail["project"] = 1.0
    if days is not None and days <= 90:
        detail["recency"] = 0.5

    score = evidence_score + detail["code"] + detail["project"] + detail["recency"]
    return round(min(score, 5.0), 1), detail


def auto_level(dry_run: bool = False) -> dict:
    conn = common.connect()
    payload: dict = {"task": TASK_NAME, "date": date.today().isoformat(), "skills": {}}

    try:
        rows = conn.execute("SELECT * FROM work_skills ORDER BY id").fetchall()
        for row in rows:
            evidence = conn.execute(
                "SELECT evidence_type, file_path, date_created FROM skill_evidence WHERE skill_id = ?",
                (row["id"],),
            ).fetchall()
            score, detail = score_skill(row, evidence)
            stored = int(round(score))  # 列为 INTEGER，四舍五入到整数等级
            payload["skills"][row["skill_name"]] = {
                "score": score,
                "stored_level": stored,
                "detail": detail,
            }
            if not dry_run:
                conn.execute(
                    """
                    UPDATE work_skills
                    SET proficiency_level = ?, updated_at = CURRENT_TIMESTAMP,
                        last_used = COALESCE(last_used, CURRENT_DATE)
                    WHERE id = ?
                    """,
                    (stored, row["id"]),
                )
        if dry_run:
            conn.rollback()
        else:
            conn.commit()

        payload["skills"] = dict(
            sorted(payload["skills"].items(), key=lambda kv: (-kv[1]["score"], kv[0]))
        )
        log_path = common.log_payload(TASK_NAME, payload)

        print(f"✅ 技能评分完成：{len(payload['skills'])} 个技能")
        for name, info in list(payload["skills"].items())[:10]:
            print(f"   - {name:<20} {info['score']:.1f} 级（入库 {info['stored_level']}）")
        print(f"📄 日志：{log_path}")
        return payload

    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="按证据量自动评估技能等级")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        auto_level(dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
