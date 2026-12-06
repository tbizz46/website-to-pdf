# Website to PDF

Turn public webpages into clean, readable PDF documents.

**Status:** conversion-engine prototype. The web interface is the next milestone.
The current command supports text, headings, lists, tables, source links, capture dates,
A4/Letter paper, and page numbers. PDF text remains selectable.

## Run locally

Requires Python 3.11+. Python 3.12 is recommended. On macOS, use a current macOS
version supported by Playwright's Chromium browser.

For a new checkout, first clone the branch containing the converter and enter it:

```sh
git clone --branch feat/conversion-engine https://github.com/tbizz46/website-to-pdf.git
cd website-to-pdf
```

Run the remaining commands from this project folder, not your home folder.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m playwright install chromium
website-to-pdf https://example.com -o example.pdf
website-to-pdf https://example.com -o letter.pdf --paper Letter
```

On Linux, Chromium may need system libraries: use Playwright's documented
`python -m playwright install --with-deps chromium` in a supported development environment.
Existing output files are protected from accidental overwrite.

### macOS with Anaconda

If your prompt shows `(base)`, use a dedicated environment with a supported Python
instead of installing into Anaconda base. From the cloned project folder:

```sh
conda create -n website-to-pdf python=3.12 pip -y
conda activate website-to-pdf
python -m pip install --upgrade pip
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m playwright install chromium
website-to-pdf https://example.com -o example.pdf
open example.pdf
```

This replaces the virtual-environment creation and activation steps above. In a new
terminal, enter the project folder and run `conda activate website-to-pdf` again.
`No module named playwright` or `command not found: website-to-pdf` means installation
has not completed in the active environment. `not a git repository` or a missing
requirements file means you need to enter the cloned project folder first.

The requirements files constrain direct and transitive dependencies to a tested set,
so pip does not search through many versions. `--only-binary=:all:` uses prebuilt
packages and reports an incompatible Python/platform promptly instead of attempting
native compilation. For runtime use without the test tools, install with
`python -m pip install --only-binary=:all: -r requirements.txt`.

### Recover an installation that keeps cycling through versions

Stop the old command with Control+C. In the project folder, update the converter branch
and install its pinned requirements:

```sh
git switch feat/conversion-engine
git pull --ff-only
python -m pip install --upgrade pip
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m pip check
python -m playwright install chromium
```

Keep the virtual environment active. If pip reports no matching distribution, check
`python --version` and your operating system version. Do not remove pins or use
`--no-deps` to bypass that error. If switching Python versions, create a new virtual
environment with the new interpreter rather than reusing the old environment.

## Checks

```sh
ruff check .
pytest -q
```

GitHub Actions verifies pinned installation, dependency consistency, lint, and tests
on Linux and macOS with Python 3.11 and 3.12.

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

