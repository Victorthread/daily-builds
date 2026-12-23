# Verity Ledger

Tamper-evident receipts for commerce that runs on trust.

In markets where a screenshot can be edited and a receipt can be reprinted, the
hard question after every transaction is simple: can either side prove what
actually happened? Verity Ledger answers it without asking anyone to trust a
platform's database.

## How it works

1. Every event, an order placed, a payment confirmed, a delivery dispatched, a
   delivery received, becomes a receipt.
2. Each receipt is hash-chained to the one before it. Edit any record and
   every link after it breaks, at a known index.
3. Receipts are batched into a Merkle tree. Any single receipt can be proven
   with a short inclusion proof, without revealing the rest of the batch.
4. The batch Merkle root is signed as a checkpoint and anchored on a public
   blockchain. One small on-chain write proves thousands of off-chain receipts.

No token. No speculation. The chain is used for the one thing it is genuinely
best at: being a public, uneditable timestamp.

## Why it matters

Built for marketplaces like SHOVL (building materials) and VUZŌ (food
delivery), where buyers, sellers, riders and platforms dispute payments and
deliveries, and where escrow only works if the release conditions can be
proven to everyone. The same proof layer serves certificates, land and asset
records, supply chains and aid distribution.

## Run it

```bash
python3 verity.py          # demo: a full order lifecycle, then a tamper attempt
python3 -m pytest tests/   # 6 tests
```

Pure Python standard library. No dependencies.

## Roadmap

- Anchor checkpoints on Celo and other low-cost chains, with a public verifier page
- Ed25519 signatures per participant, so buyer, seller and rider each sign their step
- Escrow release rules evaluated against proven events, not platform claims
- Offline-first receipt capture for low-connectivity delivery points, synced and anchored later
- Open specification so any marketplace can verify receipts without this code

## Author

Victor Enwereuzor, cofounder of Signacode Solutions. DevOps and AI engineer,
micro1 certified Senior Full-Stack Software Engineer.
