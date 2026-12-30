"""Small deterministic retrieval evaluation; it does not claim answer correctness."""
from __future__ import annotations

from .retrieval import FilingStore


def evaluate_retrieval(store: FilingStore, cases: list[dict], *, cik: str | None = None, k: int = 5) -> dict:
    """Measure expected-term passage recall and source-link coverage for labeled queries."""
    results = []
    for case in cases:
        hits = store.search(case["question"], limit=k, cik=cik)
        expected = [term.lower() for term in case.get("expected_terms", [])]
        joined = " ".join(hit["text"].lower() for hit in hits)
        matched = [term for term in expected if term in joined]
        results.append({"question": case["question"], "hits": len(hits), "expected_terms": expected,
                        "matched_terms": matched, "term_recall": len(matched) / len(expected) if expected else None,
                        "all_hits_have_source_url": all(bool(hit.get("document_url")) for hit in hits)})
    recall_rows = [row["term_recall"] for row in results if row["term_recall"] is not None]
    return {"case_count": len(results), "mean_expected_term_recall": sum(recall_rows) / len(recall_rows) if recall_rows else None,
            "source_coverage": sum(row["all_hits_have_source_url"] for row in results) / len(results) if results else None,
            "results": results,
            "limitation": "This is a retrieval smoke check, not a financial-answer accuracy benchmark."}

