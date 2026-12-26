"""Tests against a fake Crossref and Exa, so they run offline and the same every time."""

from __future__ import annotations

import json
import zipfile

import httpx
import pytest

from zeqer_check import cache, cli, files, lookup, refs

WORKS = {
    "10.1000/good": {"DOI": "10.1000/good", "title": ["Short sleep and next-day memory in adults"],
                     "issued": {"date-parts": [[2021]]}, "author": [{"family": "Okafor"}]},
    "10.1000/retracted": {"DOI": "10.1000/retracted", "title": ["Vitamin X cures the common cold"],
                          "issued": {"date-parts": [[2019]]},
                          "updated-by": [{"type": "retraction", "DOI": "10.1000/notice"}]},
    "10.1000/other": {"DOI": "10.1000/other", "title": ["Protein folding in yeast"]},
}
SEARCH = [{"DOI": "10.1000/found", "title": ["Graph methods for citation analysis"]},
          {"DOI": "10.1000/near", "title": ["Graph methods for protein analysis"]}]
NAMESAKE = [{"DOI": "10.1000/chapter", "title": ["Generative adversarial nets"], "issued": {"date-parts": [[2023]]},
             "author": [{"family": "Castro"}]}]
EXA = {
    "Neural": [{"title": "Neural scaling laws for citation graphs in low-resource settings", "url": "https://arxiv.org/abs/x",
                "publishedDate": "2025-03-01T00:00:00.000Z"}],
    "Quantum": [{"title": "Quantum effects in citation graphs", "url": "https://example.org/q"}],
}


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.host == "api.crossref.org":
        if request.url.path.startswith("/works/"):
            doi = request.url.path[len("/works/"):]
            return httpx.Response(200, json={"message": WORKS[doi]}) if doi in WORKS else httpx.Response(404)
        q = request.url.params.get("query.bibliographic", "")
        items = SEARCH if "graph" in q.lower() else NAMESAKE if "adversarial" in q.lower() else []
        return httpx.Response(200, json={"message": {"items": items}})
    if request.url.host == "api.datacite.org":
        if request.url.path == "/dois/10.48550/arxiv.2101.00001":
            return httpx.Response(200, json={"data": {"attributes": {
                "doi": "10.48550/arXiv.2101.00001", "titles": [{"title": "Sparse graphs for citation retrieval"}],
                "publicationYear": 2021, "creators": [{"familyName": "Novak", "name": "Novak, P."}]}}})
        return httpx.Response(404)
    if request.url.host == "api.openalex.org":
        assert request.url.params["api_key"] == "oa-key"
        hit = "Reading habits" in request.url.params["search"]
        return httpx.Response(200, json={"results": [{
            "doi": None, "display_name": "Reading habits of first-year students", "publication_year": 2023,
            "authorships": [{"author": {"display_name": "Mira Patel"}}], "is_retracted": False}] if hit else []})
    if request.url.host == "api.exa.ai":
        assert request.headers["x-api-key"] == "test-key"
        body = json.loads(request.content)
        assert body["category"] == "research paper"
        return httpx.Response(200, json={"results": EXA.get(body["query"].split(" ")[0], [])})
    return httpx.Response(404)


@pytest.fixture
def http():
    with lookup.client(httpx.MockTransport(handler)) as c:
        yield c


def test_bibtex_is_parsed_with_nested_braces_and_quotes():
    bib = """@article{okafor2021, title = {Short sleep and {next-day} memory in adults}, doi = {10.1000/GOOD},
    year = 2021, author = {Okafor, A. and Lee, B.}}
    @misc{x, title = "Vitamin X cures the common cold", year = "2019"}"""
    a, b = refs.parse(bib, "paper.bib")
    assert (a.title, a.doi, a.year, a.authors) == ("Short sleep and next-day memory in adults", "10.1000/good", 2021, "Okafor, A.; Lee, B.")
    assert (b.title, b.year, b.doi) == ("Vitamin X cures the common cold", 2019, "")


def test_a_plain_list_is_parsed():
    text = """1. Okafor, A. (2021). Short sleep and next-day memory in adults. Journal of Sleep. https://doi.org/10.1000/good.
    [2] Lee, B. 2020. Graph methods for citation analysis. Proceedings."""
    a, b = refs.parse(text, "refs.txt")
    assert a.doi == "10.1000/good" and a.year == 2021 and "Short sleep" in a.title
    assert b.doi == "" and b.year == 2020 and b.title == "Graph methods for citation analysis"


