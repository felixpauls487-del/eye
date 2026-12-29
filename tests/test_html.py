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
        ("<table><tr><td><p>timeout</p><td><p>30 s</p></table>", ["timeout | 30 s"]),
        ("<table><tr><td><p>a<p>b<td>c</table>", ["a b | c"]),
        (f"<table><tr><td><p>{LONG * 9}<p>b<td><p>c</table>", [LONG * 9, "b", "c"]),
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


def test_a_form_around_the_whole_page_is_not_a_search_box():
    search = "<form action=/search><p>Search this site</p></form>"
    page = f"<h1>Tariffs</h1><p>{LONG}</p>"
    assert read(f"<body><form id=aspnetForm>{page}</form></body>").blocks == ["Tariffs", LONG]
    assert read(f"<body>{search}{page}</body>").blocks == ["Tariffs", LONG]


def test_labels_and_menus_outside_paragraphs_stay_out():
    menu = "".join(f"<a href='/{n}'>A long menu entry number {n}</a> " for n in range(9))
    assert read(f"<div>Share</div><div>{menu}</div><p>A paragraph.</p>").blocks == ["A paragraph."]


def test_warnings_in_asides_are_kept_but_menus_are_not():
    menu = "<aside><p>On this page</p><ul><li><a href=/a>First part of it</a></li></ul></aside>"
    page = read(
        f"<aside><p>Subscribe to our newsletter about everything.</p></aside><main><p>{LONG}</p>"
        "<aside class=caution><p>Never do this in production.</p></aside>"
        "<aside><b>Important:</b> one database is free.<aside>Not two.</aside></aside>"
        f"{menu}<aside class=sidebar><p>Popular today</p></aside></main>"
    )
    assert page.blocks == [
        LONG,
        "Never do this in production.",
        "Important: one database is free.",
        "Not two.",
    ]
    # A page that does not mark its article, such as an RFC.
    page = read(
        f"<body><div><p>{LONG}</p>\n<aside><p>Not in use.</p></aside></div>"
        "<div>x</div><aside><p>About the author.</p></aside></body>"
    )
    assert page.blocks == [LONG, "Not in use."]


def test_page_without_paragraphs_keeps_short_text():
    assert read("<div>Hello</div><div>World</div>").blocks == ["Hello", "World"]


@pytest.mark.parametrize("hidden", ["hidden", "hidden=until-found"])
def test_folded_sections_and_tabs_are_read(hidden):
    page = read(
        "<main><h2><button aria-expanded=false aria-controls=a1>Can I get a refund?</button></h2>"
        f"<div id=a1 {hidden}><p>Yes, within 14 days.</p></div>"
        "<h2>Install <button>Copy link</button></h2>"
        "<div role=tabpanel><p>npm install</p></div><div role=tabpanel hidden><p>yarn add</p></div>"
        "<div hidden><p>Loading</p></div></main>"
    )
    assert page.blocks == [
        "Can I get a refund?",
        "Yes, within 14 days.",
        "Install",
        "npm install",
        "yarn add",
    ]


@pytest.mark.parametrize(
    "page", ["Hello <b>World</b>", "<a href='/'>Hello</a> World", "Hello<br>World"]
)
def test_page_of_bare_text(page):
    assert read(page).blocks == ["Hello World"]


def test_one_small_article_does_not_replace_the_page():
    card = f"<article><h3>Related</h3><p>{LONG} {LONG}</p></article>"
    assert read(f"<main><p>{LONG * 4}</p>{card}</main>").blocks[0] == LONG * 4
    page = f"<main><p>Share this page</p><article><p>{LONG * 4}</p></article></main>"
    assert read(page).blocks == [LONG * 4]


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


def test_half_an_emoji_does_not_stop_the_output():
    """JSON can hold one where a site cut a text. No file or terminal takes it."""
    doc = read("<h1>Title \ud83d</h1><p>Broken \ud83d text</p><pre>x = '\ude00'</pre>")
    assert doc.blocks == ["Title", "Broken text", "~~~\nx = ''\n~~~"]
    assert doc.title.encode("utf-8")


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
