#!/usr/bin/env python3
"""ReadyCheck: score candidate workflows before building an agent for them.

Most agent projects do not fail because the model is weak. They fail because
the workflow was never ready: messy data, no test cases with known answers,
or a decision too risky to automate.

ReadyCheck scores each candidate workflow from 1 to 5 on five questions and
gives a plain verdict: build first, good next, wait, or do not automate the
decision. It is a thinking tool, not a crystal ball. The scores come from
people who know the workflow. The tool makes their reasoning visible and
comparable.

Usage:
    python3 readycheck.py examples/sample-workflows.json
    python3 readycheck.py examples/sample-workflows.json --markdown
"""
from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path

CRITERIA = ("pain", "pattern", "data", "evals", "risk")

CRITERION_HELP = {
    "pain": "How many skilled hours does it eat each week?",
    "pattern": "How predictable are the inputs and the correct outcome?",
    "data": "Are the records clean, reachable and permissioned?",
    "evals": "Can we build test cases with known right answers?",
    "risk": "What happens if the agent is wrong? (5 means severe harm)",
}


@dataclass
class Workflow:
    name: str
    pain: int
    pattern: int
    data: int
    evals: int
    risk: int
    human_approval: bool = True
    notes: str = ""

    def validate(self) -> None:
        if not self.name.strip():
            raise ValueError("Every workflow needs a name.")
        for key in CRITERIA:
            value = getattr(self, key)
            if not isinstance(value, int) or isinstance(value, bool):
                raise ValueError(f"{self.name}: {key} must be a whole number from 1 to 5.")
            if not 1 <= value <= 5:
                raise ValueError(f"{self.name}: {key} is {value}, but scores run from 1 to 5.")


@dataclass
class Assessment:
    workflow: Workflow
    readiness: float
    verdict: str
    reasons: list[str]
    guardrails: list[str]


def assess(workflow: Workflow) -> Assessment:
    """Turn five honest scores into a verdict a team can argue with."""
    workflow.validate()
    w = workflow
    # Pain, pattern, data and evals pull readiness up. Risk pulls it down,
    # and it pulls harder when no human approves the outcome.
    readiness = (w.pain + w.pattern + w.data + w.evals) / 4
    risk_penalty = (w.risk - 1) * (0.35 if w.human_approval else 0.6)
    readiness = round(max(0.0, readiness - risk_penalty), 2)

    reasons: list[str] = []
    guardrails: list[str] = []

    if w.pain >= 4:
        reasons.append("It eats real skilled time, so a win is worth having.")
    elif w.pain <= 2:
        reasons.append("The pain is small. Even a perfect agent saves little.")
    if w.pattern >= 4:
        reasons.append("Inputs and correct outcomes follow a pattern an agent can learn.")
    elif w.pattern <= 2:
        reasons.append("Every case is different. An agent will guess where it should ask.")
    if w.data <= 2:
        reasons.append("The records are not ready. Join and clean them before building.")
    if w.evals >= 4:
        reasons.append("Past cases give test examples with known right answers.")
    elif w.evals <= 2:
        reasons.append("There is no reliable way to prove the agent works.")
    if w.risk >= 4 and not w.human_approval:
        reasons.append("A wrong answer causes serious harm and nobody checks it first.")
    elif w.risk >= 4:
        reasons.append("Risk is high, so a person must approve every outcome.")

    if w.risk >= 4:
        guardrails.append("The agent prepares and routes. A named person decides.")
    if w.evals <= 3:
        guardrails.append("Build the eval set from past cases before launch, including failures.")
    if w.data <= 3:
        guardrails.append("Give the agent read access only to the records it needs.")
    guardrails.append("Log every agent action so a wrong output can be traced.")
    guardrails.append("Keep a kill switch and a way back to the manual process.")

    # Hard gates first. A high average must never hide a fatal weakness.
    if w.risk == 5 and not w.human_approval:
        verdict = "Do not automate the decision"
    elif w.data <= 2 or w.evals <= 2:
        verdict = "Wait"
    elif w.pain >= 4 and w.pattern >= 4 and w.evals >= 4 and readiness >= 3.2:
        verdict = "Build first"
    elif readiness >= 3.0 and w.pain >= 3:
        verdict = "Good next workflow"
    elif w.pain <= 2:
        verdict = "Wait"
    else:
        verdict = "Wait"

    return Assessment(w, readiness, verdict, reasons, guardrails)


