"""agent_os 公共模块：路径、SQLite 连接、技能词表、幂等写入、日志。

设计要点
--------
1. 零第三方依赖，只用标准库；
2. 所有写库操作都是**幂等**的（重复跑不会产生重复证据）；
3. 每次执行都会写 ``logs/<task>_<时间戳>.json``（便于排查），
   并往 ``automation_log`` 表记一条执行记录。
"""

from __future__ import annotations

import json
import re
import sqlite3
import sys
import time
import unicodedata
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Iterable, Iterator, Sequence

try:  # 支持 python -m 与直接脚本运行
    from . import config
except ImportError:  # pragma: no cover
    import config  # type: ignore[no-redef]

# ---------------------------------------------------------------- 控制台编码

def _configure_stdio() -> None:
    """Windows 控制台默认 GBK，输出中文/emoji 会 UnicodeEncodeError。

    统一改成 UTF-8（无法解码的字符用占位符，不让脚本崩）。重定向到管道时同样生效。
    """
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is not None:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):  # pragma: no cover - 极少数包装流不支持
                pass


_configure_stdio()

# ---------------------------------------------------------------- 路径常量

ROOT = config.BASE_DIR
DB_PATH = config.DB_PATH
SCHEMA_PATH = config.SCHEMA_PATH
PROJECTS_DIR = config.PROJECTS_DIR
RESUME_FILE = config.RESUME_FILE
VAULT_DIR = config.VAULT_DIR
VAULT_INDEX = config.VAULT_INDEX
WORKSPACE_FILE = config.WORKSPACE_FILE
LOGS_DIR = config.LOGS_DIR
REPORTS_DIR = config.REPORTS_DIR
BACKUPS_DIR = config.BACKUPS_DIR

# 扫描代码时要跳过的目录名
SKIP_DIR_NAMES = {
    ".git", ".hg", ".svn", ".venv", "venv", "env", "node_modules",
    "__pycache__", ".mypy_cache", ".pytest_cache", "site-packages",
    ".obsidian", ".next", "dist", "build", ".cache", ".idea", ".vscode",
}

# ---------------------------------------------------------------- 技能词表


@dataclass(frozen=True)
class SkillSpec:
    """一个可识别的技能：规范名 + 分类 + 别名（用于匹配）。"""

    name: str
    category: str = "technical"  # technical / domain / soft
    aliases: tuple[str, ...] = field(default_factory=tuple)

    @property
    def all_names(self) -> tuple[str, ...]:
        return (self.name, *self.aliases)


