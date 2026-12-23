"""Verity Ledger: tamper-evident receipts for commerce that runs on trust.

Every order, payment and delivery event is hash-chained to the one before it.
Events are batched into a Merkle tree, so any single receipt can be proven
with a short inclusion proof, and the batch root can be anchored on a public
blockchain. Change one record after the fact and every hash after it breaks.

No token, no speculation. Just proof that what happened, happened.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time
from dataclasses import dataclass, field, asdict


def _hash(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def canonical(event: dict) -> str:
    return json.dumps(event, sort_keys=True, separators=(",", ":"))


@dataclass
class Receipt:
    index: int
    event: dict
    previous_hash: str
    timestamp: float = field(default_factory=time.time)

    @property
    def hash(self) -> str:
        body = f"{self.index}|{self.timestamp:.6f}|{self.previous_hash}|{canonical(self.event)}"
        return _hash(body)


class Ledger:
    """An append-only, hash-chained receipt ledger."""

    GENESIS = "0" * 64

    def __init__(self) -> None:
        self.receipts: list[Receipt] = []

    def append(self, event: dict) -> Receipt:
        previous = self.receipts[-1].hash if self.receipts else self.GENESIS
        receipt = Receipt(index=len(self.receipts), event=dict(event), previous_hash=previous)
        self.receipts.append(receipt)
        return receipt

    def verify(self) -> tuple[bool, int | None]:
        """Return (ok, first_bad_index). Recomputes every link."""
        previous = self.GENESIS
        for receipt in self.receipts:
            if receipt.previous_hash != previous:
                return False, receipt.index
            previous = receipt.hash
        return True, None

    def merkle_root(self) -> str:
        leaves = [r.hash for r in self.receipts]
        if not leaves:
            return self.GENESIS
        while len(leaves) > 1:
            if len(leaves) % 2:
                leaves.append(leaves[-1])
            leaves = [_hash(leaves[i] + leaves[i + 1]) for i in range(0, len(leaves), 2)]
        return leaves[0]

    def inclusion_proof(self, index: int) -> list[tuple[str, str]]:
        """Sibling hashes proving receipt `index` sits under the Merkle root."""
        leaves = [r.hash for r in self.receipts]
        proof: list[tuple[str, str]] = []
        position = index
        while len(leaves) > 1:
            if len(leaves) % 2:
                leaves.append(leaves[-1])
            sibling = position + 1 if position % 2 == 0 else position - 1
            side = "right" if position % 2 == 0 else "left"
            proof.append((side, leaves[sibling]))
            leaves = [_hash(leaves[i] + leaves[i + 1]) for i in range(0, len(leaves), 2)]
            position //= 2
        return proof

    def checkpoint(self, secret: bytes) -> dict:
        """A signed snapshot. Anchor `merkle_root` on-chain; keep this off-chain."""
        root = self.merkle_root()
        signature = hmac.new(secret, root.encode(), hashlib.sha256).hexdigest()
        return {
            "receipts": len(self.receipts),
            "merkle_root": root,
            "head_hash": self.receipts[-1].hash if self.receipts else self.GENESIS,
            "signature": signature,
        }

    def to_json(self) -> str:
        return json.dumps([asdict(r) for r in self.receipts], indent=2)


def verify_proof(receipt_hash: str, proof: list[tuple[str, str]], root: str) -> bool:
    current = receipt_hash
    for side, sibling in proof:
        current = _hash(current + sibling) if side == "right" else _hash(sibling + current)
    return current == root


def verify_checkpoint(checkpoint: dict, secret: bytes) -> bool:
    expected = hmac.new(secret, checkpoint["merkle_root"].encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, checkpoint["signature"])


if __name__ == "__main__":
    ledger = Ledger()
    ledger.append({"type": "order.placed", "order": "SHOVL-1001", "item": "cement x50", "amount_ngn": 425000})
    ledger.append({"type": "payment.confirmed", "order": "SHOVL-1001", "provider": "paystack", "reference": "ref_9f2"})
    ledger.append({"type": "delivery.dispatched", "order": "SHOVL-1001", "driver": "rider-7"})
    ledger.append({"type": "delivery.received", "order": "SHOVL-1001", "signed_by": "site-manager"})

    ok, bad = ledger.verify()
    print(f"chain valid: {ok} (first bad: {bad})")
    root = ledger.merkle_root()
    print(f"merkle root: {root}")
    proof = ledger.inclusion_proof(1)
    print(f"payment receipt proof valid: {verify_proof(ledger.receipts[1].hash, proof, root)}")
    checkpoint = ledger.checkpoint(secret=b"demo-secret-change-me")
    print(f"checkpoint: {json.dumps(checkpoint, indent=2)}")

    print("\nNow tamper with the payment amount, as a fraudster would:")
    ledger.receipts[1].event["amount_ngn"] = 1
    ok, bad = ledger.verify()
    print(f"chain valid: {ok} (first bad: {bad})")
