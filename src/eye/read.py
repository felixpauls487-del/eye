"""Turn HTML, feeds and plain text into ordered passages."""

import re
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from textwrap import wrap
from urllib.parse import unquote, urljoin, urlsplit
from xml.etree.ElementTree import ParseError

from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from . import html, markdown
from .html import CONTROLS, clean
from .net import LIMIT, EyeError, Response, check_url, decode, get
from .pdf import extract_pdf


@dataclass
class Document:
    title: str
    url: str
    source: str
    blocks: list[str]
    links: list[tuple[str, str]] = field(default_factory=list, repr=False)
    notice: str = ""


ROOM = 480  # Characters. Longer passages are split later and would lose their page or answer.
RENDER = " Try --render"
ARTICLE = frozenset(("main", "article"))
THIN = "Almost no text found. The page may need JavaScript." + RENDER
# Texts that sites show instead of the page. Only checked when there is little else.
FAILED = re.compile(
    r"(?:enable|requires?|need|without|включите) javascript|"
    r"javascript (?:is|must be) (?:not |currently )?(?:disabled|enabled|required|available|off)|"
    r"(?:could ?n[o'’]t|could not|unable to|failed to) load|verify (?:that )?you are (?:a )?human|"
    r"checking your browser",
    re.I,
)


ITEM = re.compile(
    r"\s*(?:[-*+•]|\(?(?:\d{1,3}|[ivxIVX]{1,4}|[a-zA-Z])[.)])\s"
)  # The start of a list item


def expand(soup):
    """Open the sections and tabs that a reader opens with a click. Their text is in the page."""
    folded = set()
    for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "dt"]):
        for button in heading.find_all("button", attrs={"aria-expanded": True}):
            folded.add(button.get("aria-controls"))
            button.name = "span"  # The question itself is on the button.
    for part in soup.find_all(hidden=True):
        found = part["hidden"] == "until-found" or part.get("role") == "tabpanel"
        if found or part.get("id", "") in folded:
            del part["hidden"]


def asks_for_scripts(html):
    """Look inside <noscript>. Splitting stays fast on a page with many unclosed tags."""
    parts = html.casefold().split("<noscript")[1:]
    return any("javascript" in part.split("</noscript", 1)[0] for part in parts)


LITTLE = 600  # Characters. A page with more is never taken for a menu or an error.


def thin(html, doc):
    """Tell a menu, an app shell or an error text from a page that is simply short."""
    size = sum(map(len, doc.blocks))
    if doc.source != "page" or size >= LITTLE:
        return False
    return size < len(html) * 0.01 or any(map(FAILED.search, doc.blocks)) or asks_for_scripts(html)


def pieces(block):
    """Split a long paragraph between sentences."""
    part = ""
    for sentence in re.split(r"(?<=[.!?])\s+", block) if len(block) > ROOM else [block]:
        for text in (
            wrap(sentence, ROOM, break_on_hyphens=False) if len(sentence) > ROOM else [sentence]
        ):
            if part and len(part) + len(text) >= ROOM:
                yield part
                part = ""
            part += " " * bool(part) + text
    if part:
        yield part


def whole_page(soup):
    """The form around a whole page, as ASP.NET writes it. Other forms are for searching or signing in."""
    size = None
    for form in soup.find_all("form", limit=100):
        if form.find_parent("form"):
            continue
        if form.find(["main", "article"]):
            return form
        size = len((soup.body or soup).get_text(strip=True)) if size is None else size
        if len(form.get_text(strip=True)) > size / 2:
            return form
    return None


def article_links(main, base):
    """Keep readable, distinct HTTP(S) destinations in article order."""
    seen = {base.split("#")[0]}
    for anchor in main.select("a[href]"):
        title = clean(anchor.get_text(" ", strip=True))
        if not title:
            continue
        try:
            link = urljoin(base, anchor["href"])
            check_url(link)
        except (ValueError, EyeError):
            continue
        dest = link.split("#")[0]
        if dest not in seen:
            seen.add(dest)
            yield title, link
            if len(seen) > 500:
                break


def entry_text(item):
    """The longest text of a feed entry. The others are often a teaser of it."""
    found = [""]
    for tag in ("summary", "description", "content", "encoded"):
        if (node := item.find(tag)) is None:
            continue
        # XHTML stands in the feed as elements, HTML as text.
        text = ElementTree.tostring(node, encoding="unicode") if len(node) else node.text or ""
        if "<" in text:
            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        found.append(clean(text))
    return max(found, key=len)


