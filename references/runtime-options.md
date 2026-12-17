# Runtime options

## Models

```python
agent = create_deep_agent(model="anthropic:claude-sonnet-4-6")      # string form
agent = create_deep_agent(model="openai:gpt-5.5")                     # uses Responses API by default
agent = create_deep_agent(model="ollama:qwen3:8b")                    # local models via init_chat_model

from langchain.chat_models import init_chat_model
model = init_chat_model("anthropic:claude-sonnet-4-6", max_tokens=8192, timeout=120, max_retries=3)
agent = create_deep_agent(model=model)
```

- Always pass a model. `model=None` (default Claude Sonnet) is deprecated and
  will be removed in 1.0.
- Use the provider and model the developer already chose; install the matching
  `langchain-<provider>` package. Credentials come from the provider's env var
  (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, …) in the trusted process.
- OpenAI data retention: the Responses API stores data unless you pass
  `init_chat_model("openai:...", use_responses_api=True, store=False, include=["reasoning.encrypted_content"])`.
  Chat Completions: `use_responses_api=False`.
- Fallbacks and retries across providers: `ModelFallbackMiddleware` and
  `ModelRetryMiddleware` (see [Guardrails](guardrails.md)).

## System prompt assembly

Final prompt = your `system_prompt` → profile `base_system_prompt` → profile
`system_prompt_suffix`, then the skills list and `<agent_memory>` if configured.
The filesystem and subagent middlewares add no prose (since 0.7.0); the model
learns those tools only from their schemas. So your prompt must carry the task,
the workflow, and when to read files, delegate with `task`, or ask for approval.
Built-in harness profiles add `base_system_prompt` text for some models. Pass a `SystemMessage` with `cache_control`
blocks for explicit Anthropic cache breakpoints (Anthropic prompt caching is
also applied automatically).

## Harness profiles (beta)

`register_harness_profile(key, HarnessProfile(...))` customizes the harness per
provider (`"openai"`) or model (`"openai:gpt-5.5"`): `excluded_tools`,
`excluded_middleware`, `extra_middleware`, `tool_description_overrides`,
`base_system_prompt`, `system_prompt_suffix`, `general_purpose_subagent`.
Registration is process-global and must happen before `create_deep_agent`.
Built-in profiles already tune several models — don't fight them without reason.

## Planning (todos)

Removed from the default stack in 0.7.0 (July 2026). To restore:

```python
from langchain.agents.middleware import TodoListMiddleware
agent = create_deep_agent(model=..., middleware=[TodoListMiddleware()])
```

Add it to each `SubAgent`'s `middleware` too if they should plan. Useful for
long multi-step tasks and for showing progress in a UI (read `state["todos"]`).

## Structured output

```python
from pydantic import BaseModel

class Triage(BaseModel):
    severity: str
    summary: str
    next_steps: list[str]

agent = create_deep_agent(model=..., response_format=Triage)
result = agent.invoke({"messages": [...]}, config)
triage = result["structured_response"]
```

## Run context vs state

- `context_schema` (dataclass/TypedDict) + `invoke(..., context=Ctx(...))`:
  immutable per-run, trusted data (user id, tenant, feature flags). Readable in
  tools (`ToolRuntime.context`) and backend namespace factories.
- Custom state: prefer a middleware with its own `state_schema`; if you must use
  `create_deep_agent(state_schema=...)`, subclass `deepagents.DeepAgentState`.

## Custom middleware

Any LangChain `AgentMiddleware` works (`before_model`, `after_model`,
`wrap_model_call`, `wrap_tool_call`). Typical uses: audit logging of tool calls,
per-user rate limits, dynamic model routing. For safety rules, see
[Guardrails](guardrails.md). Remember it runs
before skills/memory/HITL in the stack (see sdk.md).

## Limits

- `recursion_limit` defaults to 9999 steps; pass a smaller value in `config` for
  cost control in production.
- `FilesystemMiddleware(max_execute_timeout=..., tool_token_limit_before_evict=...)`
  for shell timeouts and large-result offloading thresholds.
