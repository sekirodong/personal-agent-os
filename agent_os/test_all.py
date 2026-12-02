"""离线集成冒烟测试：所有数据库和输出都写入临时目录。"""

from __future__ import annotations

import shutil
import tarfile
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from agent_os import common
from agent_os import backup_files, generate_skills_dashboard, import_resume_skills
from agent_os import scan_project_skills, sync_obsidian_index


class AgentOsSmokeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="agent-os-test-")
        self.root = Path(self.temp.name)
        self.old = {
            name: getattr(common, name)
            for name in (
                "ROOT", "DB_PATH", "SCHEMA_PATH", "PROJECTS_DIR", "RESUME_FILE",
                "VAULT_DIR", "VAULT_INDEX", "WORKSPACE_FILE", "LOGS_DIR",
                "REPORTS_DIR", "BACKUPS_DIR",
            )
        }
        self.addCleanup(self._restore)

        common.ROOT = self.root
        common.DB_PATH = self.root / "agent_os.db"
        common.SCHEMA_PATH = self.root / "tasks_mvp.sql"
        shutil.copy2(self.old["SCHEMA_PATH"], common.SCHEMA_PATH)
        common.PROJECTS_DIR = self.root / "hermes" / "experience" / "projects"
        common.RESUME_FILE = self.root / "hermes" / "周泽东_AI开发实习_简历.md"
        common.VAULT_DIR = self.root / "hermes" / "repos" / "vault"
        common.VAULT_INDEX = self.root / "hermes" / "repos" / "vault_index.json"
        common.WORKSPACE_FILE = common.VAULT_DIR / ".obsidian" / "workspace.json"
        common.LOGS_DIR = self.root / "logs"
        common.REPORTS_DIR = self.root / "reports"
        common.BACKUPS_DIR = self.root / "backups"

        common.PROJECTS_DIR.mkdir(parents=True)
        common.VAULT_DIR.mkdir(parents=True)
        (self.root / "hermes" / "experience").mkdir(parents=True, exist_ok=True)

    def _restore(self) -> None:
        for name, value in self.old.items():
            setattr(common, name, value)
        self.temp.cleanup()

    def test_scan_project_skills_continues_after_one_bad_file(self) -> None:
        good = common.PROJECTS_DIR / "good.md"
        bad = common.PROJECTS_DIR / "bad.md"
        partial = common.PROJECTS_DIR / "partial.md"
        good.write_text("# API Project\nBuilt with Python, Flask and Redis.", encoding="utf-8")
        bad.write_text("# Broken", encoding="utf-8")
        partial.write_text("# Partial\nBuilt with Python and Docker.", encoding="utf-8")
        original_read = common.read_text
        original_add = common.add_evidence

        def read_with_one_error(path: Path, limit: int | None = None) -> str:
            if path.name == "bad.md":
                raise OSError("simulated read error")
            return original_read(path, limit)

        def add_with_one_error(conn, skill_id, **kwargs):
            row = conn.execute("SELECT skill_name FROM work_skills WHERE id=?", (skill_id,)).fetchone()
            if kwargs.get("title") == "partial" and row["skill_name"] == "Docker":
                raise OSError("simulated evidence write error")
            return original_add(conn, skill_id, **kwargs)

        with patch.object(common, "read_text", side_effect=read_with_one_error), patch.object(
            common, "add_evidence", side_effect=add_with_one_error
        ):
            result = scan_project_skills.scan()

        self.assertEqual(len(result["file_errors"]), 2)
        self.assertIn("good.md", result["files"])
        self.assertNotIn("partial.md", result["files"])
        self.assertIn("Python", result["skills_found"])
        self.assertNotIn("Docker", result["skills_found"])
        self.assertEqual(result["new_evidence"], 3)
        self.assertTrue((common.LOGS_DIR / f"skill_scan_{date.today():%Y%m%d}.json").is_file())

    def test_import_resume_supports_table_and_bullets(self) -> None:
        resume = common.RESUME_FILE
        resume.parent.mkdir(parents=True, exist_ok=True)
        resume.write_text(
            "## 🛠️ 技术能力\n"
            "| 方向 | 技能 |\n| --- | --- |\n"
            "| 后端 | Python, Flask; Redis |\n"
            "- Docker / AWS\n"
            "## 项目经历\n- unrelated text\n",
            encoding="utf-8",
        )
        result = import_resume_skills.import_resume(resume)
        self.assertGreaterEqual(result["skills_count"], 5)
        self.assertIn("Flask", result["skills"])
        conn = common.connect()
        try:
            row = conn.execute(
                "SELECT COUNT(*) FROM skill_evidence WHERE evidence_type='resume'"
            ).fetchone()[0]
            self.assertGreaterEqual(row, 5)
        finally:
            conn.close()

    def test_dashboard_reports_real_learning_sessions_and_ascii_bars(self) -> None:
        conn = common.connect()
        try:
            skill_id = common.upsert_skill(conn, "Python")
            conn.execute(
                "INSERT INTO learning_sessions "
                "(skill_id, duration_minutes, activity_type, notes, session_date) "
                "VALUES (?, ?, ?, ?, ?)",
                (skill_id, 30, "practice", "fixture", date.today().isoformat()),
            )
            conn.commit()
            content, summary = generate_skills_dashboard.render(conn)
        finally:
            conn.close()
        self.assertIn("## 📚 最近学习记录", content)
        self.assertIn("30 分钟", content)
        self.assertIn("#", common.bar(3.0))
        self.assertIn("Python", content)
        self.assertEqual(summary["skills"], 1)

    def test_obsidian_index_reads_frontmatter_links_and_tags(self) -> None:
        (common.VAULT_DIR / "Alpha.md").write_text(
            "---\ntitle: Alpha\ncreated: 2024-08-15\ntags:\n  - AI\n  - 项目\n---\n"
            "# Alpha\n说明 #简历，参见 [[Beta#Demo|演示]]。",
            encoding="utf-8",
        )
        (common.VAULT_DIR / "Beta.md").write_text("# Beta\nPython project.", encoding="utf-8")
        result = sync_obsidian_index.build_index(common.VAULT_DIR)
        alpha = next(item for item in result["files"] if item["path"] == "Alpha.md")
        self.assertEqual(alpha["title"], "Alpha")
        self.assertEqual(alpha["created"], "2024-08-15")
        self.assertIn("AI", alpha["tags"])
        self.assertIn("简历", alpha["tags"])
        self.assertIn("Beta.md", alpha["resolved_links"])
        self.assertEqual(result["stats"]["total_files"], 2)

    def test_backup_includes_requested_files_and_does_not_prune_by_default(self) -> None:
        (self.root / "hermes" / "resume_job.md").write_text("resume", encoding="utf-8")
        (self.root / "hermes" / "experience" / "notes.txt").write_text("notes", encoding="utf-8")
        common.WORKSPACE_FILE.parent.mkdir(parents=True)
        common.WORKSPACE_FILE.write_text("{}", encoding="utf-8")
        conn = common.connect()
        conn.close()
        output = self.root / "backup-output"
        status = backup_files.main(["--out", str(output)])
        self.assertEqual(status, 0)
        archives = list(output.glob("backup_*.tar.gz"))
        self.assertEqual(len(archives), 1)
        with tarfile.open(archives[0], "r:gz") as archive:
            names = set(archive.getnames())
        self.assertIn("hermes/resume_job.md", names)
        self.assertIn("hermes/experience/notes.txt", names)
        self.assertIn("hermes/repos/vault/.obsidian/workspace.json", names)
        self.assertIn("agent_os.db", names)
        self.assertTrue((common.LOGS_DIR / f"backup_{date.today():%Y%m%d}.log").is_file())


if __name__ == "__main__":
    unittest.main(verbosity=2)
