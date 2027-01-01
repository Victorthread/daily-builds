#!/usr/bin/env python3
"""Tavick: decide whether trying again helps, or just does the damage twice.

A retry is not a virtue. It is a second attempt at an action, and some
actions change the world: a card gets charged, an email gets sent, an
order gets placed. Tavick answers three questions before any retry:

1. Could waiting change the answer? A timeout or a 503 might pass.
   A 422 validation error will fail the same way every time.
2. Is it safe to do this twice? Reads are safe. Writes are safe only
   when they carry an idempotency key the server honours, so the second
   attempt is recognised as the same request, not a new one.
3. How long should we wait, and when do we stop? Backoff that grows,
   jitter so a thousand clients do not return in the same second,
   respect for Retry-After, and a hard budget of attempts and time.

Standard library only. No network. The decision is a plain object you
can log, so "why did we retry that charge?" always has an answer.
"""
from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass

# Statuses where waiting can plausibly change the answer.
TRANSIENT_STATUSES = {408, 425, 429, 500, 502, 503, 504}
# Statuses where the request itself is the problem. Sending it again
# unchanged sends the same problem again.
PERMANENT_STATUSES = {400, 401, 403, 404, 409, 410, 422}

TRANSIENT_ERRORS = {"timeout", "connection_reset", "dns_temporary", "tls_handshake"}
PERMANENT_ERRORS = {"invalid_request", "auth_failed", "not_found", "validation"}


@dataclass(frozen=True)
class Failure:
    """What went wrong on the attempt that just finished."""

    status: int | None = None          # HTTP status, if there was a response
    error: str | None = None           # e.g. "timeout", "connection_reset"
    retry_after: float | None = None   # seconds from a Retry-After header
    # True when we do not know whether the server acted before the
    # failure. A timeout after sending a charge is ambiguous. A
    # connection refused before sending is not.
    ambiguous: bool = False


@dataclass(frozen=True)
class Policy:
    max_attempts: int = 4              # total attempts, including the first
    base_delay: float = 0.5            # seconds before the first retry
    max_delay: float = 30.0            # cap on any single wait
    max_total_wait: float = 60.0       # cap on all waits added together
    jitter: bool = True                # spread waits out (full jitter)

    def __post_init__(self):
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        if self.base_delay < 0 or self.max_delay < 0 or self.max_total_wait < 0:
            raise ValueError("delays must not be negative")
        if self.max_delay < self.base_delay:
            raise ValueError("max_delay must be at least base_delay")


@dataclass
class Decision:
    retry: bool
    delay: float = 0.0                 # seconds to wait before retrying
    reason: str = ""                   # plain words, for the log
    code: str = ""                     # stable machine-readable code
    attempt: int = 1                   # attempt that just failed (1-based)
    next_attempt: int | None = None

    def report(self) -> str:
        if self.retry:
            return (f"retry as attempt {self.next_attempt} "
                    f"after {self.delay:.2f}s: {self.reason}")
        return f"stop after attempt {self.attempt}: {self.reason}"


def classify(failure: Failure) -> str:
    """Return 'transient', 'permanent' or 'unknown'."""
    if failure.status is not None:
        if failure.status in TRANSIENT_STATUSES:
            return "transient"
        if failure.status in PERMANENT_STATUSES:
            return "permanent"
        return "unknown"
    if failure.error is not None:
        if failure.error in TRANSIENT_ERRORS:
            return "transient"
        if failure.error in PERMANENT_ERRORS:
            return "permanent"
        return "unknown"
    return "unknown"


def _backoff(policy: Policy, attempt: int, rng: random.Random) -> float:
    """Exponential backoff with a cap and optional full jitter.

    attempt is the attempt that just failed, so the first retry waits
    around base_delay, the next around double, and so on. Full jitter
    picks anywhere between zero and that ceiling. That sounds sloppy
    and is the point: when a service comes back, a thousand clients
    that all wait exactly 4 seconds arrive as one second wave.
    """
    ceiling = min(policy.max_delay, policy.base_delay * (2 ** (attempt - 1)))
    if policy.jitter:
        return rng.uniform(0, ceiling)
    return ceiling


