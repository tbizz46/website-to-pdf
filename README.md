# Website to PDF

Turn public webpages into clean, readable PDF documents.

**Status:** conversion-engine prototype. The web interface is the next milestone.
The current command supports text, headings, lists, tables, source links, capture dates,
A4/Letter paper, and page numbers. PDF text remains selectable.

## Run locally

Requires Python 3.11+.

```sh
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
python -m playwright install chromium
website-to-pdf https://example.com -o example.pdf
website-to-pdf https://example.com -o letter.pdf --paper Letter
```

On Linux, Chromium may need system libraries: use Playwright's documented
`python -m playwright install --with-deps chromium` in a supported development environment.
Existing output files are protected from accidental overwrite.

## Checks

```sh
ruff check .
pytest -q
```

GitHub Actions runs these checks on pushes and pull requests.

## Current boundaries

- Public HTML pages on standard HTTP/HTTPS ports only; no login or paywall bypass.
- JavaScript content is not executed. Some dynamic pages may yield partial content.
- Images are omitted until safe image fetching is implemented.
- Requests have a 15-second socket timeout, five-redirect limit, and 5 MB page limit.
- DNS results and every redirect must resolve exclusively to public addresses.
  Connections use the validated IP while preserving TLS hostname checks.
- Inherited HTTP outbound proxies are supported, including HTTPS CONNECT to the
  validated IP. TLS still checks the source hostname. `NO_PROXY` is respected.
- PDF rendering disables JavaScript and blocks all external network requests.
- This is a local CLI prototype. Public deployment requires the rate limits,
  overall job deadlines, process isolation, and operational work in the backlog.

See [the build plan](docs/PLAN.md) and [GitHub backlog](docs/BACKLOG.md).

## GitHub workflow

Choose an issue, create a feature branch, make a small change, run checks, and open
a pull request describing the result and linking its issue. Merge reviewed changes
after checks pass. Track delivery using Todo, In progress, In review, and Done.

