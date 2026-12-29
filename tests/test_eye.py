import json
import socket
import subprocess
import sys
import threading

import pytest
import tiktoken

from eye import engine, net, search
from eye.compact import render
from eye.net import EyeError, Response
from eye.read import Document, parse


def run(*args, text=""):
    return subprocess.run(
        [sys.executable, "-m", "eye", *args],
        input=text,
        capture_output=True,
        encoding="utf-8",
        check=False,
    )


def test_pipe_and_count():
    result = run(
        "-",
        "--stats",
        "-b",
        "85",
        "-f",
        "ярлык",
        text="\n".join([f"Строка {i} из журнала." for i in range(75)] + ["ярлык найден"]),
    )
    assert result.returncode == 0
    assert "ярлык найден" in result.stdout
    assert "saved" in result.stderr and "saved" not in result.stdout
    assert len(tiktoken.get_encoding("cl100k_base").encode_ordinary(result.stdout)) <= 85


def test_html():
    doc = parse(
        Response(
            "https://example.org",
            """<html><title>T</title><nav>Navigation</nav>
    <main><script>hidden()</script><p>Pay <em>only</em> once.</p>
    <pre>if ready:\n    run()</pre><div hidden>ignore</div></main></html>""",
            "text/html",
        )
    )
    assert doc.title == "T"
    assert doc.blocks == ["Pay only once.", "~~~\nif ready:\n    run()\n~~~"]


@pytest.mark.parametrize(
    "xml",
    [
        "<rss><channel><item><title>A</title><link>/a</link><description>news</description></item></channel></rss>",
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>A</title><link href="/a"/><summary>news</summary></entry></feed>',
    ],
)
def test_feed(xml):
    d = parse(Response("https://example.org/feed", xml, "application/xml"))
    assert d.blocks == ["A  https://example.org/a\nnews"]


def test_full_text_and_formatting():
    result = run("-", "--full", "--json", text="\x1b[31mHello\nHello\n<|endoftext|>")
    data = json.loads(result.stdout)
    assert data["stats"]["saved_pct"] == 0
    assert "\x1b" not in data["text"]
    assert data["text"].count("Hello") == 2
    assert data["sources"][0]["url"] == "stdin"


@pytest.mark.parametrize("budget", [40, 70, 123, 256, 512, 1200])
def test_multi_budget(budget):
    docs = [
        Document(
            "Source " + str(i),
            "https://example.com/" + str(i),
            "page",
            ["some text here", "A test " + "more " * 80, "unique important fact"] * 10,
        )
        for i in range(3)
    ]
    text, used, stats = render(docs, "important", budget)
    assert (
        stats["after"] == len(tiktoken.get_encoding("cl100k_base").encode_ordinary(text)) <= budget
    )
    assert "unique important fact" in text
    assert text.count("unique important fact") == len(used)
    assert text.count("https://") == len(used)
    assert stats["omitted_sources"] == 3 - len(used)


def test_budget_error():
    result = run("-", "--json", "--budget", "1", text="short")
    assert result.returncode == 1 and "Budget" in json.loads(result.stdout)["error"]


def test_focus_command():
    doc = Document(
        "T",
        "stdin",
        "text",
        ["Install the useful CLI today."] * 40 + ["~~~\nbrew install tool\n~~~"],
    )
    assert "brew install tool" in render([doc], "install", 26)[0]


def test_unicode_links():
    doc = Document("A", "https://example.org/%D0%AF%2F%20%1B", "wiki", ["body"])
    assert "/Я%2F%20%1B" in render([doc])[0]


def test_web(monkeypatch):
    html = '<div class="result"><a class="result__a" href="//duckduckgo.com/l/?uddg=https%3A%2F%2Fexample.org">Test</a><a class="result__snippet">Description</a></div>'
    monkeypatch.setattr(search, "silent_until", 0)
    monkeypatch.setattr(search, "get", lambda url, **options: Response(url, html, "text/html"))
    docs, notes = search.search("test", "auto", 1)
    assert not notes and docs == [Document("Test", "https://example.org", "web", ["Description"])]


