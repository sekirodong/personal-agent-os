"""LangGraph orchestration for the existing Personal Agent OS nodes."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
import logging
from pathlib import Path
from typing import Any, Iterator, Literal, TypedDict

from langgraph.graph import END, StateGraph

from agent_os.config import CHECKPOINT_DB_PATH
from agent_os.nodes.coordinator import claude_coordinator_node
from agent_os.nodes.codex_node import codex_designer_node
from agent_os.nodes.dsh_node import dsh_executor_node
from agent_os.state import AgentState as PythonAgentState
from agent_os.state import create_initial_state as create_python_initial_state
from agent_os.workflow import finalize_node as python_finalize_node

logger = logging.getLogger(__name__)


class AgentState(TypedDict, total=False):
    """Serializable state shared by the LangGraph and pure Python workflows."""

    task_id: str
    user_request: str
    task_type: Literal["design", "execute", "analyze", "report"]
    priority: int
    assigned_to: Literal["claude", "codex", "dsh", "none"]
    execution_plan: list[dict[str, Any]]
    current_step: int
    codex_output: dict[str, Any] | None
    dsh_output: dict[str, Any] | None
    final_result: dict[str, Any] | None
    status: Literal["pending", "routing", "executing", "completed", "failed"]
    error_message: str | None
    created_at: str
    started_at: str | None
    completed_at: str | None
    user_profile: dict[str, Any]


def create_initial_state(
    user_request: str,
    priority: int = 2,
    user_profile: dict[str, Any] | None = None,
    task_id: str | None = None,
) -> AgentState:
    """Create a LangGraph state using the canonical pure Python defaults."""
    state = create_python_initial_state(user_request, priority, user_profile)
    if task_id:
        state.task_id = task_id
    return state.to_dict()  # type: ignore[return-value]


def _adapt_existing_node(node: Any, state: AgentState) -> AgentState:
    """Run a legacy node; roll back its partial changes when it fails."""
    previous_state = dict(state)
    python_state = PythonAgentState.from_dict(previous_state)
    try:
        updated = node(python_state)
    except Exception as exc:
        error_message = f"{node.__name__} failed: {exc}"
        logger.exception(error_message)
        updated = PythonAgentState.from_dict(previous_state)
        updated.status = "failed"
        updated.error_message = error_message
        updated.completed_at = datetime.now().isoformat()
    if updated.status == "failed":
        error_message = updated.error_message or f"{node.__name__} reported failure"
        logger.error("%s: %s", node.__name__, error_message)
        updated = PythonAgentState.from_dict(previous_state)
        updated.status = "failed"
        updated.error_message = error_message
        updated.completed_at = datetime.now().isoformat()
    return updated.to_dict()  # type: ignore[return-value]


def coordinator_node(state: AgentState) -> AgentState:
    return _adapt_existing_node(claude_coordinator_node, state)


def codex_node(state: AgentState) -> AgentState:
    return _adapt_existing_node(codex_designer_node, state)


def dsh_node(state: AgentState) -> AgentState:
    return _adapt_existing_node(dsh_executor_node, state)


def finalize_node(state: AgentState) -> AgentState:
    """Reuse the pure workflow's finalizer while preserving failed states."""
    python_state = PythonAgentState.from_dict(dict(state))
    if python_state.status == "failed":
        return python_state.to_dict()  # type: ignore[return-value]
    return python_finalize_node(python_state).to_dict()  # type: ignore[return-value]


def _route_after_coordinator(state: AgentState) -> str:
    if state.get("status") == "failed":
        return "end"
    if state.get("assigned_to") == "codex":
        return "codex"
    if state.get("assigned_to") == "dsh":
        return "dsh"
    return "finalizer"


def _route_after_execution(state: AgentState) -> str:
    return "end" if state.get("status") == "failed" else "finalizer"


def create_langgraph_workflow(
    checkpointer: Any | None = None,
    *,
    interrupt_before: list[str] | None = None,
):
    """Build the graph; pass a saver to enable durable checkpoints.

    A checkpointer is injected so graph inspection and non-persistent runs do
    not create or lock a database implicitly.
    """
    graph = StateGraph(AgentState)
    graph.add_node("coordinator", coordinator_node)
    graph.add_node("codex", codex_node)
    graph.add_node("dsh", dsh_node)
    graph.add_node("finalizer", finalize_node)
    graph.set_entry_point("coordinator")
    graph.add_conditional_edges(
        "coordinator",
        _route_after_coordinator,
        {"codex": "codex", "dsh": "dsh", "finalizer": "finalizer", "end": END},
    )
    graph.add_conditional_edges(
        "codex",
        _route_after_execution,
        {"finalizer": "finalizer", "end": END},
    )
    graph.add_conditional_edges(
        "dsh",
        _route_after_execution,
        {"finalizer": "finalizer", "end": END},
    )
    return graph.compile(
        checkpointer=checkpointer,
        interrupt_before=interrupt_before or None,
    )


@contextmanager
def open_checkpointed_workflow(
    db_path: str | Path = CHECKPOINT_DB_PATH,
    *,
    interrupt_before: list[str] | None = None,
) -> Iterator[Any]:
    """Open a SQLite saver for the full lifetime of a compiled graph."""
    from langgraph.checkpoint.sqlite import SqliteSaver

    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # from_conn_string returns a context manager; keep it alive while using app.
    with SqliteSaver.from_conn_string(str(path)) as saver:
        yield create_langgraph_workflow(saver, interrupt_before=interrupt_before)
