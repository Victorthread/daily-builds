# Day 003: Ondrel

A small guard for text on its way to an AI model. It scans a prompt, a
retrieved document or a tool result before the model sees it, and gives a
plain verdict. Pass, redact, or block.

**The idea:** a document chatbot retrieves text and hands it to a model.
That text can carry three kinds of trouble. A secret someone pasted in. A
customer email or card number that never needed to travel. And an
instruction hidden inside the content, telling the model to ignore its
owner. Retrieved text is data. It is not an order. Ondrel makes that line
visible before the model ever reads a word.

## Run it

```bash
python3 ondrel.py examples/sample-input.txt
python3 ondrel.py examples/clean-input.txt
cat examples/sample-input.txt | python3 ondrel.py --json
```

No installs, no API key, no network. Python 3.10+ standard library only.
Every value in the examples is invented for the demo.

Exit codes let a pipeline gate on the verdict. Pass is 0, redact is 1 and
block is 2.

## What it looks for

1. **Secrets.** API key shapes, bearer tokens, private key blocks, password
   assignments and database connection strings. A secret that enters a
   prompt can leave in a log, a reply or a screenshot. Finding one blocks
   the text, and the report says to rotate it if it was real.
2. **Personal data shapes.** Email addresses and card numbers that pass the
   Luhn check, the checksum real card numbers carry. These are redacted so
   the work can continue without them. Ordinary order numbers are left
   alone.
3. **Instruction hijacks.** Phrases that try to override earlier
   instructions, reveal hidden instructions, claim an unrestricted role or
   send data out. Invisible characters are flagged and stripped too,
   because they can hide orders from a human reader while a model still
   receives them.

Findings are reported with masked previews. The report itself never repeats
a full secret.

## The honest limit

Ondrel matches shapes, not truth. It will miss a cleverly disguised secret
and it will occasionally flag innocent text that happens to look like an
attack. A pass means these shapes were not present. It is not proof of
safety. Pattern matching is one layer in a defence, alongside least access,
secret stores, human approval for risky actions and audit logs. It is never
the whole defence.

## Tests

```bash
python3 tests/test_ondrel.py
```

## What I learned

The boundary that matters in an AI system is not only who can log in. It is
what text the model is allowed to treat as an instruction. Secrets should
never enter a prompt at all. Personal data should travel only when the task
needs it. And anything retrieved from a document, a web page or a tool is
data from the outside world, however politely it is phrased. Guarding that
boundary in plain code, with a verdict a person can argue with, is where
AI security starts.
