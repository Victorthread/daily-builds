#!/usr/bin/env python3
"""Sourvyn: check whether an AI answer is actually supported by its sources.

A document chatbot retrieves passages, then a model writes an answer and
adds citations. The citations can look convincing while the claim beside
them says something the source never said. Sourvyn splits the answer into
claims (sentences) and checks each one against the source it cites:

* does the cited source exist at all?
* do the claim's key words actually appear in that source?
* does every number in the claim appear in that source?

It gives one verdict per claim and one for the answer. Supported, weak, or
unsupported. It is a smoke alarm, not a judge: word overlap cannot prove a
claim true, but a claim with no overlap, an invented number, or a citation
to a source that was never retrieved deserves a human look before anyone
relies on it.

Input is JSON: {"sources": [{"id": "...", "text": "..."}], "answer": "..."}
Citations in the answer look like [source-id].

Usage:
    python3 sourvyn.py examples/sample-answer.json
    cat examples/sample-answer.json | python3 sourvyn.py --json

Exit codes: 0 supported, 1 review (weak or uncited claims), 2 unsupported.
Standard library only. No network, no API key.
"""
import argparse
import json
import re
import sys
from dataclasses import dataclass, field

STOPWORDS = {
    "the", "a", "an", "and", "or", "but", "if", "then", "than", "that",
    "this", "these", "those", "is", "are", "was", "were", "be", "been",
    "being", "to", "of", "in", "on", "for", "with", "by", "at", "from",
    "as", "it", "its", "you", "your", "we", "our", "they", "their", "he",
    "she", "his", "her", "will", "would", "can", "could", "should", "may",
    "might", "must", "do", "does", "did", "have", "has", "had", "not",
    "no", "yes", "also", "into", "over", "under", "about", "after",
    "before", "when", "while", "who", "what", "which", "there", "here",
    "all", "any", "each", "per", "via",
}

CITATION = re.compile(r"\[([A-Za-z0-9][A-Za-z0-9._-]*)\]")
WORD = re.compile(r"[a-z][a-z']+")
NUMBER = re.compile(r"\d+(?:[.,]\d+)?%?")
SENTENCE = re.compile(r"[^.!?]+[.!?]?")
NEGATIONS = {"not", "no", "never", "cannot", "can't", "won't", "without",
             "none", "neither", "nor", "isn't", "aren't", "doesn't"}


