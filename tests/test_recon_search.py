import json
from pathlib import Path
import pytest

from multi_currency_recon import Transaction
from multi_currency_recon.recon_search import (
    JudgedQuery,
    ReconQuery,
    ReconSearchIndex,
    evaluate_search_benchmark,
    load_judged_queries,
)


def _sample_transactions() -> list[Transaction]:
    return [
        Transaction("tx_stripe_usd_01", "merch_stripe_us", 1420.50, "USD", "2026-12-01T09:10:00", counterparty_ref="STRIPE*FEE#8842-PAYOUT", metadata={"corridor": "us_ach", "note": "saas subscription payout"}),
        Transaction("tx_adyen_eur_02", "merch_adyen_eu", 2890.00, "EUR", "2026-12-01T11:20:00", counterparty_ref="SEPA/ADYEN_INV-9041", metadata={"corridor": "eu_sepa", "note": "marketplace settlement"}),
        Transaction("tx_wise_gbp_03", "treasury_uk", 760.25, "GBP", "2026-12-01T14:05:00", counterparty_ref="FPS//WISE*LIQ_3319", metadata={"corridor": "uk_fps", "note": "contractor invoice"}),
        Transaction("tx_anz_aud_04", "clearing_au", 3150.00, "AUD", "2026-12-02T04:00:00", counterparty_ref="NPP-ANZ#5501_SETTLE", metadata={"corridor": "au_npp", "note": "annual enterprise license"}),
        Transaction("tx_dbs_sgd_05", "clearing_sg", 980.00, "SGD", "2026-12-02T07:30:00", counterparty_ref="FAST/DBS*CLOUD_7120", metadata={"corridor": "sg_fast", "note": "cloud compute bill"}),
        Transaction("tx_bnz_nzd_06", "clearing_nz", 540.75, "NZD", "2026-12-02T08:15:00", counterparty_ref="BNZ-WIRE#1189_REF", metadata={"corridor": "nz_local", "note": "payroll clearing"}),
        Transaction("tx_wise_usd_07", "merch_stripe_us", 410.00, "USD", "2026-12-03T10:00:00", counterparty_ref="ACH*REFUND#2204", metadata={"corridor": "us_ach", "note": "chargeback reversal"}),
        Transaction("tx_adyen_eur_08", "merch_adyen_eu", 125.00, "EUR", "2026-12-03T12:45:00", counterparty_ref="SEPA//FX_SPREAD-4490", metadata={"corridor": "eu_sepa", "note": "fx spread adjustment"}),
        Transaction("tx_hsbc_gbp_09", "treasury_uk", 4200.00, "GBP", "2026-12-04T09:00:00", counterparty_ref="CHAPS-HSBC#6631", metadata={"corridor": "uk_chaps", "note": "vendor retainer payout"}),
        Transaction("tx_chase_usd_10", "clearing_us", 8900.00, "USD", "2026-12-04T16:10:00", counterparty_ref="FEDWIRE/JPM*7745", metadata={"corridor": "us_wire", "note": "quarterly treasury sweep"}),
        Transaction("tx_sepa_eur_11", "clearing_eu", 640.40, "EUR", "2026-12-05T06:20:00", counterparty_ref="SEPA*MOLLIE#9902", metadata={"corridor": "eu_sepa", "note": "ecommerce merchant batch"}),
        Transaction("tx_stripe_usd_12", "clearing_us", 199.00, "USD", "2026-12-05T18:45:00", counterparty_ref="STRIPE#OVERAGE_5110", metadata={"corridor": "us_card", "note": "api usage overage fee"}),
    ]


