"""
Personal Agent OS - 任务管理 CLI
支持任务的增删改查和仪表盘
"""
import sqlite3
import json
import sys
from datetime import datetime
from typing import List, Dict, Any, Optional


class TaskManager:
    """任务管理器"""

    def __init__(self, db_path: str = "agent_os.db"):
        self.db_path = db_path

    def _get_connection(self):
        """获取数据库连接"""
        return sqlite3.connect(self.db_path)

    def add_task(
        self,
        title: str,
        category: str = "general",
        priority: int = 2,
        skills: Optional[List[str]] = None,
        description: str = ""
    ) -> str:
        """添加任务

        Args:
            title: 任务标题
            category: 分类
            priority: 优先级 (1-3)
            skills: 所需技能列表
            description: 详细描述

        Returns:
            任务 ID
        """
        task_id = f"TASK-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

        conn = self._get_connection()
        conn.execute("""
            INSERT INTO tasks (
                id, title, description, category, priority,
                skills_required, status, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, 'inbox', CURRENT_TIMESTAMP)
        """, (
            task_id,
            title,
            description,
            category,
            priority,
            json.dumps(skills) if skills else None
        ))
        conn.commit()
        conn.close()

        return task_id

    def list_tasks(
        self,
        status: Optional[str] = None,
        category: Optional[str] = None,
        limit: int = 50
    ) -> List[Dict[str, Any]]:
        """列出任务

        Args:
            status: 按状态筛选
            category: 按分类筛选
            limit: 最大返回数量

        Returns:
            任务列表
        """
        conn = self._get_connection()

        query = """
            SELECT id, title, description, category, priority,
                   skills_required, status, created_at, completed_at
            FROM tasks
            WHERE 1=1
        """
        params = []

        if status:
            query += " AND status = ?"
            params.append(status)

        if category:
            query += " AND category = ?"
            params.append(category)

        query += " ORDER BY priority, created_at DESC LIMIT ?"
        params.append(limit)

        cursor = conn.execute(query, params)
        columns = [desc[0] for desc in cursor.description]
        tasks = []

        for row in cursor.fetchall():
            task = dict(zip(columns, row))
            # 解析 skills_required
            if task['skills_required']:
                task['skills_required'] = json.loads(task['skills_required'])
            tasks.append(task)

        conn.close()
        return tasks

    def get_task(self, task_id: str) -> Optional[Dict[str, Any]]:
        """获取单个任务

        Args:
            task_id: 任务 ID (可以是完整ID或后6位)

        Returns:
            任务详情
        """
        conn = self._get_connection()

        cursor = conn.execute("""
            SELECT id, title, description, category, priority,
                   skills_required, status, created_at, completed_at
            FROM tasks
            WHERE id = ? OR id LIKE ?
        """, (task_id, f"%{task_id}"))

        row = cursor.fetchone()
        conn.close()

        if not row:
            return None

        columns = ['id', 'title', 'description', 'category', 'priority',
                   'skills_required', 'status', 'created_at', 'completed_at']
        task = dict(zip(columns, row))

        if task['skills_required']:
            task['skills_required'] = json.loads(task['skills_required'])

        return task

    def update_task_status(
        self,
        task_id: str,
        new_status: str
    ) -> bool:
        """更新任务状态

        Args:
            task_id: 任务 ID
            new_status: 新状态

        Returns:
            是否成功
        """
        conn = self._get_connection()

        cursor = conn.execute("""
            UPDATE tasks
            SET status = ?,
                completed_at = CASE
                    WHEN ? = 'done' THEN CURRENT_TIMESTAMP
                    ELSE NULL
                END
            WHERE id = ? OR id LIKE ?
        """, (new_status, new_status, task_id, f"%{task_id}"))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def delete_task(self, task_id: str) -> bool:
        """删除任务

        Args:
            task_id: 任务 ID

        Returns:
            是否成功
        """
        conn = self._get_connection()

        cursor = conn.execute("""
            DELETE FROM tasks
            WHERE id = ? OR id LIKE ?
        """, (task_id, f"%{task_id}"))

        success = cursor.rowcount > 0
        conn.commit()
        conn.close()

        return success

    def get_statistics(self) -> Dict[str, Any]:
        """获取任务统计

        Returns:
            统计数据
        """
        conn = self._get_connection()

        # 按状态统计
        status_stats = {}
        cursor = conn.execute("""
            SELECT status, COUNT(*) as count
            FROM tasks
            GROUP BY status
        """)
        for row in cursor.fetchall():
            status_stats[row[0]] = row[1]

        # 按分类统计
        category_stats = {}
        cursor = conn.execute("""
            SELECT category, COUNT(*) as count
            FROM tasks
            GROUP BY category
            ORDER BY count DESC
        """)
        for row in cursor.fetchall():
            category_stats[row[0]] = row[1]

        # 按优先级统计
        priority_stats = {}
        cursor = conn.execute("""
            SELECT priority, COUNT(*) as count
            FROM tasks
            WHERE status NOT IN ('done', 'archived')
            GROUP BY priority
        """)
        for row in cursor.fetchall():
            priority_stats[row[0]] = row[1]

        conn.close()

        return {
            "by_status": status_stats,
            "by_category": category_stats,
            "by_priority": priority_stats
        }


def print_task_table(tasks: List[Dict[str, Any]]):
    """打印任务表格

    Args:
        tasks: 任务列表
    """
    if not tasks:
        print("No tasks found")
        return

    # 表头
    print(f"\n{'ID':<12} {'Title':<35} {'Category':<12} {'Priority':<10} {'Status':<10} {'Created':<12}")
    print("-" * 100)

    # 数据行
    for task in tasks:
        task_id = task['id'][-6:]  # 只显示后6位
        title = (task['title'][:32] + '...') if len(task['title']) > 35 else task['title']
        category = task['category']
        priority_map = {1: "[H] High", 2: "[M] Medium", 3: "[L] Low"}
        priority = priority_map.get(task['priority'], str(task['priority']))
        status = task['status']
        created = task['created_at'][:10] if task['created_at'] else ""

        print(f"{task_id:<12} {title:<35} {category:<12} {priority:<10} {status:<10} {created:<12}")


