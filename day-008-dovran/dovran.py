#!/usr/bin/env python3
"""Dovran: an upload guard that trusts bytes, not filenames.

A customer uploads invoice.pdf. The name says PDF. The first two bytes
say MZ, a Windows program wearing a PDF name. Another upload is called
photo.png and starts with a script tag. A third is a small zip that
expands into a gigabyte, or holds a file whose path climbs out of the
folder you unzip it into.

Dovran checks an upload before your app stores it. It reads the magic
bytes at the start of the file, compares them with the name the user
gave, scans for active content hiding inside, opens zip files in
memory to inspect what is really in there, and hands back a safe
stored name you generate, never the name the user sent.

Standard library only. No network.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

# Magic bytes: the first bytes of a file, written by the format itself.
# A user can rename a file in a second. Renaming does not change these.
MAGIC = [
    ("png", b"\x89PNG\r\n\x1a\n"),
    ("jpeg", b"\xff\xd8\xff"),
    ("gif", b"GIF87a"),
    ("gif", b"GIF89a"),
    ("pdf", b"%PDF-"),
    ("zip", b"PK\x03\x04"),
    ("zip", b"PK\x05\x06"),  # empty zip
    ("exe", b"MZ"),          # Windows program
    ("elf", b"\x7fELF"),     # Linux program
]

EXT_TO_KIND = {
    "png": "png", "jpg": "jpeg", "jpeg": "jpeg", "gif": "gif",
    "pdf": "pdf", "zip": "zip", "txt": "text", "csv": "text",
    "md": "text", "svg": "svg", "html": "html", "htm": "html",
    "exe": "exe", "dll": "exe", "sh": "script", "php": "script",
}

# Kinds that can run code or carry active content in a browser.
ACTIVE_KINDS = {"exe", "elf", "script", "html", "svg"}

# Byte patterns that should never sit inside an innocent upload.
ACTIVE_PATTERNS = [
    (b"<script", "script tag"),
    (b"<?php", "php code"),
    (b"#!/bin/", "shell script header"),
    (b"#!/usr/bin/", "shell script header"),
    (b"javascript:", "javascript link"),
    (b"onerror=", "inline event handler"),
    (b"onload=", "inline event handler"),
]

DOUBLE_EXT = re.compile(r"\.([a-z0-9]{2,5})\.([a-z0-9]{2,5})$", re.I)


@dataclass
class Policy:
    allowed_kinds: tuple = ("png", "jpeg", "gif", "pdf", "zip", "text")
    max_bytes: int = 10 * 1024 * 1024
    max_zip_entries: int = 200
    max_zip_uncompressed: int = 50 * 1024 * 1024
    max_zip_ratio: float = 100.0  # uncompressed / compressed


@dataclass
class Verdict:
    accepted: bool
    filename: str
    claimed_kind: str | None
    actual_kind: str
    size: int
    reasons: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    stored_name: str | None = None

    def to_dict(self):
        return {
            "accepted": self.accepted,
            "filename": self.filename,
            "claimed_kind": self.claimed_kind,
            "actual_kind": self.actual_kind,
            "size": self.size,
            "reasons": self.reasons,
            "warnings": self.warnings,
            "stored_name": self.stored_name,
        }


def sniff(data: bytes) -> str:
    """Name the file by its first bytes, not by what the user called it."""
    for kind, magic in MAGIC:
        if data.startswith(magic):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    head = data[:512].lstrip().lower()
    if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
        return "html"
    if head.startswith(b"<?xml") or head.startswith(b"<svg"):
        return "svg" if b"<svg" in data[:2048].lower() else "text"
    if head.startswith(b"#!"):
        return "script"
    # Plain text: decodes as utf-8 and carries no null bytes.
    try:
        sample = data[:4096]
        if b"\x00" not in sample:
            sample.decode("utf-8")
            return "text"
    except UnicodeDecodeError:
        pass
    return "unknown"


def claimed_kind(filename: str) -> str | None:
    name = filename.strip().lower()
    if "." not in name:
        return None
    ext = name.rsplit(".", 1)[1]
    return EXT_TO_KIND.get(ext)


def safe_stored_name(data: bytes, kind: str) -> str:
    """A name you generate. The user's name never reaches your disk.

    Hash of the contents plus the true extension. Same file, same name.
    No folders, no dot dot, no surprises for the filesystem or a browser.
    """
    ext = {"jpeg": "jpg", "text": "txt"}.get(kind, kind)
    return f"{hashlib.sha256(data).hexdigest()[:24]}.{ext}"


def check_zip(data: bytes, policy: Policy, verdict: Verdict) -> None:
    """Open the zip in memory and look at what is actually inside."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        verdict.reasons.append("zip file is corrupt or truncated")
        return
    entries = archive.infolist()
    if len(entries) > policy.max_zip_entries:
        verdict.reasons.append(
            f"zip holds {len(entries)} entries, over the limit of "
            f"{policy.max_zip_entries}")
    total_out = sum(e.file_size for e in entries)
    if total_out > policy.max_zip_uncompressed:
        verdict.reasons.append(
            f"zip expands to {total_out} bytes, over the limit of "
            f"{policy.max_zip_uncompressed}")
    if len(data) and total_out / max(len(data), 1) > policy.max_zip_ratio:
        verdict.reasons.append(
            "zip expands far beyond its uploaded size, the shape of a "
            "zip bomb")
    for entry in entries:
        name = entry.filename.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/"):
            verdict.reasons.append(
                f"zip entry path climbs out of its folder: {entry.filename}")
        inner = claimed_kind(name)
        if inner in ACTIVE_KINDS:
            verdict.reasons.append(
                f"zip holds an active file inside: {entry.filename}")


