# GitHub backlog

Track progress in [GitHub Issues](https://github.com/tbizz46/website-to-pdf/issues).
The sections below correspond to issues #1 through #5.

## 1. Establish conversion engine and CI

- [ ] Installable CLI converts a public HTML page into a PDF.
- [ ] URL validation blocks private, loopback, metadata, and mixed DNS targets.
- [ ] Redirect destinations are validated; request size and time are bounded.
- [ ] Active HTML is removed; the PDF renderer cannot load external resources.
- [ ] Tests verify selectable PDF text and source information; CI runs checks.

## 2. Build URL-to-preview-to-download web interface

Depends on #1.
- [ ] Flask form accepts a URL and displays a sanitized content preview.
- [ ] A4 and Letter downloads contain the previewed content.
- [ ] Loading, errors, keyboard access, and mobile layouts work.
- [ ] Exports are isolated per user/request and temporary files are removed.

## 3. Preserve images and improve document quality

Depends on #1.
- [ ] Image fetches validate addresses and redirects, limit bytes and decoded dimensions.
- [ ] Images are embedded locally; SVG and active image formats are excluded.
- [ ] Tables, code blocks, and long paragraphs fit both paper sizes.
- [ ] Representative static fixtures verify extraction quality.

## 4. Support JavaScript pages safely

Depends on #2 and #3.
- [ ] Isolated rendering uses enforced network restrictions for all requests.
- [ ] Overall deadlines, memory/process limits, and concurrency bounds are enforced.
- [ ] Unsupported, login-only, blocked, and partial pages receive clear messages.

## 5. Prepare and deploy a public beta

Depends on #2, #3, and #4.
- [ ] Select hosting and document budget, browser isolation, and HTTPS.
- [ ] Rate limits, job deadlines, cleanup, and privacy policy are implemented.
- [ ] Health checks and actionable logs omit captured page content by default.
- [ ] End-to-end conversion succeeds from desktop and mobile.
