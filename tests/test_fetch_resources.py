import socket

import pytest

from website_to_pdf.fetch import ConversionError, fetch_resource


def test_binary_resources_keep_dns_pinning_and_enforce_byte_limit(monkeypatch):
    connections = []

    class Response:
        status = 200

        def getheader(self, key, default=None):
            return {'Content-Type': 'image/png', 'Content-Encoding': 'identity'}.get(key, default)

        def read1(self, size):
            return b'x' * size

    class Connection:
        sock = None

        def __init__(self, hostname, port, address, proxy):
            connections.append((hostname, address))

        def request(self, *args, **kwargs):
            pass

        def getresponse(self):
            return Response()

        def close(self):
            pass

    monkeypatch.setattr(socket, 'getaddrinfo', lambda *args, **kwargs:
                        [(2, 1, 6, '', ('93.184.216.34', 443))])
    monkeypatch.setattr('website_to_pdf.fetch.PinnedHTTPSConnection', Connection)
    with pytest.raises(ConversionError, match='limit'):
        fetch_resource('https://example.com/image.png', max_bytes=8)
    assert connections == [('example.com', '93.184.216.34')]


def test_resource_scope_is_checked_before_dns_or_network(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail('Disallowed URL reached the network')

    monkeypatch.setattr(socket, 'getaddrinfo', unexpected)
    with pytest.raises(ConversionError, match='permitted website'):
        fetch_resource('https://unrelated.example/image.png', allowed_url=lambda url: False)


def test_browser_resources_preserve_http_status_instead_of_becoming_network_errors(monkeypatch):
    from unittest.mock import Mock

    response = Mock()
    response.status = 401
    response.getheader.side_effect = lambda key, default=None: {
        'Content-Type': 'application/json', 'Content-Encoding': 'identity'}.get(key, default)
    response.read1.side_effect = [b'{"anonymous":true}', b'']
    connection = Mock(sock=None)
    connection.getresponse.return_value = response
    monkeypatch.setattr('website_to_pdf.fetch.public_target', lambda url:
                        ('https', 'example.com', 443, '93.184.216.34', '/api/me'))
    monkeypatch.setattr('website_to_pdf.fetch.PinnedHTTPSConnection', lambda *args: connection)
    with pytest.raises(ConversionError, match='HTTP 401'):
        fetch_resource('https://example.com/api/me')
    body, content_type, _, status = fetch_resource('https://example.com/api/me', include_status=True)
    assert (body, content_type, status) == (b'{"anonymous":true}', 'application/json', 401)
