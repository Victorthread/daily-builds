Two charges of 79. One pair of boots. That support ticket writes itself.

Take it as an example. A customer checks out, the request times out, and nobody knows whether the card was charged. The code retries, because retrying feels like reliability. If the first attempt had already gone through, the retry is not a rescue. It is a second charge.

Here is a quieter example. A signup form sends an email address with no @ in it and gets a 422 back. The loop sends the same address again, then again. Nothing about waiting fixes that address. Three attempts, same refusal, wasted minutes in a queue somewhere.

And yet sometimes trying again is exactly right. A price lookup gets a 429 and a Retry-After header that says 12 seconds. Wait the 12 seconds. Ask again. That works, and refusing to retry there would be its own kind of stubborn.

So the question is never really "should we retry?" It is two smaller questions. Could waiting change the answer? And is doing this thing twice safe?

Tavick is the small guard I built to answer those two questions before a second attempt leaves the building.

It sorts failures first. Timeouts, connection resets, 429 and the 5xx family are temporary, so waiting might help. A 400, a 401, a 422 mean the request itself was refused, so sending it again unchanged just earns the same refusal. Anything it does not recognise stops for a person, because guessing is how a strange failure turns into a loop.

Then it asks about safety. Reading a price twice harms nobody. Charging a card twice does. So a write that failed ambiguously, where the server may already have acted, never retries without an idempotency key. That key is what lets the server recognise the second attempt as the same request instead of a new charge. No key, no retry. Check the record first.

When a retry is allowed, the wait doubles each time, stays under a cap, and carries jitter, so a thousand clients do not all come back in the same second and knock a recovering service over again. Retry-After is respected, and capped, so one silly header cannot park your code for a day. There is a budget of attempts and a budget of total waiting, and when either runs out, Tavick stops and says which one did.

Every decision comes back with a code and a plain sentence for the log. Why did we retry that charge? Why did we stop? The answer is written down at the moment of the decision, not reconstructed during an incident.

The honest limit is in the README. Tavick decides, it does not send requests or check whether the first charge landed. Your code still has to reuse the same key on every attempt, and the server still has to honour it. A fresh key per attempt is just decoration.

What stayed with me while building it: the dangerous retry is not the one that fails. It is the one that succeeds at doing the thing a second time. Before asking how to try again, ask what happens if the first try already worked.

Find the longest retry loop in your own codebase and ask it those two questions: github.com/Victorthread/daily-builds

#SoftwareDevelopment #Reliability #BuildInPublic
