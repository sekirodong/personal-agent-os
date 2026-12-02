"""Command line entry point for the LangGraph and pure Python workflows."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from agent_os.config import CHECKPOINT_DB_PATH


def _run_stream(app: Any, input_state: dict[str, Any] | None, config: dict[str, Any], initial: dict[str, Any] | None = None) -> dict[str, Any]:
    """Consume update events while retaining the complete accumulated state."""
    result = dict(initial or {})
    for event in app.stream(input_state, config, stream_mode="updates"):
        for node_name, updates in event.items():
            if isinstance(updates, dict):
                result.update(updates)
            print(f"[{node_name.upper()}] Status: {result.get('status', 'unknown')}")
            if node_name == "coordinator":
                print(f"  -> Assigned to: {result.get('assigned_to', 'unknown')}")
    return result


def run_with_langgraph(
    user_request: str,
    priority: int = 2,
    task_id: str | None = None,
    stream: bool = False,
    checkpoint_db: str | Path = CHECKPOINT_DB_PATH,
) -> dict[str, Any]:
    """Run a new graph task and persist checkpoints in SQLite."""
    from agent_os.workflow_langgraph import create_initial_state, open_checkpointed_workflow

    initial_state = create_initial_state(user_request, priority, task_id=task_id)
    thread_id = initial_state["task_id"]
    config = {"configurable": {"thread_id": thread_id}}
    print(f"Task ID: {thread_id}")

    with open_checkpointed_workflow(checkpoint_db) as app:
        if stream:
            result = _run_stream(app, initial_state, config, initial_state)
        else:
            result = app.invoke(initial_state, config)
    return result


def resume_task(
    task_id: str,
    stream: bool = False,
    checkpoint_db: str | Path = CHECKPOINT_DB_PATH,
) -> dict[str, Any]:
    """Resume a paused graph task or return its already completed state."""
    from agent_os.workflow_langgraph import open_checkpointed_workflow

    config = {"configurable": {"thread_id": task_id}}
    with open_checkpointed_workflow(checkpoint_db) as app:
        snapshot = app.get_state(config)
        if not snapshot.values:
            raise ValueError(f"No checkpoint found for task {task_id!r} in {checkpoint_db}")
        if not snapshot.next:
            return dict(snapshot.values)
        if stream:
            return _run_stream(app, None, config, dict(snapshot.values))
        return app.invoke(None, config)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Personal Agent OS workflow CLI")
    parser.add_argument("request", nargs="*", help="User request")
    parser.add_argument("--engine", choices=("langgraph", "pure"), default="langgraph", help="Workflow engine")
    parser.add_argument("--priority", type=int, default=2, choices=(1, 2, 3), help="Task priority")
    parser.add_argument("--task-id", help="Set a stable task/thread ID")
    parser.add_argument("--stream", action="store_true", help="Print node updates as they run")
    parser.add_argument("--resume", metavar="TASK_ID", help="Resume a paused LangGraph task")
    parser.add_argument("--checkpoint-db", type=Path, default=CHECKPOINT_DB_PATH, help="SQLite checkpoint database")
    parser.add_argument("--output", type=Path, metavar="FILE", help="Save the final state as JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        if args.resume:
            if args.engine != "langgraph":
                parser.error("--resume is only supported by the langgraph engine")
            result = resume_task(args.resume, stream=args.stream, checkpoint_db=args.checkpoint_db)
        else:
            request = " ".join(args.request).strip()
            if not request:
                request = input("Enter your request: ").strip()
            if not request:
                parser.error("A non-empty request is required")

            if args.engine == "pure":
                if args.task_id:
                    parser.error("--task-id is only supported by the langgraph engine")
                from agent_os.workflow import run_workflow

                result = asdict(run_workflow(request, priority=args.priority))
            else:
                result = run_with_langgraph(
                    request,
                    priority=args.priority,
                    task_id=args.task_id,
                    stream=args.stream,
                    checkpoint_db=args.checkpoint_db,
                )
    except (ImportError, ModuleNotFoundError) as exc:
        parser.exit(2, f"LangGraph dependencies are missing: {exc}\nInstall with: pip install -r requirements-langgraph.txt\n")
    except ValueError as exc:
        parser.exit(2, f"{exc}\n")

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Result saved to {args.output}")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
