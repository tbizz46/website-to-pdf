"""Render sanitized content offline: no page scripts or network subrequests."""

from pathlib import Path

from playwright.sync_api import sync_playwright


def render_pdf(document: str, destination: Path, paper: str = "A4") -> None:
    if paper not in {"A4", "Letter"}:
        raise ValueError("Paper must be A4 or Letter.")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        try:
            context = browser.new_context(java_script_enabled=False, service_workers="block")
            context.route("**/*", lambda route: route.abort())
            page = context.new_page()
            page.set_content(document, wait_until="load", timeout=15000)
            page.pdf(path=str(destination), format=paper, print_background=True,
                     margin={"top": "18mm", "bottom": "20mm", "left": "18mm", "right": "18mm"},
                     display_header_footer=True, header_template="<span></span>",
                     footer_template='<div style="width:100%;text-align:center;font-size:9px;'
                     'color:#666"><span class="pageNumber"></span> / '
                     '<span class="totalPages"></span></div>')
        finally:
            browser.close()

