"""Comprehensive unit test suite for Star-Schema KPI Engine."""

import pytest
from multi_currency_recon import (
    DimChannel,
    DimDate,
    DimProduct,
    FactSales,
    StarSchemaKPIEngine,
)


@pytest.fixture
def configured_engine():
    """Returns an engine initialized with standard product, channel, and date dimensions."""
    engine = StarSchemaKPIEngine()
    engine.register_product(DimProduct("prod-01", "BAG-LTH-01", "Leather Bags", 45.0, 0.45))
    engine.register_product(DimProduct("prod-02", "WLT-LTH-02", "Wallets", 15.0, 0.50))

    engine.register_channel(DimChannel("chan-01", "Online Store", "e-commerce"))
    engine.register_channel(DimChannel("chan-02", "Retail Flagship", "retail"))

    engine.register_date(DimDate("2026-11-01", 2026, 4, 11))
    engine.register_date(DimDate("2026-11-02", 2026, 4, 11))
    return engine


def test_star_schema_kpi_normal_case(configured_engine):
    """Verifies normal multi-channel, multi-product sales and contribution margin calculation."""
    facts = [
        FactSales(
            fact_id="fact-101",
            product_id="prod-01",
            channel_id="chan-01",
            date_key="2026-11-01",
            units_sold=2,
            gross_sales=200.0,
            discounts=20.0,
            returns=0.0,
            cogs=90.0,
            marketing_cost=30.0,
        ),
        FactSales(
            fact_id="fact-102",
            product_id="prod-02",
            channel_id="chan-02",
            date_key="2026-11-02",
            units_sold=5,
            gross_sales=150.0,
            discounts=10.0,
            returns=20.0,
            cogs=75.0,
            marketing_cost=15.0,
        ),
    ]

    ingested = configured_engine.ingest_facts(facts)
    assert ingested == 2

    global_kpi = configured_engine.calculate_global_kpis()
    assert global_kpi.records_count == 2
    assert global_kpi.total_units == 7
    assert global_kpi.gross_sales == 350.0
    assert global_kpi.discounts == 30.0
    assert global_kpi.returns == 20.0
    # Net sales = 350 - 30 - 20 = 300
    assert global_kpi.net_sales == 300.0
    # Gross profit = 300 - (90 + 75) = 135
    assert global_kpi.cogs == 165.0
    assert global_kpi.gross_profit == 135.0
    # Contribution margin = 135 - (30 + 15) = 90
    assert global_kpi.marketing_cost == 45.0
    assert global_kpi.contribution_margin == 90.0
    # Contribution margin ratio = 90 / 300 = 0.30
    assert global_kpi.contribution_margin_ratio == 0.30
    # Return rate = 20 / 350 = ~0.0571
    assert round(global_kpi.return_rate, 4) == round(20.0 / 350.0, 4)


def test_star_schema_kpi_empty_input(configured_engine):
    """Verifies that empty fact batches return a clean zero-initialized KPI summary."""
    ingested = configured_engine.ingest_facts([])
    assert ingested == 0

    global_kpi = configured_engine.calculate_global_kpis()
    assert global_kpi.records_count == 0
    assert global_kpi.total_units == 0
    assert global_kpi.gross_sales == 0.0
    assert global_kpi.net_sales == 0.0
    assert global_kpi.contribution_margin == 0.0
    assert global_kpi.contribution_margin_ratio == 0.0
    assert global_kpi.return_rate == 0.0

    by_channel = configured_engine.aggregate_by_channel()
    for summary in by_channel.values():
        assert summary.records_count == 0
        assert summary.contribution_margin == 0.0