def print_dashboard(manager: TaskManager):
    """打印任务仪表盘

    Args:
        manager: 任务管理器
    """
    stats = manager.get_statistics()

    print("\n" + "="*60)
    print(" "*20 + "Task Dashboard")
    print("="*60)

    # 按状态统计
    print("\nBy Status:")
    for status, count in stats['by_status'].items():
        print(f"  {status:12s}: {count:3d}")

    # 按分类统计
    print("\nBy Category:")
    for category, count in stats['by_category'].items():
        print(f"  {category:12s}: {count:3d}")

    # 按优先级统计
    print("\nBy Priority (Active):")
    priority_map = {1: "High", 2: "Medium", 3: "Low"}
    for priority, count in sorted(stats['by_priority'].items()):
        print(f"  {priority_map.get(priority, str(priority)):12s}: {count:3d}")

    # 待办任务
    todos = manager.list_tasks(limit=10)
    active_todos = [t for t in todos if t['status'] in ['inbox', 'todo', 'doing']]

    if active_todos:
        print("\nActive Tasks (Top 10):")
        for task in active_todos[:10]:
            priority_icon = {1: "[H]", 2: "[M]", 3: "[L]"}.get(task['priority'], "[ ]")
            task_id = task['id'][-6:]
            print(f"  {priority_icon} [{task_id}] {task['title']}")


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print("Usage:")
        print("  python -m agent_os.task_cli add <title> [options]")
        print("  python -m agent_os.task_cli list [options]")
        print("  python -m agent_os.task_cli get <task_id>")
        print("  python -m agent_os.task_cli update <task_id> <status>")
        print("  python -m agent_os.task_cli delete <task_id>")
        print("  python -m agent_os.task_cli dashboard")
        print("\nExamples:")
        print('  python -m agent_os.task_cli add "Learn FastAPI" --category learning --priority 1')
        print('  python -m agent_os.task_cli list --status inbox')
        print('  python -m agent_os.task_cli update TASK-001 doing')
        print('  python -m agent_os.task_cli dashboard')
        return

    manager = TaskManager()
    command = sys.argv[1].lower()

    try:
        if command == 'add':
            if len(sys.argv) < 3:
                print("Error: Please provide task title")
                return

            # 解析参数
            title = sys.argv[2]
            category = "general"
            priority = 2
            skills = []
            description = ""

            i = 3
            while i < len(sys.argv):
                arg = sys.argv[i]
                if arg == '--category' and i + 1 < len(sys.argv):
                    category = sys.argv[i + 1]
                    i += 2
                elif arg == '--priority' and i + 1 < len(sys.argv):
                    priority = int(sys.argv[i + 1])
                    i += 2
                elif arg == '--skills' and i + 1 < len(sys.argv):
                    skills = sys.argv[i + 1].split(',')
                    i += 2
                elif arg == '--description' and i + 1 < len(sys.argv):
                    description = sys.argv[i + 1]
                    i += 2
                else:
                    i += 1

            task_id = manager.add_task(title, category, priority, skills, description)
            print(f"Task created: {task_id}")

        elif command == 'list':
            # 解析筛选条件
            status = None
            category = None
            limit = 50

            i = 2
            while i < len(sys.argv):
                arg = sys.argv[i]
                if arg == '--status' and i + 1 < len(sys.argv):
                    status = sys.argv[i + 1]
                    i += 2
                elif arg == '--category' and i + 1 < len(sys.argv):
                    category = sys.argv[i + 1]
                    i += 2
                elif arg == '--limit' and i + 1 < len(sys.argv):
                    limit = int(sys.argv[i + 1])
                    i += 2
                else:
                    i += 1

            tasks = manager.list_tasks(status, category, limit)
            print_task_table(tasks)

        elif command == 'get':
            if len(sys.argv) < 3:
                print("Error: Please provide task ID")
                return

            task_id = sys.argv[2]
            task = manager.get_task(task_id)

            if not task:
                print(f"Task not found: {task_id}")
                return

            print("\nTask Details:")
            print(f"  ID: {task['id']}")
            print(f"  Title: {task['title']}")
            print(f"  Description: {task['description'] or '(none)'}")
            print(f"  Category: {task['category']}")
            print(f"  Priority: {task['priority']}")
            print(f"  Status: {task['status']}")
            print(f"  Skills: {', '.join(task['skills_required']) if task['skills_required'] else '(none)'}")
            print(f"  Created: {task['created_at']}")
            print(f"  Completed: {task['completed_at'] or '(not completed)'}")

        elif command == 'update':
            if len(sys.argv) < 4:
                print("Error: Please provide task ID and new status")
                return

            task_id = sys.argv[2]
            new_status = sys.argv[3]

            success = manager.update_task_status(task_id, new_status)
            if success:
                print(f"Task updated: {task_id} -> {new_status}")
            else:
                print(f"Task not found: {task_id}")

        elif command == 'delete':
            if len(sys.argv) < 3:
                print("Error: Please provide task ID")
                return

            task_id = sys.argv[2]
            success = manager.delete_task(task_id)

            if success:
                print(f"Task deleted: {task_id}")
            else:
                print(f"Task not found: {task_id}")

        elif command == 'dashboard':
            print_dashboard(manager)

        else:
            print(f"Unknown command: {command}")
            print("Run without arguments to see usage")

    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()


if __name__ == '__main__':
    main()
