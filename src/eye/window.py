"""Eye Desktop. The window holds state and actions, the pages only show them.

Network and selection run in worker threads. Requests to a model leave only after review.
"""

import json
import os
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from importlib.util import find_spec
from pathlib import Path

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import agents, engine, intake
from .changes import Review, review, state_path
from .desk import Desk
from .desktop_pages import (
    AiPage,
    Combo,
    DeskPage,
    KeySheet,
    OptionsSheet,
    Palette,
    ReadPage,
    SearchPage,
    SettingsPage,
)
from .desktop_theme import DARK, LIGHT, icon, mark, stylesheet
from .desktop_widgets import BusyLine, Overlay, Toast, column, frame, label, restyle, row
from .menu import COMMANDS, SOURCES, language
from .net import EyeError
from .phrases import explain
from .search import PROVIDERS
from .shell import Screen

SECTIONS = (
    ("search", "Search", "Поиск", "search"),
    ("read", "Read", "Чтение", "read"),
    ("desk", "Desk", "Стол", "desk"),
    ("ai", "AI", "ИИ", "ai"),
    ("settings", "Settings", "Настройки", "settings"),
)
# The full descriptions from the terminal menu stay in the list as tooltips.
PROVIDER_NAMES = {
    "auto": ("Auto", "Авто"),
    "github": ("GitHub", "GitHub"),
    "papers": ("Crossref", "Crossref"),
    "news": ("Google News", "Новости Google"),
    "youtube": ("YouTube", "YouTube"),
    "reddit": ("Reddit", "Reddit"),
    "all": ("All sources", "Все источники"),
    "brave": ("Brave Search", "Brave Search"),
}
HISTORY = 10
SAVES = "Markdown (*.md);;Text (*.txt);;JSON (*.json)"


@dataclass
class Place:
    """Enough state to return to an earlier screen without another request."""

    page: str
    hits: engine.View | None
    hits_kind: str
    hits_title: str
    items: list
    selected: int | None
    example: bool
    focus: str


def source_values(mime):
    if mime.hasUrls():
        return intake.sources([bytes(url.toEncoded()).decode("ascii") for url in mime.urls()])
    if mime.hasText():
        return intake.sources(mime.text().split(), files=False)
    raise EyeError("Drop files or web links")


def looks_local(text):
    """Tell a pasted path from a query and from a terminal command such as /desk."""
    if text.startswith("/"):
        return "/" in text[1:] or Path(text).is_file()
    return bool(intake.PATH.match(text))


def installed(*modules):
    return all(find_spec(name) is not None for name in modules)


