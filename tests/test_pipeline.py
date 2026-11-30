"""Tests for Asynchronous Batch Settlement Pipeline & SRE Reliability Monitor."""

import pytest

from multi_currency_recon import (
    BatchPipelineResult,
    BatchSettlementPipeline,
    CircuitBreakerOpenError,
    PipelineConfig,
    Transaction,
)


def _make_tx(tx_id: str, amount: float, currency: str = "USD") -> Transaction:
    return Transaction(
        id=tx_id,
        account_id="ACC-001",
        amount=amount,
        currency=currency,
        timestamp_iso="2026-11-30T10:00:00",
    )


def test_pipeline_normal_batch_processing():
    """Verify normal multi-chunk partitioned batch settlement and SLO calculations."""
    pipeline = BatchSettlementPipeline(PipelineConfig(chunk_size=2, slo_latency_target_ms=500.0))
    rates = {"USD": 1.0, "EUR": 1.08, "GBP": 1.25}

    internal = [_make_tx(f"tx-in-{i}", 100.0 * (i + 1), "USD") for i in range(5)]
    external = [_make_tx(f"tx-in-{i}", 100.0 * (i + 1), "USD") for i in range(5)]

    result = pipeline.process_batch("BATCH-2026-001", internal, external, rates)

    assert isinstance(result, BatchPipelineResult)
    assert result.batch_id == "BATCH-2026-001"
    assert result.total_transactions == 10
    assert result.matched_count == 5
    assert result.unmatched_count == 0
    assert result.discrepancy_count == 0
    assert result.circuit_breaker_status == "CLOSED"
    assert result.slo_met is True
    assert len(result.partitions) == 3


def test_pipeline_empty_batch_rejected():
    """Verify empty input batches are rejected with an explicit clear error."""
    pipeline = BatchSettlementPipeline()
    rates = {"USD": 1.0}

    with pytest.raises(ValueError, match="Cannot process completely empty batch"):
        pipeline.process_batch("BATCH-EMPTY", [], [], rates)

    with pytest.raises(ValueError, match="batch_id cannot be empty"):
        pipeline.process_batch("   ", [_make_tx("tx-1", 10.0)], [], rates)


def test_pipeline_malformed_config_rejected():
    """Verify malformed configuration parameters raise ValueError."""
    with pytest.raises(ValueError, match="chunk_size must be positive"):
        PipelineConfig(chunk_size=0)

    with pytest.raises(ValueError, match="max_concurrency must be positive"):
        PipelineConfig(max_concurrency=-1)

    with pytest.raises(ValueError, match="slo_latency_target_ms must be positive"):
        PipelineConfig(slo_latency_target_ms=-50.0)

    with pytest.raises(ValueError, match="circuit_breaker_error_threshold must be between 0.0 and 1.0"):
        PipelineConfig(circuit_breaker_error_threshold=1.5)


def test_pipeline_boundary_exact_chunk_size():
    """Verify volume matching exact partition chunk boundaries splits with zero remainder."""
    chunk_size = 4
    pipeline = BatchSettlementPipeline(PipelineConfig(chunk_size=chunk_size))
    rates = {"USD": 1.0}

    txs = [_make_tx(f"tx-{i}", 50.0) for i in range(chunk_size)]
    partitions = pipeline.partition_transactions(txs)

    assert len(partitions) == 1
    assert len(partitions[0]) == chunk_size

    # Exact multiple (8 items into 2 chunks of 4)
    txs_multiple = [_make_tx(f"tx-{i}", 50.0) for i in range(chunk_size * 2)]
    partitions_multiple = pipeline.partition_transactions(txs_multiple)
    assert len(partitions_multiple) == 2
    assert all(len(p) == chunk_size for p in partitions_multiple)


def test_pipeline_circuit_breaker_trips_on_error_spike():
    """Verify simulated downstream dependency failure trips circuit breaker and rejects traffic."""
    pipeline = BatchSettlementPipeline(PipelineConfig(failure_cooloff_seconds=10.0))
    rates = {"USD": 1.0}

    internal = [_make_tx("tx-fail-1", 100.0)]
    external = [_make_tx("tx-fail-1", 100.0)]

    with pytest.raises(ConnectionError, match="Simulated downstream settlement clearing failure"):
        pipeline.process_batch(
            "BATCH-ERR",
            internal,
            external,
            rates,
            simulate_dependency_failure=True,
        )

    assert pipeline.is_circuit_open is True

    # Subsequent call rejected immediately by circuit breaker
    with pytest.raises(CircuitBreakerOpenError, match="circuit breaker is OPEN"):
        pipeline.process_batch("BATCH-ERR-NEXT", internal, external, rates)


def test_pipeline_slo_integrity_invariant():
    """Verify strict mathematical item conservation property invariant across disparate inputs."""
    pipeline = BatchSettlementPipeline(PipelineConfig(chunk_size=3))
    rates = {"USD": 1.0, "EUR": 1.08}

    internal = [
        _make_tx("tx-match-1", 100.0, "USD"),
        _make_tx("tx-mismatch-1", 200.0, "USD"),
        _make_tx("tx-orphan-in", 300.0, "USD"),
    ]
    external = [
        _make_tx("tx-match-1", 100.0, "USD"),
        _make_tx("tx-mismatch-1", 205.0, "USD"),
        _make_tx("tx-orphan-out", 400.0, "USD"),
    ]

    result = pipeline.process_batch("BATCH-INVARIANT", internal, external, rates)

    # Invariant: processed count must always equal sum of matched, unmatched, and discrepancy counts
    assert result.processed_count == (
        result.matched_count + result.unmatched_count + result.discrepancy_count
    )
    health = pipeline.get_health_metrics()
    assert health["total_batches_processed"] == 1
    assert health["circuit_breaker"] == "CLOSED"
