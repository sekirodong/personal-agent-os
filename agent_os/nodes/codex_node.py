"""
Personal Agent OS - Codex 设计节点 (纯 Python 版本)
负责系统设计、架构和代码实现
"""
import json
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '../..'))
from agent_os.state import AgentState

CODEX_PROMPT = """# Role Definition
You are the architect and engineer of Personal Agent OS, responsible for designing and implementing core features.

## User Background
- Name: {user_name}
- Role: {user_role}
- Goal: {user_goal}
- Existing Skills: {user_skills}

## Current Task
Task ID: {task_id}
User Request: {user_request}

## Execution Plan
{execution_plan}

## Project Constraints
- Local execution (Windows)
- Python 3.11+
- SQLite database
- Prefer standard library
- Type Hints required
- No heavy dependencies

## Existing Database Schema
Tables: tasks, work_skills, skill_evidence, career_goals, learning_sessions, knowledge_docs, automation_log

## Workflow
1. Output design plan (don't write code directly)
2. Explain tech choices and reasoning
3. List implementation steps
4. Identify risk points

## Output Format
Return pure JSON (no markdown code blocks):
{{
  "design": {{
    "summary": "Design summary (2-3 sentences)",
    "approach": "Implementation method",
    "tech_stack": ["tech1", "tech2"],
    "risks": ["risk1", "risk2"]
  }},
  "implementation": {{
    "files": [
      {{
        "path": "relative_path",
        "description": "file_description",
        "content": "complete_code"
      }}
    ],
    "dependencies": ["new_dependency"],
    "usage": "usage_instructions"
  }},
  "next_steps": ["next_step1", "next_step2"]
}}

Please start designing and implementing.
"""


def codex_designer_node(state: AgentState) -> AgentState:
    """Codex 设计节点

    负责设计和开发任务。

    Args:
        state: 当前状态

    Returns:
        更新后的状态
    """
    print(f"[Codex] Starting design: {state.user_request}")

    # 检查 API Key
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        print("[Codex] ERROR: OPENAI_API_KEY not set")
        state.status = "failed"
        state.error_message = "OPENAI_API_KEY not configured"
        return state

    try:
        import requests

        # 构建任务上下文
        user_profile = state.user_profile
        execution_plan_str = json.dumps(
            state.execution_plan,
            ensure_ascii=False,
            indent=2
        )

        prompt = CODEX_PROMPT.format(
            user_name=user_profile.get("name", "User"),
            user_role=user_profile.get("role", "User"),
            user_goal=user_profile.get("goal", "Improve skills"),
            user_skills=", ".join(user_profile.get("skills", [])),
            task_id=state.task_id,
            user_request=state.user_request,
            execution_plan=execution_plan_str
        )

        # 调用 OpenAI API
        print("[Codex] Calling OpenAI API...")

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }

        data = {
            "model": "gpt-4o",
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ],
            "temperature": 0
        }

        response = requests.post(
            "https://api.openai.com/v1/chat/completions",
            headers=headers,
            json=data,
            timeout=120
        )

        if response.status_code != 200:
            raise Exception(f"API Error: {response.status_code} - {response.text}")

        result = response.json()
        content = result["choices"][0]["message"]["content"].strip()

        # 移除 markdown 代码块标记
        if content.startswith("```json"):
            content = content[7:]
        if content.startswith("```"):
            content = content[3:]
        if content.endswith("```"):
            content = content[:-3]
        content = content.strip()

        # 解析结果
        output = json.loads(content)

        # 更新状态
        state.codex_output = output
        state.status = "executing"

        print(f"[Codex] Design complete: {output['design']['summary']}")

    except json.JSONDecodeError as e:
        print(f"[Codex] JSON parsing error: {e}")
        state.status = "failed"
        state.error_message = f"JSON parsing failed: {e}"

    except Exception as e:
        print(f"[Codex] Error: {e}")
        state.status = "failed"
        state.error_message = str(e)

    return state