class Window(QWidget):
    def __init__(self, lang=None):
        super().__init__()
        saved = self.saved()
        env = language() if os.getenv("EYE_LANG") else None
        self.ru = (lang or env or saved.get("lang") or language()) == "ru"
        self.theme = saved.get("theme") if saved.get("theme") in ("dark", "light") else "system"
        limit = saved.get("limit")
        self.limit = limit if type(limit) is int and 1 <= limit <= 10 else 5
        self.extras = {
            "ocr": installed("tesserocr", "pypdfium2", "PIL"),
            "render": installed("playwright"),
        }
        if QApplication.platformName() == "windows":
            # The Windows service desktop can default to a legacy bitmap font.
            # Prefer a Unicode UI family for the widget tree and document editor.
            families = set(QFontDatabase.families())
            for name in ("Segoe UI", "Arial", "Tahoma", "Microsoft Sans Serif"):
                if name in families:
                    self.setFont(QFont(name))
                    break
        self.setWindowTitle("Eye Desktop")
        self.setWindowIcon(QIcon(mark(96, tile=True)))
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAcceptDrops(True)
        self.resize(1180, 780)
        self.setMinimumSize(920, 620)

        self.pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="eye-desktop")
        self.jobs = {}
        self.abandoned = []
        self.timer = QTimer(self)
        self.timer.setInterval(16)
        self.timer.timeout.connect(self.poll)
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.render_view)

        self.phrases = []
        self.icons = []
        self.readers = []
        self.colors = DARK
        self.drawn = {}
        self.hushed = set()
        self.problem = ""
        self.resume = None
        self.page = "search"
        self.source = "auto"
        self.items = []
        self.selected = None
        self.example = False
        self.view = None
        self.report = None
        self.serial = 0
        self.queued = False
        self.hits = None
        self.hits_kind = ""
        self.hits_title = ""
        self.past = []
        self.future = []
        self.trouble = []
        self.retry = None
        self.auto = False
        self.full = False
        self.track_limit = 8000

        self.profiles, self.desk = self.load_profiles()
        self.log = {}
        self.pin_shown = None
        self.brief = ""
        self.kind = "ask"
        self.pending = None
        self.pending_kind = ""
        self.draft = ""
        self.waiting = None
        self.waiting_kind = ""

        self.build()
        self.set_budget(2000)
        QApplication.styleHints().colorSchemeChanged.connect(self.follow_system)
        QApplication.instance().focusChanged.connect(self.keep_focus)
        self.apply_theme()
        self.pages["search"].show_hits()
        self.pages["read"].rebuild()
        self.pages["desk"].rebuild()
        self.pages["ai"].fill_profiles()
        self.pages["ai"].rebuild()
        self.go("search")
        self.query.setFocus()

    # Preferences

    def state_folder(self):
        return state_path("").parent.parent

    def saved(self):
        try:
            data = json.loads((self.state_folder() / "desktop.json").read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, RecursionError):
            return {}

    def remember(self, **values):
        """Settings are a convenience. A read-only profile must not break the window."""
        try:
            folder = self.state_folder()
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            (folder / "desktop.json").write_text(
                json.dumps({**self.saved(), **values}), encoding="utf-8"
            )
        except OSError:
            self.toast.say(self.t("Settings were not saved", "Настройки не сохранились"))

    def load_profiles(self):
        try:
            profiles = agents.profiles()
        except EyeError as exc:
            profiles = agents.builtins()
            self.trouble = [str(exc)]
        try:
            agent = agents.select(available=profiles)
        except EyeError as exc:
            agent = profiles["openai"]
            self.trouble.append(str(exc))
        return profiles, Desk(agent)

    # Words, icons and small builders

    def t(self, en, ru):
        return ru if self.ru else en

    def num(self, value):
        return f"{value:,}".replace(",", "\u202f" if self.ru else ",")

    def say(self, setter, en, ru):
        """Set a fixed label now and again whenever the language changes."""
        self.phrases.append((setter, en, ru))
        setter(self.t(en, ru))

    def icon(self, name, tone="muted"):
        if (name, tone) not in self.drawn:
            self.drawn[name, tone] = icon(name, self.colors[tone], self.colors["strong"])
        return self.drawn[name, tone]

    def tint(self, button, name, tone, listed):
        if listed:
            self.icons.append((button, name, tone))
        button.setIcon(self.icon(name, tone))

    def button(self, parent, en, ru, action, name="", icon="", listed=True):
        w = QPushButton()
        w.setObjectName(name)
        w.setCursor(Qt.CursorShape.PointingHandCursor)
        w.clicked.connect(lambda checked=False: action())
        if listed:
            self.say(w.setText, en, ru)
        else:
            w.setText(self.t(en, ru))
        if icon:
            self.tint(w, icon, "muted", listed)
        parent.addWidget(w)
        return w

    def icon_button(self, parent, icon, en, ru, action, name="icon", listed=True):
        w = QPushButton()
        w.setObjectName(name)
        w.setCursor(Qt.CursorShape.PointingHandCursor)
        w.clicked.connect(lambda checked=False: action())
        for setter in (w.setToolTip, w.setAccessibleName):
            if listed:
                self.say(setter, en, ru)
            else:
                setter(self.t(en, ru))
        self.tint(w, icon, "muted", listed)
        parent.addWidget(w)
        return w

    def editor(self, submit, height):
        w = QPlainTextEdit()
        w.setFixedHeight(height)
        w.setTabChangesFocus(True)
        w.setAcceptDrops(False)
        w.submit = submit
        w.installEventFilter(self)
        return w

    def reader(self, w, listed=True):
        w.paint(self.colors)
        if listed:
            self.readers.append(w)
        return w

    # Layout

    def build(self):
        shell = row(None, 0)
        self.setLayout(shell)
        rail = frame("rail", shell)
        rail.setFixedWidth(78)
        side = column(rail, 6, (8, 14, 8, 12))
        self.brand = QPushButton()
        self.brand.setObjectName("icon")
        self.brand.setStyleSheet("min-width: 60px; min-height: 42px; max-width: 60px;")
        self.brand.setCursor(Qt.CursorShape.PointingHandCursor)
        self.say(self.brand.setToolTip, "New search", "Новый поиск")
        self.say(self.brand.setAccessibleName, "New search", "Новый поиск")
        self.brand.clicked.connect(lambda _=False: self.home())
        side.addWidget(self.brand)
        side.addSpacing(8)
        self.nav = {}
        for i, (key, en, ru, name) in enumerate(SECTIONS, 1):
            if key == "settings":
                side.addStretch(1)
            self.nav[key] = self.nav_button(side, key, en, ru, name)
            self.shortcut(f"Ctrl+{i}", lambda key=key: self.visit(key))

        self.body = QWidget()
        shell.addWidget(self.body, 1)
        main = column(self.body, 0)
        top = frame("top", main)
        line = row(None, 4, (12, 10, 20, 10))
        top.setLayout(line)
        self.back_button = self.icon_button(
            line, "back", "Back (Alt+Left)", "Назад (Alt+←)", self.back
        )
        self.forward_button = self.icon_button(
            line, "forward", "Forward (Alt+Right)", "Вперёд (Alt+→)", self.forward
        )
        line.addSpacing(4)
        self.omni = frame("omni", line, 1)
        box = row(None, 7, (12, 3, 4, 3))
        self.omni.setLayout(box)
        self.lens = label(box)
        self.query = QLineEdit()
        self.query.setMaxLength(4096)
        self.query.setAcceptDrops(False)
        self.query.installEventFilter(self)
        self.query.returnPressed.connect(self.submit)
        self.say(
            self.query.setPlaceholderText,
            "Search or paste links",
            "Поиск или ссылки",
        )
        box.addWidget(self.query, 1)
        self.provider = Combo()
        self.provider.setMinimumWidth(168)
        self.provider.setMaxVisibleItems(len(PROVIDERS))
        for name in PROVIDERS:
            self.provider.addItem("", name)
        self.provider.activated.connect(lambda i: self.set_source(PROVIDERS[i]))
        self.say(self.provider.setAccessibleName, "Search in", "Где искать")
        box.addWidget(self.provider)
        self.enter = self.icon_button(box, "forward", "Go", "Найти или открыть", self.submit)
        self.halt = self.icon_button(box, "stop", "Stop (Esc)", "Остановить (Esc)", self.cancel)
        self.icon_button(line, "file", "Open files (Ctrl+O)", "Открыть файлы (Ctrl+O)", self.choose)
        self.busy_line = BusyLine()
        main.addWidget(self.busy_line)

        self.banner = frame("banner")
        holder = QVBoxLayout()
        holder.setContentsMargins(20, 10, 20, 0)
        holder.addWidget(self.banner)
        main.addLayout(holder)
        line = row(None, 8, (12, 6, 6, 6))
        self.banner.setLayout(line)
        self.warning = QLabel()
        self.warning.setTextFormat(Qt.TextFormat.PlainText)
        self.warning.setWordWrap(True)
        line.addWidget(self.warning, 1)
        self.fix = self.button(line, "Reading options", "Параметры чтения", self.fix_source)
        self.quiet = self.icon_button(
            line, "close", "Dismiss", "Скрыть", self.dismiss_trouble, name="tiny"
        )

        self.stack = QStackedWidget()
        main.addWidget(self.stack, 1)
        self.overlay = Overlay(self)
        self.toast = Toast(self)
        self.pages = {}
        for key, page in (
            ("search", SearchPage),
            ("read", ReadPage),
            ("desk", DeskPage),
            ("ai", AiPage),
            ("settings", SettingsPage),
        ):
            self.pages[key] = page(self)
            self.stack.addWidget(self.pages[key])
        self.dropzone = QLabel(self)
        self.dropzone.setObjectName("dropzone")
        self.dropzone.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.say(self.dropzone.setText, "Drop to open", "Отпустите, чтобы открыть")
        self.dropzone.hide()
        self.name_providers()

        read = self.pages["read"]
        for keys, action in (
            ("Ctrl+K", self.open_palette),
            ("F1", self.open_palette),
            ("Ctrl+L", self.focus_query),
            ("F2", self.provider.showPopup),
            ("F3", self.focus_budget),
            ("Ctrl+O", self.choose),
            ("Alt+Left", self.back),
            ("Alt+Right", self.forward),
            ("Ctrl+F", self.find),
            ("F4", lambda: self.go("desk")),
            ("F5", self.refresh),
            ("F6", self.focus_profile),
            ("F7", self.ask),
            ("F8", self.switch_language),
            ("F9", self.toggle_changes),
            ("Alt+-", lambda: self.nudge(-1)),
            ("Alt+=", lambda: self.nudge(1)),
            ("Ctrl+Shift+C", self.copy),
            ("Ctrl+S", self.save),
            ("Ctrl+D", self.pin),
            ("Ctrl+G", self.send),
            ("Ctrl+Q", self.close),
            ("Esc", self.escape),
        ):
            self.shortcut(keys, action)
        for widget in self.findChildren(QWidget):
            widget.setAcceptDrops(False)
        self.preview, self.value, self.slider = read.reader, read.value, read.slider
        self.presets, self.focus_field, self.meta = read.presets, read.focus, read.meta

    def shortcut(self, keys, action):
        QShortcut(QKeySequence(keys), self, activated=action)

    def nav_button(self, side, key, en, ru, name):
        button = QPushButton()
        button.setObjectName("nav")
        button.setCheckable(True)
        button.setFixedHeight(58)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False: self.visit(key))
        self.say(button.setAccessibleName, en, ru)
        side.addWidget(button)
        box = QVBoxLayout(button)
        box.setContentsMargins(0, 9, 0, 7)
        box.setSpacing(3)
        button.picture = QLabel()
        button.caption = QLabel()
        button.caption.setObjectName("navtext")
        self.say(button.caption.setText, en, ru)
        for part in (button.picture, button.caption):
            part.setAlignment(Qt.AlignmentFlag.AlignCenter)
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            box.addWidget(part)
        button.symbol = name
        button.badge = QLabel(button)
        button.badge.setObjectName("badge")
        button.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        button.badge.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        button.badge.hide()
        return button

    # Theme and language

    def follow_system(self, *_):
        if self.theme == "system":
            self.apply_theme()

    def set_theme(self, name):
        self.theme = name
        self.remember(theme=name)
        self.apply_theme()

    def apply_theme(self):
        hints = QApplication.styleHints()
        if hasattr(hints, "setColorScheme"):  # Qt 6.8. Title bars and file dialogs match.
            hints.setColorScheme(
                {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(
                    self.theme, Qt.ColorScheme.Unknown
                )
            )
        light = self.theme == "light" or (
            self.theme == "system" and hints.colorScheme() == Qt.ColorScheme.Light
        )
        self.colors = LIGHT if light else DARK
        self.drawn = {}
        self.setStyleSheet(stylesheet(self.colors))
        for button, name, tone in self.icons:
            button.setIcon(self.icon(name, tone))
        for reader in self.readers:
            reader.paint(self.colors)
        for combo in (self.provider, self.pages["ai"].profile):
            combo.chevron = self.colors["muted"]
        self.lens.setPixmap(self.icon("search", "faint").pixmap(18, 18))
        self.brand.setIcon(QIcon(mark(40, {**self.colors, "bg": self.colors["rail"]})))
        self.brand.setIconSize(self.brand.icon().availableSizes()[0] / 3)
        self.busy_line.color = QColor(self.colors["accent"])
        self.pages["search"].paint_theme(self.colors)
        self.redraw()

    def set_language(self, lang):
        self.overlay.dismiss()
        self.ru = lang == "ru"
        self.remember(lang=lang)
        for setter, en, ru in self.phrases:
            setter(self.t(en, ru))
        self.name_providers()
        self.show_budget()
        self.pages["search"].title()
        self.redraw()

    def switch_language(self):
        self.set_language("en" if self.ru else "ru")

    def set_limit(self, value):
        self.limit = value
        self.remember(limit=value)

    def redraw(self):
        """Repaint content that was composed with the previous colors or language."""
        self.pages["read"].rebuild()
        if self.report:
            self.present(self.report, keep=True)
        self.pages["desk"].rebuild()
        if self.pending:
            self.pages["ai"].show_request(self.pending)
        self.pages["ai"].rebuild()
        self.sync()

    def name_providers(self):
        for i, name in enumerate(PROVIDERS):
            detail = SOURCES[name][int(self.ru)]
            names = PROVIDER_NAMES.get(name)
            self.provider.setItemText(i, names[int(self.ru)] if names else detail)
            self.provider.setItemData(i, detail, Qt.ItemDataRole.ToolTipRole)

    # Background work

    @property
    def busy(self):
        return "open" in self.jobs

    @property
    def idle(self):
        return not self.jobs and not self.debounce.isActive() and self.preview.queue is None

    def start(self, kind, work, done, failed):
        self.jobs[kind] = (self.pool.submit(work), done, failed)
        self.timer.start()
        self.sync()

    def poll(self):
        for kind, (future, done, failed) in list(self.jobs.items()):
            # A callback can start or drop other jobs.
            if not future.done() or self.jobs.get(kind, (None,))[0] is not future:
                continue
            del self.jobs[kind]
            try:
                result = future.result()
            except EyeError as exc:
                failed(str(exc))
            except Exception as exc:
                failed(type(exc).__name__)
            else:
                done(result)
            self.sync()
        if not self.jobs:
            self.timer.stop()

    def drop(self, kind):
        """Stop waiting. A blocking read finishes on its own and its result is ignored."""
        job = self.jobs.pop(kind, None)
        if job and not job[0].cancel():
            self.abandoned.append(job[0])
        return job is not None

    def cancel(self):
        if self.drop("open"):
            self.toast.say(self.t("Stopped", "Остановлено"))
            self.sync()
            return True
        return False

    @property
    def working(self):
        self.abandoned = [future for future in self.abandoned if not future.done()]
        return bool(self.abandoned) or any(not job[0].done() for job in self.jobs.values())

    # Messages

    def fail(self, message):
        self.trouble = [message]
        self.retry = None
        self.hushed.clear()
        self.sync()

    def dismiss_trouble(self):
        self.hushed.update(self.notes())
        self.trouble = []
        self.retry = None
        self.sync()

    def notes(self):
        notes = list(self.trouble)
        # The bundled example needs no reading notes, only a label on its comparison.
        plain = self.example and not isinstance(self.view, Review)
        if self.page == "read" and self.problem:
            notes.append(self.problem)
        elif self.page == "read" and self.view and self.report and not plain:
            notes += self.view.warnings_for(self.report)
        notes = dict.fromkeys(explain(note, self.ru) for note in notes)
        return [note for note in notes if note not in self.hushed]

    # Navigation

    def go(self, page):
        self.page = page
        self.toast.hide()
        self.stack.setCurrentWidget(self.pages[page])
        self.sync()
        {
            "search": self.pages["search"].list if self.hits else self.query,
            "read": self.preview,
            "desk": self.pages["desk"].note,
            "ai": self.pages["ai"].text,
            "settings": self.nav["settings"],
        }[page].setFocus()

    def visit(self, page):
        """Leave a section by its button. Its error message is no longer about this page."""
        self.trouble = []
        self.retry = None
        self.go(page)

    def place(self):
        return Place(
            self.page,
            self.hits,
            self.hits_kind,
            self.hits_title,
            list(self.items),
            self.selected,
            self.example,
            self.focus_field.text(),
        )

    def push(self):
        if self.items or self.hits:
            self.past = [*self.past, self.place()][-HISTORY:]
        self.future = []

    def back(self):
        self.travel(self.past, self.future)

    def forward(self):
        self.travel(self.future, self.past)

    def travel(self, source, target):
        if self.busy or not source:
            return
        target.append(self.place())
        place = source.pop()
        self.trouble = []
        self.hits, self.hits_kind = place.hits, place.hits_kind
        self.hits_title = place.hits_title
        self.pages["search"].show_hits()
        if not place.example:
            self.leave_example()
        self.items, self.example = place.items, place.example
        self.set_focus(place.focus)
        self.reveal(place.selected)
        self.go(place.page)

    def home(self):
        if self.hits is not None and not self.busy:
            self.push()
            self.hits = None
            self.pages["search"].show_hits()
        self.go("search")
        self.query.clear()
        self.query.setFocus()

    def focus_query(self):
        self.query.setFocus()
        self.query.selectAll()

    def focus_profile(self):
        self.go("ai")
        self.pages["ai"].profile.setFocus()

    def focus_budget(self):
        if self.items:
            self.go("read")
            self.value.setFocus()
            self.value.selectAll()

    def ask(self):
        self.go("ai")
        self.pages["ai"].text.setFocus()

    def escape(self):
        if self.overlay.dismiss() or self.pages["read"].close_find() or self.cancel():
            return
        if self.pending:
            self.cancel_request()
        elif self.trouble:
            self.dismiss_trouble()

    # Search and sources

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
            if "://" in text or text.startswith(engine.PREFIXES):
                return self.load(self.inputs(text.split(), files=False))
        except EyeError as exc:
            return self.fail(str(exc))
        self.search(text)

    def search(self, text):
        provider, limit = self.source, self.limit
        self.trouble = []

        def done(result):
            docs, notes = result
            self.push()
            self.hits = engine.View(docs, text, notes)
            self.hits_kind, self.hits_title = "search", text
            self.trouble = notes
            self.pages["search"].show_hits()
            self.go("search")

        self.start("open", lambda: engine.search(text, provider, limit), done, self.fail)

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

        self.start("open", lambda: intake.gather(more, limit), done, self.fail)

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

    # Reading

    def reveal(self, index, compare=False):
        """Rebuild the reading page after the set of sources changes."""
        if not self.items:
            self.serial += 1
            self.debounce.stop()
            self.queued = False
            self.view = self.report = None
            self.problem = ""
            self.selected = None
            self.preview.reset()
            self.meta.clear()
            self.pages["read"].rebuild()
            return self.sync()
        if index is None or not 0 <= index < len(self.items):
            index = 0 if len(self.items) == 1 else -1
        self.select(index)
        if compare and len(self.view.docs) == 1:
            self.show_changes()

    def select(self, index):
        if not self.items or self.busy:
            return
        self.selected = index if index >= 0 else None
        chosen = [self.items[index]] if index >= 0 else self.items
        notes = []
        for item in chosen:
            prefix = f"{item.doc.title}: " if len(chosen) > 1 else ""
            if item.stale:
                notes.append(
                    prefix
                    + self.t(
                        "not reloaded, this is the earlier text",
                        "не обновлено, показан прежний текст",
                    )
                )
            elif item.doc.notice:
                notes.append(prefix + item.doc.notice)
        self.hushed.clear()
        self.view = intake.context(chosen, notes, self.focus_field.text().strip())
        self.track_limit = None
        self.preview.reset()
        self.meta.clear()
        self.pages["read"].rebuild()
        self.schedule(0)

    def show_context(self):
        if isinstance(self.view, Review):
            self.view = self.view.original()
            self.schedule(0)
        self.sync()

    def show_changes(self):
        if not self.view or len(self.view.docs) != 1 or self.busy:
            return self.sync()
        try:
            self.view = review(self.view)
        except EyeError as exc:
            self.fail(str(exc))
        else:
            self.schedule(0)

    def toggle_changes(self):
        if self.items:
            self.go("read")
            if isinstance(self.view, Review):
                self.show_context()
            else:
                self.show_changes()

    def save_snapshot(self):
        if not self.pages["read"].accept.isEnabled() or self.example:
            return
        try:
            self.view.accept(self.report)
        except EyeError as exc:
            return self.fail(str(exc))
        self.show_context()
        self.toast.say(self.t("Snapshot saved", "Снимок сохранён"))

    def set_focus(self, text):
        self.focus_field.blockSignals(True)
        self.focus_field.setText(text)
        self.focus_field.blockSignals(False)

    def change_focus(self, text):
        if self.view:
            self.view = replace(self.view, focus=text.strip())
            self.schedule(160)

    def find(self):
        if self.items:
            self.go("read")
            self.pages["read"].open_find()

    # Budget

    def set_budget(self, n):
        self.auto, self.full = n == "auto", n in ("full", 0)
        if not self.auto and not self.full:
            n = max(32, n)
            for control in (self.value, self.slider):
                control.blockSignals(True)
            self.value.setRange(32, 1000000)
            self.value.setSpecialValueText("")
            self.value.setValue(n)
            self.slider.setMaximum(max(self.slider.maximum(), n))
            self.slider.setValue(n)
            for control in (self.value, self.slider):
                control.blockSignals(False)
        self.show_budget()
        self.schedule(50)

    def show_budget(self):
        """Auto and Full have no number of their own. The field shows their name."""
        mode = "auto" if self.auto else "full" if self.full else self.value.value()
        self.presets.select(mode)
        if self.auto or self.full:
            self.value.blockSignals(True)
            self.value.setMinimum(31)
            self.value.setSpecialValueText(
                self.t("Auto", "Авто") if self.auto else self.t("Full", "Всё")
            )
            self.value.setValue(31)
            self.value.blockSignals(False)

    def nudge(self, direction):
        if self.report and self.page == "read":
            step = max(32, self.slider.maximum() // 40)
            self.set_budget(min(self.slider.maximum(), self.slider.value() + direction * step))

    def schedule(self, delay):
        if not self.view or self.busy:
            return
        self.serial += 1
        self.report = None
        self.problem = ""
        self.sync()
        if not self.debounce.isActive() or delay != 50:
            self.debounce.start(delay)

    def render_view(self):
        if "render" in self.jobs:
            self.queued = True
            return
        self.queued = False
        if self.view is None:
            return
        serial, view = self.serial, self.view
        budget = None if self.auto or self.full else self.value.value()
        full = self.full

        def finish(show):
            if serial == self.serial:
                show()
            if self.queued:
                self.render_view()

        def failed(message):
            self.preview.reset()
            self.meta.clear()
            self.problem = message
            self.sync()

        self.start(
            "render",
            lambda: view.preview(budget, full),
            lambda report: finish(lambda: self.present(report)),
            lambda message: finish(lambda: failed(message)),
        )

    def present(self, report, keep=None):
        fresh = self.track_limit is None
        self.report = report
        stats = report.stats
        before, after = stats["before"], stats["after"]
        self.slider.blockSignals(True)
        value = stats["budget"] if self.auto else 32 if self.full else self.value.value()
        if fresh:
            self.track_limit = intake.slider_limit(before)
        self.track_limit = max(value, self.track_limit)
        self.slider.setMaximum(self.track_limit)
        self.slider.setValue(self.track_limit if self.full else value)
        self.slider.blockSignals(False)
        self.preview.show_report(report, self.view.focus, keep=not fresh if keep is None else keep)
        change = stats.get("change")
        stale = self.selected is not None and self.items[self.selected].stale
        unit = self.t(" tokens", " ток.")
        if change and stale:
            info = self.t("Source not reloaded", "Источник не обновлён")
        elif change == "baseline":
            info = self.t("No snapshot yet", "Снимка ещё нет")
        elif change == "unchanged":
            info = self.t("No changes", "Без изменений")
        elif change:
            info = f"+{stats['added']}   −{stats['removed']}   ·   {self.num(after)}{unit}"
        elif after < before:
            saved = f"{stats['saved_pct']:.0f}"
            info = f"{self.num(before)} → {self.num(after)}{unit}   −{saved}%"
        else:
            info = self.num(after) + unit
        self.meta.setText(info)
        self.sync()

    # Delivery

    def screen_now(self):
        return Screen(self.view, self.report) if self.view and self.report else None

    def material(self):
        """The text that copy, pin and save apply to on the current page."""
        if self.page == "search":
            return self.pages["search"].text() if self.hits else ""
        if self.page == "desk":
            return self.desk_text()
        if self.page == "ai":
            entries = self.transcript()
            return entries[-1][1] if entries else ""
        return self.report.text if self.report else ""

    def copy(self):
        self.copy_text(self.material())

    def copy_text(self, text):
        if text:
            QApplication.clipboard().setText(text)
            self.toast.say(self.t("Copied for AI", "Скопировано для ИИ"))

    def pin(self):
        if self.page not in ("desk", "settings"):
            self.pin_text(self.material().strip())

    def pin_text(self, text):
        if not text:
            return False
        try:
            self.desk.add(text)
        except EyeError as exc:
            self.toast.say(explain(str(exc), self.ru))
            return False
        self.brief = ""
        self.pin_shown = None
        self.pages["desk"].rebuild()
        self.sync()
        action = None if self.page == "desk" else lambda: self.go("desk")
        self.toast.say(
            self.t("Added to desk", "Добавлено на стол"), self.t("Show", "Показать"), action
        )
        return True

    def save(self):
        text = self.material()
        if text:
            title = ""
            if self.page == "read":
                title = self.report.docs[0].title
            elif self.page == "search":
                title = self.hits_title
            self.save_text(text, title)

    def save_text(self, text, title=""):
        name = re.sub(r"[^\w\s-]", "", title)[:60].strip() or "eye"
        path, _ = QFileDialog.getSaveFileName(
            self, self.t("Save", "Сохранить"), name + ".md", SAVES
        )
        if path:
            self.write(Path(path), text)

    def write(self, path, text):
        mode = "w"
        if path.suffix.lower() not in (".md", ".txt", ".json"):
            # The file dialog confirmed a different name. Never replace this one.
            path, mode = path.with_name(path.name + ".md"), "x"
        if path.suffix.lower() == ".json":
            data = {"text": text}
            if self.page == "read" and self.report and text == self.report.text:
                # The same fields as eye --json.
                data["sources"] = [
                    {"id": i, "title": d.title, "url": d.url, "source": d.source}
                    for i, d in enumerate(self.report.docs, 1)
                ]
                data["stats"] = self.report.stats
                data["warnings"] = self.view.warnings_for(self.report)
            text = json.dumps(data, ensure_ascii=False)
        try:
            with path.open(mode, encoding="utf-8", newline="\n") as file:
                file.write(text)
        except OSError as exc:
            return self.fail(
                self.t("Could not save the file", "Не удалось сохранить файл")
                + f" ({type(exc).__name__})"
            )
        self.toast.say(self.t("Saved: ", "Сохранено: ") + path.name)

    # Desk

    def desk_text(self):
        if self.brief:
            return self.brief
        if self.pin_shown is not None:
            return self.desk.pins[self.pin_shown]
        return self.desk.text

    def add_note(self):
        field = self.pages["desk"].note
        if self.pin_text(field.toPlainText().strip()):
            field.clear()

    def show_pin(self, index):
        self.pin_shown = None if self.pin_shown == index and not self.brief else index
        self.brief = ""
        self.pages["desk"].rebuild()

    def drop_pin(self, index):
        text = self.desk.pins.pop(index)
        self.after_desk()

        def restore():
            self.desk.pins.insert(index, text)
            self.after_desk()

        self.toast.say(self.t("Removed", "Убрано"), self.t("Undo", "Вернуть"), restore)

    def undo_pin(self):
        if self.desk.pins:
            self.drop_pin(len(self.desk.pins) - 1)

    def after_desk(self):
        self.pin_shown = None
        self.brief = ""
        self.pages["desk"].rebuild()
        self.sync()

    def handoff(self):
        page = self.pages["desk"]
        task = page.task.toPlainText().strip()
        if not task:
            page.task.setFocus()
            return self.toast.say(self.t("Describe the task", "Опишите задачу"))
        screen = self.screen_now()
        if not self.desk.context(screen):
            return self.toast.say(
                self.t("Open or pin something first", "Сначала откройте или закрепите материал")
            )
        self.brief = self.desk.handoff(task, screen, self.ru).docs[0].blocks[0]
        page.show_text()

    # Agents

    def transcript(self):
        return self.log.get(self.desk.agent, [])

    def choose_agent(self, name):
        self.desk.agent = self.profiles[name]
        self.pages["ai"].fill_profiles()
        self.pages["ai"].rebuild()

    def set_model(self, text):
        text = text.strip()
        if text != self.desk.agent.model:
            self.desk.agent = replace(self.desk.agent, model=text)
            self.profiles[self.desk.agent.name] = self.desk.agent
            self.pages["ai"].rebuild()

    def open_key(self):
        if self.desk.agent.key_env:
            sheet = KeySheet(self)
            self.overlay.show_sheet(sheet, sheet.input)

    def set_key(self, value):
        try:
            self.desk.agent.set_key(value)
        except EyeError as exc:
            return explain(str(exc), self.ru)
        self.overlay.dismiss()
        self.toast.say(self.t("Key set for this session", "Ключ задан до выхода"))
        self.sync()
        return ""

    def clear_key(self):
        self.desk.agent.clear_key()
        self.overlay.dismiss()
        self.toast.say(self.t("Session key forgotten", "Ключ удалён из памяти"))
        self.sync()

    def reset_dialogue(self):
        self.desk.past.pop(self.desk.agent, None)
        self.log.pop(self.desk.agent, None)
        self.pages["ai"].rebuild()

    def set_kind(self, kind):
        self.kind = kind
        self.sync()
        self.pages["ai"].text.setFocus()

    def prepare_text(self):
        text = self.pages["ai"].text.toPlainText().strip()
        if text:
            self.prepare("/ask" if self.kind == "ask" else "/chat", text)

    def prepare(self, cmd, text=""):
        """Build the request for review. Nothing leaves the computer here."""
        if self.waiting or self.pending:
            return
        self.go("ai")
        self.set_model(self.pages["ai"].model.text())
        agent = self.desk.agent
        if not agent.model:
            self.pages["ai"].model.setFocus()
            return self.toast.say(self.t("Enter a model ID", "Укажите ID модели"))
        if agent.key_status in ("missing", "invalid"):
            return self.open_key()
        try:
            self.pending = self.desk.prepare(cmd, text, self.screen_now(), self.ru)
        except EyeError:
            return self.toast.say(
                self.t("Open or pin something first", "Сначала откройте или закрепите материал")
            )
        self.pending_kind = "chat" if cmd == "/chat" else "ask"
        self.draft = text
        self.pages["ai"].show_request(self.pending)
        self.sync()
        # Enter opened this review. A second Enter must not send it.
        self.pages["ai"].request.setFocus()

    def cancel_request(self):
        self.pending = None
        self.sync()
        self.pages["ai"].text.setFocus()

    def send(self):
        if not self.pending or self.waiting or self.page != "ai":
            return
        request, kind = self.pending, self.pending_kind
        self.pending = None
        self.waiting, self.waiting_kind = request, kind
        self.trouble = []
        page = self.pages["ai"]
        page.text.clear()

        def done(reply):
            self.waiting = None
            self.desk.answer(request, reply, kind == "chat")
            entries = [*self.log.get(request.agent, []), (request.question, reply, kind)]
            self.log[request.agent] = [
                (question, text, mode, i) for i, (question, text, mode, *_) in enumerate(entries)
            ]
            page.rebuild()
            if self.page != "ai":
                self.toast.say(
                    self.t("The reply is ready", "Ответ готов"),
                    self.t("Show", "Показать"),
                    lambda: self.go("ai"),
                )

        def failed(message):
            self.waiting = None
            self.restore_draft()
            page.rebuild()
            self.fail(message)

        self.start("send", lambda: agents.send(request), done, failed)
        page.rebuild()

    def restore_draft(self):
        text = self.pages["ai"].text
        if self.draft and not text.toPlainText().strip():
            text.setPlainText(self.draft)

    def stop_waiting(self):
        if self.drop("send"):
            self.waiting = None
            self.restore_draft()
            self.pages["ai"].rebuild()
            self.toast.say(
                self.t(
                    "Stopped waiting. The API may still respond.",
                    "Ожидание прервано. Запрос мог дойти до API.",
                )
            )

    def reply(self, index):
        return self.transcript()[index][1]

    def copy_reply(self, index):
        self.copy_text(self.reply(index))

    def pin_reply(self, index):
        self.pin_text(self.reply(index))

    def save_reply(self, index):
        self.save_text(self.reply(index), self.transcript()[index][0])

    # Commands

    def open_palette(self, query=""):
        if isinstance(self.overlay.sheet, Palette):
            return
        sheet = Palette(self, query)
        self.overlay.show_sheet(sheet, sheet.input)

    def commands(self):
        """Pair the terminal's commands with their desktop actions."""
        t = self.t
        have = self.report is not None
        single = bool(self.view and len(self.view.docs) == 1)
        web = bool(self.view and any(doc.links for doc in self.view.docs))
        reviewing = isinstance(self.view, Review)
        text = bool(self.material())
        dialog = bool(self.transcript())
        key = bool(self.desk.agent.key_env)
        actions = {
            "/ask": (lambda: (self.set_kind("ask"), self.ask()), True),
            "/chat": (lambda: (self.set_kind("chat"), self.ask()), True),
            "/model": (lambda: (self.go("ai"), self.pages["ai"].model.setFocus()), True),
            "/key": (self.open_key, key),
            "/key clear": (self.clear_key, self.desk.agent.key_status == "session"),
            "/pin": (self.pin, text and self.page not in ("desk", "settings")),
            "/note": (lambda: (self.go("desk"), self.pages["desk"].note.setFocus()), True),
            "/handoff": (lambda: (self.go("desk"), self.pages["desk"].task.setFocus()), True),
            "/desk": (lambda: self.go("desk"), True),
            "/undo": (self.undo_pin, bool(self.desk.pins)),
            "/brief": (lambda: self.prepare("/brief"), have or bool(self.desk.pins)),
            "/compare": (lambda: self.prepare("/compare"), have or bool(self.desk.pins)),
            "/tasks": (lambda: self.prepare("/tasks"), have or bool(self.desk.pins)),
            "/reset": (self.reset_dialogue, dialog),
            "/demo": (self.demo, True),
            "/budget": (self.focus_budget, bool(self.items)),
            "/changes": (self.toggle_changes, single and not reviewing),
            "/accept": (self.save_snapshot, self.pages["read"].accept.isEnabled() and reviewing),
            "/context": (self.show_context, reviewing),
            "/file": (self.choose, True),
            "/find": (self.find, bool(self.items)),
            "/focus": (lambda: (self.go("read"), self.focus_field.setFocus()), bool(self.items)),
            "/full": (lambda: self.set_budget(2000 if self.full else "full"), bool(self.items)),
            "/links": (self.show_links, web),
            "/copy": (self.copy, text),
            "/save": (self.save, text),
            "/back": (self.back, bool(self.past)),
            "/forward": (self.forward, bool(self.future)),
            "/home": (self.home, True),
            "/lang": (self.switch_language, True),
            "/quit": (self.close, True),
        }
        rows = [
            (item[1 + int(self.ru)], item[0].strip(), *actions[item[0].strip()])
            for item in COMMANDS
            if item[0].strip() in actions
        ]
        rows += [
            (t("Reload sources", "Обновить источники"), "F5", self.refresh, bool(self.items)),
            (
                t("Reading options", "Параметры чтения"),
                "",
                self.open_options,
                self.selected is not None and not self.example,
            ),
            (t("Close all sources", "Закрыть все источники"), "", self.close_all, bool(self.items)),
            (t("Settings", "Настройки"), "", lambda: self.go("settings"), True),
        ]
        rows += [
            (
                t("Theme: ", "Тема: ") + t(en, ru),
                "",
                lambda name=name: self.set_theme(name),
                self.theme != name,
            )
            for name, en, ru in (
                ("system", "system", "как в системе"),
                ("dark", "dark", "тёмная"),
                ("light", "light", "светлая"),
            )
        ]
        rows += [
            (
                t("Search in: ", "Искать в: ") + SOURCES[name][int(self.ru)],
                "/source " + name,
                lambda name=name: (self.set_source(name), self.focus_query()),
                self.source != name,
            )
            for name in PROVIDERS
        ]
        rows += [
            (
                t("Profile: ", "Профиль: ") + name,
                "/agent " + name,
                lambda name=name: (self.choose_agent(name), self.go("ai")),
                self.desk.agent.name != name,
            )
            for name in self.profiles
        ]
        return rows

    # State shown on screen

    def sync(self):
        if not hasattr(self, "preview"):
            return
        for key, button in self.nav.items():
            on = key == self.page
            button.setChecked(on)
            restyle(button.caption, "on", "true" if on else "false")
            tone = "accent" if on else "muted"
            button.picture.setPixmap(self.icon(button.symbol, tone).pixmap(22, 22))
        counts = {
            "read": str(len(self.items)) if self.items else "",
            "desk": str(len(self.desk.pins)) if self.desk.pins else "",
            "ai": "…" if self.waiting else "",
        }
        for key, text in counts.items():
            badge = self.nav[key].badge
            badge.setText(text)
            badge.setVisible(bool(text))
            badge.adjustSize()
            badge.setFixedHeight(16)
            badge.move(36, 5)
        self.back_button.setEnabled(bool(self.past) and not self.busy)
        self.forward_button.setEnabled(bool(self.future) and not self.busy)
        self.enter.setVisible(not self.busy)
        self.halt.setVisible(self.busy)
        self.busy_line.run(self.busy or self.waiting is not None)
        notes = self.notes()
        self.warning.setText("\n".join(notes[:4]))
        self.banner.setVisible(bool(notes))
        self.fix.setVisible(self.retry is not None and bool(self.trouble))
        self.pages[self.page].sync() if hasattr(self.pages[self.page], "sync") else None
        if self.page != "read":
            self.pages["read"].sync()

    # Window events

    def keep_focus(self, old, new):
        """Tab stays inside an open sheet."""
        sheet = self.overlay.sheet
        if sheet and new and new.window() is self and not sheet.isAncestorOf(new):
            if new is not sheet:
                sheet.setFocus()

    def eventFilter(self, obj, event):
        kind = event.type()
        if obj is self.query and kind in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            restyle(self.omni, "on", "true" if kind == QEvent.Type.FocusIn else "false")
        elif (
            kind == QEvent.Type.KeyPress
            and hasattr(obj, "submit")
            and event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return)
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            obj.submit()
            return True
        return super().eventFilter(obj, event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.dropzone.setGeometry(self.rect().adjusted(94, 16, -16, -16))
        self.toast.place()

    def dragEnterEvent(self, event):
        if not self.busy and (event.mimeData().hasUrls() or event.mimeData().hasText()):
            event.acceptProposedAction()
            self.dropzone.show()
            self.dropzone.raise_()

    def dragLeaveEvent(self, event):
        self.dropzone.hide()

    def dropEvent(self, event):
        self.dropzone.hide()
        if self.busy:
            return
        try:
            sources = [intake.Source(origin) for origin in source_values(event.mimeData())]
        except EyeError as exc:
            return self.fail(str(exc))
        self.load(sources)
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def closeEvent(self, event):
        self.timer.stop()
        self.debounce.stop()
        self.preview.reset()
        QApplication.styleHints().colorSchemeChanged.disconnect(self.follow_system)
        QApplication.instance().focusChanged.disconnect(self.keep_focus)
        self.pool.shutdown(wait=False, cancel_futures=True)
        super().closeEvent(event)


def run(values, lang):
    app = QApplication.instance() or QApplication(["eye-desktop"])
    app.setApplicationName("Eye Desktop")
    app.setStyle("Fusion")
    window = Window(lang)
    window.show()
    if values:
        window.add(values)
    code = app.exec()
    if window.working:
        # Python joins worker threads at exit. An unfinished download would keep an
        # invisible process alive. Workers never write snapshots or user files.
        for stream in (sys.stdout, sys.stderr):
            if stream:
                stream.flush()
        os._exit(code)
    return code
