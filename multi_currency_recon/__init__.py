"""Multi-Currency Transaction Reconciliation & Settlement Integrity Engine."""

from .models import (
    Transaction,
    LedgerEntry,
    ReconciliationMatch,
    ReconciliationReport,
)
from .reconciler import ReconciliationEngine
from .benchmark import BenchmarkComparison, run_reconciliation_benchmark
from .pipeline import (
    BatchPipelineResult,
    BatchSettlementPipeline,
    CircuitBreakerOpenError,
    PartitionMetric,
    PipelineConfig,
)
from .star_schema_kpi import (
    DimChannel,
    DimDate,
    DimProduct,
    FactSales,
    KPISummary,
    StarSchemaKPIEngine,
)
from .verify_repair import (
    CheckResult,
    RepairResult,
    VerificationResult,
    load_rubric,
    repair,
    verify,
)
from .recon_search import (
    JudgedQuery,
    ReconQuery,
    ReconSearchIndex,
    SearchEvalSummary,
    SearchHit,
    evaluate_search_benchmark,
    load_judged_queries,
    naive_substring_search,
    tokenize_recon_text,
)

__all__ = [
    "Transaction",
    "LedgerEntry",
    "ReconciliationMatch",
    "ReconciliationReport",
    "ReconciliationEngine",
    "BenchmarkComparison",
    "run_reconciliation_benchmark",
    "BatchPipelineResult",
    "BatchSettlementPipeline",
    "CircuitBreakerOpenError",
    "PartitionMetric",
    "PipelineConfig",
    "DimChannel",
    "DimDate",
    "DimProduct",
    "FactSales",
    "KPISummary",
    "StarSchemaKPIEngine",
    "CheckResult",
    "RepairResult",
    "VerificationResult",
    "load_rubric",
    "verify",
    "repair",
    "JudgedQuery",
    "ReconQuery",
    "ReconSearchIndex",
    "SearchEvalSummary",
    "SearchHit",
    "evaluate_search_benchmark",
    "load_judged_queries",
    "naive_substring_search",
    "tokenize_recon_text",
]
