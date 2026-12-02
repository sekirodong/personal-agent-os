"""P1-7 Git commit 后自动记录技能使用时间。

用法::

    # 手动/被 hook 调用
    python agent_os/update_skill_usage.py src/a.py docs/b.md Dockerfile

    # 给某个仓库装 post-commit hook
    python agent_os/update_skill_usage.py --install-hook hermes
    python agent_os/update_skill_usage.py --install-hook hermes/repos/vault

行为：按文件类型推断技能，把 ``work_skills.last_used`` 更新为今天；
不会新增证据行，避免把「改个文档」也算成项目证据。
"""

from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
    from . import scan_code_skills
except ImportError:  # pragma: no cover - 脚本方式运行
    import common  # type: ignore[no-redef]
    import scan_code_skills  # type: ignore[no-redef]

TASK_NAME = "update_skill_usage"

SPECIAL = {
    "dockerfile": "Docker",
    "docker-compose.yml": "Docker",
    "docker-compose.yaml": "Docker",
    "requirements.txt": "Python",
    "pyproject.toml": "Python",
    "package.json": "JavaScript",
}

HOOK = """#!/bin/sh
# 由 agent_os/update_skill_usage.py 自动安装：commit 后刷新技能使用时间
FILES=$(git diff-tree --no-commit-id --name-only -r HEAD)
[ -z "$FILES" ] && exit 0
python "{script}" $FILES >/dev/null 2>&1 || true
exit 0
"""


def infer_skills(rel_path: str) -> set[str]:
    path = common.ROOT / rel_path
    name = Path(rel_path).name.lower()
    suffix = Path(rel_path).suffix.lower()

    if suffix == ".py" and path.is_file():
        return set(scan_code_skills._scan_py(path))
    if suffix in {".md", ".mdx"}:
        return {"Markdown", "Obsidian"}
    if name in SPECIAL:
        return {SPECIAL[name]}
    if suffix in {".js", ".ts", ".jsx", ".tsx"}:
        return {"JavaScript"}
    if suffix in {".sql"}:
        return {"SQL"}
    if suffix in {".yml", ".yaml"}:
        return {"Docker"} if "compose" in name else set()
    return set()


def update(files: list[str]) -> dict:
    conn = common.connect()
    today = date.today().isoformat()
    payload: dict = {"task": TASK_NAME, "date": today, "files": {}, "updated": {}, "missing_files": []}
    try:
        for rel in files:
            rel = rel.strip().replace("\\", "/")
            if not rel:
                continue
            if not (common.ROOT / rel).exists():
                payload["missing_files"].append(rel)
            skills = infer_skills(rel)
            payload["files"][rel] = sorted(skills)
            for skill in skills:
                cur = conn.execute(
                    "UPDATE work_skills SET last_used = ?, updated_at = CURRENT_TIMESTAMP "
                    "WHERE skill_name = ?",
                    (today, skill),
                )
                if cur.rowcount:
                    payload["updated"][skill] = payload["updated"].get(skill, 0) + 1
        conn.commit()
        payload["updated_skills"] = sorted(payload["updated"])
        log_path = common.log_payload(TASK_NAME, payload)
        payload["log_file"] = str(log_path)

        if payload["updated_skills"]:
            print(f"✅ 已刷新 {len(payload['updated_skills'])} 个技能的 last_used："
                  f"{'、'.join(payload['updated_skills'])}")
        else:
            print("ℹ️ 本次改动的文件没有匹配到已知技能")
        return payload
    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        raise
    finally:
        conn.close()


def install_hook(repo: str) -> int:
    repo_path = (common.ROOT / repo).resolve()
    git_dir = repo_path / ".git"
    if not git_dir.is_dir():
        print(f"❌ {repo_path} 不是 Git 仓库（找不到 .git）", file=sys.stderr)
        return 1
    hooks = git_dir / "hooks"
    hooks.mkdir(exist_ok=True)
    hook_file = hooks / "post-commit"
    script = (common.ROOT / "agent_os" / "update_skill_usage.py").as_posix()
    hook_file.write_text(HOOK.format(script=script), encoding="utf-8", newline="\n")
    try:
        hook_file.chmod(0o755)
    except OSError:
        pass
    print(f"✅ 已安装 post-commit hook：{hook_file}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="根据改动文件刷新技能 last_used")
    parser.add_argument("files", nargs="*", help="改动文件路径（相对项目根目录）")
    parser.add_argument("--install-hook", metavar="REPO", help="给指定仓库安装 post-commit hook")
    args = parser.parse_args(argv)

    if args.install_hook:
        return install_hook(args.install_hook)
    if not args.files:
        parser.print_help()
        return 1
    try:
        update(args.files)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
