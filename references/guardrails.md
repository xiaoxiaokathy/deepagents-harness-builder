# Guardrails

Deep Agents handles access guardrails itself. Content, cost and failure
guardrails come from LangChain middleware, which is installed with `deepagents`
and goes straight into `create_deep_agent(middleware=[...])`.

| Risk | Guardrail | Where |
| --- | --- | --- |
| Reading or writing files it shouldn't | `permissions` (deny / interrupt) | [Approvals](approvals.md) |
| Risky actions (send, pay, delete, shell) | `interrupt_on` (human approval) | [Approvals](approvals.md) |
| Running commands on your machine | Backend choice; sandbox for untrusted input | [Backends](backends.md) |
| Custom tools reaching too far | Scope checks inside the tool | [Tools](tools.md) |
| Personal data reaching the model or the user | `PIIMiddleware` | below |
| Runaway loops and cost | `ModelCallLimitMiddleware`, `ToolCallLimitMiddleware` | below |
| A tool exception stopping the run | `ToolErrorMiddleware`, `ToolRetryMiddleware` | below |
| Provider outages and rate limits | `ModelRetryMiddleware`, `ModelFallbackMiddleware` | below |
| Off-topic or forbidden requests and outputs | A custom guardrail middleware | below |

```python
from langchain.agents.middleware import (
    ModelCallLimitMiddleware, ModelFallbackMiddleware, ModelRetryMiddleware,
    PIIMiddleware, ToolCallLimitMiddleware, ToolErrorMiddleware, ToolRetryMiddleware,
)
```

## Subagents do not inherit your middleware

Middleware passed to the main agent does **not** reach subagents, including
the automatic `general-purpose` one (only `mode="fork"` subagents inherit it).
A subagent that reads files or calls tools without your PII filter or limits
is a hole. Give each subagent its own list, and replace the default
general-purpose subagent with your own spec so you control its stack:

```python
guards = lambda: [PIIMiddleware("email", strategy="redact", apply_to_tool_results=True),
                  ToolCallLimitMiddleware(run_limit=20, exit_behavior="end")]

agent = create_deep_agent(
    model=MODEL,
    middleware=guards(),
    subagents=[
        {"name": "general-purpose", "description": "General helper for multi-step subtasks.",
         "system_prompt": "Complete the delegated task and report back briefly.",
         "middleware": guards()},
        {"name": "researcher", "description": "...", "system_prompt": "...",
         "tools": [search], "middleware": guards()},
    ],
)
```

Create a fresh middleware instance per agent (a factory as above). Limits count
separately per agent: with `run_limit=15` on the main agent and on a subagent,
one request can make up to 15 main calls plus 15 for each delegation. The rubric
grader's calls count toward neither.

## Personal data: `PIIMiddleware`

```python
PIIMiddleware("email", strategy="redact")                          # user input only (default)
PIIMiddleware("credit_card", strategy="block", apply_to_tool_results=True)
PIIMiddleware("api_key", detector=r"sk-[A-Za-z0-9]{20,}", strategy="redact",
              apply_to_input=True, apply_to_tool_results=True, apply_to_output=True)
```

- Built-in types: `email`, `credit_card`, `ip`, `mac_address`, `url`. Any other
  name needs a `detector` (a regex string, or a function returning matches).
- Strategies: `redact` (`[REDACTED_EMAIL]`), `mask` (partial), `hash`, `block`
  (stops with an error).
- **Defaults check user input only.** Tool results (files, web pages, database
  rows) are where most personal data enters an agent, so set
  `apply_to_tool_results=True`. Set `apply_to_output=True` to filter what the
  model says.
- One middleware per type; stack several.
- Redaction is pattern-based. It reduces exposure; it is not a privacy guarantee.

## Loop and cost limits

```python
ModelCallLimitMiddleware(run_limit=30, exit_behavior="end")        # per invoke
ModelCallLimitMiddleware(thread_limit=200, exit_behavior="end")    # whole conversation; needs a checkpointer
ToolCallLimitMiddleware(run_limit=50, exit_behavior="end")         # all tools
ToolCallLimitMiddleware(tool_name="web_search", run_limit=5)       # one tool
```

