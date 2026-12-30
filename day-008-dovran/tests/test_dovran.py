import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from dovran import Policy, check, make_zip, safe_stored_name, sniff

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
PDF = b"%PDF-1.7\n" + b"body\n" * 4
EXE = b"MZ" + b"\x90" * 64


def test_sniff_reads_magic_bytes():
    assert sniff(PNG) == "png"
    assert sniff(PDF) == "pdf"
    assert sniff(EXE) == "exe"
    assert sniff(b"\xff\xd8\xff\xe0" + b"\x00" * 8) == "jpeg"
    assert sniff(b"GIF89a" + b"\x00" * 8) == "gif"
    assert sniff(b"\x7fELF" + b"\x00" * 8) == "elf"
    assert sniff(b"plain words here\n") == "text"
    assert sniff(b"<html><body>hi</body></html>") == "html"
    assert sniff(b"#!/bin/sh\necho hi\n") == "script"
    assert sniff(bytes(range(256))) == "unknown"


def test_honest_uploads_are_accepted():
    assert check("receipt.png", PNG).accepted
    assert check("invoice.pdf", PDF).accepted
    assert check("notes.txt", b"Budget agreed at 4000.\n").accepted
    assert check("photo.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 8).accepted


def test_program_wearing_a_pdf_name_is_refused():
    verdict = check("invoice.pdf", EXE)
    assert not verdict.accepted
    assert verdict.actual_kind == "exe"
    assert any("bytes are exe" in r for r in verdict.reasons)


def test_script_wearing_a_png_name_is_refused():
    verdict = check("photo.png", b"<script>alert(1)</script>")
    assert not verdict.accepted
    assert any("script tag" in r for r in verdict.reasons)


def test_mismatch_between_name_and_bytes_is_refused():
    verdict = check("report.pdf", PNG)
    assert not verdict.accepted
    assert any("name claims pdf but the bytes are png" in r
               for r in verdict.reasons)


def test_path_in_filename_is_refused():
    assert not check("../../etc/passwd.txt", b"root:x\n").accepted
    assert not check("folder/file.txt", b"hello\n").accepted
    assert not check("folder\\file.txt", b"hello\n").accepted


def test_hidden_and_null_byte_names_are_refused():
    assert not check(".htaccess", b"deny from all\n").accepted
    assert not check("file.txt\x00.exe", b"hello\n").accepted


def test_double_extension_hiding_a_program_is_refused():
    assert not check("holiday.jpg.exe", EXE).accepted
    assert not check("invoice.exe.pdf", EXE).accepted


def test_svg_with_event_handler_is_refused():
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"></svg>'
    verdict = check("logo.svg", svg)
    assert not verdict.accepted


def test_empty_and_oversized_files_are_refused():
    assert not check("empty.txt", b"").accepted
    small = Policy(max_bytes=10)
    assert not check("notes.txt", b"a much longer note\n", small).accepted


def test_unrecognised_extension_is_refused():
    assert not check("mystery.xyz", PNG).accepted
    assert not check("noextension", PNG).accepted


def test_kind_off_the_allowed_list_is_refused():
    policy = Policy(allowed_kinds=("pdf",))
    assert not check("receipt.png", PNG, policy).accepted
    assert check("invoice.pdf", PDF, policy).accepted


def test_clean_zip_is_accepted():
    data = make_zip({"readme.txt": "hello", "data.csv": "a,b\n1,2\n"})
    assert check("backup.zip", data).accepted


def test_zip_entry_climbing_out_is_refused():
    data = make_zip({"../../evil.txt": "climbed out"})
    verdict = check("backup.zip", data)
    assert not verdict.accepted
    assert any("climbs out" in r for r in verdict.reasons)


def test_zip_holding_a_program_is_refused():
    data = make_zip({"run.exe": EXE})
    assert not check("backup.zip", data).accepted


def test_zip_bomb_shape_is_refused():
    data = make_zip({"big.txt": "0" * 2_000_000})
    policy = Policy(max_zip_ratio=50, max_zip_uncompressed=1_000_000)
    assert not check("backup.zip", data, policy).accepted


def test_corrupt_zip_is_refused():
    assert not check("backup.zip", b"PK\x03\x04" + b"\xff" * 40).accepted


def test_php_inside_a_text_name_is_refused():
    verdict = check("notes.txt", b"<?php system($_GET['c']); ?>")
    assert not verdict.accepted


def test_stored_name_is_generated_not_the_users():
    verdict = check("My Holiday Photo (final).png", PNG)
    assert verdict.accepted
    assert verdict.stored_name.endswith(".png")
    assert "Holiday" not in verdict.stored_name
    assert "/" not in verdict.stored_name and ".." not in verdict.stored_name


def test_same_file_gets_the_same_stored_name():
    assert safe_stored_name(PNG, "png") == safe_stored_name(PNG, "png")
    assert safe_stored_name(PNG, "png") != safe_stored_name(PDF, "pdf")


def test_refused_uploads_get_no_stored_name():
    assert check("invoice.pdf", EXE).stored_name is None
