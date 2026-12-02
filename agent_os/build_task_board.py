"""把 agent_os.db 里的任务表渲染成一个自包含的任务看板 HTML 快照。

快照不依赖任何前端库、不联网，双击即可打开；任务写入功能请通过
``python -m agent_os.task_board_server`` 启动本机服务版。

用法::

    python -m agent_os.build_task_board
    python -m agent_os.build_task_board --out reports/tasks_board.html
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import date, datetime
from pathlib import Path

try:  # 支持 python -m 与脚本两种跑法
    from . import common
except ImportError:  # pragma: no cover
    import common  # type: ignore[no-redef]

TASK = "build_task_board"

STATUS_ORDER = ["inbox", "todo", "doing", "blocked", "done", "failed"]


def load_payload(db_path: Path) -> dict:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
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
        tasks = []
        for row in conn.execute(
            """
            SELECT id, title, description, category, status, priority, job_target,
                   skills_required, created_at, due_date, start_date, estimate_minutes,
                   project_id, parent_task_id, completed_at, deliverable_path
            FROM tasks ORDER BY priority, created_at DESC
            """
        ):
            item = dict(row)
            skills = item.get("skills_required")
            try:
                item["skills"] = json.loads(skills) if skills else []
            except (TypeError, ValueError):
                item["skills"] = []
            tasks.append(item)

        by_status: dict[str, int] = {s: 0 for s in STATUS_ORDER}
        by_category: dict[str, int] = {}
        for task in tasks:
            by_status[task["status"]] = by_status.get(task["status"], 0) + 1
            by_category[task["category"]] = by_category.get(task["category"], 0) + 1

        def count(sql: str) -> int:
            try:
                return conn.execute(sql).fetchone()[0]
            except sqlite3.Error:
                return 0

        automation = [
            {"name": r["task_name"], "status": r["status"], "at": r["ran_at"]}
            for r in conn.execute(
                "SELECT task_name, status, ran_at FROM automation_log ORDER BY id DESC LIMIT 6"
            )
        ]
        try:
            projects = [dict(r) for r in conn.execute("SELECT * FROM projects ORDER BY COALESCE(due_date,'9999-12-31'), name")]
        except sqlite3.Error:
            projects = []

        return {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "db_path": str(db_path.relative_to(common.ROOT)) if db_path.is_relative_to(common.ROOT) else str(db_path),
            "status_order": STATUS_ORDER,
            "stats": {
                "total": len(tasks),
                "by_status": by_status,
                "by_category": dict(sorted(by_category.items(), key=lambda kv: -kv[1])),
                "skills": count("SELECT COUNT(*) FROM work_skills"),
                "evidence": count("SELECT COUNT(*) FROM skill_evidence"),
                "automation": automation,
            },
            "tasks": tasks,
            "projects": projects,
        }
    finally:
        conn.close()


HTML = r"""<!doctype html>
<html lang="zh-CN" data-theme="auto">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>任务台 · agent_os</title>
<style>
:root{
  --bg:#f6f7f9; --panel:#fff; --panel-2:#fbfbfc; --text:#1a1d21; --muted:#6b7280;
  --line:#e5e7eb; --line-strong:#d1d5db; --accent:#3b6ef6;
  --p1:#ef4444; --p2:#f59e0b; --p3:#94a3b8;
  --st-inbox:#94a3b8; --st-todo:#3b82f6; --st-doing:#f59e0b;
  --st-blocked:#ef4444; --st-done:#22c55e; --st-failed:#b91c1c;
  --shadow:0 1px 2px rgba(16,24,40,.06),0 8px 24px rgba(16,24,40,.06);
  --radius:12px;
}
html[data-theme="dark"]{
  --bg:#0f1115; --panel:#171a20; --panel-2:#1c2027; --text:#e6e8eb; --muted:#9aa4b2;
  --line:#2a3038; --line-strong:#3a424d; --accent:#7aa2ff;
  --shadow:0 1px 2px rgba(0,0,0,.4),0 10px 30px rgba(0,0,0,.35);
}
@media (prefers-color-scheme: dark){
  html[data-theme="auto"]{
    --bg:#0f1115; --panel:#171a20; --panel-2:#1c2027; --text:#e6e8eb; --muted:#9aa4b2;
    --line:#2a3038; --line-strong:#3a424d; --accent:#7aa2ff;
    --shadow:0 1px 2px rgba(0,0,0,.4),0 10px 30px rgba(0,0,0,.35);
  }
}
*{box-sizing:border-box}
[hidden]{display:none !important}
body{margin:0;background:var(--bg);color:var(--text);
  font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI","Noto Sans SC",system-ui,sans-serif}
button,input,select{font:inherit;color:inherit}
.bar{position:sticky;top:0;z-index:20;display:flex;gap:10px 16px;align-items:center;
  padding:12px 20px;background:color-mix(in srgb,var(--panel) 92%,transparent);
  backdrop-filter:blur(8px);border-bottom:1px solid var(--line);flex-wrap:wrap}
.bar-left,.bar-right{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.bar-right{margin-left:auto}
.spacer{display:none}
.brand{font-weight:700;font-size:15px;display:flex;align-items:baseline;gap:8px}
.brand .sub{font-weight:400;font-size:12px;color:var(--muted)}
.counts{display:flex;gap:6px;flex-wrap:wrap}
.pill{display:inline-flex;align-items:center;gap:6px;padding:3px 9px;border-radius:999px;
  background:var(--panel-2);border:1px solid var(--line);font-size:12px;color:var(--muted)}
.dot{width:7px;height:7px;border-radius:50%}
.spacer{flex:1}
input[type=search],select{padding:7px 10px;border:1px solid var(--line);border-radius:9px;
  background:var(--panel);min-width:96px;outline:none}
input[type=search]{min-width:210px}
input[type=search]:focus,select:focus{border-color:var(--accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--accent) 18%,transparent)}
.seg{display:inline-flex;background:var(--panel-2);border:1px solid var(--line);border-radius:10px;padding:2px}
.seg button{border:0;background:transparent;padding:6px 12px;border-radius:8px;cursor:pointer;color:var(--muted)}
.seg button[aria-selected=true]{background:var(--panel);color:var(--text);box-shadow:var(--shadow)}
.iconbtn{border:1px solid var(--line);background:var(--panel);border-radius:9px;padding:6px 10px;cursor:pointer}
.page{max-width:1440px;margin:0 auto;padding:28px 28px 12px}
.page-head{display:flex;align-items:flex-end;justify-content:space-between;gap:16px;margin:0 0 20px}
.eyebrow{font-size:12px;color:var(--muted);margin-bottom:5px}
.page-head h1{font-size:26px;line-height:1.2;margin:0;letter-spacing:-.03em}
.page-head p{margin:7px 0 0;color:var(--muted);font-size:13px}
.primary{border:0;background:var(--accent);color:#fff;border-radius:9px;padding:9px 14px;font-weight:600;cursor:pointer;white-space:nowrap}
.primary:hover{filter:brightness(1.06)}
.overview{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:22px}
.summary{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px 16px;min-height:82px}
.summary .label{color:var(--muted);font-size:12px;display:flex;gap:7px;align-items:center}
.summary .value{font-size:23px;line-height:1.2;font-weight:650;margin-top:7px;font-variant-numeric:tabular-nums}
.summary.alert .value{color:var(--p1)}
.summary[data-scope]{cursor:pointer;transition:border-color .12s,transform .12s}
.summary[data-scope]:hover{border-color:var(--line-strong);transform:translateY(-1px)}
.section-head{display:flex;align-items:center;justify-content:space-between;gap:12px;margin:0 0 10px}
.section-head h2{font-size:15px;margin:0;font-weight:650}
.quickfilters{display:flex;gap:5px;overflow:auto;padding:2px 0 10px}
.quickfilters button{border:1px solid transparent;background:transparent;border-radius:8px;padding:7px 11px;color:var(--muted);cursor:pointer;white-space:nowrap}
.quickfilters button:hover{background:var(--panel-2);color:var(--text)}
.quickfilters button[aria-pressed=true]{background:var(--panel);border-color:var(--line);box-shadow:var(--shadow);color:var(--text);font-weight:600}
.quickfilters .n{margin-left:6px;color:var(--muted);font-size:11px}
.toolbar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.toolbar .grow{flex:1}
.table-scroll{overflow-x:auto;border:1px solid var(--line);border-radius:12px;background:var(--panel)}
.task-title{font-weight:600;display:block;color:var(--text);max-width:560px;line-height:1.45}
.task-sub{display:block;margin-top:3px;color:var(--muted);font-size:11px}
.status-tag{display:inline-flex;align-items:center;gap:6px;border:1px solid var(--line);background:var(--panel-2);border-radius:999px;padding:3px 9px;white-space:nowrap;font-size:12px}
.status-tag .dot{width:6px;height:6px}
.due{white-space:nowrap;color:var(--muted);font-size:12px}
.due.today{color:var(--accent);font-weight:600}
.due.overdue{color:var(--p1);font-weight:600}
.pri-mark{font-size:12px;white-space:nowrap}
.row-status{min-width:100px;padding:5px 8px;border:1px solid var(--line);border-radius:8px;background:var(--panel);font-size:12px;cursor:pointer}
.empty-state{padding:42px 20px;text-align:center;color:var(--muted)}
.empty-state strong{display:block;color:var(--text);font-size:14px;margin-bottom:5px}
.modal-backdrop{position:fixed;inset:0;background:rgba(15,20,30,.42);z-index:70;display:grid;place-items:center;padding:16px}
.modal{width:min(520px,100%);max-height:calc(100vh - 32px);overflow-y:auto;background:var(--panel);border:1px solid var(--line);border-radius:16px;box-shadow:0 24px 80px rgba(0,0,0,.24);padding:20px}
.modal-head{display:flex;justify-content:space-between;align-items:flex-start;margin-bottom:18px}
.modal-head h2{margin:0;font-size:18px}
.modal-head p{margin:5px 0 0;color:var(--muted);font-size:12px}
.form-grid{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.field{display:grid;gap:6px}.field.full{grid-column:1/-1}.field label{font-size:12px;color:var(--muted)}
.field input,.field textarea,.field select{width:100%;min-width:0;padding:9px 10px;border:1px solid var(--line);border-radius:8px;background:var(--panel);outline:none}
.field textarea{min-height:86px;resize:vertical}
.form-note{font-size:11px;color:var(--muted);line-height:1.5;margin:14px 0}
.modal-actions{display:flex;justify-content:flex-end;gap:8px}
.secondary{border:1px solid var(--line);background:var(--panel);border-radius:9px;padding:8px 12px;cursor:pointer}
.form-error{color:var(--p1);font-size:12px;min-height:0;margin-top:8px}
.form-error:not(:empty){padding:8px 10px;background:color-mix(in srgb,var(--p1) 8%,var(--panel));border-radius:8px}
.drawer-actions{display:flex;justify-content:space-between;gap:8px;margin:14px 0 4px}
.task-timestamps{display:flex;justify-content:space-between;gap:8px;color:var(--muted);font-size:11px;margin-top:12px}
.task-timestamps b{font-weight:500;color:var(--text)}
.date-filter{font-size:11px;color:var(--muted);display:flex;align-items:center;gap:5px}
.date-filter input{width:132px;min-width:0;padding:7px 8px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.clear-filter{border:0;background:transparent;color:var(--accent);cursor:pointer;padding:6px}
.workspace-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));grid-auto-rows:minmax(110px,auto);gap:12px;margin:0 28px 24px;max-width:1384px;align-items:stretch}
.widget[data-size="wide"]{grid-column:span 2}.widget[data-size="tall"]{grid-row:span 2}
.widget{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:15px;min-width:0}
.widget h2{font-size:14px;margin:0 0 10px}.widget-head{display:flex;align-items:center;gap:8px}.widget-head h2{flex:1}.widget-head button{display:none;border:1px solid var(--line);background:var(--panel-2);border-radius:6px;padding:3px 7px;cursor:pointer;color:var(--muted)}
.arranging .widget-head button{display:inline-flex}.arranging .widget{outline:1px dashed var(--accent);outline-offset:1px}.arranging .widget[draggable=true]{cursor:grab}
.widget-sub{font-size:12px;color:var(--muted);margin:-5px 0 12px}
.focus-list{display:grid;gap:7px}.focus-item{display:flex;align-items:center;gap:9px;border:1px solid var(--line);border-radius:9px;padding:9px 10px;min-width:0}
.focus-item .focus-name{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-weight:550}
.focus-item button{border:1px solid var(--line);background:var(--panel);border-radius:7px;padding:4px 8px;cursor:pointer;font-size:12px}
.timer{display:flex;align-items:center;gap:10px}.timer-time{font-size:27px;font-weight:700;font-variant-numeric:tabular-nums;min-width:76px}.timer select{flex:1;min-width:0}
.project-form{display:grid;grid-template-columns:2fr 1fr 1fr 1fr auto;gap:8px;align-items:end;margin-bottom:18px}
.project-form input,.project-form select{min-width:0;width:100%;padding:8px;border:1px solid var(--line);border-radius:8px;background:var(--panel)}
.gantt{display:grid;gap:7px}.gantt-head,.gantt-row{display:grid;grid-template-columns:minmax(170px,260px) minmax(500px,1fr);gap:12px;align-items:center}
.gantt-track{position:relative;height:34px;border-bottom:1px solid var(--line);background:repeating-linear-gradient(to right,transparent 0,transparent calc(10% - 1px),var(--line) calc(10% - 1px),var(--line) 10%)}
.gantt-bar{position:absolute;top:6px;height:21px;min-width:8px;border-radius:6px;background:var(--accent);color:white;padding:1px 7px;font-size:11px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis}
.gantt-bar.done{background:#28a16a}.gantt-bar.blocked{background:#dc654d}.gantt-name{font-size:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.reading-tools{display:flex;gap:8px;align-items:center;margin:10px 0}.book-list{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px}
.book-card{border:1px solid var(--line);border-radius:10px;padding:12px;background:var(--panel-2)}.book-card strong{display:block;margin-bottom:6px}.book-card progress{width:100%;height:7px}.quote{border-left:2px solid var(--accent);padding:5px 9px;margin:8px 0;color:var(--muted);font-size:12px;white-space:pre-wrap}
.board{display:grid;grid-auto-flow:column;grid-auto-columns:minmax(232px,1fr);gap:14px;
  padding:18px 20px 8px;overflow-x:auto;align-items:start}
.col{background:var(--panel-2);border:1px solid var(--line);border-radius:var(--radius);padding:10px;min-height:120px}
.col h2{margin:2px 2px 10px;font-size:13px;font-weight:600;display:flex;align-items:center;gap:8px;color:var(--muted)}
.col h2 .n{margin-left:auto;font-variant-numeric:tabular-nums;color:var(--muted);font-weight:500}
.cards{display:flex;flex-direction:column;gap:8px;min-height:40px}
.card{position:relative;background:var(--panel);border:1px solid var(--line);border-radius:10px;
  padding:10px 12px 10px 14px;cursor:pointer;box-shadow:var(--shadow);transition:transform .12s,border-color .12s}
.card:hover{transform:translateY(-1px);border-color:var(--line-strong)}
.card::before{content:"";position:absolute;left:0;top:8px;bottom:8px;width:3px;border-radius:3px;background:var(--p3)}
.card.p1::before{background:var(--p1)} .card.p2::before{background:var(--p2)}
.card h3{margin:0 0 6px;font-size:13.5px;font-weight:600;line-height:1.45;
  display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
.meta{display:flex;gap:6px;flex-wrap:wrap;align-items:center;font-size:11.5px;color:var(--muted)}
.chip{padding:1px 7px;border-radius:6px;background:var(--panel-2);border:1px solid var(--line)}
.chip.pri{font-weight:600}
.chip.over{color:#fff;background:var(--p1);border-color:var(--p1)}
.mono{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;color:var(--muted)}
.empty{padding:14px;text-align:center;color:var(--muted);font-size:12.5px;border:1px dashed var(--line-strong);border-radius:10px}
table{width:100%;border-collapse:collapse;background:var(--panel);border:0;border-radius:0;overflow:hidden}
th,td{text-align:left;padding:9px 12px;border-bottom:1px solid var(--line);font-size:13px;vertical-align:top}
th{font-size:12px;color:var(--muted);font-weight:600;cursor:pointer;user-select:none;white-space:nowrap}
th:hover{color:var(--text)}
tbody tr:hover{background:var(--panel-2);cursor:pointer}
tbody tr:last-child td{border-bottom:0}
.wrap{padding:0 28px 12px;max-width:1440px;margin:0 auto}
.drawer{position:fixed;top:0;right:0;bottom:0;width:min(460px,92vw);background:var(--panel);
  border-left:1px solid var(--line);box-shadow:-12px 0 40px rgba(0,0,0,.18);z-index:40;
  transform:translateX(102%);transition:transform .22s ease;display:flex;flex-direction:column}
.drawer.open{transform:none}
.drawer header{display:flex;align-items:flex-start;gap:10px;padding:16px 18px;border-bottom:1px solid var(--line)}
.drawer header h3{margin:0;font-size:16px;line-height:1.4}
.drawer .body{padding:16px 18px;overflow:auto;display:grid;gap:14px;align-content:start}
.kv{display:grid;grid-template-columns:88px 1fr;gap:8px 12px;font-size:13px}
.kv dt{color:var(--muted);font-size:12.5px}
.kv dd{margin:0}
.section-title{font-size:12px;color:var(--muted);font-weight:600;letter-spacing:.02em;text-transform:uppercase}
pre{background:var(--panel-2);border:1px solid var(--line);border-radius:9px;padding:10px 12px;
  overflow:auto;font-size:12px;margin:0}
.footer{padding:14px 20px 24px;color:var(--muted);font-size:12px;display:flex;gap:16px;flex-wrap:wrap;align-items:center}
.footer .sep{opacity:.4}
.toast{position:fixed;left:50%;bottom:24px;transform:translate(-50%,20px);opacity:0;
  background:var(--text);color:var(--bg);padding:8px 14px;border-radius:999px;font-size:12.5px;
  transition:.2s;z-index:60;pointer-events:none}
.toast.show{opacity:1;transform:translate(-50%,0)}
@media (max-width:720px){
  .board{grid-auto-flow:row;grid-auto-columns:auto;grid-template-columns:1fr;padding:14px}
  .page{padding:22px 14px 8px}.page-head{align-items:flex-start}.page-head h1{font-size:23px}
  .overview{gap:8px}.summary{padding:11px;min-height:72px}.summary .value{font-size:20px}
  .form-grid{grid-template-columns:1fr}.field.full{grid-column:auto}
  .wrap{padding:0 14px 12px}.toolbar{align-items:stretch}.toolbar input[type=search]{min-width:100%}
  .toolbar select{flex:1}.date-filter{flex:1}.date-filter input{width:100%}.table-scroll{border:0;background:transparent}table{min-width:650px}
  .bar{padding:10px 14px}
  .workspace-grid{grid-template-columns:1fr;margin:0 14px 20px}.project-form{grid-template-columns:1fr 1fr}.gantt-head,.gantt-row{grid-template-columns:130px minmax(500px,1fr);overflow:auto}
  .widget[data-size="wide"],.widget[data-size="tall"]{grid-column:span 1;grid-row:span 1}
}
</style>
</head>
<body>
<div class="bar">
  <div class="bar-left">
    <div class="brand">任务台 <span class="sub" id="dbpath"></span></div>
    <div class="seg" role="tablist" aria-label="工作台模块">
      <button role="tab" data-page="tasks" aria-selected="true">任务</button>
      <button role="tab" data-page="projects" aria-selected="false">项目甘特图</button>
      <button role="tab" data-page="reading" aria-selected="false">微信读书</button>
    </div>
  </div>
  <div class="bar-right">
  <button class="iconbtn" id="arrangeBoard" title="调整卡片布局">调整布局</button><button class="iconbtn" id="theme" title="切换主题">◐</button>
  </div>
</div>

<main>
<div id="tasksPage">
  <div class="page">
    <div class="page-head">
      <div><div class="eyebrow" id="todayLabel"></div><h1>我的任务</h1><p>把注意力放在当前最重要的事情上。</p></div>
      <button class="primary" id="addTask">＋ 新建任务</button>
    </div>
    <section class="overview" aria-label="任务概览">
      <article class="summary" data-scope="open" tabindex="0" role="button" aria-label="筛选未完成任务"><div class="label">待完成</div><div class="value" id="openCount">0</div></article>
      <article class="summary" data-scope="today" tabindex="0" role="button" aria-label="筛选今天到期任务"><div class="label">今天到期</div><div class="value" id="todayCount">0</div></article>
      <article class="summary alert" data-scope="overdue" tabindex="0" role="button" aria-label="筛选逾期未完成任务"><div class="label">逾期未完成</div><div class="value" id="overdueCount">0</div></article>
    </section>
  </div>
  <section class="workspace-grid" aria-label="今日工作台组件">
    <article class="widget" data-widget="focus" data-size="tall" draggable="false">
      <div class="widget-head"><h2>今日重点 <span class="pill" id="focusCount">0 / 5</span></h2><button type="button" class="arrange-handle" title="拖动卡片">↕</button><button type="button" class="widget-size" title="切换卡片尺寸">尺寸</button></div>
      <p class="widget-sub">把最多 5 项放在进行中，完成一项后再加入下一项。</p>
      <div class="focus-list" id="focusList"></div>
      <div class="form-error" id="focusHint" role="status"></div>
    </article>
    <article class="widget" data-widget="timer" data-size="small" draggable="false">
      <div class="widget-head"><h2>番茄钟</h2><button type="button" class="arrange-handle" title="拖动卡片">↕</button><button type="button" class="widget-size" title="切换卡片尺寸">尺寸</button></div>
      <p class="widget-sub">计时可以关联到当前重点任务。</p>
      <div class="timer"><span class="timer-time" id="timerDisplay">25:00</span><select id="timerTask" aria-label="关联任务"></select></div>
      <div class="reading-tools"><button class="primary" id="timerStart">开始专注</button><button class="secondary" id="timerReset">重置</button><span class="pill" id="timerState">待开始</span></div>
    </article>
    <article class="widget" data-widget="docs" data-size="wide" draggable="false">
      <div class="widget-head"><h2>知识文件</h2><button type="button" class="arrange-handle" title="拖动卡片">↕</button><button type="button" class="widget-size" title="切换卡片尺寸">尺寸</button></div><p class="widget-sub">在 Obsidian 知识库中搜索文件名和笔记内容，可筛选笔记、PDF、图片和文档。</p>
      <div class="reading-tools"><input type="search" id="docsSearch" placeholder="搜索文件名" aria-label="搜索知识文件"><select id="docsType" aria-label="文件类型"><option value="all">所有类型</option><option value="notes">笔记</option><option value="pdf">PDF</option><option value="images">图片</option><option value="documents">文档</option></select><button class="secondary" id="searchDocs">搜索</button></div>
      <div class="book-list"><div><div class="section-title">搜索结果</div><div class="focus-list" id="docsResults"></div></div><div><div class="section-title">书签</div><div class="focus-list" id="docBookmarks"></div><div class="section-title" style="margin-top:14px">最近打开</div><div class="focus-list" id="docRecent"></div></div></div>
    </article>
  </section>
  <div class="page">
    <div class="section-head"><h2>任务清单</h2><div class="seg" role="tablist" aria-label="视图切换">
      <button role="tab" data-view="list" aria-selected="true">列表</button>
      <button role="tab" data-view="board" aria-selected="false">看板</button>
    </div></div>
    <nav class="quickfilters" aria-label="快捷筛选">
      <button data-scope="all" aria-pressed="true">全部任务 <span class="n" id="allQuickCount"></span></button>
      <button data-scope="open" aria-pressed="false">未完成 <span class="n" id="openQuickCount"></span></button>
      <button data-scope="today" aria-pressed="false">今天 <span class="n" id="todayQuickCount"></span></button>
      <button data-scope="overdue" aria-pressed="false">逾期 <span class="n" id="overdueQuickCount"></span></button>
      <button data-scope="inbox" aria-pressed="false">收集箱 <span class="n" id="inboxQuickCount"></span></button>
    </nav>
    <div class="toolbar">
      <input type="search" id="q" placeholder="搜索任务标题、描述或 ID" title="按 / 聚焦搜索，Esc 关闭详情" aria-label="搜索任务">
      <select id="fStatus" aria-label="按状态筛选"><option value="">全部状态</option></select>
      <select id="fCat" aria-label="按分类筛选"><option value="">全部分类</option></select>
      <select id="fPri" aria-label="按优先级筛选">
        <option value="">全部优先级</option><option value="1">高优先级</option>
        <option value="2">中优先级</option><option value="3">低优先级</option>
      </select>
      <label class="date-filter">截止 <input type="date" id="fDueFrom" aria-label="截止日期从"></label>
      <label class="date-filter">至 <input type="date" id="fDueTo" aria-label="截止日期到"></label>
      <button class="clear-filter" id="clearFilters" type="button">清除筛选</button>
      <span class="grow"></span>
      <label class="pill" title="显示没有任务的空列"><input type="checkbox" id="showEmpty" style="margin:0"> 空列</label>
    </div>
  </div>
  <section id="board" class="board" aria-label="看板视图"></section>
  <section id="list" hidden class="wrap" aria-label="列表视图"></section>
</div>
  <section class="page" id="projectsPage" hidden>
    <div class="page-head"><div><div class="eyebrow">项目计划</div><h1>项目甘特图</h1><p>项目、阶段任务和完成状态共用同一份任务数据。</p></div></div>
    <section class="overview" aria-label="项目统计"><article class="summary"><div class="label">进行中的项目</div><div class="value" id="projectActive">0</div></article><article class="summary"><div class="label">项目任务完成率</div><div class="value" id="projectProgress">0%</div></article><article class="summary"><div class="label">本月视频发布</div><div class="value" id="monthlyPublished">0</div></article></section>
    <form class="project-form" id="newProjectForm">
      <label class="field"><span>项目名称</span><input name="name" required maxlength="120" placeholder="例如：工作台分享视频"></label>
      <label class="field"><span>开始日期</span><input name="start_date" type="date" required></label>
      <label class="field"><span>结束日期</span><input name="due_date" type="date" required></label>
      <label class="field"><span>模板</span><select name="template"><option value="">空白项目</option><option value="video">视频制作（脚本/拍摄/剪辑/发布）</option></select></label>
      <button class="primary" type="submit">创建项目</button>
    </form>
    <div class="form-error" id="projectError" role="alert"></div>
    <div class="widget"><div class="gantt" id="gantt"></div></div>
  </section>
  <section class="page" id="readingPage" hidden>
    <div class="page-head"><div><div class="eyebrow">阅读与摘录</div><h1>微信读书</h1><p>导入书籍和划线数据，在这里查看进度并回顾摘录。</p></div></div>
    <div class="widget"><div class="reading-tools"><label class="secondary" for="readingImport">导入 JSON</label><input id="readingImport" type="file" accept="application/json,.json" hidden><button class="secondary" id="readingExport">导出备份</button><span class="widget-sub">支持 books 数组；字段可包含 title、progress、highlights、comments。</span></div><div class="book-list" id="bookList"></div></div>
  </section>
</main>

<footer class="footer" id="footer"></footer>

<aside class="drawer" id="drawer" aria-hidden="true">
  <header>
    <div style="flex:1">
      <div class="mono" id="d-id"></div>
      <h3 id="d-title"></h3>
    </div>
    <button class="iconbtn" id="d-close" title="关闭 (Esc)">✕</button>
  </header>
  <div class="body">
    <form id="editTaskForm">
      <div class="form-grid">
        <div class="field full"><label for="editTitle">任务标题 *</label><input id="editTitle" name="title" required maxlength="160"></div>
        <div class="field"><label for="editCategory">分类 *</label><input id="editCategory" name="category" list="categoryOptions" required></div>
        <div class="field"><label for="editStatus">状态</label><select id="editStatus" name="status"></select></div>
        <div class="field"><label for="editPriority">优先级</label><select id="editPriority" name="priority"><option value="1">高</option><option value="2">中</option><option value="3">低</option></select></div>
        <div class="field"><label for="editDue">截止日期</label><input id="editDue" name="due_date" type="date"></div>
        <div class="field"><label for="editStart">开始日期</label><input id="editStart" name="start_date" type="date"></div>
        <div class="field"><label for="editEstimate">预计用时（分钟）</label><input id="editEstimate" name="estimate_minutes" type="number" min="1" step="1"></div>
        <div class="field full"><label for="editProject">所属项目</label><select id="editProject" name="project_id"><option value="">无项目</option></select></div>
        <div class="field full"><label for="editJobTarget">目标岗位</label><input id="editJobTarget" name="job_target"></div>
        <div class="field full"><label for="editSkills">所需技能（逗号分隔）</label><input id="editSkills" name="skills_required" placeholder="Excel, SQL, Python"></div>
        <div class="field full"><label for="editDeliverable">交付物路径</label><input id="editDeliverable" name="deliverable_path" placeholder="可选"></div>
        <div class="field full"><label for="editDescription">描述</label><button type="button" class="record-btn" id="dictateEdit">🎙 语音转文字</button><textarea id="editDescription" name="description"></textarea></div>
      </div>
      <div class="task-timestamps"><span>创建：<b id="d-created"></b></span><span>完成：<b id="d-done"></b></span></div>
      <div class="form-error" id="editError" role="alert"></div>
      <div class="drawer-actions"><button type="button" class="secondary" id="deleteTask">删除任务</button><button type="submit" class="primary">保存更改</button></div>
    </form>
    <div><div class="section-title">命令行（复制后可执行）</div><pre id="d-cmd" style="margin-top:6px"></pre><button class="iconbtn" id="d-copy" style="margin-top:8px">复制命令</button></div>
  </div>
</aside>
<div class="toast" id="toast"></div>
<datalist id="categoryOptions"></datalist>
<div class="modal-backdrop" id="taskModal" hidden>
  <section class="modal" role="dialog" aria-modal="true" aria-labelledby="modalTitle">
    <div class="modal-head"><div><h2 id="modalTitle">新建任务</h2><p>先写下要做的事，其他信息可以之后补充。</p></div><button class="iconbtn" id="modalClose" aria-label="关闭">✕</button></div>
    <form id="taskForm">
      <div class="form-grid">
        <div class="field full"><label for="newTitle">任务标题 *</label><input id="newTitle" name="title" required maxlength="160" placeholder="例如：整理本周项目进展"></div>
        <div class="field"><label for="newCategory">分类 *</label><select id="newCategory" name="category" required></select></div>
        <div class="field"><label for="newPriority">优先级</label><select id="newPriority" name="priority"><option value="1">高</option><option value="2" selected>中</option><option value="3">低</option></select></div>
        <div class="field"><label for="newDue">截止日期</label><input id="newDue" name="due_date" type="date"></div>
        <div class="field"><label for="newStart">开始日期</label><input id="newStart" name="start_date" type="date"></div>
        <div class="field"><label for="newEstimate">预计用时（分钟）</label><input id="newEstimate" name="estimate_minutes" type="number" min="1" step="1"></div>
        <div class="field full"><label for="newProject">所属项目</label><select id="newProject" name="project_id"><option value="">无项目</option></select></div>
        <div class="field"><label for="newStatus">状态</label><select id="newStatus" name="status"><option value="inbox" selected>收集箱</option><option value="todo">待办</option><option value="doing">进行中</option></select></div>
        <div class="field full"><label for="newJobTarget">目标岗位</label><input id="newJobTarget" name="job_target" placeholder="可选"></div>
        <div class="field full"><label for="newSkills">所需技能（逗号分隔）</label><input id="newSkills" name="skills_required" placeholder="Excel, SQL, Python"></div>
        <div class="field full"><label for="newDeliverable">交付物路径</label><input id="newDeliverable" name="deliverable_path" placeholder="可选"></div>
        <div class="field full"><label for="newDescription">描述</label><button type="button" class="record-btn" id="dictateNew">🎙 语音转文字</button><textarea id="newDescription" name="description" placeholder="补充背景或完成标准（可选）"></textarea></div>
      </div>
      <p class="form-note" id="createNote">新建任务会写入 agent_os.db。</p>
      <div class="form-error" id="createError" role="alert"></div>
      <div class="modal-actions"><button type="button" class="secondary" id="modalCancel">取消</button><button type="submit" class="primary">创建任务</button></div>
    </form>
  </section>
</div>

<script>
const DATA = __PAYLOAD__;
const STATUS_LABEL = {inbox:"收集箱", todo:"待办", doing:"进行中", blocked:"受阻", done:"已完成", failed:"失败"};
const STATUS_COLOR = {inbox:"var(--st-inbox)", todo:"var(--st-todo)", doing:"var(--st-doing)",
  blocked:"var(--st-blocked)", done:"var(--st-done)", failed:"var(--st-failed)"};
const PRI_LABEL = {1:"P1 高", 2:"P2 中", 3:"P3 低"};

const state = {view:"list", page:"tasks", arranging:false, scope:"all", q:"", status:"", cat:"", pri:"", dueFrom:"", dueTo:"", showEmpty:false, sort:{key:"default", dir:1}, open:null};
const $ = (sel, root=document) => root.querySelector(sel);
const el = (tag, cls, text) => { const n=document.createElement(tag); if(cls) n.className=cls; if(text!=null) n.textContent=text; return n; };
const API_ENABLED = location.protocol === "http:" || location.protocol === "https:";
let timerRemaining=25*60, timerInterval=null;
const activeDictations=new WeakMap();

async function apiRequest(path, options={}){
  if(!API_ENABLED) throw new Error("这是静态预览页。请运行 python -m agent_os.task_board_server 后从本机地址打开，才能保存到数据库。");
  let response;
  try{ response=await fetch(path,{...options,headers:{"Content-Type":"application/json",...(options.headers||{})}}); }
  catch{ throw new Error("连接本机任务服务失败；请确认服务仍在运行。"); }
  const body=await response.json().catch(()=>({error:"服务器返回了无法识别的内容。"}));
  if(!response.ok) throw new Error(body.error||"请求失败，请稍后重试。");
  return body;
}

function saveTaskInMemory(task){
  const index=DATA.tasks.findIndex(item=>item.id===task.id);
  if(index<0) DATA.tasks.unshift(task); else DATA.tasks[index]=task;
  const cat=task.category;
  if(cat && !Array.from($("#fCat").options).some(option=>option.value===cat)){
    $("#fCat").appendChild(new Option(cat,cat));$("#newCategory").appendChild(new Option(cat,cat));
    $("#categoryOptions").appendChild(new Option(cat,cat));
  }
  renderSummary();render();renderProjects();renderFocus();
}

function today(){ const d=new Date(); return [d.getFullYear(),String(d.getMonth()+1).padStart(2,"0"),String(d.getDate()).padStart(2,"0")].join("-"); }
function isOverdue(t){ return t.due_date && t.due_date < today() && t.status !== "done" && t.status !== "failed"; }
function isToday(t){ return t.due_date === today() && t.status !== "done" && t.status !== "failed"; }
function openTasks(){ return DATA.tasks.filter(t => t.status !== "done" && t.status !== "failed"); }

function filtered(){
  const q = state.q.trim().toLowerCase();
  return DATA.tasks.filter(t => {
    if (state.status && t.status !== state.status) return false;
    if (state.cat && t.category !== state.cat) return false;
    if (state.pri && String(t.priority) !== state.pri) return false;
    if (state.dueFrom && (!t.due_date || t.due_date < state.dueFrom)) return false;
    if (state.dueTo && (!t.due_date || t.due_date > state.dueTo)) return false;
    if (state.scope === "open" && (t.status === "done" || t.status === "failed")) return false;
    if (state.scope === "today" && !isToday(t)) return false;
    if (state.scope === "overdue" && !isOverdue(t)) return false;
    if (state.scope === "inbox" && t.status !== "inbox") return false;
    if (!q) return true;
    return (t.id + " " + t.title + " " + (t.description||"") + " " + (t.category||"") + " " + (t.skills||[]).join(" ")).toLowerCase().includes(q);
  });
}

function taskCard(t){
  const card = el("article", "card p" + t.priority);
  card.tabIndex = 0;
  card.setAttribute("role", "button");
  card.setAttribute("aria-label", t.title);
  card.appendChild(el("h3", null, t.title));
  const meta = el("div", "meta");
  if (t.category) meta.appendChild(el("span", "chip", t.category));
  meta.appendChild(el("span", "chip pri", PRI_LABEL[t.priority] || ("P" + t.priority)));
  if (isOverdue(t)) meta.appendChild(el("span", "chip over", "逾期"));
  else if (t.due_date) meta.appendChild(el("span", "chip", "截止 " + t.due_date));
  if (t.completed_at) meta.appendChild(el("span", "chip", "完成 " + t.completed_at.slice(0,10)));
  meta.appendChild(el("span", "mono", t.id.replace("TASK-", "")));
  card.appendChild(meta);
  const open = () => openDrawer(t);
  card.addEventListener("click", open);
  card.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  return card;
}

function renderBoard(){
  const board = $("#board");
  board.innerHTML = "";
  const rows = filtered();
  DATA.status_order.forEach(status => {
    const col = el("section", "col");
    const h = el("h2");
    const dot = el("span", "dot"); dot.style.background = STATUS_COLOR[status];
    h.appendChild(dot); h.appendChild(el("span", null, STATUS_LABEL[status] || status));
    const items = rows.filter(t => t.status === status);
    if (!items.length && !state.showEmpty) return;
    h.appendChild(el("span", "n", String(items.length)));
    col.appendChild(h);
    const cards = el("div", "cards");
    if (!items.length) cards.appendChild(el("div", "empty", "暂无任务"));
    items.forEach(t => cards.appendChild(taskCard(t)));
    col.appendChild(cards);
    board.appendChild(col);
  });
}

function renderList(){
  const list = $("#list");
  list.innerHTML = "";
  const rows = filtered();
  if (!rows.length){
    const empty=el("div","empty-state");
    empty.appendChild(el("strong",null,state.q||state.scope!=="all"?"没有找到匹配的任务":"任务清单还是空的"));
    empty.appendChild(el("span",null,state.q||state.scope!=="all"?"试试调整搜索词或筛选条件。":"新建一项任务，开始安排你的下一步。"));
    list.appendChild(empty); return;
  }
  const table = el("table");
  const thead = el("thead"), tr = el("tr");
  const cols = [["title","任务"],["status","状态"],["priority","优先级"],["due_date","截止日期"]];
  cols.forEach(([key,label]) => {
    const th = el("th", null, label + (state.sort.key===key ? (state.sort.dir>0?" ↑":" ↓") : ""));
    th.addEventListener("click", () => {
      state.sort = {key, dir: state.sort.key===key ? -state.sort.dir : 1};
      render();
    });
    tr.appendChild(th);
  });
  thead.appendChild(tr); table.appendChild(thead);
  const tbody = el("tbody");
  const sorted = rows.slice().sort((a,b) => {
    const k = state.sort.key;
    if(k === "default"){
      const closedA=(a.status==="done"||a.status==="failed")?1:0;
      const closedB=(b.status==="done"||b.status==="failed")?1:0;
      if(closedA!==closedB)return closedA-closedB;
      const dueA=a.due_date||"9999-12-31",dueB=b.due_date||"9999-12-31";
      if(dueA!==dueB)return dueA>dueB?1:-1;
      const priA=Number(a.priority)||9,priB=Number(b.priority)||9;
      if(priA!==priB)return priA-priB;
      return String(b.created_at||"").localeCompare(String(a.created_at||""));
    }
    let va = a[k] ?? "", vb = b[k] ?? "";
    if (k === "priority") { va = Number(va)||9; vb = Number(vb)||9; }
    if (k === "due_date") { va = va || "9999-12-31"; vb = vb || "9999-12-31"; }
    return (va > vb ? 1 : va < vb ? -1 : 0) * state.sort.dir;
  });
  sorted.forEach(t => {
    const r = el("tr");
    const titleCell=el("td"), title=el("span","task-title",t.title);
    titleCell.appendChild(title);
    titleCell.appendChild(el("span","task-sub",(t.category||"未分类")+" · "+String(t.id||"").replace("TASK-","")));
    r.appendChild(titleCell);
    const statusCell=el("td"), status=document.createElement("select");status.className="row-status";
    status.setAttribute("aria-label","更改任务状态："+t.title);
    DATA.status_order.forEach(value=>status.appendChild(new Option(STATUS_LABEL[value]||value,value)));
    status.value=t.status;status.addEventListener("click",e=>e.stopPropagation());
    status.addEventListener("change",()=>changeTaskStatus(t,status.value));statusCell.appendChild(status);r.appendChild(statusCell);
    const priCell=el("td");priCell.appendChild(el("span","pri-mark",PRI_LABEL[t.priority]||("P"+t.priority)));r.appendChild(priCell);
    const dueCell=el("td");
    if(!t.due_date) dueCell.appendChild(el("span","due", "未设置"));
    else { const dueText=isOverdue(t)?"逾期 · "+t.due_date:isToday(t)?"今天":t.due_date;
      dueCell.appendChild(el("span","due"+(isOverdue(t)?" overdue":isToday(t)?" today":""),dueText)); }
    r.appendChild(dueCell);
    r.addEventListener("click", () => openDrawer(t));
    tbody.appendChild(r);
  });
  table.appendChild(tbody);
  const scroll=el("div","table-scroll");scroll.appendChild(table);list.appendChild(scroll);
}

async function changeTaskStatus(task,status){
  try{
    const result=await apiRequest("/api/tasks/"+encodeURIComponent(task.id),{method:"PATCH",body:JSON.stringify({status})});
    saveTaskInMemory(result.task);
    if(state.open && state.open.id===task.id)openDrawer(result.task);
    toast("状态已更新");
  }catch(error){toast(error.message);render();}
}

function renderSummary(){
  const open=openTasks(), due=open.filter(isToday), overdue=open.filter(isOverdue), inbox=open.filter(t=>t.status==="inbox");
  $("#openCount").textContent=open.length;$("#todayCount").textContent=due.length;$("#overdueCount").textContent=overdue.length;
  $("#allQuickCount").textContent=DATA.tasks.length;$("#openQuickCount").textContent=open.length;$("#todayQuickCount").textContent=due.length;
  $("#overdueQuickCount").textContent=overdue.length;$("#inboxQuickCount").textContent=inbox.length;
  $("#todayLabel").textContent=new Intl.DateTimeFormat("zh-CN",{weekday:"long",month:"long",day:"numeric"}).format(new Date());
}

function renderFooter(){
  const f = $("#footer"); f.innerHTML = "";
  f.appendChild(el("span", null, "agent_os.db · " + DATA.stats.skills + " 个技能 / " + DATA.stats.evidence + " 条证据"));
  f.appendChild(el("span", "sep", "·"));
  f.appendChild(el("span", null, "生成于 " + DATA.generated_at.replace("T", " ")));
  if (DATA.stats.automation.length){
    f.appendChild(el("span", "sep", "·"));
    const last = DATA.stats.automation[0];
    f.appendChild(el("span", null, "最近自动化：" + last.name + " " + (last.status === "success" ? "✓" : "✗") + " " + String(last.at).slice(5,16)));
  }
}

function cmdFor(t){
  return [
    "# 改状态",
    "python -m agent_os.task_cli update " + t.id + " doing",
    "# 查看详情",
    "python -m agent_os.task_cli get " + t.id
  ].join("\n");
}

function openDrawer(t){
  state.open = t;
  $("#d-id").textContent = t.id;
  $("#d-title").textContent = t.title;
  $("#editTitle").value=t.title||"";
  $("#editCategory").value=t.category||"";
  $("#editStatus").value=t.status||"inbox";
  $("#editPriority").value=String(t.priority||2);
  $("#editDue").value=t.due_date||"";
  $("#editStart").value=t.start_date||"";
  $("#editEstimate").value=t.estimate_minutes||"";
  $("#editProject").value=t.project_id||"";
  $("#editJobTarget").value=t.job_target||"";
  $("#editSkills").value=(t.skills||[]).join(", ");
  $("#editDeliverable").value=t.deliverable_path||"";
  $("#editDescription").value=t.description||"";
  $("#d-created").textContent = (t.created_at || "—").replace("T", " ");
  $("#d-done").textContent = t.completed_at || "—";
  $("#editError").textContent="";
  $("#d-cmd").textContent = cmdFor(t);
  const d = $("#drawer"); d.classList.add("open"); d.setAttribute("aria-hidden", "false");
}
function closeDrawer(){
  state.open = null;
  const d = $("#drawer"); d.classList.remove("open"); d.setAttribute("aria-hidden", "true");
}

function toast(msg){
  const t = $("#toast"); t.textContent = msg; t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 1600);
}

function render(){
  $("#tasksPage").hidden=state.page!=="tasks";
  $("#projectsPage").hidden=state.page!=="projects";
  $("#readingPage").hidden=state.page!=="reading";
  if(state.page!=="tasks")return;
  if (state.view === "board"){ $("#board").hidden = false; $("#list").hidden = true; renderBoard(); }
  else { $("#board").hidden = true; $("#list").hidden = false; renderList(); }
  renderFocus();
}

function renderFocus(){
  const active=DATA.tasks.filter(t=>t.status==="doing"),list=$("#focusList");list.innerHTML="";
  $("#focusCount").textContent=active.length+" / 5";
  const hint=$("#focusHint");hint.textContent=active.length>=5?"今日重点已满 5 项。完成或移出一项后可继续。":"";
  if(!active.length)list.appendChild(el("div","empty","还没有进行中的重点任务。可从任务详情或列表切换状态。"));
  active.forEach(task=>{
    const row=el("div","focus-item");row.appendChild(el("span","focus-name",task.title));
    const open=el("button",null,"查看");open.type="button";open.addEventListener("click",()=>openDrawer(task));row.appendChild(open);
    const done=el("button",null,"完成");done.type="button";done.addEventListener("click",()=>changeTaskStatus(task,"done"));row.appendChild(done);list.appendChild(row);
  });
  if(active.length<5){
    const candidates=DATA.tasks.filter(task=>["todo","inbox"].includes(task.status)).sort((a,b)=>Number(a.priority)-Number(b.priority)||(a.due_date||"9999").localeCompare(b.due_date||"9999")).slice(0,5-active.length);
    if(candidates.length){list.appendChild(el("div","section-title","可加入今日重点"));candidates.forEach(task=>{const row=el("div","focus-item");row.appendChild(el("span","focus-name",task.title));const add=el("button",null,"加入重点");add.type="button";add.addEventListener("click",()=>changeTaskStatus(task,"doing"));row.appendChild(add);list.appendChild(row);});}
  }
  const select=$("#timerTask"),current=select.value;select.innerHTML="";
  if(!active.length)select.appendChild(new Option("选择重点任务", ""));
  active.forEach(task=>select.appendChild(new Option(task.title,task.id)));
  if(active.some(task=>task.id===current))select.value=current;
}

function timerPaint(){const m=String(Math.floor(timerRemaining/60)).padStart(2,"0"),s=String(timerRemaining%60).padStart(2,"0");$("#timerDisplay").textContent=m+":"+s;}

function renderProjects(){
  const host=$("#gantt");if(!host)return;host.innerHTML="";
  const projects=DATA.projects||[];
  const projectTasks=DATA.tasks.filter(task=>task.project_id),finished=projectTasks.filter(task=>task.status==="done").length;
  $("#projectActive").textContent=projects.filter(project=>project.status==="active").length;
  $("#projectProgress").textContent=(projectTasks.length?Math.round(finished/projectTasks.length*100):0)+"%";
  const month=today().slice(0,7);$("#monthlyPublished").textContent=DATA.tasks.filter(task=>task.status==="done"&&task.title.startsWith("发布：")&&(task.completed_at||"").startsWith(month)).length;
  if(!projects.length){host.appendChild(el("div","empty","还没有项目。创建项目后可选视频制作模板自动生成阶段任务。"));return;}
  const allDates=[];
  projects.forEach(project=>{if(project.start_date)allDates.push(project.start_date);if(project.due_date)allDates.push(project.due_date);});
  DATA.tasks.filter(task=>task.project_id).forEach(task=>{if(task.start_date)allDates.push(task.start_date);if(task.due_date)allDates.push(task.due_date);});
  const start=Math.min(...allDates.map(d=>new Date(d+"T00:00:00").getTime())),end=Math.max(...allDates.map(d=>new Date(d+"T00:00:00").getTime()),start+86400000),span=Math.max(end-start,86400000);
  const header=el("div","gantt-head");header.appendChild(el("div","gantt-name","项目 / 阶段"));const track=el("div","gantt-track");
  for(let i=0;i<=10;i++){const label=el("span","mono",new Date(start+span*i/10).toLocaleDateString("zh-CN",{month:"numeric",day:"numeric"}));label.style.cssText=`position:absolute;left:${i*10}%;top:-17px;transform:translateX(-50%);font-size:10px`;track.appendChild(label);}header.appendChild(track);host.appendChild(header);
  projects.forEach(project=>{
    const related=DATA.tasks.filter(task=>task.project_id===project.id),completed=related.filter(task=>task.status==="done").length;
    const row=el("div","gantt-row");row.appendChild(el("div","gantt-name",`${project.name} · ${completed}/${related.length} 完成`));
    const lane=el("div","gantt-track"),p0=new Date((project.start_date||project.due_date)+"T00:00:00").getTime(),p1=new Date((project.due_date||project.start_date)+"T00:00:00").getTime();
    const bar=el("div","gantt-bar",project.status==="done"?"已完成":"项目周期");bar.style.left=Math.max(0,(p0-start)/span*100)+"%";bar.style.width=Math.max(2,(p1-p0)/span*100)+"%";lane.appendChild(bar);row.appendChild(lane);host.appendChild(row);
    related.forEach(task=>{
      const item=el("div","gantt-row");item.appendChild(el("div","gantt-name","↳ "+task.title+" · "+(task.estimate_minutes||"—")+" 分钟"));
      const tl=el("div","gantt-track");const a=new Date((task.start_date||task.due_date||project.start_date)+"T00:00:00").getTime(),b=new Date((task.due_date||task.start_date||project.due_date)+"T00:00:00").getTime();
      const tb=el("button","gantt-bar "+(task.status||""),STATUS_LABEL[task.status]+" · "+task.title);tb.type="button";tb.style.left=Math.max(0,(a-start)/span*100)+"%";tb.style.width=Math.max(2,(b-a)/span*100)+"%";tb.title=task.title+"（"+(task.estimate_minutes||"未估时")+" 分钟）";tb.addEventListener("click",()=>openDrawer(task));tl.appendChild(tb);item.appendChild(tl);host.appendChild(item);
    });
  });
}

function startDictation(button,textarea){
  const existing=activeDictations.get(button);
  if(existing){try{existing.stop();}catch{}return;}
  const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
  if(!Speech){toast("当前浏览器不支持语音识别，请使用 Chrome 或 Edge");return;}
  const recognition=new Speech();recognition.lang="zh-CN";recognition.interimResults=false;recognition.maxAlternatives=1;
  button.textContent="🔴 正在听… 点击停止";
  activeDictations.set(button,recognition);
  recognition.onresult=event=>{const text=event.results[0][0].transcript;textarea.value=(textarea.value.trim()?textarea.value.trim()+"\n":"")+text;};
  recognition.onerror=()=>toast("语音识别未完成，请检查麦克风权限");
  recognition.onend=()=>{button.textContent="🎙 语音转文字";activeDictations.delete(button);};
  recognition.start();
}

function renderReading(){
  let books=[];try{books=JSON.parse(localStorage.getItem("taskboard.weread")||"[]");}catch{}
  const host=$("#bookList");host.innerHTML="";
  if(!books.length){host.appendChild(el("div","empty","还没有阅读记录。可先从微信读书导出数据，再导入 JSON。"));return;}
  books.forEach(book=>{
    const card=el("article","book-card"),title=el("strong",null,book.title||book.bookName||"未命名书籍");card.appendChild(title);
    const progress=Math.max(0,Math.min(100,Number(book.progress??book.progressPercent??0)));const pct=el("div","widget-sub",`阅读进度 ${progress}%`);card.appendChild(pct);
    const bar=document.createElement("progress");bar.max=100;bar.value=progress;card.appendChild(bar);
    for(const quote of (book.highlights||book.markedContent||[])){const q=el("div","quote",typeof quote==="string"?quote:(quote.content||quote.text||""));if(q.textContent)card.appendChild(q);}
    for(const comment of (book.comments||[])){const q=el("div","quote",typeof comment==="string"?comment:(comment.content||comment.text||""));if(q.textContent){q.style.borderColor="var(--p2)";card.appendChild(q);}}
    host.appendChild(card);
  });
}

function docStore(key){try{return JSON.parse(localStorage.getItem("taskboard."+key)||"[]");}catch{return [];}}
function renderDocLists(){
  for(const [id,key] of [["docBookmarks","docBookmarks"],["docRecent","docRecent"]]){
    const host=$("#"+id);host.innerHTML="";const items=docStore(key);
    if(!items.length){host.appendChild(el("div","empty",key==="docBookmarks"?"还没有书签。":"还没有最近打开的文件。"));continue;}
    items.forEach(item=>host.appendChild(docRow(item,key==="docBookmarks")));
  }
}

function layoutData(){try{return JSON.parse(localStorage.getItem("taskboard.layout")||"{}");}catch{return {};}}
function saveWidgetLayout(){
  const grid=document.querySelector('.workspace-grid[aria-label="今日工作台组件"]');if(!grid)return;
  const layout={widgets:Array.from(grid.querySelectorAll("[data-widget]")).map(widget=>({id:widget.dataset.widget,size:widget.dataset.size||"small"}))};
  try{localStorage.setItem("taskboard.layout",JSON.stringify(layout));}catch{}
}
function applyWidgetLayout(){
  const grid=document.querySelector('.workspace-grid[aria-label="今日工作台组件"]');if(!grid)return;
  const layout=layoutData(),order=layout.widgets||[];const rank=new Map(order.map((item,index)=>[item.id,index]));
  Array.from(grid.querySelectorAll("[data-widget]")).sort((a,b)=>(rank.get(a.dataset.widget)??999)-(rank.get(b.dataset.widget)??999)).forEach(widget=>{
    const saved=order.find(item=>item.id===widget.dataset.widget);if(saved)widget.dataset.size=saved.size;grid.appendChild(widget);
  });
}
function setArrangeMode(active){
  state.arranging=active;document.body.classList.toggle("arranging",active);$("#arrangeBoard").textContent=active?"完成布局":"调整布局";
  document.querySelectorAll(".workspace-grid[aria-label='今日工作台组件'] [data-widget]").forEach(widget=>widget.draggable=active);
}
function docRow(file,bookmarked=false){
  const row=el("div","focus-item"),details=el("div"),link=el("a","focus-name",file.name||file.path);details.style.cssText="flex:1;min-width:0";link.href="/api/file?path="+encodeURIComponent(file.path);link.target="_blank";link.rel="noopener";link.title=file.path;
  link.addEventListener("click",()=>{let recent=docStore("docRecent").filter(item=>item.path!==file.path);recent.unshift(file);localStorage.setItem("taskboard.docRecent",JSON.stringify(recent.slice(0,10)));setTimeout(renderDocLists,0);});row.appendChild(link);
  details.appendChild(link);if(file.snippet)details.appendChild(el("div","widget-sub",file.snippet));row.appendChild(details);
  const star=el("button",null,bookmarked?"★":"☆");star.type="button";star.title=bookmarked?"移除书签":"加入书签";star.addEventListener("click",()=>{let saved=docStore("docBookmarks");saved=bookmarked?saved.filter(item=>item.path!==file.path):[file,...saved.filter(item=>item.path!==file.path)];localStorage.setItem("taskboard.docBookmarks",JSON.stringify(saved));renderDocLists();});row.appendChild(star);return row;
}
async function searchDocuments(){
  const host=$("#docsResults");host.innerHTML="";
  if(!$("#docsSearch").value.trim()&&$("#docsType").value==="all"){host.appendChild(el("div","empty","输入文件名，或选择文件类型开始筛选。"));return;}
  host.appendChild(el("div","empty","正在搜索…"));
  try{const query=new URLSearchParams({q:$("#docsSearch").value,type:$("#docsType").value});const result=await apiRequest("/api/files?"+query.toString());host.innerHTML="";
    if(!result.files.length){host.appendChild(el("div","empty","没有找到匹配的文件。"));return;}
    result.files.forEach(file=>host.appendChild(docRow(file,docStore("docBookmarks").some(item=>item.path===file.path))));
    if(result.truncated)host.appendChild(el("div","widget-sub","结果已限制为 200 个，请缩小搜索范围。"));
  }catch(error){host.innerHTML="";host.appendChild(el("div","empty",error.message));}
}

function closeTaskModal(){ $("#taskModal").hidden=true; }

function resetFilters(){
  state.q="";state.status="";state.cat="";state.pri="";state.dueFrom="";state.dueTo="";state.scope="all";
  $("#q").value="";$("#fStatus").value="";$("#fCat").value="";$("#fPri").value="";$("#fDueFrom").value="";$("#fDueTo").value="";
  document.querySelectorAll(".quickfilters button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.scope==="all")));
}

function activateScope(scope){
  state.scope=scope;
  document.querySelectorAll(".quickfilters button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.scope===scope)));
  render();
}

function bootstrap(){
  $("#dbpath").textContent = DATA.db_path;
  renderSummary();renderFooter();
  const fStatus = $("#fStatus"), fCat = $("#fCat");
  DATA.status_order.forEach(s => fStatus.appendChild(new Option(STATUS_LABEL[s] || s, s)));
  DATA.status_order.forEach(s => $("#editStatus").appendChild(new Option(STATUS_LABEL[s] || s, s)));
  const categories=Object.keys(DATA.stats.by_category||{});
  if(!categories.length) categories.push("学习","职业","项目","研究");
  categories.forEach(c => { fCat.appendChild(new Option(c,c));$("#newCategory").appendChild(new Option(c,c));$("#categoryOptions").appendChild(new Option(c,c)); });
  (DATA.projects||[]).forEach(project=>{ $("#newProject").appendChild(new Option(project.name,project.id));$("#editProject").appendChild(new Option(project.name,project.id)); });
  const startDate=$("#newProjectForm [name=start_date]"),endDate=$("#newProjectForm [name=due_date]");
  const plusWeek=new Date();plusWeek.setDate(plusWeek.getDate()+7);
  startDate.value=today();endDate.value=[plusWeek.getFullYear(),String(plusWeek.getMonth()+1).padStart(2,"0"),String(plusWeek.getDate()).padStart(2,"0")].join("-");
  if(!API_ENABLED)$("#createNote").textContent="当前是静态快照，不能保存更改。运行 python -m agent_os.task_board_server 后从本机地址打开。";

  $("#q").addEventListener("input", e => { state.q = e.target.value; render(); });
  fStatus.addEventListener("change", e => { state.status = e.target.value; render(); });
  fCat.addEventListener("change", e => { state.cat = e.target.value; render(); });
  $("#fPri").addEventListener("change", e => { state.pri = e.target.value; render(); });
  $("#fDueFrom").addEventListener("change", e => { state.dueFrom = e.target.value; render(); });
  $("#fDueTo").addEventListener("change", e => { state.dueTo = e.target.value; render(); });
  $("#showEmpty").addEventListener("change", e => { state.showEmpty = e.target.checked; render(); });
  $("#clearFilters").addEventListener("click",()=>{resetFilters();render();});

  document.querySelectorAll(".quickfilters button").forEach(btn=>btn.addEventListener("click",()=>activateScope(btn.dataset.scope)));
  document.querySelectorAll(".summary[data-scope]").forEach(card=>{
    card.addEventListener("click",()=>activateScope(card.dataset.scope));
    card.addEventListener("keydown",e=>{if(e.key==="Enter"||e.key===" "){e.preventDefault();activateScope(card.dataset.scope);}});
  });

  document.querySelectorAll("[data-view]").forEach(btn => btn.addEventListener("click", () => {
    state.view = btn.dataset.view;
    document.querySelectorAll("[data-view]").forEach(b => b.setAttribute("aria-selected", String(b === btn)));
    render();
  }));
  document.querySelectorAll("[data-page]").forEach(btn=>btn.addEventListener("click",()=>{
    state.page=btn.dataset.page;document.querySelectorAll("[data-page]").forEach(b=>b.setAttribute("aria-selected",String(b===btn)));
    render();if(state.page==="projects")renderProjects();if(state.page==="reading")renderReading();
  }));
  $("#searchDocs").addEventListener("click",searchDocuments);
  $("#docsSearch").addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();searchDocuments();}});
  $("#docsType").addEventListener("change",searchDocuments);
  renderDocLists();searchDocuments();
  applyWidgetLayout();setArrangeMode(false);
  $("#arrangeBoard").addEventListener("click",()=>setArrangeMode(!state.arranging));
  document.querySelectorAll(".workspace-grid[aria-label='今日工作台组件'] [data-widget]").forEach(widget=>{
    widget.querySelector(".widget-size").addEventListener("click",()=>{
      const sizes=["small","tall","wide"],index=sizes.indexOf(widget.dataset.size||"small");widget.dataset.size=sizes[(index+1)%sizes.length];saveWidgetLayout();
    });
    widget.addEventListener("dragstart",event=>{if(!state.arranging){event.preventDefault();return;}event.dataTransfer.setData("text/plain",widget.dataset.widget);event.dataTransfer.effectAllowed="move";});
    widget.addEventListener("dragover",event=>{if(state.arranging){event.preventDefault();event.dataTransfer.dropEffect="move";}});
    widget.addEventListener("drop",event=>{
      if(!state.arranging)return;event.preventDefault();const id=event.dataTransfer.getData("text/plain"),grid=widget.parentElement,source=grid.querySelector(`[data-widget="${CSS.escape(id)}"]`);if(!source||source===widget)return;
      const rect=widget.getBoundingClientRect();grid.insertBefore(source,event.clientY>rect.top+rect.height/2?widget.nextSibling:widget);saveWidgetLayout();
    });
  });

  $("#newProjectForm").addEventListener("submit",async e=>{
    e.preventDefault();const f=new FormData(e.currentTarget);$("#projectError").textContent="";
    try{
      const result=await apiRequest("/api/projects",{method:"POST",body:JSON.stringify({name:String(f.get("name")).trim(),start_date:f.get("start_date"),due_date:f.get("due_date"),template:f.get("template")})});
      DATA.projects.push(result.project);result.tasks.forEach(task=>saveTaskInMemory(task));
      $("#newProject").appendChild(new Option(result.project.name,result.project.id));$("#editProject").appendChild(new Option(result.project.name,result.project.id));
      e.currentTarget.reset();startDate.value=today();endDate.value=[plusWeek.getFullYear(),String(plusWeek.getMonth()+1).padStart(2,"0"),String(plusWeek.getDate()).padStart(2,"0")].join("-");
      renderProjects();toast(result.tasks.length?"项目及 4 个视频阶段任务已创建":"项目已创建");
    }catch(error){$("#projectError").textContent=error.message;}
  });

  $("#readingImport").addEventListener("change",async e=>{
    const file=e.target.files&&e.target.files[0];if(!file)return;
    try{const parsed=JSON.parse(await file.text());const books=Array.isArray(parsed)?parsed:(parsed.books||parsed.data||[]);if(!Array.isArray(books))throw new Error("JSON 中没有书籍列表");
      localStorage.setItem("taskboard.weread",JSON.stringify(books));renderReading();toast("已导入 "+books.length+" 本书");
    }catch(error){toast("导入失败："+error.message);}e.target.value="";
  });
  $("#readingExport").addEventListener("click",()=>{let data="[]";try{data=localStorage.getItem("taskboard.weread")||"[]";}catch{}
    const url=URL.createObjectURL(new Blob([data],{type:"application/json"})),a=document.createElement("a");a.href=url;a.download="weread-library.json";a.click();URL.revokeObjectURL(url);});

  $("#timerStart").addEventListener("click",()=>{
    if(timerInterval){clearInterval(timerInterval);timerInterval=null;$("#timerStart").textContent="继续专注";$("#timerState").textContent="已暂停";return;}
    if(!$("#timerTask").value){toast("先把一项任务设为进行中，再关联番茄钟");return;}
    $("#timerStart").textContent="暂停";$("#timerState").textContent="专注中";
    timerInterval=setInterval(()=>{timerRemaining=Math.max(0,timerRemaining-1);timerPaint();if(!timerRemaining){clearInterval(timerInterval);timerInterval=null;$("#timerStart").textContent="开始专注";$("#timerState").textContent="完成";toast("番茄钟结束");}},1000);
  });
  $("#timerReset").addEventListener("click",()=>{if(timerInterval)clearInterval(timerInterval);timerInterval=null;timerRemaining=25*60;timerPaint();$("#timerStart").textContent="开始专注";$("#timerState").textContent="待开始";});

  $("#d-close").addEventListener("click", closeDrawer);
  $("#dictateNew").addEventListener("click",e=>startDictation(e.currentTarget,$("#newDescription")));
  $("#dictateEdit").addEventListener("click",e=>startDictation(e.currentTarget,$("#editDescription")));
  $("#addTask").addEventListener("click",()=>{ $("#taskModal").hidden=false;$("#createError").textContent="";$("#newTitle").focus(); });
  $("#modalClose").addEventListener("click",closeTaskModal);
  $("#modalCancel").addEventListener("click",closeTaskModal);
  $("#taskModal").addEventListener("click",e=>{if(e.target===$("#taskModal"))closeTaskModal();});
  $("#taskForm").addEventListener("submit",async e=>{
    e.preventDefault();
    const formElement=e.currentTarget,form=new FormData(formElement);
    const task={title:String(form.get("title")).trim(),description:String(form.get("description")||"").trim(),
      category:String(form.get("category")),status:String(form.get("status")),priority:Number(form.get("priority")),
      due_date:String(form.get("due_date")||"")||null,job_target:String(form.get("job_target")||"").trim()||null,
      start_date:String(form.get("start_date")||"")||null,estimate_minutes:String(form.get("estimate_minutes")||"")?Number(form.get("estimate_minutes")):null,
      project_id:String(form.get("project_id")||"")||null,
      skills_required:String(form.get("skills_required")||"").split(",").map(s=>s.trim()).filter(Boolean),
      deliverable_path:String(form.get("deliverable_path")||"").trim()||null};
    $("#createError").textContent="";
    try{
      const result=await apiRequest("/api/tasks",{method:"POST",body:JSON.stringify(task)});
      saveTaskInMemory(result.task);formElement.reset();$("#newPriority").value="2";$("#newStatus").value="inbox";closeTaskModal();
      resetFilters();render();toast("任务已保存到数据库");
    }catch(error){$("#createError").textContent=error.message;}
  });
  $("#editTaskForm").addEventListener("submit",async e=>{
    e.preventDefault();if(!state.open)return;
    const form=new FormData(e.currentTarget);
    const updates={title:String(form.get("title")).trim(),category:String(form.get("category")).trim(),
      description:String(form.get("description")||"").trim(),status:String(form.get("status")),priority:Number(form.get("priority")),
      due_date:String(form.get("due_date")||"")||null,job_target:String(form.get("job_target")||"").trim()||null,
      start_date:String(form.get("start_date")||"")||null,estimate_minutes:String(form.get("estimate_minutes")||"")?Number(form.get("estimate_minutes")):null,
      project_id:String(form.get("project_id")||"")||null,
      skills_required:String(form.get("skills_required")||"").split(",").map(s=>s.trim()).filter(Boolean),
      deliverable_path:String(form.get("deliverable_path")||"").trim()||null};
    $("#editError").textContent="";
    try{
      const result=await apiRequest("/api/tasks/"+encodeURIComponent(state.open.id),{method:"PATCH",body:JSON.stringify(updates)});
      saveTaskInMemory(result.task);openDrawer(result.task);toast("更改已保存");
    }catch(error){$("#editError").textContent=error.message;}
  });
  $("#deleteTask").addEventListener("click",async()=>{
    if(!state.open||!confirm("确定删除任务「"+state.open.title+"」吗？此操作无法撤销。"))return;
    const id=state.open.id;
    try{
      await apiRequest("/api/tasks/"+encodeURIComponent(id),{method:"DELETE"});
      DATA.tasks=DATA.tasks.filter(task=>task.id!==id);closeDrawer();renderSummary();render();toast("任务已删除");
    }catch(error){$("#editError").textContent=error.message;}
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Escape"){ closeDrawer();closeTaskModal(); }
    if (e.key === "/" && !["INPUT","TEXTAREA","SELECT"].includes(document.activeElement.tagName)){ e.preventDefault(); $("#q").focus(); }
    if ((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();state.page="tasks";document.querySelectorAll("[data-page]").forEach(b=>b.setAttribute("aria-selected",String(b.dataset.page==="tasks")));render();$("#docsSearch").focus();}
  });
  $("#d-copy").addEventListener("click", async () => {
    const text = state.open ? cmdFor(state.open) : "";
    try { await navigator.clipboard.writeText(text); toast("命令已复制"); }
    catch { toast("复制失败，请手动选择"); }
  });

  let saved=null;try{saved=localStorage.getItem("taskboard.theme");}catch{}
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme").addEventListener("click", () => {
    const cur = document.documentElement.dataset.theme;
    const next = cur === "dark" ? "light" : cur === "light" ? "auto" : "dark";
    document.documentElement.dataset.theme = next;
    try{localStorage.setItem("taskboard.theme", next);}catch{}
    toast("主题：" + (next === "auto" ? "跟随系统" : next === "dark" ? "深色" : "浅色"));
  });

  render();renderProjects();renderReading();renderDocLists();timerPaint();
}
bootstrap();
</script>
</body>
</html>
"""


def render_html(payload: dict) -> str:
    """Render the task board with an embedded payload (used by snapshot and local server)."""
    payload_json = json.dumps(payload, ensure_ascii=False)
    payload_json = payload_json.replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e")
    return HTML.replace("__PAYLOAD__", payload_json)


def build(out: Path, db_path: Path | None = None) -> Path:
    payload = load_payload(db_path or common.DB_PATH)
    html = render_html(payload)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成任务看板静态快照（只读）")
    parser.add_argument("--out", type=Path, default=None, help="输出路径，默认 reports/tasks_board.html")
    parser.add_argument("--db", type=Path, default=None, help="数据库路径，默认 agent_os.db")
    args = parser.parse_args(argv)

    out = args.out or (common.REPORTS_DIR / "tasks_board.html")
    try:
        path = build(out, args.db)
    except Exception as exc:  # noqa: BLE001
        print(f"❌ 生成失败：{exc}", file=sys.stderr)
        return 1

    payload = load_payload(args.db or common.DB_PATH)
    print(f"✅ 看板已生成：{path}（{path.stat().st_size/1024:.1f} KB）")
    print(f"   任务 {payload['stats']['total']} 条 / 技能 {payload['stats']['skills']} 个 / 证据 {payload['stats']['evidence']} 条")
    print("   双击可查看静态快照；需要写入数据库时运行 python -m agent_os.task_board_server")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
