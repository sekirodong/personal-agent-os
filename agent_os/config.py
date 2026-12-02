"""Central paths and defaults for the Personal Agent OS scripts."""

from __future__ import annotations

from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
HERMES_DIR = BASE_DIR / "hermes"
PROJECTS_DIR = HERMES_DIR / "experience" / "projects"
RESUME_FILE = HERMES_DIR / "resume.md"
VAULT_DIR = HERMES_DIR / "repos" / "vault"
VAULT_INDEX = HERMES_DIR / "repos" / "vault_index.json"
WORKSPACE_FILE = VAULT_DIR / ".obsidian" / "workspace.json"

DB_PATH = BASE_DIR / "agent_os.db"
CHECKPOINT_DB_PATH = BASE_DIR / "agent_os_checkpoints.db"
SCHEMA_PATH = BASE_DIR / "tasks_mvp.sql"
LOGS_DIR = BASE_DIR / "logs"
REPORTS_DIR = BASE_DIR / "reports"
BACKUPS_DIR = BASE_DIR / "backups"


