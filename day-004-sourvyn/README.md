# Day 004: Sourvyn

A small checker for a question every document chatbot should face. The
answer cites sources. Does the source actually say what the claim beside
the citation says?

**The idea:** retrieval brings back the right passages and the model
writes a fluent answer with neat citations. Fluency is not evidence. A
claim can carry a real citation and still invent a number, drop a "cannot",
or describe a policy the retrieved text never mentioned. Sourvyn splits
the answer into claims and checks each one against the source it cites,
then gives a plain verdict. Supported, review, or unsupported.

## Run it

```bash
python3 sourvyn.py examples/sample-answer.json
python3 sourvyn.py examples/clean-answer.json
cat examples/sample-answer.json | python3 sourvyn.py --json
```

Input is JSON with the retrieved `sources` (each with an `id` and `text`)
and the model `answer`, where citations look like `[refund-policy]`.
No installs, no API key, no network. Python 3.10+ standard library only.
Every value in the examples is invented for the demo.

Exit codes let a pipeline gate on the verdict. Supported is 0, review is
1 and unsupported is 2.

## What it checks, claim by claim

1. **The citation exists.** A citation pointing at a source that was never
   retrieved is the clearest hallucination signal there is.
2. **The words overlap.** The share of the claim's key words that appear
   in the cited source. A fair paraphrase keeps most of them. An invented
   claim usually keeps almost none.
3. **The numbers match.** Every number in the claim must appear in the
   cited source. "Within 90 days" beside a policy that says 30 is exactly
   the kind of confident error a reader will act on.
4. **The negation survives.** If the closest source sentence says
   "cannot" and the claim says "can", that claim goes to a human.
5. **Uncited claims are never fully supported.** They may be true, but a
   reader cannot trace them, so they stay in the review pile.

## The honest limit

Sourvyn measures word overlap, not truth. A clever paraphrase in fresh
vocabulary will score low, and a claim can reuse every word of a source
while twisting its meaning. A supported verdict is not proof. It is a
triage order. Read the flagged claims first, sample the supported ones,
and keep a person responsible for what ships. That is how evaluation
works at every scale. Cheap automatic checks catch the obvious failures
so human judgement spends its time where it matters.

## Tests

```bash
python3 tests/test_sourvyn.py
```

## What I learned

Chunkwise taught me how retrieval feeds an answer. Sourvyn taught me the
other half. The answer still has to be checked against what was
retrieved, claim by claim, because citations are decoration until someone
verifies them. The checks that matter most are embarrassingly simple.
Does the source exist. Do the words match. Do the numbers match. Did the
"not" survive. An AI system earns trust by making those questions cheap
to ask on every single answer, not by sounding confident.