SKILL_SPECS: tuple[SkillSpec, ...] = (
    # --- 语言 / 基础 ---
    SkillSpec("Python", aliases=("python3", "py3")),
    SkillSpec("JavaScript", aliases=("js",)),
    SkillSpec("TypeScript", aliases=("ts",)),
    SkillSpec("Node.js", aliases=("nodejs", "node")),
    SkillSpec("SQL"),
    SkillSpec("Java"),
    SkillSpec("Go", aliases=("golang",)),
    SkillSpec("Shell", aliases=("bash", "powershell")),
    # --- 后端 / 存储 ---
    SkillSpec("Flask"),
    SkillSpec("FastAPI"),
    SkillSpec("Django"),
    SkillSpec("Redis"),
    SkillSpec("PostgreSQL", aliases=("postgres", "pgsql")),
    SkillSpec("MySQL"),
    SkillSpec("SQLite"),
    SkillSpec("MongoDB", aliases=("mongo",)),
    SkillSpec("Elasticsearch", aliases=("es",)),
    SkillSpec("Kafka"),
    SkillSpec("Celery"),
    SkillSpec("Nginx"),
    # --- AI / 大模型 ---
    SkillSpec("RAG", aliases=("检索增强生成", "retrieval augmented generation")),
    SkillSpec("LangChain"),
    SkillSpec("LlamaIndex"),
    SkillSpec("Dify"),
    SkillSpec("HuggingFace", aliases=("hugging face", "transformers")),
    SkillSpec("GGUF", aliases=("模型量化",)),
    SkillSpec("LoRA", aliases=("lora微调",)),
    SkillSpec("Prompt Engineering", aliases=("prompt工程", "提示词工程", "提示词")),
    SkillSpec("AIGC"),
    SkillSpec("Agent", aliases=("智能体",)),
    SkillSpec("MCP", aliases=("model context protocol",)),
    SkillSpec("DeepSeek"),
    SkillSpec("Qwen", aliases=("通义千问",)),
    SkillSpec("OpenAI", aliases=("gpt-4", "gpt4", "chatgpt")),
    SkillSpec("向量数据库", category="technical", aliases=("vector database", "qdrant", "chroma", "milvus", "faiss")),
    SkillSpec("Rerank", aliases=("重排序",)),
    SkillSpec("TTS", aliases=("语音合成",)),
    SkillSpec("ASR", aliases=("语音识别",)),
    SkillSpec("PyTorch", aliases=("torch",)),
    SkillSpec("TensorFlow", aliases=("tf",)),
    SkillSpec("OpenCV", aliases=("cv2",)),
    SkillSpec("Gradio"),
    SkillSpec("Streamlit"),
    SkillSpec("Jupyter", aliases=("notebook",)),
    # --- 工程 / 运维 ---
    SkillSpec("Docker", aliases=("dockerfile", "docker-compose")),
    SkillSpec("Kubernetes", aliases=("k8s",)),
    SkillSpec("AWS", aliases=("ec2", "s3")),
    SkillSpec("Linux"),
    SkillSpec("Git", aliases=("github", "gitlab")),
    SkillSpec("CI/CD", aliases=("github actions", "jenkins")),
    # --- 数据 / 爬虫 ---
    SkillSpec("爬虫", aliases=("crawler", "spider")),
    SkillSpec("Scrapy"),
    SkillSpec("Selenium"),
    SkillSpec("Playwright"),
    SkillSpec("数据分析", category="domain", aliases=("pandas", "numpy")),
    # --- 前端 ---
    SkillSpec("Vue", aliases=("vue3", "vue2")),
    SkillSpec("React"),
    SkillSpec("Live2D"),
    # --- 领域 / 产品 ---
    SkillSpec("API开发", category="domain", aliases=("api 开发", "api网关", "api 网关", "接口开发")),
    SkillSpec("支付接入", category="domain", aliases=("虎皮椒", "支付系统", "支付流程")),
    SkillSpec("SSE", aliases=("server-sent events", "流式输出")),
    SkillSpec("MBTI", category="domain"),
    SkillSpec("产品设计", category="domain", aliases=("产品闭环",)),
    SkillSpec("自动化", aliases=("任务自动化", "自动化工作流")),
    SkillSpec("日志与异常处理", aliases=("日志排查", "异常处理")),
    SkillSpec("对象存储", aliases=("OSS", "S3")),
    SkillSpec("安全防护", aliases=("基础安全防护", "网络防护", "API鉴权")),
    SkillSpec("后台管理", category="domain", aliases=("管理后台",)),
    SkillSpec("用户登录", category="domain", aliases=("邮箱登录", "登录系统")),
    SkillSpec("B端服务设计", category="domain", aliases=("B 端", "B端", "企业端")),
    SkillSpec("C端服务设计", category="domain", aliases=("C 端", "C端", "个人端")),
    SkillSpec("内容自动化", category="domain", aliases=("内容生产自动化",)),
    # --- 工具 / 知识管理 ---
    SkillSpec("Obsidian", category="soft"),
    SkillSpec("Notion", category="soft"),
    SkillSpec("Markdown", category="soft"),
)

SKILL_BY_NAME: dict[str, SkillSpec] = {s.name: s for s in SKILL_SPECS}
_CANONICAL: dict[str, str] = {}
for _spec in SKILL_SPECS:
    _CANONICAL[_spec.name.lower()] = _spec.name
    for _alias in _spec.aliases:
        _CANONICAL.setdefault(_alias.lower(), _spec.name)