def entry_link(item, url):
    """The address of a feed entry, or an empty string. RSS can name it in guid only."""
    guid = item.find("guid")
    links = [
        link.get("href") or link.text
        for link in item.findall("link")
        if link.get("rel", "alternate") == "alternate"
    ][:1]
    # Many feeds have a plain number here without saying that it is no address.
    if guid is not None and re.match(r"\s*https?://", guid.text or ""):
        links.append(guid.text)
    for link in filter(None, links):
        try:
            link = urljoin(url, link.strip())
            check_url(link)
            return link
        except (ValueError, EyeError):
            continue
    return ""


def feed(xml, url):
    try:
        root = ElementTree.fromstring(xml)
    except (ParseError, DefusedXmlException, ValueError) as exc:
        raise EyeError("Cannot parse XML feed") from exc
    for node in root.iter():
        node.tag = node.tag.split("}")[-1]
    for item in root.iter():
        if item.tag not in ("entry", "item"):
            continue
        title, link, text = (
            clean(item.findtext("title") or ""),
            entry_link(item, url),
            entry_text(item),
        )
        if title or link or text:
            yield Document(title or link, link, "feed", [text])


def remarks(soup):
    """Asides that belong to the text, such as warnings and notes. Menus next to it have links."""
    for aside in soup.find_all("aside", limit=300):
        if aside.name != "aside" or aside.find_parent("aside"):
            continue
        inside = aside.find_parent(lambda tag: tag.name in ARTICLE or tag.get("role") == "main")
        # Some pages do not mark the article. There a note stands next to a paragraph.
        near = [*islice(aside.previous_siblings, 3), *islice(aside.next_siblings, 3)]
        if not inside and all(node.name != "p" for node in near):
            continue
        size = len(clean(aside.get_text(" ")))
        linked = sum(len(clean(link.get_text(" "))) for link in aside.find_all("a"))
        if linked < size / 2:
            yield aside


def html_page(response):
    soup = html.Page(response.text, "html.parser")
    if form := whole_page(soup):
        form.name = "div"
    title = soup.title or soup.find("h1")
    name = clean(title.get_text(" ", strip=True)) if title else urlsplit(response.url).hostname
    expand(soup)
    for nav in soup.select("nav"):
        # A hidden heading that only names the menu, such as "Repository navigation".
        heading = nav.find_previous_sibling()
        if heading and re.fullmatch("h[1-6]", heading.name):
            if clean(heading.get_text()).casefold().endswith(("navigation", "navigation menu")):
                heading.decompose()
    for aside in remarks(soup):
        for tag in [aside, *aside.find_all("aside")]:
            tag.name = "blockquote"  # Even a short warning in it is a passage.
    for tag in soup.select(
        "script,style,noscript,svg,iframe,nav,aside,footer,form,button,"
        "template,[hidden],[aria-hidden=true],.sidebar,.headerlink,[role=navigation],"
        ".mw-editsection,.navbox,.reflist,.hatnote,.mw-references-wrap"
    ):
        tag.decompose()
    main = (
        soup.select_one("#mw-content-text .mw-parser-output")
        or soup.select_one("main, [role=main]")
        or soup.body
        or soup
    )
    articles = main.select("article")
    if len(articles) == 1:
        size = len(articles[0].get_text(strip=True))
        # A single card, such as a related post, must not replace the page around it.
        if size > 80 and size > len(main.get_text(strip=True)) / 2:
            main = articles[0]
    blocks = html.blocks(main)
    return Document(
        name or response.url, response.url, "page", blocks, list(article_links(main, response.url))
    )


def flows(first, second):
    """Whether the next line goes on in the middle of a sentence. Licenses are in capitals."""
    second = second.lstrip()
    return second[:1].islower() or (first.isupper() and second.isupper())


def wrapped(lines):
    """Tell a sentence broken at the edge of the page from a log, a table or a list of names."""
    if len(lines) < 2 or sum(len(line.split()) for line in lines) < 5 * len(lines):
        return False
    edge = max(map(len, lines))
    pairs = list(zip(lines, lines[1:], strict=False))
    # The first word of the next line did not fit.
    full = sum(len(a) + 1 + len(b.split()[0]) > edge for a, b in pairs)
    return (
        50 <= edge <= 200
        and full >= len(pairs) * 2 / 3
        and sum(flows(a, b) for a, b in pairs) >= len(pairs) / 3
    )