- `exit_behavior="end"` stops the run cleanly and adds a message explaining
  why. `"error"` raises. For tool limits the default `"continue"` blocks only the
  calls over the limit and lets the model keep going.
- A blocked call still appears in the transcript as an error tool message, so
  with `run_limit=3` you will see four tool messages.
- `recursion_limit` (default 9,999 steps) is a backstop, not a budget. Set these
  limits instead.

## Tool failures

By default, an exception raised inside a tool **stops the whole run**. Return
error text from tools for expected failures (see [Tools](tools.md)), and add
`ToolErrorMiddleware` for the rest:

```python
def on_error(exc, request):
    if isinstance(exc, (TimeoutError, ConnectionError)):
        return f"{request.tool_call['name']} is temporarily unavailable; try another approach."
    return None   # anything else still stops the run

middleware = [ToolErrorMiddleware(on_error), ToolRetryMiddleware(max_retries=2, on_failure="error")]
```

- Return text the model can act on; don't pass raw exception messages, which can
  leak internal details.
- Put `ToolRetryMiddleware` **after** `ToolErrorMiddleware` in the list (inner)
  with `on_failure="error"`, so a call is retried first and only then turned
  into an error message.
- Bad arguments never reach `on_error`: they come back to the model as a
  validation error automatically.

## Model failures

```python
ModelRetryMiddleware(max_retries=3)                                  # retries with backoff
ModelFallbackMiddleware("anthropic:claude-haiku-4-5", "deepseek:deepseek-flash")   # tried in order
```

The fallback models must be able to call the same tools.

## Custom guardrails

Write a hook when the rule is specific to the product. Block a request before
the model runs:

```python
from langchain.agents.middleware import before_model
from langchain_core.messages import AIMessage

@before_model(can_jump_to=["end"])
def no_trading_advice(state, runtime):
    last = state["messages"][-1]
    if last.type == "human" and "should i buy" in last.text.lower():
        return {"messages": [AIMessage("I can't give personal investment advice.")], "jump_to": "end"}
    return None
```

Check tool arguments before a tool runs:

```python
from langchain.agents.middleware import wrap_tool_call
from langchain_core.messages import ToolMessage

@wrap_tool_call
def internal_recipients_only(request, handler):
    call = request.tool_call
    if call["name"] == "send_email" and not call["args"]["to"].endswith("@acme.com"):
        return ToolMessage("Blocked: external recipients are not allowed.",
                           tool_call_id=call["id"], name=call["name"], status="error")
    return handler(request)
```

- `before_model` / `after_model` see the whole state; `wrap_tool_call` sees each
  call and decides whether to run it; `wrap_model_call` wraps each model request.
Require approval for the final answer (approvals in [Approvals](approvals.md)
cover tool calls only). Pause in an `after_model` hook with `interrupt`; the
checkpointer keeps the run until someone resumes it:

```python
from langchain.agents.middleware import after_model
from langchain_core.messages import HumanMessage
from langgraph.types import interrupt

@after_model(can_jump_to=["model"])
def supervisor_approves_refunds(state, runtime):
    last = state["messages"][-1]
    if last.type != "ai" or last.tool_calls or "refund" not in last.text.lower():
        return None
    decision = interrupt({"kind": "refund_review", "draft": last.text})
    if decision.get("type") == "approve":
        return None
    return {"messages": [HumanMessage("Supervisor rejected this draft: " + decision.get("message", "rewrite it."))],
            "jump_to": "model"}

# resume: agent.invoke(Command(resume={"type": "approve"}), config)
#     or: agent.invoke(Command(resume={"type": "reject", "message": "No refund promises."}), config)
```

The pending value is whatever you passed to `interrupt`, not the tool-approval
payload, so a UI must handle both shapes.

- Keep checks deterministic and cheap. For judgment calls on finished answers,
  use the rubric grader ([Verification loop](verification.md)).
- Your middleware runs before Deep Agents' skills, memory and approval
  middleware (see [SDK integration](sdk.md)).

## Test the guardrails

Each guardrail needs a test that triggers it, using scripted models from
[fakes.py](../assets/testing/fakes.py): an email in the input and in a file the
agent reads, a model that loops forever, a tool that raises, a forbidden request,
an external recipient. Also test that a subagent hits the same guardrails.
