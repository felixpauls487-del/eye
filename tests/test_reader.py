import io
import json
import time

import pytest
from pypdf import PdfWriter
from pypdf.errors import DependencyError
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from eye import engine, search
from eye.compact import render
from eye.net import EyeError, Response
from eye.pdf import page_range
from eye.read import THIN, Document, parse, read_file, read_input, thin


def make_pdf(*texts):
    """Tiny in-memory fixture with a single font and no external files."""
    writer = PdfWriter()
    for text in texts:
        page = writer.add_blank_page(width=300, height=300)
        font = DictionaryObject(
            {
                NameObject("/Type"): NameObject("/Font"),
                NameObject("/Subtype"): NameObject("/Type1"),
                NameObject("/BaseFont"): NameObject("/Helvetica"),
            }
        )
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        stream = DecodedStreamObject()
        stream.set_data(f"BT /F1 11 Tf 40 100 Td ({text}) Tj ET".encode())
        page[NameObject("/Contents")] = stream
    buf = io.BytesIO()
    writer.write(buf)
    buf.seek(0)
    return buf


def test_pdf_selection_and_attribution():
    doc = read_input(make_pdf("Alpha", "Beta", "Charlie"), pages=page_range("2-3"))
    assert doc.source == "pdf"
    assert doc.blocks == ["[p.2] Beta", "[p.3] Charlie"]
    assert page_range("2") == (2, 2)


@pytest.mark.parametrize("shift", range(0, 90, 10))
def test_a_pdf_is_cut_between_sentences(shift):
    """A half of this one says the opposite of the whole."""
    whole = "The supplier shall under no circumstances be liable for lost profits of the customer."
    other = "This part describes the service in detail. "
    doc = read_input(make_pdf(other * 9 + "x" * shift + ". " + whole + " " + other * 9))
    assert any(whole in block for block in doc.blocks)
    assert all(block.startswith("[p.1] ") and len(block) < 500 for block in doc.blocks)


@pytest.mark.parametrize("pages", ["-", "1-", "abc", "5-2", "0", "1-61", "1-2-3"])
def test_invalid_pages(pages):
    with pytest.raises(EyeError):
        page_range(pages)


@pytest.mark.parametrize("problem", [AssertionError("mypy"), NotImplementedError(), KeyError()])
def test_a_damaged_pdf_is_an_error_and_not_a_crash(problem, monkeypatch):
    def broken(*args):
        raise problem

    monkeypatch.setattr("pypdf.PageObject.extract_text", broken)
    with pytest.raises(EyeError, match="Could not parse PDF"):
        read_input(make_pdf("Text"))


def test_pdf_errors():
    with pytest.raises(EyeError, match="OCR"):
        read_input(make_pdf(""))
    with pytest.raises(EyeError, match="PDF has 1"):
        read_input(make_pdf("Hello"), pages=(2, 2))
    with pytest.raises(EyeError, match="only applies"):
        read_input(io.BytesIO(b"text"), pages=(1, 1))


def test_a_pdf_that_only_forbids_printing_is_read(monkeypatch):
    def protect(password):
        writer = PdfWriter(clone_from=make_pdf("Pay within 30 days"))
        writer.encrypt(password, "owner", algorithm="RC4-128")
        data = io.BytesIO()
        writer.write(data)
        return io.BytesIO(data.getvalue())

    assert read_input(protect("")).blocks == ["[p.1] Pay within 30 days"]
    with pytest.raises(EyeError, match="needs a password"):
        read_input(protect("secret"))

    def missing(*args):
        raise DependencyError("cryptography>=3.1 is required for AES algorithm")

    monkeypatch.setattr("pypdf.PdfReader.decrypt", missing)
    with pytest.raises(EyeError, match="this kind of protected PDF"):
        read_input(protect(""))


@pytest.mark.parametrize(
    "prefix,suffix", [("[p.17] ", ""), ("[a/12 2024] ", ""), ("~~~\n", "\n~~~")]
)
def test_window_keeps_markers(prefix, suffix):
    doc = Document(
        "T", "stdin", "text", [prefix + "before " * 30 + "key " + "after " * 30 + suffix]
    )
    report = render([doc], "key", 38)
    assert report.stats["after"] <= 38
    assert prefix in report.text and "key" in report.text
    assert report.text.endswith(suffix + "\n")


def test_a_sentence_over_several_lines_stays_whole():
    text = (
        "Terms\n\n"
        "THE SOFTWARE IS PROVIDED AS IS, WITHOUT WARRANTY OF ANY KIND. IN NO EVENT\n"
        "SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR\n"
        "OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT OR OTHERWISE.\n\n"
        "THE AUTHORS SHALL NOT IN ANY WAY AND FOR ANY REASON THAT ONE COULD THINK\n"
        "OF. BE LIABLE.\n\n"
        "1. This document does not define how the origin server identifies the\n"
        "   user, nor how it counts requests.\n"
        "2. A second item.\n" + "Something else entirely.\n" * 40
    )
    doc = read_input(io.BytesIO(text.encode()))
    assert doc.blocks[1].startswith("THE SOFTWARE") and doc.blocks[1].endswith("OTHERWISE.")
    assert doc.blocks[2].endswith("THINK\nOF. BE LIABLE.")
    assert doc.blocks[3].endswith("the\n   user, nor how it counts requests.")
    assert doc.blocks[4] == "2. A second item."
    assert "IN NO EVENT" in render([doc], "liable claim", 60).text


