"""Small, bounded public HTTP client. Redirects undergo the same checks as inputs."""

import codecs
import ipaddress
import json
import re
import socket
import ssl
import threading
import time
from dataclasses import dataclass
from string import punctuation
from urllib.parse import quote, urljoin, urlsplit

import urllib3

from . import __version__, cache

LIMIT = 4 * 1024 * 1024
WHOLE = 5  # A page with its redirects may take this many times the wait for one answer.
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


def refused(host, status, spent=False):
    """What an answer without a page means. Other modules look for the first sentence."""
    if status == 429 or spent:
        hint = ". Too many requests, try again later"
    elif status in (401, 403):
        hint = ". The site does not show this page to programs"
    elif status in (404, 410):
        hint = ". There is no such page"
    else:
        hint = ". The site has a problem, try again later" if status >= 500 else ""
    return EyeError(f"{host} returned HTTP {status}{hint}")


def unreachable(host, exc):
    """Why there was no answer at all."""
    if isinstance(exc, socket.gaierror):
        return EyeError(
            f"Cannot find the site {host}. Check the address and your internet connection"
        )
    if isinstance(exc, (ssl.SSLError, urllib3.exceptions.SSLError)):
        return EyeError(f"The certificate of {host} is not valid, so eye did not open the site")
    late = isinstance(exc, (TimeoutError, urllib3.exceptions.TimeoutError))
    # urllib3 counts a refused connection as a timeout.
    if late and not isinstance(exc, urllib3.exceptions.NewConnectionError):
        return EyeError(f"{host} did not answer in time. Try again later")
    if isinstance(exc, (OSError, urllib3.exceptions.HTTPError)):
        return EyeError(f"Cannot connect to {host}. Check your internet connection or try later")
    return EyeError(f"Could not read {host} ({type(exc).__name__})")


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


NAT64 = ipaddress.ip_network("64:ff9b::/96")


