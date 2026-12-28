"""The five sections of Eye Desktop. Pages own widgets, the window owns state and actions."""

import re
from html import escape

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFrame,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import __version__, _native, cache, clients, savings, search
from .changes import Review
from .desk import TASKS
from .desktop_connect import CLIENTS
from .desktop_theme import mark
from .desktop_widgets import (
    COLUMN,
    ArrowBox,
    Elided,
    Prose,
    Reader,
    Results,
    Segment,
    answer,
    clear,
    column,
    frame,
    label,
    restyle,
    row,
)
from .intake import MAX_SOURCES, Source
from .phrases import KEENABLE, about_keenable

# What the top bar understands besides a query: text on the page, text for the bar, meaning.
SAMPLES = (
    (
        "docs:react.dev hooks",
        "docs:react.dev hooks",
        "Find a page in the documentation of a site",
        "Найти страницу в документации сайта",
    ),
    (
        "pypi:httpx npm:zod",
        "pypi:httpx npm:zod",
        "Versions and dependencies of packages",
        "Версии и зависимости пакетов",
    ),
    (
        "gh:pallets/flask",
        "gh:pallets/flask",
        "A README. Links to files and pull requests work",
        "README, а по ссылке файл или pull request",
    ),
    (
        "stackoverflow.com/questions/…",
        "https://stackoverflow.com/questions/231767",
        "A question with its best answers",
        "Вопрос вместе с лучшими ответами",
    ),
    ("yt:rfscVS0vtbw", "yt:rfscVS0vtbw", "Captions of a video", "Субтитры видео"),
)

# The same for the simple view: ordinary words and links, no prefixes.
EXAMPLES = (
    ("what is an API", "что такое API", "A question", "Вопрос"),
    (
        "https://en.wikipedia.org/wiki/API",
        "https://ru.wikipedia.org/wiki/API",
        "A link to a page",
        "Ссылка на страницу",
    ),
    (
        "https://github.com/pallets/flask",
        "https://github.com/pallets/flask",
        "A project on GitHub",
        "Проект на GitHub",
    ),
)
# Amounts of text in the simple view: name, budget in tokens, words.
AMOUNTS = (
    ("short", 500, "Short", "Коротко"),
    ("medium", 2000, "Medium", "Средне"),
    ("long", 8000, "Detailed", "Подробно"),
    ("full", "full", "Everything", "Всё"),
)


class Combo(ArrowBox, QComboBox):
    def wheelEvent(self, event):
        event.ignore()  # A stray scroll must not change the provider or the profile.


def scroll(widget):
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setWidget(widget)
    return area


def centered(width):
    """A page body that stays readable on a wide screen."""
    outer = QWidget()
    line = row(None, 0)
    outer.setLayout(line)
    inner = QWidget()
    inner.setMaximumWidth(width)
    inner.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
    line.addStretch(1)
    line.addWidget(inner, 1000)
    line.addStretch(1)
    return outer, inner


class SearchPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.stack = QStackedWidget()
        column(self).addWidget(self.stack)
        self.logos = []
        self.totals = []
        self.simple = self.build_simple()
        self.expert = self.build_expert()
        self.results = self.build_results()

    def home(self):
        page, inner = centered(680)
        self.stack.addWidget(page)
        box = column(inner, 9, (20, 20, 20, 20))
        box.addStretch(3)
        head = row(box, 12)
        self.logos.append(label(head))
        head.addStretch(1)
        self.totals.append(self.total(head))
        box.addSpacing(8)
        return page, box

    def total(self, line):
        """Tokens saved so far. Hidden until there are some."""
        w = self.w
        part = QWidget()
        line.addWidget(part, 0, Qt.AlignmentFlag.AlignVCenter)
        text = column(part, 0)
        name = label(text, "muted")
        w.say(name.setText, "Tokens saved", "Сэкономлено токенов")
        part.number = label(text, "total")
        for item in (name, part.number):
            item.setAlignment(Qt.AlignmentFlag.AlignRight)
        w.say(
            part.setToolTip,
            "Counted when a text goes to an AI: copied from eye or read by a connected program. "
            "The count stays on this computer.",
            "Считается, когда текст уходит к ИИ: скопирован из eye или прочитан подключённой "
            "программой. Число хранится только на этом компьютере.",
        )
        return part

    def show_total(self):
        saved = savings.total()
        for part in self.totals:
            part.number.setText(self.w.num(saved))
            part.setVisible(saved > 0)

    def build_simple(self):
        w = self.w
        page, box = self.home()
        w.say(label(box, "title", True).setText, "What do you want to do?", "Что хотите сделать?")
        box.addSpacing(10)
        self.choices = [
            self.choice(box, *item)
            for item in (
                (
                    "search",
                    "Find an answer",
                    "Найти ответ",
                    "Ask a question. Eye finds pages and keeps the main part",
                    "Задайте вопрос. Eye найдёт страницы и оставит главное",
                    w.begin_question,
                ),
                (
                    "file",
                    "Shorten a page or file",
                    "Сократить страницу или файл",
                    "Give your AI only what matters, so it uses fewer tokens",
                    "ИИ получит только важное и потратит меньше токенов",
                    w.open_shorten,
                ),
                (
                    "ai",
                    "Connect eye to my AI",
                    "Подключить к моему ИИ",
                    "Claude Code, Cursor or VS Code will search and read with eye",
                    "Claude Code, Cursor или VS Code будут искать и читать через eye",
                    w.show_connect,
                ),
            )
        ]
        box.addSpacing(16)
        w.say(label(box, "section").setText, "For example", "Например")
        rows = QVBoxLayout()
        rows.setSpacing(1)
        box.addLayout(rows)
        self.examples = [
            self.sample(rows, (en, ru), (en, ru), *about, width=284) for en, ru, *about in EXAMPLES
        ]
        box.addStretch(4)
        return page

    def build_expert(self):
        w = self.w
        page, box = self.home()
        w.say(
            label(box, "title", True).setText,
            "Find sources and build context for AI",
            "Найдите источники и соберите контекст для ИИ",
        )
        w.say(
            label(box, "muted", True).setText,
            "Type a query or paste a link above. Files can be dropped anywhere in the window.",
            "Введите запрос или вставьте ссылку в строку сверху. "
            "Файлы можно бросить в любое место окна.",
        )
        box.addSpacing(14)
        for pair in (
            (
                ("file", "Open files", "Открыть файлы", w.choose),
                ("spark", "Open the sample article", "Открыть пример статьи", w.demo),
            ),
            (
                ("ai", "Set up an AI profile", "Настроить профиль ИИ", lambda: w.go("ai")),
                ("search", "All commands", "Все команды", w.open_palette),
            ),
        ):
            line = row(box, 9)
            for icon, en, ru, action in pair:
                w.button(line, en, ru, action, "action", icon)
                line.setStretch(line.count() - 1, 1)
        box.addSpacing(16)
        w.say(label(box, "section").setText, "You can also type", "Ещё можно ввести")
        rows = QVBoxLayout()
        rows.setSpacing(1)
        box.addLayout(rows)
        self.samples = [
            self.sample(rows, (shown, shown), (text, text), *about)
            for shown, text, *about in SAMPLES
        ]
        box.addStretch(4)
        return page

    def build_results(self):
        w = self.w
        page, inner = centered(980)
        box = column(inner, 12, (26, 18, 26, 16))
        head = row(box, 10)
        self.heading = label(head, "heading")
        self.heading.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.setStretch(0, 1)
        self.filter = QLineEdit()
        self.filter.setClearButtonEnabled(True)
        self.filter.setFixedWidth(230)
        w.say(self.filter.setPlaceholderText, "Filter this list", "Отфильтровать список")
        self.filter.textChanged.connect(lambda text: self.list.narrow(text))
        head.addWidget(self.filter)
        self.list = Results()
        self.list.opened.connect(w.open_hits)
        self.list.changed.connect(self.sync)
        self.list.refused.connect(
            lambda: w.toast.say(w.t("Up to five at a time", "Можно отметить до пяти"))
        )
        box.addWidget(self.list, 1)
        foot = row(box)
        self.count = label(foot, "muted")
        foot.addStretch(1)
        self.copy = w.button(foot, "Copy list", "Копировать список", w.copy, "ghost", "copy")
        self.pin = w.button(foot, "To desk", "На стол", w.pin, "ghost", "pin")
        self.more = w.button(
            foot, "Add to reading", "Добавить к чтению", lambda: w.open_hits(True), "", "plus"
        )
        self.open = w.button(foot, "Open", "Открыть", w.open_hits, "primary")
        self.stack.addWidget(page)
        return page

    def choice(self, box, icon, en, ru, hint_en, hint_ru, action):
        """A large button with a line that says what happens."""
        w = self.w
        button = QPushButton()
        button.setObjectName("goal")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False: action())
        w.tint(button, icon, "accent", True)
        button.setIconSize(QSize(24, 24))
        text = column(button, 2, (58, 12, 16, 12))
        for name, words in (("section", (en, ru)), ("muted", (hint_en, hint_ru))):
            part = label(text, name)
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            w.say(part.setText, *words)
        w.say(button.setAccessibleName, en, ru)
        w.say(button.setAccessibleDescription, hint_en, hint_ru)
        box.addWidget(button)
        return button

    def sample(self, box, shown, text, en, ru, width=232):
        """An example that goes to the top bar, where it can be changed before Enter."""
        w = self.w
        button = QPushButton()
        button.setObjectName("sample")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda checked=False: w.begin(w.t(*text)))
        line = row(None, 12, (8, 0, 8, 0))
        button.setLayout(line)
        code = label(line, "code")
        w.say(code.setText, *shown)
        code.setFixedWidth(width)
        about = label(line, "muted")
        line.setStretch(1, 1)
        for part in (code, about):
            part.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        w.say(about.setText, en, ru)
        w.say(button.setAccessibleName, f"{shown[0]}. {en}", f"{shown[1]}. {ru}")
        box.addWidget(button)
        return button

    def show_hits(self):
        w = self.w
        home = self.expert if w.expert else self.simple
        self.stack.setCurrentWidget(home if w.hits is None else self.results)
        self.show_total()
        self.filter.clear()
        self.list.fill(w.hits.docs if w.hits else [])
        self.title()

    def title(self):
        w = self.w
        if w.hits:
            name = w.t("Links · ", "Ссылки · ") if w.hits_kind == "links" else ""
            self.heading.setText(name + w.hits_title)
        self.sync()

    def sync(self):
        w = self.w
        marked = len(self.list.marked())
        shown = sum(not self.list.item(i).isHidden() for i in range(self.list.count()))
        text = w.t("Found: ", "Найдено: ") + str(shown)
        if marked:
            text += w.t("   Marked: ", "   Отмечено: ") + f"{marked} / {MAX_SOURCES}"
        else:
            text += w.t("   Space marks, Enter opens", "   Пробел отмечает, Enter открывает")
        self.count.setText(text)
        ready = bool(self.list.chosen()) and not w.busy
        for button in (self.open, self.more):
            button.setEnabled(ready)
        self.more.setVisible(bool(w.items) and not w.example)
        self.copy.setEnabled(shown > 0)
        self.pin.setEnabled(shown > 0)

    def text(self):
        """The visible hits, or only the marked ones, as a cited list."""
        docs = self.list.marked()
        if not docs:
            items = [self.list.item(i) for i in range(self.list.count())]
            docs = [item.data(Qt.ItemDataRole.UserRole) for item in items if not item.isHidden()]
        return "\n\n".join(
            "\n".join([f"[{i}] {d.title} · {d.source}", d.url, *filter(None, d.blocks)])
            for i, d in enumerate(docs, 1)
        )

    def paint_theme(self, colors):
        for logo in self.logos:
            logo.setPixmap(mark(76, colors))
        self.list.row.colors = colors
        self.list.viewport().update()


class ReadPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        self.stack = QStackedWidget()
        column(self).addWidget(self.stack)

        empty, inner = centered(460)
        box = column(inner, 10, (20, 20, 20, 20))
        box.addStretch(2)
        w.say(label(box, "heading").setText, "Nothing open yet", "Пока ничего не открыто")
        w.say(
            label(box, "muted", True).setText,
            "Open up to five pages or files. Eye keeps the main part and adds the sources, "
            "ready to copy for your AI.",
            "Откройте до пяти страниц или файлов. Eye отберёт главное, добавит источники "
            "и подготовит текст для вашего ИИ.",
        )
        box.addSpacing(6)
        line = row(box)
        w.button(line, "Open files", "Открыть файлы", w.choose, "primary")
        w.button(line, "Open the sample", "Открыть пример", w.demo)
        line.addStretch(1)
        box.addStretch(3)
        self.stack.addWidget(empty)

        page = QWidget()
        body = column(page)
        head = column(self.holder(body), 10, (20, 12, 20, 10))
        self.tabs = row(head, 6)
        tools = row(head, 6)
        self.view = Segment()
        w.say(self.view.add("text").setText, "Text", "Текст")
        w.say(self.view.add("changes").setText, "Changes", "Изменения")
        w.say(
            self.view.buttons["changes"].setToolTip,
            "Compare one source with its saved snapshot (F9)",
            "Сравнить один источник с сохранённым снимком (F9)",
        )
        self.view.chosen.connect(
            lambda value: w.show_changes() if value == "changes" else w.show_context()
        )
        tools.addWidget(self.view)
        self.focus = QLineEdit()
        self.focus.setClearButtonEnabled(True)
        self.focus.setMaxLength(512)
        w.say(self.focus.setPlaceholderText, "Focus on a topic", "Отобрать главное по теме")
        self.focus.textChanged.connect(w.change_focus)
        tools.addWidget(self.focus, 1)
        self.accept = w.button(
            tools, "Save snapshot", "Сохранить снимок", w.save_snapshot, "", "check"
        )
        self.find_button = w.icon_button(tools, "search", "Find in text", "Найти в тексте", w.find)
        self.links = w.icon_button(
            tools, "link", "Links on this page", "Ссылки со страницы", w.show_links
        )
        self.options = w.icon_button(
            tools,
            "settings",
            "Reading options: pages, scans, JavaScript",
            "Параметры чтения: страницы, сканы, JavaScript",
            w.open_options,
        )
        self.reload = w.icon_button(tools, "reload", "Reload (F5)", "Обновить (F5)", w.refresh)
        self.pin = w.icon_button(
            tools, "pin", "Pin to desk (Ctrl+D)", "Закрепить на столе (Ctrl+D)", w.pin
        )
        self.save = w.icon_button(
            tools, "save", "Save to a file (Ctrl+S)", "Сохранить в файл (Ctrl+S)", w.save
        )

        self.finder = frame("top", body)
        line = row(None, 6, (20, 6, 20, 6))
        self.finder.setLayout(line)
        self.needle = QLineEdit()
        w.say(self.needle.setPlaceholderText, "Find in text", "Найти в тексте")
        self.needle.setFixedWidth(300)
        self.needle.textChanged.connect(self.look)
        self.needle.returnPressed.connect(lambda: self.move_hit(1))
        line.addWidget(self.needle)
        self.hits = label(line, "muted")
        w.icon_button(line, "up", "Previous", "Предыдущее", lambda: self.move_hit(-1))
        w.icon_button(line, "down", "Next", "Следующее", lambda: self.move_hit(1))
        line.addStretch(1)
        w.icon_button(line, "close", "Close (Esc)", "Закрыть (Esc)", self.close_find)
        self.finder.hide()

        self.reader = w.reader(Reader())
        self.reader.loaded.connect(self.count_hits)
        body.addWidget(self.reader, 1)

        bar = frame("bar", body)
        foot = row(None, 9, (20, 10, 20, 10))
        bar.setLayout(foot)
        self.question = label(foot, "muted")
        w.say(self.question.setText, "How much text for the AI?", "Сколько текста отдать ИИ?")
        self.amounts = Segment()
        for name, _, en, ru in AMOUNTS:
            w.say(self.amounts.add(name).setText, en, ru)
        self.amounts.chosen.connect(w.set_amount)
        foot.addWidget(self.amounts)
        self.gap = QWidget()
        foot.addWidget(self.gap, 1)
        self.caption = label(foot, "muted")
        w.say(self.caption.setText, "Token budget", "Бюджет токенов")
        self.value = QSpinBox()
        self.value.setRange(32, 1000000)
        self.value.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.value.setFixedWidth(82)
        self.value.setKeyboardTracking(False)
        self.value.setValue(2000)
        self.value.valueChanged.connect(w.set_budget)
        foot.addWidget(self.value)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(32, 8000)
        self.slider.setSingleStep(32)
        self.slider.setPageStep(256)
        self.slider.setMinimumWidth(90)
        self.slider.valueChanged.connect(w.set_budget)
        w.say(self.slider.setAccessibleName, "Token budget", "Бюджет токенов")
        w.say(self.value.setAccessibleName, "Token budget", "Бюджет токенов")
        foot.addWidget(self.slider, 1)
        self.presets = Segment()
        w.say(self.presets.add("auto").setText, "Auto", "Авто")
        for n in (2000, 4000, 8000):
            self.presets.add(n).setText(f"{n // 1000}k")
        w.say(self.presets.add("full").setText, "Full", "Всё")
        for button in self.presets.buttons.values():
            button.setStyleSheet("padding: 0 8px;")
        self.presets.chosen.connect(w.set_budget)
        foot.addWidget(self.presets)
        self.meta = label(foot, "count")
        self.meta.setMinimumWidth(148)
        self.meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.meta.setToolTip("cl100k_base")
        self.copy = w.button(foot, "Copy for AI", "В буфер для ИИ", w.copy, "primary")
        self.copy.setToolTip("Ctrl+Shift+C")
        self.stack.addWidget(page)

    @staticmethod
    def holder(layout):
        w = QWidget()
        layout.addWidget(w)
        return w

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.show_mode()

    def show_mode(self):
        """Four amounts in words, or the exact budget for experts."""
        expert = self.w.expert
        for part in (self.question, self.amounts, self.gap):
            part.setVisible(not expert)
        for part in (self.value, self.slider, self.presets):
            part.setVisible(expert)
        # The number next to it explains itself when space is short.
        self.caption.setVisible(expert and self.width() >= 980)

    def rebuild(self):
        w = self.w
        self.stack.setCurrentIndex(int(bool(w.items)))
        clear(self.tabs)
        if len(w.items) > 1:
            self.tab(w.t("All sources", "Все источники"), -1)
        for i, item in enumerate(w.items):
            self.tab(item.doc.title, i, item.stale)
        if len(w.items) < MAX_SOURCES and not w.example:
            w.icon_button(self.tabs, "plus", "Add files", "Добавить файлы", w.choose, listed=False)
        self.tabs.addStretch(1)

    def tab(self, title, index, stale=False):
        w = self.w
        box = frame("source", self.tabs, 4)
        box.setMaximumWidth(250)
        line = row(None, 2, (1, 1, 5 if index >= 0 else 1, 1))
        box.setLayout(line)
        button = Elided(title)
        button.setObjectName("sourcename")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.clicked.connect(lambda _=False: w.select(index))
        button.setAccessibleName(title)
        # Qt would read markup in a plain tooltip.
        button.setToolTip(
            "<qt>"
            + escape(title)
            + (
                w.t("<br>Not reloaded, earlier text", "<br>Не обновлено, прежний текст")
                if stale
                else ""
            )
        )
        if stale:
            button.setIcon(w.icon("clock", "gold"))
        line.addWidget(button, 1)
        on = (w.selected if w.selected is not None else -1) == index
        button.setChecked(on)
        restyle(box, "on", "true" if on or len(w.items) == 1 else "false")
        if index >= 0:
            w.icon_button(
                line,
                "close",
                "Close this source",
                "Закрыть источник",
                lambda: w.close_source(index),
                name="tiny",
                listed=False,
            )

    def sync(self):
        w = self.w
        idle = not w.busy
        ready = idle and w.report is not None
        single = bool(w.view and len(w.view.docs) == 1)
        reviewing = isinstance(w.view, Review)
        self.view.select("changes" if reviewing else "text")
        self.view.buttons["text"].setEnabled(idle)
        self.view.buttons["changes"].setEnabled(idle and single)
        self.accept.setVisible(reviewing and not w.example)
        item = w.items[w.selected] if w.selected is not None and w.items else None
        self.accept.setEnabled(
            ready
            and reviewing
            and not w.report.stats.get("omitted_changes")
            and not (item and item.stale)
        )
        for button in (self.pin, self.save, self.copy):
            button.setEnabled(ready)
        self.reload.setEnabled(idle and bool(w.items) and not w.example)
        self.options.setEnabled(idle and w.selected is not None and not w.example)
        self.links.setEnabled(idle and bool(w.view and any(d.links for d in w.view.docs)))
        for control in (self.value, self.slider, self.presets, self.focus):
            control.setEnabled(idle)

    def open_find(self):
        self.finder.show()
        self.needle.setFocus()
        self.needle.selectAll()
        self.look(self.needle.text())

    def close_find(self):
        if self.finder.isHidden():
            return False
        self.finder.hide()
        self.reader.search("")
        self.reader.setFocus()
        return True

    def look(self, text):
        self.reader.search(text)
        self.count_hits()

    def move_hit(self, direction):
        self.reader.move_hit(direction)
        self.count_hits()

    def count_hits(self):
        r = self.reader
        found = len(r.hits)
        total = f"{found}+" if found == r.MATCHES else str(found)
        self.hits.setText(f"{r.hit + 1 if found else 0} / {total}" if r.needle else "")


class DeskPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        page, inner = centered(1240)
        column(self).addWidget(page)
        box = row(None, 22, (26, 18, 26, 18))
        inner.setLayout(box)

        left = QWidget()
        box.addWidget(left, 5)
        side = column(left, 10)
        head = row(side)
        w.say(label(head, "heading").setText, "Desk", "Рабочий стол")
        head.addStretch(1)
        self.count = label(head, "muted")
        self.hint = label(side, "muted", True)
        w.say(
            self.hint.setText,
            "Collect quotes and notes for one task. Pin the open text with Ctrl+D or write "
            "a note below. The desk lives until you close Eye.",
            "Соберите цитаты и заметки для одной задачи. Открытый текст закрепляется через "
            "Ctrl+D, заметку можно написать ниже. Стол хранится, пока открыт Eye.",
        )
        holder = QWidget()
        self.cards = column(holder, 8, (0, 0, 6, 0))
        self.cards.addStretch(1)
        side.addWidget(scroll(holder), 1)
        self.note = w.editor(w.add_note, 64)
        w.say(self.note.setPlaceholderText, "Write a note", "Напишите заметку")
        side.addWidget(self.note)
        line = row(side)
        line.addStretch(1)
        self.add = w.button(line, "Add note", "Добавить заметку", w.add_note, "", "plus")

        right = QWidget()
        box.addWidget(right, 6)
        side = column(right, 10)
        w.say(label(side, "heading").setText, "Task for an agent", "Задание для агента")
        self.task = w.editor(w.handoff, 64)
        w.say(
            self.task.setPlaceholderText,
            "What should the agent do with these materials?",
            "Что агент должен сделать с этими материалами?",
        )
        side.addWidget(self.task)
        line = row(side)
        w.say(
            label(line, "muted", True).setText,
            "Prepared on this computer. Nothing is sent.",
            "Собирается на компьютере. Никуда не отправляется.",
        )
        line.setStretch(0, 1)
        self.build = w.button(line, "Prepare", "Собрать", w.handoff, "primary")
        card = frame("card", side, 1)
        body = column(card, 0, (1, 4, 1, 1))
        line = row(body, 4, (15, 6, 8, 2))
        self.name = label(line, "section")
        line.addStretch(1)
        self.copy = w.icon_button(line, "copy", "Copy", "Копировать", w.copy)
        self.save = w.icon_button(line, "save", "Save to a file", "Сохранить в файл", w.save)
        self.reader = w.reader(Reader(wide=True))
        body.addWidget(self.reader, 1)

    def rebuild(self):
        w = self.w
        clear(self.cards)
        for i, text in enumerate(w.desk.pins):
            self.card(i, text)
        self.cards.addStretch(1)
        self.hint.setVisible(not w.desk.pins)
        used = sum(map(len, w.desk.pins))
        self.count.setText(f"{len(w.desk.pins)} / 20   ·   {w.num(used)}" + w.t(" chars", " симв."))
        self.show_text()

    def card(self, index, text):
        w = self.w
        title, detail = describe(text, w.ru)
        box = frame("card", self.cards)
        line = row(None, 4, (5, 5, 8, 5))
        box.setLayout(line)
        button = Elided(title)
        button.setObjectName("sourcename")
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setStyleSheet("font-size: 14px;")
        button.clicked.connect(lambda _=False: w.show_pin(index))
        button.setToolTip(w.t("Show this item", "Показать этот материал"))
        line.addWidget(button, 1)
        label(line, "faint").setText(detail)
        w.icon_button(
            line,
            "close",
            "Remove from desk",
            "Убрать со стола",
            lambda: w.drop_pin(index),
            name="tiny",
            listed=False,
        )
        restyle(box, "on", "true" if w.pin_shown == index else "false")

    def show_text(self):
        w = self.w
        if w.brief:
            self.name.setText(w.t("Ready to copy", "Готовое задание"))
        elif w.pin_shown is not None:
            self.name.setText(w.t("Item ", "Материал ") + str(w.pin_shown + 1))
        else:
            self.name.setText(w.t("Everything on the desk", "Всё на столе"))
        text = w.desk_text()
        self.reader.show_text(text or w.t("The desk is empty.", "На столе пока пусто."))
        for button in (self.copy, self.save):
            button.setEnabled(bool(text))


def describe(text, ru):
    """Name a pinned report by its first source and a note by its first line."""
    match = re.match(r"\[1\] (.+) · ([\w-]+)\n", text)
    size = f"{len(text):,}".replace(",", " ") + (" симв." if ru else " chars")
    if not match:
        return text.split("\n", 1)[0][:200], ("заметка · " if ru else "note · ") + size
    more = len(re.findall(r"^\[\d+\] .+ · [\w-]+$", text, re.M)) - 1
    return match[1] + (f"  +{more}" if more > 0 else ""), size


class AiPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        body = column(self)

        top = frame("top", body)
        head = row(None, 8, (20, 10, 20, 10))
        top.setLayout(head)
        self.profile = Combo()
        self.profile.setMinimumWidth(150)
        self.profile.activated.connect(lambda i: w.choose_agent(self.profile.itemData(i)))
        w.say(self.profile.setAccessibleName, "API profile", "Профиль API")
        head.addWidget(self.profile)
        self.model = QLineEdit()
        self.model.setMaxLength(200)
        self.model.setMinimumWidth(180)
        self.model.setMaximumWidth(280)
        w.say(self.model.setPlaceholderText, "Model ID", "Название модели (ID)")
        self.model.editingFinished.connect(lambda: w.set_model(self.model.text()))
        head.addWidget(self.model, 2)
        self.key = w.button(head, "Key", "Ключ", w.open_key, "", "key")
        self.address = label(head, "faint")
        self.address.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        head.setStretch(3, 3)
        self.forget = w.button(
            head, "Reset conversation", "Сбросить диалог", w.reset_dialogue, "ghost"
        )

        self.stack = QStackedWidget()
        body.addWidget(self.stack, 1)

        empty, inner = centered(560)
        box = column(inner, 9, (24, 24, 24, 24))
        box.addStretch(2)
        self.empty_title = label(box, "heading", True)
        self.empty_text = label(box, "muted", True)
        box.addStretch(3)
        self.stack.addWidget(empty)

        chat, inner = centered(COLUMN + 40)
        self.messages = column(inner, 6, (20, 16, 20, 16))
        self.area = scroll(chat)
        self.stack.addWidget(self.area)

        check, inner = centered(COLUMN + 60)
        box = column(inner, 10, (20, 16, 20, 14))
        w.say(label(box, "heading").setText, "Review before sending", "Проверьте перед отправкой")
        self.review_meta = label(box, "muted", True)
        card = frame("card", box, 1)
        self.request = w.reader(Reader(wide=True))
        column(card, 0, (1, 1, 1, 1)).addWidget(self.request)
        line = row(box)
        w.say(
            label(line, "muted", True).setText,
            "The provider may charge for this request.",
            "Провайдер может взять плату за запрос.",
        )
        line.setStretch(0, 1)
        w.button(line, "Cancel", "Отмена", w.cancel_request)
        self.send = w.button(line, "Send", "Отправить", w.send, "primary")
        self.send.setToolTip("Ctrl+G")
        self.stack.addWidget(check)

        self.composer = QWidget()
        body.addWidget(self.composer)
        line = row(None, 0)
        self.composer.setLayout(line)
        inner = QWidget()
        inner.setMaximumWidth(COLUMN + 40)
        line.addStretch(1)
        line.addWidget(inner, 1000)
        line.addStretch(1)
        box = column(inner, 8, (20, 4, 20, 14))
        line = row(box, 6)
        self.kind = Segment()
        w.say(self.kind.add("ask").setText, "About materials", "По материалам")
        w.say(self.kind.add("chat").setText, "Conversation", "Диалог")
        self.kind.chosen.connect(w.set_kind)
        line.addWidget(self.kind)
        self.quick = []
        for cmd, en, ru in (
            ("/brief", "Summary", "Сводка"),
            ("/compare", "Compare", "Сравнение"),
            ("/tasks", "Tasks", "Задачи"),
        ):
            button = w.button(line, en, ru, lambda cmd=cmd: w.prepare(cmd), "ghost", "spark")
            w.say(button.setToolTip, *TASKS[cmd])
            self.quick.append(button)
        line.addStretch(1)
        self.stop = w.button(
            line, "Stop waiting", "Не ждать ответа", w.stop_waiting, "ghost", "stop"
        )
        line = row(box, 8)
        self.text = w.editor(w.prepare_text, 60)
        line.addWidget(self.text, 1)
        self.go = w.button(line, "Review", "Проверить", w.prepare_text, "primary")
        self.go.setFixedHeight(60)
        self.context = label(box, "faint", True)

    def rebuild(self):
        """Repaint the transcript of the selected profile."""
        w = self.w
        clear(self.messages)
        for entry in w.transcript():
            self.exchange(*entry)
        if w.waiting and w.waiting.agent == w.desk.agent:
            self.exchange(w.waiting.question, None, w.waiting_kind, None)
        self.messages.addStretch(1)
        self.sync()

        def bottom():
            bar = self.area.verticalScrollBar()
            bar.setValue(bar.maximum())

        # Messages grow once their text is laid out.
        QTimer.singleShot(0, bottom)
        QTimer.singleShot(60, bottom)

    def exchange(self, question, reply, kind, index):
        w = self.w
        name = w.t("You", "Вы")
        if kind == "ask":
            name += w.t("   ·   about materials", "   ·   по материалам")
        label(self.messages, "who").setText(name)
        card = frame("message", self.messages)
        ask = w.reader(Prose(), listed=False)
        column(card, 0).addWidget(ask)
        ask.load([(question, "body")])
        self.messages.addSpacing(4)
        line = row(self.messages, 2)
        who = label(line, "who")
        restyle(who, "agent", "true")
        who.setText(w.desk.agent.name + "   ·   " + w.desk.agent.model)
        line.addStretch(1)
        if reply is None:
            label(self.messages, "muted").setText(w.t("Waiting for a reply…", "Жду ответ…"))
            return
        for icon, en, ru, action in (
            ("copy", "Copy reply", "Копировать ответ", w.copy_reply),
            ("pin", "Pin to desk", "Закрепить на столе", w.pin_reply),
            ("save", "Save to a file", "Сохранить в файл", w.save_reply),
        ):
            w.icon_button(
                line, icon, en, ru, lambda run=action: run(index), name="tiny", listed=False
            )
        text = w.reader(Prose(), listed=False)
        self.messages.addWidget(text)
        text.load(answer(reply))
        self.messages.addSpacing(10)

    def show_request(self, request):
        w = self.w

        def content():
            yield w.t("Instructions", "Инструкции"), "label"
            yield request.system, "muted"
            for message in request.messages():
                mine = message["role"] == "user"
                yield (
                    (w.t("You", "Вы") if mine else request.agent.name),
                    "you" if mine else "agent",
                )
                yield message["content"], "body"

        self.review_meta.setText(
            f"{request.agent.name}   ·   {request.agent.model}   ·   "
            f"{w.num(len(request.preview()))}"
            + w.t(" characters", " символов")
            + "\n"
            + request.agent.url
        )
        self.request.load(content())

    def fill_profiles(self):
        w = self.w
        self.profile.blockSignals(True)
        self.profile.clear()
        for name in w.profiles:
            self.profile.addItem(name, name)
        self.profile.setCurrentIndex(self.profile.findData(w.desk.agent.name))
        self.profile.blockSignals(False)
        self.model.setText(w.desk.agent.model)

    def sync(self):
        w = self.w
        agent = w.desk.agent
        sending = w.waiting is not None
        reviewing = w.pending is not None
        status = {
            "session": w.t("Session key", "Ключ на сеанс"),
            "environment": w.t("Key from environment", "Ключ из среды"),
            "none": w.t("No key needed", "Ключ не нужен"),
            "missing": w.t("Enter key", "Ввести ключ"),
            "invalid": w.t("Fix key", "Исправить ключ"),
        }[agent.key_status]
        self.key.setText(status)
        self.key.setEnabled(bool(agent.key_env) and not reviewing)
        self.address.setText(agent.url)
        self.address.setToolTip(agent.url)
        self.profile.setEnabled(not reviewing)
        self.model.setEnabled(not reviewing)
        self.forget.setVisible(bool(w.transcript()) and not reviewing)
        self.composer.setVisible(not reviewing)
        waiting_here = sending and w.waiting.agent == agent
        self.stack.setCurrentIndex(2 if reviewing else int(bool(w.transcript() or waiting_here)))
        self.stop.setVisible(sending)
        self.kind.select(w.kind)
        self.text.setPlaceholderText(
            w.t("Ask a question about the materials", "Задайте вопрос по материалам")
            if w.kind == "ask"
            else w.t("Write a message", "Напишите сообщение")
        )
        self.go.setEnabled(not sending)
        material = bool(w.desk.pins) or (w.report is not None)
        for button in self.quick:
            button.setEnabled(not sending and material)
        self.context.setText(self.scope())
        steps = []
        if not agent.model:
            steps.append(w.t("Enter a model ID above.", "Укажите ID модели в поле сверху."))
        if agent.key_status in ("missing", "invalid"):
            steps.append(
                w.t(
                    "Enter an API key. It stays in memory until you close Eye.",
                    "Введите ключ API. Он хранится в памяти, пока открыт Eye.",
                )
            )
        if steps:
            self.empty_title.setText(w.t("Set up the profile", "Настройте профиль"))
            steps = [f"{i}. {step}" for i, step in enumerate(steps, 1)]
            steps.append(
                w.t(
                    "\nOllama and LM Studio run on this computer and need no key.",
                    "\nOllama и LM Studio работают на этом компьютере, ключ им не нужен.",
                )
            )
            self.empty_text.setText("\n".join(steps))
        else:
            self.empty_title.setText(w.t("Ask about your materials", "Спросите о своих материалах"))
            self.empty_text.setText(
                w.t(
                    "You will see the exact text and address before anything is sent.",
                    "Перед отправкой Eye покажет точный текст запроса и адрес.",
                )
            )

    def scope(self):
        """Say what the next request contains besides the question."""
        w = self.w
        if w.desk.pins:
            what = w.t("Desk items: ", "Материалов со стола: ") + str(len(w.desk.pins))
        elif w.kind == "ask" and w.report is not None:
            what = w.t("Open text: ", "Открытый текст: ")
            what += ", ".join(doc.title for doc in w.report.docs)
        else:
            what = w.t("No materials", "Без материалов")
        if w.kind == "chat":
            what += w.t("   ·   Earlier exchanges: ", "   ·   Прошлых пар сообщений: ")
            what += f"{len(w.desk.dialogue)} / 3"
        return w.t("The request will include:   ", "В запрос войдёт:   ") + what


