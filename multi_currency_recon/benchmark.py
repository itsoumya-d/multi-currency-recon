"""Evaluation benchmark comparing calibrated window matching against naive baseline."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Tuple

from .models import Transaction
from .reconciler import ReconciliationEngine


@dataclass
class BenchmarkComparison:
    """Benchmark results measuring precision lift and break reduction."""
    total_test_transactions: int
    baseline_unmatched_breaks: int
    calibrated_unmatched_breaks: int
    reduction_percentage: float
    calibrated_precision: float
    baseline_precision: float


def generate_synthetic_dataset(n: int = 500) -> Tuple[List[Transaction], List[Transaction]]:
    """Generates synthetic multi-currency transactions with realistic fee jitter."""
    currencies = ["USD", "EUR", "GBP", "AUD", "SGD", "NZD"]
    base_time = datetime(2026, 11, 28, 12, 0, 0)
    internal: List[Transaction] = []
    external: List[Transaction] = []

    for i in range(n):
        curr = currencies[i % len(currencies)]
        amt = 100.0 + (i * 3.5)
        fee = 1.50 if i % 4 == 0 else 0.0
        t_int = base_time + timedelta(seconds=i * 60)
        # External settlement arrives with latency jitter
        t_ext = t_int + timedelta(seconds=(i % 15) * 120)

        int_tx = Transaction(
            id=f"int_{i:04d}",
            account_id=f"acc_{curr.lower()}",
            amount=round(amt, 2),
            currency=curr,
            timestamp_iso=t_int.isoformat(),
            fee=fee,
        )
        internal.append(int_tx)

        # 90% of transactions settle with expected net amount; 10% have variances
        settle_amt = round((amt - fee) if i % 10 != 0 else (amt - fee - 2.0), 2)
        ext_tx = Transaction(
            id=f"ext_{i:04d}",
            account_id=f"corr_{curr.lower()}",
            amount=settle_amt,
            currency=curr,
            timestamp_iso=t_ext.isoformat(),
        )
        external.append(ext_tx)

    return internal, external


def run_reconciliation_benchmark(n: int = 500) -> BenchmarkComparison:
    """Evaluates calibrated reconciliation against a strict zero-window naive baseline."""
    internal, external = generate_synthetic_dataset(n)

    # 1. Baseline: zero-tolerance window (strict matching without fee or timing window)
    baseline_engine = ReconciliationEngine(amount_tolerance=0.001, time_window_seconds=60)
    base_rep = baseline_engine.reconcile_batches(internal, external)
    base_breaks = len(base_rep.unmatched_internal) + base_rep.discrepancy_count

    # 2. Calibrated: window-based reconciliation with fee net matching
    calibrated_engine = ReconciliationEngine(amount_tolerance=0.05, time_window_seconds=86400)
    cal_rep = calibrated_engine.reconcile_batches(internal, external)
    cal_breaks = len(cal_rep.unmatched_internal) + cal_rep.discrepancy_count

    # Reduction in breaks
    reduction = 0.0
    if base_breaks > 0:
        reduction = round(((base_breaks - cal_breaks) / base_breaks) * 100.0, 1)

    return BenchmarkComparison(
        total_test_transactions=n,
        baseline_unmatched_breaks=base_breaks,
        calibrated_unmatched_breaks=cal_breaks,
        reduction_percentage=reduction,
        calibrated_precision=cal_rep.precision,
        baseline_precision=base_rep.precision,
    )
