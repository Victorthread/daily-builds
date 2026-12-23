import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from verity import Ledger, verify_proof, verify_checkpoint


def sample() -> Ledger:
    ledger = Ledger()
    for i in range(7):
        ledger.append({"type": "order.placed", "order": f"ORD-{i}", "amount_ngn": 1000 * (i + 1)})
    return ledger


def test_chain_verifies():
    ok, bad = sample().verify()
    assert ok and bad is None


def test_tamper_breaks_chain_at_next_link():
    ledger = sample()
    ledger.receipts[2].event["amount_ngn"] = 1
    ok, bad = ledger.verify()
    assert not ok and bad == 3


def test_every_receipt_has_a_valid_inclusion_proof():
    ledger = sample()
    root = ledger.merkle_root()
    for receipt in ledger.receipts:
        assert verify_proof(receipt.hash, ledger.inclusion_proof(receipt.index), root)


def test_forged_receipt_fails_proof():
    ledger = sample()
    root = ledger.merkle_root()
    assert not verify_proof("f" * 64, ledger.inclusion_proof(0), root)


def test_checkpoint_signature():
    checkpoint = sample().checkpoint(secret=b"s3cret")
    assert verify_checkpoint(checkpoint, b"s3cret")
    assert not verify_checkpoint(checkpoint, b"wrong")
    checkpoint["merkle_root"] = "a" * 64
    assert not verify_checkpoint(checkpoint, b"s3cret")


def test_empty_ledger():
    ledger = Ledger()
    assert ledger.verify() == (True, None)
    assert ledger.merkle_root() == Ledger.GENESIS
