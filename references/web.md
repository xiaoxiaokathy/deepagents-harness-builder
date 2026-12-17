# Web apps (browser + Python server)

A Python server (e.g. FastAPI with server-sent events) owns the agent; the
browser never touches the graph or model keys. Three endpoints are enough:

| Endpoint | Does |
| --- | --- |
| `POST /threads` | Creates a thread id server-side and records its owner. |
| `POST /threads/{id}/messages` | Streams a turn (`agent.astream`); ends with `done` or `interrupt`. |
| `POST /threads/{id}/decisions` | Validates the decisions, resumes with `Command(resume=...)`, streams again. |

## Architecture

- Build the agent **once** at startup (FastAPI `lifespan`) with an async
  checkpointer (`AsyncSqliteSaver` / `AsyncPostgresSaver`) and a store.
- Use async APIs throughout: `agent.astream`, `agent.aget_state`.
- Backend: `StateBackend` default (per-thread, no shell) plus a `StoreBackend`
  route for per-user memories. Never `LocalShellBackend` on a server. If users
  need code execution, use a real sandbox backend per thread/user.
- Pass trusted identity via `context=Ctx(user_id=...)`; derive store namespaces
  from it.

## Thread ownership

Deep Agents has no user model. The app must:

1. Create thread ids server-side and record `thread_id → owner` in its DB.
2. Check ownership on **every** request (send, resume, read history) and
   return 404 for others' threads.
3. Reject new messages while a thread has pending interrupts (409), so the
   approval can't be skipped.

## The approval round-trip over HTTP

1. `POST /threads/{tid}/messages` streams `token` events; if the run pauses it
   sends one `interrupt` event with `[{interrupt_id, actions:[{name, args, allowed}]}]`
   and closes.
2. The UI renders an approval card per action showing **tool name and full
   args**, with only the allowed buttons.
3. `POST /threads/{tid}/decisions` with `{interrupt_id: [decision, ...]}`. The
   server validates: exactly the pending interrupt ids, one decision per action,
   type in `allowed_decisions`, and an `edit` may change args but **not** the
   tool name. Then it resumes with `Command(resume=...)` and streams again.

Because state lives in the checkpointer, the decision can arrive minutes later
or after a server restart.

One turn as server-sent events (FastAPI: return
`EventSourceResponse(stream_turn(...))` from `sse-starlette`):

```python
import json
from langchain_core.messages import AIMessage

async def stream_turn(agent, stream_input, config, context):
    async for token, _meta in agent.astream(stream_input, config, stream_mode="messages", context=context):
        if isinstance(token, AIMessage) and token.text:
            yield {"event": "token", "data": token.text}
    snapshot = await agent.aget_state(config)
    if snapshot.interrupts:
        yield {"event": "interrupt", "data": json.dumps([
            {"interrupt_id": i.id,
             "actions": [{"name": a["name"], "args": a.get("args", {}), "allowed": r["allowed_decisions"]}
                         for a, r in zip(i.value["action_requests"], i.value["review_configs"])]}
            for i in snapshot.interrupts])}
    else:
        yield {"event": "done", "data": json.dumps({"text": snapshot.values["messages"][-1].text})}
```

Validate decisions before resuming; never pass client input straight to
`Command(resume=...)`:

```python
def validate_decisions(interrupts, decisions: dict[str, list[dict]]) -> dict:
    """Return the resume payload, or raise ValueError (send HTTP 400)."""
    pending = {i.id: i.value for i in interrupts}
    if set(decisions) != set(pending):
        raise ValueError("decisions must cover exactly the pending interrupts")
    resume = {}
    for iid, items in decisions.items():
        actions, reviews = pending[iid]["action_requests"], pending[iid]["review_configs"]
        if len(items) != len(actions):
            raise ValueError(f"expected {len(actions)} decisions for {iid}")
        for d, action, review in zip(items, actions, reviews):
            if d.get("type") not in review["allowed_decisions"]:
                raise ValueError(f"decision {d.get('type')!r} not allowed for {action['name']}")
            if d["type"] == "edit":
                edited = d.get("edited_action") or {}
                if edited.get("name") != action["name"] or not isinstance(edited.get("args"), dict):
                    raise ValueError("an edit may change arguments, never the tool")
        resume[iid] = {"decisions": items}
    return resume
```

## Rendering

- Stream text as plain text or sanitized Markdown; never `innerHTML` raw model
  output.
- Show tool activity from `stream_mode="updates"` if useful (tool name + short
  args); truncate results.
- History: `await agent.aget_state(config)` → `values["messages"]` for an owned
  thread.

## Cancellation

If the client disconnects, `sse-starlette` cancels the generator, which cancels
`astream`. Completed steps stay checkpointed; the next message continues the
thread. Add an explicit "stop" endpoint by tracking the running task per thread
and cancelling it.

## Alternatives

If the developer would rather not run their own server, deploy the graph to
LangGraph Agent Server (deploy.md) and use its threads/runs API plus the
`useStream` React hook from `@langchain/langgraph-sdk` — it handles streaming,
interrupts and resume. Authentication then uses LangGraph's custom auth hooks.
