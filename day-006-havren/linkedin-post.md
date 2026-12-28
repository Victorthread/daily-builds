A webhook endpoint is a public door. Anyone can knock.

Payment providers knock to say an order was paid. Code hosts knock to say a build finished. Automation tools knock to say a form was filled. A stranger can knock with a message that looks exactly the same, and a handler that trusts the body because it arrived is trusting whoever sent it.

Havren is a small guard that checks the knock before the door opens.

The sender signs the timestamp, the event id and the raw body with a shared secret. The receiver recomputes the signature and compares it in constant time. Change one character of the body and the signature breaks. Change the timestamp or the event id and it breaks too.

Then freshness. A delivery signed an hour ago is refused, even with a perfect signature, because a perfect signature on an old message is a recording. Small clock drift is allowed. An hour is not drift.

Then replay. An event id that was already accepted is refused the second time. And the id is only remembered after every other check passes, so a forged delivery cannot poison the cache and block the real one when it arrives. That ordering detail is the part I care about most.

Secrets rotate too. Two can be active at once, so changing the secret does not create a window where genuine deliveries fail. Remove the old one and it stops working at once.

The honest limit is written in the README. The replay memory lives in one process, so production needs the same checks backed by shared storage. The checks are the portable part.

Arrival is not evidence. The signature proves the sender. The timestamp proves it is recent. The event id proves it is new. Each check answers a different question, and skipping any one leaves a different door open.

Try it against your own webhook handler and tell me which check yours is missing: github.com/Victorthread/daily-builds

#CyberSecurity #SoftwareEngineering #BuildInPublic
