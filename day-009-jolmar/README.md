# Day 009: Jolmar

Pack a conversation into a context window on purpose, before the
window decides for you.

**The scene:** take an example support chat for a shoe shop. Early on,
the assistant offers a refund of 42 for order 88142, a scuffed left
shoe. Then the chat wanders. Delivery times to Leeds. The same shoe
in brown. Gift wrapping for a brother. Twenty minutes later the
customer comes back and asks for that refund, and how much it was.

Here is the quiet problem. A model does not remember the whole
conversation. It sees what you send this time, inside a fixed budget
of tokens, and that budget is called the context window. When the
history outgrows it, something has to leave. If nobody decides what
leaves, the oldest messages usually fall off first. In this example
the oldest messages are the order number and the refund promise. The
small talk survives. The promise does not. The model then answers
like a stranger, and the customer thinks the shop went back on its
word.

Jolmar is the small packer that makes that decision out loud.

## Run it

```bash
python3 jolmar.py
python3 jolmar.py --json
python3 jolmar.py --budget 200 --reserve 40
```

No installs, no network. Python 3.10+ standard library only. The demo
packs the shoe shop chat into a 240 token budget with 60 held back
for the reply. The system rules, the order number and the refund
promise stay. Four messages of small talk leave, and the report names
every one of them.

## Use it in code

```python
from jolmar import Message, pack

history = [
    Message("system", "You are a support assistant. Be brief."),
    Message("user", "Order 88142 arrived scuffed.", pinned=True),
    Message("assistant", "I can refund 42 within five days.", pinned=True),
    # ... the rest of the conversation ...
    Message("user", "I would like that refund, please."),
]

packed = pack(history, budget=8000, reserve_for_reply=1000)
send_to_model(packed.messages)
log(packed.report())   # what left, and why
```

## How it decides

1. **Rules and pinned facts never leave quietly.** System messages
   and anything you pin are mandatory. If they alone bust the budget,
   Jolmar refuses with an error that names them, instead of trimming
   your rules to make room for small talk. Shortening a rule should
   be a decision a person makes, not a side effect.
2. **The reply gets room first.** You reserve tokens for the answer
   before history is packed. A window filled to the brim with history
   leaves the model no space to speak.
3. **The newest question always stays.** Dropping the message being
   answered to preserve older chat would be packing, but not
   thinking. If it cannot fit after the mandatory messages, Jolmar
   refuses and says so.
4. **Newest turns fill what is left, oldest leave first.** A question
   and its answer travel together, so the model never reads an answer
   whose question was dropped. The original order is preserved.
5. **The gap is labelled.** Where messages were dropped, a short
   marker stands in their place: earlier messages were omitted, do
   not assume their contents. A model that knows there is a gap
   behaves better than one left to invent what filled it. The marker
   itself is budgeted, because a marker that overflows the window
   would be its own small joke.

## Honest limits

The token counter is an estimate. Real tokenisers differ by model,
and code, ids and numbers cost more than plain prose. Jolmar accepts
your own counter, so production code should pass the real tokeniser
for the model in use. The estimate errs on the high side for numbers
and long words, which is the safer direction.

Pinning is a judgement call Jolmar cannot make for you. Pin too
little and promises fall off. Pin everything and nothing fits, which
is why the refusal is loud. Summarising old turns instead of dropping
them is the natural next step, and it carries its own risk, because a
summary can quietly change a number. That is a build for another day.

## What I learned

Forgetting is not a model failure here. It is a packing decision
nobody made. The context window is a budget, and every budget needs
someone to say what is protected, what is reserved, and what leaves
first. Writing that down in about two hundred lines turned a vague
worry about memory into a report I can read: these messages stayed,
these left, this is why. A user complaining that the assistant forgot
the refund is really complaining that nobody packed the bag.

## Tests

18 tests in `tests/test_jolmar.py`, covering the token estimate,
everything fitting, pinned facts surviving while small talk leaves,
the budget and reserve never being exceeded, the latest message
staying, the omission marker and turning it off, questions and
answers travelling together, newest kept and oldest dropped, order
preserved, loud refusals when mandatory messages or the latest
message cannot fit, invalid budgets, a custom counter, the report
naming every drop, and empty history.
