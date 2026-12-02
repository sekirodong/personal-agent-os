"""
Personal Agent OS - 状态定义 (纯 Python 版本)
不依赖 LangGraph,使用标准 Python dataclass
"""
from dataclasses import dataclass, field, asdict
from typing import Optional, Literal, List, Dict, Any
from datetime import datetime
import json


@dataclass
class AgentState:
    """Personal Agent OS 全局状态"""

    # ============ 任务标识 ============
    task_id: str
    user_request: str
    task_type: Literal["design", "execute", "analyze", "report"] = "execute"
    priority: int = 2  # 1=高, 2=中, 3=低

    # ============ 执行路径 ============
    assigned_to: Literal["claude", "codex", "dsh", "none"] = "none"
    execution_plan: List[Dict[str, Any]] = field(default_factory=list)
    current_step: int = 0

    # ============ 中间结果 ============
    codex_output: Optional[Dict[str, Any]] = None
    dsh_output: Optional[Dict[str, Any]] = None

    # ============ 最终结果 ============
    final_result: Optional[Dict[str, Any]] = None
    status: Literal["pending", "routing", "executing", "completed", "failed"] = "pending"
    error_message: Optional[str] = None

    # ============ 时间戳 ============
    created_at: str = ""
    started_at: Optional[str] = None
    completed_at: Optional[str] = None

    # ============ 用户上下文 ============
    user_profile: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """转换为字典"""
        return asdict(self)

    def to_json(self) -> str:
        """转换为 JSON"""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> 'AgentState':
        """从字典创建"""
        return cls(**data)


def create_initial_state(
    user_request: str,
    priority: int = 2,
    user_profile: Optional[Dict[str, Any]] = None
) -> AgentState:
    """创建初始状态

    Args:
        user_request: 用户请求
        priority: 优先级 (1-3)
        user_profile: 用户背景

    Returns:
        初始化的 AgentState
    """
    if user_profile is None:
        user_profile = {
            "name": "周泽东",
            "role": "计算机大三学生",
            "goal": "AI开发实习",
            "skills": ["Python", "Docker", "RAG", "LangChain"],
            "experience": [
                "灵机阁 AI 娱乐平台",
                "Token 中转站",
                "Hermes Agent"
            ]
        }

    task_id = f"TASK-{datetime.now().strftime('%Y%m%d-%H%M%S')}"

    return AgentState(
        task_id=task_id,
        user_request=user_request,
        priority=priority,
        created_at=datetime.now().isoformat(),
        user_profile=user_profile
    )


# 测试代码
if __name__ == '__main__':
    # 测试创建状态
    state = create_initial_state("测试任务", priority=1)

    assert state.task_id.startswith("TASK-")
    assert state.user_request == "测试任务"
    assert state.priority == 1
    assert state.status == "pending"
    assert state.user_profile["name"] == "周泽东"

    print("✅ 状态创建测试通过")

    # 测试序列化
    state_dict = state.to_dict()
    assert isinstance(state_dict, dict)
    print("✅ 序列化测试通过")

    # 测试JSON
    state_json = state.to_json()
    print("\n示例状态 JSON:")
    print(state_json)

    # 测试反序列化
    restored_state = AgentState.from_dict(state_dict)
    assert restored_state.task_id == state.task_id
    print("\n✅ 反序列化测试通过")

    print("\n✅ 所有测试通过!")
