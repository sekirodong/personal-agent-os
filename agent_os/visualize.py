"""Export the LangGraph workflow structure without opening a checkpoint DB."""

from __future__ import annotations

import argparse
from pathlib import Path

from agent_os.config import BASE_DIR
from agent_os.workflow_langgraph import create_langgraph_workflow


def visualize_workflow(output_path: str | Path = BASE_DIR / "workflow_graph.mmd") -> Path:
    """Write the compiled workflow's Mermaid representation and return its path."""
    app = create_langgraph_workflow()
    mermaid = app.get_graph().draw_mermaid()
    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(mermaid.rstrip() + "\n", encoding="utf-8")
    print(f"Workflow graph saved to {output}")
    return output


def print_workflow_info() -> None:
    graph = create_langgraph_workflow().get_graph()
    print("Nodes:")
    for node_name in graph.nodes:
        print(f"  - {node_name}")
    print("Edges:")
    for edge in graph.edges:
        print(f"  - {edge.source} -> {edge.target}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Visualize Personal Agent OS workflow")
    parser.add_argument("--output", type=Path, default=BASE_DIR / "workflow_graph.mmd", help="Mermaid output file")
    parser.add_argument("--info", action="store_true", help="Print graph nodes and edges")
    args = parser.parse_args(argv)
    if args.info:
        print_workflow_info()
    else:
        visualize_workflow(args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