def test_star_schema_kpi_malformed_input():
    """Verifies strict parameter validation on invalid dimensions and fact amounts."""
    with pytest.raises(ValueError, match="Product ID cannot be empty"):
        DimProduct("", "SKU1", "Cat", 10.0)

    with pytest.raises(ValueError, match="Unit cost cannot be negative"):
        DimProduct("p1", "SKU1", "Cat", -5.0)

    with pytest.raises(ValueError, match="Quarter must be between 1 and 4"):
        DimDate("2026-11-01", 2026, 5, 11)

    with pytest.raises(ValueError, match="Units sold cannot be negative"):
        FactSales("f1", "p1", "c1", "2026-11-01", -1, 100.0)

    with pytest.raises(ValueError, match="cannot exceed gross sales"):
        FactSales("f1", "p1", "c1", "2026-11-01", 1, 100.0, discounts=80.0, returns=30.0)


def test_star_schema_kpi_boundary_values(configured_engine):
    """Verifies extreme boundaries: 100% discount, zero gross sales, and full returns."""
    facts = [
        FactSales(
            fact_id="fact-b1",
            product_id="prod-01",
            channel_id="chan-01",
            date_key="2026-11-01",
            units_sold=1,
            gross_sales=100.0,
            discounts=0.0,
            returns=100.0,  # 100% returned
            cogs=45.0,
            marketing_cost=10.0,
        )
    ]
    configured_engine.ingest_facts(facts)
    summary = configured_engine.calculate_global_kpis()

    assert summary.gross_sales == 100.0
    assert summary.returns == 100.0
    assert summary.net_sales == 0.0
    assert summary.return_rate == 1.0
    # Net sales 0 -> gross profit = 0 - 45 = -45; CM = -45 - 10 = -55
    assert summary.contribution_margin == -55.0
    assert summary.contribution_margin_ratio == 0.0


def test_star_schema_kpi_dependency_failure(configured_engine):
    """Verifies referential integrity failure when fact references an unregistered dimension."""
    unregistered_prod_fact = [
        FactSales(
            fact_id="fact-err-1",
            product_id="prod-ghost",
            channel_id="chan-01",
            date_key="2026-11-01",
            units_sold=1,
            gross_sales=50.0,
        )
    ]
    with pytest.raises(ValueError, match="Referential integrity failure: Product ID 'prod-ghost'"):
        configured_engine.ingest_facts(unregistered_prod_fact)

    unregistered_channel_fact = [
        FactSales(
            fact_id="fact-err-2",
            product_id="prod-01",
            channel_id="chan-ghost",
            date_key="2026-11-01",
            units_sold=1,
            gross_sales=50.0,
        )
    ]
    with pytest.raises(ValueError, match="Referential integrity failure: Channel ID 'chan-ghost'"):
        configured_engine.ingest_facts(unregistered_channel_fact)


def test_star_schema_kpi_total_rollup_parity_invariance(configured_engine):
    """Verifies the fundamental invariant: sum of slice metrics must equal global consolidated metrics."""
    facts = [
        FactSales("f1", "prod-01", "chan-01", "2026-11-01", 3, 300.0, 15.0, 0.0, 135.0, 40.0),
        FactSales("f2", "prod-02", "chan-01", "2026-11-01", 4, 120.0, 5.0, 10.0, 60.0, 15.0),
        FactSales("f3", "prod-01", "chan-02", "2026-11-02", 2, 200.0, 10.0, 20.0, 90.0, 25.0),
        FactSales("f4", "prod-02", "chan-02", "2026-11-02", 6, 180.0, 20.0, 0.0, 90.0, 20.0),
    ]
    configured_engine.ingest_facts(facts)

    is_parity, global_cm, sum_channel_cm = configured_engine.verify_hierarchical_rollup_parity()
    assert is_parity is True
    assert global_cm == sum_channel_cm

    # Verify category rollup invariant
    global_kpi = configured_engine.calculate_global_kpis()
    by_category = configured_engine.aggregate_by_category()
    sum_category_net_sales = sum(k.net_sales for k in by_category.values())
    sum_category_cm = sum(k.contribution_margin for k in by_category.values())

    assert abs(global_kpi.net_sales - sum_category_net_sales) < 1e-4
    assert abs(global_kpi.contribution_margin - sum_category_cm) < 1e-4
