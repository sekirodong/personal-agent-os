"""P0-2 同步 Obsidian 知识库索引。

扫描 ``hermes/repos/vault/`` 下的 Markdown，提取标题、标签、内部链接、字数，
生成 ``hermes/repos/vault_index.json``，用于快速查找、规模统计与孤立笔记识别。

用法::

    python agent_os/sync_obsidian_index.py
    python agent_os/sync_obsidian_index.py --vault D:/path/to/vault
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "sync_obsidian_index"

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
INLINE_TAG_RE = re.compile(r"(?<![\w/])#([A-Za-z0-9_\u4e00-\u9fa5][\w\u4e00-\u9fa5/\-]*)")
LINK_RE = re.compile(r"(!?)\[\[([^\]]+?)\]\]")
CODE_FENCE_RE = re.compile(r"```.*?```", re.DOTALL)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    """解析常见 YAML frontmatter 标量、行内数组和缩进列表。"""
    match = FRONTMATTER_RE.match(text)
    if not match:
        return {}, text
    data: dict = {}
    list_key: str | None = None
    for line in match.group(1).splitlines():
        list_item = re.match(r"^\s+-\s*(.*?)\s*$", line)
        if list_item and list_key:
            value = list_item.group(1).strip("'\"")
            if value:
                data.setdefault(list_key, []).append(value)
            continue
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, _, value = line.partition(":")
        key, value = key.strip(), value.strip()
        list_key = None
        if value.startswith("[") and value.endswith("]"):
            items = [v.strip().strip("'\"") for v in value[1:-1].split(",")]
            data[key] = [v for v in items if v]
        elif value:
            data[key] = value.strip("'\"")
        else:
            data[key] = []
            list_key = key
    return data, text[match.end():]


def _normalize(value: str) -> str:
    value = value.split("|", 1)[0].split("#", 1)[0].strip()
    value = value.replace("\\", "/")
    return re.sub(r"\.md$", "", value, flags=re.IGNORECASE).strip().lower()


def count_words(text: str) -> tuple[int, int]:
    """返回 (CJK 字数, 英文单词数)。"""
    cjk = len(CJK_RE.findall(text))
    latin = len(re.findall(r"[A-Za-z][A-Za-z0-9_'\-]*", text))
    return cjk, latin


def build_index(vault: Path) -> dict:
    files = [p for p in common.iter_files(vault, suffixes=(".md",))]
    entries: list[dict] = []
    # 用于解析 [[链接]]：相对路径(无扩展) 与 文件名 两种写法
    by_path: dict[str, str] = {}
    by_stem: dict[str, list[str]] = {}

    for path in files:
        rel = path.relative_to(vault).as_posix()
        rel_no_ext = rel[:-3] if rel.lower().endswith(".md") else rel
        by_path[rel_no_ext.lower()] = rel
        by_stem.setdefault(path.stem.lower(), []).append(rel)

    total_words = 0
    for path in files:
        raw = common.read_text(path)
        meta, body = parse_frontmatter(raw)
        body_no_code = CODE_FENCE_RE.sub("", body)

        heading = re.search(r"^#\s+(.+)$", body_no_code, re.MULTILINE)
        title = str(meta.get("title") or (heading.group(1).strip() if heading else path.stem))

        tags: set[str] = set()
        raw_tags = meta.get("tags") or meta.get("tag") or []
        if isinstance(raw_tags, str):
            raw_tags = re.split(r"[,\s]+", raw_tags)
        for tag in raw_tags:  # type: ignore[union-attr]
            tag = str(tag).strip().lstrip("#")
            if tag:
                tags.add(tag)
        for tag in INLINE_TAG_RE.findall(body_no_code):
            tags.add(tag)

        links: list[str] = []
        embeds: list[str] = []
        for is_embed, target in LINK_RE.findall(body):
            bucket = embeds if is_embed else links
            clean = target.split("|", 1)[0].strip()
            if clean and clean not in bucket:
                bucket.append(clean)

        cjk, latin = count_words(body_no_code)
        total_words += cjk + latin
        stat = path.stat()

        entries.append(
            {
                "path": path.relative_to(vault).as_posix(),
                "abs_path": str(path),
                "title": title,
                "folder": path.parent.relative_to(vault).as_posix(),
                "frontmatter": meta,
                "tags": sorted(tags),
                "links": links,
                "embeds": embeds,
                "cjk_chars": cjk,
                "latin_words": latin,
                "word_count": cjk + latin,
                "size_bytes": stat.st_size,
                "created": str(meta.get("created") or meta.get("date") or datetime.fromtimestamp(stat.st_ctime).date().isoformat()),
                "modified": str(meta.get("modified") or datetime.fromtimestamp(stat.st_mtime).date().isoformat()),
                "created_at": datetime.fromtimestamp(stat.st_ctime).isoformat(timespec="seconds"),
                "modified_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
            }
        )

    # 解析链接目标 → 是否指向库内笔记
    for entry in entries:
        resolved: list[str] = []
        unresolved: list[str] = []
        for target in entry["links"] + entry["embeds"]:
            key = _normalize(target)
            hit = by_path.get(key)
            if hit is None and "/" not in key:
                candidates = by_stem.get(key, [])
                hit = candidates[0] if candidates else None
            if hit and hit != entry["path"]:
                resolved.append(hit)
            elif not hit:
                unresolved.append(target)
        entry["resolved_links"] = sorted(set(resolved))
        entry["unresolved_links"] = sorted(set(unresolved))

    # 入链统计 + 孤立笔记
    inbound: Counter[str] = Counter()
    for entry in entries:
        for target in entry["resolved_links"]:
            inbound[target] += 1
    for entry in entries:
        entry["inbound_links"] = inbound.get(entry["path"], 0)
        entry["orphan"] = entry["inbound_links"] == 0 and not entry["resolved_links"]

    tag_counter: Counter[str] = Counter()
    for entry in entries:
        tag_counter.update(entry["tags"])
    folder_counter = Counter(entry["folder"] for entry in entries)

    return {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "vault": str(vault),
        "stats": {
            "notes": len(entries),
            "total_files": len(entries),
            "folders": len(folder_counter),
            "total_words": total_words,
            "total_bytes": sum(e["size_bytes"] for e in entries),
            "tagged_notes": sum(1 for e in entries if e["tags"]),
            "notes_with_links": sum(1 for e in entries if e["resolved_links"]),
            "orphans": sum(1 for e in entries if e["orphan"]),
            "unresolved_links": sum(len(e["unresolved_links"]) for e in entries),
            "by_folder": dict(folder_counter.most_common()),
            "top_tags": dict(tag_counter.most_common(20)),
            "last_updated": datetime.now().isoformat(timespec="seconds"),
        },
        "files": sorted(entries, key=lambda e: e["path"].lower()),
        "entries": sorted(entries, key=lambda e: e["path"].lower()),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="扫描 Obsidian vault 生成索引")
    parser.add_argument("--vault", type=Path, default=None, help="vault 路径（默认 hermes/repos/vault）")
    parser.add_argument("--out", type=Path, default=None, help="输出文件（默认 hermes/repos/vault_index.json）")
    args = parser.parse_args(argv)

    vault = args.vault or common.VAULT_DIR
    out = args.out or common.VAULT_INDEX
    if not vault.exists():
        print(f"❌ vault 不存在：{vault}", file=sys.stderr)
        return 1

    with common.Timer() as timer:
        index = build_index(vault)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(index, ensure_ascii=False, indent=2), encoding="utf-8")

    stats = index["stats"]
    payload = {
        "task": TASK_NAME,
        "date": date.today().isoformat(),
        "vault": str(vault),
        "output": str(out),
        "stats": stats,
        "elapsed_seconds": round(timer.elapsed, 3),
    }
    log_path = common.log_payload(TASK_NAME, payload)

    conn = common.connect()
    try:
        common.record_automation((conn), TASK_NAME, "success", stats["notes"], timer.elapsed)
    finally:
        conn.close()

    print(f"✅ 索引完成：{stats['notes']} 篇笔记 / {stats['folders']} 个目录 / "
          f"{stats['total_words']} 字 / 孤立笔记 {stats['orphans']} 篇")
    print(f"📄 索引：{out}")
    print(f"📄 日志：{log_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
