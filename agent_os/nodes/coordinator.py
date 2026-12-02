"""
Personal Agent OS - Claude 协调节点 (纯 Python 版本)
负责任务分类、路由决策和执行计划生成
不依赖 LangGraph
"""
import json
import os
from typing import Dict, Any
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))
from agent_os.state import AgentState

# 系统提示词
COORDINATOR_PROMPT = """# 角色定义
你是 Personal Agent OS 的任务协调器,负责分析用户请求并分配给合适的执行引擎。

## 可用的执行引擎

### 1. Codex (设计与开发)
适用场景:
- 系统架构设计
- 数据库 Schema 设计
- 新功能代码实现
- 算法开发
- UI/UX 方案设计
- 代码重构

示例任务:
- "设计一个技能推荐算法"
- "实现简历自动生成功能"
- "重构技能评级模块"

### 2. DSH (批量与重复)
适用场景:
- 扫描文件识别技能
- 批量处理 Markdown 文件
- 定时生成报告
- 数据同步备份
- 执行现有脚本
- 自动化流水线

示例任务:
- "扫描项目识别技能"
- "生成技能仪表盘"
- "备份关键文件"
- "同步 Obsidian 索引"

### 3. Claude (我自己)
适用场景:
- 需求分析
- 战略决策
- 职业规划分析
- 简历优化建议
- 学习路径规划
- 技能差距分析

示例任务:
- "分析我的技能差距"
- "给我简历优化建议"
- "规划学习路径"
- "分析职业准备度"

## 用户背景
- 姓名: {user_name}
- 角色: {user_role}
- 目标: {user_goal}
- 技能: {user_skills}

## 决策流程
1. 理解用户请求的意图
2. 判断任务类型 (design/execute/analyze/report)
3. 选择最合适的执行引擎
4. 生成详细的执行计划

## 路由规则
- 包含"设计"/"架构"/"开发"/"实现"/"算法" → Codex
- 包含"扫描"/"批量"/"生成报告"/"备份"/"同步" → DSH
- 包含"分析"/"建议"/"规划"/"优化"/"差距" → Claude
- 学习/研究类任务 → Claude
- 其他不确定的 → Claude

## 输出格式
返回纯 JSON (不要 markdown 代码块):
{{
  "task_type": "design|execute|analyze|report",
  "assigned_to": "codex|dsh|claude",
  "reasoning": "为什么这样路由的简短原因",
  "execution_plan": [
    {{
      "step": 1,
      "action": "具体动作描述",
      "params": {{"key": "value"}},
      "status": "pending"
    }}
  ]
}}

## 当前用户请求
{user_request}

请分析这个请求并返回路由决策。
"""


def claude_coordinator_node(state: AgentState) -> AgentState:
    """Claude 协调节点

    分析用户请求,决定路由到哪个引擎执行。

    Args:
        state: 当前状态

    Returns:
        更新后的状态
    """
    print(f"[Coordinator] Analyzing task: {state.user_request}")

    # 检查 API Key
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        print("[Coordinator] ERROR: ANTHROPIC_API_KEY not set")
        state.status = "failed"
        state.error_message = "ANTHROPIC_API_KEY not configured"
        return state

    try:
        # 使用 requests 直接调用 Anthropic API (不依赖 langchain)
        import requests

        # 构建提示
        user_profile = state.user_profile
        prompt = COORDINATOR_PROMPT.format(
            user_name=user_profile.get("name", "User"),
            user_role=user_profile.get("role", "User"),
            user_goal=user_profile.get("goal", "Improve skills"),
            user_skills=", ".join(user_profile.get("skills", [])),
            user_request=state.user_request
        )

        # 调用 Anthropic API
        print("[Coordinator] Calling Anthropic API...")

        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }

        data = {
            "model": "claude-opus-4-20250514",
            "max_tokens": 2000,
            "temperature": 0,
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        }

        response = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers=headers,
            json=data,
            timeout=60
        )

        if response.status_code != 200:
            raise Exception(f"API Error: {response.status_code} - {response.text}")

        result = response.json()
        content = result["content"][0]["text"].strip()

        # 移除可能的 markdown 代码块标记
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        # 解析决策
        decision = json.loads(content)

        # 更新状态
        state.task_type = decision["task_type"]
        state.assigned_to = decision["assigned_to"]
        state.execution_plan = decision["execution_plan"]
        state.status = "routing"
        if not state.started_at:
            state.started_at = state.created_at

        print(f"[Coordinator] Decision: {decision['assigned_to']} ({decision['reasoning']})")

    except json.JSONDecodeError as e:
        print(f"[Coordinator] JSON parsing error: {e}")
        print(f"Raw content: {content}")
        state.status = "failed"
        state.error_message = f"JSON parsing failed: {e}"

    except Exception as e:
        print(f"[Coordinator] Error: {e}")
        state.status = "failed"
        state.error_message = str(e)

    return state


# 测试
if __name__ == '__main__':
    from agent_os.state import create_initial_state

    # 测试路由
    test_cases = [
        "Scan projects to identify skills",
        "Design a skill recommendation algorithm",
        "Analyze my skill gaps and provide learning advice"
    ]

    for request in test_cases:
        print(f"\n{'='*60}")
        print(f"Test request: {request}")
        print('='*60)

        state = create_initial_state(request)
        result = claude_coordinator_node(state)

        print(f"\nTask type: {result.task_type}")
        print(f"Assigned to: {result.assigned_to}")
        print(f"Status: {result.status}")

        if result.error_message:
            print(f"Error: {result.error_message}")
