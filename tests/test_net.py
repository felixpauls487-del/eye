"""The HTTP client against a local server in place of a site."""

import socket
import threading

import pytest

from eye import net
from eye.net import EyeError


def serve(monkeypatch, *answers):
    """A local server in place of a site. It sends the given bytes, one answer per request."""
    server = socket.create_server(("127.0.0.1", 0))

    def work():
        for data in answers:
            client, _ = server.accept()
            with client:
                asked.append(client.recv(65536).split(b" ")[1].decode())
                client.sendall(data)
        server.close()

    asked, pool, port = [], net.urllib3.HTTPConnectionPool, server.getsockname()[1]
    monkeypatch.setattr(net, "public_ip", lambda host, port: "127.0.0.1")
    monkeypatch.setattr(net.urllib3, "HTTPConnectionPool", lambda ip, _: pool(ip, port))
    threading.Thread(target=work, daemon=True).start()
    return asked


@pytest.mark.parametrize(
    ("place", "path"),
    [
        ("/wiki/Россия?a=б", "/wiki/%D0%A0%D0%BE%D1%81%D1%81%D0%B8%D1%8F?a=%D0%B1"),
        ("/a b", "/a%20b"),
        ("/a%20b?x=1&y=[2]", "/a%20b?x=1&y=[2]"),
    ],
)
def test_redirect_to_an_address_that_is_not_encoded(place, path, monkeypatch):
    moved = f"HTTP/1.1 302 Found\r\nLocation: {place}\r\nContent-Length: 0\r\n\r\n".encode()
    page = b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\nContent-Length: 2\r\n\r\nok"
    asked = serve(monkeypatch, moved, page)
    response = net.fetch("http://example.org/")
    assert (response.text, response.url) == ("ok", "http://example.org" + path)
    assert asked[1].replace("%5B", "[").replace("%5D", "]") == path


def test_redirect_cannot_leave_the_public_web(monkeypatch):
    moved = b"HTTP/1.1 302 Found\r\nLocation: http://user@example.org/\r\nContent-Length: 0\r\n\r\n"
    serve(monkeypatch, moved)
    with pytest.raises(EyeError, match="public HTTP"):
        net.fetch("http://example.org/")
