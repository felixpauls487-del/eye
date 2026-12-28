"""Shared retrieval and selection for one-shot and interactive use."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from importlib.resources import files
from pathlib import Path
from urllib.parse import urlsplit

from . import llms
from .compact import Selection, render, words
from .net import EyeError, Response
from .packages import SHORTCUTS, package_url
from .read import Document, parse, read
from .search import collect, search


@dataclass
class View:
    """One in-memory result set. Changing focus never repeats a request."""

    docs: list[Document]
    focus: str = ""
    warnings: list[str] = field(default_factory=list)
    baseline_path: Path | None = None

    @cached_property
    def selection(self):
        return Selection(self.docs, self.focus)

    def preview(self, budget=None, full=False):
        if budget is None and self.docs[0].url == "demo://maps":
            budget = 42
        return self.selection.report(budget, full)

    def report(self, budget=None, full=False):
        if budget is None and self.docs[0].url == "demo://maps":
            budget = 42
        return render(self.docs, self.focus, budget, full)

    def warnings_for(self, report):
        notes = self.warnings.copy()
        omitted = report.stats["omitted_sources"]
        if omitted:
            notes.append(f"{omitted} source(s) omitted to fit budget")
        return notes

    def links(self, limit, focus=""):
        links = {}
        for doc in self.docs:
            for title, url in doc.links:
                links.setdefault(url, title)
        if not links:
            raise EyeError("No outgoing links found. Read an HTML page or feed first")
        terms = words(focus)
        ranked = sorted(links, key=lambda url: -len(words(links[url]) & terms))
        docs = [Document(links[url], url, "link", []) for url in ranked[:limit]]
        return View(docs, focus, self.warnings.copy())


def demo(focus=""):
    html = files("eye").joinpath("demo.html").read_text(encoding="utf-8")
    return View([parse(Response("demo://maps", html, "text/html"))], focus or "offline")


PREFIXES = ("gh:", "yt:", "r:", llms.PREFIX, *SHORTCUTS)
ADDRESSES = ("https://", "http://", *PREFIXES)


def expand(value):
    if value.startswith("yt:"):
        if not re.fullmatch(r"yt:[\w-]{11}", value, re.ASCII):
            raise EyeError("Use yt:VIDEO_ID with an 11-character ID")
        return "https://www.youtube.com/watch?v=" + value[3:]
    if value.startswith("r:"):
        if not re.fullmatch(r"r:\w+", value, re.ASCII):
            raise EyeError("Use r:subreddit")
        return "https://www.reddit.com/r/" + value[2:] + "/"
    if value.startswith("gh:"):
        if not re.fullmatch(r"gh:[\w.-]+/[\w.-]+", value):
            raise EyeError("Use gh:owner/repository")
        return "https://github.com/" + value[3:]
    if value.startswith(llms.PREFIX):
        return llms.PREFIX + llms.address(value)
    return package_url(value) or value


def fetch_pages(urls, results=None, pages=None):
    notes = []
    docs = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [pool.submit(read, url, pages) for url in urls]
        for i, task in enumerate(tasks):
            place = f"source {i + 1}: " if len(urls) > 1 else ""
            try:
                doc = task.result()
                docs.append(doc)
                if doc.notice:
                    notes.append(place + doc.notice)
            except EyeError as exc:
                note = f"{place}{exc}"
                if results:
                    docs.append(results[i])
                    note += " (kept search snippet)"
                notes.append(note)
    if not docs:
        raise EyeError(" | ".join(notes))
    view = View(docs, warnings=notes)
    if len(urls) == 1 and not pages and not results and not notes:
        from .changes import snapshot_path

        view.baseline_path = snapshot_path(urls[0], docs[0])
    return view


def open_results(results, focus):
    view = fetch_pages([d.url for d in results], results)
    view.focus = focus
    return view


def subreddit(value, limit):
    url = expand(value)
    try:
        doc = read(url)
        doc.blocks = doc.blocks[:limit]
        doc.links = doc.links[:limit]
        return doc
    except EyeError as exc:
        name = "r/" + value[2:]
        entries, _ = collect("reddit-index", name, 10)
        links = [
            (doc.title, doc.url)
            for doc in entries
            if urlsplit(doc.url).path.lower().startswith("/" + name.lower() + "/")
        ][:limit]
        if not links:
            raise
        return Document(
            name,
            url,
            "subreddit-index",
            [f"{title}  {link}" for title, link in links],
            links,
            notice=f"{exc}. Only links indexed by Hacker News are shown.",
        )


def find(text, source, limit):
    """Search results, or for docs:SITE WORDS the matching pages of that site."""
    site, query = question([text])
    if query:
        return llms.find(site, query, limit, close=0), []
    return search(text, source, limit)


def documentation(site, query, focus=""):
    """Read the pages of a site that answer the question."""
    view = open_results(llms.find(site, query), focus or query)
    # Notes refer to sources by number, so with notes every page stays.
    if not view.warnings:
        view.docs = llms.relevant(view.docs, query)
    if absent := llms.missing(view.docs, query):
        view.warnings.append(f"These pages do not mention: {', '.join(absent)}")
    return view


def question(items):
    """Split docs:SITE WORDS into the site and the words. Other input has no such question."""
    site, *rest = " ".join(items).split() or [""]
    if site.startswith(llms.PREFIX) and not any(x.startswith(ADDRESSES) for x in rest):
        return site, " ".join(rest)
    return "", ""


def lookup(items, *, source="auto", limit=5, count=None, focus="", pages=None):
    site, query = question(items)
    if query:
        if pages:
            raise EyeError("--pages only applies to PDFs")
        return documentation(site, query, focus)
    if len(items) == 1 and items[0].startswith("r:") and not pages:
        doc = subreddit(items[0], limit)
        return View([doc], focus, [doc.notice] if doc.notice else [])
    if any("://" in x or x.startswith(PREFIXES) for x in items):
        if count or len(items) > 5 or not all(x.startswith(ADDRESSES) for x in items):
            raise EyeError("Pass up to 5 URLs or shortcuts. Use --focus for terms")
        view = fetch_pages([expand(x) for x in dict.fromkeys(items)], pages=pages)
        if view.baseline_path and len(items) == 1 and items[0].startswith(PREFIXES):
            from .changes import snapshot_path

            view.baseline_path = snapshot_path(items[0], view.docs[0])
        view.focus = focus
        return view
    if pages:
        raise EyeError("--pages needs a PDF URL, --file or stdin")
    query = " ".join(items).strip()
    if not query:
        raise EyeError("Enter a search query")
    if re.match(r"^(?:[a-zA-Z]:[\\/]|[.~]?[\\/]|[.][.][\\/])", query):
        raise EyeError("For a local document use eye --file PATH")
    docs, notes = search(query, source, limit)
    if count:
        view = open_results(docs[:count], focus or query)
        view.warnings[:0] = notes
        return view
    return View(docs, focus or query, notes)
