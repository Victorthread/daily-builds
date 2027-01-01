# Day 010: Tavick

Decide whether trying again helps, or just does the damage twice.

**The scene:** take an example checkout. A customer pays 79 for a pair
of boots, the request times out, and nobody knows whether the card was
charged. The code does what code often does. It retries. Now there are
two charges of 79, one pair of boots, and a support ticket that starts
with the words "you charged me twice".

A second example, quieter. A signup form sends an email address with
no @ in it and gets a 422 back. The retry loop sends the same address
again. And again. The answer cannot change, because the request is
the problem, but the loop burns three attempts finding that out.

Retries feel like reliability. Sometimes they are. A price lookup
that gets a 429 with a Retry-After of 12 seconds should wait 12
seconds and ask again. The difference is not effort. It is whether
waiting can change the answer, and whether doing the thing twice is
safe. Tavick makes that call out loud, before the second attempt.

## Run it

```bash
python3 tavick.py
python3 tavick.py --json
python3 tavick.py --plan
```

No installs, no network. Python 3.10+ standard library only. The demo
decides the four example moments above: the charge without a key
stops, the same charge with a key retries, the 422 stops, and the 429
waits the full 12 seconds the server asked for.

## Use it in code

```python
from tavick import Failure, Policy, decide

decision = decide(
    Failure(error="timeout", ambiguous=True),
    attempt=1,
    effect="write",
    idempotency_key="order-88142-charge",
    policy=Policy(max_attempts=4, max_total_wait=60),
)
if decision.retry:
    sleep(decision.delay)
    charge_again_with_the_same_key()
else:
    log(decision.report())   # why we stopped, in plain words
```

## How it decides

1. **Could waiting change the answer?** Timeouts, connection resets,
   408, 429 and the 5xx family are transient. 400, 401, 403, 404 and
   422 are permanent, because the request itself was refused. Anything
   unrecognised stops for a person. Guessing is how a strange failure
   becomes a loop.
2. **Is twice safe?** Reads are safe to repeat. A write that failed
   ambiguously, where the server may already have acted, is never
   retried without an idempotency key. That key is what lets the
   server say "I have seen this exact request" instead of charging
   again. A write that clearly never left the building can retry.
3. **Wait like you mean it.** The wait doubles each attempt, is
   capped, and carries full jitter, so a thousand clients do not all
   return in the same second and knock the service over again. A
   Retry-After header is respected, and capped too, so a silly header
   cannot park you for a day.
4. **Budgets end the argument.** A maximum number of attempts and a
   maximum total wait. When either is spent, Tavick stops and says
   which one ran out.

Every decision carries a stable code and a plain sentence, so the log
can answer "why did we retry that charge?" without archaeology.

## Honest limits

Tavick decides. It does not send requests, sleep, or check whether the
first charge landed. Your code still has to pass the same idempotency
key on every attempt, and the server still has to honour it. A key
that changes per attempt is decoration.

The status lists are a sensible default, not a law. Some APIs use 409
for "already exists", which can mean your first attempt worked. That
is exactly why unknown and permanent failures stop with a reason
instead of retrying on hope. Tune the lists to the API in front of
you, and write down why.

## What I learned

The dangerous retry is not the one that fails. It is the one that
succeeds at doing the thing a second time. Reliability work usually
asks "how do we try again?" The better first question is "what
happens if the first try already worked?" Once that question is
written down, the rest is arithmetic: which failures waiting fixes,
how long to wait, and when to stop.

## Tests

20 tests in `tests/test_tavick.py`, covering classification of
transient, permanent and unknown failures, the ambiguous write rule
with and without a key, reads retrying safely, the attempt budget,
backoff growth and its cap, jitter staying inside its ceiling,
Retry-After respected and capped, the total wait budget, the plan
respecting both budgets, invalid policies and inputs, and the four
demo scenes.
