import json
from datetime import datetime
import pytest
from multi_currency_recon import (
    LedgerEntry,
    ReconciliationEngine,
    Transaction,
    run_reconciliation_benchmark,
)


def test_normal_reconciliation_exact_match():
    engine = ReconciliationEngine(amount_tolerance=0.01, time_window_seconds=3600)
    int_txs = [
        Transaction(
            id="tx_1",
            account_id="acc_usd",
            amount=1000.0,
            currency="USD",
            timestamp_iso="2026-11-28T10:00:00",
            fee=5.0,
        )
    ]
    ext_txs = [
        Transaction(
            id="settle_1",
            account_id="clearing_usd",
            amount=995.0,
            currency="USD",
            timestamp_iso="2026-11-28T10:15:00",
        )
    ]
    report = engine.reconcile_batches(int_txs, ext_txs)
    assert report.total_internal == 1
    assert report.matched_count == 1
    assert report.discrepancy_count == 0
    assert report.precision == 1.0
    assert len(report.unmatched_internal) == 0


def test_empty_transactions_rejected():
    engine = ReconciliationEngine()
    report = engine.reconcile_batches([], [])
    assert report.total_internal == 0
    assert report.total_external == 0
    assert report.matched_count == 0
    assert report.precision == 1.0


def test_malformed_transaction_payload_invalid():
    # Empty ID raises ValueError
    with pytest.raises(ValueError, match="Transaction ID cannot be empty"):
        Transaction(id="", account_id="acc", amount=10.0, currency="USD", timestamp_iso="2026-11-28T10:00:00")

    # Invalid currency code
    with pytest.raises(ValueError, match="Invalid currency code"):
        Transaction(id="t1", account_id="acc", amount=10.0, currency="US", timestamp_iso="2026-11-28T10:00:00")

    # Malformed timestamp
    with pytest.raises(ValueError, match="Malformed ISO timestamp"):
        Transaction(id="t2", account_id="acc", amount=10.0, currency="USD", timestamp_iso="not-a-date")


def test_boundary_fx_tolerance_edge():
    # Exactly on boundary tolerance of 0.05
    engine = ReconciliationEngine(amount_tolerance=0.05, time_window_seconds=3600)
    int_tx = Transaction(id="i1", account_id="a1", amount=500.0, currency="EUR", timestamp_iso="2026-11-28T10:00:00", fee=0.0)
    ext_tx_boundary = Transaction(id="e1", account_id="c1", amount=500.05, currency="EUR", timestamp_iso="2026-11-28T10:05:00")

    rep = engine.reconcile_batches([int_tx], [ext_tx_boundary])
    assert rep.matched_count == 1
    assert rep.discrepancy_count == 0

    # Outside tolerance by 0.01 -> triggers discrepancy
    ext_tx_over = Transaction(id="e2", account_id="c1", amount=500.07, currency="EUR", timestamp_iso="2026-11-28T10:05:00")
    rep_over = engine.reconcile_batches([int_tx], [ext_tx_over])
    assert rep_over.discrepancy_count == 1


def test_missing_feed_file_raises_error(tmp_path):
    engine = ReconciliationEngine()
    missing_path = tmp_path / "absent_feed.json"
    with pytest.raises(FileNotFoundError, match="Clearing feed file not found"):
        engine.load_feed_file(missing_path)


def test_timeout_window_discrepancy_failure():
    # Transaction arrived 2 days later exceeding 1-day window
    engine = ReconciliationEngine(time_window_seconds=86400)
    int_tx = Transaction(id="i1", account_id="a1", amount=250.0, currency="GBP", timestamp_iso="2026-11-25T10:00:00")
    ext_tx_late = Transaction(id="e1", account_id="c1", amount=250.0, currency="GBP", timestamp_iso="2026-11-28T10:00:00")

    report = engine.reconcile_batches([int_tx], [ext_tx_late])
    # Fails window match and remains unmatched
    assert len(report.unmatched_internal) == 1
    assert "i1" in report.unmatched_internal


def test_double_entry_balance_invariant():
    # Invariant: debits must equal credits for book balance
    balanced_entries = [
        LedgerEntry(entry_id="e1", account_id="cash_usd", debit=1000.0, credit=0.0, currency="USD", reference="deposit"),
        LedgerEntry(entry_id="e2", account_id="liab_customer", debit=0.0, credit=1000.0, currency="USD", reference="deposit"),
    ]
    balanced, deb, cred = ReconciliationEngine.verify_ledger_parity(balanced_entries)
    assert balanced is True
    assert deb == pytest.approx(cred)

    unbalanced_entries = [
        LedgerEntry(entry_id="e3", account_id="cash_usd", debit=1000.0, credit=0.0, currency="USD", reference="leak"),
        LedgerEntry(entry_id="e4", account_id="liab_customer", debit=0.0, credit=950.0, currency="USD", reference="leak"),
    ]
    unbalanced, deb2, cred2 = ReconciliationEngine.verify_ledger_parity(unbalanced_entries)
    assert unbalanced is False


def test_benchmark_reduction_measurement():
    comp = run_reconciliation_benchmark(n=200)
    assert comp.total_test_transactions == 200
    assert comp.reduction_percentage > 25.0
    assert comp.calibrated_precision >= comp.baseline_precision