def _judged_queries() -> list[JudgedQuery]:
    return [
        JudgedQuery("stripe payout 8842", ["tx_stripe_usd_01"], currency="USD"),
        JudgedQuery("adyen marketplace 9041", ["tx_adyen_eur_02"], currency="EUR"),
        JudgedQuery("wise contractor 3319", ["tx_wise_gbp_03"], currency="GBP"),
        JudgedQuery("anz enterprise license 5501", ["tx_anz_aud_04"], currency="AUD"),
        JudgedQuery("dbs cloud compute 7120", ["tx_dbs_sgd_05"], currency="SGD"),
        JudgedQuery("bnz payroll 1189", ["tx_bnz_nzd_06"], currency="NZD"),
        JudgedQuery("chargeback reversal 2204", ["tx_wise_usd_07"], currency="USD"),
        JudgedQuery("fx spread adjustment 4490", ["tx_adyen_eur_08"], currency="EUR"),
        JudgedQuery("hsbc vendor retainer 6631", ["tx_hsbc_gbp_09"], currency="GBP"),
        JudgedQuery("jpm quarterly treasury 7745", ["tx_chase_usd_10"], currency="USD"),
        JudgedQuery("mollie ecommerce batch 9902", ["tx_sepa_eur_11"], currency="EUR"),
        JudgedQuery("stripe api overage 5110", ["tx_stripe_usd_12"], currency="USD"),
    ]


def test_recon_search_normal_and_12_query_benchmark():
    txs = _sample_transactions()
    index = ReconSearchIndex(txs)
    hits = index.search(ReconQuery("SEPA // adyen 9041 settlement", currency="EUR", top_k=3))
    assert hits
    assert hits[0].transaction_id == "tx_adyen_eur_02"

    summary = evaluate_search_benchmark(txs, _judged_queries(), k=3)
    assert summary.queries_count == 12
    assert summary.index_recall_at_k > summary.naive_recall_at_k
    assert summary.index_mrr > summary.naive_mrr
    assert summary.index_recall_at_k == 1.0


def test_recon_search_empty_inputs_handled_and_rejected():
    empty_index = ReconSearchIndex([])
    assert empty_index.search("stripe") == []

    index = ReconSearchIndex(_sample_transactions())
    with pytest.raises(ValueError, match="Query string cannot be empty"):
        index.search("   ")
    with pytest.raises(ValueError, match="judged_queries cannot be empty"):
        evaluate_search_benchmark(_sample_transactions(), [])


def test_recon_search_malformed_query_params_rejected():
    index = ReconSearchIndex(_sample_transactions())
    with pytest.raises(ValueError, match="Invalid currency"):
        index.search(ReconQuery("stripe", currency="US"))
    with pytest.raises(ValueError, match="min_amount cannot exceed max_amount"):
        index.search(ReconQuery("stripe", min_amount=500.0, max_amount=100.0))
    with pytest.raises(ValueError, match="top_k must be strictly positive"):
        index.search(ReconQuery("stripe", top_k=0))


def test_recon_search_boundary_exact_amount_and_top_k_one():
    index = ReconSearchIndex(_sample_transactions())
    hits = index.search(ReconQuery("tx_stripe_usd_01", currency="usd", min_amount=1420.50, max_amount=1420.50, top_k=1))
    assert len(hits) == 1
    assert hits[0].transaction_id == "tx_stripe_usd_01"
    assert hits[0].currency == "USD"


def test_recon_search_dependency_missing_or_malformed_file(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        load_judged_queries(tmp_path / "missing_queries.json")

    bad_file = tmp_path / "bad_queries.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Malformed judged queries JSON"):
        load_judged_queries(bad_file)

    incomplete = tmp_path / "incomplete.json"
    incomplete.write_text(json.dumps([{"query": "stripe"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="expected_ids"):
        load_judged_queries(incomplete)


def test_recon_search_score_monotonicity_determinism_and_uniqueness():
    txs = _sample_transactions()
    index = ReconSearchIndex(txs)
    hits_a = index.search(ReconQuery("stripe settlement", top_k=10))
    hits_b = index.search(ReconQuery("stripe settlement", top_k=10))
    assert hits_a == hits_b
    assert len({h.transaction_id for h in hits_a}) == len(hits_a)
    for i in range(len(hits_a) - 1):
        assert hits_a[i].score >= hits_a[i + 1].score
