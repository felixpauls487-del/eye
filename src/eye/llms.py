"""Find pages of a documentation site through its llms.txt, an index sites publish for AI tools."""

import math
import re
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from html import unescape
from typing import NamedTuple
from urllib.parse import unquote, urljoin, urlsplit

from . import markdown
from .compact import FORM, WORD, topics
from .forms import COMMON, related
from .net import EyeError, check_url, get
from .read import Document, clean

PREFIX = "docs:"
EXAMPLE = "Use docs:react.dev for the list of pages, or docs:react.dev useEffect to read one"
# Sites that had an index in December 2026. The desktop offers them after docs:
SITES = (
    "react.dev",
    "nextjs.org/docs",
    "vuejs.org",
    "svelte.dev/docs/svelte",
    "nuxt.com",
    "vite.dev",
    "vitest.dev",
    "ui.shadcn.com",
    "tanstack.com",
    "docs.expo.dev",
    "bun.com/docs",
    "docs.deno.com",
    "hono.dev",
    "zod.dev",
    "orm.drizzle.team",
    "www.prisma.io/docs",
    "supabase.com",
    "developers.cloudflare.com",
    "vercel.com",
    "docs.docker.com",
    "docs.github.com",
    "docs.stripe.com",
    "redis.io",
    "docs.astral.sh/uv",
    "docs.astral.sh/ruff",
    "docs.pydantic.dev/latest",
    "ai.pydantic.dev",
    "docs.langchain.com",
    "code.claude.com/docs",
    "platform.claude.com",
    "developers.openai.com",
    "modelcontextprotocol.io",
)
PAGES = 3  # Pages to open for one question
LISTS = 3  # Lists to follow from one index, such as one per product
ENTRIES = 10_000  # The longest list we have seen has 2,748
CLOSE = 0.7  # Open another page only when it matches almost as well as the best one
START = 0.4  # How much env counts next to environment
# A list item or a heading that starts with a link.
ENTRY = re.compile(
    rf"\s*(?:[-*+]|\d{{1,4}}[.)]|#{{1,6}})\s+(?:\*\*|__)?{markdown.TITLE}{markdown.ADDRESS}(.*)"
)
HEADING = re.compile(r"(#{1,6})\s+(.+)")
APP = re.compile(r"\s*<(?:!doctype|html|head|body)\b", re.I)
# Another index, unlike llms-full.txt, which holds the text of all pages.
LIST = re.compile(r"/(?:_?llms/.+|llms)\.txt$")
# Words of a question that say nothing about the page. forms.COMMON has the longer ones.
SMALL = frozenset("an as at be by do if in is it my no of on or so to up we".split())


class Entry(NamedTuple):
    title: str
    url: str
    about: str
    section: str


class Index(NamedTuple):
    title: str
    url: str
    text: str
    entries: list[Entry]


def address(value):
    """The index that docs:SITE or docs:SITE/FOLDER stands for."""
    site = value.removeprefix(PREFIX)
    try:
        parts = check_url(site if "://" in site else "https://" + site)
    except EyeError as exc:
        raise EyeError(EXAMPLE) from exc
    if "." not in parts.hostname:
        raise EyeError(EXAMPLE)
    path = parts.path.rstrip("/")
    return f"{parts.scheme}://{parts.netloc}{path}" + "/llms.txt" * (not path.endswith(".txt"))


def short(url):
    """The part of an index address that follows docs:"""
    return url.partition("://")[2].removesuffix("/llms.txt")


def label(text):
    """A title without its Markdown marks, such as `code` and {#anchor}."""
    text = re.sub(r"(?<=\S)\s+\{#[\w.:-]{1,100}\}|[`*]|\\(?=[^\w\s])", "", text)
    return clean(unescape(text))


def entries(text, base):
    """The pages an index lists. The sentences around the list often instruct agents."""
    sections, found = {}, {}
    for line in text.replace("\r", "").split("\n"):
        heading, match = HEADING.match(line), ENTRY.match(line)
        if heading:
            depth = len(heading[1])
            sections = {level: name for level, name in sections.items() if level < depth}
            if depth > 1:
                sections[depth] = label(match[1] if match else heading[2])
        if not match or len(found) == ENTRIES:
            continue
        try:
            url = urljoin(base, match[2])
            check_url(url)
        except (ValueError, EyeError):
            continue
        title = label(match[1])
        about = "" if heading else label(match[3]).lstrip(" _:–—-")
        if title and url != base:
            found.setdefault(url, Entry(title, url, about, " · ".join(sections.values())))
    # A whole book in one file also has a few lists of links.
    size = sum(not line.isspace() for line in text.splitlines(keepends=True))
    return list(found.values()) if len(found) > size / 20 else []


def load(url, above=True):
    """Read an index. If there is none, try the folders above it."""
    host = urlsplit(url).hostname
    problem = EyeError(f"{host} has no llms.txt, so eye cannot find its pages. Use a search")
    for _ in range(6):
        try:
            response = get(url)
        except EyeError as exc:
            if "returned HTTP 4" not in str(exc):
                raise
            # Some servers answer 403 for a missing file, but it can also be a refusal.
            problem = problem if str(exc).endswith(("404", "410")) else exc
        else:
            # Some sites answer every address with the page of their app.
            if not APP.match(response.text):
                name = re.search(r"^#[ \t]+(.+)$", response.text, re.M)
                title = (label(name[1]) if name else "") or host
                found = entries(response.text, response.url)
                return Index(title, response.url, response.text, found)
        if not above or urlsplit(url).path.count("/") < 2:
            break
        url = urljoin(url, "../llms.txt")
    raise problem


