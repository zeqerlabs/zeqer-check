"""zeqer-check: check references from the command line.

    zeqer-check refs paper.bib            references exist, match their DOI, aren't retracted
    zeqer-check refs references.txt       the same for a plain reference list
    zeqer-check refs thesis.docx          the References section of a Word document (or .md, .txt)
    zeqer-check refs library.ris          an export from Zotero, Mendeley or EndNote

Exit code 1 when anything needs a look, so it can fail a CI job."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

from . import __version__, files, lookup, refs

REF_LABEL = {
    "ok": "OK",
    "online_only": "ONLINE ONLY",
    "retracted": "RETRACTED",
    "mismatch": "MISMATCH",
    "wrong_doi": "WRONG DOI",
    "doi_not_found": "DOI NOT FOUND",
    "not_found": "NOT FOUND",
    "no_trace": "NO TRACE",
    "no_title": "SKIPPED",
    "error": "ERROR",
}


def _short(s: str, n: int = 90) -> str:
    s = " ".join(s.split())
    return s if len(s) <= n else s[: n - 3] + "..."


def markdown(results: list[refs.Result], name: str) -> str:
    """A Markdown report, for a pull request comment or a GitHub job summary. Problems first."""
    bad = [r for r in results if r.problem]
    lines = [f"### References in `{name}`", "", f"{len(results)} references, {len(bad)} to look at.", ""]
    if results:
        lines += ["| Result | Reference | Detail |", "| --- | --- | --- |"]
    for r in sorted(results, key=lambda r: not r.problem):
        detail = r.detail if r.status != "ok" else ""
        if r.suggestions:
            detail = (detail + " " if detail else "") + " ".join(f"[{_short(s['title'], 60)}]({s['url']})" for s in r.suggestions)
        cells = [REF_LABEL[r.status], _short(r.ref.title or r.ref.raw), detail]
        lines.append("| " + " | ".join(c.replace("|", "\\|") for c in cells) + " |")
    return "\n".join(lines)


def run_refs(path: Path, as_json: bool, use_cache: bool = True, as_markdown: bool = False) -> int:
    items = refs.parse(files.read(path), path.name)
    with lookup.client(use_cache=use_cache) as http:
        results = [refs.check(r, http) for r in items]
    if as_json:
        print(json.dumps([asdict(r) for r in results], indent=2, ensure_ascii=False))
    elif as_markdown:
        print(markdown(results, path.name))
    else:
        for r in results:
            print(f"{REF_LABEL[r.status]:<14} {_short(r.ref.title or r.ref.raw)}")
            if r.status not in ("ok", "online_only") and r.detail:
                print(f"{'':<14} {r.detail}")
            for s in r.suggestions:
                label = "Found at" if r.status == "online_only" else "Closest:"
                print(f"{'':<14} {label} {s['title']} {s['url']}")
        bad = sum(r.problem for r in results)
        print(f"\n{len(results)} references, {bad} to look at.")
    return 1 if any(r.problem for r in results) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="zeqer-check", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"zeqer-check {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("refs", help="check a .bib, .ris, .docx, .md or .txt file")
    p.add_argument("file", type=Path)
    p.add_argument("--json", action="store_true", help="print results as JSON")
    p.add_argument("--markdown", action="store_true", help="print a Markdown report, problems first")
    p.add_argument("--no-cache", action="store_true", help="look everything up again instead of using answers from the last week")
    args = ap.parse_args(argv)
    if not args.file.exists():
        ap.error(f"no such file: {args.file}")
    return run_refs(args.file, args.json, not args.no_cache, args.markdown)


if __name__ == "__main__":
    sys.exit(main())