SHORTCUTS = (
    ("Ctrl+K", "All commands", "Все команды"),
    ("Ctrl+L", "Search bar", "Строка поиска"),
    ("Ctrl+O", "Open files", "Открыть файлы"),
    ("Alt+Left", "Back", "Назад"),
    ("Alt+Right", "Forward", "Вперёд"),
    ("Ctrl+F", "Find in text", "Найти в тексте"),
    ("F5", "Reload sources", "Обновить источники"),
    ("F9", "Compare with the snapshot", "Сравнить со снимком"),
    ("Alt+-", "Less text", "Меньше текста"),
    ("Alt+=", "More text", "Больше текста"),
    ("Ctrl+Shift+C", "Copy for AI", "В буфер для ИИ"),
    ("Ctrl+S", "Save to a file", "Сохранить в файл"),
    ("Ctrl+D", "Pin to desk", "Закрепить на столе"),
    ("F7", "Ask about materials", "Спросить по материалам"),
    ("Ctrl+G", "Send a reviewed request", "Отправить проверенный запрос"),
    ("F8", "Switch language", "Сменить язык"),
)


class SettingsPage(QWidget):
    def __init__(self, w):
        super().__init__()
        self.w = w
        page, inner = centered(720)
        self.area = scroll(page)
        column(self).addWidget(self.area)
        box = column(inner, 12, (26, 22, 26, 26))
        w.say(label(box, "heading").setText, "Settings", "Настройки")

        self.theme = Segment()
        w.say(self.theme.add("system").setText, "System", "Как в системе")
        w.say(self.theme.add("dark").setText, "Dark", "Тёмная")
        w.say(self.theme.add("light").setText, "Light", "Светлая")
        self.theme.chosen.connect(w.set_theme)
        self.option(box, "Theme", "Тема", self.theme)

        self.lang = Segment()
        self.lang.add("ru").setText("Русский")
        self.lang.add("en").setText("English")
        self.lang.chosen.connect(w.set_language)
        self.option(box, "Language", "Язык", self.lang)

        self.mode = Segment()
        w.say(self.mode.add(False).setText, "Simple", "Простой")
        w.say(self.mode.add(True).setText, "For experts", "Для опытных")
        self.mode.chosen.connect(w.set_expert)
        self.option(
            box,
            "View",
            "Вид",
            self.mode,
            "For experts adds the exact token budget and short addresses",
            "Для опытных: точный бюджет токенов и короткие адреса",
        )

        self.limit = QSpinBox()
        self.limit.setRange(1, 10)
        self.limit.setFixedWidth(70)
        self.limit.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.limit.valueChanged.connect(w.set_limit)
        self.option(
            box,
            "Search results",
            "Результатов в поиске",
            self.limit,
            "From 1 to 10 for each search",
            "От 1 до 10 на каждый запрос",
        )

        self.whole = Segment()
        w.say(self.whole.add(False).setText, "Off", "Выкл.")
        w.say(self.whole.add(True).setText, "On", "Вкл.")
        self.whole.chosen.connect(lambda on: w.open_whole_web() if on else w.set_whole_web(False))
        self.option(
            box,
            "Search the whole web",
            "Искать по всему интернету",
            self.whole,
            "With Keenable, when DuckDuckGo does not help. It keeps your searches",
            "Через Keenable, если DuckDuckGo не помог. Он хранит ваши запросы",
        )

        self.sounds = Segment()
        w.say(self.sounds.add(False).setText, "Off", "Выкл.")
        w.say(self.sounds.add(True).setText, "On", "Вкл.")
        self.sounds.chosen.connect(w.set_sounds)
        if w.sounds.available:
            self.option(
                box, "Sounds", "Звуки", self.sounds, "Clicks and the start", "Клики и запуск"
            )

        box.addSpacing(10)
        self.connect_title = label(box, "section")
        w.say(self.connect_title.setText, "Connect to AI programs", "Подключение к ИИ")
        w.say(
            label(box, "muted", True).setText,
            "The program can then search and read pages with eye itself. It gets no access to "
            "your files, the desk or the keys.",
            "Программа сможет сама искать и читать страницы через eye. Доступа к вашим файлам, "
            "столу и ключам она не получит.",
        )
        self.links = {}
        for name, en, ru in (
            ("claude-code", "For all your projects", "Для всех проектов"),
            ("cursor", "For all your projects", "Для всех проектов"),
            ("vscode", "For one project folder", "Для одной папки с проектом"),
        ):
            self.links[name] = button = QPushButton()
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda checked=False, name=name: w.link_client(name))
            title = CLIENTS[name][0]
            self.option(box, title, title, button, en, ru)
        self.entry = QPushButton()
        self.entry.setCursor(Qt.CursorShape.PointingHandCursor)
        self.entry.clicked.connect(lambda checked=False: w.copy_entry())
        self.option(
            box,
            "Another program",
            "Другая программа",
            self.entry,
            "An entry for its MCP settings",
            "Запись для её настроек MCP",
        )
        w.say(
            label(box, "muted", True).setText,
            "ChatGPT or Claude in a browser needs no connection. Click Copy for AI and paste "
            "the text there.",
            "ChatGPT или Claude в браузере подключать не нужно. Нажмите «В буфер для ИИ» "
            "и вставьте текст туда.",
        )

        box.addSpacing(10)
        w.say(label(box, "section").setText, "Optional readers", "Дополнительное чтение")
        self.ocr = self.status(box, "Scanned PDFs", "Сканы в PDF")
        self.render = self.status(box, "Pages with JavaScript", "Страницы с JavaScript")

        box.addSpacing(10)
        w.say(label(box, "section").setText, "Data", "Данные")
        self.folder = label(box, "muted", True)
        self.folder.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        w.say(
            label(box, "muted", True).setText,
            "Eye keeps accepted snapshots, these settings, the count of saved tokens and copies "
            "of pages in this folder. "
            "The desk, conversations and API keys stay in memory.",
            "В этой папке лежат принятые снимки, эти настройки, счётчик сэкономленных токенов "
            "и копии страниц. "
            "Стол, диалоги и ключи API хранятся в памяти.",
        )
        self.copies = QPushButton()
        self.copies.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copies.clicked.connect(lambda checked=False: (cache.clear(), self.sync()))
        self.option(
            box,
            "Copies of pages",
            "Копии страниц",
            self.copies,
            "Kept for 30 minutes, so that a page opens again at once. Reload reads the live page",
            "Хранятся 30 минут, чтобы страница сразу открывалась снова. Обновление читает сайт",
        )

        box.addSpacing(10)
        w.say(label(box, "section").setText, "Keyboard", "Клавиши")
        for keys, en, ru in SHORTCUTS:
            line = row(box)
            w.say(label(line, "muted").setText, en, ru)
            line.addStretch(1)
            label(line, "count").setText(
                QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)
            )
        box.addSpacing(10)
        backend = "  ·  Rust" if _native.available() else ""
        label(box, "faint").setText(f"eye {__version__}{backend}  ·  cl100k_base")
        box.addStretch(1)

    def show_connect(self):
        """Scroll to the programs once the page has its size."""

        def scroll_down():
            top = self.connect_title.mapTo(self.area.widget(), QPoint(0, 0)).y()
            self.area.verticalScrollBar().setValue(top - 16)

        QTimer.singleShot(0, scroll_down)

    def option(self, box, en, ru, control, hint_en="", hint_ru=""):
        w = self.w
        card = frame("card", box)
        line = row(None, 12, (15, 10, 12, 10))
        card.setLayout(line)
        names = QWidget()
        text = column(names, 1)
        w.say(label(text, "").setText, en, ru)
        if hint_en:
            w.say(label(text, "faint").setText, hint_en, hint_ru)
        line.addWidget(names, 1)
        line.addWidget(control)
        w.say(control.setAccessibleName, en, ru)

    def status(self, box, en, ru):
        line = row(box)
        self.w.say(label(line, "muted").setText, en, ru)
        line.addStretch(1)
        return label(line, "count")

    def sync(self):
        w = self.w
        self.theme.select(w.theme)
        self.lang.select("ru" if w.ru else "en")
        self.mode.select(w.expert)
        self.sounds.select(w.sounds.on)
        self.whole.select(search.agreed())
        self.limit.blockSignals(True)
        self.limit.setValue(w.limit)
        self.limit.blockSignals(False)
        if w.linked is None:
            w.linked = {name for name in CLIENTS if clients.linked(name)}
        idle = "connect" not in w.jobs
        for name, button in self.links.items():
            words = ("Connected", "Подключено") if name in w.linked else ("Connect", "Подключить")
            if name == "vscode" and name not in w.linked:
                words = ("Choose folder", "Выбрать папку")
            button.setText(w.t(*words))
            button.setEnabled(idle)
        self.entry.setText(w.t("Copy", "Копировать"))
        self.entry.setEnabled(idle)
        for name, target in (("ocr", self.ocr), ("render", self.render)):
            target.setText(
                w.t("Available", "Доступно")
                if w.extras[name]
                else w.t(f"Needs the {name} extra", f"Нужно дополнение {name}")
            )
        self.folder.setText(w.t("Folder: ", "Папка: ") + str(w.state_folder()))
        size = cache.size()
        amount = f"{size / 1e6:.1f}"
        self.copies.setEnabled(bool(size))
        self.copies.setText(
            w.t("Delete", "Удалить")
            + (w.t(f"  {amount} MB", f"  {amount.replace('.', ',')} МБ") if size else "")
        )


