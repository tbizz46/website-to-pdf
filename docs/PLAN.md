# Build plan

## Product goal

A user pastes a public webpage URL, previews its main content, chooses paper size,
and downloads a readable PDF with images, source attribution, capture date, and page numbers.
Start with a clean document; visual webpage copying and AI summaries are later options.

## Architecture

Python extraction and conversion modules, Flask web interface, readability-lxml for
main-content extraction, Bleach for sanitizing, and Playwright Chromium for PDF output.
Never render raw source HTML in the application or PDF browser. External resources
must pass the same public-address validation as the source page.

## Milestones

1. **Foundation and conversion engine:** installable Python project, bounded URL fetching,
   sanitized extraction, CLI PDF export, tests, documentation, and GitHub checks.
   Maxroll D4 planner support is tracked in issue #7 and uses a separate, restricted
   JavaScript capture adapter before rendering an offline report.
2. **Web workflow:** Flask URL form, extraction preview, A4/Letter selection, loading,
   failure, and download states; responsive and keyboard-accessible interface.
3. **Content quality:** safely fetched images, better tables, typography and page breaks,
   representative article/documentation/news fixtures, explicit partial-content warnings.
4. **Dynamic sites and reliability:** isolated JavaScript rendering where appropriate,
   strict egress controls, bounded resources, complete job deadlines, retry policy,
   concurrency and rate limits, and useful unsupported-page messages.
5. **Launch:** hosting decision, isolated browser workers, HTTPS, temporary-file cleanup,
   privacy documentation, monitoring, and public end-to-end validation.

## Release acceptance

- Public article and documentation examples produce readable, selectable PDFs.
- Preview and PDF agree on title, content, and source.
- Images and tables fit the printable page; long content paginates.
- Invalid URLs, private targets, timeouts, blocked websites, and oversized responses
  show understandable errors.
- Downloads work on desktop and mobile.
- CI passes; deployment has request/job bounds and browser isolation.

## Decisions to revisit

- Hosting budget and expected usage before public deployment.
- Multi-page website exports after single-page quality is reliable.
- Login-only sources through an explicitly designed authenticated workflow later.
- AI summarization only as an optional, clearly labeled transformation later.

