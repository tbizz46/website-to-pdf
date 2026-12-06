"""Bounded public HTTP fetching with pinned DNS results and validated redirects."""

import http.client
import ipaddress
import socket
import ssl
import time
from base64 import b64encode
from email.message import Message
from urllib.parse import unquote, urljoin, urlsplit, urlunsplit
from urllib.request import getproxies, proxy_bypass

MAX_BYTES = 5 * 1024 * 1024
TIMEOUT = 15


class ConversionError(ValueError):
    """A user-facing conversion failure."""


def public_target(url: str) -> tuple[str, str, int, str, str]:
    try:
        parts = urlsplit(url)
        if parts.scheme not in {"http", "https"} or not parts.hostname:
            raise ConversionError("Enter a complete http:// or https:// URL.")
        if parts.username is not None or parts.password is not None:
            raise ConversionError("URLs containing credentials are unsupported.")
        hostname = parts.hostname.encode("idna").decode("ascii")
        port = parts.port or (443 if parts.scheme == "https" else 80)
        if port not in {80, 443}:
            raise ConversionError("Only standard website ports (80 and 443) are supported.")
        addresses = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
        ips = [entry[4][0] for entry in addresses]
        if not ips or any(not ipaddress.ip_address(ip).is_global for ip in ips):
            raise ConversionError("Only public internet addresses are supported.")
        path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        return parts.scheme, hostname, port, ips[0], path
    except (ValueError, UnicodeError, OSError) as exc:
        if isinstance(exc, ConversionError):
            raise
        raise ConversionError("The URL is invalid or its hostname cannot be resolved.") from exc


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, hostname: str, port: int, address: str, proxy=None):
        super().__init__(hostname, port, timeout=TIMEOUT, context=ssl.create_default_context())
        self.address = address
        self.proxy = proxy

    def connect(self):
        if self.proxy:
            proxy_host, proxy_port, headers = self.proxy
            tunnel = http.client.HTTPConnection(proxy_host, proxy_port, timeout=self.timeout)
            tunnel.set_tunnel(self.address, self.port, headers=headers)
            try:
                tunnel.connect()
            except Exception:
                tunnel.close()
                raise
            raw = tunnel.sock
        else:
            raw = socket.create_connection((self.address, self.port), self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


def configured_proxy(scheme: str, hostname: str):
    value = getproxies().get(scheme)
    if not value or proxy_bypass(hostname):
        return None
    proxy = urlsplit(value)
    if proxy.scheme != "http" or not proxy.hostname:
        raise ConversionError("Only HTTP outbound proxies are supported in this prototype.")
    headers = {}
    if proxy.username is not None:
        credentials = f"{unquote(proxy.username)}:{unquote(proxy.password or '')}"
        headers["Proxy-Authorization"] = "Basic " + b64encode(credentials.encode()).decode()
    return proxy.hostname, proxy.port or 80, headers


def fetch_resource(url, *, max_bytes=MAX_BYTES, allowed_url=None, deadline=None,
                   include_status=False):
    """Fetch bytes using validated IPs, including on every redirect.

    A caller may further restrict destinations and supply a monotonic deadline.
    The CLI also runs conversions in a process with an overall deadline.
    """
    for _ in range(6):
        if deadline is not None and time.monotonic() >= deadline:
            raise ConversionError("The conversion exceeded its time limit.")
        if allowed_url is not None and not allowed_url(url):
            raise ConversionError("The resource destination is outside the permitted website.")
        scheme, hostname, port, address, path = public_target(url)
        proxy = configured_proxy(scheme, hostname)
        connection = (
            PinnedHTTPSConnection(hostname, port, address, proxy)
            if scheme == "https"
            else http.client.HTTPConnection(
                proxy[0] if proxy else address, proxy[1] if proxy else port, timeout=TIMEOUT)
        )
        if deadline is not None:
            connection.timeout = max(0.1, min(TIMEOUT, deadline - time.monotonic()))
        host_header = f"[{hostname}]" if ":" in hostname else hostname
        default_port = 443 if scheme == "https" else 80
        if port != default_port:
            host_header += f":{port}"
        try:
            headers = {
                "Host": host_header,
                "User-Agent": "WebsiteToPDF/0.1",
                "Accept": "*/*",
                "Accept-Encoding": "identity",
            }
            request_target = path
            if scheme == "http" and proxy:
                ip_host = f"[{address}]" if ":" in address else address
                request_target = f"http://{ip_host}:{port}{path}"
                headers.update(proxy[2])
            connection.request("GET", request_target, headers=headers)
            response = connection.getresponse()
            if response.status in {301, 302, 303, 307, 308}:
                destination = response.getheader("Location")
                if not destination:
                    raise ConversionError("The website returned an invalid redirect.")
                url = urljoin(url, destination)
                continue
            if response.status != 200 and not include_status:
                raise ConversionError(f"The website returned HTTP {response.status}.")
            content_type = response.getheader("Content-Type", "")
            encoding = response.getheader("Content-Encoding", "identity").lower()
            if encoding != "identity":
                raise ConversionError("The website returned an unsupported compressed response.")
            chunks = []
            size = 0
            while True:
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        raise ConversionError("The conversion exceeded its time limit.")
                    if connection.sock is not None:
                        connection.sock.settimeout(min(TIMEOUT, remaining))
                chunk = response.read1(min(65536, max_bytes + 1 - size))
                if not chunk:
                    break
                size += len(chunk)
                if size > max_bytes:
                    raise ConversionError(f"The resource exceeds its {max_bytes // 1048576} MB limit.")
                chunks.append(chunk)
            result = (b"".join(chunks), content_type, url)
            return (*result, response.status) if include_status else result
        except (OSError, http.client.HTTPException, LookupError, ValueError) as exc:
            if isinstance(exc, ConversionError):
                raise
            raise ConversionError("The webpage could not be loaded. Check its URL and try again.") from exc
        finally:
            connection.close()
    raise ConversionError("The website redirected too many times.")


def fetch_html(url: str) -> tuple[str, str]:
    data, content_type, final_url = fetch_resource(url)
    metadata = Message()
    metadata["Content-Type"] = content_type
    if metadata.get_content_type() not in {"text/html", "application/xhtml+xml"}:
        raise ConversionError("This URL does not point to an HTML webpage.")
    try:
        return data.decode(metadata.get_content_charset() or "utf-8", errors="replace"), final_url
    except LookupError as exc:
        raise ConversionError("The website returned an unsupported text encoding.") from exc