class Sheet(QFrame):
    def __init__(self, w, width):
        super().__init__()
        self.w = w
        self.setObjectName("sheet")
        self.setFixedWidth(width)

    def footer(self, box, text, action):
        line = row(box)
        line.addStretch(1)
        self.w.button(line, "Cancel", "Отмена", self.w.overlay.dismiss, listed=False)
        return self.w.button(line, *text, action, "primary", listed=False)


class Palette(Sheet):
    """Every action by name, including the terminal's slash commands."""

    def __init__(self, w, query=""):
        super().__init__(w, 600)
        box = column(self, 8, (12, 12, 12, 12))
        self.input = QLineEdit()
        self.input.setPlaceholderText(w.t("Find a command", "Найти команду"))
        self.input.setText(query)
        self.input.textChanged.connect(self.refill)
        self.input.returnPressed.connect(self.run)
        self.input.installEventFilter(self)
        box.addWidget(self.input)
        self.list = QListWidget()
        self.list.setObjectName("commands")
        self.list.setFixedHeight(388)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.itemClicked.connect(lambda _: self.run())
        box.addWidget(self.list)
        self.refill(query)

    def refill(self, text):
        self.list.clear()
        needle = text.strip().casefold()
        rows = []
        for command in self.w.commands():
            title, hint, action, enabled = command
            haystack = (title + " " + hint).casefold()
            if enabled and all(part in haystack for part in needle.split()):
                starts = hint.startswith(needle) or title.casefold().startswith(needle)
                rows.append((not starts, title, hint, action))
        for _, title, hint, action in sorted(rows, key=lambda r: r[0]):
            item = QListWidgetItem()
            item.setSizeHint(QSize(100, 38))
            item.setData(Qt.ItemDataRole.UserRole, action)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, title)
            self.list.addItem(item)
            line = QWidget()
            line.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            place = row(None, 8, (12, 0, 12, 0))
            line.setLayout(place)
            label(place).setText(title)
            place.addStretch(1)
            label(place, "faint").setText(hint)
            self.list.setItemWidget(item, line)
        self.list.setCurrentRow(0)

    def eventFilter(self, obj, event):
        if event.type() == event.Type.KeyPress and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            QApplication.sendEvent(self.list, event)
            return True
        return False

    def run(self):
        item = self.list.currentItem()
        if item:
            action = item.data(Qt.ItemDataRole.UserRole)
            self.w.overlay.dismiss()
            action()


