"""Explicit imports for the desktop and terminal. Never interpret a drop as a query."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from . import engine, savings
from .changes import snapshot_path
from .net import EyeError, check_url
from .pdf import page_range
from .read import read_file

MAX_SOURCES = 5
WEB = ("https://", "http://")
FILE_TYPES = {".pdf", ".txt", ".md", ".html", ".htm", ".xml", ".rss", ".atom", ".csv"}
PATH = re.compile(r"""^(?:["']?(?:file:|[a-zA-Z]:[\\/]|[/\\]|\.\.?[/\\]|~[/\\]))""")
# Preserve Windows path separators. Do not evaluate shell escapes, variables or commands.
ARG = re.compile(r"""(?:"([^"]+)"|'([^']+)'|((?:\\ |[^\s"'])+))(?=\s|$)""")


def split_drop(text):
    text = text.strip()
    result = []
    while text:
        match = ARG.match(text)
        if not match:
            raise EyeError("Quote each path containing spaces")
        double, single, plain = match.groups()
        result.append(double or single or plain.replace("\\ ", " "))
        if len(result) > MAX_SOURCES:
            raise EyeError("Open up to five files or URLs together")
        text = text[match.end() :].lstrip()
    return result


def sources(values, *, files=True, shortcuts=False):
    """Validate the whole batch before attempting any read. Keep insertion order."""
    result = []
    if not 1 <= len(values) <= MAX_SOURCES:
        raise EyeError("Open up to five files or URLs together")
    for value in values:
        value = str(value).strip()
        if not value or any(ord(c) < 32 for c in value):
            raise EyeError("Invalid input")
        if value.startswith(WEB):
            check_url(value)
            source = value
        elif shortcuts and value.startswith(engine.PREFIXES):
            engine.expand(value)
            source = value
        else:
            if not files:
                raise EyeError("Paste HTTP(S) URLs, or drop files from your file manager")
            if value.startswith("file:"):
                try:
                    uri = urlsplit(value)
                except ValueError as exc:
                    raise EyeError("Invalid file URL") from exc
                if uri.netloc not in ("", "localhost") or uri.query or uri.fragment:
                    raise EyeError("Expected a local file URL")
                value = url2pathname(uri.path)
            if "://" in value or value.startswith(("//", "\\\\")) or "\0" in value:
                raise EyeError("Use HTTP(S) or local files only")
            if Path(value).suffix.lower() not in FILE_TYPES:
                raise EyeError("Choose text, a feed, HTML or a text PDF")
            source = Path(value).absolute()
        if source not in result:
            result.append(source)
    return result


@dataclass(frozen=True)
class Source:
    """One input with the reading options that also identify its snapshot."""

    origin: str | Path
    pages: str | None = None
    ocr: str | None = None
    render: bool = False

    @property
    def local(self):
        return isinstance(self.origin, Path)

    def read(self, limit=5):
        pages = page_range(self.pages) if self.pages else None
        target = str(self.origin) if self.local else engine.expand(self.origin)
        if self.ocr:
            from .extras import scan

            return scan(target, self.local, pages, self.ocr)
        if self.local:
            return read_file(self.origin, pages)
        if self.render:
            from .extras import render_page

            return render_page(target)
        if self.origin.startswith("r:"):
            return engine.subreddit(self.origin, limit)
        return engine.read(target, pages)


@dataclass(frozen=True)
class Item:
    source: Source
    doc: engine.Document
    # The last attempt to read this source failed. The document is an earlier copy.
    stale: bool = False

    @property
    def origin(self):
        return self.source.origin


def gather(inputs, limit=5):
    """Read in parallel. Keep the input order and pair each source with text or an error."""
    with ThreadPoolExecutor(max_workers=MAX_SOURCES) as pool:
        tasks = [pool.submit(source.read, limit) for source in inputs]
        result = []
        for source, task in zip(inputs, tasks, strict=True):
            try:
                result.append((source, task.result(), ""))
            except EyeError as exc:
                result.append((source, None, str(exc)))
    return result


def collect(origins):
    """Use the same bounded readers as eye --file and eye URL."""
    items, notes = [], []
    for index, (source, doc, error) in enumerate(gather([Source(x) for x in origins]), 1):
        if doc is None:
            notes.append(f"#{index} · {error}")
        else:
            items.append(Item(source, doc))
            if doc.notice:
                notes.append(f"#{index} · {doc.notice}")
    if not items:
        raise EyeError(" · ".join(notes) or "Choose a source")
    return items, notes


def context(items, notes=(), focus=""):
    view = engine.View([item.doc for item in items], focus, list(notes))
    if len(items) == 1:
        source = items[0].source
        view.baseline_path = snapshot_path(
            str(source.origin.resolve()) if source.local else source.origin,
            items[0].doc,
            source.pages,
            source.ocr,
            source.render,
        )
    return view


def batch(values, focus=""):
    return context(*collect(sources(values)), focus=focus)


def copy_text(text, stats=None):
    """Copy a text. With its statistics it counts as read by an AI."""
    import pyperclip

    try:
        pyperclip.copy(text)
    except (pyperclip.PyperclipException, OSError, RuntimeError) as exc:
        raise EyeError("Clipboard unavailable. Try /save or redirect the output") from exc
    if stats:
        savings.add(stats["before"], stats["after"])


def slider_limit(before):
    if before <= 2000:
        return max(128, ((before + 63) // 64) * 64)
    return 8000 if before <= 8000 else 16000
