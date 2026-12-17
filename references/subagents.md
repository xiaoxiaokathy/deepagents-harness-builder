# Subagents

Subagents keep the main agent's context clean: the main agent calls the `task`
tool with `description` (the full instructions) and `subagent_type` (the
subagent's `name`); the subagent works in its own context, and only its final
answer comes back as a tool result. In tests, script it as
`call("task", description="...", subagent_type="researcher")`.

## Declarative `SubAgent` (most common)

```python
from deepagents import create_deep_agent

researcher = {
    "name": "researcher",
    "description": "Researches one narrowly scoped question on the web and returns a cited summary. "
                   "Give it exactly one question per call.",
    "system_prompt": "You research a single question. Return <=300 words with source URLs.",
    "tools": [web_search],                      # omit to inherit the main agent's tools
    "model": "anthropic:claude-haiku-4-5",      # optional override
}

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    tools=[web_search],
    subagents=[researcher],
    system_prompt="Break research into independent questions and delegate each to `researcher` in parallel.",
)
```

Fields: `name`, `description` (required — the main agent routes on it, so be
concrete), `system_prompt` (empty if omitted), `tools`, `model`, `middleware`,
`interrupt_on`, `skills`, `permissions`, `response_format`, `mode`.

- Default `mode="isolated"`: the subagent sees only the task description, so the
  main agent must put all needed context in it. Say so in your main prompt.
- `mode="fork"` (experimental): continues the parent's conversation; cannot
  define `skills`. Use only when the subagent truly needs full history.
- `response_format` makes the subagent return structured JSON to the parent.
- Subagents get the default middleware stack (filesystem, summarization, …)
  and share the parent's backend, so they can hand off work through files
  (e.g. write `/research/q1.md`, parent reads it).
- Parallel `task` calls run concurrently. If they write the same custom state
  field, give that field a reducer.
- `TodoListMiddleware` is not default — add it to the subagent's `middleware`
  if it should plan.

## The default `general-purpose` subagent

Added automatically (same tools as main agent) unless you pass one named
`general-purpose` or disable it via a harness profile:

```python
from deepagents import HarnessProfile, GeneralPurposeSubagentProfile, register_harness_profile

register_harness_profile(
    "anthropic:claude-sonnet-4-6",
    HarnessProfile(general_purpose_subagent=GeneralPurposeSubagentProfile(enabled=False)),
)
```

With it disabled and no other sync subagents, the `task` tool disappears.

## `CompiledSubAgent` (bring your own graph)

```python
from langchain.agents import create_agent
from deepagents import CompiledSubAgent

sql_graph = create_agent(model="openai:gpt-5.5", tools=[run_sql], response_format=SqlAnswer)

sql_agent = CompiledSubAgent(
    name="sql-analyst",
    description="Answers questions by querying the analytics warehouse.",
    runnable=sql_graph,
)
```

The runnable's state must have a `messages` key. The parent receives
`structured_response` (JSON) if set, else the last AI message text. It does not
inherit `interrupt_on`, `permissions` or `state_schema` — configure them inside.

## `AsyncSubAgent` (remote, background)

For long jobs on a separate LangGraph deployment:

```python
from deepagents import AsyncSubAgent

crawler = AsyncSubAgent(
    name="site-crawler",
    description="Crawls a whole website in the background. Takes minutes.",
    graph_id="crawler",
    url="https://crawler.example.com",   # omit to target the same deployment
)
```

The main agent gets `start_async_task`, `check_async_task`, `update_async_task`,
`cancel_async_task`, `list_async_tasks`. Auth comes from `LANGGRAPH_API_KEY` /
`LANGSMITH_API_KEY` or `headers`. Remote subagents do not inherit approvals.
See `examples/async-subagent-server` in the deepagents repo.