def stem(word):
    """Crude suffix trim so 'refunds' and 'refund' count as the same word."""
    for suffix in ("ing", "edly", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def content_words(text):
    return {stem(w) for w in WORD.findall(text.lower())
            if w not in STOPWORDS and len(w) > 2}


def numbers(text):
    return {n.rstrip("%").replace(",", "") for n in NUMBER.findall(text)}


def split_claims(answer):
    """Split an answer into sentence sized claims, keeping citations."""
    claims = []
    # "Claim. [source] Next claim." puts the citation with its claim.
    answer = re.sub(r"\.\s*(\[[A-Za-z0-9][A-Za-z0-9._-]*\])\s+",
                    r" \1. ", answer.replace("\n", " "))
    for chunk in SENTENCE.findall(answer):
        text = chunk.strip()
        # A citation after the full stop belongs to the claim before it.
        if claims and CITATION.fullmatch(text.replace(" ", "")):
            claims[-1] = claims[-1] + " " + text
        elif len(content_words(CITATION.sub("", text))) >= 2:
            claims.append(text)
    return claims


@dataclass
class ClaimResult:
    claim: str
    citations: list
    verdict: str          # supported | weak | unsupported
    overlap: float        # share of claim key words found in cited sources
    reasons: list = field(default_factory=list)


@dataclass
class Report:
    claims: list
    verdict: str          # supported | review | unsupported
    score: float          # share of claims fully supported

    def to_dict(self):
        return {
            "verdict": self.verdict,
            "supported_share": round(self.score, 3),
            "claims": [
                {"claim": c.claim, "citations": c.citations,
                 "verdict": c.verdict, "overlap": round(c.overlap, 3),
                 "reasons": c.reasons}
                for c in self.claims
            ],
        }


def check(sources, answer):
    """sources: list of {"id", "text"} dicts. answer: string with [id] cites."""
    by_id = {s["id"]: s["text"] for s in sources}
    results = []

    for claim in split_claims(answer):
        citations = CITATION.findall(claim)
        plain = CITATION.sub("", claim).strip()
        words = content_words(plain)
        reasons = []

        invented = [c for c in citations if c not in by_id]
        if invented:
            reasons.append("cites a source that was never retrieved: "
                           + ", ".join(invented))
        cited_text = " ".join(by_id[c] for c in citations if c in by_id)

        if citations and cited_text:
            overlap = (len(words & content_words(cited_text)) / len(words)
                       if words else 0.0)
        elif citations:
            overlap = 0.0
        else:
            # Uncited: measure against everything retrieved, but it can
            # never count as fully supported. The reader cannot trace it.
            all_text = " ".join(by_id.values())
            overlap = (len(words & content_words(all_text)) / len(words)
                       if words else 0.0)
            reasons.append("no citation, so a reader cannot trace this claim")

        stray_numbers = numbers(plain) - numbers(cited_text or
                                                 " ".join(by_id.values()))
        if stray_numbers:
            reasons.append("number not found in the cited source: "
                           + ", ".join(sorted(stray_numbers)))

        # Compare negation only against the source sentence this claim
        # most resembles, not the whole source. A "cannot" three
        # sentences away says nothing about this claim.
        claim_neg = bool(set(WORD.findall(plain.lower())) & NEGATIONS)
        best_sentence, best_overlap = "", 0.0
        for sentence in SENTENCE.findall(cited_text):
            s_words = content_words(sentence)
            if words and s_words:
                share = len(words & s_words) / len(words)
                if share > best_overlap:
                    best_sentence, best_overlap = sentence, share
        source_neg = bool(set(WORD.findall(best_sentence.lower()))
                          & NEGATIONS)
        if best_overlap >= 0.5 and claim_neg != source_neg:
            reasons.append("negation differs from the source, read both "
                           "sentences side by side")

        if invented or stray_numbers or overlap < 0.35:
            verdict = "unsupported"
            if overlap < 0.35 and not invented:
                reasons.append("few of this claim's key words appear in "
                               "the cited source")
        elif not citations or overlap < 0.6 or reasons:
            verdict = "weak"
        else:
            verdict = "supported"

        results.append(ClaimResult(plain, citations, verdict,
                                   round(overlap, 3), reasons))

    if not results:
        return Report([], "review", 0.0)
    supported = sum(1 for c in results if c.verdict == "supported")
    score = supported / len(results)
    if any(c.verdict == "unsupported" for c in results):
        verdict = "unsupported"
    elif supported == len(results):
        verdict = "supported"
    else:
        verdict = "review"
    return Report(results, verdict, score)


def render(report):
    lines = [f"Verdict: {report.verdict.upper()}  "
             f"({report.score:.0%} of claims fully supported)", ""]
    for i, c in enumerate(report.claims, 1):
        cite = ", ".join(c.citations) if c.citations else "no citation"
        lines.append(f"{i}. [{c.verdict}] overlap {c.overlap:.0%}  ({cite})")
        lines.append(f"   {c.claim}")
        for reason in c.reasons:
            lines.append(f"   Why flagged: {reason}")
    lines.append("")
    lines.append("Word overlap is a smoke alarm, not proof. A supported "
                 "claim still deserves a read, and a flagged claim may be "
                 "a fair paraphrase. The point is knowing which claims "
                 "to read first.")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("path", nargs="?", help="JSON file, or stdin")
    parser.add_argument("--json", action="store_true", help="JSON report")
    args = parser.parse_args(argv)

    raw = open(args.path).read() if args.path else sys.stdin.read()
    data = json.loads(raw)
    report = check(data.get("sources", []), data.get("answer", ""))
    print(json.dumps(report.to_dict(), indent=2) if args.json
          else render(report))
    return {"supported": 0, "review": 1, "unsupported": 2}[report.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