def test_ris_records_are_parsed():
    ris = """TY  - JOUR
AU  - Okafor, A.
AU  - Lee, B.
TI  - Short sleep and next-day memory in adults
PY  - 2021/05/01
DO  - https://doi.org/10.1000/GOOD
ER  -
TY  - BOOK
T1  - Graph methods for citation analysis
Y1  - 2020
ER  - """
    a, b = refs.parse(ris, "library.ris")
    assert (a.title, a.doi, a.year, a.authors) == ("Short sleep and next-day memory in adults", "10.1000/good", 2021, "Okafor, A.; Lee, B.")
    assert (b.title, b.year, b.doi) == ("Graph methods for citation analysis", 2020, "")


THESIS = """# Chapter 5: Discussion
Okafor (2021) found that short sleep lowers recall.

## References
1. Okafor, A. (2021). Short sleep and next-day memory in adults. Journal of Sleep. https://doi.org/10.1000/good
2. Lee, B. 2020. Graph methods for citation analysis. Proceedings.

## Appendix A
Survey questions, which are not references at all.
"""


def test_only_the_references_section_is_read_from_a_markdown_thesis(tmp_path):
    p = tmp_path / "thesis.md"
    p.write_text(THESIS)
    got = refs.parse(files.read(p), p.name)
    assert [r.title for r in got] == ["Short sleep and next-day memory in adults", "Graph methods for citation analysis"]


def test_a_word_document_is_read_without_extra_packages(tmp_path):
    paras = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in THESIS.replace("#", "").splitlines())
    p = tmp_path / "thesis.docx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("word/document.xml", '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                   f"<w:body>{paras}</w:body></w:document>")
    got = refs.parse(files.read(p), p.name)
    assert [r.doi for r in got] == ["10.1000/good", ""]


@pytest.mark.parametrize(
    "ref,status",
    [
        (refs.Reference("a", "Short sleep and next-day memory in adults", "10.1000/good"), "ok"),
        (refs.Reference("b", "Vitamin X cures the common cold", "10.1000/retracted"), "retracted"),
        (refs.Reference("c", "Graph methods for citation analysis", "10.1000/other"), "wrong_doi"),
        (refs.Reference("d", "Anything", "10.1000/missing"), "doi_not_found"),
        (refs.Reference("e", "Graph methods for citation analysis"), "ok"),
        (refs.Reference("f", "Neural scaling laws for citation graphs in low-resource settings"), "not_found"),
        (refs.Reference("g"), "no_title"),
        (refs.Reference("i", "Short sleep and next-day memory in adults", "10.1000/good", 2021, "Okafor, A."), "ok"),
        (refs.Reference("j", "Short sleep and next-day memory in adults", "10.1000/good", 2022, "Okafor, A."), "ok"),
        (refs.Reference("k", "Short sleep and next-day memory in adults", "10.1000/good", 2016, "Okafor, A."), "mismatch"),
        (refs.Reference("l", "Short sleep and next-day memory in adults", "10.1000/good", 2021, "Smith, J."), "mismatch"),
    ],
)
def test_reference_checks(http, ref, status):
    assert refs.check(ref, http).status == status


def test_a_paper_with_the_same_title_but_another_year_and_author_isnt_a_match(http, monkeypatch):
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    r = refs.check(refs.Reference("o", "Generative adversarial nets", year=2014, authors="Goodfellow, I."), http)
    assert r.status == "not_found"
    assert "10.1000/chapter, is from 2023 by Castro, so it isn't this one" in r.detail


@pytest.mark.parametrize(
    "line,title,authors,year",
    [
        ("LeCun, Y., Bengio, Y. and Hinton, G. (2015). Deep learning. Nature, 521, 436-444.",
         "Deep learning", "LeCun, Y., Bengio, Y. and Hinton, G", 2015),
        ("He, K., Zhang, X., Ren, S. and Sun, J. (2016) Deep residual learning for image recognition. CVPR.",
         "Deep residual learning for image recognition", "He, K., Zhang, X., Ren, S. and Sun, J", 2016),
        ("Smith, J. 2019. 'Why do students cite?', Journal of Writing, 4(2), pp. 1-9.",
         "Why do students cite?", "Smith, J", 2019),
        ('A. Okafor and B. Lee, "Short sleep and next-day memory in adults," J. Sleep, vol. 3, 2021.',
         "Short sleep and next-day memory in adults", "A", 2021),
    ],
)
def test_harvard_apa_and_ieee_lines(line, title, authors, year):
    (r,) = refs.parse_list(line)
    assert (r.title, r.year) == (title, year)
    if authors != "A":
        assert r.authors == authors


