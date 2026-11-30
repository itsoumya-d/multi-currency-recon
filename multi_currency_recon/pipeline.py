"""Asynchronous Batch Settlement Pipeline & SRE Reliability Monitor."""

from __future__ import annotations

from dataclasses import dataclass, field
import time
from typing import Dict, List, Optional

from .models import Transaction
from .reconciler import ReconciliationEngine


class CircuitBreakerOpenError(RuntimeError):
    """Raised when the downstream pipeline trips the error threshold circuit breaker."""
    pass


@dataclass(frozen=True)
class PipelineConfig:
    """Operational parameters for batch partition execution and SRE thresholds."""
    chunk_size: int = 50
    max_concurrency: int = 4
    slo_latency_target_ms: float = 250.0
    circuit_breaker_error_threshold: float = 0.25
    failure_cooloff_seconds: float = 30.0

    def __post_init__(self):
        if self.chunk_size <= 0:
            raise ValueError(f"chunk_size must be positive, got {self.chunk_size}")
        if self.max_concurrency <= 0:
            raise ValueError(f"max_concurrency must be positive, got {self.max_concurrency}")
        if self.slo_latency_target_ms <= 0.0:
            raise ValueError("slo_latency_target_ms must be positive")
        if not (0.0 < self.circuit_breaker_error_threshold <= 1.0):
            raise ValueError("circuit_breaker_error_threshold must be between 0.0 and 1.0")


@dataclass
class PartitionMetric:
    chunk_index: int
    item_count: int
    matched_count: int
    unmatched_count: int
    elapsed_ms: float
    status: str


@dataclass
class BatchPipelineResult:
    batch_id: str
    total_transactions: int
    processed_count: int
    matched_count: int
    unmatched_count: int
    discrepancy_count: int
    elapsed_ms: float
    p95_latency_ms: float
    error_rate: float
    circuit_breaker_status: str
    slo_met: bool
    partitions: List[PartitionMetric] = field(default_factory=list)


class BatchSettlementPipeline:
    """High-throughput partition pipeline with SLA latency monitoring and circuit breaker."""

    def __init__(self, config: Optional[PipelineConfig] = None):
        self.config = config or PipelineConfig()
        self._circuit_open = False
        self._last_trip_time: Optional[float] = None
        self._total_batches_processed = 0
        self._total_errors_recorded = 0

    @property
    def is_circuit_open(self) -> bool:
        if self._circuit_open and self._last_trip_time is not None:
            if time.time() - self._last_trip_time > self.config.failure_cooloff_seconds:
                self._circuit_open = False
                self._last_trip_time = None
        return self._circuit_open

    def trip_circuit_breaker(self):
        """Manually or automatically trip the circuit breaker into OPEN state."""
        self._circuit_open = True
        self._last_trip_time = time.time()

    def reset_circuit_breaker(self):
        """Reset circuit breaker to normal operational state."""
        self._circuit_open = False
        self._last_trip_time = None

    def partition_transactions(self, txs: List[Transaction]) -> List[List[Transaction]]:
        """Slice large volume lists into deterministic worker partition chunks."""
        if not txs:
            return []
        size = self.config.chunk_size
        return [txs[i:i + size] for i in range(0, len(txs), size)]

    def process_batch(
        self,
        batch_id: str,
        internal_txs: List[Transaction],
        external_txs: List[Transaction],
        rates: Dict[str, float],
        base_currency: str = "USD",
        simulate_dependency_failure: bool = False,
    ) -> BatchPipelineResult:
        """Execute partitioned batch settlement with SLO latency tracking and error budgeting."""
        if not batch_id or not batch_id.strip():
            raise ValueError("batch_id cannot be empty")
        if self.is_circuit_open:
            raise CircuitBreakerOpenError(
                f"Settlement pipeline circuit breaker is OPEN for batch '{batch_id}'"
            )
        if not internal_txs and not external_txs:
            raise ValueError("Cannot process completely empty batch with zero transactions")

        start_time = time.perf_counter()
        internal_chunks = self.partition_transactions(internal_txs)
        external_chunks = self.partition_transactions(external_txs)
        num_chunks = max(len(internal_chunks), len(external_chunks), 1)

        total_matched = 0
        total_unmatched = 0
        total_discrepant = 0
        partition_metrics: List[PartitionMetric] = []
        chunk_latencies: List[float] = []

        for i in range(num_chunks):
            chunk_start = time.perf_counter()
            sub_internal = internal_chunks[i] if i < len(internal_chunks) else []
            sub_external = external_chunks[i] if i < len(external_chunks) else []

            if simulate_dependency_failure:
                self._total_errors_recorded += 1
                self.trip_circuit_breaker()
                raise ConnectionError("Simulated downstream settlement clearing failure")

            engine = ReconciliationEngine(amount_tolerance=0.01)
            report = engine.reconcile_batches(sub_internal, sub_external)

            chunk_elapsed_ms = (time.perf_counter() - chunk_start) * 1000.0
            chunk_latencies.append(chunk_elapsed_ms)

            chunk_unmatched = len(report.unmatched_internal) + len(report.unmatched_external)
            total_matched += report.matched_count
            total_unmatched += chunk_unmatched
            total_discrepant += report.discrepancy_count

            partition_metrics.append(
                PartitionMetric(
                    chunk_index=i,
                    item_count=len(sub_internal) + len(sub_external),
                    matched_count=report.matched_count,
                    unmatched_count=chunk_unmatched,
                    elapsed_ms=round(chunk_elapsed_ms, 2),
                    status="SUCCESS",
                )
            )

        total_elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        sorted_latencies = sorted(chunk_latencies)
        p95_idx = int(0.95 * len(sorted_latencies)) if sorted_latencies else 0
        p95_latency = sorted_latencies[min(p95_idx, len(sorted_latencies) - 1)] if sorted_latencies else 0.0

        total_tx_count = len(internal_txs) + len(external_txs)
        processed = total_matched + total_unmatched + total_discrepant
        error_rate = (total_discrepant / processed) if processed > 0 else 0.0

        if error_rate > self.config.circuit_breaker_error_threshold:
            self.trip_circuit_breaker()

        slo_met = (
            total_elapsed_ms <= self.config.slo_latency_target_ms
            and not self.is_circuit_open
        )

        self._total_batches_processed += 1

        return BatchPipelineResult(
            batch_id=batch_id,
            total_transactions=total_tx_count,
            processed_count=processed,
            matched_count=total_matched,
            unmatched_count=total_unmatched,
            discrepancy_count=total_discrepant,
            elapsed_ms=round(total_elapsed_ms, 2),
            p95_latency_ms=round(p95_latency, 2),
            error_rate=round(error_rate, 4),
            circuit_breaker_status="OPEN" if self.is_circuit_open else "CLOSED",
            slo_met=slo_met,
            partitions=partition_metrics,
        )

    def get_health_metrics(self) -> Dict[str, object]:
        """Produce structured Prometheus/SRE compatible pipeline telemetry."""
        return {
            "circuit_breaker": "OPEN" if self.is_circuit_open else "CLOSED",
            "total_batches_processed": self._total_batches_processed,
            "total_errors_recorded": self._total_errors_recorded,
            "target_slo_ms": self.config.slo_latency_target_ms,
            "configured_chunk_size": self.config.chunk_size,
        }
