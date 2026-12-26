# zeqer-check

Check the references in a paper or a thesis before someone else does.

```
pip install git+https://github.com/zeqerlabs/zeqer-check
zeqer-check refs paper.bib
```

Example output (the references here are made up):

```
OK             A study of reading habits in first-year students
RETRACTED      Vitamin X cures the common cold: a randomised trial
               Retraction notice: 10.1234/example.retraction
WRONG DOI      Graph methods for citation analysis
               The DOI points to "Protein folding in yeast"
ONLINE ONLY    Neural scaling laws for citation graphs in low-resource settings
               Found at https://arxiv.org/abs/2503.00000
NO TRACE       Quantum entanglement of citation graphs in medieval monasteries
               No paper with this title in Crossref or on the web. It may be made up: check it by hand.

5 references, 3 to look at.
```

## What it checks

**`zeqer-check refs FILE`** reads:

- a `.bib` file, or a `.ris` export from Zotero, Mendeley or EndNote;
- a Word document (`.docx`), Markdown or plain text, where it reads only the References section (or Bibliography,
  Works cited), so you can point it at a whole thesis;
- a plain reference list, one reference per line, numbered or not.

For each reference it checks:

- **The DOI exists**, in Crossref or, for arXiv, Zenodo and most datasets, DataCite. A DOI neither has a record of
  is usually a typo or made up.
- **The DOI points to this paper.** A real DOI attached to the wrong title is a common copy-paste mistake.
- **The details match.** A real DOI or title with the wrong year or a first author who isn't named is MISMATCH:
  invented references often borrow a real paper and get the rest wrong. A year either way is allowed, for papers
  published online first.
- **The paper hasn't been retracted or withdrawn**, from the retraction and withdrawal notices Crossref records,
  which include Retraction Watch's data.
- **A reference without a DOI can be found at all**, by its title in Crossref and, with a free OpenAlex key, in
  OpenAlex.
- **A reference Crossref can't find exists somewhere else.** Preprints, reports and theses are often missing from
  Crossref, while an invented reference is missing everywhere. With an Exa key, zeqer-check searches
  [Exa](https://exa.ai)'s research paper index for the title: a match is ONLINE ONLY (fine, with the link), no match
  is NO TRACE (check it by hand). AI writing tools invent plausible references, and this is how to catch them.

## Options

- `--json` prints results as JSON, for scripts and dashboards.
- `--markdown` prints a Markdown table, problems first, for a pull request comment.
- Answers are cached for a week in `~/.cache/zeqer-check` (or `ZEQER_CHECK_CACHE`), so a second run is quick.
  `--no-cache` looks everything up again. Busy servers are retried politely.
- The exit code is 1 when anything needs a look, so it can fail a CI job.
- Set `OPENALEX_API_KEY` (free from [OpenAlex](https://openalex.org/settings/api)) to also search OpenAlex by title.
- Set `EXA_API_KEY` to search Exa for references that Crossref can't find. Without it, they show as NOT FOUND and
  nothing is sent to Exa.

## In GitHub Actions

Check the references in a paper or thesis repo on every pull request. The report appears in the job summary, and
the job fails when a reference needs a look:

```yaml
- uses: actions/checkout@v4
- uses: zeqerlabs/zeqer-check@main
  with:
    file: paper.bib
```

`exa-api-key: ${{ secrets.EXA_API_KEY }}` turns on the Exa search, and
`openalex-api-key: ${{ secrets.OPENALEX_API_KEY }}` the OpenAlex one.

## What it sends where

- Reference titles, authors, years and DOIs go to the [Crossref API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/).
- DOIs Crossref doesn't know go to the [DataCite API](https://support.datacite.org/docs/api).
- With `OPENALEX_API_KEY` set, titles Crossref can't match go to OpenAlex.
- With `EXA_API_KEY` set, the title and authors of references Crossref can't find go to Exa.
- Nothing else leaves your machine, and nothing is sent to Zeqer Labs.

## Limits

- Crossref and DataCite cover most journal articles, conference papers, books, preprints and datasets with DOIs, but
  not every report or web page. NOT FOUND and NO TRACE mean "check by hand", not "made up".
- Title matching is by shared words, so a heavily abbreviated or translated title may not match.
- In a plain reference list, the authors are read from the start of each line. Unusual layouts can confuse that, so
  a MISMATCH on the first author is worth a quick look rather than taken on trust. A `.bib` or `.ris` file avoids it.

## Licence

MIT. Built by [Zeqer Labs](https://zeqerlabs.com).
