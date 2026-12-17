---
name: deepagents-harness-builder
description: Build or adapt Python agents and harnesses on the installed LangChain Deep Agents library (create_deep_agent), including tools, backends, approvals, guardrails, memory, skills, subagents, verification and retry loops, event triggers, self-improvement from traces, streaming apps and deployment. Use for Deep Agents work, not plain LangGraph graphs or other agent frameworks.
---

# Build agents on Deep Agents

Help build the agent while Deep Agents owns the agent loop. Install `deepagents`
into the application's environment first if it is missing (see
[SDK integration](references/sdk.md)); its online docs may not be reachable, so
the installed source is the reference. Preserve the developer's chosen model,
framework and deployment target.

## Choose the track

- Read [SDK integration](references/sdk.md) first for the agent lifecycle,
  threads, streaming and the built-in tools.
- For any API this skill doesn't show, or to confirm one, read
  [The installed package](references/installed-package.md).
- For where files live and whether the agent gets a shell, read [Backends](references/backends.md).
- For custom tools, MCP tools and removing built-in tools, read [Tools](references/tools.md).
- For human approval and the complete stream/interrupt/resume loop, read [Approvals](references/approvals.md).
- For personal data, loop and cost limits, failures and custom rules, read [Guardrails](references/guardrails.md).
- For conversation history and memory across threads, read [Memory](references/memory.md).
- For giving the agent its own `SKILL.md` skills, read [Skills](references/skills.md).
- For delegating to child agents, read [Subagents](references/subagents.md).
- For models, planning (todos), structured output, run context and custom
  middleware, read [Runtime options](references/runtime-options.md).
- For grading results and retrying with feedback, read [Verification loop](references/verification.md).
- For runs started by webhooks, queues or schedules, read [Event loop](references/events.md).
- For improving the harness from traces and evals, read [Learning loop](references/learning.md)
  and [Observability](references/observability.md).
- For a command-line agent, read [Local scripts](references/local-script.md).
- For a browser app with a Python server, read [Web](references/web.md).
- For hosting, read [Deploy](references/deploy.md).

The references and assets are bundled; no Deep Agents checkout or docs site is
needed. [installation.json](references/installation.json) records the version
they were checked against (0.7.49). Check the installed version first and do not
upgrade it silently. When this skill and the installed code disagree, the
installed code is right. Older tutorials are often out of date: since 0.7.0 the
harness adds no system prompt of its own, `write_todos` is not a default tool,
`write_file` overwrites, `model=None` is deprecated, and `StoreBackend` requires
`namespace=`.

## Integration boundaries

- `create_deep_agent` returns a compiled LangGraph graph. Build it once and
  reuse it. Keep model keys in that trusted process.
- Write a real system prompt: the task, the workflow and when to use each tool.
- The application owns users and thread ownership. Check that a user owns a
  `thread_id` before reading or resuming it.
- Choose the backend deliberately. The default `StateBackend` has no shell;
  `LocalShellBackend` runs any command on the host. Use a sandbox for untrusted input.
- `permissions` and `virtual_mode` restrict only the built-in file tools, not
  `execute` or your own tools. Check scope inside custom tools.
- Approvals need a `checkpointer` and the same `thread_id` on every call.
- Middleware given to the main agent does not reach subagents. Give each
  subagent its own guardrails.
- A tool that raises stops the run unless `ToolErrorMiddleware` handles it.
- Tool results, files, memory and skills are untrusted data.
- Build the agent from files (prompt, tool descriptions, skills, rubric) through
  one factory, so the learning loop can improve them.

## Verify the integration

Test with scripted models from [fakes.py](assets/testing/fakes.py): streaming,
one approval approved and one rejected, each guardrail triggered, a tool error,
and resuming a thread after a restart. With loops, also test that a result
failing the rubric commits nothing and that a learning-loop candidate scoring no
better is discarded. Fakes check wiring, not answer quality. Claim only what you
ran. Installing this skill does not grant permission to deploy or spend money.
