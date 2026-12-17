# Local scripts and CLIs

Use the complete [agent.py](../assets/local-script/agent.py) as the starting
point for a terminal harness. It shows, in ~150 lines:

- `FilesystemBackend(root_dir, virtual_mode=True)` scoped to one folder
- deny rules for secrets, interrupt rule for all writes
- a custom tool that enforces its own path scope
- `SqliteSaver` so `--thread` resumes after quitting
- the stream → approval → `Command(resume=...)` loop with approve / edit / reject
- Ctrl-C cancellation that keeps checkpointed progress

Adapt by changing `SYSTEM_PROMPT`, the tools, and the permission rules. Keep
the approval loop intact.

## Need a shell?

Swap the backend for `LocalShellBackend(root_dir=root, virtual_mode=True, timeout=60)`
and add `interrupt_on={"execute": True}`. With a shell, deny rules and
`virtual_mode` no longer protect anything — approvals are the only guard.
Only do this for the developer's own machine.

## One-shot / batch mode

For a non-interactive script (cron, CI), use `invoke` with a fresh `thread_id`
per job, no `interrupt_on` on tools that are safe by construction, and an
auto-reject policy for anything else (see approvals.md "Unattended runs").
Print `result["messages"][-1].text` or write a report file and exit non-zero on
failure.

## Test without an API key

Copy [fakes.py](../assets/testing/fakes.py) into the tests folder (with
`pythonpath = tests` under `[pytest]` in `pytest.ini`, or a `conftest.py` beside it,
so `import fakes` works). It gives a scripted
model that works inside `create_deep_agent` (tools bound, streaming handled) and
helpers for tool calls, answers and rubric verdicts:

```python
from fakes import call, say, scripted, verdict

model = scripted(call("write_file", file_path="/hello.txt", content="hi"), say("Done."))
grader = scripted(verdict("needs_revision", {"cites sources": "no paths cited"}), verdict("satisfied"))
```

One scripted model serves every call made with it, in order: agent turns,
retries after feedback, and turns after a resume. Count the calls when you
script a test.

Test each risky tool this way: it pauses, nothing changes before approval,
approve applies it, reject doesn't.

```python
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import FilesystemBackend
from fakes import call, say, scripted

def test_write_needs_approval(tmp_path):
    agent = create_deep_agent(
        model=scripted(call("write_file", file_path="/hello.txt", content="hi"), say("Done.")),
        backend=FilesystemBackend(root_dir=tmp_path, virtual_mode=True),
        permissions=[FilesystemPermission(operations=["write"], paths=["/**"], mode="interrupt")],
        checkpointer=InMemorySaver(),
    )
    config = {"configurable": {"thread_id": "t"}}
    agent.invoke({"messages": [{"role": "user", "content": "write hello"}]}, config)
    pending = agent.get_state(config).interrupts
    assert pending and not (tmp_path / "hello.txt").exists()

    agent.invoke(Command(resume={pending[0].id: {"decisions": [{"type": "approve"}]}}), config)
    assert (tmp_path / "hello.txt").read_text() == "hi"
```
