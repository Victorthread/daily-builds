# Day 002: ReadyCheck

A small agent readiness audit tool. It scores candidate workflows before
anyone builds an agent for them, and says plainly which one deserves to go
first and which ones should wait.

**The idea:** most agent projects do not fail because the model is weak.
They fail because the workflow was never ready. The data is scattered, there
are no test cases with known right answers, or the decision is too risky to
hand to software. ReadyCheck makes those blockers visible before money is
spent building the wrong thing.

## Run it

```bash
python3 readycheck.py examples/sample-workflows.json
python3 readycheck.py examples/sample-workflows.json --markdown
```

No installs, no API key. Python 3.10+ standard library only. The sample is
illustrative. No real company, people or results are shown.

## The five questions

Each workflow is scored from 1 to 5 by people who know the work.

1. **Pain.** How many skilled hours does it eat each week?
2. **Pattern.** How predictable are the inputs and the correct outcome?
3. **Data.** Are the records clean, reachable and permissioned?
4. **Evals.** Can we build test cases with known right answers?
5. **Risk.** What happens if the agent is wrong? Here 5 means severe harm.

## How the verdict works

- **Build first** needs real pain, a strong pattern and strong evals. A high
  average alone is not enough.
- **Wait** when the data is not ready or there is no way to prove the agent
  works. Pain does not override those gates.
- **Do not automate the decision** when risk is severe and no person approves
  the outcome. The assisted version may still work. The agent prepares and
  routes, and a named person decides.
- Every verdict carries guardrails: least access, an audit log, a kill switch
  and a way back to the manual process.

The tool does not invent the scores. It makes human judgement visible,
comparable and open to argument. That is what an audit is for.

## Tests

```bash
python3 tests/test_readycheck.py
```

## What I learned

Readiness is decided before the agent is built. Pain tells you a win is worth
having. Pattern, data and evals tell you whether the win is possible. Risk
tells you where a person must stay in charge. Saying wait is a valid audit
result, and it is cheaper than a failed launch.
