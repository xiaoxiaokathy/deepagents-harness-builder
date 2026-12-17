# Event loop: runs started by triggers

Webhooks, queue messages, new tickets, emails and schedules start runs. What a
run commits (a reply, a record update) can produce new events.

## Handle one event

```python
def handle_event(event):
    if already_handled(event.id):                  # deliveries are often retried
        return
    config = {
        "configurable": {"thread_id": event.entity},   # e.g. "ticket:123"
        "run_id": uuid.uuid5(NAMESPACE, event.id),     # stable id per event
        "metadata": {"event_id": event.id},
    }
    result = agent.invoke({"messages": [{"role": "user", "content": event.text}],
                           "rubric": RUBRIC}, config)
    if agent.get_state(config).values.get("_rubric_status") == "satisfied":
        new_events = commit(event, result)         # only verified work changes anything
    else:
        escalate(event, result)
    mark_handled(event.id)
```

## Choose the thread

| Thread id | Use it when |
| --- | --- |
| The entity (`ticket:123`, `repo:pr-45`) | Later events continue the same work and need its history. |
| A new id per event | Events are independent. Avoids an ever-growing context. |
| A new id per iteration, with files as memory | Long tasks that repeat until done (the "Ralph" pattern). |

The Ralph pattern runs the same task prompt in a loop, each time on a fresh
thread, and keeps progress in files or git. See `examples/ralph_mode` in the
deepagents repo.

## Rules

- Make handling idempotent: record handled event ids and derive `run_id` from
  the event id, so a retried delivery doesn't act twice.
- Nobody is there to approve. Either make risky tools safe by construction or
  reject them automatically (see "Unattended runs" in [Approvals](approvals.md)).
  To have a person review later, park the run at its interrupt; the
  checkpointer keeps it until someone resumes.
- Pass the rubric with every event and commit only on `satisfied`. See
  [Verification loop](verification.md).
- Put the event id and entity in `metadata` so traces can be traced back to
  the event.

## Where events come from

- Your own service: a webhook route (see [Web](web.md)) or a queue worker that
  calls `handle_event`.
- LangGraph Agent Server: crons for schedules, background runs with a
  `webhook=` callback for event processing. See [Deploy](deploy.md).
