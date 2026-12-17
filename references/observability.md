# Observability

Deep Agents graphs trace to LangSmith automatically when these are set in the
process environment:

```bash
export LANGSMITH_TRACING=true
export LANGSMITH_API_KEY=...
export LANGSMITH_PROJECT=my-harness      # optional; groups traces
```

Every run records model calls, tool calls, subagent runs and middleware, tagged
with `ls_integration=deepagents` and the SDK version. Add your own metadata per
call so traces can be filtered by user or release:

```python
config = {
    "configurable": {"thread_id": thread_id},
    "metadata": {"user_id": user_id, "app_version": "1.4.0"},
    "tags": ["prod"],
    "run_name": "support-turn",
}
```

Privacy: traces contain prompts, file contents and tool results. Don't enable
tracing on data you're not allowed to send to LangSmith; `MemoryMiddleware`
omits its hook inputs from traces by default, other content is not redacted.
Self-hosted LangSmith or disabling tracing (`LANGSMITH_TRACING=false`) are the
alternatives. For other backends (Langfuse, OpenTelemetry), attach their
LangChain callback handler via `config["callbacks"]`.

## Evaluation evidence

- Save a small dataset of real tasks plus expected outcomes in LangSmith and run
  experiments against the graph for each prompt/tool change.
- `RubricMiddleware` (exported from `deepagents`) can grade or gate outputs
  against a rubric inside the run — see `examples/rubric_middleware` in the repo.
- Report only what you measured; a passing fake-model test proves wiring, not
  quality.
