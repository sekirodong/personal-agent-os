"""Run the local, database-backed task board using only the Python standard library."""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sqlite3
import uuid
import webbrowser
from datetime import date, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

try:
    from . import common
    from .build_task_board import load_payload, render_html
except ImportError:  # pragma: no cover - direct script support
    import common  # type: ignore[no-redef]
    from build_task_board import load_payload, render_html  # type: ignore[no-redef]

VALID_STATUSES = {"inbox", "todo", "doing", "blocked", "done", "failed"}
FILE_SUFFIXES = {".md", ".txt", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".svg", ".docx"}
EDITABLE_FIELDS = {"title", "description", "category", "priority", "status", "job_target", "skills_required", "due_date", "start_date", "estimate_minutes", "project_id", "parent_task_id", "deliverable_path"}


def ensure_workspace_schema(conn: sqlite3.Connection) -> None:
    """Add project planning fields to existing personal task databases in place."""
    columns = {row[1] for row in conn.execute("PRAGMA table_info(tasks)")}
    for name, sql_type in (("start_date", "DATE"), ("estimate_minutes", "INTEGER"),
                           ("project_id", "TEXT"), ("parent_task_id", "TEXT")):
        if name not in columns:
            conn.execute(f"ALTER TABLE tasks ADD COLUMN {name} {sql_type}")
    conn.execute("""CREATE TABLE IF NOT EXISTS projects (
        id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT,
        start_date DATE, due_date DATE, status TEXT NOT NULL DEFAULT 'active',
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP
    )""")
    conn.commit()


