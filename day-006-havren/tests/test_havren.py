#!/usr/bin/env python3
"""Plain checks for Havren. Run: python3 tests/test_havren.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from havren import HavrenGuard, sign  # noqa: E402

NOW = 1_800_000_000
SECRET = "test-secret"
BODY = b'{"type":"order.paid","order":"demo-1001"}'

passed = 0


def check(label, condition):
    global passed
    assert condition, f"FAILED: {label}"
    passed += 1
    print(f"ok {passed:2}  {label}")


def fresh_guard(**kw):
    return HavrenGuard(secrets=[SECRET], **kw)


# A genuine delivery is accepted.
g = fresh_guard()
h = sign(BODY, SECRET, NOW, "evt_1")
v = g.verify(BODY, h, now=NOW)
check("genuine delivery accepted", v.accepted and v.reason == "ok" and v.event_id == "evt_1")

# The same delivery again is a replay.
v = g.verify(BODY, h, now=NOW + 5)
check("replay refused", not v.accepted and v.reason == "replay")

# A different event id with the same body is fine.
v = g.verify(BODY, sign(BODY, SECRET, NOW, "evt_2"), now=NOW)
check("new event id accepted", v.accepted)

# Tampering with the body breaks the signature.
g = fresh_guard()
h = sign(BODY, SECRET, NOW, "evt_3")
v = g.verify(BODY.replace(b"1001", b"9999"), h, now=NOW)
check("tampered body refused", not v.accepted and v.reason == "bad_signature")

# Tampering with the event id breaks the signature too.
v = g.verify(BODY, h.replace("evt_3", "evt_9"), now=NOW)
check("tampered event id refused", not v.accepted and v.reason == "bad_signature")

# Tampering with the timestamp breaks the signature.
v = g.verify(BODY, h.replace(str(NOW), str(NOW + 10)), now=NOW)
check("tampered timestamp refused", not v.accepted and v.reason == "bad_signature")

# A guessed secret fails.
v = g.verify(BODY, sign(BODY, "guessed", NOW, "evt_4"), now=NOW)
check("wrong secret refused", not v.accepted and v.reason == "bad_signature")

# A forged delivery must not poison the replay cache for the real one.
g = fresh_guard()
g.verify(BODY, sign(BODY, "guessed", NOW, "evt_5"), now=NOW)
v = g.verify(BODY, sign(BODY, SECRET, NOW, "evt_5"), now=NOW)
check("forgery does not block the real delivery", v.accepted)

# Stale and far-future timestamps are refused even when signed well.
g = fresh_guard()
v = g.verify(BODY, sign(BODY, SECRET, NOW - 3600, "evt_6"), now=NOW)
check("stale timestamp refused", not v.accepted and v.reason == "stale_timestamp")
v = g.verify(BODY, sign(BODY, SECRET, NOW + 3600, "evt_7"), now=NOW)
check("far future timestamp refused", not v.accepted and v.reason == "stale_timestamp")

# Small clock drift inside the tolerance is accepted.
v = g.verify(BODY, sign(BODY, SECRET, NOW - 120, "evt_8"), now=NOW)
check("two minutes of drift accepted", v.accepted)

# Rotation: either active secret verifies.
g = HavrenGuard(secrets=["new-secret", "old-secret"])
v = g.verify(BODY, sign(BODY, "old-secret", NOW, "evt_9"), now=NOW)
check("old secret works during rotation", v.accepted)
v = g.verify(BODY, sign(BODY, "new-secret", NOW, "evt_10"), now=NOW)
check("new secret works during rotation", v.accepted)

# After rotation ends, the old secret stops working.
g = HavrenGuard(secrets=["new-secret"])
v = g.verify(BODY, sign(BODY, "old-secret", NOW, "evt_11"), now=NOW)
check("retired secret refused", not v.accepted and v.reason == "bad_signature")

# Malformed headers are refused, never crash.
g = fresh_guard()
for bad in ["", "hello", "t=abc,id=x,v1=zz", "t=1,id=x", "t=1,id=x,v1=" + "a" * 63,
            "t=1,t=2,id=x,v1=" + "a" * 64, None]:
    v = g.verify(BODY, bad, now=NOW)
    check(f"malformed header refused: {bad!r:.40}", not v.accepted and v.reason == "malformed_header")

# An oversized payload is refused before signature work.
g = fresh_guard(max_payload_bytes=16)
v = g.verify(b"x" * 17, sign(b"x" * 17, SECRET, NOW, "evt_12"), now=NOW)
check("oversized payload refused", not v.accepted and v.reason == "payload_too_large")

# Replay memory expires after the window, and freshness still gates.
g = fresh_guard(tolerance_seconds=300, replay_window_seconds=600)
h = sign(BODY, SECRET, NOW, "evt_13")
check("first delivery accepted", g.verify(BODY, h, now=NOW).accepted)
v = g.verify(BODY, h, now=NOW + 601)
check("old recording refused as stale, not accepted", not v.accepted and v.reason == "stale_timestamp")

# Bad configuration fails loudly.
for make in [lambda: HavrenGuard(secrets=[]),
             lambda: HavrenGuard(secrets=[""]),
             lambda: HavrenGuard(secrets=[SECRET], tolerance_seconds=0),
             lambda: sign(BODY, "", NOW, "evt_x"),
             lambda: sign(BODY, SECRET, NOW, "bad,id")]:
    try:
        make()
        check("bad input should have raised", False)
    except ValueError:
        check("bad input raises ValueError", True)

print(f"\n{passed} checks passed")
