#!/usr/bin/env python3
"""Mavune: a small spend guard for AI features.

Rate limits count requests. They do not count money. One user asking a
cheap question a thousand times and one user asking an expensive question
a thousand times look identical to a rate limiter and very different on
the invoice.

Mavune checks before the model call, not after the bill arrives:

* reserve an estimated cost against a per user daily budget,
* reserve it against a global daily budget too, so one bad day has a ceiling,
* slow down bursts with a per user requests per minute limit,
* warn before the wall, at a configurable share of the budget,
* settle the reservation with the actual cost once the call returns,
  because estimates are honest guesses, not facts.

Standard library only. Costs are plain numbers in whatever currency unit
the caller uses. Mavune does not know your provider prices, so it never
invents them. You pass the estimate in.
"""

from __future__ import annotations

import argparse
import json
import sys
import uuid
from collections import defaultdict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone


@dataclass(frozen=True)
class Policy:
    user_daily_budget: float
    global_daily_budget: float
    max_requests_per_minute: int = 20
    warn_at: float = 0.8
    max_single_request: float | None = None

    def __post_init__(self) -> None:
        if self.user_daily_budget <= 0 or self.global_daily_budget <= 0:
            raise ValueError("budgets must be positive")
        if self.max_requests_per_minute <= 0:
            raise ValueError("max_requests_per_minute must be positive")
        if not 0 < self.warn_at < 1:
            raise ValueError("warn_at must be between 0 and 1")
        if self.max_single_request is not None and self.max_single_request <= 0:
            raise ValueError("max_single_request must be positive")


@dataclass
class Decision:
    allowed: bool
    level: str  # "allow", "warn" or "block"
    reasons: list[str] = field(default_factory=list)
    reservation_id: str | None = None
    retry_after_seconds: float | None = None
    user_spent_today: float = 0.0
    user_remaining_today: float = 0.0
    global_spent_today: float = 0.0

    def to_dict(self) -> dict:
        return {
            "allowed": self.allowed,
            "level": self.level,
            "reasons": self.reasons,
            "reservation_id": self.reservation_id,
            "retry_after_seconds": self.retry_after_seconds,
            "user_spent_today": round(self.user_spent_today, 6),
            "user_remaining_today": round(self.user_remaining_today, 6),
            "global_spent_today": round(self.global_spent_today, 6),
        }


def _as_utc(at: datetime) -> datetime:
    if at.tzinfo is None:
        return at.replace(tzinfo=timezone.utc)
    return at.astimezone(timezone.utc)


