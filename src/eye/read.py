"""Turn HTML, feeds and plain text into ordered passages."""

import re
from dataclasses import dataclass, field
from pathlib import Path
from textwrap import wrap
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import ParseError

from bs4 import BeautifulSoup, Tag
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .net import LIMIT, EyeError, Response, check_url, decode, get
from .pdf import extract_pdf

CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(text):
    return " ".join(CONTROLS.sub("", text).split())


@dataclass
class Document:
    title: str
    url: str
    source: str
    blocks: list[str]
    links: list[tuple[str, str]] = field(default_factory=list, repr=False)
    notice: str = ""


RENDER = " Try --render"
THIN = "Almost no text found. The page may need JavaScript." + RENDER
# Texts that sites show instead of the page. Only checked when there is little else.
FAILED = re.compile(
    r"(?:enable|requires?|need|without|включите) javascript|"
    r"javascript (?:is|must be) (?:not |currently )?(?:disabled|enabled|required|available|off)|"
    r"(?:could ?n[o'’]t|could not|unable to|failed to) load|verify (?:that )?you are (?:a )?human|"
    r"checking your browser",
    re.I,
)


def asks_for_scripts(html):
    """Look inside <noscript>. Splitting stays fast on a page with many unclosed tags."""
    parts = html.casefold().split("<noscript")[1:]
    return any("javascript" in part.split("</noscript", 1)[0] for part in parts)


def thin(html, doc):
    """Tell a menu, an app shell or an error text from a page that is simply short."""
    size = sum(map(len, doc.blocks))
    if doc.source != "page" or size >= 600:
        return False
    return size < len(html) * 0.01 or any(map(FAILED.search, doc.blocks)) or asks_for_scripts(html)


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
        title = item.findtext("title") or ""
        href = next(
            (
                link.get("href") or link.text
                for link in item.findall("link")
                if link.get("rel", "alternate") == "alternate"
            ),
            None,
        )
        if not href:
            continue
        try:
            link = urljoin(url, href.strip())
            check_url(link)
        except (ValueError, EyeError):
            continue
        text = (
            item.findtext("summary")
            or item.findtext("description")
            or item.findtext("content")
            or ""
        )
        if "<" in text:
            text = BeautifulSoup(text, "html.parser").get_text(" ", strip=True)
        yield Document(clean(title) or link, link, "feed", [clean(text)])


def html_page(response):
    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title or soup.find("h1")
    name = clean(title.get_text(" ", strip=True)) if title else urlsplit(response.url).hostname
    for nav in soup.select("nav"):
        # A hidden heading that only names the menu, such as "Repository navigation".
        heading = nav.find_previous_sibling()
        if heading and re.fullmatch("h[1-6]", heading.name):
            if clean(heading.get_text()).casefold().endswith(("navigation", "navigation menu")):
                heading.decompose()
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
    if len(articles) == 1 and len(articles[0].get_text(strip=True)) > 80:
        main = articles[0]
    for tag in main.select("br"):
        if not tag.find_parent("pre"):
            tag.replace_with(" ")
    blocks = []
    selector = "h1,h2,h3,h4,h5,h6,p,pre,li,dt,dd,tr,blockquote,figcaption"
    # Give each inline run its own block, leaving nested lists and tables in place.
    boundaries = set(selector.split(",")) | {"ul", "ol", "table"}
    pending = main.select("li")
    while pending:
        item = pending.pop()
        if not item.select_one(selector):
            continue
        paragraph = None
        for child in list(item.children):
            if isinstance(child, Tag) and child.name in boundaries:
                paragraph = None
            elif isinstance(child, Tag) and child.select_one(selector):
                pending.append(child)
                paragraph = None
            elif paragraph is None:
                paragraph = child.wrap(soup.new_tag("p"))
            else:
                paragraph.append(child)

    for tag in main.select(selector):
        if tag.name != "pre" and tag.select_one(selector):
            continue
        if tag.name == "pre":
            code = CONTROLS.sub("", tag.get_text().replace("\r", "")).strip("\n")
            if code.strip():
                blocks.append("~~~\n" + code + "\n~~~")
        else:
            block = clean(tag.get_text())
            if tag.name == "tr":
                block = " | ".join(clean(x.get_text()) for x in tag.select("td,th"))
            if block:
                blocks.append(block)
    if not blocks:
        blocks = [clean(main.get_text(" ", strip=True))]
    return Document(
        name or response.url, response.url, "page", blocks, list(article_links(main, response.url))
    )


def plain_text(response):
    return Document(
        urlsplit(response.url).hostname or "stdin",
        response.url,
        "text",
        [CONTROLS.sub("", x).rstrip() for x in response.text.splitlines() if x.strip()],
    )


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
        blocks = [
            f"[p.{n}] {part}"
            for n, p in paragraphs
            for part in wrap(clean(p), width=480, break_on_hyphens=False)
        ]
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
        blocks = [f"{d.title}  {d.url}\n{d.blocks[0]}".strip() for d in items]
        doc = Document(
            f"Feed · {urlsplit(response.url).hostname or 'local'}",
            response.url,
            "feed",
            blocks,
            [(d.title, d.url) for d in items],
        )
        if not items:
            doc = plain_text(Response(response.url, "\n".join(xml_lines(text)), response.mime))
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
