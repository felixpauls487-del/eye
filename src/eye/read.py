"""Turn HTML, feeds and plain text into ordered passages."""

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
from xml.etree.ElementTree import ParseError

from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .net import EyeError, Response, check_url, get

CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")


def clean(text):
    return " ".join(CONTROLS.sub("", text).split())


@dataclass
class Document:
    title: str
    url: str
    source: str
    blocks: list[str]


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
        yield Document(clean(title) or link, link, "feed", [clean(text)[:1000]])


def html_page(response):
    soup = BeautifulSoup(response.text, "html.parser")
    title = soup.title or soup.find("h1")
    name = clean(title.get_text(" ", strip=True)) if title else urlsplit(response.url).hostname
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
    blocks = []
    selector = "h1,h2,h3,h4,h5,h6,p,pre,li,dt,dd,tr,blockquote,figcaption"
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
    return Document(name or response.url, response.url, "page", blocks)


def parse(response: Response):
    text = response.text
    if ("xml" in response.mime and "html" not in response.mime) or re.match(
        r"\s*(<\?xml[^>]*>\s*)?<(rss|feed|rdf:RDF)\b", text, re.I
    ):
        items = list(feed(text, response.url))
        blocks = [f"{d.title}  {d.url}\n{d.blocks[0]}".strip() for d in items]
        doc = Document(f"Feed · {urlsplit(response.url).hostname}", response.url, "feed", blocks)
    elif "html" in response.mime or re.match(
        r"\s*<(!doctype html|html|body|main|article|h1|p)\b", text, re.I
    ):
        doc = html_page(response)
    else:
        doc = Document(
            urlsplit(response.url).hostname or "stdin",
            response.url,
            "text",
            [CONTROLS.sub("", x).rstrip() for x in text.splitlines() if x.strip()],
        )
    if not any(doc.blocks):
        raise EyeError("No readable text. Try a static page or pipe text into eye -")
    return doc


def read(url):
    return parse(get(url))
