"""P1-6 扫描代码识别技能。

扫描 ``information/``、``hermes/``、``yulin/`` 下的 Python 源码，按 import 语句
推断技术栈；另外识别 Dockerfile、requirements 等文件。命中结果写入
``skill_evidence``（evidence_type='code'）。

用法::

    python agent_os/scan_code_skills.py
    python agent_os/scan_code_skills.py --roots information hermes --max-files 2000
"""

from __future__ import annotations

import argparse
import re
import sys
from collections import Counter
from datetime import date
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK_NAME = "scan_code_skills"

DEFAULT_ROOTS = ("information", "hermes", "yulin")
MAX_FILE_BYTES = 512 * 1024

IMPORT_RE = re.compile(r"^\s*(?:from\s+([A-Za-z_][\w\.]*)|import\s+([A-Za-z_][\w\.]*))", re.MULTILINE)

IMPORT_TO_SKILL: dict[str, str] = {
    # web / 服务
    "fastapi": "FastAPI",
    "flask": "Flask",
    "django": "Django",
    "uvicorn": "FastAPI",
    "gunicorn": "Flask",
    "celery": "Celery",
    "kafka": "Kafka",
    "redis": "Redis",
    "pymysql": "MySQL",
    "mysql": "MySQL",
    "psycopg2": "PostgreSQL",
    "psycopg": "PostgreSQL",
    "sqlalchemy": "SQL",
    "sqlite3": "SQLite",
    "pymongo": "MongoDB",
    "elasticsearch": "Elasticsearch",
    # AI
    "langchain": "LangChain",
    "langchain_community": "LangChain",
    "llama_index": "LlamaIndex",
    "transformers": "HuggingFace",
    "torch": "PyTorch",
    "tensorflow": "TensorFlow",
    "cv2": "OpenCV",
    "gradio": "Gradio",
    "streamlit": "Streamlit",
    "openai": "OpenAI",
    "dashscope": "Qwen",
    "huggingface_hub": "HuggingFace",
    "faiss": "向量数据库",
    "qdrant_client": "向量数据库",
    "chromadb": "向量数据库",
    # 采集 / 工具
    "scrapy": "Scrapy",
    "selenium": "Selenium",
    "playwright": "Playwright",
    "boto3": "AWS",
    "requests": None,  # type: ignore[dict-item]  # 太常见，不作为技能
    "pandas": "数据分析",
    "numpy": "数据分析",
    "matplotlib": "数据分析",
}

SPECIAL_FILES: dict[str, str] = {
    "dockerfile": "Docker",
    "docker-compose.yml": "Docker",
    "docker-compose.yaml": "Docker",
    "requirements.txt": "Python",
    "pyproject.toml": "Python",
    "package.json": "JavaScript",
    "app.py": "Python",
    "main.py": "Python",
}


def _module_root(name: str) -> str:
    return name.split(".", 1)[0].lower()


def _scan_py(path: Path) -> set[str]:
    text = common.read_text(path, limit=MAX_FILE_BYTES)
    skills: set[str] = set()
    for dotted_from, dotted_import in IMPORT_RE.findall(text):
        dotted = dotted_from or dotted_import
        if not dotted:
            continue
        for part in dotted.split("."):
            skill = IMPORT_TO_SKILL.get(part.lower())
            if skill:
                skills.add(skill)
    return skills


def scan(roots: list[str], max_files: int = 3000, dry_run: bool = False) -> dict:
    conn = common.connect()
    payload: dict = {
        "task": TASK_NAME,
        "date": date.today().isoformat(),
        "roots": roots,
        "files_scanned": 0,
        "files_matched": 0,
        "skills": {},
        "new_evidence": 0,
        "top_imports": {},
    }

    try:
        file_count = 0
        for root_name in roots:
            root = common.ROOT / root_name
            if not root.exists():
                payload.setdefault("missing_roots", []).append(root_name)
                continue
            for path in common.iter_files(root, suffixes=(".py", ".yml", ".yaml", ".txt", ".json")):
                if file_count >= max_files:
                    payload["truncated"] = True
                    break
                file_count += 1
                payload["files_scanned"] += 1

                special = SPECIAL_FILES.get(path.name.lower())
                if path.suffix.lower() == ".py":
                    skills = _scan_py(path)
                elif special:
                    skills = {special}
                else:
                    continue
                if not skills:
                    continue

                payload["files_matched"] += 1
                rel = path.relative_to(common.ROOT).as_posix()
                for name in sorted(skills):
                    spec = common.SKILL_BY_NAME.get(name)
                    if not spec:
                        continue
                    skill_id = common.upsert_skill(conn, spec.name, spec.category)
                    inserted = common.add_evidence(
                        conn,
                        skill_id,
                        evidence_type="code",
                        title=rel,
                        description=f"代码扫描命中：{path.suffix.lower() or path.name}",
                        file_path=rel,
                        complexity=1,
                    )
                    payload["new_evidence"] += int(inserted)
                    payload["skills"][name] = payload["skills"].get(name, 0) + 1
                    payload["top_imports"][rel] = payload["top_imports"].get(rel, 0) + 1

        if dry_run:
            conn.rollback()
        else:
            common.recompute_skill_counts(conn)

        payload["skills"] = dict(sorted(payload["skills"].items(), key=lambda kv: (-kv[1], kv[0])))
        payload["skills_count"] = len(payload["skills"])
        payload["top_imports"] = dict(sorted(payload["top_imports"].items(), key=lambda kv: -kv[1])[:10])
        log_path = common.log_payload(TASK_NAME, payload)
        payload["log_file"] = str(log_path)

        print(f"✅ 代码扫描：{payload['files_scanned']} 个文件，命中 {payload['files_matched']} 个，"
              f"新增证据 {payload['new_evidence']} 条")
        for name, count in list(payload["skills"].items())[:12]:
            print(f"   - {name:<18} {count} 个文件")
        print(f"📄 日志：{log_path}")
        return payload

    except Exception as exc:  # noqa: BLE001
        conn.rollback()
        common.record_automation(conn, TASK_NAME, "failed", 0, 0, str(exc))
        raise
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="扫描 Python 代码的 import 推断技术栈")
    parser.add_argument("--roots", nargs="+", default=list(DEFAULT_ROOTS))
    parser.add_argument("--max-files", type=int, default=3000)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    try:
        scan(list(args.roots), max_files=args.max_files, dry_run=args.dry_run)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 失败：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
