"""
Personal Agent OS - 工作流引擎 (纯 Python 版本)
手动编排三引擎协作,不依赖 LangGraph
"""
import json
from datetime import datetime
from typing import Dict, Any
from agent_os.state import AgentState, create_initial_state
from agent_os.nodes.coordinator import claude_coordinator_node
from agent_os.nodes.codex_node import codex_designer_node
from agent_os.nodes.dsh_node import dsh_executor_node


def finalize_node(state: AgentState) -> AgentState:
    """最终处理节点

    汇总所有执行结果。

    Args:
        state: 当前状态

    Returns:
        最终状态
    """
    print("[Finalizer] Summarizing results...")

    # 汇总结果
    if state.assigned_to == "codex":
        state.final_result = state.codex_output
    elif state.assigned_to == "dsh":
        state.final_result = state.dsh_output
    else:
        # Claude 自己处理的结果
        state.final_result = {
            "message": "Task handled by Claude directly"
        }

    state.status = "completed"
    state.completed_at = datetime.now().isoformat()

    print("[Finalizer] Task completed")

    return state


def route_task(state: AgentState) -> str:
    """路由决策

    根据 assigned_to 决定下一个节点。

    Args:
        state: 当前状态

    Returns:
        下一个节点名称
    """
    assigned = state.assigned_to

    if assigned == "codex":
        return "codex"
    elif assigned == "dsh":
        return "dsh"
    else:
        return "finalizer"  # Claude 自己处理


def run_workflow(user_request: str, priority: int = 2) -> AgentState:
    """运行完整工作流

    Args:
        user_request: 用户请求
        priority: 优先级

    Returns:
        最终状态
    """
    print(f"{'='*60}")
    print(f"Personal Agent OS - Workflow Started")
    print(f"{'='*60}")
    print(f"Request: {user_request}")
    print(f"Priority: {priority}\n")

    # 1. 创建初始状态
    state = create_initial_state(user_request, priority)
    print(f"Task ID: {state.task_id}\n")

    # 2. 协调器节点
    print(f"{'-'*60}")
    print("Phase 1: Coordination")
    print(f"{'-'*60}")
    state = claude_coordinator_node(state)

    if state.status == "failed":
        print(f"\nWorkflow Failed: {state.error_message}")
        return state

    # 3. 路由到执行节点
    next_node = route_task(state)

    print(f"\n{'-'*60}")
    print(f"Phase 2: Execution ({next_node})")
    print(f"{'-'*60}")

    if next_node == "codex":
        state = codex_designer_node(state)
    elif next_node == "dsh":
        state = dsh_executor_node(state)

    if state.status == "failed":
        print(f"\nWorkflow Failed: {state.error_message}")
        return state

    # 4. 完成节点
    print(f"\n{'-'*60}")
    print("Phase 3: Finalization")
    print(f"{'-'*60}")
    state = finalize_node(state)

    print(f"\n{'='*60}")
    print(f"Workflow Completed")
    print(f"{'='*60}")

    return state


# 测试
if __name__ == '__main__':
    import sys

    # 测试用例
    test_requests = [
        "Scan projects to identify skills",
        "Design a skill recommendation algorithm",
        "Analyze my skill gaps"
    ]

    # 选择测试用例
    if len(sys.argv) > 1:
        request = " ".join(sys.argv[1:])
    else:
        request = test_requests[0]

    # 运行工作流
    final_state = run_workflow(request)

    # 显示结果
    print(f"\n{'='*60}")
    print("Final Result")
    print(f"{'='*60}")
    print(json.dumps(final_state.final_result, ensure_ascii=False, indent=2))
