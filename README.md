# Website to PDF

Turn public webpages into clean, readable PDF documents.

**Status:** desktop interface and command-line converter, including Maxroll Diablo IV
planners and build guides. A hosted web interface remains future work.
The current command supports text, headings, lists, tables, source links, capture dates,
A4/Letter paper, and page numbers. PDF text remains selectable.

Maxroll planner exports also include rendered diagrams and available hover details.
Maxroll build guides preserve rendered images, embedded diagrams, and disclosure answers.

## Desktop app on your Mac

Download **Website-to-PDF-Mac.zip** from the Codex chat or the macOS workflow artifact,
unzip it, and double-click **Website to PDF.app**. You can move it to Applications.

1. Paste a website URL. Plain links and copied Markdown links are accepted.
2. Choose Letter or A4 and click **Save PDF…**.
3. Choose a filename and folder in the Mac Save dialog.
4. Watch the progress, then click **Open PDF** or **Show in Finder**.

**Cancel** stops an active conversion. **Export notes** reports unavailable site assets.
Existing PDFs are preserved; the app suggests a new filename when needed.

This launcher includes the current application code and directly uses the
`website-to-pdf` Conda environment and Chromium you already installed. It does not
require Terminal, activating Conda, or updating Git for everyday use. It is a development
launcher, not a self-contained/notarized installer for a fresh Mac. See the included
Read Me if macOS requests approval on first open or the environment cannot be found.

For development, run `python -m website_to_pdf.gui` from an installed environment.
`python scripts/build_macos_app.py` creates the downloadable ZIP in `dist/`. The
installed `website-to-pdf-app` entry point opens the same desktop interface.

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

## Export a Maxroll Diablo IV planner

The converter automatically recognizes public Maxroll D4 planner URLs. Keep the URL
in quotes, including the `#3` fragment: it selects the third build variant (Endgame
for this example).

```sh
website-to-pdf 'https://maxroll.gg/d4/planner/7vu83u0t#3' -o ~/Downloads/maxroll-endgame.pdf
open ~/Downloads/maxroll-endgame.pdf
```

On macOS, update an existing installation first:

```sh
cd ~/website-to-pdf-fixed
conda activate website-to-pdf
git pull --ff-only
python -m pip install --only-binary=:all: -r requirements-dev.txt
python -m playwright install chromium
```

The export runs the planner in a fresh browser, selects the requested variant, and
captures equipment, available item affixes, runes/gems, allocated skill tooltips,
the complete skill-tree overview, Paragon glyph/legendary-node tooltips, full-resolution
Paragon boards, the mercenary/selected War Plan view, calculated stats, and guide notes.
Missing hover details are reported in the terminal and in the PDF. If the build,
requested variant, or equipment details cannot load, conversion stops instead of
saving the site's navigation as a successful build export.

A PDF is a static report: it does not run the planner, change builds, or play videos.
Other variants and unselected War Plans are not automatically exported. Use another
variant's URL fragment to export it separately. The source link remains clickable.

Progress messages identify the capture stage. The overall default time limit is
240 seconds, including browser startup; change it with `--timeout SECONDS`. Control+C
cancels cleanly. A final PDF is published only after rendering completes. Existing
files are never overwritten; choose a different output name for another export.

`--mode article` explicitly requests the original text-only path; `--mode maxroll`
requires a supported planner URL. The default is `--mode auto`.

## Export a Maxroll build guide with images

Build-guide URLs automatically use rendered capture instead of the text-only article
extractor. The exporter waits for JavaScript and lazy build widgets, embeds equipment
and skill images, captures Paragon boards at native resolution, and preserves the
displayed build variant. FAQ and changelog entries are opened and retained even when
the website mounts their answers only after clicking.

```sh
website-to-pdf 'https://maxroll.gg/d4/build-guides/auradin-guide' -o "$HOME/Downloads/auradin-guide-with-images.pdf"
open "$HOME/Downloads/auradin-guide-with-images.pdf"
```

Images are embedded as PNGs in the final offline PDF. If a resized image proxy fails,
the exporter tries the original public image declared in the guide. Missing resources
are reported in the terminal and the PDF. Videos remain clickable links; unavailable
video thumbnails are omitted. Only the guide's displayed variant is exported.

Use `--mode guide` to require this mode explicitly, or `--mode article` for text-only
extraction. Guide capture currently supports `https://maxroll.gg/d4/build-guides/...`.

## Checks

```sh
ruff check .
pytest -q
```

GitHub Actions verifies pinned installation, dependency consistency, lint, and tests
on Linux and macOS with Python 3.11 and 3.12.

## Current boundaries

- Public HTML pages on standard HTTP/HTTPS ports only; no login or paywall bypass.
- JavaScript rendering is supported for Maxroll D4 planners and build guides. Other websites still
  use the text-only extractor; some dynamic pages may yield partial content.
- General article images are omitted. Maxroll guide images and diagrams are embedded
  as converter-generated PNGs.
- Requests have a 15-second socket timeout and five-redirect limit. Articles have a
  5 MB page limit. Maxroll has 16 MB per resource, 100 MB total, and 600 requests per job.
- DNS results and every redirect must resolve exclusively to public addresses.
  Connections use the validated IP while preserving TLS hostname checks.
- Inherited HTTP outbound proxies are supported, including HTTPS CONNECT to the
  validated IP. TLS still checks the source hostname. `NO_PROXY` is respected.
- Maxroll browser GETs are restricted to the selected build and known Maxroll asset
  paths, with every address and redirect validated and DNS-pinned. Browser credentials,
  service workers, WebSockets, unrelated sites, and write requests are blocked.
- Guide capture also allows the site's public route manifest, anonymous session/stream
  status endpoints, image CDN, and video thumbnails. Browser cookies and credentials
  are never forwarded. Normal HTTP errors are preserved for the site's JavaScript to handle.
- Final PDF rendering disables JavaScript and blocks all external network requests.
- This is a local CLI prototype. Public deployment requires the rate limits,
  overall job deadlines, process isolation, and operational work in the backlog.

See [the build plan](docs/PLAN.md) and [GitHub backlog](docs/BACKLOG.md).

## GitHub workflow

Choose an issue, create a feature branch, make a small change, run checks, and open
a pull request describing the result and linking its issue. Merge reviewed changes
after checks pass. Track delivery using Todo, In progress, In review, and Done.

