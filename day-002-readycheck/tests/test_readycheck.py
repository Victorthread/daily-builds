import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from readycheck import Workflow, assess, load_workflows, rank, render_markdown


def test_strong_workflow_builds_first():
    a = assess(Workflow("Invoice matching", 5, 4, 4, 5, 3))
    assert a.verdict == "Build first"
    assert a.readiness > 3.2


def test_high_risk_without_human_is_refused():
    a = assess(Workflow("Refund approval", 5, 5, 5, 5, 5, human_approval=False))
    assert a.verdict == "Do not automate the decision"


def test_weak_data_or_evals_waits_even_when_painful():
    assert assess(Workflow("Report drafting", 5, 5, 2, 5, 1)).verdict == "Wait"
    assert assess(Workflow("Ticket replies", 5, 5, 5, 1, 1)).verdict == "Wait"


def test_human_approval_softens_risk_but_keeps_guardrail():
    with_human = assess(Workflow("Payments prep", 5, 4, 4, 5, 5, human_approval=True))
    without = assess(Workflow("Payments prep", 5, 4, 4, 5, 5, human_approval=False))
    assert with_human.readiness > without.readiness
    assert any("named person decides" in g for g in with_human.guardrails)


def test_bad_scores_are_rejected():
    for bad in (0, 6, 2.5, "4", True):
        try:
            assess(Workflow("Broken", bad, 3, 3, 3, 3))
        except ValueError:
            pass
        else:
            raise AssertionError(f"score {bad!r} should be rejected")


def test_sample_ranks_invoice_first_and_refund_last():
    sample = Path(__file__).resolve().parents[1] / "examples" / "sample-workflows.json"
    ranked = rank(load_workflows(sample))
    assert ranked[0].workflow.name == "Supplier invoice intake and matching"
    assert ranked[-1].workflow.name == "Refund approval"
    assert "| Supplier invoice intake and matching |" in render_markdown(ranked)


if __name__ == "__main__":
    for name, fn in sorted(dict(globals()).items()):
        if name.startswith("test_"):
            fn()
            print(f"ok {name}")
