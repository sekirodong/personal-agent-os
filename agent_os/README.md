# Personal Agent OS 技能脚本

这组脚本只依赖 Python 3.11+ 标准库，默认从仓库根目录读取 `hermes/` 素材、使用 `agent_os.db`，并将报告写入 `logs/`、`reports/`。

## 命令

```powershell
# 扫描 hermes/experience/projects/，识别技能并保存项目证据
python -m agent_os.scan_project_skills
python -m agent_os.scan_project_skills --dry-run

# 从简历技能表、列表或逗号/分号分隔文本导入技能证据
python -m agent_os.import_resume_skills
python -m agent_os.import_resume_skills --dry-run

# 生成日报与 latest 副本
python -m agent_os.generate_skills_dashboard

# 同步 Obsidian Markdown 索引；可将输出指定到其他路径
python -m agent_os.sync_obsidian_index
python -m agent_os.sync_obsidian_index --out hermes/repos/vault_index.preview.json

# 备份简历、项目资料、数据库、报告和脚本
python -m agent_os.backup_files
python -m agent_os.backup_files --out D:/backups/personal-agent-os
```

## 任务台

```powershell
# 启动本机可写入版本（默认只监听 127.0.0.1:8765）
python -m agent_os.task_board_server --open

# 生成离线只读快照
python -m agent_os.build_task_board
```

任务台的新增、编辑、状态修改和删除会直接写入 `agent_os.db`。需要保存更改时，从本机服务地址打开页面；离线快照只用于查看。

`backup_files` 默认不会删除旧备份。只有显式指定 `--keep N` 才会清理多余归档；`N` 至少为 1。

## 数据约定

- 项目与简历技能都写入 `work_skills` 和 `skill_evidence`；简历来源通过 `skill_evidence.evidence_type='resume'` 表示，因为现有 schema 没有 `work_skills.source` 字段。
- 项目扫描使用 `evidence_type='project'`，同一技能、证据类型与项目标题具备唯一约束，可重复运行。
- Obsidian 索引会排除 `.obsidian/` 内部 Markdown，但备份在 `workspace.json` 存在时会单独纳入该文件。
- `config.py` 是所有脚本的默认路径来源。测试会将这些路径重定向到临时目录，不会覆盖仓库数据库。

## 验证

```powershell
python -m agent_os.test_all
```

冒烟测试覆盖：项目扫描遇到坏文件后继续运行、表格和列表技能解析、仪表盘学习记录、Obsidian frontmatter/标签/双链解析，以及备份归档成员。

一次成功运行会生成类似结果：

```text
扫描项目 7 个，命中技能 18 个
简历解析：4 个方向 / 20 个技能
```

## 全部脚本

| 脚本 | 作用 | 频率 |
| --- | --- | --- |
| `scan_project_skills.py` | 项目文档 → 技能证据（project） | 每天 |
| `import_resume_skills.py` | 简历技术能力表 + 个人简介 → 技能证据（resume） | 简历更新后 |
| `scan_code_skills.py` | Python import / Dockerfile / requirements → 技能证据（code） | 每周 |
| `auto_level_skills.py` | 按证据算 0-5 级，写回 `work_skills.proficiency_level` | 每天 |
| `generate_skills_dashboard.py` | 技能仪表盘 → `reports/skills_dashboard_YYYYMMDD.md` | 每天 |
| `sync_obsidian_index.py` | vault → `hermes/repos/vault_index.json` | 每天 |
| `check_resume_consistency.py` | 简历声称 vs 项目证据 → `reports/resume_consistency_check.md` | 每周 |
| `generate_weekly_report.py` | 任务/技能/Git/笔记/自动化汇总 → `reports/weekly_report_YYYYWW.md` | 每周 |
| `backup_files.py` | 简历、库、报告、脚本 → `backups/backup_*.tar.gz` | 每周 |
| `update_skill_usage.py` | 按改动文件刷新 `last_used`；`--install-hook <repo>` 装 post-commit | 每次提交 |
| `analyze_job_match.py` | `--jd jd.txt` 与技能库比对，输出匹配度报告 | 按需 |
| `crawl_skill_demand.py` | `--from-html <目录>` 统计已保存 JD 的高频技能（离线，不爬站） | 每月 |
| `run_pipeline.py` | `--mode daily/weekly/all` 串起上面各步，单步失败不中断 | 定时任务入口 |
| `test_all.py` | 离线冒烟测试，全部写临时目录 | 改代码后 |

## 技能评级口径

`auto_level_skills.py` 完全由证据推导，重复执行结果稳定：

- 证据加权：project/work_sample/code 每条 0.5，course/certification 0.4，resume 0.25；同类最多按 4 条计（递减收益）
- 代码量：证据里的 `.py` 合计 >100 行 +0.5，>500 行 +1.0
- 落地项目：project 证据 ≥2 条 +1.0
- 近期使用：90 天内有证据 +0.5
- 上限 5.0，四舍五入成整数写入 `proficiency_level`（详细分值见 `logs/auto_level_skills_*.json`）

## 定时任务

`run_pipeline.py` 由 Windows 计划任务驱动（DSH 本身没有 cron 守护进程）：

```powershell
# 注册：每日 09:00 daily、每周日 20:00 weekly
powershell -ExecutionPolicy Bypass -File agent_os\register_scheduled_tasks.ps1 -Register

powershell -ExecutionPolicy Bypass -File agent_os\register_scheduled_tasks.ps1 -List
powershell -ExecutionPolicy Bypass -File agent_os\register_scheduled_tasks.ps1 -Unregister

# 立即跑一次
Start-ScheduledTask -TaskName AgentOS-Daily
```

输出追加到 `logs/pipeline_daily.log` / `logs/pipeline_weekly.log`（UTF-8，无 BOM）。
任务以当前用户身份、受限权限运行，不需要管理员。