@pytest.mark.parametrize(
    "text",
    [
        "9ce7ab5 Find the line of code that sets a name\n9339956 Release the new version today\n"
        "91bbeb0 Show saved tokens and offer the search of the whole web\n",
        "2024-01-01 12:00:00 INFO worker started and waits for the next job to run\n" * 3,
        "id,name,city\n1,anna maria lopez garcia de la torre,madrid\n2,bo,oslo\n",
        "the first of these names\nthe second name\nthe third and the longest of all the names here\n",
        "server: main\nport: 8080\ntimeout: 30\n",
    ],
)
def test_logs_tables_and_lists_keep_their_lines(text):
    assert read_input(io.BytesIO(text.encode())).blocks == text.splitlines()


def test_local_file(tmp_path):
    local = tmp_path / "записи.txt"
    local.write_text("Только локально", encoding="utf-8")
    doc = read_file(local)
    assert doc.blocks == ["Только локально"]
    assert doc.url == local.name
    with pytest.raises(EyeError, match="local file"):
        read_file(tmp_path)
    with pytest.raises(EyeError, match="Expected UTF-8"):
        read_input(io.BytesIO(b"\x00bin\x00"))


@pytest.mark.parametrize(
    "items, expected",
    [
        ("<li>One <em>two</em>.</li><li>Three</li>", ["One two.", "Three"]),
        ("<li><p>First</p><p>Second</p></li>", ["First", "Second"]),
        ("<li>X<ul><li>X</li></ul>X</li>", ["X", "X", "X"]),
        (
            "<li><div>Before<ul><li>Inside</li></ul>After</div></li>",
            ["Before", "Inside", "After"],
        ),
        (
            "<li>A<ul><li>B<ol><li>C</li></ol>D</li><li>E</li></ul>F</li>",
            ["A", "B", "C", "D", "E", "F"],
        ),
        (
            "<li>Pre<em>fix</em><p>First</p>between<p>Second</p>post<b>fix</b>.</li>",
            ["Prefix", "First", "between", "Second", "postfix."],
        ),
    ],
)
def test_list_block_order(items, expected):
    doc = parse(Response("https://example.org", f"<ul>{items}</ul>", "text/html"))
    assert doc.blocks == expected


def test_list_links_and_focus():
    detail = "word " * 100
    html = (
        '<main><nav><a href="/skip">Skip</a></nav><ol>'
        '<li>For <a href="/v2">version 2</a> only.'
        f"<ul><li>{detail}</li></ul>"
        'Go <a href="/next">next</a>.'
        "<table><tr><td>A</td><td>B</td></tr></table>"
        "<pre>call()</pre>Done</li></ol></main>"
    )
    doc = parse(Response("https://example.org", html, "text/html"))
    assert doc.blocks == [
        "For version 2 only.",
        detail.strip(),
        "Go next.",
        "A | B",
        "~~~\ncall()\n~~~",
        "Done",
    ]
    assert doc.links == [
        ("version 2", "https://example.org/v2"),
        ("next", "https://example.org/next"),
    ]
    report = render([doc], "version 2", 40)
    assert report.stats["before"] > 40 >= report.stats["after"]
    assert "For version 2 only." in report.text


SCRIPT = "<script>" + "let state = 1;" * 2000 + "</script>"


@pytest.mark.parametrize(
    ("body", "warned"),
    [
        # An app shell: a menu or a name, the rest is scripts.
        ("<h1>app.py</h1><p>History</p>" + SCRIPT, True),
        ("<p>A required part of this site couldn’t load. Try a different browser.</p>", True),
        ("<p>Please enable JavaScript to continue.</p>", True),
        ("<p>Включите JavaScript, чтобы продолжить.</p>", True),
        ("<noscript>You need JavaScript to run this app.</noscript><p>Board</p>", True),
        # Pages that are simply short, or long pages that mention the same words.
        ("<p>This domain is for use in documentation examples.</p>", False),
        ("<h1>Notes</h1><p>JavaScript is a language.</p>", False),
        ("<noscript><img src='/count.gif'></noscript><p>Hello</p>", False),
        ("<p>Please enable JavaScript. " + "This guide explains how. " * 40 + "</p>", False),
    ],
)
def test_page_without_content_gets_a_warning(monkeypatch, body, warned):
    html = f"<!doctype html><title>Site</title><body>{body}</body>"
    monkeypatch.setattr("eye.read.get", lambda url, **options: Response(url, html, "text/html"))
    view = engine.lookup(["https://example.org/"])
    assert view.warnings == ([THIN] if warned else [])
    assert view.docs[0].blocks[0]


