"""Search, open, reload and close sources. The window mixes these actions in."""

from dataclasses import replace
from pathlib import Path

from PySide6.QtWidgets import QFileDialog

from . import cache, engine, intake
from .changes import Review
from .desktop_pages import OptionsSheet, WholeWebSheet
from .net import EyeError
from .search import OFFER, PROVIDERS, agree, agreed


def looks_local(text):
    """Tell a pasted path from a query and from a terminal command such as /desk."""
    if text.startswith("/"):
        return "/" in text[1:] or Path(text).is_file()
    return bool(intake.PATH.match(text))


class Sources:
    """Uses the window's state, background jobs, pages and messages."""

    def set_source(self, name):
        self.source = name
        self.provider.setCurrentIndex(PROVIDERS.index(name))
        self.sync()

    def submit(self):
        text = self.query.text().strip()
        if not text or self.busy:
            return
        try:
            if text.startswith("/") and not looks_local(text):
                self.query.clear()
                return self.open_palette(text)
            if looks_local(text):
                return self.add(
                    [
                        str(Path(value).expanduser()) if value.startswith("~") else value
                        for value in intake.split_drop(text)
                    ]
                )
            _, words = engine.question([text])
            if not words and ("://" in text or text.startswith(engine.PREFIXES)):
                return self.load(self.inputs(text.split(), files=False))
        except EyeError as exc:
            return self.fail(str(exc))
        self.search(text)

    def search(self, text):
        provider, limit = self.source, self.limit
        self.trouble = []
        self.asked = text

        def done(result):
            docs, notes = result
            self.push()
            # The words become the focus of the pages, without the address of the site.
            self.hits = engine.View(docs, engine.question([text])[1] or text, notes)
            self.hits_kind, self.hits_title = "search", text
            self.trouble = notes
            self.pages["search"].show_hits()
            self.go("search")

        def work():
            cache.turn(True)
            return engine.find(text, provider, limit)

        self.start("open", work, done, self.fail)

    # The whole web, after a person agrees

    @property
    def can_widen(self):
        """The last search ended with the offer to search the whole web."""
        return any(OFFER in note for note in self.trouble) and not agreed()

    def open_whole_web(self, query=""):
        if agreed():
            return self.go("settings")
        sheet = WholeWebSheet(self, query)
        self.overlay.show_sheet(sheet, sheet.cancel)

    def set_whole_web(self, on, query=""):
        try:
            agree(on)
        except EyeError as exc:
            self.fail(str(exc))
        else:
            if on and query and not self.busy:
                self.set_source("auto")
                self.search(query)
            else:
                self.toast.say(self.t("On", "Включено") if on else self.t("Off", "Выключено"))
        self.pages["settings"].sync()
        self.sync()

    def show_links(self):
        if not self.view or self.busy:
            return
        try:
            links = self.view.links(500)
        except EyeError as exc:
            return self.fail(str(exc))
        title = ", ".join(doc.title for doc in self.view.docs)
        self.push()
        self.hits, self.hits_kind, self.hits_title = links, "links", title
        self.pages["search"].show_hits()
        self.go("search")

    def open_hits(self, add=False):
        docs = self.pages["search"].list.chosen()
        if not docs or self.busy:
            return
        found = self.hits_kind == "search"
        self.load(
            [intake.Source(doc.url) for doc in docs],
            keep=add,
            snippets={doc.url: doc for doc in docs} if found else {},
            focus=self.hits.focus if found and not (add and self.items) else None,
        )

    @staticmethod
    def inputs(values, files=True):
        return [intake.Source(x) for x in intake.sources(values, files=files, shortcuts=True)]

    def choose(self):
        if self.busy:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self.t("Open files", "Открыть файлы"),
            "",
            "PDF, HTML, TXT, MD (*.pdf *.txt *.md *.html *.htm *.xml *.csv *.rss *.atom)",
        )
        if paths:
            self.add(paths)

    def add(self, values, files=True):
        try:
            self.load(self.inputs(values, files=files))
        except EyeError as exc:
            self.fail(str(exc))

    def refresh(self):
        if self.items and not self.example and not self.busy:
            self.load([item.source for item in self.items], refresh=True)

    def reread(self, old, new):
        """Replace one source, or add it when the first attempt never opened."""
        self.load([new], swap=old if old in [item.source for item in self.items] else None)

    def load(self, sources, *, keep=True, refresh=False, swap=None, snippets=None, focus=None):
        if self.busy:
            return
        base = [] if self.example or refresh or not keep else list(self.items)
        old = list(self.items) if refresh else []
        have = [item.source for item in base]
        more = [s for s in dict.fromkeys(sources) if s not in have]
        if not more:
            self.go("read")
            return self.select(have.index(sources[0]))
        if len(base) + len(more) - bool(swap) > intake.MAX_SOURCES:
            return self.fail(
                self.t(
                    "Five sources are open. Close one to add another",
                    "Открыто пять источников. Закройте один, чтобы добавить новый",
                )
            )
        reviewing = isinstance(self.view, Review)
        limit = self.limit
        self.trouble = []
        self.retry = None

        def done(result):
            fresh, failed = {}, []
            for source, doc, error in result:
                if doc is not None:
                    fresh[source] = intake.Item(source, doc)
                elif snippets and source.origin in snippets:
                    hit = snippets[source.origin]
                    note = f"{error} (kept search snippet)"
                    fresh[source] = intake.Item(source, replace(hit, notice=note))
                else:
                    failed.append((source, error))
            self.report_failures(failed)
            if refresh:
                self.items = [fresh.get(item.source) or replace(item, stale=True) for item in old]
                # A refreshed source keeps its tab. Comparison continues with the new text.
                return self.reveal(self.selected, compare=reviewing)
            if not fresh:
                return
            self.push()
            new = list(fresh.values())
            if swap:
                self.items = [new[0] if item.source == swap else item for item in base]
                index = self.items.index(new[0])
            else:
                self.items = base + new
                index = len(base) if len(new) == 1 else -1
            self.leave_example()
            if focus is not None:
                self.set_focus(focus)
            self.query.clear()
            self.reveal(index)
            self.go("read")

        def work():
            cache.turn(not refresh)
            return intake.gather(more, limit)

        self.start("open", work, done, self.fail)

    def report_failures(self, failed):
        names = {
            source: source.origin.name if source.local else source.origin for source, _ in failed
        }
        self.trouble = [f"{names[source]}: {error}" for source, error in failed]
        self.retry = None
        for source, error in failed:
            if "--pages" in error or "OCR" in error or "--ocr" in error or "No readable" in error:
                self.retry = source

    def fix_source(self):
        if self.retry:
            source = self.retry
            name = source.origin.name if source.local else source.origin
            self.overlay_options(source, name)

    def open_options(self):
        if self.selected is not None and self.items and not self.example and not self.busy:
            item = self.items[self.selected]
            self.overlay_options(item.source, item.doc.title)

    def overlay_options(self, source, title):
        sheet = OptionsSheet(self, source, title)
        self.overlay.show_sheet(sheet, sheet.pages)

    def demo(self):
        if self.busy:
            return
        doc = engine.demo().docs[0]
        self.push()
        if not self.example:
            self.resume = "auto" if self.auto else "full" if self.full else self.value.value()
        self.example = True
        self.trouble = []
        self.items = [intake.Item(intake.Source(doc.url), doc)]
        self.selected = 0  # The budget below already redraws the page.
        self.set_focus("")
        self.set_budget(128)
        self.reveal(0)
        self.go("read")

    def leave_example(self):
        """The sample is short. Its budget must not apply to the next real source."""
        if self.example and self.value.value() == 128:
            self.set_budget(self.resume)
        self.example = False

    def close_source(self, index):
        if self.busy:
            return
        self.push()
        self.items = [item for i, item in enumerate(self.items) if i != index]
        self.trouble = []
        if not self.items:
            self.leave_example()
        selected = self.selected
        if selected is not None:
            selected = None if selected == index else selected - (selected > index)
        self.reveal(selected)

    def close_all(self):
        if self.items and not self.busy:
            self.push()
            self.items = []
            self.leave_example()
            self.trouble = []
            self.reveal(None)
