#!/usr/bin/env python3
"""Chunkwise: a tiny, dependency-free RAG retrieval simulator.

It shows the part of a document chatbot that happens *before* the AI answers:
collect documents -> split into chunks -> score chunks against a question ->
return only the best chunks, with sources. No API key, no black box.
"""
from __future__ import annotations

import argparse
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

WORD = re.compile(r"[a-z0-9']+")
STOP = {"the", "a", "an", "and", "or", "of", "to", "in", "is", "are", "for",
        "on", "with", "how", "what", "when", "where", "who", "why", "do",
        "does", "can", "i", "we", "you", "it", "this", "that"}


def words(text: str) -> list[str]:
    return [w for w in WORD.findall(text.lower()) if w not in STOP and len(w) > 2]


@dataclass
class Chunk:
    source: str
    index: int
    text: str

    @property
    def label(self) -> str:
        return f"{self.source}#{self.index}"


def chunk_text(source: str, text: str, size: int = 60, overlap: int = 12) -> list[Chunk]:
    """Split text into overlapping word windows so context is not cut in half."""
    tokens = text.split()
    if not tokens:
        return []
    step = max(1, size - overlap)
    chunks = []
    for i, start in enumerate(range(0, len(tokens), step)):
        piece = " ".join(tokens[start:start + size]).strip()
        if piece:
            chunks.append(Chunk(source, i + 1, piece))
        if start + size >= len(tokens):
            break
    return chunks


class Index:
    """TF-IDF index: rare, meaningful words count more than common ones."""

    def __init__(self, chunks: list[Chunk]):
        self.chunks = chunks
        self.term_counts = [Counter(words(c.text)) for c in chunks]
        doc_freq: Counter[str] = Counter()
        for counts in self.term_counts:
            doc_freq.update(counts.keys())
        n = max(1, len(chunks))
        self.idf = {t: math.log((n + 1) / (df + 1)) + 1.0 for t, df in doc_freq.items()}

    def search(self, query: str, top_k: int = 3) -> list[tuple[Chunk, float]]:
        q = Counter(words(query))
        scored = []
        for chunk, counts in zip(self.chunks, self.term_counts):
            score = sum(q[t] * (1 + math.log(counts[t])) * self.idf.get(t, 1.0)
                        for t in q if counts.get(t))
            if score > 0:
                scored.append((chunk, round(score, 3)))
        return sorted(scored, key=lambda x: x[1], reverse=True)[:top_k]


def estimate_tokens(text: str) -> int:
    """Rough rule of thumb: about 4 characters per token in English."""
    return max(1, round(len(text) / 4))


def load_documents(folder: Path) -> list[tuple[str, str]]:
    docs = []
    for path in sorted(folder.glob("*.txt")) + sorted(folder.glob("*.md")):
        docs.append((path.name, path.read_text(encoding="utf-8")))
    return docs


def main() -> None:
    parser = argparse.ArgumentParser(description="Ask your documents, retrieve only what matters.")
    parser.add_argument("question")
    parser.add_argument("--docs", default="sample_docs")
    parser.add_argument("--top-k", type=int, default=3)
    parser.add_argument("--chunk-size", type=int, default=60)
    args = parser.parse_args()

    documents = load_documents(Path(args.docs))
    if not documents:
        raise SystemExit(f"No .txt or .md documents found in {args.docs}")

    chunks = [c for name, text in documents for c in chunk_text(name, text, args.chunk_size)]
    results = Index(chunks).search(args.question, args.top_k)

    everything = "\n".join(text for _, text in documents)
    retrieved = "\n".join(c.text for c, _ in results)
    print(f"Documents: {len(documents)} | Chunks indexed: {len(chunks)}")
    print(f"Paste-everything approach: ~{estimate_tokens(everything):,} tokens per question")
    print(f"Retrieve-first approach:   ~{estimate_tokens(retrieved):,} tokens per question\n")
    if not results:
        print("No chunk matched. A good chatbot should say so instead of inventing an answer.")
        return
    for rank, (chunk, score) in enumerate(results, 1):
        print(f"{rank}. [{chunk.label}] score={score}\n   {chunk.text}\n")


if __name__ == "__main__":
    main()
