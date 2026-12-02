"""
Personal Agent OS - DSH 执行节点 (纯 Python 版本)
负责批量处理和自动化任务执行
"""
import subprocess
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))
from agent_os.state import AgentState

# 可执行的脚本映射
AVAILABLE_SCRIPTS = {
    "scan_project_skills": "agent_os.scan_project_skills",
    "import_resume_skills": "agent_os.import_resume_skills",
    "generate_skills_dashboard": "agent_os.generate_skills_dashboard",
    "sync_obsidian_index": "agent_os.sync_obsidian_index",
    "backup_files": "agent_os.backup_files",
    "scan_code_skills": "agent_os.scan_code_skills",
    "auto_level_skills": "agent_os.auto_level_skills",
    "generate_weekly_report": "agent_os.generate_weekly_report",
    "run_pipeline": "agent_os.run_pipeline"
}


def dsh_executor_node(state: AgentState) -> AgentState:
    """DSH 执行节点

    执行批量处理和自动化脚本。

    Args:
        state: 当前状态

    Returns:
        更新后的状态
    """
    print(f"[DSH] Executing task: {state.user_request}")

    # 获取执行计划
    if not state.execution_plan:
        state.status = "failed"
        state.error_message = "No execution plan"
        return state

    plan = state.execution_plan[0]
    script_name = plan.get("params", {}).get("script")

    if not script_name:
        # 尝试从 action 推断脚本
        action = plan.get("action", "")
        for key in AVAILABLE_SCRIPTS:
            if key.replace("_", " ") in action.lower():
                script_name = key
                break

    if not script_name or script_name not in AVAILABLE_SCRIPTS:
        state.status = "failed"
        state.error_message = f"Unknown script: {script_name}"
        return state

    script_module = AVAILABLE_SCRIPTS[script_name]

    try:
        print(f"[DSH] Running script: {script_module}")

        # 执行脚本
        result = subprocess.run(
            ["python", "-m", script_module],
            capture_output=True,
            text=True,
            timeout=300,  # 5分钟超时
            encoding='utf-8',
            cwd=os.getcwd()
        )

        # 解析结果
        if result.returncode == 0:
            stdout = result.stdout

            # 尝试解析 JSON 输出
            try:
                output_data = json.loads(stdout)
            except json.JSONDecodeError:
                # 不是 JSON,保存原始输出
                output_data = {
                    "stdout": stdout,
                    "message": "Script executed successfully"
                }

            state.dsh_output = {
                "status": "success",
                "script": script_name,
                "result": output_data
            }
            state.status = "executing"

            print("[DSH] Execution successful")

        else:
            # 执行失败
            state.dsh_output = {
                "status": "failed",
                "script": script_name,
                "error": result.stderr or result.stdout
            }
            state.status = "failed"
            state.error_message = f"Script failed: {result.stderr[:200]}"

            print(f"[DSH] Execution failed: {result.stderr[:100]}")

    except subprocess.TimeoutExpired:
        state.dsh_output = {
            "status": "failed",
            "script": script_name,
            "error": "Execution timeout (5 minutes)"
        }
        state.status = "failed"
        state.error_message = "Script timeout"

        print("[DSH] Execution timeout")

    except Exception as e:
        state.dsh_output = {
            "status": "failed",
            "script": script_name,
            "error": str(e)
        }
        state.status = "failed"
        state.error_message = f"Execution error: {str(e)}"

        print(f"[DSH] Error: {e}")

    return state


# 测试
if __name__ == '__main__':
    from agent_os.state import create_initial_state

    # 测试执行 DSH 脚本
    state = create_initial_state("Scan projects to identify skills")
    state.execution_plan = [
        {
            "step": 1,
            "action": "Scan project directory to identify skills",
            "params": {"script": "scan_project_skills"},
            "status": "pending"
        }
    ]

    result = dsh_executor_node(state)

    print(f"\nStatus: {result.status}")
    print(f"DSH Output: {json.dumps(result.dsh_output, ensure_ascii=False, indent=2)}")
