import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tavick import Failure, Policy, classify, decide, demo, plan


def seeded():
    return random.Random(10)


def test_classify_transient_statuses():
    for status in (408, 429, 500, 502, 503, 504):
        assert classify(Failure(status=status)) == "transient"


def test_classify_permanent_statuses():
    for status in (400, 401, 403, 404, 422):
        assert classify(Failure(status=status)) == "permanent"


def test_classify_unknown():
    assert classify(Failure(status=418)) == "unknown"
    assert classify(Failure(error="something_new")) == "unknown"
    assert classify(Failure()) == "unknown"


def test_ambiguous_write_without_key_is_never_retried():
    d = decide(Failure(error="timeout", ambiguous=True), attempt=1,
               effect="write", rng=seeded())
    assert not d.retry
    assert d.code == "ambiguous_write_without_key"


def test_ambiguous_write_with_key_can_retry():
    d = decide(Failure(error="timeout", ambiguous=True), attempt=1,
               effect="write", idempotency_key="order-1", rng=seeded())
    assert d.retry
    assert d.next_attempt == 2


def test_unambiguous_write_without_key_can_retry():
    # Connection refused before anything was sent: nothing took effect.
    d = decide(Failure(error="connection_reset", ambiguous=False), attempt=1,
               effect="write", rng=seeded())
    assert d.retry


def test_reads_retry_after_timeout():
    d = decide(Failure(error="timeout", ambiguous=True), attempt=1,
               effect="read", rng=seeded())
    assert d.retry


def test_permanent_failure_stops_even_with_key():
    d = decide(Failure(status=422), attempt=1, effect="write",
               idempotency_key="k", rng=seeded())
    assert not d.retry
    assert d.code == "permanent_failure"


def test_unknown_failure_stops_for_a_person():
    d = decide(Failure(status=418), attempt=1, rng=seeded())
    assert not d.retry
    assert d.code == "unknown_failure"


def test_attempt_budget_is_a_hard_stop():
    policy = Policy(max_attempts=3)
    d = decide(Failure(status=503), attempt=3, policy=policy, rng=seeded())
    assert not d.retry
    assert d.code == "attempts_exhausted"


def test_backoff_grows_without_jitter():
    policy = Policy(base_delay=0.5, max_delay=30, jitter=False)
    delays = [decide(Failure(status=503), attempt=a, policy=policy,
                     rng=seeded()).delay for a in (1, 2, 3)]
    assert delays == [0.5, 1.0, 2.0]


def test_backoff_is_capped():
    policy = Policy(base_delay=10, max_delay=15, jitter=False, max_attempts=6)
    d = decide(Failure(status=503), attempt=4, policy=policy, rng=seeded())
    assert d.delay == 15


def test_jitter_stays_inside_the_ceiling():
    policy = Policy(base_delay=0.5, jitter=True)
    rng = random.Random(7)
    for _ in range(50):
        d = decide(Failure(status=503), attempt=3, policy=policy, rng=rng)
        assert 0 <= d.delay <= 2.0


def test_retry_after_is_respected():
    d = decide(Failure(status=429, retry_after=12), attempt=1, rng=seeded())
    assert d.retry
    assert d.delay >= 12


def test_retry_after_is_capped_by_max_delay():
    policy = Policy(max_delay=30, max_total_wait=120)
    d = decide(Failure(status=429, retry_after=86400), attempt=1,
               policy=policy, rng=seeded())
    assert d.delay == 30


def test_total_wait_budget_stops_retries():
    policy = Policy(max_total_wait=5, jitter=False, base_delay=4)
    d = decide(Failure(status=503), attempt=2, waited_so_far=4.0,
               policy=policy, rng=seeded())
    assert not d.retry
    assert d.code == "wait_budget_exhausted"


def test_plan_respects_attempt_and_wait_budgets():
    policy = Policy(max_attempts=4, max_total_wait=60)
    waits = plan(policy, seed=10)
    assert len(waits) <= 3
    assert sum(waits) <= 60


def test_policy_validation():
    for kwargs in ({"max_attempts": 0}, {"base_delay": -1},
                   {"base_delay": 5, "max_delay": 1}):
        try:
            Policy(**kwargs)
        except ValueError:
            continue
        raise AssertionError(f"Policy({kwargs}) should have refused")


def test_bad_effect_and_attempt_refused():
    for kwargs in ({"effect": "delete"}, {"attempt": 0}):
        try:
            decide(Failure(status=503), attempt=kwargs.pop("attempt", 1),
                   rng=seeded(), **kwargs)
        except ValueError:
            continue
        raise AssertionError("decide should have refused")


def test_demo_tells_the_four_stories():
    results = demo()
    codes = [d.code for _, d in results]
    assert codes == ["ambiguous_write_without_key", "retry",
                     "permanent_failure", "retry"]
    assert results[3][1].delay >= 12
