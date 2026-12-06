"""Extract untrusted content into a self-contained, script-free print document."""

from datetime import UTC, datetime
from html import escape

import bleach
from lxml import html
from lxml.etree import ParserError
from readability import Document

from website_to_pdf.fetch import ConversionError

TAGS = {"p", "h1", "h2", "h3", "h4", "h5", "h6", "a", "strong", "em", "b", "i",
        "ul", "ol", "li", "blockquote", "pre", "code", "br", "hr", "table", "thead",
        "tbody", "tr", "td", "th", "caption", "div", "section", "article", "span", "sup", "sub"}


def build_document(source_html: str, source_url: str) -> tuple[str, str]:
    try:
        parsed = html.fromstring(source_html)
    except ParserError as exc:
        raise ConversionError("No readable text was found in this webpage.") from exc
    for node in parsed.xpath("//script|//style|//iframe|//form|//noscript|//svg"):
        node.drop_tree()
    document = Document(html.tostring(parsed, encoding="unicode"), url=source_url)
    title = document.short_title() or "Untitled webpage"
    extracted = html.fromstring(document.summary())
    for heading in extracted.xpath(".//h1"):
        if " ".join(heading.text_content().split()).casefold() == " ".join(title.split()).casefold():
            heading.drop_tree()
    content = bleach.clean(html.tostring(extracted, encoding="unicode"),
                           tags=TAGS, attributes={"a": ["href"]},
                           protocols={"http", "https", "mailto"}, strip=True)
    if not html.fromstring(content).text_content().strip():
        raise ConversionError("No readable text was found. The page may require JavaScript or login.")
    captured = datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC")
    output = f'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>{escape(title)}</title><style>
body {{ font: 12pt/1.6 Georgia,serif; color:#20252b; overflow-wrap:anywhere; }}
h1,h2,h3,h4 {{ font-family:Arial,sans-serif; line-height:1.2; break-after:avoid; }}
h1 {{ font-size:26pt; }} .source {{ font:9pt/1.6 Arial,sans-serif; color:#555; }}
header {{ border-bottom:1px solid #ddd; padding-bottom:16px; margin-bottom:24px; }}
a {{ color:#245b75; }} pre {{ white-space:pre-wrap; background:#f3f5f6; padding:12px; }}
table {{ border-collapse:collapse; width:100%; }} td,th {{ border:1px solid #ddd; padding:6px; }}
blockquote {{ border-left:3px solid #ddd; margin-left:0; padding-left:18px; }}
</style></head><body><header><h1>{escape(title)}</h1>
<div class="source">Source: <a href="{escape(source_url, quote=True)}">{escape(source_url)}</a>
<br>Captured: {captured}</div></header><main>{content}</main></body></html>'''
    return title, output

