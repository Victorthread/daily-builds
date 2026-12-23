# Day 001 — Chunkwise

A tiny, dependency-free simulator of the retrieval half of a document chatbot
(RAG — retrieval-augmented generation).

**The idea:** do not paste every document into the AI with every question.
Collect the documents, split them into chunks, score the chunks against the
question, and hand the AI only the best pieces — with their sources.

## Run it

```bash
python3 chunkwise.py "What happens if a rider cannot reach the customer?"
python3 chunkwise.py "How are vendors paid?" --top-k 2
```

No installs, no API key. Python 3.10+ standard library only.

## What you will see

- How many chunks were indexed
- A token estimate for paste-everything vs retrieve-first
- The top matching chunks, each labelled with its source file

## How it works

1. **Chunk** — documents are split into overlapping word windows, so an idea
   is not cut in half at a boundary.
2. **Score** — TF-IDF gives rare, meaningful words more weight than common ones.
3. **Retrieve** — only the highest-scoring chunks come back.
4. **Refuse honestly** — if nothing matches, it returns nothing. A good
   chatbot should say "I don't know" instead of inventing an answer.

## Tests

```bash
python3 -m pytest -q   # or run the four test functions directly
```

## What I learned

Retrieval quality is decided before the AI ever speaks. Chunk size, overlap
and scoring quietly determine whether the answer can be right at all.
