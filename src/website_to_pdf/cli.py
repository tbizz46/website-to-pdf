import argparse
from pathlib import Path

from playwright.sync_api import Error as BrowserError

from website_to_pdf.document import build_document
from website_to_pdf.fetch import ConversionError, fetch_html
from website_to_pdf.pdf import render_pdf


def main():
    parser = argparse.ArgumentParser(description="Convert a public webpage to a readable PDF.")
    parser.add_argument("url")
    parser.add_argument("-o", "--output", type=Path, default=Path("document.pdf"))
    parser.add_argument("--paper", choices=["A4", "Letter"], default="A4")
    args = parser.parse_args()
    if args.output.exists():
        parser.exit(1, f"Output already exists: {args.output}. Choose another filename.\n")
    try:
        source, final_url = fetch_html(args.url)
        title, document = build_document(source, final_url)
        render_pdf(document, args.output, args.paper)
    except (ConversionError, OSError, BrowserError) as exc:
        parser.exit(1, f"Conversion failed: {exc}\n")
    print(f"Saved {title}: {args.output.resolve()}")

