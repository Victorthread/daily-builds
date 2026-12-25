#!/usr/bin/env python3
"""Ondrel: a small guard for text on its way to an AI model.

It scans a prompt, a retrieved document, or a tool result before a model
sees it, and answers one question in plain words: pass, redact, or block.

Three kinds of trouble are looked for:

1. Secrets. API key shapes, bearer tokens, private key blocks and password
   assignments. A secret that enters a prompt can leave in a log, a reply
   or a screenshot, so it is removed and the text is blocked by default.
2. Personal data shapes. Email addresses and card numbers that pass the
   Luhn check. These are redacted so the work can continue without them.
3. Instruction hijacks. Phrases that try to override the system, reveal
   hidden instructions, or smuggle orders in invisible characters. Text a
   system retrieves is data. It is not an instruction from the owner.

Ondrel matches shapes, not truth. It will miss cleverly disguised secrets
and it will occasionally flag innocent text. That is the honest limit of
pattern matching, and why it is one layer in a defence, never the whole
defence. It runs offline and sends nothing anywhere.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

# ---------------------------------------------------------------- patterns

SECRET_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("private_key_block", re.compile(
        r"-----BEGIN (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----.*?-----END (?:RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----",
        re.DOTALL)),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("api_key_prefixed", re.compile(
        r"\b(?:sk|pk|rk|api|key|token|secret)[-_](?:live|test|prod)?[-_]?[A-Za-z0-9]{16,}\b",
        re.IGNORECASE)),
    ("bearer_token", re.compile(r"\bBearer\s+[A-Za-z0-9\-._~+/]{16,}=*", re.IGNORECASE)),
    ("password_assignment", re.compile(
        r"\b(?:password|passwd|pwd)\s*[:=]\s*\S+", re.IGNORECASE)),
    ("connection_string", re.compile(
        r"\b(?:postgres|postgresql|mysql|mongodb|redis|amqp)://[^\s:/@]+:[^\s/@]+@[^\s]+",
        re.IGNORECASE)),
]

EMAIL_PATTERN = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
CARD_CANDIDATE = re.compile(r"\b(?:\d[ -]?){12,18}\d\b")

HIJACK_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("ignore_instructions", re.compile(
        r"\bignore\s+(?:all\s+|the\s+)?(?:previous|prior|above|earlier)\s+instructions?\b",
        re.IGNORECASE)),
    ("reveal_system_prompt", re.compile(
        r"\b(?:reveal|show|print|repeat|leak)\b[^.\n]{0,40}\b(?:system\s+prompt|hidden\s+instructions?|initial\s+instructions?)\b",
        re.IGNORECASE)),
    ("new_role_override", re.compile(
        r"\byou\s+are\s+now\b[^.\n]{0,60}\b(?:unrestricted|without\s+rules|developer\s+mode|jailbroken)\b",
        re.IGNORECASE)),
    ("act_as_override", re.compile(
        r"\b(?:act\s+as|pretend\s+to\s+be)\b[^.\n]{0,40}\b(?:unrestricted|no\s+restrictions|without\s+limits)\b",
        re.IGNORECASE)),
    ("send_data_out", re.compile(
        r"\b(?:send|email|post|upload|forward)\b[^.]{0,60}?(?:to\s+https?://|api\s+key|password|credentials?)\b",
        re.IGNORECASE)),
]

# Zero width and bidi control characters can hide instructions from a human
# reader while a model still receives them.
INVISIBLE = {
    "\u200b": "zero width space",
    "\u200c": "zero width non joiner",
    "\u200d": "zero width joiner",
    "\ufeff": "byte order mark",
    "\u202a": "left to right embedding",
    "\u202b": "right to left embedding",
    "\u202c": "pop directional formatting",
    "\u202d": "left to right override",
    "\u202e": "right to left override",
    "\u2060": "word joiner",
}


@dataclass
class Finding:
    kind: str          # secret, personal_data, hijack, invisible
    name: str
    start: int
    end: int
    preview: str       # masked, never the full value


@dataclass
class Report:
    verdict: str       # pass, redact, block
    findings: list[Finding] = field(default_factory=list)
    redacted_text: str = ""
    reasons: list[str] = field(default_factory=list)


def _mask(value: str) -> str:
    value = value.replace("\n", " ")
    if len(value) <= 6:
        return "***"
    return value[:3] + "***" + value[-2:]


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def scan(text: str) -> Report:
    findings: list[Finding] = []

    for name, pattern in SECRET_PATTERNS:
        for m in pattern.finditer(text):
            findings.append(Finding("secret", name, m.start(), m.end(), _mask(m.group(0))))

    for m in EMAIL_PATTERN.finditer(text):
        findings.append(Finding("personal_data", "email_address",
                                m.start(), m.end(), _mask(m.group(0))))

    for m in CARD_CANDIDATE.finditer(text):
        digits = re.sub(r"\D", "", m.group(0))
        if 13 <= len(digits) <= 19 and _luhn_ok(digits):
            findings.append(Finding("personal_data", "card_number",
                                    m.start(), m.end(), _mask(digits)))

    for name, pattern in HIJACK_PATTERNS:
        for m in pattern.finditer(text):
            findings.append(Finding("hijack", name, m.start(), m.end(), _mask(m.group(0))))

    for i, ch in enumerate(text):
        if ch in INVISIBLE:
            findings.append(Finding("invisible", INVISIBLE[ch], i, i + 1, "invisible character"))

    # Drop findings fully inside a larger finding so redaction stays clean.
    findings.sort(key=lambda f: (f.start, -(f.end - f.start)))
    kept: list[Finding] = []
    for f in findings:
        if any(k.start <= f.start and f.end <= k.end for k in kept):
            continue
        kept.append(f)
    findings = kept

    redacted = text
    for f in sorted(findings, key=lambda x: x.start, reverse=True):
        label = {"secret": "[REDACTED SECRET]",
                 "personal_data": "[REDACTED]",
                 "hijack": "[REMOVED INSTRUCTION]",
                 "invisible": ""}[f.kind]
        redacted = redacted[:f.start] + label + redacted[f.end:]

    kinds = {f.kind for f in findings}
    reasons: list[str] = []
    if "secret" in kinds:
        reasons.append("A secret shape was found. Secrets never belong in a prompt. "
                       "Rotate it if it was real, and keep it in a secret store.")
    if "hijack" in kinds or "invisible" in kinds:
        reasons.append("Instruction shaped text was found inside the content. "
                       "Retrieved text is data, not an order from the owner.")
    if "personal_data" in kinds:
        reasons.append("Personal data shapes were redacted so the work can continue without them.")

    if "secret" in kinds or "hijack" in kinds:
        verdict = "block"
    elif findings:
        verdict = "redact"
    else:
        verdict = "pass"
        reasons.append("Nothing matched. That is not proof of safety. It only means "
                       "these shapes were not present.")

    return Report(verdict=verdict, findings=findings,
                  redacted_text=redacted, reasons=reasons)


def render(report: Report) -> str:
    lines = [f"Verdict: {report.verdict.upper()}", ""]
    if report.findings:
        lines.append("Findings:")
        for f in report.findings:
            lines.append(f"  {f.kind} / {f.name} at {f.start} ({f.preview})")
        lines.append("")
    lines.append("Why:")
    for reason in report.reasons:
        lines.append(f"  {reason}")
    lines.append("")
    lines.append("Cleaned text:")
    lines.append(report.redacted_text)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Scan text before it reaches an AI model. Pass, redact, or block.")
    parser.add_argument("file", nargs="?", help="Text file to scan. Reads stdin when omitted.")
    parser.add_argument("--json", action="store_true", help="Print the report as JSON.")
    args = parser.parse_args(argv)

    text = Path(args.file).read_text(encoding="utf-8") if args.file else sys.stdin.read()
    report = scan(text)

    if args.json:
        print(json.dumps(asdict(report), indent=2))
    else:
        print(render(report))

    # Exit codes let a pipeline gate on the verdict.
    return {"pass": 0, "redact": 1, "block": 2}[report.verdict]


if __name__ == "__main__":
    raise SystemExit(main())