def check(filename: str, data: bytes, policy: Policy | None = None) -> Verdict:
    policy = policy or Policy()
    verdict = Verdict(
        accepted=False,
        filename=filename,
        claimed_kind=claimed_kind(filename),
        actual_kind=sniff(data),
        size=len(data),
    )

    # The name itself can be an attack.
    if "\x00" in filename:
        verdict.reasons.append("filename carries a null byte")
    if "/" in filename or "\\" in filename or ".." in filename:
        verdict.reasons.append("filename carries a path, not just a name")
    if filename.strip().startswith("."):
        verdict.reasons.append("filename is hidden, starting with a dot")
    double = DOUBLE_EXT.search(filename.strip().lower())
    if double and EXT_TO_KIND.get(double.group(1)) in ACTIVE_KINDS | {"exe"}:
        verdict.reasons.append(
            f"double extension hides the real type: {filename}")
    elif double and double.group(1) != double.group(2):
        verdict.warnings.append(
            f"two extensions in one name: {filename}")

    if not data:
        verdict.reasons.append("file is empty")
    if len(data) > policy.max_bytes:
        verdict.reasons.append(
            f"file is {len(data)} bytes, over the limit of {policy.max_bytes}")

    # The heart of it. What the bytes say against what the name claims.
    if verdict.actual_kind in ACTIVE_KINDS:
        verdict.reasons.append(
            f"the bytes are {verdict.actual_kind}, which can run or act, "
            f"whatever the name claims")
    if verdict.claimed_kind is None:
        verdict.reasons.append("filename has no recognised extension")
    elif verdict.claimed_kind != verdict.actual_kind:
        verdict.reasons.append(
            f"name claims {verdict.claimed_kind} but the bytes are "
            f"{verdict.actual_kind}")
    if verdict.actual_kind not in policy.allowed_kinds:
        verdict.reasons.append(
            f"{verdict.actual_kind} is not on the allowed list")
    if verdict.actual_kind == "unknown":
        verdict.reasons.append("file type cannot be identified from its bytes")

    lowered = data.lower()
    for pattern, label in ACTIVE_PATTERNS:
        if pattern in lowered:
            # A text file discussing code is not the same as code.
            if verdict.actual_kind == "text" and pattern == b"javascript:":
                verdict.warnings.append(f"mentions a {label}")
            else:
                verdict.reasons.append(f"active content inside: {label}")

    if verdict.actual_kind == "zip":
        check_zip(data, policy, verdict)

    # De-duplicate while keeping order, so reasons read cleanly.
    verdict.reasons = list(dict.fromkeys(verdict.reasons))
    verdict.warnings = list(dict.fromkeys(verdict.warnings))
    verdict.accepted = not verdict.reasons
    if verdict.accepted:
        verdict.stored_name = safe_stored_name(data, verdict.actual_kind)
    return verdict


def make_zip(entries: dict) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, content in entries.items():
            archive.writestr(name, content)
    return buffer.getvalue()


DEMO = [
    ("receipt.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64),
    ("invoice.pdf", b"%PDF-1.7\n" + b"1 0 obj\n" * 8),
    ("invoice.pdf", b"MZ" + b"\x90" * 128),
    ("photo.png", b"<script>alert(1)</script>"),
    ("notes.txt", "Meeting notes. Budget agreed at 4000.\n".encode()),
    ("../../etc/passwd.txt", b"root:x:0:0\n"),
    ("holiday.jpg.exe", b"MZ" + b"\x90" * 64),
    ("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg" '
                 b'onload="alert(1)"></svg>'),
    ("backup.zip", make_zip({"readme.txt": "hello", "data.csv": "a,b\n1,2\n"})),
    ("backup.zip", make_zip({"../../evil.txt": "climbed out"})),
    ("backup.zip", make_zip({"run.exe": b"MZ" + b"\x90" * 32})),
    ("big.pdf", b"%PDF-1.7\n" + b"x" * (11 * 1024 * 1024)),
]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="*", help="files to check")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)

    if args.files:
        verdicts = []
        for name in args.files:
            path = Path(name)
            verdicts.append(check(path.name, path.read_bytes()))
    else:
        verdicts = [check(name, data) for name, data in DEMO]

    if args.json:
        print(json.dumps([v.to_dict() for v in verdicts], indent=2))
    else:
        for v in verdicts:
            mark = "ACCEPT" if v.accepted else "REFUSE"
            print(f"{mark}  {v.filename}  name says {v.claimed_kind}, "
                  f"bytes say {v.actual_kind}, {v.size} bytes")
            for reason in v.reasons:
                print(f"        {reason}")
            for warning in v.warnings:
                print(f"        warning: {warning}")
            if v.stored_name:
                print(f"        store as {v.stored_name}")
    return 0 if all(v.accepted for v in verdicts) else 1


if __name__ == "__main__":
    sys.exit(main())
