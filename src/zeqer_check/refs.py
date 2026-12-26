"""Reference checks: does each reference exist, does its DOI point to it, and has it been retracted?"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import httpx

from . import lookup
from .text import fold, title_similarity

DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>{}]+)", re.IGNORECASE)
SAME_TITLE = 0.6  # a DOI whose title shares less than this with the reference points somewhere else
FOUND_TITLE = 0.85  # a title search counts as found only this close
HARVARD = re.compile(r"[,.]?\s*(?:\(\s*(?:19|20)\d{2}[a-z]?\s*\)[.,:]?|\b(?:19|20)\d{2}[a-z]?[.,])\s+")
HARVARD_TITLE = re.compile(r"[\"'\u2018\u201c]?(.+?)(?:[.?!][\"'\u2019\u201d]?(?:\s|$)|[\"'\u2019\u201d],)")


@dataclass
class Reference:
    raw: str
    title: str = ""
    doi: str = ""
    year: int | None = None
    authors: str = ""


@dataclass
class Result:
    ref: Reference
    status: str  # ok, online_only, retracted, mismatch, wrong_doi, doi_not_found, not_found, no_trace, no_title, error
    detail: str = ""
    work: lookup.Work | None = None
    suggestions: list[dict] = field(default_factory=list)

    @property
    def problem(self) -> bool:
        return self.status not in ("ok", "online_only", "no_title")


def _clean_doi(doi: str) -> str:
    return doi.rstrip(".,;)]}").lower()


def parse_bibtex(text: str) -> list[Reference]:
    """Entries from a .bib file. Handles the common forms: braces or quotes, nested braces in titles."""
    refs = []
    for m in re.finditer(r"@\w+\s*\{", text):
        start, depth, i = m.end(), 1, m.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        body = text[start : i - 1]
        fields = {}
        for f in re.finditer(r"(\w+)\s*=\s*", body):
            j = f.end()
            if j < len(body) and body[j] == "{":
                d, k = 1, j + 1
                while k < len(body) and d:
                    d += {"{": 1, "}": -1}.get(body[k], 0)
                    k += 1
                value = body[j + 1 : k - 1]
            elif j < len(body) and body[j] == '"':
                k = body.find('"', j + 1)
                value = body[j + 1 : k]
            else:
                value = re.match(r"[^,\n]*", body[j:]).group(0)
            fields.setdefault(f.group(1).lower(), re.sub(r"[{}]", "", " ".join(value.split())))
        year = re.search(r"\d{4}", fields.get("year", ""))
        refs.append(
            Reference(
                raw=body.split(",", 1)[0].strip(),
                title=fields.get("title", ""),
                doi=_clean_doi(fields.get("doi", "")),
                year=int(year.group(0)) if year else None,
                authors=fields.get("author", "").replace(" and ", "; "),
            )
        )
    return refs


def parse_list(text: str) -> list[Reference]:
    """A plain reference list, one per line (numbered, bulleted or not). The title is read as the longest
    sentence-like part; the DOI and year are picked out wherever they are."""
    refs = []
    for line in text.splitlines():
        line = re.sub(r"^\s*(\[\d+\]|\d+[.)]|[-*])\s*", "", line).strip()
        if len(line) < 20:
            continue
        doi = DOI.search(line)
        year = re.search(r"\((\d{4})[a-z]?\)|\b(19|20)\d{2}\b", line)
        rest = DOI.sub("", re.sub(r"https?://\S+", "", line))
        parts = [p.strip(" .,\"'") for p in re.split(r"(?<=[.?!])\s+|\"", rest) if p.strip(" .,\"'")]
        title = max(parts, key=lambda p: len(p.split())) if parts else ""
        authors = parts[0] if len(parts) > 1 and parts[0] != title else ""
        # Harvard and APA: authors, then the year, then the title up to the next full stop
        harvard = HARVARD.search(rest)
        if harvard and (t := HARVARD_TITLE.match(rest[harvard.end() :])) and len(t.group(1).split()) >= 2:
            title, authors = t.group(1).strip(" \"'"), rest[: harvard.start()].strip(" .,(")
        refs.append(
            Reference(
                raw=line,
                title=title,
                doi=_clean_doi(doi.group(1)) if doi else "",
                year=int(re.search(r"\d{4}", year.group(0)).group(0)) if year else None,
                authors=authors,
            )
        )
    return refs


def parse_ris(text: str) -> list[Reference]:
    """Records from a .ris file, as Zotero, Mendeley, EndNote and most databases export them."""
    refs = []
    for record in re.split(r"(?m)^ER\s+-.*$", text):
        tags: dict[str, list[str]] = {}
        for m in re.finditer(r"(?m)^([A-Z][A-Z0-9])\s+-\s?(.*)$", record):
            tags.setdefault(m.group(1), []).append(m.group(2).strip())
        title = (tags.get("TI") or tags.get("T1") or [""])[0]
        if not title and "DO" not in tags:
            continue
        year = re.search(r"\d{4}", (tags.get("PY") or tags.get("Y1") or [""])[0])
        refs.append(
            Reference(
                raw=title or tags["DO"][0],
                title=title,
                doi=_clean_doi(DOI.search(tags["DO"][0]).group(1)) if "DO" in tags and DOI.search(tags["DO"][0]) else "",
                year=int(year.group(0)) if year else None,
                authors="; ".join(tags.get("AU") or tags.get("A1") or []),
            )
        )
    return refs


def parse(text: str, name: str = "") -> list[Reference]:
    if name.endswith(".ris") or re.match(r"\s*TY\s+-", text):
        return parse_ris(text)
    return parse_bibtex(text) if name.endswith(".bib") or text.lstrip().startswith("@") else parse_list(text)


def mismatches(ref: Reference, work: lookup.Work) -> list[str]:
    """Details that differ between a reference and the paper it found: the year (a year either way is allowed, for
    online-first papers) and the first author. Invented references often borrow a real title or DOI and get these
    wrong."""
    out = []
    if ref.year and work.year and abs(ref.year - work.year) > 1:
        out.append(f"the year is {work.year}, not {ref.year}")
    if ref.authors and work.authors:
        named = set(re.findall(r"[a-z]+", fold(ref.authors)))
        first = re.findall(r"[a-z]+", fold(work.authors[0]))
        if first and not set(first) & named:
            out.append(f"the first author is {work.authors[0]}, who isn't named in the reference")
    return out


def check(ref: Reference, http: httpx.Client) -> Result:
    try:
        if ref.doi:
            work = lookup.by_doi(http, ref.doi) or lookup.by_doi_datacite(http, ref.doi)
            if work is None:
                return Result(ref, "doi_not_found", f"Neither Crossref nor DataCite has a record of {ref.doi}")
            if ref.title and title_similarity(ref.title, work.title) < SAME_TITLE:
                return Result(ref, "wrong_doi", f"The DOI points to \"{work.title}\"", work)
            if work.retracted:
                return Result(ref, "retracted", f"Retraction notice: {work.notice or 'see the DOI page'}", work)
            if diffs := mismatches(ref, work):
                return Result(ref, "mismatch", "; ".join(diffs), work)
            return Result(ref, "ok", work.doi, work)
        if not ref.title:
            return Result(ref, "no_title", "No title or DOI to look up")
        matches = lookup.by_title(http, ref.title, ref.authors, ref.year) + lookup.openalex_by_title(http, ref.title)
        same = [w for w in matches if title_similarity(ref.title, w.title) >= FOUND_TITLE]
        # Short titles are shared by many papers, so a title match only counts when the year and first author agree
        best = next((w for w in same if not mismatches(ref, w)), None)
        if best:
            if best.retracted:
                return Result(ref, "retracted", f"Retraction notice: {best.notice or 'see the DOI page'}", best)
            return Result(ref, "ok", f"Found as {best.doi}" if best.doi else "Found in OpenAlex", best)
        result = _search_web(ref, http)
        if same and result.status != "online_only":
            other = same[0]
            by = f" by {other.authors[0]}" if other.authors else ""
            result.detail += f" (A paper with the same title, {other.doi}, is from {other.year or 'another year'}{by}, so it isn't this one.)"
        return result
    except httpx.HTTPError as e:
        return Result(ref, "error", f"Lookup failed: {e.__class__.__name__}")


def _search_web(ref: Reference, http: httpx.Client) -> Result:
    """A reference Crossref can't find: preprints, reports and theses often aren't there, but an invented reference
    isn't anywhere. With an Exa key, look for it in Exa's research paper index and tell the two apart."""
    pages = lookup.exa_search(http, f"{ref.title} {ref.authors}".strip())
    if not os.environ.get("EXA_API_KEY"):
        return Result(ref, "not_found", "No paper with this title in Crossref")
    same = [p for p in pages if title_similarity(ref.title, p["title"]) >= FOUND_TITLE]
    if same:
        return Result(ref, "online_only", f"Not in Crossref, but found online: {same[0]['url']}", suggestions=same[:1])
    near = [p for p in pages if title_similarity(ref.title, p["title"]) >= SAME_TITLE]
    detail = "No paper with this title in Crossref or on the web. It may be made up: check it by hand."
    return Result(ref, "no_trace", detail, suggestions=near[:3])
