"""Conversion subprocess: the CLI bounds startup, network, and browser lifetime."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import Error as BrowserError

from website_to_pdf.document import build_document
from website_to_pdf.fetch import ConversionError, fetch_html
from website_to_pdf.guide import capture_guide
from website_to_pdf.maxroll import capture_planner
from website_to_pdf.pdf import render_pdf


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('url')
    parser.add_argument('output', type=Path)
    parser.add_argument('paper')
    parser.add_argument('mode', choices=['article', 'maxroll', 'guide'])
    args = parser.parse_args()
    try:
        warnings = []
        if args.mode == 'maxroll':
            title, document, warnings = asyncio.run(capture_planner(args.url,
                progress=lambda message: print(message, file=sys.stderr, flush=True)))
        elif args.mode == 'guide':
            title, document, warnings = asyncio.run(capture_guide(args.url,
                progress=lambda message: print(message, file=sys.stderr, flush=True)))
        else:
            source, final_url = fetch_html(args.url)
            title, document = build_document(source, final_url)
        # Keep incomplete exports out of the user's output folder. Link only after
        # rendering succeeds; the exclusive link also prevents accidental overwrite.
        with tempfile.TemporaryDirectory(prefix='.website-to-pdf-', dir=args.output.parent) as work:
            temporary = Path(work) / 'document.pdf'
            render_pdf(document, temporary, args.paper)
            os.link(temporary, args.output)
        print(json.dumps({'title': title, 'warnings': warnings}))
    except (ConversionError, OSError, BrowserError) as exc:
        print(f'Conversion failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