@pytest.mark.parametrize("part", ["<noscript>", "<noscript", "</noscript>", "enable ", "could n"])
def test_hostile_page_takes_linear_time(part):
    doc = Document("Site", "https://example.org/", "page", [(part * 600)[:590]])
    start = time.perf_counter()
    thin("x" * 100 + part * 200000, doc)
    assert time.perf_counter() - start < 5


def test_rendered_and_local_pages_get_no_advice_to_render():
    html = "<!doctype html><title>App</title><body><p>Board</p>" + SCRIPT
    assert not parse(Response("https://example.org/", html, "text/html")).notice


def test_menu_heading_is_removed():
    html = (
        "<main><h2>Repository navigation</h2><nav><a href='/a'>Code</a></nav>"
        "<h1>Guide</h1><nav>Contents</nav><h2>Site navigation</h2><p>How menus work.</p></main>"
    )
    blocks = parse(Response("https://example.org/", html, "text/html")).blocks
    assert blocks == ["Guide", "Site navigation", "How menus work."]


@pytest.mark.parametrize("length", [999, 1000, 1001, 5000])
@pytest.mark.parametrize("field", ["description", "summary", "content"])
def test_feed_lengths(length, field):
    body = ("данные " * length)[: length - 1] + "!"
    item = f"<title>Update</title><link>/item</link><{field}>{body}</{field}>"
    if field == "description":
        xml = f"<rss><channel><item>{item}</item></channel></rss>"
    else:
        xml = f'<feed xmlns="http://www.w3.org/2005/Atom"><entry>{item}</entry></feed>'
    doc = parse(Response("https://example.org/feed", xml, "application/xml"))
    assert doc.links == [("Update", "https://example.org/item")]
    assert doc.blocks == [f"Update  https://example.org/item\n{body}"]
    assert render([doc], budget=72).stats["after"] <= 72


def test_feed_entries_keep_their_whole_text():
    atom = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Version 5</title>'
        '<link href="/5"/><content type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml">'
        "<p>The option was removed.</p><p>Use another.</p></div></content></entry></feed>"
    )
    rss = (
        '<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item>'
        "<title>Limits</title><link>/a</link><description>New limits [...]</description>"
        "<content:encoded>&lt;p&gt;The new limit is 50 per minute.&lt;/p&gt;</content:encoded>"
        "</item></channel></rss>"
    )
    for xml, text in ((atom, "removed. Use another."), (rss, "The new limit is 50 per minute.")):
        doc = parse(Response("https://example.org/feed", xml, "application/xml"))
        assert doc.blocks[0].endswith(text) and "<" not in doc.blocks[0]


def test_feed_entries_without_a_link_are_kept():
    items = (
        "<item><title>First</title><link>/1</link></item>"
        "<item><title>Storm</title><guid>https://example.org/2</guid></item>"
        '<item><title>Notice</title><guid isPermaLink="false">77</guid>'
        "<description>No water on Monday</description></item>"
        "<item><title>Bad</title><link>javascript:alert(1)</link><guid>78</guid></item>"
    )
    xml = f"<rss><channel>{items}</channel></rss>"
    doc = parse(Response("https://example.org/feed", xml, "application/xml"))
    assert doc.blocks == [
        "First  https://example.org/1",
        "Storm  https://example.org/2",
        "Notice\nNo water on Monday",
        "Bad",
    ]
    assert [link for _, link in doc.links] == ["https://example.org/1", "https://example.org/2"]


def test_links():
    html = """<nav><a href="/skip">Nav</a></nav><main>
    <a href="#toc">Here</a><a href="/help">Help</a>
    <a href="/help#more">Help again</a>
    <a href="/api#read">API reference</a>
    <a href="javascript:void(0)">Skip</a></main>"""
    doc = parse(Response("https://example.org/page", html, "text/html"))
    view = engine.View([doc])
    assert len(view.links(5).docs) == 2
    result = view.links(1, "api").report()
    assert result.docs[0].url == "https://example.org/api#read"
    assert "API reference" in result.text


@pytest.mark.parametrize("query", ["C:\\Users\\me\\book.pdf", "./book.pdf", "/tmp/book.pdf"])
def test_paths_never_reach_search(monkeypatch, query):
    monkeypatch.setattr(engine, "search", lambda *a: pytest.fail("unexpected search"))
    with pytest.raises(EyeError, match="--file"):
        engine.lookup([query])


def test_stack_and_papers(monkeypatch):
    def fake(url):
        if "stackexchange" in url:
            items = [
                dict(title="A &amp; B", link="https://example.org/stack", score=3, answer_count=2)
            ]
            data = {"items": items}
        else:
            items = [
                {
                    "title": ["Reading"],
                    "URL": "https://doi.org/example",
                    "published": {"date-parts": [[2024]]},
                }
            ]
            data = {"message": {"items": items}}
        return Response(url, json.dumps(data), "application/json")

    monkeypatch.setattr(search, "get", fake)
    assert search.search("x", "stack", 1)[0][0].title == "A & B"
    assert search.search("x", "papers", 1)[0][0].blocks == ["2024"]
