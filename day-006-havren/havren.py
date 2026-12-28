#!/usr/bin/env python3
"""Havren: a small webhook receiver guard.

A webhook is a knock on a public door. Anyone can knock. The receiver
needs proof of three things before it acts on the message:

1. The message really came from the sender who holds the secret.
2. The message was not changed on the way.
3. The message is fresh, and it is not a recording of an old one
   being played back.

Havren checks all three. The sender signs the timestamp, the event id
and the raw body with HMAC SHA256. The receiver recomputes the same
signature with its copy of the secret and compares in constant time.
A timestamp outside a small window is refused. An event id that was
already accepted is refused as a replay. Two secrets can be active at
once, so a secret can be rotated without dropping deliveries.
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import time
from dataclasses import dataclass, field

DEFAULT_TOLERANCE_SECONDS = 300
DEFAULT_MAX_PAYLOAD_BYTES = 256 * 1024


def _signed_bytes(timestamp: int, event_id: str, payload: bytes) -> bytes:
    return f"{timestamp}.{event_id}.".encode("utf-8") + payload


def sign(payload: bytes, secret: str, timestamp: int, event_id: str) -> str:
    """Return the signature header value for one delivery.

    Format: t=<unix seconds>,id=<event id>,v1=<hex hmac>
    """
    if not secret:
        raise ValueError("secret must not be empty")
    if not event_id or "," in event_id or "=" in event_id:
        raise ValueError("event_id must be non-empty and contain no comma or equals sign")
    digest = hmac.new(
        secret.encode("utf-8"),
        _signed_bytes(int(timestamp), event_id, payload),
        hashlib.sha256,
    ).hexdigest()
    return f"t={int(timestamp)},id={event_id},v1={digest}"


@dataclass
class Verdict:
    accepted: bool
    reason: str
    event_id: str | None = None

    def to_dict(self) -> dict:
        return {"accepted": self.accepted, "reason": self.reason, "event_id": self.event_id}


@dataclass
class HavrenGuard:
    """Verify incoming webhook deliveries.

    secrets: one secret, or two during rotation (new first, old second).
    tolerance_seconds: how far the sender clock may drift from ours.
    replay_window_seconds: how long an accepted event id is remembered.
        Defaults to twice the tolerance, so an id cannot be replayed
        after it leaves the freshness window either.
    """

    secrets: list[str]
    tolerance_seconds: int = DEFAULT_TOLERANCE_SECONDS
    max_payload_bytes: int = DEFAULT_MAX_PAYLOAD_BYTES
    replay_window_seconds: int | None = None
    _seen: dict[str, float] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if isinstance(self.secrets, str):
            self.secrets = [self.secrets]
        if not self.secrets or any(not s for s in self.secrets):
            raise ValueError("at least one non-empty secret is required")
        if self.tolerance_seconds <= 0:
            raise ValueError("tolerance_seconds must be positive")
        if self.max_payload_bytes <= 0:
            raise ValueError("max_payload_bytes must be positive")
        if self.replay_window_seconds is None:
            self.replay_window_seconds = self.tolerance_seconds * 2

    def verify(self, payload: bytes, header: str, now: float | None = None) -> Verdict:
        """Check one delivery. Order matters.

        Size first, so a huge body costs nothing. Shape next. Then the
        signature, then freshness, then replay. An event id is only
        remembered after every check passes, so a forged delivery
        cannot poison the replay cache and block the real one.
        """
        now = time.time() if now is None else now

        if len(payload) > self.max_payload_bytes:
            return Verdict(False, "payload_too_large")

        parsed = self._parse(header)
        if parsed is None:
            return Verdict(False, "malformed_header")
        timestamp, event_id, signature = parsed

        if not self._signature_matches(payload, timestamp, event_id, signature):
            return Verdict(False, "bad_signature", event_id)

        if abs(now - timestamp) > self.tolerance_seconds:
            return Verdict(False, "stale_timestamp", event_id)

        self._forget_old(now)
        if event_id in self._seen:
            return Verdict(False, "replay", event_id)

        self._seen[event_id] = now
        return Verdict(True, "ok", event_id)

    def _parse(self, header: str) -> tuple[int, str, str] | None:
        if not header or not isinstance(header, str):
            return None
        parts: dict[str, str] = {}
        for chunk in header.split(","):
            if "=" not in chunk:
                return None
            key, value = chunk.split("=", 1)
            key, value = key.strip(), value.strip()
            if key in parts:
                return None
            parts[key] = value
        if set(parts) != {"t", "id", "v1"}:
            return None
        try:
            timestamp = int(parts["t"])
        except ValueError:
            return None
        if not parts["id"] or len(parts["v1"]) != 64:
            return None
        try:
            bytes.fromhex(parts["v1"])
        except ValueError:
            return None
        return timestamp, parts["id"], parts["v1"].lower()

    def _signature_matches(self, payload: bytes, timestamp: int, event_id: str, given: str) -> bool:
        signed = _signed_bytes(timestamp, event_id, payload)
        for secret in self.secrets:
            expected = hmac.new(secret.encode("utf-8"), signed, hashlib.sha256).hexdigest()
            if hmac.compare_digest(expected, given):
                return True
        return False

    def _forget_old(self, now: float) -> None:
        cutoff = now - self.replay_window_seconds
        self._seen = {eid: at for eid, at in self._seen.items() if at > cutoff}


def demo() -> list[dict]:
    """A fixed, invented delivery log. No real secret, no network."""
    now = 1_800_000_000
    new_secret = "demo-new-secret-not-real"
    old_secret = "demo-old-secret-not-real"
    guard = HavrenGuard(secrets=[new_secret, old_secret])

    body = json.dumps({"type": "order.paid", "order": "demo-1001"}).encode()
    good = sign(body, new_secret, now, "evt_demo_1")
    tampered_body = json.dumps({"type": "order.paid", "order": "demo-9999"}).encode()
    stale = sign(body, new_secret, now - 3600, "evt_demo_2")
    rotated = sign(body, old_secret, now, "evt_demo_3")
    forged = sign(body, "guessed-secret", now, "evt_demo_4")

    cases = [
        ("a genuine delivery", body, good),
        ("the same delivery played back", body, good),
        ("the body changed after signing", tampered_body, good),
        ("a genuine delivery from an hour ago", body, stale),
        ("signed with the previous secret during rotation", body, rotated),
        ("signed with a guessed secret", body, forged),
        ("no header at all", body, ""),
    ]
    rows = []
    for label, payload, header in cases:
        verdict = guard.verify(payload, header, now=now)
        rows.append({"case": label, **verdict.to_dict()})
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Havren webhook guard demo")
    parser.add_argument("--json", action="store_true", help="print the demo as JSON")
    args = parser.parse_args(argv)

    rows = demo()
    if args.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            mark = "ACCEPT" if row["accepted"] else "REFUSE"
            print(f"{mark:6}  {row['case']:<52}  {row['reason']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
