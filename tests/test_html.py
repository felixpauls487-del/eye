"""No text may disappear because an author left out a tag."""

import time

import pytest

from eye.html import Caption
from eye.net import Response
from eye.read import parse

LONG = "This sentence stands in a plain element and explains something useful."


def read(html):
    return parse(Response("https://example.org/", "<!doctype html>" + html, "text/html"))


@pytest.mark.parametrize(
    ("html", "expected"),
    [
        ("<h1>T</h1><p>One<p>Two<p>Three", ["T", "One", "Two", "Three"]),
        ("<p>One<ul><li>Two</ul><p>Three", ["One", "Two", "Three"]),
        ("<ul><li>One<li>Two<ul><li>Deep</ul><li>Three</ul>", ["One", "Two", "Deep", "Three"]),
        ("<dl><dt>A<dd>first<dt>B<dd>second</dl>", ["A", "first", "B", "second"]),
        ("<table><tr><td>a<td>b<tr><td>c<td>d</table>", ["a | b", "c | d"]),
        ("<table><thead><tr><th>N<tbody><tr><td>1</table>", ["N", "1"]),
        ("<p>One<table><tr><td><p>Cell<p>Inside</table><p>Two", ["One", "Cell", "Inside", "Two"]),
        ("<p>One <b>bold<p>Two</b> end", ["One bold", "Two end"]),
        ("<p>a<br>b</p>", ["a b"]),
        ("<p>First<br><br>Second</p>", ["First", "Second"]),
        ("<li><h3>Name <span>new</span></h3>Text</li>", ["Name new", "Text"]),
        ("<h2>Title<div>Server</div></h2>", ["Title Server"]),
        ("<p>Shown<!-- hidden --></p>", ["Shown"]),
    ],
)
def test_missing_end_tags(html, expected):
    assert read(html).blocks == expected


def test_text_outside_paragraphs_is_kept():
    page = f"<div>{LONG}</div><p>A paragraph.</p>{LONG} Again.<div><span>{LONG}</span> Third.</div>"
    assert read(page).blocks == [LONG, "A paragraph.", f"{LONG} Again.", f"{LONG} Third."]


def test_labels_and_menus_outside_paragraphs_stay_out():
    menu = "".join(f"<a href='/{n}'>A long menu entry number {n}</a> " for n in range(9))
    assert read(f"<div>Share</div><div>{menu}</div><p>A paragraph.</p>").blocks == ["A paragraph."]


def test_page_without_paragraphs_keeps_short_text():
    assert read("<div>Hello</div><div>World</div>").blocks == ["Hello", "World"]


@pytest.mark.parametrize(
    "page", ["Hello <b>World</b>", "<a href='/'>Hello</a> World", "Hello<br>World"]
)
def test_page_of_bare_text(page):
    assert read(page).blocks == ["Hello World"]


def test_old_page_laid_out_with_a_table():
    text = "<br><br>".join(f"{LONG} Part {n}." for n in range(3))
    page = f"<table><tr><td><a href='/'>Home</a><td><font>{text}</font></table>"
    assert read(page).blocks == [f"{LONG} Part {n}." for n in range(3)]


@pytest.mark.parametrize(
    "code",
    [
        "if a:\n    b()",
        "if a:<br>    b()",
        "<div>if a:</div><div>    b()</div>",
        "<div>if a:<br></div><div>    b()<br></div>",
        "<code><span>if a:\n</span><span>    b()</span></code>",
    ],
)
def test_code_keeps_its_lines(code):
    assert read(f"<p>Run:<pre>{code}</pre>").blocks == ["Run:", "~~~\nif a:\n    b()\n~~~"]


def test_captions_of_pictures_are_told_from_text():
    page = f"""<h1>Lake</h1><p>Text before the picture.</p>
    <figure><img src=a><figcaption>A boat <i>on</i> the lake</figcaption></figure>
    <figure><img src=b><figcaption><p>A castle, 1890</p><p>From the north</p></figcaption></figure>
    <div class="thumb"><img src=c><div class="thumbcaption">{LONG}</div></div>
    <table><tr><td><img src=d><div class="infobox-caption">The harbour</div></td></tr>
    <tr><th>Area</th><td>12 km</td></tr>
    <tr><td><span class="media-caption">Flag</span></td><td>Since 1950</td></tr></table>
    <figure><pre>x = 1</pre><figcaption>Listing 1: a value</figcaption></figure>
    <figure><table><caption>Rain</caption><tr><td>May<td>9</table>
    <figcaption>Table 1: rain</figcaption></figure><p>Text after it.</p>"""
    blocks = read(page).blocks
    pictures = [
        "A boat on the lake",
        "A castle, 1890",
        "From the north",
        LONG,
        "The harbour",
    ]
    assert [text for text in blocks if isinstance(text, Caption)] == pictures
    for text in (
        "Area | 12 km",
        "Flag | Since 1950",
        "Listing 1: a value",
        "Rain",
        "Table 1: rain",
    ):
        assert text in blocks
    assert blocks[0] == "Lake" and blocks[-1] == "Text after it."


def test_very_deep_text_is_kept():
    assert "The end." in "".join(read("<p>Start</p>" + "<ul><li>" * 3000 + "The end.").blocks)


@pytest.mark.parametrize(
    "part",
    "<p>a|<li>x|<ul><li>|<dl><dt>a<dd>b|<table><tr><td>a|<tr><td>a|<blockquote>a|a<br>|<pre>a|"
    "<div>|<b><p>a|<li><p>a</p>b</li>|<li><span>a</span>|<h2>Site navigation</h2><nav>x</nav>".split(
        "|"
    ),
)
def test_hostile_pages_take_linear_time(part):
    start = time.perf_counter()
    read("<p>Start</p>" + part * (40_000 // len(part)))
    assert time.perf_counter() - start < 40  # Intel Macs on GitHub can be slow


@pytest.mark.parametrize(
    "part",
    ["<figcaption>a</figcaption>", "<figure><figcaption>a", "<tr><td class=thumbcaption>a"],
)
def test_many_captions_take_linear_time(part):
    start = time.perf_counter()
    read("<p>Start</p><figure><table>" + part * (60_000 // len(part)))
    assert time.perf_counter() - start < 40
