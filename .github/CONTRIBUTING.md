# Contributing

Thanks for helping. Bug reports, new listing sources and fixes to misread prices are all welcome.

## Setting up

```sh
tools/test.sh -m "not e2e"   # creates .venv, installs what's needed, runs the fast tests
tools/test.sh                # everything, including the browser tests (needs Google Chrome)
```

The code is in `landfinder/`; the docstring of its `__init__.py` says what is where.

## Making a change

- **Keep the tests offline.** Parsers are tested against trimmed copies of real pages in `tests/fixtures/` (with
  contact details removed). Never add a test that fetches a live site.
- **A bug fix comes with a regression test**, in the test file of the module it's in.
- **A new source** is a module in `landfinder/sources/` with a parser test and fixture. `grep -rn immobiliare landfinder` shows
  the places that list the sources.
- **Be polite to the sites.** Keep the default delays between page loads and don't raise the parallelism defaults.
- Run `tools/test.sh` before opening a pull request; CI runs the same suite on Python 3.11 and 3.13.

## Commit messages

Start with the area it touches, then say what changed in plain words, e.g. `Site: the currency picker moves into
the filter bar` or `Kijiji: a block page no longer ends the search`.
