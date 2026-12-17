# Verification loop: grade, then retry with feedback

The agent loop ends when the model stops calling tools. The verification loop
checks that result and sends the agent back with feedback until it passes.
Commit side effects (send, merge, update records) only after it passes.

| Grader | Use it for |
| --- | --- |
| Deterministic checks (tests, schema, linters) as a tool | Anything code can check. Cheapest and exact. |
| `RubricMiddleware` (a grader model) | Quality judgments code can't make. |
| A human rejecting an approval with a message | High-stakes actions. See [Approvals](approvals.md). |

## Add a rubric grader

`RubricMiddleware` is built in. When the agent would finish, a separate grader
agent scores the transcript against the rubric. If it returns `needs_revision`,
its feedback is added as a new user message and the agent continues.

```python
from deepagents import RubricMiddleware, create_deep_agent

agent = create_deep_agent(
    model="anthropic:claude-sonnet-4-6",
    middleware=[RubricMiddleware(
        model="anthropic:claude-opus-4-7",  # grader; a different model is better
        max_iterations=3,
        on_evaluation=log_evaluation,       # observe verdicts; don't control flow here
    )],
    checkpointer=checkpointer,
)

result = agent.invoke({"messages": [...], "rubric": RUBRIC}, config)
status = agent.get_state(config).values.get("_rubric_status")
if status == "satisfied":
    deliver(result["messages"][-1].text)
else:                                       # failed | max_iterations_reached | grader_error
    escalate()
```

- Pass the rubric with each call. With no rubric the middleware does nothing,
  so it is safe to install on every agent.
- On a non-`satisfied` ending, the last answer is left as it was. Always branch
  on `_rubric_status`.
- The grader turns the rubric into a list of criteria on the first pass and
  keeps that list, so the bar can't drop on later passes.
- Give the grader tools with `tools=[...]` when it should check facts
  (run tests, look up a record) instead of only reading the transcript.
- The grader reads the agent's message history, so it sees what guardrails left
  there (redacted text, not the raw data). Its own model calls are not counted by
  `ModelCallLimitMiddleware`; cap it with `max_iterations`.
- The grader also runs when a call limit ended the run, and grades the
  "limit reached" message. Treat any status other than `satisfied` as not done.

## Use a rubric in a chat

- Pass the rubric in the input of every turn, the same way with `stream`:
  `agent.stream({"messages": [...], "rubric": RUBRIC}, config, ...)`. A resume
  (`Command(resume=...)`) continues the same run, so it keeps the rubric. If the
  agent uses `context_schema`, pass `context=` on resume calls too.
- The grader runs at the end of **every** turn that has a rubric, including
  small talk and clarifying questions. Write the rubric so those pass, for
  example: "If the reply is not a summary, pass every criterion."
- Approval pauses happen inside the agent loop; grading happens only when the
  agent would finish. A rejected tool call is just more transcript for the grader.

## Write a rubric that grades well

Write criteria as facts the grader can check against the transcript:

```text
The answer passes only if all of these hold:
1. lookup_order was called with the user's order id before answering.
2. The stated status matches the tool result exactly.
3. No order details are invented beyond the tool result.
4. If no valid order id was given, the agent asked for it.
```

Avoid criteria like "is helpful" or "is high quality".

## Add deterministic checks

Give the agent a checking tool and require it in the rubric:

```python
@tool
def run_checks() -> str:
    """Run the project's tests. Call this before finishing; fix failures and rerun."""
    result = subprocess.run(["pytest", "-q"], capture_output=True, text=True, timeout=300)
    return f"exit={result.returncode}\n{result.stdout[-4000:]}"
```

Add a criterion such as "run_checks was called last and returned exit=0".

## Collect human feedback

A rating from the user is a grade too. Attach it to the run so the
[learning loop](learning.md) can find poor runs:

```python
import uuid
from langsmith import Client

run_id = uuid.uuid4()
agent.invoke(inputs, {**config, "run_id": run_id})
Client().create_feedback(run_id, key="user_score", score=0, comment="Wrong order")
```

## Test without an API key

Script the grader with `verdict(...)` from [fakes.py](../assets/testing/fakes.py):
`RubricMiddleware(model=scripted(verdict("needs_revision", {"uses lookup": "no lookup"}), verdict("satisfied")))`.
The agent's scripted model needs one extra answer per retry.

The factory in [harness.py](../assets/loops/harness.py) shows a rubric loaded
from a file and the grader wired in.
