"""Learning / hill-climbing loop: traces -> analysis agent -> harness edit -> eval gate.

python hill_climb.py --iterations 3

Inputs
  surfaces/            live harness surfaces (never edited by this script)
  evals/train.jsonl    {"input": "..."} per line; failures here are shown to the analyzer
  evals/holdout.jsonl  same shape; never shown to the analyzer
Outputs
  runs/<ts>/iter_N/candidate/   each proposed surface set
  runs/<ts>/best/               best surfaces found (promote via PR/review)
  runs/<ts>/log.jsonl           every keep/discard decision

Score = first-pass rubric success (grader max_iterations=1), so retries can't
mask a weak harness. Optional: --langsmith-project pulls recent failed /
low-feedback production traces in as extra analyzer evidence.
"""

from __future__ import annotations

import argparse
import json
import shutil
import time
import uuid
from pathlib import Path

from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field

from deepagents import FilesystemPermission, create_deep_agent
from deepagents.backends import FilesystemBackend

from harness import build_agent

HERE = Path(__file__).parent
ANALYZER_MODEL = "anthropic:claude-opus-4-7"
EDITABLE = ["system_prompt.md", "tool_descriptions.json", "skills"]   # never rubric.md / evals
MAX_CHARS = 1500


# --- evaluation ---------------------------------------------------------------


def transcript(messages) -> str:
    lines = []
    for m in messages:
        role = m.type
        text = (m.text or "")[:MAX_CHARS]
        for tc in getattr(m, "tool_calls", None) or []:
            lines.append(f"[{role} -> tool {tc['name']}] args={json.dumps(tc['args'])[:MAX_CHARS]}")
        if text:
            lines.append(f"[{role}{':' + m.name if role == 'tool' and m.name else ''}] {text}")
    return "\n".join(lines)


def evaluate(surfaces: Path, cases: list[dict]) -> dict:
    agent, rubric = build_agent(surfaces, checkpointer=InMemorySaver(), max_iterations=1)
    results = []
    for case in cases:
        config = {"configurable": {"thread_id": str(uuid.uuid4())}}
        try:
            out = agent.invoke({"messages": [{"role": "user", "content": case["input"]}], "rubric": rubric}, config)
            state = agent.get_state(config).values
            status = state.get("_rubric_status")
            results.append({"input": case["input"], "status": status, "transcript": transcript(out["messages"])})
        except Exception as e:  # noqa: BLE001  a crash is a failure, not a stop
            results.append({"input": case["input"], "status": "error", "transcript": f"EXCEPTION: {e!r}"})
    passed = sum(r["status"] == "satisfied" for r in results)
    return {"passed": passed, "total": len(results), "results": results}


# --- evidence from production traces (optional) ---------------------------------


def langsmith_failures(project: str, limit: int = 20) -> list[str]:
    """Recent root runs that errored or got a low user_score. Adapt the filter to your keys."""
    from langsmith import Client

    client = Client()
    texts = []
    for run in client.list_runs(project_name=project, is_root=True, limit=200):
        fb = list(client.list_feedback(run_ids=[run.id]))
        bad = run.error or any(f.key == "user_score" and (f.score or 0) < 0.5 for f in fb)
        if bad:
            comments = "; ".join(f.comment for f in fb if f.comment)
            texts.append(
                f"run {run.id}\ninputs: {json.dumps(run.inputs, default=str)[:MAX_CHARS]}\n"
                f"outputs: {json.dumps(run.outputs, default=str)[:MAX_CHARS]}\nerror: {run.error}\nfeedback: {comments}"
            )
        if len(texts) >= limit:
            break
    return texts


# --- analysis agent -----------------------------------------------------------------


class Proposal(BaseModel):
    failure_modes: list[str] = Field(description="Per failure: misleading_system_prompt | missing_tool_call | incorrect_tool_arguments | missing_tool | other, with one-line evidence")
    edit_summary: str = Field(description="The single targeted edit made and why it should fix the dominant failure mode")
    needs_code_change: str | None = Field(default=None, description="Fix that needs new code/tools (for a human), if any")


ANALYZER_PROMPT = """You improve an agent harness by editing its surface files.

Files in /: system_prompt.md, tool_descriptions.json (tool name -> description
override), skills/<name>/SKILL.md. Evidence is in /_evidence/failures.md
(read-only): transcripts of failed runs with tool calls and arguments, plus the
rubric they were graded against.

Steps:
1. Read the evidence and classify each failure: misleading_system_prompt,
   missing_tool_call, incorrect_tool_arguments, missing_tool, or other.
2. Pick the most common fixable mode and make ONE small, general edit:
   - misleading prompt -> fix the instruction or workflow in system_prompt.md
   - missing tool call -> say exactly when to call the tool (description + prompt workflow)
   - incorrect arguments -> document the exact argument format with an example
   Generalize: never hard-code answers or the specific test inputs.
3. Keep tool_descriptions.json valid JSON. Do not delete working instructions.
4. Report what you changed. If the fix needs new code, say so in needs_code_change.
"""


