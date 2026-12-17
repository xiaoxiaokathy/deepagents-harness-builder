# Learning loop: improve the harness from traces

Improve the harness, not the model. Traces, rubric results and user feedback
show where runs fail. An analysis agent finds the cause and edits the harness
files. A change is kept only if evals improve.

## Make the harness editable

Build the agent from files through one factory function:

```text
surfaces/
├── system_prompt.md
├── tool_descriptions.json     # {"tool_name": "description"}
├── rubric.md                  # graded by, never edited by, the learning loop
└── skills/<name>/SKILL.md
```

See [harness.py](../assets/loops/harness.py) for the factory.

## Diagnose the failure

| Failure | What the trace shows | File to edit |
| --- | --- | --- |
| Misleading system prompt | The agent confidently does the wrong task or follows the wrong policy | `system_prompt.md`, skills |
| Missing tool call | Answers from memory or stops early; never calls the tool that had the data | Tool description ("call X before answering Y"), prompt workflow |
| Incorrect tool arguments | Tool errors, wrong id formats, repeated retries | Tool description with the exact format and an example; corrective error text in the tool |

If the fix needs a new tool or code change, report it to a person instead.

## Run the hill-climbing loop

1. Run the current harness on a **train** set and a **holdout** set of eval
   cases. Score first-pass success (`RubricMiddleware(max_iterations=1)`), so
   retries can't hide a weak harness.
2. Give the analysis agent the failed train transcripts, plus failed or
   low-rated production traces if you have them. Never show it holdout cases.
3. It classifies the failures and makes one small, general edit on a copy of
   the files.
4. Rerun train and holdout with the edited copy.
5. Keep the edit only if the total passes go up and holdout passes don't go
   down. Otherwise discard it. Log the decision.
6. Repeat. Promote the best version through a reviewed pull request.

```bash
python hill_climb.py --iterations 3
python hill_climb.py --iterations 3 --langsmith-project my-harness   # add production failures
```

Runnable example: [hill_climb.py](../assets/loops/hill_climb.py). For a fuller
version, see `examples/better-harness` in the deepagents repo.

## Learn per user while running

For per-user preferences, use `memory=["/memories/AGENTS.md"]` with a
`StoreBackend` route (see [Memory](memory.md)). The agent saves what it learns
to that user's file. This changes nothing for other users and needs no eval gate.

## Guardrails

- The analysis agent edits a copy, never the live harness.
- It must not edit the rubric, the evals, permissions or approval settings.
  Leave those files out of what it can write.
- Refresh eval cases from new production failures so the harness doesn't
  overfit to an old set.
- Traces can contain user data. Apply the same privacy rules to the analysis
  agent as to production.
