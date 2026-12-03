"""Declarative rubric verification and mechanical repair loop for reconciliation reports."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass, is_dataclass
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

from .models import ReconciliationReport

DEFAULT_RUBRIC_PATH = Path(__file__).resolve().with_name("rubric.json")
REQUIRED_LIST_FIELDS = ("unmatched_internal", "unmatched_external")
INT_FIELDS = ("total_internal", "total_external", "matched_count", "discrepancy_count")
RATE_FIELDS = ("precision", "discrepancy_rate")


@dataclass(frozen=True)
class CheckResult:
    id: str
    passed: bool
    score: float
    weight: float
    mechanical: bool
    detail: str


@dataclass(frozen=True)
class VerificationResult:
    score: float
    passed: bool
    pass_threshold: float
    checks: List[CheckResult]
    mechanical_faults: List[str]
    human_review_required: List[str]


@dataclass(frozen=True)
class RepairResult:
    report: Dict[str, Any]
    verification: VerificationResult
    rounds_run: int
    fixes_applied: List[str]
    human_review_required: List[str]
    ledger_path: str


def load_rubric(path: Optional[Union[str, Path]] = None) -> Dict[str, Any]:
    """Load and validate quality rubric definitions from JSON."""
    target = Path(path) if path is not None else DEFAULT_RUBRIC_PATH
    if not target.exists():
        raise FileNotFoundError(f"Rubric file not found: {target}")
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Malformed rubric JSON in {target}: {exc}") from exc

    checks = data.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Rubric must contain a non-empty 'checks' list")
    total_weight = sum(float(c["weight"]) for c in checks)
    if abs(total_weight - 100.0) > 1e-6:
        raise ValueError(f"Rubric check weights must sum to 100, got {total_weight}")
    return data


def _coerce_report_dict(report: Union[ReconciliationReport, Dict[str, Any]]) -> Dict[str, Any]:
    if isinstance(report, ReconciliationReport) or is_dataclass(report):
        return asdict(report)
    if not isinstance(report, dict):
        raise ValueError("Report must be a ReconciliationReport or dict")
    if not report:
        raise ValueError("Report cannot be empty")
    return dict(report)


def _to_number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        try:
            return float(value.strip())
        except ValueError:
            return None
    return None


def verify(
    report: Union[ReconciliationReport, Dict[str, Any]],
    rubric: Optional[Dict[str, Any]] = None,
) -> VerificationResult:
    """Score a reconciliation report 0-100 against rubric checks."""
    data = _coerce_report_dict(report)
    active_rubric = rubric if rubric is not None else load_rubric()
    checks_cfg = {c["id"]: c for c in active_rubric["checks"]}

    results: List[CheckResult] = []
    mechanical_faults: List[str] = []
    human_review: List[str] = []

    # 1. Required fields check
    cfg = checks_cfg["required_fields_present"]
    missing = [k for k in (*INT_FIELDS, *RATE_FIELDS, "total_variance", *REQUIRED_LIST_FIELDS) if k not in data]
    passed = len(missing) == 0
    detail = "All required fields present" if passed else f"Missing fields: {', '.join(missing)}"
    results.append(CheckResult(cfg["id"], passed, float(cfg["weight"]) if passed else 0.0, float(cfg["weight"]), bool(cfg["mechanical"]), detail))
    if not passed:
        mechanical_faults.append(detail)

    # 2. Bounds and formatting check
    cfg2 = checks_cfg["bounds_and_format"]
    fmt_issues: List[str] = []
    for k in INT_FIELDS:
        if k in data and not isinstance(data[k], int):
            fmt_issues.append(f"{k} must be int")
        elif k in data and isinstance(data[k], int) and data[k] < 0:
            fmt_issues.append(f"{k} out of range (< 0)")
    for k in (*RATE_FIELDS, "total_variance"):
        if k in data:
            val = data[k]
            if not isinstance(val, (int, float)) or isinstance(val, bool):
                fmt_issues.append(f"{k} must be numeric")
            else:
                if round(float(val), 4) != float(val):
                    fmt_issues.append(f"{k} exceeds 4 decimal places")
                if k in RATE_FIELDS and not (0.0 <= float(val) <= 1.0):
                    fmt_issues.append(f"{k}={val} outside [0.0, 1.0]")
    passed2 = len(fmt_issues) == 0
    detail2 = "Numeric bounds and precision valid" if passed2 else "; ".join(fmt_issues)
    results.append(CheckResult(cfg2["id"], passed2, float(cfg2["weight"]) if passed2 else 0.0, float(cfg2["weight"]), bool(cfg2["mechanical"]), detail2))
    if not passed2:
        mechanical_faults.append(detail2)

    # 3. Precision threshold (non-mechanical unless field is missing/unparsed)
    cfg3 = checks_cfg["precision_threshold"]
    prec = _to_number(data.get("precision"))
    thresh3 = float(cfg3["threshold"])
    passed3 = prec is not None and 0.0 <= prec <= 1.0 and prec >= thresh3
    detail3 = f"Precision {prec:.4f} >= {thresh3:.2f}" if (passed3 and prec is not None) else f"Precision {prec} below threshold {thresh3:.2f}; investigate unmatched breaks"
    results.append(CheckResult(cfg3["id"], passed3, float(cfg3["weight"]) if passed3 else 0.0, float(cfg3["weight"]), bool(cfg3["mechanical"]), detail3))
    if not passed3:
        human_review.append(detail3)

    # 4. Variance cap (non-mechanical)
    cfg4 = checks_cfg["variance_within_cap"]
    var = _to_number(data.get("total_variance"))
    thresh4 = float(cfg4["threshold"])
    passed4 = var is not None and 0.0 <= var <= thresh4
    detail4 = f"Variance {var:.4f} <= {thresh4:.2f}" if (passed4 and var is not None) else f"Variance {var} exceeds cap {thresh4:.2f}; human settlement review needed"
    results.append(CheckResult(cfg4["id"], passed4, float(cfg4["weight"]) if passed4 else 0.0, float(cfg4["weight"]), bool(cfg4["mechanical"]), detail4))
    if not passed4:
        human_review.append(detail4)

    score = round(sum(r.score for r in results), 2)
    pass_thresh = float(active_rubric.get("pass_threshold", 80))
    return VerificationResult(
        score=score,
        passed=score >= pass_thresh and not human_review and not mechanical_faults,
        pass_threshold=pass_thresh,
        checks=results,
        mechanical_faults=mechanical_faults,
        human_review_required=human_review,
    )


def _apply_mechanical_fixes(data: Dict[str, Any]) -> List[str]:
    fixes: List[str] = []
    for k in REQUIRED_LIST_FIELDS:
        if k not in data or not isinstance(data[k], list):
            data[k] = []
            fixes.append(f"filled missing list '{k}'")

    for k in INT_FIELDS:
        if k in data and not isinstance(data[k], int):
            num = _to_number(data[k])
            if num is not None:
                data[k] = max(0, int(round(num)))
                fixes.append(f"parsed '{k}' to int")
        elif k in data and isinstance(data[k], int) and data[k] < 0:
            data[k] = 0
            fixes.append(f"clamped negative '{k}' to 0")

    for k in RATE_FIELDS:
        if k not in data and "matched_count" in data and "total_internal" in data:
            total = int(data["total_internal"]) if isinstance(data["total_internal"], int) else 0
            matched = int(data["matched_count"]) if isinstance(data["matched_count"], int) else 0
            data[k] = round((matched / total) if total > 0 else 1.0, 4) if k == "precision" else round((max(0, total - matched) / total) if total > 0 else 0.0, 4)
            fixes.append(f"derived missing '{k}' from counts")
        elif k in data:
            num = _to_number(data[k])
            if num is not None:
                clamped = min(1.0, max(0.0, round(num, 4)))
                if not isinstance(data[k], float) or clamped != data[k]:
                    data[k] = clamped
                    fixes.append(f"normalized '{k}' to {clamped}")

    if "total_variance" in data:
        num = _to_number(data["total_variance"])
        if num is not None:
            normalized = round(num, 4)
            if not isinstance(data["total_variance"], float) or normalized != data["total_variance"]:
                data["total_variance"] = normalized
                fixes.append(f"normalized 'total_variance' to {normalized}")

    return fixes


def repair(
    report: Union[ReconciliationReport, Dict[str, Any]],
    ledger_path: Union[str, Path],
    rubric: Optional[Dict[str, Any]] = None,
    max_rounds: int = 3,
) -> RepairResult:
    """Apply mechanical fixes across up to max_rounds, logging each round to JSONL."""
    if max_rounds < 1:
        raise ValueError("max_rounds must be >= 1")
    active_rubric = rubric if rubric is not None else load_rubric()
    working = _coerce_report_dict(report)
    ledger = Path(ledger_path)
    ledger.parent.mkdir(parents=True, exist_ok=True)

    current = verify(working, active_rubric)
    all_fixes: List[str] = []
    rounds_run = 0

    for round_idx in range(1, max_rounds + 1):
        if not current.mechanical_faults:
            break
        score_before = current.score
        fixes = _apply_mechanical_fixes(working)
        rounds_run = round_idx
        current = verify(working, active_rubric)
        all_fixes.extend(fixes)
        entry = {
            "round": round_idx,
            "score_before": score_before,
            "score_after": current.score,
            "passed": current.passed,
            "fixes_applied": fixes,
            "human_review_required": current.human_review_required,
        }
        with ledger.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry) + "\n")
        if not fixes or not current.mechanical_faults:
            break

    return RepairResult(
        report=working,
        verification=current,
        rounds_run=rounds_run,
        fixes_applied=all_fixes,
        human_review_required=current.human_review_required,
        ledger_path=str(ledger),
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Verify and repair reconciliation report output.")
    parser.add_argument("report_json", type=Path)
    parser.add_argument("--ledger", type=Path, default=Path("repair_ledger.jsonl"))
    args = parser.parse_args(argv)
    payload = json.loads(args.report_json.read_text(encoding="utf-8"))
    res = repair(payload, ledger_path=args.ledger)
    print(json.dumps({"score": res.verification.score, "passed": res.verification.passed, "rounds_run": res.rounds_run, "fixes_applied": res.fixes_applied, "human_review_required": res.human_review_required}, indent=2))
    return 0 if res.verification.passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
