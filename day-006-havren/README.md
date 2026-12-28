# Day 006: Havren

A small guard for webhook receivers. It answers one question before
your code acts on a message that arrived from the internet. Did this
really come from the sender, unchanged, just now, for the first time?

**The idea:** a webhook endpoint is a public door. Payment providers,
code hosts and automation tools knock on it to say an order was paid,
a build finished, a form was filled. Anyone else can knock too, with
a message that looks exactly the same. A handler that trusts the body
because it arrived is trusting whoever sent it.

Havren checks the knock before the door opens.

## Run it

```bash
python3 havren.py
python3 havren.py --json
```

No installs, no network. Python 3.10+ standard library only. The demo
uses invented secrets and a fixed clock, and walks through seven
deliveries: one genuine, one replayed, one tampered, one stale, one
signed with the previous secret during rotation, one forged, and one
with no header at all.

## Use it in code

```python
from havren import HavrenGuard

guard = HavrenGuard(secrets=[current_secret, previous_secret])

verdict = guard.verify(raw_body_bytes, request.headers["X-Havren-Signature"])
if not verdict.accepted:
    return refuse(verdict.reason)
handle_event(raw_body_bytes)
```

Two details in that snippet carry the weight. Verify the raw bytes,
exactly as they arrived, before any JSON parsing. Parsing and
rebuilding the body changes spacing and key order, and the signature
was made over the original bytes. And read the secret from your
environment or secret store. It never belongs in code.

The sender side is one function:

```python
from havren import sign

header = sign(body_bytes, secret, int(time.time()), event_id)
```

The header carries the timestamp, the event id and an HMAC SHA256
signature over all three plus the body.

## What it checks

1. **Size first.** A body over the limit is refused before any
   signature work, so a huge payload costs almost nothing.
2. **Shape.** A header that does not parse is refused, never guessed at.
3. **Signature.** The receiver recomputes the HMAC with its copy of
   the secret and compares in constant time, so the comparison itself
   leaks nothing about how close a guess was. Changing the body, the
   timestamp or the event id all break the signature.
4. **Freshness.** A timestamp more than five minutes from the
   receiver clock is refused, in either direction. Small clock drift
   is normal. An hour is a recording.
5. **Replay.** An event id that was already accepted is refused.
   The id is only remembered after every other check passes, so a
   forged delivery cannot poison the cache and block the real one
   when it arrives.
6. **Rotation.** Two secrets can be active at once. Deliveries signed
   with either verify, so the secret can change without a window
   where genuine deliveries fail. Remove the old one and it stops
   working at once.

## The honest limit

The replay memory lives in one process. Restart it and accepted event
ids are forgotten, though the freshness window still refuses old
recordings. Run several servers and a replay sent to a different
server is not recognised. Production needs the same checks backed by
shared storage, with the event id claimed atomically so two copies
arriving at once cannot both pass. The checks are the portable part.
Where the memory lives is the engineering.

Havren also proves who sent a message, not whether the message is
safe to act on twice. Handlers should still be idempotent, because
senders retry, networks duplicate, and a genuine delivery can arrive
twice with two event ids. Signature checks stop strangers. Idempotency
stops accidents. A serious receiver wants both.

## Tests

```bash
python3 tests/test_havren.py
```

29 checks cover genuine deliveries, replays, tampering with body,
timestamp and event id, wrong secrets, cache poisoning, stale and
future timestamps, clock drift, secret rotation and retirement,
malformed headers, oversized payloads and bad configuration.

## What I learned

Ondrel guarded what goes into a model. Mavune guarded what a model
call costs. Havren guards what arrives from outside, and the lesson
is that arrival is not evidence. A message showing up at the right
address with the right shape proves nothing about who sent it. The
signature proves the sender. The timestamp proves it is recent. The
event id proves it is new. Each check answers a different question,
and skipping any one of them leaves a different door open.
