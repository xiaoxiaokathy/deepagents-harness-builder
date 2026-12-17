# Tools

## Custom tools

Plain functions with type hints and a docstring become tools. Use
`langchain_core.tools.tool` for explicit names/schemas.

```python
from pathlib import Path
from langchain_core.tools import tool

DOCS_ROOT = Path("/srv/acme-docs").resolve()

@tool
def read_doc(relative_path: str) -> str:
    """Read one Markdown document from the Acme docs folder.

    Args:
        relative_path: Path inside the docs folder, e.g. "billing/refunds.md".
    """
    target = (DOCS_ROOT / relative_path).resolve()
    if not target.is_relative_to(DOCS_ROOT):          # enforce scope yourself
        return "Error: path is outside the docs folder."
    if target.suffix != ".md" or not target.is_file():
        return "Error: not a Markdown file."
    return target.read_text(encoding="utf-8")[:50_000]

agent = create_deep_agent(model=..., tools=[read_doc])
```

Rules:

- Tools run with **your process's privileges**. `permissions`, `virtual_mode`
  and backend choice do not constrain them. Validate every argument.
- Return short strings or JSON-serializable data. Return error text instead of
  raising for expected failures so the model can recover. An exception stops the
  whole run unless `ToolErrorMiddleware` handles it (see [Guardrails](guardrails.md)).
- Large outputs are auto-evicted to files (`tool_token_limit_before_evict`,
  default 20k tokens) and the model receives a preview — still, cap sizes.
- Side-effecting tools (send email, write DB, pay) belong in `interrupt_on`.
- Async tools (`async def`) work when you call `ainvoke`/`astream`.

## Run context inside tools

Pass trusted per-run data (user id, tenant) through `context_schema`, not
through the prompt:

```python
from dataclasses import dataclass
from langchain.tools import ToolRuntime

@dataclass
class Ctx:
    user_id: str

@tool
def my_orders(runtime: ToolRuntime[Ctx]) -> str:
    """List the current user's recent orders."""
    return orders_for(runtime.context.user_id)    # not model-controlled

agent = create_deep_agent(model=..., tools=[my_orders], context_schema=Ctx)
agent.invoke({"messages": [...]}, config, context=Ctx(user_id="u_42"))
```

`ToolRuntime` parameters are hidden from the model's tool schema.

## MCP tools

```bash
pip install langchain-mcp-adapters
```

```python
from langchain_mcp_adapters.client import MultiServerMCPClient

client = MultiServerMCPClient({
    "docs": {"transport": "streamable_http", "url": "https://example.com/mcp"},
})
mcp_tools = await client.get_tools()
agent = create_deep_agent(model=..., tools=mcp_tools)
```

Treat MCP tool output as untrusted. Put mutating MCP tools in `interrupt_on`.

## Removing or hiding built-in tools

`tools=[...]` is additive. To shrink the surface:

1. **Limit file tools** — pass your own `FilesystemMiddleware`; it replaces the
   default in place:

   ```python
   from deepagents import FilesystemMiddleware
   from deepagents.backends import FilesystemBackend

   backend = FilesystemBackend(root_dir="/srv/data", virtual_mode=True)
   agent = create_deep_agent(
       model=...,
       backend=backend,
       middleware=[FilesystemMiddleware(backend=backend, tools=["ls", "read_file", "glob", "grep"])],
   )
   ```

2. **Hide tools per model/provider** — register a harness profile (beta API,
   process-global, register before `create_deep_agent`):

   ```python
   from deepagents import HarnessProfile, GeneralPurposeSubagentProfile, register_harness_profile

   register_harness_profile(
       "anthropic:claude-sonnet-4-6",
       HarnessProfile(
           excluded_tools=frozenset({"execute", "delete"}),
           general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False),  # drops `task` if no other subagents
       ),
   )
   ```

   Because profiles are keyed by model and global to the process, prefer
   option 1 when several agents in one process share a model.

3. **Override descriptions** — `FilesystemMiddleware(custom_tool_descriptions={"read_file": "..."})`
   or `HarnessProfile(tool_description_overrides={...})`.

## Showing tool activity in a UI

With `stream_mode="updates"`, an AI message containing `tool_calls` shows what
the agent is about to run; the following `ToolMessage` (same `tool_call_id`)
carries the result. Display tool name + arguments, truncate results, and never
render tool output as HTML.