def test_brave(monkeypatch):
    monkeypatch.delenv("BRAVE_SEARCH_API_KEY", raising=False)
    with pytest.raises(EyeError, match="BRAVE_SEARCH_API_KEY"):
        search.search("test", "brave", 3)
    monkeypatch.setenv("BRAVE_SEARCH_API_KEY", "example")

    def fake(url, api_key):
        assert api_key == "example" and url.startswith("https://api.search.brave.com/")
        return Response(
            url,
            '{"web":{"results":[{"title":"Test","url":"https://example.org"}]}}',
            "application/json",
        )

    monkeypatch.setattr(search, "get", fake)
    assert search.search("test", "brave", 1)[0][0].title == "Test"


def test_open_failure_keeps_snippet(monkeypatch):
    doc = Document("Test", "https://example.org", "web", ["body"])

    def fail(url, pages):
        raise EyeError("offline")

    monkeypatch.setattr(engine, "read", fail)
    view = engine.fetch_pages([doc.url], [doc])
    assert view.docs == [doc] and "kept search snippet" in view.warnings[0]


@pytest.mark.parametrize(
    "url", ["file:///test", "https://user@host/", "https://host:9000", "http://host/\x1b"]
)
def test_invalid_url(url):
    with pytest.raises(EyeError):
        net.check_url(url)


@pytest.mark.parametrize("ip", ["64:ff9b::808:808", "2606:4700::1111"])
def test_public_ipv6_address(ip, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(0, 0, 0, "", (ip, 80))])
    assert net.public_ip("example.org", 80) == ip


@pytest.mark.parametrize(
    "ip",
    [
        *("127.0.0.1", "::1", "192.168.0.1", "169.254.169.254", "::ffff:10.0.0.1", "fe80::1%4"),
        *("fec0:0:0:ffff::1", "64:ff9b::192.168.0.1", "2002:7f00:1::", "::127.0.0.1"),
    ],
)
def test_private_address(ip, monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(0, 0, 0, "", (ip, 80))])
    with pytest.raises(EyeError, match="public sites only"):
        net.public_ip("example.org", 80)


@pytest.mark.parametrize("part", ["head", "body"])
def test_a_site_that_never_finishes_its_answer(part, monkeypatch):
    """Each byte arrives in time, so no single read is ever late."""
    server = socket.create_server(("127.0.0.1", 0))
    stop = threading.Event()

    def drip():
        client, _ = server.accept()
        with client:
            client.sendall(b"HTTP/1.1 200 OK\r\n")
            if part == "body":
                client.sendall(b"Content-Type: text/html\r\n\r\n")
            while not stop.wait(0.05):
                try:
                    client.sendall(b"x")
                except OSError:
                    return

    pool = net.urllib3.HTTPConnectionPool
    port = server.getsockname()[1]
    monkeypatch.setattr(net, "public_ip", lambda host, port: "127.0.0.1")
    monkeypatch.setattr(net.urllib3, "HTTPConnectionPool", lambda ip, _: pool(ip, port))
    done = []

    def read():
        with pytest.raises(EyeError, match="example.org did not answer in time"):
            net.fetch("http://example.org/", patience=0.2)
        done.append(True)

    threading.Thread(target=drip, daemon=True).start()
    reader = threading.Thread(target=read, daemon=True)
    reader.start()
    reader.join(6)
    stop.set()
    server.close()
    assert done, "still reading"


def test_empty_stdin():
    assert run("-").returncode == 1


def test_demo_from_package():
    result = run("--demo", "-b", "42", "--json")
    data = json.loads(result.stdout)
    assert "30 days" in data["text"] and "select Update" in data["text"]
    assert data["stats"]["after"] <= 42


def test_wiki_article():
    html = '<main><li>language</li><div id="mw-content-text"><div class="mw-parser-output"><p>Article</p></div></div></main>'
    assert parse(Response("https://example.org", html, "text/html")).blocks == ["Article"]
