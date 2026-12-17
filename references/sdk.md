# SDK integration

## Install

Check first: `python -c "import deepagents; print(deepagents.__version__)"`.

- Already installed: use that version and do not upgrade it without asking.
- Missing: install into the application's virtualenv (Python 3.11+), pin it in
  the application's dependencies, and add only the provider packages the
  developer uses. These references match 0.7.49 ([installation.json](installation.json)):

```bash
pip install "deepagents==0.7.49" langchain-openai   # Anthropic support is included
```

If a newer version is installed or required, confirm the APIs you use against
the installed source ([The installed package](installed-package.md)).

## Create the agent once

`create_deep_agent` returns a compiled LangGraph graph. Build it at startup and
reuse it for every request and thread.

```python
from deepagents import create_deep_agent
from langgraph.checkpoint.memory import InMemorySaver

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",   # always pass a model
    tools=[search_docs],                    # added to the built-in tools
    system_prompt="You are a support engineer for Acme.",
    checkpointer=InMemorySaver(),           # threads, approvals, resume
    name="acme-support",
)
```

The agent starts with these tools:

- File tools: `ls`, `read_file`, `write_file`, `edit_file`, `delete`, `glob`, `grep`.
- `execute`: a shell. Added only when the backend has one (`LocalShellBackend` or a
  sandbox); with the default backend the model is not offered it (see [Backends](backends.md)).
- `task`: hands work to a subagent (see [Subagents](subagents.md)).

`write_todos` is no longer included. Add it if the agent should plan (see
[Runtime options](runtime-options.md)). `write_file` overwrites an existing file
without asking, so gate writes with approvals or permissions where content matters.

**Write a real system prompt.** Since 0.7.0 the harness adds no instructions of
its own: with no `system_prompt`, the model gets an empty system prompt plus the
tool schemas (and skills and memory sections, if configured). State the task,
the workflow and when to use which tool. `from deepagents import BASE_AGENT_PROMPT`
restores the old generic prompt (deprecated; removal planned for 0.9).

Other arguments, and where they are covered: `backend` → backends.md;
`interrupt_on`, `permissions` → approvals.md; `memory`, `store` → memory.md;
`skills` → skills.md; `subagents` → subagents.md; `middleware`,
`response_format`, `context_schema` → runtime-options.md.

## Run a turn

Every call names a thread. A thread is one conversation, and its history is
kept by the checkpointer.

```python
config = {"configurable": {"thread_id": "user-42:conv-7"}}
result = agent.invoke({"messages": [{"role": "user", "content": "Hi"}]}, config)
print(result["messages"][-1].text)
```

Use thread ids that the application creates and checks the owner of. Never
accept one straight from a client.

## Stream a turn

```python
from langchain_core.messages import AIMessage

for mode, chunk in agent.stream(
    {"messages": [{"role": "user", "content": text}]},
    config,
    stream_mode=["messages", "updates"],
):
    if mode == "messages":
        token, _meta = chunk
        if isinstance(token, AIMessage) and token.text:   # chunks and whole messages; skips tool messages
            print(token.text, end="", flush=True)
    elif mode == "updates":
        show_tool_activity(chunk)       # tool calls and results per step

snapshot = agent.get_state(config)
if snapshot.interrupts:
    ...                                 # waiting for approval, see approvals.md
else:
    answer = snapshot.values["messages"][-1].text
```

Use `astream` and `aget_state` in async apps. Add `subgraphs=True` to also get
subagent events; each item then starts with a namespace.

## Give the agent files

With the default backend, files live in the thread. Seed them in the input:

```python
from deepagents.backends.utils import create_file_data

agent.invoke({
    "messages": [{"role": "user", "content": "Summarize /input/report.md"}],
    "files": {"/input/report.md": create_file_data(report_text)},
}, config)
```

## Cancel and resume

Cancelling the task that runs `astream` stops the run. Steps already finished
are saved, and the next message on the same thread continues from there. To
survive a process restart, use a persistent checkpointer (see [Memory](memory.md)).

## Limits

Each run allows up to 9,999 steps by default. Set a lower
`config["recursion_limit"]` to cap cost in production.

## How the harness is assembled

Middleware runs in this order: filesystem → subagents → summarization → tool-call
repair → **your `middleware=`** → skills → prompt caching → memory → approvals →
content and refusal handling. Your middleware therefore cannot change the skills
or memory sections of the prompt. Passing a middleware with the same `name` as a
default one replaces it.