def test_a_title_search_needs_a_close_match(http):
    # "Graph methods for protein analysis" shares most words but isn't the paper; the exact title wins
    r = refs.check(refs.Reference("e", "Graph methods for citation analysis"), http)
    assert r.work.doi == "10.1000/found"


def test_a_mismatch_says_what_differs(http):
    r = refs.check(refs.Reference("k", "Short sleep and next-day memory in adults", "10.1000/good", 2016, "Smith, J."), http)
    assert r.detail == "the year is 2021, not 2016; the first author is Okafor, who isn't named in the reference"


def test_a_doi_crossref_doesnt_register_is_found_in_datacite(http):
    r = refs.check(refs.Reference("m", "Sparse graphs for citation retrieval", "10.48550/arxiv.2101.00001", 2021, "Novak"), http)
    assert (r.status, r.work.doi) == ("ok", "10.48550/arxiv.2101.00001")


def test_openalex_is_a_second_index_only_with_a_key(http, monkeypatch):
    ref = refs.Reference("n", "Reading habits of first-year students", year=2023, authors="Patel, M.")
    monkeypatch.delenv("OPENALEX_API_KEY", raising=False)
    assert refs.check(ref, http).status == "not_found"
    monkeypatch.setenv("OPENALEX_API_KEY", "oa-key")
    assert refs.check(ref, http).status == "ok"


def test_without_an_exa_key_nothing_is_sent_to_exa(http, monkeypatch):
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    r = refs.check(refs.Reference("f", "Neural scaling laws for citation graphs in low-resource settings"), http)
    assert (r.status, r.suggestions) == ("not_found", [])


def test_exa_tells_a_preprint_from_a_made_up_reference(http, monkeypatch):
    monkeypatch.setenv("EXA_API_KEY", "test-key")
    preprint = refs.check(refs.Reference("f", "Neural scaling laws for citation graphs in low-resource settings"), http)
    assert preprint.status == "online_only" and not preprint.problem
    assert preprint.suggestions[0] == {"title": "Neural scaling laws for citation graphs in low-resource settings",
                                       "url": "https://arxiv.org/abs/x", "date": "2025-03-01"}
    invented = refs.check(refs.Reference("h", "Quantum entanglement of citation graphs in medieval monasteries"), http)
    assert invented.status == "no_trace" and invented.problem


def test_the_cli_exit_code_fails_ci_on_problems(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(lookup, "client", lambda transport=None, use_cache=True: httpx.Client(transport=httpx.MockTransport(handler)))
    good = tmp_path / "good.bib"
    good.write_text("@article{a, title={Short sleep and next-day memory in adults}, doi={10.1000/good}}")
    assert cli.main(["refs", str(good)]) == 0
    capsys.readouterr()
    bad = tmp_path / "bad.bib"
    bad.write_text("@article{b, title={Vitamin X cures the common cold}, doi={10.1000/retracted}}")
    assert cli.main(["refs", str(bad), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["status"] == "retracted"
    both = tmp_path / "both.bib"
    both.write_text(good.read_text() + bad.read_text())
    assert cli.main(["refs", str(both), "--markdown"]) == 1
    report = capsys.readouterr().out.splitlines()
    assert report[2] == "2 references, 1 to look at."
    assert report[6].startswith("| RETRACTED | Vitamin X cures the common cold | Retraction notice: 10.1000/notice")
    assert report[7].startswith("| OK |")


def test_answers_are_cached_and_busy_servers_are_retried(tmp_path):
    calls, waits = [], []

    def flaky(request):
        calls.append(str(request.url))
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "1"})
        return handler(request)

    t = cache.Transport(httpx.MockTransport(flaky), tmp_path, sleep=waits.append)
    with lookup.client(t) as c:
        assert lookup.by_doi(c, "10.1000/good").title == "Short sleep and next-day memory in adults"
        assert lookup.by_doi(c, "10.1000/good").year == 2021
        assert lookup.by_doi(c, "10.1000/missing") is None
        assert lookup.by_doi(c, "10.1000/missing") is None
    assert waits == [1.0]
    assert len(calls) == 3  # one 429, then one real call per DOI; the repeats came from the cache
