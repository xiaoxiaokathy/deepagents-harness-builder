# Backends

The backend decides where the built-in file tools read and write, and whether
`execute` (shell) works. Choose it before writing any tool code.

```python
from deepagents.backends import (
    StateBackend, FilesystemBackend, LocalShellBackend,
    StoreBackend, CompositeBackend, LangSmithSandbox,
)
```

| Backend | Files live in | `execute` | Use it for |
| --- | --- | --- | --- |
| `StateBackend()` (default) | Thread state (checkpointer) | Not added | Web apps, scratch space, multi-tenant. Safest default. |
| `FilesystemBackend(root_dir, virtual_mode=True)` | Real disk under `root_dir` | Not added | Agents that read/write a project folder. |
| `LocalShellBackend(root_dir, ...)` | Real disk + host shell | **Yes, unrestricted** | Local dev CLIs you personally trust. Never servers. |
| `StoreBackend(namespace=..., store=...)` | LangGraph `BaseStore` | Not added | Durable, cross-thread files (memories, user docs). |
| `CompositeBackend(default, routes)` | Routes by path prefix | Default's | Mixing the above. |
| `LangSmithSandbox(sandbox)` / `BaseSandbox` subclass | Isolated sandbox | Yes, isolated | Running code from untrusted input. |

## Security rules

- `FilesystemBackend(virtual_mode=True)` (the default in 0.7.x) anchors all paths
  to `root_dir` and blocks `..` and `~`. `virtual_mode=False` gives the agent
  any path on the machine. Always set `virtual_mode=True` explicitly.
- `LocalShellBackend` runs arbitrary commands as your user. `virtual_mode` and
  `permissions` provide **no** protection once shell exists. Pair it with
  `interrupt_on={"execute": True, "write_file": True, "edit_file": True, "delete": True}`,
  pass a minimal `env={"PATH": "/usr/bin:/bin"}` (`inherit_env=False` is the
  default — keep it so API keys don't leak), and keep `timeout` low.
- Do not put secrets inside `root_dir`. `FilesystemBackend` is not a secret scanner.
- `permissions` are enforced by the file *tools*, not the backend. Your own code
  calling `backend.read(...)` bypasses them.

## Recipes

Project folder, read-mostly, writes need approval:

```python
from deepagents import create_deep_agent, FilesystemPermission
from deepagents.backends import FilesystemBackend
from langgraph.checkpoint.memory import InMemorySaver

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    backend=FilesystemBackend(root_dir="/srv/workspace/project", virtual_mode=True),
    permissions=[
        FilesystemPermission(operations=["read", "write"], paths=["/.env", "/secrets/**"], mode="deny"),
        FilesystemPermission(operations=["write"], paths=["/**"], mode="interrupt"),
    ],
    checkpointer=InMemorySaver(),
)
```

Scratch in state, durable memories in a store (the standard long-term-memory layout):

```python
from langgraph.store.memory import InMemoryStore

store = InMemoryStore()
backend = CompositeBackend(
    default=StateBackend(),
    routes={
        "/memories/": StoreBackend(
            namespace=lambda rt: ("memories", rt.context.user_id),
            store=store,
        ),
    },
)
```

- Route prefixes start and end with `/`. The prefix is stripped before the
  routed backend sees the path, but `permissions` match the full path the agent
  used (`/memories/notes.md`, not `/notes.md`).
- `namespace` receives the LangGraph `Runtime`. Components must be non-empty
  strings of `[A-Za-z0-9-_.@+:~]`; no wildcards. Derive it from trusted run
  context (`context_schema`), never from model output. On LangGraph Agent
  Server you can use `rt.server_info.user.identity`.

Real sandbox for code execution:

```python
from langsmith.sandbox import SandboxClient   # check the installed langsmith API
from deepagents.backends import LangSmithSandbox

sandbox = SandboxClient().create_sandbox(...)   # see LangSmith sandbox docs
backend = LangSmithSandbox(sandbox)
```

Maintained sandbox integrations (check their READMEs for constructor details):
`langchain-daytona`, `langchain-modal`, `langchain-runloop`,
`langchain-vercel-sandbox`, and `langchain-quickjs` (in-process JS, not a shell).

For anything else (Docker, a VM, E2B), subclass
`deepagents.backends.sandbox.BaseSandbox` and implement `execute`, `id`,
`upload_files` and `download_files`; the file tools then run through shell
commands inside the sandbox.
