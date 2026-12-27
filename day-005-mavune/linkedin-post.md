Rate limits count requests. They do not count money.

One user asking a cheap question a thousand times and one user asking an expensive question a thousand times look identical to a rate limiter. They look very different on the invoice. The failure is usually quiet. A loop retries. A free user finds the expensive button. An agent wanders. The first warning is the bill.

Mavune is a small spend guard that checks before the model call, not after it.

Each user gets a daily budget, so one heavy user cannot spend the whole product allowance. The product gets a daily budget too, so even a day when everyone behaves has a ceiling. Bursts slow down with a requests per minute limit that says when to retry. One absurdly large request is refused outright. And at 80 percent of either budget the answer is still yes, but it warns plainly while there is time to act.

The detail I care about most is the reservation. Authorizing holds the estimated cost, so two calls in flight cannot spend the same remaining budget twice. When the call returns, the estimate is settled against the actual cost and the difference is freed or charged. Estimates are honest guesses. The system should treat them that way.

The honest limit is written in the README. This version keeps counters in one process, so production needs the same policy backed by shared storage. The policy is the portable part.

Cost is a safety property, not a billing detail. Checking after the call is accounting. Checking before it is protection.

Try it against a day of your own traffic and tell me where it would have said no: github.com/Victorthread/daily-builds

#AI #SoftwareEngineering #BuildInPublic