def canonical_skill(raw: str) -> str | None:
    """把任意写法归一到规范技能名；无法识别返回 None。"""
    key = raw.strip().lower()
    key = re.sub(r"\s+", " ", key)
    return _CANONICAL.get(key)


def _alias_pattern(alias: str) -> re.Pattern[str]:
    escaped = re.escape(alias)
    if re.search(r"[\u4e00-\u9fff]", alias):
        # 中文别名不做边界锚定，直接子串匹配
        return re.compile(escaped, re.IGNORECASE)
    # 英文/混合别名：前后不能紧跟标识符字符，避免 SQL 匹配到 MySQL；句点是自然的句末标点。
    return re.compile(rf"(?<![A-Za-z0-9_+#]){escaped}(?![A-Za-z0-9_+#])", re.IGNORECASE)


_COMPILED: tuple[tuple[SkillSpec, tuple[re.Pattern[str], ...]], ...] = tuple(
    (spec, tuple(_alias_pattern(a) for a in spec.all_names)) for spec in SKILL_SPECS
)


def find_skills(text: str) -> list[SkillSpec]:
    """返回文本中出现的技能（按词表顺序去重）。"""
    found: list[SkillSpec] = []
    for spec, patterns in _COMPILED:
        if any(p.search(text) for p in patterns):
            found.append(spec)
    return found


def extract_skill_mentions(text: str) -> list[tuple[str, str]]:
    """返回 [(规范技能名, 命中的原文片段)]，便于人工核对。"""
    hits: list[tuple[str, str]] = []
    for spec, patterns in _COMPILED:
        for pattern in patterns:
            match = pattern.search(text)
            if match:
                hits.append((spec.name, match.group(0)))
                break
    return hits


# ---------------------------------------------------------------- 数据库


def ensure_dirs() -> None:
    for path in (LOGS_DIR, REPORTS_DIR, BACKUPS_DIR):
        path.mkdir(parents=True, exist_ok=True)


def connect(db_path: Path | str | None = None) -> sqlite3.Connection:
    """打开数据库；首次调用会按 tasks_mvp.sql 建表。"""
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    _init_schema(conn)
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table','view') AND name = ?", (name,)
    ).fetchone()
    return row is not None


def _init_schema(conn: sqlite3.Connection) -> None:
    if _table_exists(conn, "work_skills"):
        _ensure_extra_indexes(conn)
        return
    if not SCHEMA_PATH.exists():
        raise FileNotFoundError(f"找不到建表脚本：{SCHEMA_PATH}")
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
    conn.commit()
    _ensure_extra_indexes(conn)


def _ensure_extra_indexes(conn: sqlite3.Connection) -> None:
    # 证据唯一：同一技能 + 类型 + 标题只记一次，保证脚本可重复执行
    conn.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_evidence_unique
        ON skill_evidence(skill_id, evidence_type, title)
        """
    )
    conn.commit()


def upsert_skill(conn: sqlite3.Connection, name: str, category: str | None = None) -> int:
    """按规范名插入技能（存在则复用），返回 skill_id。"""
    spec = SKILL_BY_NAME.get(name)
    category = category or (spec.category if spec else "technical")
    conn.execute(
        "INSERT OR IGNORE INTO work_skills (skill_name, category) VALUES (?, ?)",
        (name, category),
    )
    row = conn.execute("SELECT id FROM work_skills WHERE skill_name = ?", (name,)).fetchone()
    return int(row["id"])


def add_evidence(
    conn: sqlite3.Connection,
    skill_id: int,
    *,
    evidence_type: str,
    title: str,
    description: str = "",
    file_path: str | None = None,
    external_url: str | None = None,
    complexity: int = 1,
    quality: int = 3,
    date_created: str | None = None,
) -> bool:
    """写入一条证据；已存在返回 False。"""
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO skill_evidence
            (skill_id, evidence_type, title, description, file_path, external_url,
             complexity_score, quality_score, date_created)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            skill_id,
            evidence_type,
            title,
            description,
            file_path,
            external_url,
            complexity,
            quality,
            date_created or date.today().isoformat(),
        ),
    )
    return cursor.rowcount > 0


def recompute_skill_counts(conn: sqlite3.Connection) -> None:
    """按证据表重算 evidence_count / last_used / practice_projects。"""
    conn.execute(
        """
        UPDATE work_skills
        SET evidence_count = (
                SELECT COUNT(*) FROM skill_evidence se WHERE se.skill_id = work_skills.id
            ),
            practice_projects = (
                SELECT COUNT(DISTINCT se.title) FROM skill_evidence se
                WHERE se.skill_id = work_skills.id AND se.evidence_type = 'project'
            ),
            last_used = COALESCE(
                (SELECT MAX(se.date_created) FROM skill_evidence se WHERE se.skill_id = work_skills.id),
                last_used
            ),
            updated_at = CURRENT_TIMESTAMP
        """
    )
    conn.commit()


# ---------------------------------------------------------------- 日志 / 元数据


def log_payload(task: str, payload: dict) -> Path:
    """写 logs/<task>_<YYYYmmdd_HHMMSS>.json，并返回路径。"""
    ensure_dirs()
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = LOGS_DIR / f"{task}_{stamp}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def record_automation(
    conn: sqlite3.Connection,
    task_name: str,
    status: str,
    items_processed: int,
    elapsed: float,
    error_message: str | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO automation_log
            (task_name, status, items_processed, error_message, execution_time)
        VALUES (?, ?, ?, ?, ?)
        """,
        (task_name, status, items_processed, error_message, round(elapsed, 3)),
    )
    conn.commit()