def rank(workflows: list[Workflow]) -> list[Assessment]:
    order = {"Build first": 0, "Good next workflow": 1, "Wait": 2,
             "Do not automate the decision": 3}
    return sorted((assess(w) for w in workflows),
                  key=lambda a: (order[a.verdict], -a.readiness, a.workflow.name.lower()))


def load_workflows(path: Path) -> list[Workflow]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    items = raw["workflows"] if isinstance(raw, dict) else raw
    if not isinstance(items, list) or not items:
        raise ValueError("Input must be a non-empty list of workflows.")
    workflows = []
    for item in items:
        missing = [k for k in ("name", *CRITERIA) if k not in item]
        if missing:
            raise ValueError(f"A workflow is missing: {', '.join(missing)}")
        workflows.append(Workflow(
            name=str(item["name"]),
            pain=item["pain"], pattern=item["pattern"], data=item["data"],
            evals=item["evals"], risk=item["risk"],
            human_approval=bool(item.get("human_approval", True)),
            notes=str(item.get("notes", "")),
        ))
    return workflows


def render_text(assessments: list[Assessment]) -> str:
    lines = ["ReadyCheck: which workflow deserves an agent first?", ""]
    for a in assessments:
        w = a.workflow
        lines.append(f"{a.verdict.upper()}  {w.name}  (readiness {a.readiness:.2f} / 5)")
        lines.append(f"  pain {w.pain}  pattern {w.pattern}  data {w.data}  "
                     f"evals {w.evals}  risk {w.risk}  "
                     f"human approval {'yes' if w.human_approval else 'no'}")
        for reason in a.reasons:
            lines.append(f"  Why: {reason}")
        for guardrail in a.guardrails:
            lines.append(f"  Guardrail: {guardrail}")
        if w.notes:
            lines.append(f"  Notes: {w.notes}")
        lines.append("")
    first = next((a for a in assessments if a.verdict == "Build first"), None)
    if first:
        lines.append(f"Start with: {first.workflow.name}")
        lines.append("Measure the baseline first, then judge the agent on the same numbers.")
    else:
        lines.append("Nothing is ready to build first. Fix the blockers above and score again.")
        lines.append("Saying wait is a valid audit result. It is cheaper than a failed launch.")
    return "\n".join(lines)


def render_markdown(assessments: list[Assessment]) -> str:
    lines = ["# ReadyCheck report", "",
             "| Workflow | Pain | Pattern | Data | Evals | Risk | Readiness | Verdict |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |"]
    for a in assessments:
        w = a.workflow
        lines.append(f"| {w.name} | {w.pain} | {w.pattern} | {w.data} | {w.evals} | "
                     f"{w.risk} | {a.readiness:.2f} | {a.verdict} |")
    lines.append("")
    for a in assessments:
        lines.append(f"## {a.workflow.name}: {a.verdict}")
        lines.append("")
        for reason in a.reasons:
            lines.append(f"- {reason}")
        for guardrail in a.guardrails:
            lines.append(f"- Guardrail: {guardrail}")
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Score workflows before building an agent.")
    parser.add_argument("input", help="JSON file with a list of workflows")
    parser.add_argument("--markdown", action="store_true", help="Print a Markdown report")
    args = parser.parse_args(argv)
    try:
        assessments = rank(load_workflows(Path(args.input)))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"ReadyCheck could not read that input: {exc}", file=sys.stderr)
        return 2
    print(render_markdown(assessments) if args.markdown else render_text(assessments))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
