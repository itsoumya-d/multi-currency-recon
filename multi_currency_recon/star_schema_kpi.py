"""Star-schema dimensional modeling and analytical KPI aggregation engine."""

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Set, Tuple


@dataclass(frozen=True)
class DimProduct:
    """Product dimension entity in star-schema."""
    product_id: str
    sku: str
    category: str
    unit_cost: float
    target_margin: float = 0.40

    def __post_init__(self):
        if not self.product_id or not self.product_id.strip():
            raise ValueError("Product ID cannot be empty")
        if not self.sku or not self.sku.strip():
            raise ValueError("Product SKU cannot be empty")
        if not self.category or not self.category.strip():
            raise ValueError("Product category cannot be empty")
        if self.unit_cost < 0.0:
            raise ValueError(f"Unit cost cannot be negative: {self.unit_cost}")
        if self.target_margin < 0.0 or self.target_margin > 1.0:
            raise ValueError(f"Target margin must be between 0.0 and 1.0: {self.target_margin}")


@dataclass(frozen=True)
class DimChannel:
    """Sales channel dimension entity."""
    channel_id: str
    name: str
    channel_type: str  # e.g., "e-commerce", "retail", "marketplace", "b2b"

    def __post_init__(self):
        if not self.channel_id or not self.channel_id.strip():
            raise ValueError("Channel ID cannot be empty")
        if not self.name or not self.name.strip():
            raise ValueError("Channel name cannot be empty")
        if not self.channel_type or not self.channel_type.strip():
            raise ValueError("Channel type cannot be empty")


@dataclass(frozen=True)
class DimDate:
    """Temporal dimension entity."""
    date_key: str  # YYYY-MM-DD
    year: int
    quarter: int
    month: int

    def __post_init__(self):
        if not self.date_key or len(self.date_key) != 10:
            raise ValueError(f"Invalid date_key format: '{self.date_key}'. Expected YYYY-MM-DD.")
        if self.quarter < 1 or self.quarter > 4:
            raise ValueError(f"Quarter must be between 1 and 4: {self.quarter}")
        if self.month < 1 or self.month > 12:
            raise ValueError(f"Month must be between 1 and 12: {self.month}")


@dataclass
class FactSales:
    """Transactional sales fact record in star-schema."""
    fact_id: str
    product_id: str
    channel_id: str
    date_key: str
    units_sold: int
    gross_sales: float
    discounts: float = 0.0
    returns: float = 0.0
    cogs: float = 0.0
    marketing_cost: float = 0.0

    def __post_init__(self):
        if not self.fact_id or not self.fact_id.strip():
            raise ValueError("Fact ID cannot be empty")
        if not self.product_id or not self.product_id.strip():
            raise ValueError("Product ID cannot be empty")
        if not self.channel_id or not self.channel_id.strip():
            raise ValueError("Channel ID cannot be empty")
        if not self.date_key or not self.date_key.strip():
            raise ValueError("Date key cannot be empty")
        if self.units_sold < 0:
            raise ValueError(f"Units sold cannot be negative: {self.units_sold}")
        if self.gross_sales < 0.0:
            raise ValueError(f"Gross sales cannot be negative: {self.gross_sales}")
        if self.discounts < 0.0:
            raise ValueError(f"Discounts cannot be negative: {self.discounts}")
        if self.returns < 0.0:
            raise ValueError(f"Returns cannot be negative: {self.returns}")
        if self.cogs < 0.0:
            raise ValueError(f"COGS cannot be negative: {self.cogs}")
        if self.marketing_cost < 0.0:
            raise ValueError(f"Marketing cost cannot be negative: {self.marketing_cost}")
        if self.discounts + self.returns > self.gross_sales + 1e-6:
            raise ValueError(
                f"Combined discounts ({self.discounts}) and returns ({self.returns}) "
                f"cannot exceed gross sales ({self.gross_sales})"
            )


@dataclass
class KPISummary:
    """Aggregated analytical KPI measures."""
    records_count: int
    total_units: int
    gross_sales: float
    discounts: float
    returns: float
    net_sales: float
    cogs: float
    gross_profit: float
    marketing_cost: float
    contribution_margin: float
    contribution_margin_ratio: float
    return_rate: float