def listing(value):
    """The pages of a site as one document. Some sites put their whole text here instead."""
    index = load(address(value))
    if not index.entries:
        _, blocks, links = markdown.read(index.text, index.url)
        return Document(short(index.url), index.url, "text", blocks, links)
    blocks, section = [], ""
    for entry in index.entries:
        if entry.section != section:
            section = entry.section
            blocks.append(section)
        blocks.append(f"{entry.title}  {entry.url}\n{entry.about}".strip())
    links = [(entry.title, entry.url) for entry in index.entries]
    return Document(f"{index.title} · {len(links)} pages", index.url, "docs", blocks, links)


def terms(text):
    return {part for word in WORD.findall(text.casefold()) for part in (word, *word.split("_"))}


def subject(query):
    """The words of a question that name its topic."""
    found = topics(query)
    return found - COMMON - SMALL or found


def best(found, query):
    """(score, entry) for the entries that match. Titles and rare words count more."""
    target = subject(query)
    rows = [
        (
            (3, terms(entry.title)),
            (2, terms(unquote(urlsplit(entry.url).path))),
            (1, terms(entry.about)),
            (0.5, terms(entry.section)),
        )
        for entry in found
    ]
    forms = related(target, set().union(*(words for row in rows for _, words in row)))

    def match(word, words):
        if word in words:
            return 1
        if forms[word] & words:
            return FORM
        near = (w for w in words if min(len(w), len(word)) > 2)
        return START if any(w.startswith(word) or word.startswith(w) for w in near) else 0

    count = Counter(w for row in rows for w in target if any(match(w, words) for _, words in row))
    ranked = []
    for row, entry in zip(rows, found, strict=True):
        score = sum(
            math.log1p(len(rows) / count[word])
            * max(size * match(word, words) for size, words in row)
            for word in target
            if count[word]
        )
        if score:
            title = {word for word in row[0][1] if len(word) > 1}
            hits = sum(word in target or any(word in forms[w] for w in target) for word in title)
            # "Hooks" is a better answer to "hooks" than "Rules of Hooks".
            ranked.append((score * (1 + hits / max(1, len(title)) / 2), entry))
    # Versions of one page can tie. The page nearest to the root describes the usual one.
    return sorted(ranked, key=lambda row: (-round(row[0], 6), row[1].url.count("/")))


def follow(found, query):
    """Pages of this index and of the lists it points to, such as one list per product."""
    lists = [entry for _, entry in best(found, query) if LIST.search(entry.url)][:LISTS]
    pages = [entry for entry in found if not entry.url.endswith(".txt")]
    trouble = []

    def inside(entry):
        try:
            return load(entry.url, above=False).entries
        except EyeError as exc:
            trouble.append(exc)
            return None

    with ThreadPoolExecutor(LISTS) as pool:
        for entry, inner in zip(lists, pool.map(inside, lists), strict=True):
            if inner == []:  # The text itself. The prefix makes eye read it as Markdown.
                pages.append(entry._replace(url=PREFIX + entry.url))
            for item in inner or ():
                if not item.url.endswith(".txt"):
                    pages.append(item._replace(section=f"{entry.title} · {item.section}"))
    return pages, trouble


def page(url):
    """What the addresses of one page share: /learn, /learn.md and /learn?id=hooks."""
    parts = urlsplit(url)
    return parts.hostname, re.sub(r"(?:/index)?(?:\.html)?(?:\.mdx?)?$|/$", "", parts.path)


def find(value, query, limit=PAGES, close=CLOSE):
    """The pages of a site that match the words, as search results. The words are not sent."""
    index = load(address(value))
    if not index.entries:
        return [Document(short(index.url), PREFIX + index.url, "docs", [])]
    pages, trouble = follow(index.entries, query)
    ranked, chosen, seen = best(pages, query), [], set()
    for score, entry in ranked:
        if len(chosen) == limit or score < close * ranked[0][0]:
            break
        # The same page for another version or framework ends alike and has the same score.
        place = page(entry.url)
        same = {place, (place[1].rsplit("/", 1)[-1], round(score, 6))}
        if seen.isdisjoint(same):
            chosen.append(entry)
        seen |= same
    if chosen:
        return [Document(e.title, e.url, "docs", [e.about or e.section]) for e in chosen]
    if trouble:
        raise trouble[0]
    others = [PREFIX + short(entry.url) for entry in index.entries if LIST.search(entry.url)]
    hint = f" Try its other lists: {', '.join(others[:5])}" if others else ""
    raise EyeError(f"No page in {index.url} matches these words.{hint}")


def mentioned(doc, target):
    words = set(WORD.findall(" ".join([doc.title, *doc.blocks]).casefold()))
    forms = related(target, words)
    return {word for word in target if word in words or forms[word]}


def relevant(docs, query):
    """Of the pages that were read, keep those that mention the most words of the question."""
    counts = [len(mentioned(doc, subject(query))) for doc in docs]
    return [doc for doc, count in zip(docs, counts, strict=True) if count == max(counts)]


def missing(docs, query):
    """Words of the question that no page mentions."""
    target = subject(query)
    return sorted(target.difference(*(mentioned(doc, target) for doc in docs)))
