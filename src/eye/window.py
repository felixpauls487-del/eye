"""Eye Desktop. The window holds state and actions, the pages only show them.

This module has the layout, background work, navigation and reading. Sources, the desk, AI requests
the command palette and AI programs are in the desktop_* modules. Network and selection run in worker threads.
"""

import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, replace
from importlib.util import find_spec

from PySide6.QtCore import QEvent, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontDatabase, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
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
from .desktop_ai import AiActions
from .desktop_commands import Commands
from .desktop_connect import Connect
from .desktop_desk import DeskActions
from .desktop_pages import (
    AMOUNTS,
    AiPage,
    Combo,
    DeskPage,
    ReadPage,
    SearchPage,
    SettingsPage,
    ShortenSheet,
)
from .desktop_sounds import Sounds
from .desktop_sources import Sources
from .desktop_theme import DARK, LIGHT, icon, mark, stylesheet
from .desktop_widgets import BusyLine, Overlay, Toast, column, frame, label, restyle, row
from .menu import SOURCES, language
from .net import EyeError
from .phrases import explain
from .search import PROVIDERS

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
    "docs": ("Documentation", "Документация"),
    "mdn": ("MDN", "MDN"),
    "github": ("GitHub", "GitHub"),
    "papers": ("Crossref", "Crossref"),
    "news": ("Bing News", "Новости Bing"),
    "youtube": ("YouTube", "YouTube"),
    "reddit": ("Reddit", "Reddit"),
    "all": ("All sources", "Все источники"),
    "brave": ("Brave Search", "Brave Search"),
}
HISTORY = 10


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


def installed(*modules):
    return all(find_spec(name) is not None for name in modules)


class Window(Sources, DeskActions, AiActions, Commands, Connect, QWidget):
    def __init__(self, lang=None):
        super().__init__()
        saved = self.saved()
        env = language() if os.getenv("EYE_LANG") else None
        self.ru = (lang or env or saved.get("lang") or language()) == "ru"
        self.theme = saved.get("theme") if saved.get("theme") in ("dark", "light") else "system"
        limit = saved.get("limit")
        self.limit = limit if type(limit) is int and 1 <= limit <= 10 else 5
        self.expert = saved.get("expert") is True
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
        self.linked = None

        self.sounds = Sounds(self)
        self.build()
        self.set_budget(2000)
        self.sounds.turn(saved.get("sounds") is True)
        QApplication.styleHints().colorSchemeChanged.connect(self.follow_system)
        QApplication.instance().focusChanged.connect(self.keep_focus)
        self.apply_theme()
        self.show_mode()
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
        self.build_sites()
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

    def set_sounds(self, on):
        self.sounds.turn(on)
        self.remember(sounds=on)
        self.pages["settings"].sync()
        if on:
            self.sounds.click()

    def set_expert(self, on):
        self.expert = on
        self.remember(expert=on)
        self.show_mode()
        self.sync()
        self.pages["settings"].sync()

    def show_mode(self):
        """Parts of the window that differ between the simple view and the one for experts."""
        self.query.setPlaceholderText(
            self.t(
                "Search, links or docs:react.dev hooks", "Поиск, ссылки или docs:react.dev hooks"
            )
            if self.expert
            else self.t("Ask a question or paste a link", "Задайте вопрос или вставьте ссылку")
        )
        self.pages["read"].show_mode()
        if self.hits is None:
            self.pages["search"].show_hits()
        if self.report:
            self.show_size(self.report.stats)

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
        self.sites.popup().setStyleSheet(stylesheet(self.colors))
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
        self.show_mode()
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

    def begin_question(self):
        """The cursor alone is easy to miss, so say where to type."""
        self.query.clear()
        self.query.setFocus()
        self.toast.say(
            self.t(
                "Type your question in the field above and press Enter",
                "Напишите вопрос в строке сверху и нажмите Enter",
            )
        )

    def open_shorten(self):
        if not self.busy:
            sheet = ShortenSheet(self)
            self.overlay.show_sheet(sheet, sheet.link)

    def show_connect(self):
        self.go("settings")
        self.pages["settings"].show_connect()

    def focus_profile(self):
        self.go("ai")
        self.pages["ai"].profile.setFocus()

    def focus_budget(self):
        if self.items:
            self.go("read")
            if not self.expert:
                amounts = self.pages["read"].amounts
                return amounts.buttons[amounts.value].setFocus()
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
        self.pages["read"].amounts.select(self.amount())
        if self.auto or self.full:
            self.value.blockSignals(True)
            self.value.setMinimum(31)
            self.value.setSpecialValueText(
                self.t("Auto", "Авто") if self.auto else self.t("Full", "Всё")
            )
            self.value.setValue(31)
            self.value.blockSignals(False)

    def amount(self):
        """The simple name closest to the budget. The sample and experts use other numbers."""
        if self.auto or self.full:
            return "medium" if self.auto else "full"
        value = self.value.value()
        return "short" if value <= 1000 else "medium" if value <= 4000 else "long"

    def set_amount(self, name):
        self.set_budget(next(budget for key, budget, *_ in AMOUNTS if key == name))

    def nudge(self, direction):
        if self.report and self.page == "read" and not self.expert:
            names = [name for name, *_ in AMOUNTS]
            place = names.index(self.amount()) + direction
            if 0 <= place < len(names):
                self.set_amount(names[place])
        elif self.report and self.page == "read":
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
        before = stats["before"]
        self.slider.blockSignals(True)
        value = stats["budget"] if self.auto else 32 if self.full else self.value.value()
        if fresh:
            self.track_limit = intake.slider_limit(before)
        self.track_limit = max(value, self.track_limit)
        self.slider.setMaximum(self.track_limit)
        self.slider.setValue(self.track_limit if self.full else value)
        self.slider.blockSignals(False)
        self.preview.show_report(report, self.view.focus, keep=not fresh if keep is None else keep)
        self.show_size(stats)
        self.sync()

    def show_size(self, stats):
        before, after = stats["before"], stats["after"]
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
            info = (
                f"{self.num(before)} → {self.num(after)}{unit}   −{saved}%"
                if self.expert
                else self.t(f"{saved}% shorter", f"Короче на {saved}%")
            )
        else:
            info = self.num(after) + unit if self.expert else self.t("Whole text", "Весь текст")
        self.meta.setText(info)
        self.meta.setToolTip(f"{self.num(before)} → {self.num(after)}{unit} · cl100k_base")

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
        self.sounds.turn(False)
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
