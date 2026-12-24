"""Small, bounded public HTTP client. Redirects undergo the same checks as inputs."""

import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import urllib3

from . import __version__

LIMIT = 4 * 1024 * 1024
AGENT = f"eye-cli/{__version__} (+https://github.com/felixpauls487-del/eye)"


class EyeError(Exception):
    """An error suitable for display in the terminal."""


@dataclass
class Response:
    url: str
    text: str | bytes
    mime: str

    def json(self):
        try:
            return json.loads(self.text)
        except (ValueError, RecursionError) as exc:
            raise EyeError("Expected JSON from the provider") from exc


def check_url(url):
    try:
        parts = urlsplit(url)
        if (
            parts.scheme not in ("http", "https")
            or not parts.hostname
            or parts.username is not None
            or parts.port not in (None, 80, 443)
            or "\\" in url
            or re.search(r"[\x00-\x20\x7f-\x9f\u202a-\u202e\u2066-\u2069]", url)
        ):
            raise ValueError
        parts.hostname.encode("idna")
        return parts
    except ValueError as exc:
        raise EyeError("Use a public HTTP(S) URL without credentials on port 80 or 443") from exc


def public_ip(host, port):
    addresses = [row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    for addr in addresses:
        ip = ipaddress.ip_address(addr)
        if not ip.is_global or ip.is_multicast or "%" in addr:
            raise EyeError("Local and non-public destinations are disabled")
    if not addresses:
        raise EyeError("No public address found")
    return next((a for a in addresses if ":" not in a), addresses[0])


def decode(data, charset=""):
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        charset = charset.split(";")[0].strip(" \"'").lower()
        if charset not in ("windows-1251", "windows-1252", "iso-8859-1", "gb18030", "shift_jis"):
            charset = "utf-8"
        return data.decode(charset, "replace")


def get(url, *, api_key=None, allow_pdf=False, script=False):
    for _ in range(6):
        parts = check_url(url)
        host = parts.hostname.encode("idna").decode()
        tls = parts.scheme == "https"
        port = parts.port or (443 if tls else 80)
        headers = {
            "User-Agent": AGENT,
            "Host": f"[{host}]" if ":" in host else host,
            "Accept-Encoding": "identity",
        }
        if api_key:
            if not tls or host != "api.search.brave.com" or port != 443:
                raise EyeError("Unexpected API host")
            headers["X-Subscription-Token"] = api_key
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        try:
            ip = public_ip(host, port)
            pool = (
                urllib3.HTTPSConnectionPool(ip, port, server_hostname=host, assert_hostname=host)
                if tls
                else urllib3.HTTPConnectionPool(ip, port)
            )
            with (
                pool,
                pool.urlopen(
                    "GET",
                    path,
                    headers=headers,
                    redirect=False,
                    retries=False,
                    timeout=urllib3.Timeout(connect=4, read=9),
                    preload_content=False,
                ) as r,
            ):
                if r.status in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                    if api_key:
                        raise EyeError("Refusing API redirect")
                    url = urljoin(url, r.headers["Location"])
                    continue
                if r.status in (202, 403, 429) and host == "html.duckduckgo.com":
                    raise EyeError("DuckDuckGo unavailable")
                if r.status != 200:
                    raise EyeError(f"{host} returned HTTP {r.status}")
                mime = r.headers.get("Content-Type", "text/plain").split(";")[0].lower()
                pdf = allow_pdf and mime == "application/pdf"
                if not (
                    pdf
                    or (script and mime in {"application/javascript", "application/ecmascript"})
                    or mime.startswith("text/")
                    or "json" in mime
                    or "xml" in mime
                ):
                    raise EyeError(f"Unsupported content type: {mime}")
                data = r.read(LIMIT + 1)
                if len(data) > LIMIT:
                    raise EyeError("Response exceeds 4 MiB")
                encoding = r.headers.get("Content-Type", "").partition("charset=")[2]
                return Response(url, data if pdf else decode(data, encoding), mime)
        except (OSError, urllib3.exceptions.HTTPError, ValueError) as exc:
            raise EyeError(f"Could not read {host} ({type(exc).__name__})") from exc
    raise EyeError("Too many redirects")
