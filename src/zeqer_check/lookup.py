"""Where references are looked up: Crossref for DOIs and titles, DataCite for the DOIs Crossref doesn't register
(arXiv, Zenodo, many datasets and theses), OpenAlex (optional) as a second index for titles, and Exa (optional) for
anything none of them have."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

import httpx

from . import __version__, cache

USER_AGENT = f"zeqer-check/{__version__} (+https://github.com/zeqerlabs/zeqer-check; mailto:hello@zeqerlabs.com)"
CROSSREF = "https://api.crossref.org"
DATACITE = "https://api.datacite.org"
OPENALEX = "https://api.openalex.org"
EXA = "https://api.exa.ai/search"


@dataclass
class Work:
    """A paper as an index describes it."""

    doi: str
    title: str
    year: int | None = None
    authors: list[str] = field(default_factory=list)
    retracted: bool = False
    notice: str = ""  # DOI of the retraction or withdrawal notice, when there is one


def client(transport: httpx.BaseTransport | None = None, use_cache: bool = True) -> httpx.Client:
    if transport is None:
        transport = cache.Transport(cache.EnvTransport(), cache.default_dir() if use_cache else None)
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


def by_doi_datacite(http: httpx.Client, doi: str) -> Work | None:
    """The work a DataCite DOI points to, or None when DataCite doesn't know it either."""
    r = http.get(f"{DATACITE}/dois/{doi}")
    if r.status_code == 404:
        return None
    r.raise_for_status()
    a = r.json()["data"]["attributes"]
    title = ((a.get("titles") or [{}])[0]).get("title", "")
    authors = [c.get("familyName") or c.get("name", "") for c in a.get("creators", [])]
    year = a.get("publicationYear")
    return Work(doi=(a.get("doi") or doi).lower(), title=title, year=int(year) if year else None, authors=authors)


def openalex_by_title(http: httpx.Client, title: str, rows: int = 5) -> list[Work]:
    """OpenAlex's closest matches for a title, when OPENALEX_API_KEY is set (a free key); otherwise nothing."""
    key = os.environ.get("OPENALEX_API_KEY")
    if not key:
        return []
    fields = "doi,display_name,publication_year,authorships,is_retracted"
    r = http.get(f"{OPENALEX}/works", params={"search": title, "per-page": rows, "select": fields, "api_key": key})
    r.raise_for_status()
    return [
        Work(
            doi=(w.get("doi") or "").removeprefix("https://doi.org/").lower(),
            title=w.get("display_name") or "",
            year=w.get("publication_year"),
            authors=[a["author"]["display_name"] for a in w.get("authorships", []) if a.get("author")],
            retracted=bool(w.get("is_retracted")),
        )
        for w in r.json().get("results", [])
    ]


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
