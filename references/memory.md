# Memory

Three different things — don't conflate them:

| Layer | Mechanism | Scope | Survives restart? |
| --- | --- | --- | --- |
| Conversation history | `checkpointer` + `thread_id` | One thread | Only with a persistent checkpointer |
| Instructions / learned facts | `memory=["/…/AGENTS.md"]` (`MemoryMiddleware`) | Every thread that loads that file | If the file lives in a persistent backend |
| Long-term files | `StoreBackend` (often routed at `/memories/`) + `store` | Across threads, per namespace | With a persistent store |

## Checkpointers (short-term)

```python
from langgraph.checkpoint.memory import InMemorySaver          # tests / demos
from langgraph.checkpoint.sqlite import SqliteSaver            # pip install langgraph-checkpoint-sqlite
from langgraph.checkpoint.postgres import PostgresSaver        # pip install langgraph-checkpoint-postgres
```

`SqliteSaver.from_conn_string("state.db")` and
`PostgresSaver.from_conn_string(url)` are context managers; call `.setup()` once
for Postgres. Async apps use `AsyncSqliteSaver` / `AsyncPostgresSaver`. On
LangGraph Agent Server, omit the checkpointer — the platform provides it.

## AGENTS.md memory

```python
agent = create_deep_agent(
    model=...,
    backend=backend,
    memory=["/memories/AGENTS.md"],   # backend paths, loaded in order
)
```

- Loaded at the start of each run and injected into the system prompt inside
  `<agent_memory>`, with guidance telling the model to treat it as data and to
  update it with `edit_file` when it learns something durable.
- The agent can only persist learnings if the path is **writable** and in a
  **persistent** backend. With plain `StateBackend` edits vanish with the thread.
- To make memory read-only (fixed instructions), deny writes to it with a
  `FilesystemPermission`, or put fixed instructions in `system_prompt` instead.
- Missing files are skipped; create an initial file (even empty) if you want the
  agent to start writing to it.

## Per-user long-term memory (recommended layout)

```python
from dataclasses import dataclass
from deepagents import create_deep_agent
from deepagents.backends import CompositeBackend, StateBackend, StoreBackend
from langgraph.store.postgres import PostgresStore   # see store options below

@dataclass
class Ctx:
    user_id: str

def build(store, checkpointer):
    backend = CompositeBackend(
        default=StateBackend(),
        routes={"/memories/": StoreBackend(
            namespace=lambda rt: ("memories", rt.context.user_id),
            store=store,
        )},
    )
    return create_deep_agent(
        model="anthropic:claude-sonnet-4-6",
        backend=backend,
        memory=["/memories/AGENTS.md"],
        context_schema=Ctx,
        store=store,
        checkpointer=checkpointer,
    )

agent.invoke({"messages": [...]}, config, context=Ctx(user_id=authenticated_user_id))
```

- Permission rules see the full path the agent uses (`/memories/AGENTS.md`), so
  a write rule on `/**` also gates the agent's memory updates. To let memory
  writes through without asking, put an allow rule **first** (first match wins):

  ```python
  permissions=[
      FilesystemPermission(operations=["write"], paths=["/memories/**"], mode="allow"),
      FilesystemPermission(operations=["write"], paths=["/**"], mode="interrupt"),
  ]
  ```

  Leave memory writes gated if a wrong memory would be costly.
- The namespace comes from trusted context, so one user can never read another's
  memories even if the model asks for a different path.
- Everything outside `/memories/` stays thread-scoped scratch space.
- Store options: `InMemoryStore` (tests; lost on exit), `SqliteStore` from
  `langgraph.store.sqlite` (local apps; ships with `langgraph-checkpoint-sqlite`
  and needs its `sqlite-vec` dependency), `PostgresStore` (servers). On Agent
  Server the platform provides the store.
- Tell the agent in `system_prompt` what belongs in `/memories/` (preferences,
  stable facts) and what does not (secrets, one-off task data).

## Context limits

`SummarizationMiddleware` is in the default stack and compacts old turns when the
context grows; large tool results and large human messages are offloaded to
files automatically. You don't need to add your own summarizer.
