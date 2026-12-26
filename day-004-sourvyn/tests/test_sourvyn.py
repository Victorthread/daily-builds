#!/usr/bin/env python3
"""Tests for Sourvyn. Run: python3 tests/test_sourvyn.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sourvyn import check, split_claims  # noqa: E402

failures = []


def expect(name, condition):
    print(("PASS " if condition else "FAIL ") + name)
    if not condition:
        failures.append(name)


SOURCES = [
    {"id": "refund-policy",
     "text": "Customers may request a refund within 30 days of delivery. "
             "Refunds are paid to the original payment method within 10 "
             "business days of approval. Opened hygiene products cannot "
             "be refunded."},
    {"id": "delivery-note",
     "text": "Standard delivery takes 3 to 5 business days."},
]

clean = check(SOURCES,
              "Customers may request a refund within 30 days of delivery "
              "[refund-policy]. Standard delivery takes 3 to 5 business "
              "days [delivery-note].")
expect("faithful cited answer is supported", clean.verdict == "supported")
expect("supported share is full", clean.score == 1.0)

invented_cite = check(SOURCES,
                      "Every customer receives a free lifetime warranty "
                      "[warranty-terms].")
expect("citation to a source never retrieved is unsupported",
       invented_cite.verdict == "unsupported")
expect("invented citation is named in the reasons",
       any("warranty-terms" in r for r in invented_cite.claims[0].reasons))

invented_number = check(SOURCES,
                        "Customers may request a refund within 90 days of "
                        "delivery [refund-policy].")
expect("number absent from the source is unsupported",
       invented_number.verdict == "unsupported")
expect("stray number is named",
       any("90" in r for r in invented_number.claims[0].reasons))

off_topic = check(SOURCES,
                  "The chief executive announced a merger with a rival "
                  "airline yesterday [refund-policy].")
expect("claim with no word overlap is unsupported",
       off_topic.claims[0].verdict == "unsupported")

uncited = check(SOURCES,
                "Customers may request a refund within 30 days of delivery.")
expect("uncited claim is never fully supported",
       uncited.claims[0].verdict == "weak" and uncited.verdict == "review")

negated = check(SOURCES,
                "Opened hygiene products can be refunded [refund-policy].")
expect("dropped negation is flagged for a human read",
       negated.claims[0].verdict in ("weak", "unsupported")
       and any("negation" in r for r in negated.claims[0].reasons))

mixed = check(SOURCES,
              "Customers may request a refund within 30 days of delivery "
              "[refund-policy]. Repairs are always free forever "
              "[repair-promise].")
expect("one bad claim sinks the answer verdict",
       mixed.verdict == "unsupported" and 0 < mixed.score < 1)

claims = split_claims("First claim here. [refund-policy] Second claim follows.")
expect("citation after a full stop stays with its claim",
       len(claims) == 2 and "refund-policy" in claims[0])

empty = check(SOURCES, "")
expect("empty answer asks for review, never passes",
       empty.verdict == "review" and empty.score == 0.0)

print()
if failures:
    print(f"{len(failures)} test(s) failed: {failures}")
    raise SystemExit(1)
print("All tests passed.")
