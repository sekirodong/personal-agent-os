"""
Personal Agent OS - 命令行界面 (纯 Python 版本)
交互式和单次执行模式
"""
import json
import sys
from agent_os.workflow import run_workflow


def print_header():
    """打印欢迎信息"""
    print("\n" + "="*60)
    print(" "*15 + "Personal Agent OS")
    print(" "*10 + "Three-Engine Collaboration System")
    print("="*60)


def print_usage():
    """打印使用说明"""
    print("\nUsage:")
    print("  python -m agent_os.cli run <request>    - Execute a task")
    print("  python -m agent_os.cli interactive      - Interactive mode")
    print("  python -m agent_os.cli help             - Show this help")
    print("\nExamples:")
    print('  python -m agent_os.cli run "Scan projects to identify skills"')
    print('  python -m agent_os.cli run "Design a skill algorithm"')
    print('  python -m agent_os.cli interactive')


def run_once(request: str):
    """执行单次任务

    Args:
        request: 用户请求
    """
    print_header()
    print(f"\nExecuting: {request}\n")

    final_state = run_workflow(request)

    # 显示结果
    print(f"\n{'='*60}")
    print("Task Summary")
    print(f"{'='*60}")
    print(f"Task ID: {final_state.task_id}")
    print(f"Status: {final_state.status}")
    print(f"Assigned to: {final_state.assigned_to}")
    print(f"Task type: {final_state.task_type}")

    if final_state.error_message:
        print(f"\nError: {final_state.error_message}")
    else:
        print(f"\nResult:")
        print(json.dumps(final_state.final_result, ensure_ascii=False, indent=2))


def interactive_mode():
    """交互式模式"""
    print_header()
    print("\nInteractive Mode")
    print("Type 'exit', 'quit', or 'q' to exit\n")

    while True:
        try:
            request = input(">>> ").strip()

            if not request:
                continue

            if request.lower() in ['exit', 'quit', 'q']:
                print("\nGoodbye!")
                break

            if request.lower() in ['help', 'h', '?']:
                print_usage()
                continue

            # 执行任务
            run_once(request)

        except KeyboardInterrupt:
            print("\n\nGoodbye!")
            break
        except Exception as e:
            print(f"\nError: {e}")


def main():
    """主函数"""
    if len(sys.argv) < 2:
        print_header()
        print_usage()
        return

    command = sys.argv[1].lower()

    if command in ['help', 'h', '-h', '--help']:
        print_usage()

    elif command == 'run':
        if len(sys.argv) < 3:
            print("Error: Please provide a request")
            print_usage()
            return

        request = " ".join(sys.argv[2:])
        run_once(request)

    elif command in ['interactive', 'i']:
        interactive_mode()

    else:
        # 默认当作请求执行
        request = " ".join(sys.argv[1:])
        run_once(request)


if __name__ == '__main__':
    main()
