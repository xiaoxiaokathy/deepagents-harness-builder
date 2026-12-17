"""Harness factory: build the agent from editable surface files.

The verification, event and learning loops all build the agent through `build_agent`, so the
learning loop can change behavior by editing files in a surfaces directory:

    surfaces/
    ├── system_prompt.md
    ├── tool_descriptions.json   # {"tool_name": "description override"}
    ├── rubric.md
    └── skills/<name>/SKILL.md

Replace TOOLS with the application's real tools.
"""

from __future__ import annotations

import json
from pathlib import Path

from langchain_core.tools import BaseTool, tool

from deepagents import FilesystemPermission, RubricMiddleware, create_deep_agent
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend

AGENT_MODEL = "anthropic:claude-sonnet-4-6"
GRADER_MODEL = "anthropic:claude-opus-4-7"


@tool
def lookup_order(order_id: str) -> str:
    """Look up an order."""
    # Replace with a real implementation. Return corrective error text for bad
    # arguments — it teaches the model and shows up clearly in traces.
    if not order_id.startswith("ORD-"):
        return "Error: order_id must look like 'ORD-12345'. Ask the user if unsure."
    return json.dumps({"order_id": order_id, "status": "shipped", "total": 42.0})


TOOLS: list[BaseTool] = [lookup_order]


def load_surfaces(surface_dir: Path) -> dict:
    surface_dir = Path(surface_dir)
    descs_file = surface_dir / "tool_descriptions.json"
    return {
        "system_prompt": (surface_dir / "system_prompt.md").read_text(encoding="utf-8"),
        "tool_descriptions": json.loads(descs_file.read_text()) if descs_file.exists() else {},
        "rubric": (surface_dir / "rubric.md").read_text(encoding="utf-8"),
        "skills_dir": surface_dir / "skills",
    }


def build_agent(surface_dir: Path, *, checkpointer=None, on_evaluation=None, max_iterations: int = 3):
    s = load_surfaces(surface_dir)

    tools = []
    for t in TOOLS:  # apply description overrides without mutating the originals
        desc = s["tool_descriptions"].get(t.name)
        tools.append(t.model_copy(update={"description": desc}) if desc else t)

    routes = {}
    skills = None
    if s["skills_dir"].is_dir():
        routes["/skills/"] = FilesystemBackend(root_dir=s["skills_dir"], virtual_mode=True)
        skills = ["/skills/"]

    agent = create_deep_agent(
        model=AGENT_MODEL,
        tools=tools,
        system_prompt=s["system_prompt"],
        backend=CompositeBackend(default=StateBackend(), routes=routes),
        skills=skills,
        permissions=[FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")],
        middleware=[RubricMiddleware(model=GRADER_MODEL, max_iterations=max_iterations, on_evaluation=on_evaluation)],
        checkpointer=checkpointer,
        name="harness",
    )
    return agent, s["rubric"]
