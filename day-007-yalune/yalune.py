#!/usr/bin/env python3
"""Yalune: a permission gate for agent tool calls.

An agent that can only talk can only be wrong. An agent with tools can
send the email, delete the file and spend the money. Yalune sits
between the model asking and the tool running, and answers one of
three things for every call: allow it, ask a human first, or refuse.

The rules are plain. A tool nobody listed is refused. Reading is
cheap and usually allowed. Writing inside an agreed scope is allowed.
Anything destructive, anything sent outside, and anything that spends
past a threshold needs a person. And when a person approves, the
approval is bound to that exact call: same tool, same arguments,
used once, then gone. Approving a refund of 40 does not approve a
refund of 4000 that arrives wearing the same approval.

Standard library only. No network, no model, no secrets.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import time
from dataclasses import dataclass, field
from enum import Enum


class Effect(Enum):
    READ = "read"                # looks, changes nothing
    WRITE = "write"              # changes something inside the system
    DESTRUCTIVE = "destructive"  # deletes or cannot be undone
    SEND = "send"                # leaves the building: email, message, post
    SPEND = "spend"              # moves money


class Decision(Enum):
    ALLOW = "allow"
    ASK = "ask"        # a human must approve this exact call
    DENY = "deny"


@dataclass(frozen=True)
class ToolPolicy:
    """What one tool is allowed to do, decided by a person in advance."""
    name: str
    effect: Effect
    # WRITE tools: argument values must start with one of these prefixes
    # for the named argument, e.g. {"path": ("reports/",)}.
    scoped_args: dict = field(default_factory=dict)
    # SEND tools: recipients (or domains) that need no approval.
    trusted_recipients: tuple = ()
    # SPEND tools: at or below approve_above needs a human, above
    # hard_limit is refused outright. Amounts in the tool's own units.
    approve_above: float | None = None
    hard_limit: float | None = None
    amount_arg: str = "amount"
    recipient_arg: str = "to"


@dataclass(frozen=True)
class Verdict:
    decision: Decision
    reason: str
    call_fingerprint: str


def fingerprint(tool: str, args: dict) -> str:
    """A stable name for one exact call. Key order does not matter."""
    canonical = json.dumps({"tool": tool, "args": args},
                           sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()[:16]


class YaluneGate:
    def __init__(self, policies, approval_ttl_seconds: float = 300, clock=time.time):
        self.policies = {p.name: p for p in policies}
        self.ttl = approval_ttl_seconds
        self.clock = clock
        self._approvals = {}   # token -> (fingerprint, expires_at)
        self.audit = []        # every verdict, in order

    # -- the decision -------------------------------------------------
    def check(self, tool: str, args: dict | None = None) -> Verdict:
        args = args or {}
        fp = fingerprint(tool, args)
        policy = self.policies.get(tool)
        if policy is None:
            return self._record(Verdict(
                Decision.DENY,
                f"{tool} is not on the list. Unlisted tools do not run.", fp))
        handler = {
            Effect.READ: self._check_read,
            Effect.WRITE: self._check_write,
            Effect.DESTRUCTIVE: self._check_destructive,
            Effect.SEND: self._check_send,
            Effect.SPEND: self._check_spend,
        }[policy.effect]
        return self._record(handler(policy, args, fp))

    def _check_read(self, policy, args, fp):
        return Verdict(Decision.ALLOW, "Reading changes nothing.", fp)

    def _check_write(self, policy, args, fp):
        for arg, prefixes in policy.scoped_args.items():
            value = str(args.get(arg, ""))
            if ".." in value.split("/"):
                return Verdict(Decision.DENY,
                               f"{arg} climbs out of its scope with ..", fp)
            if not any(value.startswith(p) for p in prefixes):
                return Verdict(
                    Decision.ASK,
                    f"{arg} is {value or 'missing'}, outside the agreed "
                    f"scope {list(prefixes)}. A person should look.", fp)
        return Verdict(Decision.ALLOW, "Writing inside the agreed scope.", fp)

    def _check_destructive(self, policy, args, fp):
        return Verdict(Decision.ASK,
                       "This cannot be undone. A person approves it first.", fp)

    def _check_send(self, policy, args, fp):
        recipient = str(args.get(policy.recipient_arg, ""))
        domain = recipient.rsplit("@", 1)[-1].lower() if "@" in recipient else ""
        trusted = {t.lower() for t in policy.trusted_recipients}
        if recipient.lower() in trusted or domain in trusted:
            return Verdict(Decision.ALLOW,
                           f"{recipient} is a trusted recipient.", fp)
        return Verdict(Decision.ASK,
                       f"Sending to {recipient or 'nobody named'} leaves "
                       "the building. A person approves it first.", fp)

    def _check_spend(self, policy, args, fp):
        amount = args.get(policy.amount_arg)
        if not isinstance(amount, (int, float)) or isinstance(amount, bool):
            return Verdict(Decision.DENY,
                           "No readable amount. Money does not move on a guess.", fp)
        if amount < 0:
            return Verdict(Decision.DENY, "A negative amount is not a payment.", fp)
        if policy.hard_limit is not None and amount > policy.hard_limit:
            return Verdict(Decision.DENY,
                           f"{amount} is over the hard limit of "
                           f"{policy.hard_limit}. Refused, not escalated.", fp)
        if policy.approve_above is not None and amount > policy.approve_above:
            return Verdict(Decision.ASK,
                           f"{amount} is over the {policy.approve_above} a "
                           "person agreed to let pass alone.", fp)
        return Verdict(Decision.ALLOW, "Spending inside the agreed limit.", fp)

    # -- approval, bound to one exact call ----------------------------
    def approve(self, verdict: Verdict) -> str:
        """A human approved this call. Returns a single use token."""
        if verdict.decision is not Decision.ASK:
            raise ValueError("Only an ASK verdict can be approved.")
        token = secrets.token_hex(16)
        self._approvals[token] = (verdict.call_fingerprint,
                                  self.clock() + self.ttl)
        return token

    def redeem(self, token: str, tool: str, args: dict | None = None) -> bool:
        """Spend an approval. True only for the exact approved call, once."""
        record = self._approvals.pop(token, None)  # used or not, it is gone
        if record is None:
            return False
        approved_fp, expires_at = record
        if self.clock() > expires_at:
            return False
        return approved_fp == fingerprint(tool, args or {})

    def _record(self, verdict: Verdict) -> Verdict:
        self.audit.append(verdict)
        return verdict


def demo_gate() -> YaluneGate:
    return YaluneGate([
        ToolPolicy("search_orders", Effect.READ),
        ToolPolicy("write_report", Effect.WRITE,
                   scoped_args={"path": ("reports/",)}),
        ToolPolicy("delete_customer", Effect.DESTRUCTIVE),
        ToolPolicy("send_email", Effect.SEND,
                   trusted_recipients=("team@example.com",)),
        ToolPolicy("issue_refund", Effect.SPEND,
                   approve_above=50, hard_limit=500),
    ])


DEMO_CALLS = [
    ("search_orders", {"query": "last week"}),
    ("write_report", {"path": "reports/weekly.md"}),
    ("write_report", {"path": "etc/passwd"}),
    ("write_report", {"path": "reports/../../secrets.txt"}),
    ("send_email", {"to": "team@example.com"}),
    ("send_email", {"to": "a.stranger@example.net"}),
    ("issue_refund", {"amount": 40}),
    ("issue_refund", {"amount": 240}),
    ("issue_refund", {"amount": 4000}),
    ("delete_customer", {"id": 123}),
    ("run_shell", {"command": "anything"}),
]


def main() -> None:
    import sys
    gate = demo_gate()
    rows = []
    for tool, args in DEMO_CALLS:
        verdict = gate.check(tool, args)
        rows.append({"tool": tool, "args": args,
                     "decision": verdict.decision.value,
                     "reason": verdict.reason})
    # The approval story: approve the 240 refund, then try to spend
    # that same approval on a different call.
    verdict = gate.check("issue_refund", {"amount": 240})
    token = gate.approve(verdict)
    rows.append({"approval_for": "issue_refund 240",
                 "redeemed_on_same_call": gate.redeem(
                     token, "issue_refund", {"amount": 240})})
    verdict = gate.check("issue_refund", {"amount": 240})
    token = gate.approve(verdict)
    rows.append({"approval_for": "issue_refund 240",
                 "redeemed_on_4000_instead": gate.redeem(
                     token, "issue_refund", {"amount": 4000})})
    if "--json" in sys.argv:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(row)


if __name__ == "__main__":
    main()
