import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from chunkwise import Index, chunk_text, estimate_tokens


def test_chunking_overlaps_and_labels():
    chunks = chunk_text("doc.txt", " ".join(f"w{i}" for i in range(100)), size=40, overlap=10)
    assert chunks[0].label == "doc.txt#1"
    assert len(chunks) >= 3


def test_search_returns_relevant_source_first():
    chunks = (chunk_text("delivery.txt", "Riders deliver parcels within ninety minutes in the city.")
              + chunk_text("vendor.txt", "Vendors provide menus, photos and opening hours."))
    results = Index(chunks).search("How fast do riders deliver parcels?")
    assert results and results[0][0].source == "delivery.txt"


def test_no_match_returns_nothing():
    chunks = chunk_text("a.txt", "Kitchens prepare food every morning.")
    assert Index(chunks).search("quantum satellite orbit") == []


def test_token_estimate():
    assert estimate_tokens("abcd" * 25) == 25