class Timer:
    """简单计时器：with Timer() as t: ... t.elapsed"""

    def __enter__(self) -> "Timer":
        self.start = time.perf_counter()
        self.elapsed = 0.0
        return self

    def __exit__(self, *exc) -> None:
        self.elapsed = time.perf_counter() - self.start


# ---------------------------------------------------------------- 文件遍历


def iter_files(
    root: Path,
    suffixes: Sequence[str] = (".md",),
    skip_dirs: Iterable[str] | None = None,
) -> Iterator[Path]:
    """遍历目录下指定后缀的文件，自动跳过 .git/.venv/node_modules 等。"""
    if not root.exists():
        return
    skip = set(skip_dirs or SKIP_DIR_NAMES)
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        if path.suffix.lower() not in {s.lower() for s in suffixes}:
            continue
        if any(part in skip for part in path.relative_to(root).parts[:-1]):
            continue
        yield path


def human_size(num_bytes: float) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if num_bytes < 1024 or unit == "GB":
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    return f"{num_bytes:.1f} GB"


def read_text(path: Path, limit: int | None = None) -> str:
    """尽量以 UTF-8 读取，失败时退化为忽略错误。"""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        text = path.read_text(encoding="utf-8", errors="ignore")
    return text[:limit] if limit else text


def effective_level(
    evidence_count: int,
    *,
    verified: int = 0,
    days_since_last_use: int | None = None,
    has_production: bool = False,
) -> float:
    """按证据量估算技能等级（0-5），供 auto_level 与仪表盘共用。"""
    score = evidence_count * 0.5 + verified * 0.25
    if has_production:
        score += 1.0
    if days_since_last_use is not None and days_since_last_use <= 90:
        score += 0.5
    return round(min(score, 5.0), 1)


def bar(level: float, width: int = 10) -> str:
    """把 0-5 的等级画成纯 ASCII 进度条。"""
    filled = int(round(max(0.0, min(level, 5.0)) / 5 * width))
    return "#" * filled + "-" * (width - filled)


def pad_display(text: str, width: int) -> str:
    """按终端显示宽度补空格，避免中日韩字符导致表格错位。"""
    display_width = sum(
        2 if unicodedata.east_asian_width(char) in {"F", "W"} else 1
        for char in text
    )
    extra = display_width - len(text)
    return text.ljust(max(len(text), width - extra))


def days_since(value: str | None) -> int | None:
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%Y-%m-%d %H:%M:%S"):
        try:
            return (date.today() - datetime.strptime(value[: len(fmt) + 2].strip(), fmt).date()).days
        except (ValueError, TypeError):
            continue
    return None
