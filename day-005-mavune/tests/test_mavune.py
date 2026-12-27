#!/usr/bin/env python3
"""Tests for Mavune. Run: python3 tests/test_mavune.py"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mavune import MavuneGuard, Policy, simulate  # noqa: E402

T0 = datetime(2026, 12, 27, 9, 0, tzinfo=timezone.utc)
passed = 0


def check(name, condition):
    global passed
    assert condition, f"FAILED: {name}"
    passed += 1
    print(f"ok {name}")


def guard(**overrides):
    policy = Policy(user_daily_budget=1.0, global_daily_budget=2.5,
                    max_requests_per_minute=3, **overrides)
    return MavuneGuard(policy)


# Under budget allows, with a reservation to settle.
g = guard()
d = g.authorize("ada", 0.4, at=T0)
check("under budget allows", d.allowed and d.level == "allow")
check("reservation issued", bool(d.reservation_id))
check("remaining reflects reservation", abs(d.user_remaining_today - 0.6) < 1e-9)

# Settling with a cheaper actual cost frees budget.
delta = g.settle(d.reservation_id, 0.31)
check("settle returns negative delta", abs(delta + 0.09) < 1e-9)
d2 = g.authorize("ada", 0.65, at=T0 + timedelta(minutes=2))
check("freed budget can be spent", d2.allowed)

# Warning before the wall.
g = guard()
g.authorize("ada", 0.5, at=T0)
d = g.authorize("ada", 0.35, at=T0 + timedelta(minutes=2))
check("warns at 80 percent of user budget", d.allowed and d.level == "warn")

# Over the user budget blocks, and does not reserve.
g = guard()
g.authorize("ada", 0.9, at=T0)
d = g.authorize("ada", 0.2, at=T0 + timedelta(minutes=2))
check("over user budget blocks", not d.allowed and d.level == "block")
check("blocked call reserves nothing", d.reservation_id is None)
check("blocked call spends nothing", abs(d.user_spent_today - 0.9) < 1e-9)

# A different user is unaffected by the first user's budget.
d = g.authorize("bola", 0.2, at=T0 + timedelta(minutes=3))
check("budgets are per user", d.allowed)

# The global ceiling stops everyone, even fresh users.
g = guard()
for user in ("a", "b", "c"):
    g.authorize(user, 0.8, at=T0)
d = g.authorize("d", 0.2, at=T0 + timedelta(minutes=1))
check("global budget blocks fresh user", not d.allowed)
check("global reason named", any("global" in r for r in d.reasons))

# Burst limit blocks fast loops and says when to retry.
g = guard()
for i in range(3):
    g.authorize("ada", 0.01, at=T0 + timedelta(seconds=i * 10))
d = g.authorize("ada", 0.01, at=T0 + timedelta(seconds=40))
check("burst limit blocks", not d.allowed)
check("retry after is given", d.retry_after_seconds is not None
      and 0 < d.retry_after_seconds <= 60)
d = g.authorize("ada", 0.01, at=T0 + timedelta(seconds=61))
check("burst window slides open", d.allowed)

# A single huge request is refused even with budget to spare.
g = guard(max_single_request=0.5)
d = g.authorize("ada", 0.9, at=T0)
check("per request ceiling blocks", not d.allowed)

# Releasing a reservation gives the money back.
g = guard()
d = g.authorize("ada", 0.9, at=T0)
g.release(d.reservation_id)
d = g.authorize("ada", 0.9, at=T0 + timedelta(minutes=2))
check("release frees the reservation", d.allowed)

# A new day resets budgets.
d = g.authorize("ada", 0.9, at=T0 + timedelta(days=1))
check("new day resets spend", d.allowed and abs(d.user_spent_today - 0.9) < 1e-9)

# Bad inputs fail loudly.
for name, fn in [
    ("negative estimate rejected", lambda: guard().authorize("ada", -1, at=T0)),
    ("empty user rejected", lambda: guard().authorize("", 0.1, at=T0)),
    ("unknown reservation rejected", lambda: guard().settle("nope", 0.1)),
    ("bad policy rejected", lambda: Policy(0, 1)),
]:
    try:
        fn()
        check(name, False)
    except (ValueError, KeyError):
        check(name, True)

# The simulator runs a whole day end to end.
results = simulate({
    "policy": {"user_daily_budget": 1.0, "global_daily_budget": 2.5,
               "max_requests_per_minute": 3, "max_single_request": 0.5},
    "events": [
        {"user": "ada", "at": "2026-12-27T09:00:00Z",
         "estimated_cost": 0.4, "actual_cost": 0.31},
        {"user": "ada", "at": "2026-12-27T09:05:00Z", "estimated_cost": 0.9},
    ],
})
check("simulator allows then blocks",
      results[0]["allowed"] and not results[1]["allowed"])
check("simulator settles actual cost",
      abs(results[0]["settled_delta"] + 0.09) < 1e-9)

print(f"\n{passed} tests passed")
