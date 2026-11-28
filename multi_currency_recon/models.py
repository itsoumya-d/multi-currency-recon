"""Data models for multi-currency transactions and double-entry ledger entries."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional


@dataclass
class Transaction:
    """Financial transaction representation across banking or clearing corridors."""
    id: str
    account_id: str
    amount: float
    currency: str
    timestamp_iso: str
    counterparty_ref: Optional[str] = None
    fee: float = 0.0
    metadata: Dict[str, str] = field(default_factory=dict)

    def __post_init__(self):
        if not self.id:
            raise ValueError("Transaction ID cannot be empty")
        if not self.currency or len(self.currency) != 3:
            raise ValueError(f"Invalid currency code: {self.currency}. Must be 3-letter ISO code.")
        if self.fee < 0.0:
            raise ValueError("Transaction fee cannot be negative")
        try:
            datetime.fromisoformat(self.timestamp_iso)
        except Exception as e:
            raise ValueError(f"Malformed ISO timestamp: {self.timestamp_iso}") from e


@dataclass
class LedgerEntry:
    """Double-entry balanced book record."""
    entry_id: str
    account_id: str
    debit: float
    credit: float
    currency: str
    reference: str

    def __post_init__(self):
        if self.debit < 0.0 or self.credit < 0.0:
            raise ValueError("Debit and credit amounts must be non-negative")
        if (self.debit == 0.0 and self.credit == 0.0) or (self.debit > 0.0 and self.credit > 0.0):
            raise ValueError("Ledger entry must have either positive debit or credit, not both or neither")


@dataclass
class ReconciliationMatch:
    """Matched record pair with calculated FX spread and fee variance."""
    internal_tx_id: str
    external_tx_id: str
    currency: str
    variance: float
    status: str
    details: str


@dataclass
class ReconciliationReport:
    """Comprehensive settlement reconciliation report across multi-currency batches."""
    total_internal: int
    total_external: int
    matched_count: int
    discrepancy_count: int
    unmatched_internal: List[str]
    unmatched_external: List[str]
    total_variance: float
    precision: float
    discrepancy_rate: float
