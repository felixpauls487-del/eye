"""Shared retrieval and selection for one-shot and interactive use."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from importlib.resources import files

from .compact import render, words
from .net import EyeError, Response
from .read import Document, parse, read
from .search import search


@dataclass
class View:
    """One in-memory result set. Changing focus never repeats a request."""

    docs: list[Document]
    focus: str = ""
    warnings: list[str] = field(default_factory=list)

    def report(self, budget=None, full=False):
        if budget is None and self.docs[0].url == "demo://maps":
            budget = 42
        return render(self.docs, self.focus, budget, full)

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


def expand(value):
    if value.startswith("gh:"):
        if not re.fullmatch(r"gh:[\w.-]+/[\w.-]+", value):
            raise EyeError("Use gh:owner/repository")
        return "https://github.com/" + value[3:]
    return value


def fetch_pages(urls, results=None, pages=None):
    notes = []
    docs = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [pool.submit(read, url, pages) for url in urls]
        for i, task in enumerate(tasks):
            try:
                docs.append(task.result())
            except EyeError as exc:
                note = f"source {i + 1}: {exc}"
                if results:
                    docs.append(results[i])
                    note += " (kept search snippet)"
                notes.append(note)
    if not docs:
        raise EyeError(" | ".join(notes))
    return View(docs, warnings=notes)


def open_results(results, focus):
    view = fetch_pages([d.url for d in results], results)
    view.focus = focus
    return view


def lookup(items, *, source="auto", limit=5, count=None, focus="", pages=None):
    if any("://" in x or x.startswith("gh:") for x in items):
        if (
            count
            or len(items) > 5
            or not all(x.startswith(("https://", "http://", "gh:")) for x in items)
        ):
            raise EyeError("Pass up to 5 URLs or gh:owner/repo. Use --focus for terms")
        view = fetch_pages([expand(x) for x in dict.fromkeys(items)], pages=pages)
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
