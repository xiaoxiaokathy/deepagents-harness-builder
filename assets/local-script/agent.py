"""Terminal Deep Agents harness: a folder assistant with approvals.

Usage:
    pip install deepagents langgraph-checkpoint-sqlite
    export ANTHROPIC_API_KEY=...
    python agent.py --root ./workspace [--thread demo] [--model anthropic:claude-sonnet-4-6]

The agent can read anything under --root (except secrets), and every write,
edit or delete asks you first. No shell access. Conversation state persists in
.agent_state.db so you can quit and resume the same --thread later.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from pathlib import Path

from langchain_core.messages import AIMessage
from langchain_core.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command

from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import FilesystemBackend

SYSTEM_PROMPT = """You help the user organize and summarize the files in their workspace.
Read before you write. Prefer small, reversible edits. When a task is done, say
in one or two sentences what changed."""


def build_agent(root: Path, model: str, checkpointer):
    @tool
    def word_count(path: str) -> str:
        """Count words in a text file inside the workspace.

        Args:
            path: Workspace path such as "/notes/today.md".
        """
        target = (root / path.lstrip("/")).resolve()
        if not target.is_relative_to(root):  # custom tools must enforce scope themselves
            return "Error: path is outside the workspace."
        if not target.is_file():
            return "Error: not a file."
        return str(len(target.read_text(encoding="utf-8", errors="replace").split()))

    return create_deep_agent(
        model=model,
        tools=[word_count],
        system_prompt=SYSTEM_PROMPT,
        backend=FilesystemBackend(root_dir=root, virtual_mode=True),
        permissions=[
            FilesystemPermission(
                operations=["read", "write"],
                paths=["/.env", "/.env.*", "/secrets/**", "/.git/**"],
                mode="deny",
            ),
            FilesystemPermission(operations=["write"], paths=["/**"], mode="interrupt"),
        ],
        checkpointer=checkpointer,
        name="folder-assistant",
    )


def ask_human(action: dict, allowed: list[str]) -> dict:
    """Show one proposed tool call and collect a decision from the terminal."""
    print(f"\n\n--- Approval needed: {action['name']}")
    print(json.dumps(action.get("args", {}), indent=2, ensure_ascii=False)[:4000])
    keys = {"approve": "a", "edit": "e", "reject": "r", "respond": "s"}
    options = "/".join(keys[d] for d in allowed if d in keys)  # e.g. a/e/r/s
    while True:
        choice = input(f"Decision [{options}] ({', '.join(allowed)}; s = respond): ").strip().lower()
        if choice.startswith("a") and "approve" in allowed:
            return {"type": "approve"}
        if choice.startswith("r") and "reject" in allowed:
            reason = input("Reason (shown to the agent): ").strip() or "Rejected by user."
            return {"type": "reject", "message": reason}
        if choice.startswith("s") and "respond" in allowed:
            return {"type": "respond", "message": input("Answer for the tool: ").strip()}
        if choice.startswith("e") and "edit" in allowed:
            raw = input("New args as JSON: ").strip()
            try:
                args = json.loads(raw)
            except json.JSONDecodeError:
                print("Invalid JSON.")
                continue
            return {"type": "edit", "edited_action": {"name": action["name"], "args": args}}


def run_turn(agent, config: dict, user_text: str) -> None:
    stream_input: dict | Command = {"messages": [{"role": "user", "content": user_text}]}
    while True:
        for token, _meta in agent.stream(stream_input, config, stream_mode="messages"):
            if isinstance(token, AIMessage) and token.text:
                print(token.text, end="", flush=True)

        snapshot = agent.get_state(config)
        if not snapshot.interrupts:
            print()
            return

        resume = {}
        for intr in snapshot.interrupts:
            req = intr.value
            decisions = [
                ask_human(action, review["allowed_decisions"])
                for action, review in zip(req["action_requests"], req["review_configs"])
            ]
            resume[intr.id] = {"decisions": decisions}
        stream_input = Command(resume=resume)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--thread", default="default")
    parser.add_argument("--model", default="anthropic:claude-sonnet-4-6")
    args = parser.parse_args()

    root = args.root.resolve()
    if not root.is_dir():
        print(f"Not a directory: {root}", file=sys.stderr)
        return 2

    conn = sqlite3.connect(".agent_state.db", check_same_thread=False)
    agent = build_agent(root, args.model, SqliteSaver(conn))
    config = {"configurable": {"thread_id": args.thread}}

    print(f"Workspace: {root}  thread: {args.thread}  (Ctrl-D to quit)")
    try:
        while True:
            try:
                text = input("\n> ").strip()
            except EOFError:
                break
            if text:
                try:
                    run_turn(agent, config, text)
                except KeyboardInterrupt:
                    print("\n[cancelled — state up to the last step is saved]")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