def local(ip):
    """Whether an address belongs to a private network, also one written inside an IPv6 address."""
    if not ip.is_global or ip.is_multicast:
        return True
    if ip.version == 4:
        return False
    if ip in NAT64:
        # Networks without IPv4 reach public sites this way, so look at the address inside.
        return local(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
    # Forms that no public site uses any more: fec0::1, 2002:7f00:1:: and ::127.0.0.1
    return ip.is_site_local or ip.sixtofour is not None or int(ip) < 1 << 32


def public_ip(host, port):
    addresses = [row[4][0] for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    for addr in addresses:
        if "%" in addr or local(ipaddress.ip_address(addr)):
            raise EyeError("eye opens public sites only, not addresses inside a private network")
    if not addresses:
        raise EyeError("No public address found")
    return next((a for a in addresses if ":" not in a), addresses[0])


# Python names for the encodings that web pages use. Browsers read some of them as a superset.
CHARSETS = {
    **{f"windows-{n}": f"cp{n}" for n in range(1250, 1259)},
    **{f"iso-8859-{n}": f"iso8859-{n}" for n in range(2, 17) if n != 12},
    **dict.fromkeys(("iso-8859-1", "latin1", "us-ascii", "ascii"), "cp1252"),
    **dict.fromkeys(("koi8-r", "koi8-u"), "koi8-u"),
    **dict.fromkeys(("ibm866", "cp866"), "cp866"),
    **dict.fromkeys(("gb2312", "gbk", "gb18030"), "gb18030"),
    **dict.fromkeys(("shift_jis", "shift-jis", "x-sjis", "windows-31j"), "cp932"),
    **dict.fromkeys(("euc-kr", "ks_c_5601-1987"), "cp949"),
    **{name: name for name in ("euc-jp", "big5", "utf-8", "utf-16le", "utf-16be")},
    "utf-16": "utf-16le",
    "macintosh": "mac-roman",
    "x-mac-cyrillic": "mac-cyrillic",
}
DECLARED = re.compile(rb"(?:charset|<\?xml[^>]{0,100}encoding)\s*=\s*[\"']?\s*([\w-]+)", re.I)
MARKS = (
    (codecs.BOM_UTF8, "utf-8"),
    (codecs.BOM_UTF16_LE, "utf-16le"),
    (codecs.BOM_UTF16_BE, "utf-16be"),
)


def guess(data):
    """Read text that is not UTF-8 and does not name its encoding."""
    text = data.decode("utf-8", "replace")
    sample = text[:100_000]
    # A few broken characters do not make a UTF-8 page something else.
    if sample.count("\ufffd") <= len(re.findall("[^\x00-\x7f\ufffd]", sample)):
        return text
    # Russian words are runs of lowercase letters. The wrong table gives capitals or symbols,
    # and accents in other languages stand alone.
    sample = data[:100_000]
    scores = {
        name: sum(map(len, re.findall("[а-яё]{3,}", sample.decode(name, "replace"))))
        for name in ("cp1251", "koi8-r", "cp866")
    }
    best = max(scores, key=scores.get)
    if scores[best] > 0.5 * len(re.findall(rb"[\x80-\xff]", sample)):
        return data.decode(best, "replace")
    return data.decode("cp1252", "replace")


def decode(data, charset=""):
    for mark, name in MARKS:
        if data.startswith(mark):
            return data[len(mark) :].decode(name, "replace")
    charset = charset.split(";")[0].strip(" \"'").lower()
    if not charset.startswith("utf-16"):
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            pass
    if charset not in CHARSETS and (match := DECLARED.search(data[:4096])):
        charset = match[1].decode("ascii", "replace").lower()
    codec = CHARSETS.get(charset, "utf-8")
    return guess(data) if codec == "utf-8" else data.decode(codec, "replace")


def get(url, **options):
    """Read a public address, or take a recent copy where the program allows it."""
    if options.get("api_key") or options.get("script"):
        return fetch(url, **options)
    check_url(url)
    copy = cache.load(url)
    if copy and (isinstance(copy[1], str) or options.get("allow_pdf")):
        return Response(*copy)
    response = fetch(url, **options)
    cache.save(url, response.url, response.text, response.mime)
    return response


def fetch(url, *, patience=9, **options):
    """Read a public address within a fixed time, however slowly the site sends it.

    The timeout of a socket starts again with every byte, and a name lookup has none at all.
    """
    result = []
    until = time.monotonic() + WHOLE * patience

    def work():
        try:
            result.append(download(url, until, patience, **options))
        except BaseException as exc:
            result.append(exc)

    # A site that never ends its answer must not keep the program open either.
    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(WHOLE * patience)
    if not result:
        raise unreachable(urlsplit(url).hostname, TimeoutError())
    if isinstance(result[0], BaseException):
        raise result[0]
    return result[0]


def body(response, until):
    """Up to one byte more than the limit. Stops when the time is over."""
    data = bytearray()
    while len(data) <= LIMIT and (part := response.read1(65536)):
        data += part
        if time.monotonic() > until:
            raise TimeoutError
    return bytes(data)


def download(url, until, patience, *, api_key=None, allow_pdf=False, script=False):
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
                    timeout=urllib3.Timeout(connect=min(4, patience), read=patience),
                    preload_content=False,
                ) as r,
            ):
                if r.status in (301, 302, 303, 307, 308) and r.headers.get("Location"):
                    if api_key:
                        raise EyeError("Refusing API redirect")
                    # Many servers send the address as it is, and the library reads it as Latin-1.
                    place = r.headers["Location"].strip().encode("latin-1", "ignore")
                    url = urljoin(url, quote(place, safe=punctuation))
                    continue
                if r.status in (202, 403, 429) and host == "html.duckduckgo.com":
                    raise EyeError("DuckDuckGo unavailable")
                if r.status != 200:
                    # GitHub answers 403 when an address has used up its ten searches per minute.
                    raise refused(host, r.status, r.headers.get("X-RateLimit-Remaining") == "0")
                mime = r.headers.get("Content-Type", "text/plain").split(";")[0].lower()
                pdf = allow_pdf and mime == "application/pdf"
                if not (
                    pdf
                    or (script and mime in {"application/javascript", "application/ecmascript"})
                    or mime.startswith("text/")
                    or "json" in mime
                    or "xml" in mime
                ):
                    raise EyeError(f"eye reads pages, text and PDF, but this is {mime}")
                data = body(r, until)
                if len(data) > LIMIT:
                    raise EyeError("Response exceeds 4 MiB")
                encoding = r.headers.get("Content-Type", "").lower().partition("charset=")[2]
                return Response(url, data if pdf else decode(data, encoding), mime)
        except (OSError, urllib3.exceptions.HTTPError, ValueError) as exc:
            raise unreachable(host, exc) from exc
    raise EyeError("Too many redirects")