class MavuneGuard:
    """In memory guard. One process, one guard. See README for limits."""

    def __init__(self, policy: Policy) -> None:
        self.policy = policy
        self._day: str | None = None
        self._user_spent: dict[str, float] = defaultdict(float)
        self._global_spent = 0.0
        self._request_times: dict[str, deque[datetime]] = defaultdict(deque)
        self._reservations: dict[str, tuple[str, float]] = {}

    def _roll_day(self, at: datetime) -> None:
        day = at.date().isoformat()
        if self._day != day:
            self._day = day
            self._user_spent = defaultdict(float)
            self._global_spent = 0.0
            self._reservations = {}

    def authorize(
        self, user_id: str, estimated_cost: float, at: datetime | None = None
    ) -> Decision:
        if not user_id:
            raise ValueError("user_id is required")
        if estimated_cost < 0:
            raise ValueError("estimated_cost cannot be negative")
        at = _as_utc(at or datetime.now(timezone.utc))
        self._roll_day(at)
        policy = self.policy

        def decision(allowed: bool, level: str, reasons: list[str],
                     retry: float | None = None,
                     reservation: str | None = None) -> Decision:
            return Decision(
                allowed=allowed, level=level, reasons=reasons,
                reservation_id=reservation, retry_after_seconds=retry,
                user_spent_today=self._user_spent[user_id],
                user_remaining_today=max(
                    0.0, policy.user_daily_budget - self._user_spent[user_id]),
                global_spent_today=self._global_spent,
            )

        if (policy.max_single_request is not None
                and estimated_cost > policy.max_single_request):
            return decision(False, "block", [
                f"single request estimate {estimated_cost:.4f} exceeds "
                f"the per request ceiling {policy.max_single_request:.4f}"])

        times = self._request_times[user_id]
        while times and (at - times[0]).total_seconds() >= 60:
            times.popleft()
        if len(times) >= policy.max_requests_per_minute:
            retry = 60 - (at - times[0]).total_seconds()
            return decision(False, "block", [
                f"burst limit reached: {policy.max_requests_per_minute} "
                "requests in the last minute"], retry=round(retry, 3))

        if self._user_spent[user_id] + estimated_cost > policy.user_daily_budget:
            return decision(False, "block", [
                "user daily budget would be exceeded: spent "
                f"{self._user_spent[user_id]:.4f} of "
                f"{policy.user_daily_budget:.4f}, estimate "
                f"{estimated_cost:.4f}"])

        if self._global_spent + estimated_cost > policy.global_daily_budget:
            return decision(False, "block", [
                "global daily budget would be exceeded: spent "
                f"{self._global_spent:.4f} of "
                f"{policy.global_daily_budget:.4f}, estimate "
                f"{estimated_cost:.4f}"])

        # Reserve now, settle later. Two calls in flight must not both
        # spend the same remaining budget.
        reservation_id = uuid.uuid4().hex
        self._reservations[reservation_id] = (user_id, estimated_cost)
        self._user_spent[user_id] += estimated_cost
        self._global_spent += estimated_cost
        times.append(at)

        reasons = []
        level = "allow"
        if self._user_spent[user_id] >= policy.warn_at * policy.user_daily_budget:
            level = "warn"
            reasons.append(
                f"user has used {self._user_spent[user_id]:.4f} of "
                f"{policy.user_daily_budget:.4f} today")
        if self._global_spent >= policy.warn_at * policy.global_daily_budget:
            level = "warn"
            reasons.append(
                f"global spend is {self._global_spent:.4f} of "
                f"{policy.global_daily_budget:.4f} today")
        return decision(True, level, reasons, reservation=reservation_id)

    def settle(self, reservation_id: str, actual_cost: float) -> float:
        """Replace an estimate with the actual cost. Returns the delta."""
        if actual_cost < 0:
            raise ValueError("actual_cost cannot be negative")
        if reservation_id not in self._reservations:
            raise KeyError(f"unknown reservation: {reservation_id}")
        user_id, estimated = self._reservations.pop(reservation_id)
        delta = actual_cost - estimated
        self._user_spent[user_id] = max(0.0, self._user_spent[user_id] + delta)
        self._global_spent = max(0.0, self._global_spent + delta)
        return delta

    def release(self, reservation_id: str) -> None:
        """Give a reservation back when the call never happened."""
        if reservation_id not in self._reservations:
            raise KeyError(f"unknown reservation: {reservation_id}")
        user_id, estimated = self._reservations.pop(reservation_id)
        self._user_spent[user_id] = max(0.0, self._user_spent[user_id] - estimated)
        self._global_spent = max(0.0, self._global_spent - estimated)


def simulate(payload: dict) -> list[dict]:
    policy = Policy(**payload["policy"])
    guard = MavuneGuard(policy)
    results = []
    for event in payload["events"]:
        at = datetime.fromisoformat(event["at"].replace("Z", "+00:00"))
        decision = guard.authorize(
            event["user"], float(event["estimated_cost"]), at=at)
        row = {"user": event["user"], "at": event["at"],
               "estimated_cost": event["estimated_cost"],
               **decision.to_dict()}
        if decision.allowed and "actual_cost" in event:
            delta = guard.settle(decision.reservation_id,
                                 float(event["actual_cost"]))
            row["actual_cost"] = event["actual_cost"]
            row["settled_delta"] = round(delta, 6)
        results.append(row)
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Simulate Mavune decisions over a day of AI requests.")
    parser.add_argument("file", nargs="?", help="JSON file, or stdin")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)

    raw = open(args.file).read() if args.file else sys.stdin.read()
    results = simulate(json.loads(raw))

    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for row in results:
            mark = {"allow": "ALLOW", "warn": "WARN ", "block": "BLOCK"}[row["level"]]
            print(f"{mark} {row['at']} {row['user']} "
                  f"estimate={row['estimated_cost']} "
                  f"spent_today={row['user_spent_today']} "
                  f"remaining={row['user_remaining_today']}")
            for reason in row["reasons"]:
                print(f"      {reason}")
            if row["retry_after_seconds"] is not None:
                print(f"      retry after {row['retry_after_seconds']}s")
    return 1 if any(not r["allowed"] for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