def propose(candidate: Path, failures: list[dict], extra: list[str], rubric: str) -> Proposal:
    evidence_dir = candidate / "_evidence"
    evidence_dir.mkdir(exist_ok=True)
    body = [f"# Rubric\n{rubric}\n"]
    body += [f"## Failed case ({r['status']})\nInput: {r['input']}\n```\n{r['transcript']}\n```\n" for r in failures]
    body += [f"## Production trace\n```\n{t}\n```\n" for t in extra]
    (evidence_dir / "failures.md").write_text("\n".join(body), encoding="utf-8")

    analyzer = create_deep_agent(
        model=ANALYZER_MODEL,
        system_prompt=ANALYZER_PROMPT,
        backend=FilesystemBackend(root_dir=candidate, virtual_mode=True),   # scratch copy only
        permissions=[
            FilesystemPermission(operations=["write"], paths=["/_evidence/**", "/rubric.md"], mode="deny"),
        ],
        response_format=Proposal,
        name="harness-analyzer",
    )
    out = analyzer.invoke({"messages": [{"role": "user", "content": "Analyze the failures and make one improvement."}]})
    shutil.rmtree(evidence_dir)
    return out["structured_response"]


# --- the loop -----------------------------------------------------------------------


def load_cases(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def copy_surfaces(src: Path, dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    for name in EDITABLE + ["rubric.md"]:
        p = src / name
        if p.is_dir():
            shutil.copytree(p, dst / name, dirs_exist_ok=True)
        elif p.exists():
            shutil.copy2(p, dst / name)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--surfaces", type=Path, default=HERE / "surfaces")
    ap.add_argument("--evals", type=Path, default=HERE / "evals")
    ap.add_argument("--iterations", type=int, default=3)
    ap.add_argument("--langsmith-project")
    args = ap.parse_args()

    train, holdout = load_cases(args.evals / "train.jsonl"), load_cases(args.evals / "holdout.jsonl")
    run_dir = HERE / "runs" / time.strftime("%Y%m%d-%H%M%S")
    best = run_dir / "best"
    copy_surfaces(args.surfaces, best)
    rubric = (args.surfaces / "rubric.md").read_text()
    extra = langsmith_failures(args.langsmith_project) if args.langsmith_project else []

    best_train, best_hold = evaluate(best, train), evaluate(best, holdout)
    print(f"baseline: train {best_train['passed']}/{best_train['total']}  holdout {best_hold['passed']}/{best_hold['total']}")
    log = (run_dir / "log.jsonl").open("a")

    for i in range(1, args.iterations + 1):
        failures = [r for r in best_train["results"] if r["status"] != "satisfied"]
        if not failures and not extra:
            print("no visible failures left; stopping")
            break

        candidate = run_dir / f"iter_{i}" / "candidate"
        copy_surfaces(best, candidate)
        proposal = propose(candidate, failures, extra, rubric)
        shutil.copy2(args.surfaces / "rubric.md", candidate / "rubric.md")   # grader is not editable

        try:
            json.loads((candidate / "tool_descriptions.json").read_text())
            cand_train, cand_hold = evaluate(candidate, train), evaluate(candidate, holdout)
        except Exception as e:  # noqa: BLE001
            print(f"iter {i}: candidate invalid ({e!r}); discarded")
            continue

        improved = (cand_train["passed"] + cand_hold["passed"]) > (best_train["passed"] + best_hold["passed"])
        keep = improved and cand_hold["passed"] >= best_hold["passed"]
        decision = "keep" if keep else "discard"
        print(f"iter {i}: train {cand_train['passed']}/{cand_train['total']}  holdout {cand_hold['passed']}/{cand_hold['total']}  -> {decision}")
        print(f"         modes: {proposal.failure_modes}\n         edit: {proposal.edit_summary}")
        if proposal.needs_code_change:
            print(f"         needs code: {proposal.needs_code_change}")
        log.write(json.dumps({
            "iteration": i, "decision": decision,
            "train": cand_train["passed"], "holdout": cand_hold["passed"],
            "proposal": proposal.model_dump(),
        }) + "\n")
        log.flush()

        if keep:
            shutil.rmtree(best)
            copy_surfaces(candidate, best)
            best_train, best_hold = cand_train, cand_hold

    print(f"\nbest surfaces: {best}\nReview the diff against {args.surfaces} and promote via PR.")


if __name__ == "__main__":
    main()