def paragraphs(lines):
    """Lines of a text as passages. A part of a sentence can say the opposite of the whole."""
    part = []
    for line in [*lines, ""]:
        if part and (not line.strip() or ITEM.match(line)):
            yield from ["\n".join(part)] if wrapped(part) else part
            part = []
        if line.strip():
            part.append(line)


def plain_text(response):
    lines = [CONTROLS.sub("", line).rstrip() for line in response.text.splitlines()]
    return Document(
        urlsplit(response.url).hostname or "stdin", response.url, "text", list(paragraphs(lines))
    )


def is_markdown(response):
    """A web page in Markdown. An index such as llms.txt keeps its lines and their addresses."""
    path = urlsplit(response.url).path.lower()
    return (
        response.url.startswith(("https://", "http://"))
        and (response.mime == "text/markdown" or path.endswith((".md", ".mdx", ".markdown")))
        and not path.endswith(".txt")
    )


def markdown_page(response):
    title, blocks, links = markdown.read(response.text, response.url)
    name = clean(unquote(urlsplit(response.url).path.rstrip("/").rsplit("/", 1)[-1]))
    return Document(title or name or "Markdown", response.url, "text", blocks, links)


def xml_lines(text):
    """One line per element with text, such as the addresses in a sitemap."""
    for node in ElementTree.fromstring(text).iter():
        name = node.tag.split("}")[-1]
        values = [clean(node.text or "")] + [f"{k.split('}')[-1]}={v}" for k, v in node.items()]
        if value := " ".join(filter(None, values)):
            yield f"{name}: {value}"


def parse(response: Response, pages=None):
    text = response.text
    if isinstance(text, bytes):
        title, paragraphs = extract_pdf(text, pages)
        blocks = [f"[p.{n}] {part}" for n, p in paragraphs for part in pieces(clean(p))]
        if not blocks:
            raise EyeError("No PDF text found")
        name = clean(str(title)) if title else clean(response.url.split("?")[0].split("/")[-1])
        return Document(name or "PDF", response.url, "pdf", blocks)
    if pages:
        raise EyeError("--pages only applies to PDFs")
    if ("xml" in response.mime and "html" not in response.mime) or re.match(
        r"\s*(<\?xml[^>]*>\s*)?<(rss|feed|rdf:RDF)\b", text, re.I
    ):
        items = list(feed(text, response.url))
        blocks = [f"{f'{d.title}  {d.url}'.strip()}\n{d.blocks[0]}".strip() for d in items]
        doc = Document(
            f"Feed · {urlsplit(response.url).hostname or 'local'}",
            response.url,
            "feed",
            blocks,
            [(d.title, d.url) for d in items if d.url],
        )
        if not items:
            doc = plain_text(Response(response.url, "\n".join(xml_lines(text)), response.mime))
    elif "html" not in response.mime and is_markdown(response):
        doc = markdown_page(response)
    elif "html" in response.mime or re.match(
        r"\s*<(!doctype html|html|body|main|article|h1|p)\b", text, re.I
    ):
        doc = html_page(response)
    else:
        doc = plain_text(response)
    if not any(doc.blocks):
        raise EyeError("No readable text. Try a static page or pipe text into eye -")
    return doc


def read(url, pages=None):
    from .social import social_page

    if url.startswith("docs:"):
        from .llms import listing

        if pages:
            raise EyeError("--pages only applies to PDFs")
        return listing(url)
    if not pages:
        doc = social_page(url)
        if doc is not None:
            return doc
    response = get(url, allow_pdf=True)
    doc = parse(response, pages)
    if isinstance(response.text, str) and thin(response.text, doc):
        doc.notice = THIN
    return doc


def read_input(stream, name="stdin", pages=None):
    data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise EyeError("Input exceeds 4 MiB")
    if data.startswith(b"%PDF-") or name.lower().endswith(".pdf"):
        return parse(Response(name, data, "application/pdf"), pages)
    utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    if b"\x00" in data[:8192] and not utf16:
        raise EyeError("Expected UTF-8 text, HTML, a feed or a text PDF")
    mime = "text/html" if name.lower().endswith((".html", ".htm")) else "text/plain"
    return parse(Response(name, decode(data), mime), pages)


def read_file(filename, pages=None):
    path = Path(filename)
    try:
        if not path.is_file():
            raise EyeError("Expected a local file. Check the path after --file")
        with path.open("rb") as stream:
            doc = read_input(stream, clean(path.name), pages)
    except (ValueError, OSError) as exc:
        raise EyeError(f"Cannot read local file ({type(exc).__name__})") from exc
    if doc.title == "stdin":
        doc.title = clean(path.name)
    return doc
