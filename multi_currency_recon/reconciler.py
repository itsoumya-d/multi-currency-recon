"""Multi-currency reconciliation engine with fee allocation and ledger parity verification."""

import json
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from .models import (
    LedgerEntry,
    ReconciliationMatch,
    ReconciliationReport,
    Transaction,
)


class ReconciliationEngine:
    """Reconciles internal transactions against external clearing corridor feeds."""

    def __init__(
        self,
        amount_tolerance: float = 0.01,
        time_window_seconds: int = 86400,
    ):
        if amount_tolerance < 0.0:
            raise ValueError(f"Invalid amount_tolerance: {amount_tolerance}. Must be non-negative.")
        if time_window_seconds <= 0:
            raise ValueError("time_window_seconds must be strictly positive.")
        self.amount_tolerance = amount_tolerance
        self.time_window_seconds = time_window_seconds

    @staticmethod
    def verify_ledger_parity(entries: List[LedgerEntry]) -> Tuple[bool, float, float]:
        """Validates that total debits equal total credits across currency accounts."""
        if not entries:
            return True, 0.0, 0.0
        by_currency: Dict[str, Tuple[float, float]] = {}
        for e in entries:
            deb, cred = by_currency.get(e.currency, (0.0, 0.0))
            by_currency[e.currency] = (deb + e.debit, cred + e.credit)

        total_deb = sum(d for d, _ in by_currency.values())
        total_cred = sum(c for _, c in by_currency.values())

        # Each currency ledger must individually balance
        is_balanced = all(
            abs(deb - cred) < 1e-4
            for deb, cred in by_currency.values()
        )
        return is_balanced, round(total_deb, 4), round(total_cred, 4)

    def load_feed_file(self, path: Union[str, Path]) -> List[Transaction]:
        """Loads and parses transactions from a JSON clearing corridor feed."""
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Clearing feed file not found: {p}")
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            raise ValueError(f"Malformed clearing feed JSON: {e}") from e

        if not isinstance(raw, list):
            raise ValueError("Clearing feed must contain a JSON array of transactions")

        results = []
        for item in raw:
            results.append(
                Transaction(
                    id=str(item["id"]),
                    account_id=str(item["account_id"]),
                    amount=float(item["amount"]),
                    currency=str(item["currency"]),
                    timestamp_iso=str(item["timestamp_iso"]),
                    counterparty_ref=item.get("counterparty_ref"),
                    fee=float(item.get("fee", 0.0)),
                    metadata=item.get("metadata", {}),
                )
            )
        return results

    def reconcile_batches(
        self,
        internal_txs: List[Transaction],
        external_txs: List[Transaction],
    ) -> ReconciliationReport:
        """Executes window-based reconciliation matching across multi-currency transaction sets."""
        if not internal_txs and not external_txs:
            return ReconciliationReport(
                total_internal=0,
                total_external=0,
                matched_count=0,
                discrepancy_count=0,
                unmatched_internal=[],
                unmatched_external=[],
                total_variance=0.0,
                precision=1.0,
                discrepancy_rate=0.0,
            )

        matched_pairs: List[ReconciliationMatch] = []
        unmatched_ext = set(t.id for t in external_txs)
        unmatched_int: List[str] = []
        total_variance = 0.0
        discrepancies = 0

        # Build index of external transactions by currency
        ext_by_curr: Dict[str, List[Transaction]] = {}
        for ext in external_txs:
            ext_by_curr.setdefault(ext.currency, []).append(ext)

        for itx in internal_txs:
            candidates = ext_by_curr.get(itx.currency, [])
            best_match: Optional[Transaction] = None
            best_diff = float("inf")

            itx_dt = datetime.fromisoformat(itx.timestamp_iso)
            expected_net = itx.amount - itx.fee

            for etx in candidates:
                if etx.id not in unmatched_ext:
                    continue

                etx_dt = datetime.fromisoformat(etx.timestamp_iso)
                time_diff = abs((itx_dt - etx_dt).total_seconds())
                if time_diff > self.time_window_seconds:
                    continue

                # Variance between expected net amount and external settlement
                amt_diff = round(abs(expected_net - etx.amount), 6)
                if amt_diff < best_diff:
                    best_diff = amt_diff
                    best_match = etx

            if best_match is not None and best_diff <= (expected_net * 0.10 + self.amount_tolerance):
                unmatched_ext.remove(best_match.id)
                status = "MATCHED" if best_diff <= (self.amount_tolerance + 1e-5) else "DISCREPANCY"
                if status == "DISCREPANCY":
                    discrepancies += 1
                total_variance += best_diff

                matched_pairs.append(
                    ReconciliationMatch(
                        internal_tx_id=itx.id,
                        external_tx_id=best_match.id,
                        currency=itx.currency,
                        variance=round(best_diff, 4),
                        status=status,
                        details=(
                            f"Matched within {self.amount_tolerance} tolerance"
                            if status == "MATCHED" else
                            f"Variance {best_diff:.4f} exceeds strict tolerance {self.amount_tolerance}"
                        ),
                    )
                )
            else:
                unmatched_int.append(itx.id)

        total_matches = len(matched_pairs)
        strict_matches = sum(1 for m in matched_pairs if m.status == "MATCHED")
        precision = (strict_matches / max(1, total_matches)) if total_matches > 0 else 0.0
        discrepancy_rate = (discrepancies / max(1, total_matches)) if total_matches > 0 else 0.0

        return ReconciliationReport(
            total_internal=len(internal_txs),
            total_external=len(external_txs),
            matched_count=strict_matches,
            discrepancy_count=discrepancies,
            unmatched_internal=unmatched_int,
            unmatched_external=sorted(unmatched_ext),
            total_variance=round(total_variance, 4),
            precision=round(precision, 4),
            discrepancy_rate=round(discrepancy_rate, 4),
        )
