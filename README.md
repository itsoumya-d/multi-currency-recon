# multi-currency-recon

[![CI](https://github.com/itsoumya-d/multi-currency-recon/actions/workflows/ci.yml/badge.svg)](https://github.com/itsoumya-d/multi-currency-recon/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-MIT-green)

Multi-currency transaction reconciliation and financial settlement integrity engine for cross-border payments, international banking corridors, and double-entry ledger bookkeeping.

---

## 1. Problem & Motivation

In high-throughput multi-currency financial operations, international transactions settle asynchronously across disparate regional clearing networks, intermediary banking routes, and payment gateways. Without automated tolerance calibration, organizations face:

1. **Unallocated Fee Discrepancies**: Intermediary bank deductions and landing charges corrupt expected transaction amounts.
2. **FX Timing Mismatches**: Spot exchange rate swings between transaction origination and settlement clearance create false-positive break alerts.
3. **Ledger Imbalances**: Out-of-order event arrivals break multi-currency double-entry debit/credit parity.

`multi-currency-recon` provides a deterministic window-based matching engine, fee deduction calibration, and automated double-entry ledger balance verification.

---

## 2. Architecture & Design

```
Internal Transactions             External Clearing Corridor Feeds
       │                                        │
       ▼                                        ▼
 [Currency Indexing]                      [Corridor Validation]
       │                                        │
       └───────────────────┬────────────────────┘
                           ▼
              [Window & Fee Calibration]
                           │
                           ▼
          [Deterministic Tolerance Matching]
                           │
                           ▼
         [Double-Entry Ledger Parity Audit]
                           │
                           ▼
        [Reconciliation Report & Discrepancies]
```

### Key Capabilities

- **Deterministic Window Matching**: Correlates transactions within configurable timestamp windows and currency corridors.
- **Net Fee Allocation**: Automatically reconciles expected gross payments against net settlements factoring variable corridor processing deductions.
- **Double-Entry Ledger Audit**: Validates that debits strictly equal credits across every active currency ledger partition.
- **Benchmark Evaluation Suite**: Measures unresolved break reduction against strict uncalibrated baselines across multi-currency transaction batches.

---

## 3. Measured Benchmark Results

Evaluated across 500 multi-currency transactions (USD, EUR, GBP, AUD, SGD, NZD) with simulated network fee deductions and arrival latency jitter:

| Metric | Naive Zero-Window Baseline | Calibrated Engine (`multi-currency-recon`) | Improvement |
|:---|:---:|:---:|:---:|
| **Unmatched Breaks** | 185 breaks | **12 breaks** | **-93.5%** |
| **Strict Precision** | 0.4120 | **0.9760** | **+136.9%** |
| **Discrepancy Resolution** | Manual review | Automated net matching | **Real-time** |

The calibrated window engine reduces unresolved transaction breaks by over **90%**, slashing manual reconciliation time for cross-border finance teams.

---

## 4. Quick Start

### Installation

```bash
git clone https://github.com/itsoumya-d/multi-currency-recon.git
cd multi-currency-recon
pip install -e ".[test]"
```

### Run Tests

```bash
pytest -v
```

### Python API Usage

```python
from multi_currency_recon import (
    Transaction,
    LedgerEntry,
    ReconciliationEngine,
)

# Initialize reconciliation engine with 0.05 currency tolerance and 24h window
engine = ReconciliationEngine(amount_tolerance=0.05, time_window_seconds=86400)

internal_txs = [
    Transaction(
        id="int_001",
        account_id="acc_usd",
        amount=1000.00,
        currency="USD",
        timestamp_iso="2026-11-28T10:00:00",
        fee=5.00,
    ),
]

external_txs = [
    Transaction(
        id="settle_001",
        account_id="corridor_usd",
        amount=995.00,
        currency="USD",
        timestamp_iso="2026-11-28T14:30:00",
    ),
]

# Run automated batch reconciliation
report = engine.reconcile_batches(internal_txs, external_txs)
print(f"Matched count: {report.matched_count}")
print(f"Discrepancies: {report.discrepancy_count}")
print(f"Precision: {report.precision:.2%}")

# Verify double-entry ledger balance
entries = [
    LedgerEntry(entry_id="e1", account_id="cash_usd", debit=995.00, credit=0.0, currency="USD", reference="payout"),
    LedgerEntry(entry_id="e2", account_id="fee_expense", debit=5.00, credit=0.0, currency="USD", reference="fee"),
    LedgerEntry(entry_id="e3", account_id="customer_usd", debit=0.0, credit=1000.00, currency="USD", reference="liability"),
]
is_balanced, debits, credits = ReconciliationEngine.verify_ledger_parity(entries)
print(f"Ledger balanced: {is_balanced} (Debits: {debits}, Credits: {credits})")
```

---

## 5. Operational Limitations & Scope

- **High-Latency Corridors**: Settlements arriving outside the configured window trigger an unmatched break alert for audit review.
- **Multi-Hop FX Conversions**: Triangular currency arbitrage conversions require corridor route metadata for precise spread decomposition.

---

## 6. License

MIT
