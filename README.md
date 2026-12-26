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
NOT FOUND      Neural scaling laws for citation graphs in low-resource settings
               No paper with this title in Crossref

4 references, 3 to look at.
```

## What it checks

**`zeqer-check refs FILE`** reads a `.bib` file or a plain reference list (one reference per line, numbered or not)
and, for each reference:

- **The DOI exists.** A DOI that Crossref has no record of is usually a typo or made up.
- **The DOI points to this paper.** A real DOI attached to the wrong title is a common copy-paste mistake.
- **The paper hasn't been retracted or withdrawn**, from the retraction and withdrawal notices Crossref records,
  which include Retraction Watch's data.
- **A reference without a DOI can be found at all**, by its title in Crossref. A reference that can't be found
  anywhere is worth checking by hand: AI tools invent plausible ones.

## Options

- `--json` prints results as JSON, for scripts and dashboards.
- The exit code is 1 when anything needs a look, so it can fail a CI job.
- Set `EXA_API_KEY` to have references that Crossref can't find searched on [Exa](https://exa.ai), with possible
  matches listed. Without it, nothing is sent to Exa.

## In GitHub Actions

Check the references in a paper or thesis repo on every pull request:

```yaml
- uses: actions/checkout@v4
- uses: zeqerlabs/zeqer-check@main
  with:
    file: paper.bib
```

`exa-api-key: ${{ secrets.EXA_API_KEY }}` turns on the Exa search.

## What it sends where

- Reference titles, authors, years and DOIs go to the [Crossref API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/).
- With `EXA_API_KEY` set, the title and authors of references Crossref can't find go to Exa.
- Nothing else leaves your machine, and nothing is sent to zeqer.

## Limits

- Crossref covers most journal articles, conference papers and books with DOIs, but not every preprint, report or
  web page. A NOT FOUND on those means "check by hand", not "made up".
- Title matching is by shared words, so a heavily abbreviated or translated title may not match.

## Licence

MIT. Built by [Zeqer Labs](https://zeqerlabs.com).