class TaskBoardHandler(BaseHTTPRequestHandler):
    server_version = "AgentOSTaskBoard/1.0"

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("请求长度无效") from exc
        if length < 1 or length > 1_000_000:
            raise ValueError("请求内容为空或超过 1 MB")
        try:
            value = json.loads(self.rfile.read(length))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("请求不是有效的 JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("请求内容必须是 JSON 对象")
        return value

    @staticmethod
    def _validate(values: dict, partial: bool = False) -> dict:
        unknown = set(values) - EDITABLE_FIELDS
        if unknown:
            raise ValueError("包含不支持的字段：" + ", ".join(sorted(unknown)))
        data = dict(values)
        if not partial or "title" in data:
            raw_title = data.get("title", "")
            if not isinstance(raw_title, str):
                raise ValueError("任务标题必须是文本")
            title = raw_title.strip()
            if not title:
                raise ValueError("任务标题不能为空")
            if len(title) > 160:
                raise ValueError("任务标题不能超过 160 个字符")
            data["title"] = title
        if not partial or "category" in data:
            raw_category = data.get("category", "")
            if not isinstance(raw_category, str):
                raise ValueError("任务分类必须是文本")
            category = raw_category.strip()
            if not category:
                raise ValueError("请选择任务分类")
            data["category"] = category
        if "description" in data:
            data["description"] = str(data["description"] or "").strip() or None
        if "job_target" in data:
            data["job_target"] = str(data["job_target"] or "").strip() or None
        if "deliverable_path" in data:
            data["deliverable_path"] = str(data["deliverable_path"] or "").strip() or None
        if "priority" in data or not partial:
            try:
                priority = int(data.get("priority", 2))
            except (TypeError, ValueError) as exc:
                raise ValueError("优先级必须是 1、2 或 3") from exc
            if priority not in (1, 2, 3):
                raise ValueError("优先级必须是 1、2 或 3")
            data["priority"] = priority
        if "status" in data or not partial:
            status = str(data.get("status", "inbox"))
            if status not in VALID_STATUSES:
                raise ValueError("任务状态无效")
            data["status"] = status
        if "due_date" in data or not partial:
            due = str(data.get("due_date") or "").strip()
            try:
                date.fromisoformat(due) if due else None
            except ValueError as exc:
                raise ValueError("截止日期格式应为 YYYY-MM-DD") from exc
            data["due_date"] = due or None
        for field in ("start_date",):
            if field in data or not partial:
                raw = str(data.get(field) or "").strip()
                try:
                    date.fromisoformat(raw) if raw else None
                except ValueError as exc:
                    raise ValueError(f"{field} 日期格式应为 YYYY-MM-DD") from exc
                data[field] = raw or None
        if "estimate_minutes" in data or not partial:
            raw = data.get("estimate_minutes")
            if raw in (None, ""):
                data["estimate_minutes"] = None
            else:
                try:
                    minutes = int(raw)
                except (TypeError, ValueError) as exc:
                    raise ValueError("预计用时必须是正整数分钟") from exc
                if not 1 <= minutes <= 100000:
                    raise ValueError("预计用时必须是 1–100000 分钟")
                data["estimate_minutes"] = minutes
        if "project_id" in data:
            data["project_id"] = str(data["project_id"] or "").strip() or None
        if "parent_task_id" in data:
            data["parent_task_id"] = str(data["parent_task_id"] or "").strip() or None
        if "skills_required" in data or not partial:
            skills = data.get("skills_required", [])
            if isinstance(skills, str):
                skills = [item.strip() for item in skills.split(",") if item.strip()]
            if not isinstance(skills, list) or any(not isinstance(item, str) for item in skills):
                raise ValueError("所需技能必须是文本列表")
            data["skills_required"] = json.dumps(list(dict.fromkeys(s.strip() for s in skills if s.strip())), ensure_ascii=False)
        return data

    def _task(self, task_id: str) -> dict | None:
        conn = sqlite3.connect(common.DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            row = conn.execute(
                "SELECT id,title,description,category,status,priority,job_target,skills_required,created_at,due_date,start_date,estimate_minutes,project_id,parent_task_id,completed_at,deliverable_path FROM tasks WHERE id=?",
                (task_id,),
            ).fetchone()
            if row is None:
                return None
            task = dict(row)
            try:
                task["skills"] = json.loads(task["skills_required"] or "[]")
            except (TypeError, ValueError):
                task["skills"] = []
            return task
        finally:
            conn.close()

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/tasks":
            try:
                conn = sqlite3.connect(common.DB_PATH)
                try:
                    ensure_workspace_schema(conn)
                finally:
                    conn.close()
                self._json(200, load_payload(common.DB_PATH))
            except (sqlite3.Error, OSError) as exc:
                self._json(500, {"error": f"读取任务失败：{exc}"})
            return
        if path == "/api/projects":
            conn = sqlite3.connect(common.DB_PATH)
            conn.row_factory = sqlite3.Row
            try:
                ensure_workspace_schema(conn)
                projects = [dict(row) for row in conn.execute("SELECT * FROM projects ORDER BY COALESCE(due_date,'9999-12-31'), name")]
                self._json(200, {"projects": projects})
            except sqlite3.Error as exc:
                self._json(500, {"error": f"读取项目失败：{exc}"})
            finally:
                conn.close()
            return
        if path == "/api/files":
            query = parse_qs(urlparse(self.path).query)
            needle = str((query.get("q") or [""])[0]).strip().casefold()
            terms = [term for term in needle.split() if term]
            kind = str((query.get("type") or [""])[0]).lower()
            suffixes = {"all": FILE_SUFFIXES, "notes": {".md", ".txt"}, "pdf": {".pdf"}, "images": {".png", ".jpg", ".jpeg", ".webp", ".svg"}, "documents": {".docx", ".pdf"}}.get(kind, FILE_SUFFIXES)
            root = common.VAULT_DIR.resolve()
            files = []
            if root.exists():
                for current, dirs, names in os.walk(root):
                    dirs[:] = sorted(d for d in dirs if d not in common.SKIP_DIR_NAMES)
                    for name in sorted(names):
                        candidate = common.Path(current) / name
                        if candidate.suffix.lower() not in suffixes:
                            continue
                        relative = candidate.relative_to(root).as_posix()
                        snippet = ""
                        haystack = relative.casefold()
                        if candidate.suffix.lower() in {".md", ".txt"} and terms:
                            try:
                                content = candidate.read_text(encoding="utf-8", errors="ignore")[:200000]
                            except OSError:
                                content = ""
                            haystack += " " + content.casefold()
                            match_at = next((content.casefold().find(term) for term in terms if content.casefold().find(term) >= 0), -1)
                            if match_at >= 0:
                                snippet = " ".join(content[max(0, match_at - 50):match_at + 130].split())
                        if terms and not all(term in haystack for term in terms):
                            continue
                        files.append({"path": relative, "name": candidate.name, "type": candidate.suffix.lower(), "snippet": snippet})
                        if len(files) >= 200:
                            break
                    if len(files) >= 200:
                        break
            self._json(200, {"files": files, "root": str(root), "truncated": len(files) >= 200})
            return
        if path == "/api/file":
            relative = str((parse_qs(urlparse(self.path).query).get("path") or [""])[0])
            try:
                root = common.VAULT_DIR.resolve()
                target = (root / relative).resolve()
                if root not in target.parents or target.suffix.lower() not in FILE_SUFFIXES or not target.is_file():
                    raise ValueError("文件路径无效")
                body = target.read_bytes()
            except (OSError, ValueError) as exc:
                self._json(404, {"error": str(exc) or "文件不存在"})
                return
            self.send_response(200)
            self.send_header("Content-Type", mimetypes.guess_type(str(target))[0] or "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
            return
        if path != "/":
            self._json(404, {"error": "未找到请求的页面或接口"})
            return
        try:
            body = render_html(load_payload(common.DB_PATH)).encode("utf-8")
        except (sqlite3.Error, OSError) as exc:
            self._json(500, {"error": f"读取任务失败：{exc}"})
            return
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path == "/api/projects":
            try:
                body = self._read_json()
                name = str(body.get("name") or "").strip()
                if not name or len(name) > 120:
                    raise ValueError("项目名称必填，且不能超过 120 个字符")
                start = str(body.get("start_date") or date.today().isoformat())
                end = str(body.get("due_date") or start)
                start_date, end_date = date.fromisoformat(start), date.fromisoformat(end)
                if end_date < start_date:
                    raise ValueError("项目结束日期不能早于开始日期")
                project_id = "PROJ-" + uuid.uuid4().hex[:8].upper()
                conn = sqlite3.connect(common.DB_PATH)
                conn.row_factory = sqlite3.Row
                try:
                    ensure_workspace_schema(conn)
                    conn.execute("INSERT INTO projects (id,name,description,start_date,due_date,status) VALUES (?,?,?,?,?,'active')",
                                 (project_id, name, str(body.get("description") or "").strip() or None, start, end))
                    created = []
                    if body.get("template") == "video":
                        phases = [("脚本", 0.10), ("拍摄", 0.38), ("剪辑", 0.68), ("发布", 0.90)]
                        span = max((end_date - start_date).days, 3)
                        for index, (phase, ratio) in enumerate(phases):
                            phase_date = start_date + __import__("datetime").timedelta(days=round(span * ratio))
                            task_id = f"TASK-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
                            conn.execute("""INSERT INTO tasks (id,title,description,category,status,priority,created_at,due_date,start_date,estimate_minutes,project_id,parent_task_id)
                                           VALUES (?,?,?,'项目','todo',2,CURRENT_TIMESTAMP,?,?,?,?,NULL)""",
                                         (task_id, f"{phase}：{name}", f"由视频项目模板「{name}」生成", phase_date.isoformat(), start.isoformat() if index == 0 else (start_date + __import__("datetime").timedelta(days=round(span * phases[index-1][1]))).isoformat(), 120, project_id))
                            row = conn.execute("SELECT * FROM tasks WHERE id=?", (task_id,)).fetchone()
                            created.append(dict(row))
                    conn.commit()
                    project = dict(conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone())
                finally:
                    conn.close()
                self._json(201, {"project": project, "tasks": created})
            except (ValueError, sqlite3.Error) as exc:
                self._json(400 if isinstance(exc, ValueError) else 500, {"error": str(exc)})
            return
        if path != "/api/tasks":
            self._json(404, {"error": "未找到请求的接口"})
            return
        try:
            data = self._validate(self._read_json())
            task_id = f"TASK-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
            conn = sqlite3.connect(common.DB_PATH)
            try:
                ensure_workspace_schema(conn)
                conn.execute(
                    """INSERT INTO tasks (id,title,description,category,status,priority,job_target,
                       skills_required,created_at,due_date,start_date,estimate_minutes,project_id,parent_task_id,completed_at,deliverable_path)
                       VALUES (?,?,?,?,?,?,?,?,CURRENT_TIMESTAMP,?,?,?,?,?,?,?)""",
                    (task_id, data["title"], data.get("description"), data["category"], data["status"],
                     data["priority"], data.get("job_target"), data["skills_required"], data["due_date"], data.get("start_date"),
                     data.get("estimate_minutes"), data.get("project_id"), data.get("parent_task_id"),
                     datetime.now().isoformat(timespec="seconds") if data["status"] == "done" else None,
                     data.get("deliverable_path")),
                )
                conn.commit()
            finally:
                conn.close()
            self._json(201, {"task": self._task(task_id)})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._json(500, {"error": f"保存任务失败：{exc}"})

    def do_PATCH(self) -> None:  # noqa: N802
        prefix = "/api/tasks/"
        path = unquote(urlparse(self.path).path)
        if not path.startswith(prefix):
            self._json(404, {"error": "未找到请求的接口"})
            return
        task_id = path[len(prefix):]
        if not task_id or "/" in task_id:
            self._json(400, {"error": "任务 ID 无效"})
            return
        try:
            data = self._validate(self._read_json(), partial=True)
            if not data:
                raise ValueError("没有可保存的更改")
            columns = dict(data)
            if "status" in data:
                columns["completed_at"] = datetime.now().isoformat(timespec="seconds") if data["status"] == "done" else None
            assignments = ",".join(f"{name}=?" for name in columns)
            conn = sqlite3.connect(common.DB_PATH)
            try:
                ensure_workspace_schema(conn)
                if data.get("status") == "doing":
                    active_count = conn.execute("SELECT COUNT(*) FROM tasks WHERE status='doing' AND id<>?", (task_id,)).fetchone()[0]
                    if active_count >= 5:
                        raise ValueError("进行中的重点任务最多 5 项；先完成或移出一项再开始新的任务。")
                cursor = conn.execute(f"UPDATE tasks SET {assignments} WHERE id=?", (*columns.values(), task_id))
                conn.commit()
            finally:
                conn.close()
            if not cursor.rowcount:
                self._json(404, {"error": "任务不存在或已被删除"})
                return
            self._json(200, {"task": self._task(task_id)})
        except ValueError as exc:
            self._json(400, {"error": str(exc)})
        except sqlite3.Error as exc:
            self._json(500, {"error": f"更新任务失败：{exc}"})

    def do_DELETE(self) -> None:  # noqa: N802
        prefix = "/api/tasks/"
        path = unquote(urlparse(self.path).path)
        task_id = path[len(prefix):] if path.startswith(prefix) else ""
        if not task_id or "/" in task_id:
            self._json(404, {"error": "未找到任务"})
            return
        try:
            conn = sqlite3.connect(common.DB_PATH)
            try:
                cursor = conn.execute("DELETE FROM tasks WHERE id=?", (task_id,))
                conn.commit()
            finally:
                conn.close()
            if not cursor.rowcount:
                self._json(404, {"error": "任务不存在或已被删除"})
                return
            self._json(200, {"deleted": task_id})
        except sqlite3.Error as exc:
            self._json(500, {"error": f"删除任务失败：{exc}"})

    def log_message(self, fmt: str, *args) -> None:
        print(f"[task-board] {self.address_string()} - {fmt % args}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="启动本机任务台（数据写入 agent_os.db）")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址；默认仅本机可访问")
    parser.add_argument("--port", type=int, default=8765, help="监听端口")
    parser.add_argument("--open", action="store_true", help="启动后打开浏览器")
    args = parser.parse_args(argv)
    server = ThreadingHTTPServer((args.host, args.port), TaskBoardHandler)
    url = f"http://{args.host}:{args.port}/"
    print(f"任务台已启动：{url}")
    print(f"数据库：{common.DB_PATH}")
    print("按 Ctrl+C 停止。")
    if args.open:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n正在关闭任务台…")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
