# Day 007: Yalune

A permission gate for agent tool calls. It answers one question
before a tool runs. Should this call go ahead on its own, wait for a
person, or not happen at all?

**The idea:** an agent that can only talk can only be wrong. An agent
with tools can send the email, delete the record and spend the money.
The model asking nicely is not a control. The control is a plain set
of rules, decided by a person in advance, checked on every call.

Yalune is that check. Small enough to read in one sitting, strict
enough to matter.

## Run it

```bash
python3 yalune.py
python3 yalune.py --json
```

No installs, no network. Python 3.10+ standard library only. The demo
walks through eleven calls against a small policy: reads, writes in
and out of scope, a path that climbs out with `..`, mail to a trusted
address and to a stranger, refunds small, large and absurd, a delete,
and a shell tool nobody listed. It ends with the approval story
below.

## Use it in code

```python
from yalune import Decision, Effect, ToolPolicy, YaluneGate

gate = YaluneGate([
    ToolPolicy("search_orders", Effect.READ),
    ToolPolicy("write_report", Effect.WRITE,
               scoped_args={"path": ("reports/",)}),
    ToolPolicy("send_email", Effect.SEND,
               trusted_recipients=("team@example.com",)),
    ToolPolicy("issue_refund", Effect.SPEND,
               approve_above=50, hard_limit=500),
    ToolPolicy("delete_customer", Effect.DESTRUCTIVE),
])

verdict = gate.check(tool_name, arguments)
if verdict.decision is Decision.ALLOW:
    run_the_tool()
elif verdict.decision is Decision.ASK:
    ask_a_person(verdict.reason)   # then gate.approve(verdict)
else:
    refuse(verdict.reason)
```

## What it checks

Every tool is declared with its effect, the kind of thing it does to
the world. The effect decides the rule.

1. **Unlisted tools are refused.** If nobody wrote the tool into the
   policy, it does not run. Default deny is the whole foundation.
2. **Reads are allowed.** Looking changes nothing.
3. **Writes must stay in scope.** A report writer may write under
   `reports/`. A path outside that scope asks a person. A path with
   `..` in it is refused outright, even one that starts inside the
   scope, because `reports/../../secrets.txt` is not in `reports/`.
4. **Sending asks, unless the recipient is trusted.** Mail inside the
   team flows. Mail to a stranger waits for a person, because once
   it leaves, you cannot take it back.
5. **Spending has two lines.** At or below the agreed threshold it
   flows. Above it, a person approves. Above the hard limit it is
   refused, not escalated, because some numbers should never become
   a tired click at midnight. A missing, negative or unreadable
   amount is refused. Money does not move on a guess.
6. **Destructive always asks.** If it cannot be undone, a person
   sees it first. Every time.

Every verdict carries a plain reason, and every verdict is kept in
an audit list in order, so "why did it do that" has an answer.

## The approval is bound to the call

This is the part I care about most. When a person approves an ASK,
Yalune returns a single use token tied to a fingerprint of that
exact call: the tool and its arguments, hashed. Redeeming the token
only works for the identical call, once, within a few minutes.

Approving a refund of 240 does not approve a refund of 4000 that
arrives wearing the same approval. Approving a delete does not
approve an email. A failed redemption burns the token, so probing
with it costs the approval itself.

Approval screens in agent products often approve an intention. This
approves a call. The difference is where the safety lives.

## Honest limits

Yalune decides. It does not run tools, and it cannot stop code that
skips the gate. The policy is only as good as the person who wrote
it: declare a destructive tool as a read and Yalune will believe
you. Scope checks are prefix checks on strings, a teaching version
of the real thing, which resolves paths properly and checks them
against the filesystem. Approvals live in one process, so a real
deployment keeps them in shared storage with the same binding rules.

## What I learned

The dangerous moment in an agent is not the model being wrong. It is
the model being wrong with permission. Sorting tools by effect,
defaulting to deny, and binding approval to the exact call turns
"trust the agent" into a set of decisions a person made in advance,
while calm. That is the version of autonomy I would hand to a
business.

## Tests

28 tests in `tests/test_yalune.py`, covering every effect, the scope
and traversal rules, both spending lines, unreadable amounts, and
the approval binding: exact call, wrong call, wrong tool, single
use, expiry, and a burned token after a failed redemption.
