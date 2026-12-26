"""Explicit imports for the desktop and terminal. Never interpret a drop as a query."""

import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname

from . import engine
from .changes import snapshot_path
from .net import EyeError, check_url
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


def sources(values, *, files=True):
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
class Item:
    origin: str | Path
    doc: engine.Document


def collect(origins):
    """Use the same bounded readers as eye --file and eye URL."""

    def read(origin):
        if isinstance(origin, Path):
            return read_file(origin)
        return engine.read(origin, None)

    items, notes = [], []
    with ThreadPoolExecutor(max_workers=MAX_SOURCES) as pool:
        tasks = [pool.submit(read, origin) for origin in origins]
        for index, (origin, task) in enumerate(zip(origins, tasks, strict=True), 1):
            try:
                doc = task.result()
            except EyeError as exc:
                notes.append(f"#{index} · {exc}")
            else:
                items.append(Item(origin, doc))
                if doc.notice:
                    notes.append(f"#{index} · {doc.notice}")
    if not items:
        raise EyeError(" · ".join(notes) or "Choose a source")
    return items, notes


def context(items, notes=(), focus=""):
    view = engine.View([item.doc for item in items], focus, list(notes))
    if len(items) == 1:
        origin = items[0].origin
        source = str(origin.resolve()) if isinstance(origin, Path) else origin
        view.baseline_path = snapshot_path(source, items[0].doc)
    return view


def batch(values, focus=""):
    return context(*collect(sources(values)), focus=focus)


def copy_text(text):
    import pyperclip

    try:
        pyperclip.copy(text)
    except (pyperclip.PyperclipException, OSError, RuntimeError) as exc:
        raise EyeError("Clipboard unavailable. Try /save or redirect the output") from exc


def slider_limit(before):
    if before <= 2000:
        return max(128, ((before + 63) // 64) * 64)
    return 8000 if before <= 8000 else 16000
