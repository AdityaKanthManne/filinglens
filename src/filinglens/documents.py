"""SEC filing discovery and text acquisition."""
from __future__ import annotations

from html.parser import HTMLParser
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .filings import recent_filings
from .sec import require_user_agent


class _TextExtractor(HTMLParser):
    """Small standard-library HTML-to-text converter for SEC filing pages."""
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "ix:header"}:
            self.hidden_depth += 1
        elif not self.hidden_depth and tag in {"p", "div", "br", "tr", "section", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "ix:header"} and self.hidden_depth:
            self.hidden_depth -= 1
        elif not self.hidden_depth and tag in {"p", "div", "tr", "section", "h1", "h2", "h3"}:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.hidden_depth:
            self.parts.append(data)


def filing_text(html: str) -> str:
    """Convert filing HTML into normalized readable text."""
    parser = _TextExtractor()
    parser.feed(html)
    return re.sub(r"[ \t]+", " ", "".join(parser.parts)).strip()


def download_filing(url: str, *, user_agent: str | None = None, max_bytes: int = 12_000_000) -> str:
    """Download one SEC filing document, with a size cap and descriptive errors."""
    agent = require_user_agent(user_agent)
    request = Request(url, headers={"User-Agent": agent, "Accept-Encoding": "identity"})
    try:
        with urlopen(request, timeout=35) as response:
            raw = response.read(max_bytes + 1)
    except HTTPError as exc:
        raise RuntimeError(f"SEC filing request returned HTTP {exc.code}") from exc
    except URLError as exc:
        raise RuntimeError(f"Could not reach SEC filing: {exc.reason}") from exc
    if len(raw) > max_bytes:
        raise ValueError("Filing is larger than the configured 12 MB download limit")
    return raw.decode("utf-8", errors="replace")


def fetch_filings(submissions: dict, *, forms: tuple[str, ...] = ("10-K", "10-Q"), limit: int = 6) -> list[dict]:
    """Return recent annual and quarterly filings with SEC source URLs."""
    return recent_filings(submissions, forms=forms, limit=limit)


def fetch_submissions(cik: str, *, user_agent: str | None = None) -> dict:
    """Fetch SEC submission metadata for a normalized CIK."""
    from .sec import normalize_cik
    cik = normalize_cik(cik)
    request = Request(f"https://data.sec.gov/submissions/CIK{cik}.json", headers={"User-Agent": require_user_agent(user_agent), "Accept-Encoding": "identity"})
    try:
        with urlopen(request, timeout=25) as response:
            import json
            return json.load(response)
    except (HTTPError, URLError) as exc:
        raise RuntimeError(f"Could not retrieve SEC submissions for CIK {cik}: {exc}") from exc


def pace_sec_requests() -> None:
    """Keep sequential filing downloads comfortably below SEC request limits."""
    time.sleep(0.25)

