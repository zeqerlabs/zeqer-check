"""Tests against a fake Crossref and Exa, so they run offline and the same every time."""

from __future__ import annotations

import json

import httpx
import pytest

from zeqer_check import cli, lookup, refs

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


def handler(request: httpx.Request) -> httpx.Response:
    if request.url.host == "api.crossref.org":
        if request.url.path.startswith("/works/"):
            doi = request.url.path[len("/works/"):]
            return httpx.Response(200, json={"message": WORKS[doi]}) if doi in WORKS else httpx.Response(404)
        q = request.url.params.get("query.bibliographic", "")
        items = SEARCH if "graph" in q.lower() else []
        return httpx.Response(200, json={"message": {"items": items}})
    if request.url.host == "api.exa.ai":
        assert request.headers["x-api-key"] == "test-key"
        return httpx.Response(200, json={"results": [{"title": "A preprint", "url": "https://example.org/pre"}]})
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
    ],
)
def test_reference_checks(http, ref, status):
    assert refs.check(ref, http).status == status


def test_a_title_search_needs_a_close_match(http):
    # "Graph methods for protein analysis" shares most words but isn't the paper; the exact title wins
    r = refs.check(refs.Reference("e", "Graph methods for citation analysis"), http)
    assert r.work.doi == "10.1000/found"


def test_exa_is_only_asked_with_a_key(http, monkeypatch):
    ref = refs.Reference("f", "Neural scaling laws for citation graphs in low-resource settings")
    monkeypatch.delenv("EXA_API_KEY", raising=False)
    assert refs.check(ref, http).suggestions == []
    monkeypatch.setenv("EXA_API_KEY", "test-key")
    assert refs.check(ref, http).suggestions == [{"title": "A preprint", "url": "https://example.org/pre"}]


def test_the_cli_exit_code_fails_ci_on_problems(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(lookup, "client", lambda transport=None: httpx.Client(transport=httpx.MockTransport(handler)))
    good = tmp_path / "good.bib"
    good.write_text("@article{a, title={Short sleep and next-day memory in adults}, doi={10.1000/good}}")
    assert cli.main(["refs", str(good)]) == 0
    capsys.readouterr()
    bad = tmp_path / "bad.bib"
    bad.write_text("@article{b, title={Vitamin X cures the common cold}, doi={10.1000/retracted}}")
    assert cli.main(["refs", str(bad), "--json"]) == 1
    assert json.loads(capsys.readouterr().out)[0]["status"] == "retracted"
