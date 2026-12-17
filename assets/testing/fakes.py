"""Scripted fake models for testing a Deep Agents harness without an API key.

Copy this file into the application's tests. Each fake returns the messages you
script, in order, across every call (agent turns, retries, resumes).

    from fakes import scripted, call, say, verdict

    agent_model = scripted(call("lookup_order", order_id="ORD-1"), say("ORD-1 shipped."))
    grader_model = scripted(verdict("satisfied"))           # for RubricMiddleware(model=grader_model)
    analyzer_model = scripted(call("Proposal", ...))        # any response_format schema works the same way

Check what a model was sent with `model.seen_text()` (e.g. that PII was redacted).
Fakes prove wiring (tools, permissions, approvals, resume, retries); they say
nothing about answer quality.
"""

from __future__ import annotations

import itertools

from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

_ids = itertools.count()


class ScriptedModel(GenericFakeChatModel):
    """GenericFakeChatModel that works inside create_deep_agent.

    - bind_tools is a no-op (the base fake raises).
    - Streaming is disabled: the base fake streams nothing for a tool-call-only
      message. Streaming callers then receive whole AIMessages, so filter
      stream output with isinstance(token, AIMessage), not AIMessageChunk.
    """

    disable_streaming: bool = True
    sent: list = []  # every message list the model received, for asserting what it saw

    def bind_tools(self, tools, *, tool_choice=None, **kwargs):  # noqa: ARG002
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        self.sent.append(list(messages))
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)

    def seen_text(self) -> str:
        """All text the model was sent, e.g. `assert "alice@x.com" not in model.seen_text()`."""
        return "\n".join(m.text for msgs in self.sent for m in msgs)


def scripted(*messages: AIMessage) -> ScriptedModel:
    return ScriptedModel(messages=iter(messages), sent=[])


def say(text: str) -> AIMessage:
    """A final answer (no tool calls)."""
    return AIMessage(content=text)


def call(name: str, **args) -> AIMessage:
    """A single tool call. Also used for structured output: name = the schema's class name."""
    return AIMessage(content="", tool_calls=[{"id": f"call_{next(_ids)}", "name": name, "args": args}])


def verdict(result: str, criteria: dict[str, str | None] | None = None, explanation: str = "") -> AIMessage:
    """A RubricMiddleware grader verdict.

    result: "satisfied" | "needs_revision" | "failed".
    criteria: {criterion name: None if it passed, else the gap text}.
    "satisfied" requires every criterion to pass; "needs_revision" requires at least one failure.
    """
    criteria = criteria or {"all criteria": None if result == "satisfied" else "not met"}
    rows = [{"name": n, "passed": True} if gap is None else {"name": n, "passed": False, "gap": gap}
            for n, gap in criteria.items()]
    gaps = "; ".join(g for g in criteria.values() if g)
    return call("GraderResponse", result=result, explanation=explanation or gaps or "All criteria pass.", criteria=rows)
