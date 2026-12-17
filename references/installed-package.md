# Look it up in the installed package

`pip install deepagents` installs the full Python source with detailed
docstrings, plus LangChain and LangGraph. The online docs, the GitHub
`examples/` folder and the changelog are not installed; the source is. When
this skill and the installed code disagree, the installed code is right.

## Find the version and the source

```bash
python -c "import deepagents; print(deepagents.__version__, deepagents.__file__)"
DA=$(python -c "import deepagents, os; print(os.path.dirname(deepagents.__file__))")
LCM=$(python -c "import langchain.agents.middleware as m, os; print(os.path.dirname(m.__file__))")
```

Use the application's own interpreter (its virtualenv), not a system Python;
it may be called `python3`. Write long `pydoc` output to a file and read that,
rather than piping into `head` (which prints a BrokenPipeError).

## Read an API

```bash
python -c "import deepagents; print(deepagents.__all__)"                    # public names
python -c "import inspect, deepagents as d; print(inspect.signature(d.create_deep_agent))"
python -m pydoc deepagents.create_deep_agent > /tmp/cda.txt                   # full docstring; then read the file
python -m pydoc deepagents.RubricMiddleware
grep -n "^class \|^def \|^    def __init__" $DA/middleware/rubric.py         # outline a module
python -m pydoc langchain.agents.middleware.PIIMiddleware
```

Read the docstrings before the code: `create_deep_agent`, the backends,
`SubAgent`, `FilesystemPermission`, `RubricMiddleware` and the LangChain
middlewares each document their arguments and behavior in detail.

## Where things live

| Topic | Module (under `$DA` unless noted) |
| --- | --- |
| `create_deep_agent`, default middleware order, subagent assembly | `graph.py` |
| Backends: state, filesystem, shell, store, composite, sandbox | `backends/state.py`, `filesystem.py`, `local_shell.py`, `store.py`, `composite.py`, `sandbox.py`, `langsmith.py` |
| Seeding files (`create_file_data`) | `backends/utils.py` |
| File tools, `FilesystemPermission`, large-result eviction | `middleware/filesystem.py`, `middleware/permissions.py` |
| `task` tool (args `description`, `subagent_type`), `SubAgent`, `CompiledSubAgent` | `middleware/subagents.py` |
| `AsyncSubAgent` (remote) | `middleware/async_subagents.py` |
| Skills / `AGENTS.md` memory | `middleware/skills.py`, `middleware/memory.py` |
| Rubric grader (verification loop) | `middleware/rubric.py` |
| Summarization | `middleware/summarization.py` |
| Harness profiles | `profiles/harness/harness_profiles.py` |
| Approvals (`interrupt_on`, decision types) | `$LCM/human_in_the_loop.py` |
| PII, call limits, retries, fallbacks, tool errors | `$LCM/pii.py`, `model_call_limit.py`, `tool_call_limit.py`, `model_retry.py`, `tool_retry.py`, `model_fallback.py`, `tool_error.py` |
| Hook decorators (`before_model`, `wrap_tool_call`, ...) | `$LCM/types.py` |
| `Command`, interrupts | `langgraph.types` |
| Checkpointers / stores | `langgraph.checkpoint.memory`, `langgraph.checkpoint.sqlite`, `langgraph.store.memory` |

## Check behavior, don't guess

When the docstring leaves a question open, answer it with a 10-line script and
a scripted model from [fakes.py](../assets/testing/fakes.py) rather than by
assumption. Examples of questions that were settled this way: whether the
default backend offers `execute` (it doesn't), whether subagents inherit
middleware (they don't), what the approval payload looks like, and whether a
tool exception stops the run (it does).

```python
from fakes import scripted, call, say
from deepagents import create_deep_agent

agent = create_deep_agent(model=scripted(call("ls", path="/"), say("done")))
out = agent.invoke({"messages": [{"role": "user", "content": "go"}]})
print([(m.type, m.text[:80]) for m in out["messages"]])
```
