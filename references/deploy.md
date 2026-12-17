# Deploy

Three targets. Pick the one matching where the developer already runs things.

## 1. Your own service

The FastAPI pattern in web.md, containerized. You own the checkpointer
(`AsyncPostgresSaver`), store (`PostgresStore`), auth, scaling and the event
workers ([Event loop](events.md)). Run `.setup()` on the Postgres saver/store once at
deploy time.

## 2. LangGraph Agent Server (LangSmith Deployments or self-hosted)

The platform provides persistence, threads/runs APIs, streaming, interrupts,
background runs, crons and webhooks. Expose a module-level graph and a
`langgraph.json`:

```json
{"dependencies": ["."], "graphs": {"agent": "./agent.py:agent"}, "env": ".env"}
```

```python
# agent.py
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    tools=[...],
    system_prompt=open("surfaces/system_prompt.md").read(),
    backend=CompositeBackend(
        default=StateBackend(),
        routes={"/memories/": StoreBackend(namespace=lambda rt: ("memories", rt.server_info.user.identity))},
    ),
    memory=["/memories/AGENTS.md"],
    interrupt_on={"send_email": True},
    # no checkpointer/store: the server injects them
)
```

```bash
pip install -U "langgraph-cli[inmem]"
langgraph dev            # local server + Studio; verify the graph loads and an interrupt resumes
langgraph build -t my-agent   # container image for self-hosting
```

- `StoreBackend(namespace=...)` with no `store=` uses the platform store.
  `rt.server_info.user.identity` is populated only when custom auth is
  configured (`"auth"` in `langgraph.json`); without auth, use a context field.
- Clients: `langgraph_sdk.get_client(url=...)` → `threads.create()`,
  `runs.stream(thread_id, "agent", input=..., stream_mode="messages")`; resume an
  interrupt with `runs.stream(..., command={"resume": {...}})`. React:
  `useStream` from `@langchain/langgraph-sdk/react`.
- Event loop on the platform: `client.crons.create(...)` for schedules,
  background runs + `webhook=` for event processing.
- Async (remote) subagents (`AsyncSubAgent`) target graphs on this server.

## 3. `deepagents deploy` (managed, config-only)

For agents defined by files rather than Python: a directory with `AGENTS.md`
(instructions), `agent.json` (name + model), `skills/`, optional `tools.json`
referencing registered MCP servers. Then `deepagents deploy` (requires
`LANGSMITH_API_KEY`). See `examples/deploy-*` in the deepagents repo:

```json
{
  "name": "my-agent",
  "runtime": {"model": {"model_id": "anthropic:claude-sonnet-4-6"}}
}
```

Choose this when the harness is mostly instructions, skills and MCP tools. If
it needs custom Python tools or middleware (e.g. `RubricMiddleware`), check the
current `deepagents deploy` docs for code support, or use option 2.

## Before claiming a deployment works

Run the graph locally (`langgraph dev`), send one message, trigger and resume
one interrupt, restart the server and resume the same thread. Do not create
cloud resources, deployments or spend money without the developer's explicit
go-ahead.
