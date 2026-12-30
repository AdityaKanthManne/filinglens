"""Local filing store and simple, transparent BM25 passage retrieval."""
from __future__ import annotations

from collections import Counter
import math
import re
import sqlite3
from pathlib import Path

from .documents import filing_text, pace_sec_requests, download_filing

_TOKEN = re.compile(r"[a-z0-9]+(?:'[a-z]+)?")


def tokenize(text: str) -> list[str]:
    """Lowercase text and keep word-like tokens for retrieval."""
    return _TOKEN.findall(text.lower())


def chunk_text(text: str, *, size: int = 1400, overlap: int = 180) -> list[str]:
    """Split long text into overlapping chunks so context can cross boundaries."""
    if size < 1 or overlap < 0 or overlap >= size:
        raise ValueError("Require size > overlap >= 0")
    words = text.split()
    chunks: list[str] = []
    current: list[str] = []
    count = 0
    for word in words:
        current.append(word)
        count += len(word) + 1
        if count >= size:
            chunks.append(" ".join(current))
            tail: list[str] = []
            tail_chars = 0
            for part in reversed(current):
                if tail_chars >= overlap:
                    break
                tail.insert(0, part)
                tail_chars += len(part) + 1
            current, count = tail, tail_chars
    if current:
        chunks.append(" ".join(current))
    return [chunk for chunk in chunks if len(chunk) > 80]


class FilingStore:
    """SQLite-backed local store for filing metadata and searchable passages."""
    def __init__(self, path: str | Path = ".cache/filinglens.sqlite3") -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS filings (
                accession TEXT PRIMARY KEY, cik TEXT NOT NULL, company TEXT,
                form TEXT NOT NULL, filing_date TEXT, report_date TEXT,
                document_url TEXT NOT NULL, indexed_at TEXT DEFAULT CURRENT_TIMESTAMP
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS chunks (
                id INTEGER PRIMARY KEY, accession TEXT NOT NULL REFERENCES filings(accession),
                ordinal INTEGER NOT NULL, text TEXT NOT NULL,
                UNIQUE(accession, ordinal)
            )""")

    def _connect(self) -> sqlite3.Connection:
        db = sqlite3.connect(self.path)
        db.row_factory = sqlite3.Row
        return db

    def store_filing(self, *, cik: str, company: str, filing: dict, html: str) -> int:
        """Save filing metadata and replace its text chunks; return chunk count."""
        text = filing_text(html)
        chunks = chunk_text(text)
        with self._connect() as db:
            db.execute("""INSERT INTO filings(accession,cik,company,form,filing_date,report_date,document_url)
                VALUES(?,?,?,?,?,?,?) ON CONFLICT(accession) DO UPDATE SET
                cik=excluded.cik,company=excluded.company,form=excluded.form,
                filing_date=excluded.filing_date,report_date=excluded.report_date,
                document_url=excluded.document_url,indexed_at=CURRENT_TIMESTAMP""",
                (filing["accessionNumber"], cik, company, filing["form"], filing["filingDate"], filing.get("reportDate"), filing["document_url"]))
            db.execute("DELETE FROM chunks WHERE accession=?", (filing["accessionNumber"],))
            db.executemany("INSERT INTO chunks(accession,ordinal,text) VALUES(?,?,?)",
                           [(filing["accessionNumber"], i, chunk) for i, chunk in enumerate(chunks)])
        return len(chunks)

    def index_filings(self, *, cik: str, company: str, filings: list[dict], user_agent: str | None = None) -> dict:
        """Download and index filings one at a time; returns a small run summary."""
        done, skipped, errors = [], [], []
        with self._connect() as db:
            existing = {row[0] for row in db.execute("SELECT accession FROM filings")}
        for filing in filings:
            accession = filing["accessionNumber"]
            if accession in existing:
                skipped.append(accession)
                continue
            try:
                pace_sec_requests()
                html = download_filing(filing["document_url"], user_agent=user_agent)
                count = self.store_filing(cik=cik, company=company, filing=filing, html=html)
                done.append({"accession": accession, "chunks": count, "form": filing["form"], "filed": filing["filingDate"]})
            except (RuntimeError, ValueError, KeyError) as exc:
                errors.append({"accession": accession, "error": str(exc)})
        return {"indexed": done, "skipped": skipped, "errors": errors}

    def list_filings(self, cik: str | None = None) -> list[dict]:
        """List indexed filing metadata, newest filing date first."""
        with self._connect() as db:
            if cik:
                rows = db.execute("SELECT * FROM filings WHERE cik=? ORDER BY filing_date DESC", (cik,)).fetchall()
            else:
                rows = db.execute("SELECT * FROM filings ORDER BY filing_date DESC").fetchall()
        return [dict(row) for row in rows]

    def search(self, query: str, *, limit: int = 6, cik: str | None = None) -> list[dict]:
        """Rank stored passages with BM25 and attach filing provenance."""
        terms = tokenize(query)
        if not terms:
            return []
        with self._connect() as db:
            sql = "SELECT c.id,c.text,f.cik,f.company,f.form,f.filing_date,f.report_date,f.accession,f.document_url FROM chunks c JOIN filings f ON f.accession=c.accession"
            params: tuple = ()
            if cik:
                sql += " WHERE f.cik=?"
                params = (cik,)
            rows = db.execute(sql, params).fetchall()
        if not rows:
            return []
        docs = [(dict(row), Counter(tokenize(row["text"]))) for row in rows]
        n_docs = len(docs)
        avg_len = sum(sum(counts.values()) for _, counts in docs) / n_docs
        doc_freq = {term: sum(1 for _, counts in docs if counts[term]) for term in set(terms)}
        scored = []
        for row, counts in docs:
            length = sum(counts.values()) or 1
            score = 0.0
            for term in terms:
                frequency = counts[term]
                if not frequency:
                    continue
                inverse = math.log(1 + (n_docs - doc_freq[term] + 0.5) / (doc_freq[term] + 0.5))
                score += inverse * (frequency * 2.2) / (frequency + 1.2 * (0.25 + 0.75 * length / (avg_len or 1)))
            if score > 0:
                row["score"] = round(score, 4)
                scored.append(row)
        return sorted(scored, key=lambda item: item["score"], reverse=True)[:limit]

    def stats(self) -> dict:
        """Return indexed filing and passage counts."""
        with self._connect() as db:
            filings = db.execute("SELECT COUNT(*) FROM filings").fetchone()[0]
            chunks = db.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"filings": filings, "passages": chunks}


def answer_question(store: FilingStore, question: str, *, cik: str | None = None, limit: int = 5) -> dict:
    """Return an extractive, source-grounded answer from matching passages."""
    hits = store.search(question, limit=limit, cik=cik)
    if not hits:
        return {"answer": "I could not find a matching passage in the filings indexed so far. Index more filings or try different wording.", "sources": []}
    sources = []
    for i, hit in enumerate(hits, 1):
        sources.append({"number": i, "company": hit["company"], "form": hit["form"], "filed": hit["filing_date"], "accession": hit["accession"], "url": hit["document_url"], "excerpt": hit["text"][:1200], "score": hit["score"]})
    answer = "The indexed filings contain these relevant passages. Review the cited source before relying on the result:\n\n"
    answer += "\n\n".join(f"[{source['number']}] {source['excerpt']}" for source in sources)
    return {"answer": answer, "sources": sources}

