"""Denoised BM25 search and judged evaluation over multi-currency transaction corridors."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Union

from .models import Transaction

_NOISE_TOKENS = frozenset({
    "ach", "fedwire", "fps", "fast", "npp", "chaps", "sepa", "wire",
    "pmt", "payment", "transfer", "tx", "txn", "ref", "id", "no",
})
_TOKEN_RE = re.compile(r"[a-z0-9]+")


@dataclass(frozen=True)
class ReconQuery:
    """Typed search query with optional currency and amount bounds."""

    query: str
    currency: Optional[str] = None
    min_amount: Optional[float] = None
    max_amount: Optional[float] = None
    top_k: int = 5


@dataclass(frozen=True)
class SearchHit:
    """Ranked transaction match produced by ReconSearchIndex or the naive baseline."""

    transaction_id: str
    account_id: str
    currency: str
    amount: float
    score: float
    matched_tokens: List[str]


@dataclass(frozen=True)
class JudgedQuery:
    """Judged query paired with ground-truth relevant transaction IDs."""

    query: str
    expected_ids: List[str]
    currency: Optional[str] = None
    min_amount: Optional[float] = None
    max_amount: Optional[float] = None


@dataclass(frozen=True)
class SearchEvalSummary:
    """Evaluated Recall@k and MRR comparison: raw substring baseline vs. denoised index."""

    queries_count: int
    k: int
    naive_recall_at_k: float
    naive_mrr: float
    index_recall_at_k: float
    index_mrr: float


def tokenize_recon_text(text: str) -> List[str]:
    """Normalize punctuation/clearing-network noise and preserve meaningful terms."""
    tokens = _TOKEN_RE.findall((text or "").lower())
    return [tok for tok in tokens if tok not in _NOISE_TOKENS]


def _normalize_query(raw: Union[str, ReconQuery]) -> ReconQuery:
    q = ReconQuery(query=raw) if isinstance(raw, str) else raw
    if not q.query or not q.query.strip():
        raise ValueError("Query string cannot be empty")
    if q.top_k <= 0:
        raise ValueError("top_k must be strictly positive")
    if q.currency is not None:
        cur = q.currency.strip().upper()
        if len(cur) != 3 or not cur.isalpha():
            raise ValueError(f"Invalid currency code filter: {q.currency}")
        q = ReconQuery(q.query, currency=cur, min_amount=q.min_amount, max_amount=q.max_amount, top_k=q.top_k)
    if q.min_amount is not None and q.max_amount is not None and q.min_amount > q.max_amount:
        raise ValueError("min_amount cannot exceed max_amount")
    return q


def _matches_filters(tx: Transaction, q: ReconQuery) -> bool:
    if q.currency is not None and tx.currency.upper() != q.currency:
        return False
    if q.min_amount is not None and tx.amount < q.min_amount:
        return False
    if q.max_amount is not None and tx.amount > q.max_amount:
        return False
    return True


def _doc_text(tx: Transaction) -> str:
    meta_vals = " ".join(f"{k} {v}" for k, v in sorted(tx.metadata.items()))
    return f"{tx.id} {tx.account_id} {tx.currency} {tx.counterparty_ref or ''} {tx.amount:.2f} {meta_vals}"


class ReconSearchIndex:
    """In-memory denoised BM25 search index across clearing transactions."""

    def __init__(self, transactions: Sequence[Transaction]) -> None:
        self._txs: List[Transaction] = list(transactions)
        self._doc_tokens: List[Counter[str]] = []
        self._doc_lens: List[int] = []
        self._df: Counter[str] = Counter()
        for tx in self._txs:
            toks = tokenize_recon_text(_doc_text(tx))
            counts = Counter(toks)
            self._doc_tokens.append(counts)
            self._doc_lens.append(len(toks))
            for tok in counts:
                self._df[tok] += 1
        n = len(self._txs)
        self._avgdl = (sum(self._doc_lens) / n) if n else 1.0

    def search(self, query: Union[str, ReconQuery]) -> List[SearchHit]:
        """Return top_k matching transactions ordered by descending BM25 score."""
        q = _normalize_query(query)
        if not self._txs:
            return []
        q_tokens = tokenize_recon_text(q.query)
        if not q_tokens:
            return []

        n = len(self._txs)
        k1, b = 1.2, 0.6
        scored: List[SearchHit] = []
        for idx, tx in enumerate(self._txs):
            if not _matches_filters(tx, q):
                continue
            tf_map = self._doc_tokens[idx]
            dl = self._doc_lens[idx] or 1
            score = 0.0
            matched: List[str] = []
            for qt in dict.fromkeys(q_tokens):
                tf = tf_map.get(qt, 0)
                if tf == 0:
                    continue
                matched.append(qt)
                df = self._df[qt]
                idf = math.log(1.0 + (n - df + 0.5) / (df + 0.5))
                denom = tf + k1 * (1.0 - b + b * (dl / self._avgdl))
                score += idf * (tf * (k1 + 1.0) / denom)
            if score > 0.0:
                if q.query.strip().lower() == tx.id.lower():
                    score += 5.0
                scored.append(SearchHit(tx.id, tx.account_id, tx.currency.upper(), tx.amount, round(score, 6), matched))

        scored.sort(key=lambda h: (-h.score, h.transaction_id))
        return scored[: q.top_k]


def naive_substring_search(transactions: Sequence[Transaction], query: Union[str, ReconQuery]) -> List[SearchHit]:
    """Raw contiguous-substring baseline before clearing-noise tokenization."""
    q = _normalize_query(query)
    needle = q.query.strip().lower()
    hits: List[SearchHit] = []
    for tx in transactions:
        if not _matches_filters(tx, q):
            continue
        blob = _doc_text(tx).lower()
        if needle in blob:
            hits.append(SearchHit(tx.id, tx.account_id, tx.currency.upper(), tx.amount, 1.0, [needle]))
    hits.sort(key=lambda h: h.transaction_id)
    return hits[: q.top_k]


def load_judged_queries(path: Union[str, Path]) -> List[JudgedQuery]:
    """Load and validate a judged query benchmark file from JSON."""
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Judged queries file not found: {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        raise ValueError(f"Malformed judged queries JSON: {exc}") from exc
    if not isinstance(raw, list) or not raw:
        raise ValueError("Judged queries file must contain a non-empty JSON array")

    out: List[JudgedQuery] = []
    for item in raw:
        if not isinstance(item, dict) or not item.get("query") or not item.get("expected_ids"):
            raise ValueError("Each judged query must contain non-empty 'query' and 'expected_ids'")
        out.append(JudgedQuery(str(item["query"]), [str(x) for x in item["expected_ids"]], item.get("currency"), item.get("min_amount"), item.get("max_amount")))
    return out


def _score_eval(ranked_lists: List[List[str]], expected_sets: List[set[str]]) -> tuple[float, float]:
    recall_hits = 0
    rr_sum = 0.0
    for ranked, expected in zip(ranked_lists, expected_sets):
        if any(tid in expected for tid in ranked):
            recall_hits += 1
        for pos, tid in enumerate(ranked, start=1):
            if tid in expected:
                rr_sum += 1.0 / pos
                break
    n = len(expected_sets)
    return round(recall_hits / n, 4), round(rr_sum / n, 4)


def evaluate_search_benchmark(
    transactions: Sequence[Transaction],
    judged_queries: Sequence[JudgedQuery],
    k: int = 3,
) -> SearchEvalSummary:
    """Measure Recall@k and MRR before (naive substring) vs. after (ReconSearchIndex)."""
    if not judged_queries:
        raise ValueError("judged_queries cannot be empty")
    if k <= 0:
        raise ValueError("k must be strictly positive")

    index = ReconSearchIndex(transactions)
    naive_lists: List[List[str]] = []
    index_lists: List[List[str]] = []
    expected_sets: List[set[str]] = []

    for jq in judged_queries:
        rq = ReconQuery(jq.query, currency=jq.currency, min_amount=jq.min_amount, max_amount=jq.max_amount, top_k=k)
        naive_lists.append([h.transaction_id for h in naive_substring_search(transactions, rq)])
        index_lists.append([h.transaction_id for h in index.search(rq)])
        expected_sets.append(set(jq.expected_ids))

    n_rec, n_mrr = _score_eval(naive_lists, expected_sets)
    i_rec, i_mrr = _score_eval(index_lists, expected_sets)
    return SearchEvalSummary(len(judged_queries), k, n_rec, n_mrr, i_rec, i_mrr)