class KeySheet(Sheet):
    def __init__(self, w):
        super().__init__(w, 480)
        agent = w.desk.agent
        box = column(self, 10, (20, 18, 20, 18))
        label(box, "heading").setText(w.t("API key", "Ключ API"))
        label(box, "url", True).setText(f"{agent.name}\n{agent.url}")
        label(box, "muted", True).setText(
            w.t(
                "Eye sends the key only to this address and forgets it on exit.",
                "Eye отправляет ключ только на этот адрес и забывает его при выходе.",
            )
        )
        self.input = QLineEdit()
        self.input.setEchoMode(QLineEdit.EchoMode.Password)
        self.input.setPlaceholderText(agent.key_env)
        self.input.returnPressed.connect(self.accept)
        box.addWidget(self.input)
        self.error = label(box, "muted", True)
        self.error.hide()
        if agent.key_status == "session":
            w.button(
                box, "Forget the current key", "Забыть текущий ключ", w.clear_key, listed=False
            )
        self.footer(box, ("Use for this session", "Использовать до выхода"), self.accept)

    def accept(self):
        value = self.input.text()
        self.input.clear()
        message = self.w.set_key(value)
        if message:
            self.error.setText(message)
            self.error.show()
            self.w.overlay.place()


class ShortenSheet(Sheet):
    """One place for a link or a file, for people who do not know the top bar yet."""

    def __init__(self, w):
        super().__init__(w, 520)
        box = column(self, 10, (20, 18, 20, 18))
        label(box, "heading").setText(w.t("Shorten a page or file", "Сократить страницу или файл"))
        label(box, "muted", True).setText(
            w.t(
                "Paste a link or choose a file. Eye keeps the main part for your AI.",
                "Вставьте ссылку или выберите файл. Eye оставит главное для ИИ.",
            )
        )
        self.link = QLineEdit()
        self.link.setMaxLength(4096)
        self.link.setPlaceholderText("https://")
        self.link.setAccessibleName(w.t("Link", "Ссылка"))
        self.link.textChanged.connect(self.sync)
        self.link.returnPressed.connect(self.accept)
        box.addWidget(self.link)
        # Always there, so that a message does not change the height of the sheet.
        self.problem = label(box, "accent")
        line = row(box)
        self.file = w.button(
            line, "Choose a file", "Выбрать файл", self.choose, icon="file", listed=False
        )
        line.addStretch(1)
        w.button(line, "Cancel", "Отмена", w.overlay.dismiss, listed=False)
        self.open = w.button(line, "Open", "Открыть", self.accept, "primary", listed=False)
        self.sync()

    def sync(self):
        self.problem.setText("")
        self.open.setEnabled(bool(self.link.text().strip()))

    def choose(self):
        self.w.overlay.dismiss()
        self.w.choose()

    def accept(self):
        w, text = self.w, self.link.text().strip()
        if not text:
            return
        # People copy addresses without the beginning. A question belongs in the search.
        if "://" not in text and " " not in text and "." in text:
            text = "https://" + text
        if not text.startswith(("https://", "http://")) or " " in text:
            return self.problem.setText(
                w.t(
                    "This is not a link. Copy the address from your browser",
                    "Это не ссылка. Скопируйте адрес из браузера",
                )
            )
        w.overlay.dismiss()
        w.add([text], files=False)


class WholeWebSheet(Sheet):
    """Everything a person agrees to comes before the button that turns the search on."""

    def __init__(self, w, query=""):
        super().__init__(w, 560)
        self.query = query
        box = column(self, 12, (20, 18, 20, 18))
        label(box, "heading").setText(w.t("Search the whole web", "Искать по всему интернету"))
        texts = [
            *about_keenable(w.ru),
            w.t(
                "The terminal and connected AI programs follow the same choice. You can turn it "
                "off in Settings.",
                "Терминал и подключённые программы с ИИ следуют этому же выбору. Выключить поиск "
                "можно в настройках.",
            ),
        ]
        # One label, because Qt spreads several wrapped ones unevenly.
        part = label(box, "", True)
        part.setText("\n\n".join(texts))
        part.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        line = row(box)
        w.button(line, "Read the terms", "Открыть условия", self.terms, "ghost", listed=False)
        line.addStretch(1)
        # Has the focus, so that a stray Enter does not agree.
        self.cancel = w.button(line, "Not now", "Не сейчас", w.overlay.dismiss, listed=False)
        words = ("Turn on and search", "Включить и искать") if query else ("Turn on", "Включить")
        self.agree = w.button(line, *words, self.accept, "primary", listed=False)

    @staticmethod
    def terms():
        QDesktopServices.openUrl(QUrl(KEENABLE))

    def accept(self):
        self.w.overlay.dismiss()
        self.w.set_whole_web(True, self.query)


class OptionsSheet(Sheet):
    """Read one source again with a page range, recognition or its own scripts."""

    def __init__(self, w, source, title):
        super().__init__(w, 500)
        self.source = source
        web = not source.local and str(source.origin).startswith(("http://", "https://"))
        box = column(self, 10, (20, 18, 20, 18))
        label(box, "heading").setText(w.t("Reading options", "Параметры чтения"))
        label(box, "url", True).setText(title)
        label(box).setText(w.t("PDF pages", "Страницы PDF"))
        self.pages = QLineEdit(source.pages or "")
        self.pages.setPlaceholderText(w.t("For example 2-5. Empty for all", "Например, 2-5"))
        self.pages.returnPressed.connect(self.accept)
        box.addWidget(self.pages)
        label(box).setText(w.t("Recognize a scan", "Распознать скан"))
        self.ocr = Combo()
        for value, en, ru in (
            (None, "Off", "Нет"),
            ("rus", "Russian", "Русский"),
            ("eng", "English", "Английский"),
            ("eng+rus", "English and Russian", "Английский и русский"),
        ):
            self.ocr.addItem(w.t(en, ru), value)
        self.ocr.setCurrentIndex(max(0, self.ocr.findData(source.ocr)))
        self.ocr.chevron = w.colors["muted"]
        self.ocr.setEnabled(w.extras["ocr"] and (source.local or web))
        box.addWidget(self.ocr)
        self.render = QCheckBox(w.t("Run page scripts", "Запустить скрипты страницы"))
        self.render.setChecked(source.render)
        self.render.setEnabled(w.extras["render"] and web)
        box.addWidget(self.render)
        notes = []
        if web and w.extras["render"]:
            notes.append(
                w.t(
                    "Run scripts only on pages you trust.",
                    "Запускайте скрипты только на страницах, которым доверяете.",
                )
            )
        missing = [name for name in ("ocr", "render") if not w.extras[name]]
        if missing:
            notes.append(
                w.t(
                    "Unavailable options need a Python install with the extras: ",
                    "Для недоступных параметров нужна установка через Python с дополнениями: ",
                )
                + ", ".join(missing)
                + "."
            )
        label(box, "muted", True).setText("\n".join(notes))
        self.footer(box, ("Read again", "Прочитать"), self.accept)

    def accept(self):
        ocr = self.ocr.currentData()
        source = Source(
            self.source.origin,
            self.pages.text().strip() or None,
            ocr,
            self.render.isChecked() and not ocr,
        )
        self.w.overlay.dismiss()
        self.w.reread(self.source, source)
