# Day 005: Mavune

A small spend guard for AI features. It answers one question before the
model call happens. Can we afford this request, from this user, today?

**The idea:** rate limits count requests. They do not count money. One
user asking a cheap question a thousand times and one user asking an
expensive question a thousand times look identical to a rate limiter.
They look very different on the invoice. The usual failure is quiet. A
loop retries, a free user finds the expensive button, an agent wanders,
and the first warning is the bill.

Mavune checks before the call, not after the bill arrives.

## Run it

```bash
python3 mavune.py examples/sample-day.json
cat examples/sample-day.json | python3 mavune.py --json
```

No installs, no API key, no network. Python 3.10+ standard library only.
Every name and number in the example is invented for the demo. Exit code
is 1 if any request in the simulation was blocked, so a pipeline can gate
on it.

## Use it in code

```python
from mavune import MavuneGuard, Policy

guard = MavuneGuard(Policy(
    user_daily_budget=1.00,      # per user, per day
    global_daily_budget=25.00,   # the whole product, per day
    max_requests_per_minute=20,  # burst control
    warn_at=0.8,                 # warn at 80 percent of a budget
    max_single_request=0.50,     # refuse one huge request outright
))

decision = guard.authorize(user_id, estimated_cost=0.04)
if not decision.allowed:
    return refuse(decision.reasons, decision.retry_after_seconds)

result = call_the_model()
guard.settle(decision.reservation_id, actual_cost=result.cost)
```

Costs are plain numbers in whatever unit the caller uses. Mavune does not
know your provider prices, so it never invents them. You pass the estimate
in, from your own token counts and your own price list.

## What it checks

1. **One request cannot be absurd.** An optional per request ceiling
   refuses a single estimate that should never have been asked.
2. **Bursts slow down.** A per user requests per minute limit catches
   loops and scripts, and the refusal says when to retry.
3. **Each user has a daily budget.** One heavy user cannot spend the
   product's whole allowance.
4. **The product has a daily budget too.** Even if every user stays
   inside their own limit, the day itself has a ceiling. That is the
   line between a bad day and a catastrophic one.
5. **Warning comes before the wall.** At 80 percent of either budget the
   answer is still yes, but it says so plainly, while there is time to
   act.
6. **Estimates are settled, not trusted.** Authorizing reserves the
   estimate, so two calls in flight cannot spend the same remaining
   budget twice. When the call returns, settling replaces the estimate
   with the actual cost and frees or charges the difference. If the call
   never happened, releasing gives the reservation back.

## The honest limit

This guard lives in one process memory. Restart it and the day resets.
Run several servers and each one keeps its own count, so the real limit
is the budget times the number of servers. That is fine for learning the
shape of the problem and for a single small deployment. Production needs
the same decisions backed by shared storage, with the reserve step made
atomic so two servers cannot both pass the same check. The policy is the
portable part. Where the counters live is the engineering.

It also cannot price a request for you. If your estimate is wrong by ten
times, Mavune will faithfully enforce the wrong number. Estimate from
real token counts, cap the output length you ask the model for, and
settle with actuals so drift shows up in the numbers instead of hiding.

## Tests

```bash
python3 tests/test_mavune.py
```

24 checks cover allowing, warning, per user and global blocking, burst
limits with retry times, the per request ceiling, settling, releasing,
the day rolling over, and bad inputs failing loudly.

## What I learned

Ondrel guarded what goes into a model. Sourvyn checked what comes out.
Mavune guards what it costs, and the lesson is that cost is a safety
property, not a billing detail. Checking after the call is accounting.
Checking before the call, with a reservation, is protection. The other
half of the lesson is the two budgets. A per user limit protects fairness.
A global limit protects survival. An AI feature needs both, because the
failure that hurts is rarely one user behaving badly. It is everyone,
or everything, at once.
