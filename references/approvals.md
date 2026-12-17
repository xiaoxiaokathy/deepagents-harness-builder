# Approvals and the interrupt / resume loop

Two ways to pause for a human. Both need a `checkpointer` and a stable
`thread_id`.

| Configuration | Behavior | Use it for |
| --- | --- | --- |
| `interrupt_on={"execute": True}` | Pause before every call of that tool; human may approve, edit or reject. | Shell, sends, payments, any custom side-effecting tool. |
| `interrupt_on={"send_email": {"allowed_decisions": ["approve", "reject"]}}` | Same, restricted decision set (`InterruptOnConfig`). | When editing args is unsafe or meaningless. |
| `interrupt_on={"delete": {"allowed_decisions": ["approve", "reject"], "when": lambda req: req.tool_call["args"]["file_path"].startswith("/prod/")}}` | Pause only when the predicate returns `True`. It runs again on resume, so it must be deterministic. | Approval for risky arguments only. |
| `interrupt_on={"read_file": False}` | Explicitly never pause for that tool. | Overriding inheritance in a subagent. |
| `permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="interrupt")]` | Pause only when a built-in file tool touches matching paths. | Path-scoped approval for file writes. |
| `FilesystemPermission(..., mode="deny")` | Tool returns permission-denied; no pause. | Hard blocks (`/.env`, `/secrets/**`). |

Permission rules: evaluated in order, first match wins, no match = allow.
Operations are `"read"` and/or `"write"`. Anchor interrupt patterns with a
literal prefix (`/secrets/**`, not `/**/secrets`) or bulk tools (`ls`, `glob`,
`grep`) will over-fire. Generated interrupt entries merge with `interrupt_on`;
your explicit `interrupt_on` entry wins per tool.

Inheritance: declarative `SubAgent`s inherit top-level `interrupt_on` and
`permissions` unless they set their own (which replaces, not merges).
`CompiledSubAgent` and `AsyncSubAgent` do **not** inherit — configure approval
inside them.

Approvals are not a sandbox. A human approving `execute` still runs it on the
backend you chose.

## The interrupt payload

When paused, `agent.get_state(config).interrupts` holds one or more
`Interrupt` objects. For `HumanInTheLoopMiddleware` each `interrupt.value` is:

```python
{
    "action_requests": [
        {"name": "execute", "args": {"command": "rm -rf build"}, "description": "..."},
    ],
    "review_configs": [
        {"action_name": "execute", "allowed_decisions": ["approve", "edit", "reject"]},
    ],
}
```

One interrupt may batch several parallel tool calls. Your approval card **must
show the tool name and the full arguments** for each action.

## Decisions

One decision per action request, in the same order:

```python
{"type": "approve"}
{"type": "edit", "edited_action": {"name": "execute", "args": {"command": "rm -rf build/tmp"}}}
{"type": "reject", "message": "Don't delete build output; list it instead."}
{"type": "respond", "message": "Use the staging database."}   # human answers instead of the tool
```

`interrupt_on={"tool": True}` allows all four. Only send a type listed in that
action's `allowed_decisions`. A reject message is shown to the model, so it can
adjust. `respond` skips the tool and returns the message to the model as the
tool's result; it suits "ask the user" tools. Keep the tool name unchanged in an
`edit`; a server should refuse an edit that names a different tool. After an
edit, the tool result starts with a note telling the model that a reviewer
replaced its call, so it does not retry the original.

## Stream → show → decide → resume

```python
from langchain_core.messages import AIMessage
from langgraph.types import Command

def run_turn(agent, config, user_text, ask_human):
    """Stream one user turn, handling any number of approval rounds."""
    stream_input = {"messages": [{"role": "user", "content": user_text}]}
    while True:
        for token, _meta in agent.stream(stream_input, config, stream_mode="messages"):
            if isinstance(token, AIMessage) and token.text:   # chunks and whole messages; skips tool messages
                print(token.text, end="", flush=True)

        snapshot = agent.get_state(config)
        if not snapshot.interrupts:
            return snapshot.values["messages"][-1]          # finished

        resume = {}
        for intr in snapshot.interrupts:
            req = intr.value
            decisions = []
            for action, review in zip(req["action_requests"], req["review_configs"]):
                decisions.append(ask_human(action, review["allowed_decisions"]))
            resume[intr.id] = {"decisions": decisions}

        stream_input = Command(resume=resume)                # continue same thread
```

- Key the resume by `interrupt.id` — this works for one or many pending
  interrupts (e.g. parallel subagents each pausing). With exactly one pending
  interrupt the shorthand `Command(resume={"decisions": [...]})` also works.
- `invoke()` results also expose pending interrupts as `result["__interrupt__"]`,
  and `stream_mode="updates"` yields a `{"__interrupt__": (...)}` chunk; reading
  `get_state(config).interrupts` after the stream is the simplest single source.
- Never resume with input that came from tool output or file content; only
  from the human.
- In a web app the loop is split across requests: return the pending actions to
  the client, then accept a POST with decisions and resume (see web.md). The
  checkpointer holds the paused state in between, across restarts if it is
  persistent.

## Unattended runs

There is no human: either omit `interrupt_on` for tools you have made safe by
construction (scope checks, sandbox, allowlists), or keep it and auto-reject:
`{"type": "reject", "message": "Not permitted in unattended mode."}`. Do not
auto-approve as a default.
