# Skills for the agent

Deep Agents implements the Agent Skills pattern with progressive disclosure:
only each skill's `name` + `description` sit in the system prompt; the agent
`read_file`s the full `SKILL.md` when a task matches.

```
skills/
└── refund-policy/
    ├── SKILL.md          # required: YAML frontmatter + instructions
    ├── references/       # optional, read on demand
    └── check_refund.py   # optional; runnable only if the backend has `execute`
```

```markdown
---
name: refund-policy
description: Decide refund eligibility for Acme orders and draft the customer reply. Use for any refund, return or chargeback question.
---

# Refund policy
1. Look up the order with `get_order`.
...
```

Frontmatter: `name` (lowercase, digits, hyphens, ≤64 chars), `description`
(≤1024 chars — this is the trigger, make it specific). Optional: `license`,
`compatibility`, `metadata`, `allowed-tools`. Keep `SKILL.md` under ~500 lines;
move detail into referenced files.

## Wiring skills to the agent

`skills=[...]` lists **backend paths**, not host paths. Later sources override
earlier ones on name clash (base → user → project layering).

Skills on disk, everything else in state (recommended for apps):

```python
from deepagents.backends import CompositeBackend, FilesystemBackend, StateBackend

backend = CompositeBackend(
    default=StateBackend(),
    routes={"/skills/": FilesystemBackend(root_dir="./skills", virtual_mode=True)},
)
agent = create_deep_agent(model=..., backend=backend, skills=["/skills/"], checkpointer=...)
```

Read-only skills: add
`FilesystemPermission(operations=["write"], paths=["/skills/**"], mode="deny")`
so the agent cannot rewrite its own instructions.

Whole agent on `FilesystemBackend(root_dir=project)`: use
`skills=["/skills/"]` meaning `<project>/skills/`.

Pure `StateBackend`: seed skill files on the first call of each thread:

```python
from deepagents.backends.utils import create_file_data

files = {
    f"/skills/{p.parent.name}/{p.name}": create_file_data(p.read_text())
    for p in Path("skills").glob("*/SKILL.md")
}
agent.invoke({"messages": [...], "files": files}, config)
```

Subagents get their own `skills=` on the `SubAgent` spec (not allowed with
`mode="fork"`).

## Notes

- Skill and memory content is placed in the prompt as data; still, only load
  skills you wrote or reviewed — a skill is effectively a prompt injection you
  chose.
- Scripts inside skills only run if the backend supports `execute`. Prefer
  turning frequently used scripts into real tools.
