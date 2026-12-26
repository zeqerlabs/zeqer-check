"""Where references are looked up: Crossref for DOIs and titles, Exa (optional) for anything Crossref can't find."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import httpx

USER_AGENT = "zeqer-check/0.1 (+https://github.com/zeqerlabs/zeqer-check; mailto:hello@zeqerlabs.com)"
CROSSREF = "https://api.crossref.org"
EXA = "https://api.exa.ai/search"


@dataclass
class Work:
    """A paper as Crossref describes it."""

    doi: str
    title: str
    year: int | None = None
    authors: list[str] = field(default_factory=list)
    retracted: bool = False
    notice: str = ""  # DOI of the retraction or withdrawal notice, when there is one


def client(transport: httpx.BaseTransport | None = None) -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT}, timeout=20, follow_redirects=True, transport=transport)


def _work(m: dict) -> Work:
    title = (m.get("title") or [""])[0]
    year = None
    for key in ("published", "published-print", "published-online", "issued"):
        parts = (m.get(key) or {}).get("date-parts") or [[None]]
        if parts[0] and parts[0][0]:
            year = int(parts[0][0])
            break
    authors = [a.get("family", "") for a in m.get("author", []) if a.get("family")]
    # Crossref lists retractions and withdrawals (including Retraction Watch's records) under "updated-by"
    notice = next(
        (u.get("DOI", "") for u in m.get("updated-by", []) if u.get("type") in ("retraction", "withdrawal", "removal")),
        "",
    )
    retracted = bool(notice) or title.lower().startswith(("retracted", "withdrawn"))
    return Work(doi=m.get("DOI", "").lower(), title=title, year=year, authors=authors, retracted=retracted, notice=notice)


def by_doi(http: httpx.Client, doi: str) -> Work | None:
    """The work a DOI points to, or None when Crossref doesn't know the DOI."""
    r = http.get(f"{CROSSREF}/works/{doi}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    return _work(r.json()["message"])


def by_title(http: httpx.Client, title: str, authors: str = "", year: int | None = None, rows: int = 5) -> list[Work]:
    """Crossref's closest matches for a title (and authors and year when known)."""
    query = " ".join(x for x in (title, authors, str(year or "")) if x)
    r = http.get(f"{CROSSREF}/works", params={"query.bibliographic": query, "rows": rows})
    r.raise_for_status()
    return [_work(m) for m in r.json()["message"].get("items", [])]


def exa_search(http: httpx.Client, query: str, results: int = 5) -> list[dict]:
    """Papers Exa finds for a reference Crossref couldn't, searched in Exa's research paper index, when EXA_API_KEY
    is set; otherwise nothing."""
    key = os.environ.get("EXA_API_KEY")
    if not key:
        return []
    body = {"query": query, "type": "auto", "category": "research paper", "numResults": results}
    r = http.post(EXA, json=body, headers={"x-api-key": key})
    r.raise_for_status()
    return [
        {"title": x.get("title") or "", "url": x.get("url", ""), "date": (x.get("publishedDate") or "")[:10]}
        for x in r.json().get("results", [])
    ]