class StarSchemaKPIEngine:
    """Dimensional star-schema processor and multi-level analytical KPI engine."""

    def __init__(self):
        self._products: Dict[str, DimProduct] = {}
        self._channels: Dict[str, DimChannel] = {}
        self._dates: Dict[str, DimDate] = {}
        self._facts: List[FactSales] = []

    def register_product(self, product: DimProduct) -> None:
        """Registers a product dimension entity."""
        if product.product_id in self._products:
            raise ValueError(f"Product ID '{product.product_id}' is already registered")
        self._products[product.product_id] = product

    def register_channel(self, channel: DimChannel) -> None:
        """Registers a channel dimension entity."""
        if channel.channel_id in self._channels:
            raise ValueError(f"Channel ID '{channel.channel_id}' is already registered")
        self._channels[channel.channel_id] = channel

    def register_date(self, date_dim: DimDate) -> None:
        """Registers a temporal dimension entity."""
        if date_dim.date_key in self._dates:
            raise ValueError(f"Date key '{date_dim.date_key}' is already registered")
        self._dates[date_dim.date_key] = date_dim

    def ingest_facts(self, facts: List[FactSales]) -> int:
        """Ingests fact records with strict foreign key referential integrity checks."""
        if not facts:
            return 0
        for f in facts:
            if f.product_id not in self._products:
                raise ValueError(
                    f"Referential integrity failure: Product ID '{f.product_id}' "
                    f"in fact '{f.fact_id}' not found in registered DimProduct dimensions"
                )
            if f.channel_id not in self._channels:
                raise ValueError(
                    f"Referential integrity failure: Channel ID '{f.channel_id}' "
                    f"in fact '{f.fact_id}' not found in registered DimChannel dimensions"
                )
            if f.date_key not in self._dates:
                raise ValueError(
                    f"Referential integrity failure: Date key '{f.date_key}' "
                    f"in fact '{f.fact_id}' not found in registered DimDate dimensions"
                )
            self._facts.append(f)
        return len(facts)

    @staticmethod
    def _compute_kpi_from_facts(facts: List[FactSales]) -> KPISummary:
        """Computes consolidated analytical measures from a collection of facts."""
        if not facts:
            return KPISummary(
                records_count=0,
                total_units=0,
                gross_sales=0.0,
                discounts=0.0,
                returns=0.0,
                net_sales=0.0,
                cogs=0.0,
                gross_profit=0.0,
                marketing_cost=0.0,
                contribution_margin=0.0,
                contribution_margin_ratio=0.0,
                return_rate=0.0,
            )

        total_units = sum(f.units_sold for f in facts)
        gross_sales = sum(f.gross_sales for f in facts)
        discounts = sum(f.discounts for f in facts)
        returns = sum(f.returns for f in facts)
        cogs = sum(f.cogs for f in facts)
        marketing_cost = sum(f.marketing_cost for f in facts)

        net_sales = gross_sales - discounts - returns
        gross_profit = net_sales - cogs
        contribution_margin = gross_profit - marketing_cost

        cm_ratio = (contribution_margin / net_sales) if net_sales > 1e-9 else 0.0
        return_rate = (returns / gross_sales) if gross_sales > 1e-9 else 0.0

        return KPISummary(
            records_count=len(facts),
            total_units=total_units,
            gross_sales=round(gross_sales, 4),
            discounts=round(discounts, 4),
            returns=round(returns, 4),
            net_sales=round(net_sales, 4),
            cogs=round(cogs, 4),
            gross_profit=round(gross_profit, 4),
            marketing_cost=round(marketing_cost, 4),
            contribution_margin=round(contribution_margin, 4),
            contribution_margin_ratio=round(cm_ratio, 4),
            return_rate=round(return_rate, 4),
        )

    def calculate_global_kpis(self) -> KPISummary:
        """Calculates global enterprise KPIs across all ingested fact records."""
        return self._compute_kpi_from_facts(self._facts)

    def aggregate_by_channel(self) -> Dict[str, KPISummary]:
        """Calculates KPI breakdowns partitioned by sales channel."""
        grouped: Dict[str, List[FactSales]] = {cid: [] for cid in self._channels}
        for f in self._facts:
            grouped[f.channel_id].append(f)
        return {cid: self._compute_kpi_from_facts(flist) for cid, flist in grouped.items()}

    def aggregate_by_category(self) -> Dict[str, KPISummary]:
        """Calculates KPI breakdowns partitioned by product category."""
        categories = {p.category for p in self._products.values()}
        grouped: Dict[str, List[FactSales]] = {cat: [] for cat in categories}
        for f in self._facts:
            cat = self._products[f.product_id].category
            grouped[cat].append(f)
        return {cat: self._compute_kpi_from_facts(flist) for cat, flist in grouped.items()}

    def verify_hierarchical_rollup_parity(self) -> Tuple[bool, float, float]:
        """
        Validates total rollup consistency invariant.
        Ensures the sum of channel slices exactly matches the global consolidated KPI.
        Returns: (is_consistent, global_contribution_margin, sum_channel_contribution_margin)
        """
        global_kpi = self.calculate_global_kpis()
        channel_kpis = self.aggregate_by_channel()

        sum_net_sales = sum(k.net_sales for k in channel_kpis.values())
        sum_cm = sum(k.contribution_margin for k in channel_kpis.values())

        net_sales_parity = abs(global_kpi.net_sales - sum_net_sales) < 1e-3
        cm_parity = abs(global_kpi.contribution_margin - sum_cm) < 1e-3

        is_parity = net_sales_parity and cm_parity
        return is_parity, global_kpi.contribution_margin, round(sum_cm, 4)
