# Personal Agent OS (LangGraph + Automation Suite)

> 基于 **LangGraph + SQLite Checkpointer** 的多智能体工作流编排与个人研发自动化工具集。
> A LangGraph-powered multi-agent workflow orchestrator with SQLite checkpoint recovery, Mermaid topology export, local task board, and 18 Python automation scripts.

## Architecture / 架构概览

```mermaid
graph TD;
    __start__([__start__]) --> coordinator(coordinator);
    coordinator -.-> codex(codex);
    coordinator -.-> dsh(dsh);
    coordinator -.-> finalizer(finalizer);
    codex -.-> finalizer;
    dsh -.-> finalizer;
    finalizer --> __end__([__end__]);
```

## Key Features / 核心能力
- **LangGraph State Orchestration**: 4-node conditional routing graph (`coordinator / codex / dsh / finalizer`) with streaming output (`--stream`) and Mermaid graph generation (`python -m agent_os.visualize`).
- **Persistent Checkpoint & Resume**: Powered by `langgraph-checkpoint-sqlite`, supporting task-level state persistence (`--task-id`) and crash/pause recovery (`--resume`).
- **18 Automation Scripts & Task Board**: Project/code skill scanning, resume consistency auditing, offline JD match analysis, Obsidian vault indexing, weekly report generation, Git `post-commit` usage hooks, and a local SQLite-backed Task Board web UI (`task_board_server.py`).

## Quick Start / 快速开始

```bash
pip install -r requirements-langgraph.txt

# Run offline smoke tests & LangGraph verification (no external API key required)
python -m agent_os.test_all

# Visualize workflow graph
python -m agent_os.visualize --output workflow_graph.mmd --info

# Run workflow with SQLite checkpoint persistence
python -m agent_os.cli_langgraph --task-id demo-01 "Analyze project skill gaps"
python -m agent_os.cli_langgraph --resume demo-01
```

## Verification Scope / 验证说明
- Offline workflow compilation, stub-node routing, SQLite checkpoint pause/resume, and all unit/smoke tests pass cleanly without external API keys.
- Live cloud LLM routing requires setting provider credentials (e.g., `ANTHROPIC_API_KEY` / `OPENAI_API_KEY`) via environment variables.
