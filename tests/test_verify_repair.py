"""Tests for rubric verification, mechanical repair loop, and JSONL ledger."""

import json
from pathlib import Path
import pytest

from multi_currency_recon import ReconciliationReport, load_rubric, repair, verify


def test_mechanical_faults_repair_and_pass(tmp_path: Path):
    broken = {
        "total_internal": "10",
        "total_external": 10,
        "matched_count": "10",
        "discrepancy_count": 0,
        "unmatched_internal": [],
        # missing unmatched_external
        "total_variance": "0.123456",
        "precision": 1.0005,  # slightly over 1.0000
        "discrepancy_rate": "0.0",
    }
    before = verify(broken)
    assert not before.passed
    assert before.score < 80

    ledger = tmp_path / "repair_ledger.jsonl"
    result = repair(broken, ledger_path=ledger)
    assert result.verification.passed
    assert result.verification.score == 100.0
    assert 1 <= result.rounds_run <= 3
    assert result.report["unmatched_external"] == []
    assert result.report["precision"] == 1.0
    assert result.report["total_variance"] == 0.1235
    lines = ledger.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == result.rounds_run


def test_non_mechanical_faults_reported_not_guessed(tmp_path: Path):
    faulty = {
        "total_internal": 10,
        "total_external": 10,
        "matched_count": 5,
        "discrepancy_count": 5,
        "unmatched_internal": ["T1", "T2", "T3", "T4", "T5"],
        "unmatched_external": ["E1", "E2", "E3", "E4", "E5"],
        "total_variance": 45.0,
        "precision": 0.5,
        "discrepancy_rate": 0.5,
    }
    ledger = tmp_path / "human_ledger.jsonl"
    result = repair(faulty, ledger_path=ledger)
    assert not result.verification.passed
    assert result.rounds_run == 0
    assert not ledger.exists()
    assert result.report["matched_count"] == 5
    assert result.report["total_variance"] == 45.0
    assert len(result.human_review_required) == 2


def test_empty_and_malformed_report_fails_cleanly(tmp_path: Path):
    with pytest.raises(ValueError, match="empty"):
        verify({})
    with pytest.raises(ValueError, match="ReconciliationReport or dict"):
        verify(["not", "a", "dict"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="max_rounds"):
        repair({"total_internal": 1}, ledger_path=tmp_path / "l.jsonl", max_rounds=0)


def test_missing_or_bad_rubric_raises_error(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_rubric(tmp_path / "missing_rubric.json")

    bad_rubric = tmp_path / "bad_rubric.json"
    bad_rubric.write_text(json.dumps({"checks": [{"id": "a", "weight": 40, "threshold": 1, "mechanical": True}]}), encoding="utf-8")
    with pytest.raises(ValueError, match="sum to 100"):
        load_rubric(bad_rubric)


def test_max_rounds_and_ledger_line_count_invariant(tmp_path: Path):
    # Has an unrepairable missing key ("unknown_type" style non-numeric string) plus valid other faults
    partial = {
        "total_internal": "invalid_num",
        "total_external": 10,
        "matched_count": 10,
        "discrepancy_count": 0,
        "unmatched_internal": [],
        "unmatched_external": [],
        "total_variance": 0.0,
        "precision": 1.0,
        "discrepancy_rate": 0.0,
    }
    ledger = tmp_path / "rounds.jsonl"
    result = repair(partial, ledger_path=ledger, max_rounds=2)
    assert not result.verification.passed
    assert result.rounds_run <= 2
    lines = ledger.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == result.rounds_run


def test_clean_report_scores_100_with_zero_repairs(tmp_path: Path):
    clean = ReconciliationReport(
        total_internal=10,
        total_external=10,
        matched_count=10,
        discrepancy_count=0,
        unmatched_internal=[],
        unmatched_external=[],
        total_variance=0.25,
        precision=1.0,
        discrepancy_rate=0.0,
    )
    ver = verify(clean)
    assert ver.passed
    assert ver.score == 100.0
    res = repair(clean, ledger_path=tmp_path / "unused.jsonl")
    assert res.rounds_run == 0
    assert res.fixes_applied == []
