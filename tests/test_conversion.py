import socket

import pytest
from pypdf import PdfReader

from website_to_pdf.document import build_document
from website_to_pdf.fetch import ConversionError, fetch_html, public_target
from website_to_pdf.pdf import render_pdf

ARTICLE = '''<html><head><title>A useful article</title></head><body><article>
<h1>A useful article</h1><p>This article explains how to preserve useful information.
Readable documents should keep paragraphs, headings, and source references together.</p>
<p>Documents can be downloaded and read offline, shared with colleagues, and archived
for later use. The exported text should remain selectable and searchable.</p>
<script>alert('unsafe')</script><style>body{display:none}</style>
<a href="javascript:alert(1)" onclick="alert(2)">Unsafe link</a>
<img src="http://127.0.0.1/private"><iframe src="http://localhost"></iframe>
</article></body></html>'''


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com", "example.com",
                                      "http://user:pass@example.com", "http://example.com:3000"])
def test_rejects_unsupported_urls(url):
    with pytest.raises(ConversionError):
        public_target(url)


@pytest.mark.parametrize("address", ["127.0.0.1", "10.0.0.1", "169.254.169.254", "::1",
                                          "::ffff:127.0.0.1", "192.168.1.1"])
def test_rejects_nonpublic_dns(monkeypatch, address):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 80))])
    with pytest.raises(ConversionError, match="public"):
        public_target("https://example.com")


def test_rejects_mixed_public_private_dns(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [
        (2, 1, 6, "", ("93.184.216.34", 80)), (2, 1, 6, "", ("127.0.0.1", 80))])
    with pytest.raises(ConversionError):
        public_target("https://example.com")


def test_sanitizes_active_content():
    title, document = build_document(ARTICLE, "https://example.com/article")
    assert title == "A useful article"
    for unsafe in ["<script", "<iframe", "<img", "onclick", "javascript:", "display:none"]:
        assert unsafe not in document
    assert "https://example.com/article" in document
    assert "Captured:" in document
    assert document.count("<h1>") == 1


def test_empty_page_has_helpful_error():
    with pytest.raises(ConversionError, match="No readable text"):
        build_document("", "https://example.com")


def test_https_proxy_pins_tunnel_and_checks_original_hostname(monkeypatch):
    from website_to_pdf.fetch import PinnedHTTPSConnection

    calls = {}

    class Tunnel:
        sock = object()

        def __init__(self, host, port, timeout):
            calls["proxy"] = (host, port)

        def set_tunnel(self, host, port, headers):
            calls["target"] = (host, port)

        def connect(self):
            pass

    class Context:
        def wrap_socket(self, raw, server_hostname):
            calls["tls_hostname"] = server_hostname
            return raw

    monkeypatch.setattr("website_to_pdf.fetch.http.client.HTTPConnection", Tunnel)
    monkeypatch.setattr("website_to_pdf.fetch.ssl.create_default_context", lambda: Context())
    connection = PinnedHTTPSConnection("example.com", 443, "93.184.216.34",
                                       ("proxy.example", 8080, {}))
    connection.connect()
    assert calls == {"proxy": ("proxy.example", 8080),
                     "target": ("93.184.216.34", 443), "tls_hostname": "example.com"}


def test_pdf_has_selectable_content_and_metadata(tmp_path):
    _, document = build_document(ARTICLE, "https://example.com/article")
    output = tmp_path / "article.pdf"
    render_pdf(document, output)
    reader = PdfReader(output)
    content = "".join(page.extract_text() for page in reader.pages)
    assert "A useful article" in content
    assert "https://example.com/article" in content
    assert "preserve useful information" in content
    assert "Captured:" in content
    assert "1 / 1" in content


def test_redirect_target_is_validated(monkeypatch):
    class Response:
        status = 302

        def getheader(self, key):
            return "http://127.0.0.1/private"

    class Connection:
        def __init__(self, *args):
            pass

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    def lookup(host, *args, **kwargs):
        address = "127.0.0.1" if host == "127.0.0.1" else "93.184.216.34"
        return [(2, 1, 6, "", (address, 443))]

    monkeypatch.setattr(socket, "getaddrinfo", lookup)
    monkeypatch.setattr("website_to_pdf.fetch.PinnedHTTPSConnection", Connection)
    with pytest.raises(ConversionError, match="public"):
        fetch_html("https://example.com")