def decide(failure: Failure, *, attempt: int, effect: str = "read",
           idempotency_key: str | None = None,
           waited_so_far: float = 0.0,
           policy: Policy | None = None,
           rng: random.Random | None = None) -> Decision:
    """Decide whether to retry after `attempt` failed.

    effect is "read" (safe to repeat) or "write" (changes something).
    A write that failed ambiguously, with no idempotency key, is never
    retried: the first attempt may already have charged the card.
    """
    policy = policy or Policy()
    rng = rng or random.Random()
    if effect not in ("read", "write"):
        raise ValueError("effect must be 'read' or 'write'")
    if attempt < 1:
        raise ValueError("attempt is 1-based")

    def stop(code: str, reason: str) -> Decision:
        return Decision(retry=False, reason=reason, code=code, attempt=attempt)

    kind = classify(failure)
    if kind == "permanent":
        return stop("permanent_failure",
                    "the request itself was refused, so sending it again "
                    "unchanged would be refused again")
    if kind == "unknown":
        return stop("unknown_failure",
                    "this failure is not recognised as one that waiting "
                    "fixes, so a person should look before anything retries")

    if effect == "write" and failure.ambiguous and not idempotency_key:
        return stop("ambiguous_write_without_key",
                    "we do not know whether the first attempt already "
                    "took effect, and there is no idempotency key to make "
                    "a second attempt safe. Check the record first")

    if attempt >= policy.max_attempts:
        return stop("attempts_exhausted",
                    f"attempt {attempt} of {policy.max_attempts} failed, "
                    "and the attempt budget is spent")

    delay = _backoff(policy, attempt, rng)
    if failure.retry_after is not None:
        # The server told us when to come back. Coming back sooner is
        # how a struggling service gets finished off. The cap still
        # applies, so a silly header cannot park us for a day.
        delay = max(delay, min(failure.retry_after, policy.max_delay))

    if waited_so_far + delay > policy.max_total_wait:
        return stop("wait_budget_exhausted",
                    f"waiting {delay:.2f}s more would pass the total "
                    f"wait budget of {policy.max_total_wait:.0f}s")

    return Decision(retry=True, delay=round(delay, 3),
                    reason="the failure looks temporary and repeating "
                           "this request is safe",
                    code="retry", attempt=attempt,
                    next_attempt=attempt + 1)


def plan(policy: Policy | None = None, seed: int | None = None) -> list[float]:
    """The waits a policy would use if every attempt kept failing."""
    policy = policy or Policy()
    rng = random.Random(seed)
    waits, waited = [], 0.0
    for attempt in range(1, policy.max_attempts):
        d = decide(Failure(status=503), attempt=attempt, waited_so_far=waited,
                   policy=policy, rng=rng)
        if not d.retry:
            break
        waits.append(d.delay)
        waited += d.delay
    return waits


def demo() -> list[tuple[str, Decision]]:
    """Four example moments, decided out loud. Fixed seed, so the
    printed waits are the same on every run."""
    rng = random.Random(10)
    return [
        ("Example: a card charge of 79 times out, no idempotency key",
         decide(Failure(error="timeout", ambiguous=True), attempt=1,
                effect="write", rng=rng)),
        ("Example: the same charge, now carrying an idempotency key",
         decide(Failure(error="timeout", ambiguous=True), attempt=1,
                effect="write", idempotency_key="order-88142-charge",
                rng=rng)),
        ("Example: a signup form is refused with 422, email malformed",
         decide(Failure(status=422), attempt=1, effect="write",
                idempotency_key="signup-123", rng=rng)),
        ("Example: a price lookup gets 429, Retry-After says 12 seconds",
         decide(Failure(status=429, retry_after=12), attempt=1,
                effect="read", rng=rng)),
    ]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument("--plan", action="store_true",
                        help="show the wait schedule if everything keeps failing")
    args = parser.parse_args()

    if args.plan:
        waits = plan(seed=10)
        print("Waits before each retry, if every attempt fails:")
        for i, wait in enumerate(waits, start=2):
            print(f"  before attempt {i}: {wait:.2f}s")
        print(f"  total waiting: {sum(waits):.2f}s")
        return

    results = demo()
    if args.json:
        print(json.dumps([{"scene": scene, **asdict(d)}
                          for scene, d in results], indent=2))
        return
    for scene, decision in results:
        print(scene)
        print(f"  {decision.report()}  [{decision.code}]")


if __name__ == "__main__":
    main()
