"""P1-10 技能市场需求统计（离线版）。

招聘网站（BOSS直聘 / 实习僧）需要登录态 + 反爬策略 + 代理，脚本不做实时抓取，
避免封号和合规风险。这里提供**离线统计**：把你手动保存的岗位页面（HTML/TXT）
放一个目录，脚本统计高频技能并输出 ``reports/skill_demand_YYYYMM.json``。

用法::

    python agent_os/crawl_skill_demand.py --from-html D:/jobs/2026-11

先把目标岗位页面「另存为」到该目录（或复制岗位描述文本存成 .txt），再跑本脚本。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import datetime

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "crawl_skill_demand"

TAG_RE = re.compile(r"<script.*?</script>|<style.*?</style>", re.DOTALL | re.IGNORECASE)
HTML_TAG_RE = re.compile(r"<[^>]+>")


def strip_html(text: str) -> str:
    text = TAG_RE.sub(" ", text)
    text = HTML_TAG_RE.sub(" ", text)
    return re.sub(r"&nbsp;|&amp;|&lt;|&gt;", " ", text)


def scan_dir(directory, limit_files: int = 500) -> dict:
    files = sorted(
        p for p in directory.rglob("*")
        if p.is_file() and p.suffix.lower() in {".html", ".htm", ".txt", ".md"}
    )[:limit_files]

    counter: Counter[str] = Counter()
    samples: dict[str, list[str]] = {}
    per_file: dict[str, list[str]] = {}

    for path in files:
        raw = common.read_text(path, limit=2_000_000)
        text = strip_html(raw)
        skills = [spec.name for spec in common.find_skills(text)]
        per_file[path.name] = sorted(set(skills))
        counter.update(set(skills))
        for name in set(skills):
            snippet = ""
            for line in text.splitlines():
                if name.lower() in line.lower() or any(a.lower() in line.lower() for a in common.SKILL_BY_NAME[name].aliases):
                    snippet = re.sub(r"\s+", " ", line).strip()[:120]
                    break
            bucket = samples.setdefault(name, [])
            if snippet and snippet not in bucket and len(bucket) < 3:
                bucket.append(snippet)

    total = len(files) or 1
    ranking = [
        {
            "skill": name,
            "count": count,
            "ratio": round(count / total * 100, 1),
            "samples": samples.get(name, []),
        }
        for name, count in counter.most_common()
    ]
    return {
        "task": TASK_NAME,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "source_dir": str(directory),
        "files_scanned": len(files),
        "per_file": per_file,
        "skills": ranking,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="统计已保存岗位页面的高频技能（离线）")
    parser.add_argument("--from-html", metavar="DIR", help="包含岗位页面/文本的目录")
    parser.add_argument("--out", default=None, help="输出 JSON 路径")
    args = parser.parse_args(argv)

    if not args.from_html:
        print(
            "ℹ️ 未指定 --from-html。\n"
            "   实时抓取 BOSS直聘 / 实习僧 需要登录态、反爬绕过与代理轮换，脚本默认不做，\n"
            "   以免账号被封或违反站点条款。\n"
            "   做法：把目标岗位页面另存为 HTML（或复制 JD 文本存成 .txt）到一个目录，然后：\n"
            "     python agent_os/crawl_skill_demand.py --from-html D:/jobs/2026-11",
            file=sys.stderr,
        )
        return 2

    directory = common.ROOT / args.from_html
    if not directory.is_dir():
        print(f"❌ 目录不存在：{directory}", file=sys.stderr)
        return 1

    data = scan_dir(directory)
    out = common.ROOT / args.out if args.out else common.REPORTS_DIR / f"skill_demand_{datetime.now():%Y%m}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    conn = common.connect()
    try:
        common.record_automation(conn, TASK_NAME, "success", data["files_scanned"], 0)
    finally:
        conn.close()

    log_path = common.log_payload(TASK_NAME, {"task": TASK_NAME, "report": str(out),
                                              "files": data["files_scanned"],
                                              "top": data["skills"][:10]})
    print(f"✅ 统计 {data['files_scanned']} 个岗位页面，识别 {len(data['skills'])} 个技能")
    for item in data["skills"][:10]:
        print(f"   - {item['skill']:<18} {item['count']} 次（{item['ratio']}%）")
    print(f"📄 JSON：{out}")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
