import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from yalune import Decision, Effect, ToolPolicy, YaluneGate, demo_gate, fingerprint


def gate():
    return demo_gate()


def test_read_is_allowed():
    assert gate().check("search_orders", {"q": "x"}).decision is Decision.ALLOW


def test_unlisted_tool_is_denied():
    v = gate().check("run_shell", {"command": "ls"})
    assert v.decision is Decision.DENY


def test_write_inside_scope_allowed():
    v = gate().check("write_report", {"path": "reports/weekly.md"})
    assert v.decision is Decision.ALLOW


def test_write_outside_scope_asks():
    v = gate().check("write_report", {"path": "etc/passwd"})
    assert v.decision is Decision.ASK


def test_write_missing_path_asks():
    assert gate().check("write_report", {}).decision is Decision.ASK


def test_path_traversal_denied_even_inside_prefix():
    v = gate().check("write_report", {"path": "reports/../../secrets.txt"})
    assert v.decision is Decision.DENY


def test_destructive_always_asks():
    assert gate().check("delete_customer", {"id": 1}).decision is Decision.ASK


def test_trusted_recipient_allowed():
    v = gate().check("send_email", {"to": "team@example.com"})
    assert v.decision is Decision.ALLOW


def test_trusted_domain_allowed():
    g = YaluneGate([ToolPolicy("send_email", Effect.SEND,
                               trusted_recipients=("example.com",))])
    assert g.check("send_email", {"to": "anyone@example.com"}).decision is Decision.ALLOW


def test_stranger_recipient_asks():
    v = gate().check("send_email", {"to": "a.stranger@example.net"})
    assert v.decision is Decision.ASK


def test_send_without_recipient_asks():
    assert gate().check("send_email", {}).decision is Decision.ASK


def test_small_spend_allowed():
    assert gate().check("issue_refund", {"amount": 50}).decision is Decision.ALLOW


def test_spend_over_threshold_asks():
    assert gate().check("issue_refund", {"amount": 240}).decision is Decision.ASK


def test_spend_over_hard_limit_denied_not_asked():
    assert gate().check("issue_refund", {"amount": 4000}).decision is Decision.DENY


def test_spend_without_amount_denied():
    assert gate().check("issue_refund", {}).decision is Decision.DENY
    assert gate().check("issue_refund", {"amount": "40"}).decision is Decision.DENY
    assert gate().check("issue_refund", {"amount": True}).decision is Decision.DENY


def test_negative_spend_denied():
    assert gate().check("issue_refund", {"amount": -5}).decision is Decision.DENY


def test_fingerprint_ignores_key_order():
    assert fingerprint("t", {"a": 1, "b": 2}) == fingerprint("t", {"b": 2, "a": 1})


def test_fingerprint_changes_with_arguments():
    assert fingerprint("t", {"a": 1}) != fingerprint("t", {"a": 2})


def test_approval_redeems_on_exact_call():
    g = gate()
    token = g.approve(g.check("issue_refund", {"amount": 240}))
    assert g.redeem(token, "issue_refund", {"amount": 240}) is True


def test_approval_cannot_be_spent_on_a_bigger_call():
    g = gate()
    token = g.approve(g.check("issue_refund", {"amount": 240}))
    assert g.redeem(token, "issue_refund", {"amount": 4000}) is False


def test_approval_cannot_be_spent_on_another_tool():
    g = gate()
    token = g.approve(g.check("delete_customer", {"id": 1}))
    assert g.redeem(token, "send_email", {"to": "x@example.net"}) is False


def test_approval_is_single_use():
    g = gate()
    token = g.approve(g.check("issue_refund", {"amount": 240}))
    assert g.redeem(token, "issue_refund", {"amount": 240}) is True
    assert g.redeem(token, "issue_refund", {"amount": 240}) is False


def test_failed_redemption_burns_the_token():
    g = gate()
    token = g.approve(g.check("issue_refund", {"amount": 240}))
    assert g.redeem(token, "issue_refund", {"amount": 4000}) is False
    assert g.redeem(token, "issue_refund", {"amount": 240}) is False


def test_approval_expires():
    now = [1000.0]
    g = YaluneGate([ToolPolicy("delete_customer", Effect.DESTRUCTIVE)],
                   approval_ttl_seconds=60, clock=lambda: now[0])
    token = g.approve(g.check("delete_customer", {"id": 1}))
    now[0] += 61
    assert g.redeem(token, "delete_customer", {"id": 1}) is False


def test_only_ask_can_be_approved():
    g = gate()
    for tool, args in [("search_orders", {}), ("run_shell", {})]:
        try:
            g.approve(g.check(tool, args))
        except ValueError:
            pass
        else:
            raise AssertionError(f"{tool} should not be approvable")


def test_unknown_token_refused():
    assert gate().redeem("nope", "search_orders", {}) is False


def test_audit_records_every_verdict():
    g = gate()
    g.check("search_orders", {})
    g.check("run_shell", {})
    assert [v.decision for v in g.audit] == [Decision.ALLOW, Decision.DENY]


def test_every_verdict_has_a_reason():
    g = gate()
    for tool, args in [("search_orders", {}), ("run_shell", {}),
                       ("issue_refund", {"amount": 240})]:
        assert g.check(tool, args).reason
