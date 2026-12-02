"""
Personal Agent OS - 任务自动分配器
根据任务内容自动路由到合适的引擎执行
"""
import sqlite3
import json
from typing import Dict, Any, Optional
from agent_os.workflow import run_workflow
from agent_os.task_cli import TaskManager


class TaskDispatcher:
    """任务分配器"""

    def __init__(self, db_path: str = "agent_os.db"):
        self.db_path = db_path
        self.task_manager = TaskManager(db_path)

    def analyze_task(self, task: Dict[str, Any]) -> str:
        """分析任务,决定分配给哪个引擎

        Args:
            task: 任务信息

        Returns:
            引擎名称 (codex/dsh/claude)
        """
        title = task['title'].lower()
        description = (task.get('description') or "").lower()
        category = task.get('category', '').lower()
        content = title + " " + description

        # 路由规则
        # 1. 设计/开发任务 → Codex
        codex_keywords = [
            'design', 'architect', 'implement', 'develop', 'code',
            'algorithm', 'refactor', 'schema', 'api',
            '设计', '架构', '开发', '实现', '算法', '重构'
        ]
        if any(kw in content for kw in codex_keywords):
            return 'codex'

        # 2. 批量/自动化任务 → DSH
        dsh_keywords = [
            'scan', 'batch', 'generate report', 'backup', 'sync',
            'automate', 'pipeline', 'extract', 'collect',
            '扫描', '批量', '生成报告', '备份', '同步', '自动化'
        ]
        if any(kw in content for kw in dsh_keywords):
            return 'dsh'

        # 3. 学习/研究任务 → Claude
        if category in ['learning', 'research', 'analysis']:
            return 'claude'

        # 4. 分析/决策任务 → Claude
        claude_keywords = [
            'analyze', 'advice', 'recommend', 'plan', 'strategy',
            'optimize', 'gap', 'assess', 'evaluate',
            '分析', '建议', '推荐', '规划', '策略', '优化', '评估'
        ]
        if any(kw in content for kw in claude_keywords):
            return 'claude'

        # 默认 → Claude
        return 'claude'

    def dispatch_task(self, task_id: str) -> Dict[str, Any]:
        """分配并执行任务

        Args:
            task_id: 任务 ID

        Returns:
            执行结果
        """
        # 获取任务
        task = self.task_manager.get_task(task_id)
        if not task:
            return {
                "success": False,
                "error": f"Task not found: {task_id}"
            }

        # 分析任务
        assigned_to = self.analyze_task(task)

        print(f"Task {task_id}: '{task['title']}'")
        print(f"Assigned to: {assigned_to}")

        # 更新任务状态为 todo
        self.task_manager.update_task_status(task_id, 'todo')

        # 执行工作流
        try:
            final_state = run_workflow(task['title'], task['priority'])

            # 根据结果更新任务状态
            if final_state.status == 'completed':
                self.task_manager.update_task_status(task_id, 'done')
                success = True
            else:
                self.task_manager.update_task_status(task_id, 'failed')
                success = False

            return {
                "success": success,
                "task_id": task_id,
                "assigned_to": assigned_to,
                "final_state": final_state.to_dict(),
                "result": final_state.final_result
            }

        except Exception as e:
            self.task_manager.update_task_status(task_id, 'failed')
            return {
                "success": False,
                "task_id": task_id,
                "error": str(e)
            }

    def dispatch_batch(
        self,
        status: str = 'inbox',
        limit: int = 10
    ) -> Dict[str, Any]:
        """批量分配任务

        Args:
            status: 筛选状态
            limit: 最大数量

        Returns:
            批量执行结果
        """
        tasks = self.task_manager.list_tasks(status=status, limit=limit)

        results = []
        for task in tasks:
            result = self.dispatch_task(task['id'])
            results.append(result)

        return {
            "total": len(results),
            "success": sum(1 for r in results if r.get('success')),
            "failed": sum(1 for r in results if not r.get('success')),
            "results": results
        }


def main():
    """主函数 - 命令行接口"""
    import sys

    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m agent_os.task_dispatcher <task_id>")
        print("  python -m agent_os.task_dispatcher --batch [status]")
        print("\nExamples:")
        print("  python -m agent_os.task_dispatcher TASK-001")
        print("  python -m agent_os.task_dispatcher --batch inbox")
        return

    dispatcher = TaskDispatcher()

    if sys.argv[1] == '--batch':
        status = sys.argv[2] if len(sys.argv) > 2 else 'inbox'
        result = dispatcher.dispatch_batch(status=status)

        print(f"\nBatch Dispatch Results:")
        print(f"  Total: {result['total']}")
        print(f"  Success: {result['success']}")
        print(f"  Failed: {result['failed']}")

    else:
        task_id = sys.argv[1]
        result = dispatcher.dispatch_task(task_id)

        if result['success']:
            print(f"\nTask completed successfully")
            print(f"Result: {json.dumps(result['result'], ensure_ascii=False, indent=2)}")
        else:
            print(f"\nTask failed: {result.get('error', 'Unknown error')}")


if __name__ == '__main__':
    main()
