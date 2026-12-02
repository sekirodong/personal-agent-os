"""一键跑整条流水线（给计划任务用）。

    python agent_os/run_pipeline.py --mode daily
    python agent_os/run_pipeline.py --mode weekly
    python agent_os/run_pipeline.py --mode all

各步骤互相隔离：某一步失败不会中断后面的步骤，最后汇总退出码。
"""

from __future__ import annotations

import argparse
import sys
import traceback

try:  # 支持 python -m 与脚本两种跑法
    from . import (
        auto_level_skills,
        backup_files,
        check_resume_consistency,
        generate_skills_dashboard,
        generate_weekly_report,
        import_resume_skills,
        scan_code_skills,
        scan_project_skills,
        sync_obsidian_index,
    )
except ImportError:  # pragma: no cover
    import auto_level_skills  # type: ignore[no-redef]
    import backup_files  # type: ignore[no-redef]
    import check_resume_consistency  # type: ignore[no-redef]
    import generate_skills_dashboard  # type: ignore[no-redef]
    import generate_weekly_report  # type: ignore[no-redef]
    import import_resume_skills  # type: ignore[no-redef]
    import scan_code_skills  # type: ignore[no-redef]
    import scan_project_skills  # type: ignore[no-redef]
    import sync_obsidian_index  # type: ignore[no-redef]

DAILY = (
    ("扫描项目文档", scan_project_skills.main),
    ("导入简历技能", import_resume_skills.main),
    ("扫描代码识别技能", scan_code_skills.main),
    ("自动评估技能等级", auto_level_skills.main),
    ("生成技能仪表盘", generate_skills_dashboard.main),
    ("同步 Obsidian 索引", sync_obsidian_index.main),
)

WEEKLY = (
    ("检查简历一致性", check_resume_consistency.main),
    ("生成周报", generate_weekly_report.main),
    ("备份关键文件", backup_files.main),
)


def run_step(label: str, func) -> bool:
    print(f"\n=== {label} ===")
    try:
        result = func([])
        # main() 返回 0/非 0；业务函数返回 dict/None 都算成功
        if isinstance(result, int) and result != 0:
            print(f"⚠️ {label} 返回非零：{result}")
            return False
        return True
    except SystemExit as exc:  # main() 里 raise SystemExit
        code = exc.code if isinstance(exc.code, int) else 0
        if code:
            print(f"⚠️ {label} 退出码 {code}")
        return code == 0
    except Exception:  # noqa: BLE001
        print(f"❌ {label} 失败：")
        traceback.print_exc()
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="跑 agent_os 流水线")
    parser.add_argument("--mode", choices=("daily", "weekly", "all"), default="daily")
    args = parser.parse_args(argv)

    steps = list(DAILY)
    if args.mode in ("weekly", "all"):
        steps += list(WEEKLY)

    failed = [label for label, func in steps if not run_step(label, func)]
    print("\n" + "=" * 60)
    print(f"完成 {len(steps) - len(failed)}/{len(steps)} 步")
    if failed:
        print("失败：" + "、".join(failed))
        return 1
    print("全部成功 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
