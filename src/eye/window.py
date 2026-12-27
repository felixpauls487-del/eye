"""Eye Desktop. Only explicit inputs reach readers. Documents never become rich markup."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from importlib.resources import files

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QIcon,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextOption,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSlider,
    QSpinBox,
    QStackedWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__, engine, intake
from .changes import Review, review
from .net import EyeError
from .presentation import excerpt


def mark(size, *, paper=False):
    """Draw the iris and the page motif at the current display scale."""
    factor = 2
    pix = QPixmap(size * factor, size * factor)
    pix.setDevicePixelRatio(factor)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 100, size / 100)
    off = Qt.PenStyle.NoPen
    if paper:
        painter.setPen(off)
        painter.setBrush(QColor("#e6f6ef"))
        painter.drawEllipse(QRectF(5, 5, 90, 90))
        for angle, bg in ((-16, "#9ed8c7"), (10, "#ffffff")):
            painter.save()
            painter.translate(50, 50)
            painter.rotate(angle)
            painter.setBrush(QColor(bg))
            painter.setPen(QPen(QColor("#347d73"), 1.4))
            painter.drawRoundedRect(QRectF(-23, -32, 46, 64), 5, 5)
            painter.setPen(QPen(QColor("#91adad"), 2.4))
            for i, length in enumerate((29, 18, 26)):
                painter.drawLine(QPointF(-15, -21 + 6 * i), QPointF(-15 + length, -21 + 6 * i))
            painter.restore()
        painter.translate(22, 35)
        painter.scale(0.6, 0.6)
    painter.setPen(off)
    painter.setBrush(QColor("#152530"))
    painter.drawRoundedRect(QRectF(0, 0, 100, 100), 24, 24)
    eye = QPainterPath(QPointF(7, 50))
    eye.cubicTo(31, 9, 69, 9, 93, 50)
    eye.cubicTo(69, 91, 31, 91, 7, 50)
    painter.setBrush(QColor("#81e9ca"))
    painter.drawPath(eye)
    painter.setBrush(QColor("#152530"))
    painter.drawEllipse(QPointF(50, 50), 19, 19)
    painter.setBrush(QColor("#dcfff4"))
    painter.drawEllipse(QPointF(56, 44), 6, 6)
    painter.end()
    return pix


def row(parent, gap=8):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    parent.addLayout(layout)
    return layout


def label(parent, text, name="", center=False):
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setObjectName(name)
    if center:
        w.setAlignment(Qt.AlignmentFlag.AlignCenter)
    parent.addWidget(w)
    return w


def button(parent, text, action, name=""):
    w = QPushButton(text)
    w.setObjectName(name)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(lambda checked=False: action())
    parent.addWidget(w)
    return w


def source_values(mime):
    if mime.hasUrls():
        return intake.sources([bytes(url.toEncoded()).decode("ascii") for url in mime.urls()])
    if mime.hasText():
        return intake.sources(mime.text().split(), files=False)
    raise EyeError("Drop files or web links")


def display(editor, report):
    """Write literal text with formats. Preserve signs across multi-line change blocks."""
    bar = editor.verticalScrollBar()
    position = bar.value()
    editor.setUpdatesEnabled(False)
    editor.clear()
    cursor = editor.textCursor()
    cursor.beginEditBlock()

    def paragraph(text, color, size=15, bold=False, margin=8, shade=None):
        block = QTextBlockFormat()
        block.setBottomMargin(margin)
        block.setLineHeight(138, 1)
        if shade:
            block.setBackground(QColor(shade))
            block.setLeftMargin(8)
        fmt = QTextCharFormat()
        fmt.setForeground(QColor(color))
        font = QFont(editor.font())
        font.setPixelSize(size)
        font.setBold(bold)
        fmt.setFont(font)
        if shade:
            fmt.setBackground(QColor(shade))
        if cursor.atStart():
            cursor.setBlockFormat(block)
        else:
            cursor.insertBlock(block)
        cursor.insertText(text, fmt)

    for i, doc in enumerate(report.docs):
        url, body = excerpt(report, i)
        paragraph(f"{i + 1:02}    {doc.source.upper()}", "#007865", 12, True, 5)
        paragraph(doc.title, "#142d39", 22, True, 3)
        paragraph(url, "#617887", 13, False, 16)
        if doc.source == "changes":
            for change in doc.blocks[1:]:
                plus = change.startswith("+ ")
                paragraph(
                    change,
                    "#066448" if plus else "#983440",
                    16,
                    False,
                    10,
                    "#e0f6ec" if plus else "#ffeaeb",
                )
        elif body:
            paragraph(body, "#263b47", 16, False, 9)
    cursor.endEditBlock()
    editor.setUpdatesEnabled(True)
    bar.setValue(position)


class Window(QWidget):
    def __init__(self, lang="en"):
        super().__init__()
        self.ru = lang == "ru"
        if QApplication.platformName() == "windows":
            # The Windows service desktop can default to a legacy bitmap font.
            # Prefer a Unicode UI family for the widget tree and document editor.
            installed = set(QFontDatabase.families())
            for name in ("Segoe UI", "Arial", "Tahoma", "Microsoft Sans Serif"):
                if name in installed:
                    self.setFont(QFont(name))
                    break
        self.setWindowTitle("Eye Desktop")
        self.setWindowIcon(QIcon(mark(96)))
        self.setObjectName("window")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAcceptDrops(True)
        self.resize(1170, 780)
        self.setMinimumSize(940, 650)
        self.setStyleSheet(files("eye").joinpath("desktop.qss").read_text(encoding="utf-8"))
        self.pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="eye-desktop")
        self.items = []
        self.notes = []
        self.view = None
        self.report = None
        self.loading = None
        self.rendering = None
        self.serial = 0
        self.queued = False
        self.example = False
        self.selected = None
        self.timer = QTimer(self)
        self.timer.setInterval(18)
        self.timer.timeout.connect(self.poll)
        self.timer.start()
        self.debounce = QTimer(self)
        self.debounce.setSingleShot(True)
        self.debounce.timeout.connect(self.render)
        self.build()
        self.reset()
        for combo, action in (
            ("Ctrl+O", self.choose),
            ("Ctrl+Shift+C", self.copy_context),
            ("Ctrl+L", self.urls.setFocus),
            ("F5", self.refresh),
        ):
            QShortcut(QKeySequence(combo), self, activated=action)

    def t(self, en, ru):
        return ru if self.ru else en

    def build(self):
        t = self.t
        shell = QHBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        side = QFrame()
        side.setObjectName("sidebar")
        side.setFixedWidth(284)
        shell.addWidget(side)
        left = QVBoxLayout(side)
        left.setContentsMargins(20, 21, 20, 20)
        left.setSpacing(12)
        brand = row(left, 7)
        label(brand, "").setPixmap(mark(36))
        label(brand, "eye", "wordmark")
        brand.addSpacing(4)
        label(brand, "DESKTOP", "eyebrow")
        brand.addStretch()
        left.addSpacing(10)
        label(left, t("ADD LINKS", "ДОБАВИТЬ ССЫЛКИ"), "eyebrow")
        inputs = row(left)
        self.urls = QPlainTextEdit()
        self.urls.setObjectName("urls")
        self.urls.setPlaceholderText(
            t("Paste one or more URLs", "Вставьте одну или несколько ссылок")
        )
        self.urls.setAcceptDrops(False)
        self.urls.setTabChangesFocus(True)
        self.urls.setFixedHeight(66)
        self.urls.installEventFilter(self)
        inputs.addWidget(self.urls, 1)
        self.plus = button(inputs, "+", self.add_links, "plus")
        self.plus.setAccessibleName(t("Read links", "Прочитать ссылки"))
        self.plus.setFixedSize(39, 66)
        self.drop = button(
            left,
            t(
                "↑   Open or drop files\nPDF, HTML, TXT, Markdown",
                "↑   Выбрать или бросить файлы\nPDF, HTML, TXT, Markdown",
            ),
            self.choose,
            "drop",
        )
        left.addSpacing(10)
        counts = row(left)
        label(counts, t("SOURCES", "ИСТОЧНИКИ"), "eyebrow")
        self.count = label(counts, "", "counter")
        counts.addStretch()
        self.remove = button(counts, t("Remove", "Убрать"), self.remove_item, "remove")
        self.all_button = button(left, t("All sources", "Все источники"), self.select_all, "all")
        self.all_button.setCheckable(True)
        self.list = QListWidget()
        self.list.setSpacing(2)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideMiddle)
        self.list.currentRowChanged.connect(self.select)
        left.addWidget(self.list, 1)
        bottom = row(left)
        self.demo_button = button(bottom, t("Example", "Пример"), self.demo)
        self.clear = button(bottom, t("Clear", "Очистить"), self.reset)
        foot = row(left)
        label(foot, "eye  /  " + __version__, "subtle")
        foot.addStretch()
        label(foot, "cl100k_base", "subtle")

        right = QVBoxLayout()
        right.setContentsMargins(27, 24, 27, 20)
        right.setSpacing(14)
        shell.addLayout(right, 1)
        nav = row(right, 5)
        self.context = button(nav, t("Context", "Контекст"), self.show_context, "tab")
        self.diff = button(nav, t("Changes", "Изменения"), self.show_diff, "tab")
        self.diff.setToolTip(
            t("Select one source to compare it", "Для сравнения выберите один источник")
        )
        for tab in (self.context, self.diff):
            tab.setCheckable(True)
        nav.addStretch()
        self.reload = button(nav, "↻  " + t("Reload", "Обновить"), self.refresh)
        self.copy_button = button(
            nav, t("Copy for AI", "В буфер для ИИ"), self.copy_context, "primary"
        )
        self.copy_button.setToolTip("Ctrl+Shift+C")
        tools = row(right)
        self.focus_field = QLineEdit()
        self.focus_field.setAcceptDrops(False)
        self.focus_field.setPlaceholderText(
            t("Focus on a topic or phrase", "Выделить главное по теме или фразе")
        )
        self.focus_field.setClearButtonEnabled(True)
        self.focus_field.setMaxLength(512)
        self.focus_field.textChanged.connect(self.change_focus)
        tools.addWidget(self.focus_field, 1)
        self.accept = button(tools, t("Save snapshot", "Сохранить снимок"), self.save_snapshot)
        self.sheet = QFrame()
        self.sheet.setObjectName("sheet")
        right.addWidget(self.sheet, 1)
        paper = QVBoxLayout(self.sheet)
        paper.setContentsMargins(23, 18, 18, 15)
        paper.setSpacing(9)
        self.stack = QStackedWidget()
        paper.addWidget(self.stack)
        welcome = QWidget()
        intro = QVBoxLayout(welcome)
        intro.setSpacing(12)
        intro.addStretch()
        label(intro, "", center=True).setPixmap(mark(126, paper=True))
        label(intro, t("Build context for AI", "Соберите контекст для ИИ"), "title", True)
        hint = label(
            intro,
            t(
                "Drop up to five files or URLs here.\nAdjust the length and copy the quotes with sources.",
                "Перетащите сюда до пяти файлов или ссылок.\nНастройте объём и скопируйте цитаты с источниками.",
            ),
            "muted",
            True,
        )
        hint.setWordWrap(True)
        intro.addSpacing(6)
        choices = row(intro)
        choices.addStretch()
        self.try_demo = button(choices, t("Try an example", "Открыть пример"), self.demo, "primary")
        self.open_files = button(choices, t("Choose files", "Выбрать файлы"), self.choose)
        choices.addStretch()
        intro.addStretch()
        self.stack.addWidget(welcome)
        self.preview = QTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setAcceptDrops(False)
        self.preview.setAcceptRichText(False)
        self.preview.setUndoRedoEnabled(False)
        self.preview.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.stack.addWidget(self.preview)
        self.warning = label(paper, "", "warning")
        self.warning.setWordWrap(True)
        self.warning.setMaximumHeight(66)
        info = row(paper)
        self.meta = label(info, "", "meta")
        info.setStretch(0, 1)
        self.status = label(info, "", "status")

        budget = row(right)
        label(budget, t("Token budget", "Бюджет токенов"), "budget")
        self.value = QSpinBox()
        self.value.setRange(32, 1000000)
        self.value.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
        self.value.setFixedWidth(90)
        self.value.setValue(2000)
        self.value.setKeyboardTracking(False)
        self.value.valueChanged.connect(self.set_budget)
        budget.addWidget(self.value)
        budget.addStretch()
        self.presets = {}
        for n in (2000, 4000, 8000, 0):
            self.presets[n] = button(
                budget,
                f"{n // 1000}k" if n else t("Full", "Всё"),
                lambda n=n: self.set_budget(n),
                "preset",
            )
            self.presets[n].setCheckable(True)
        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setRange(32, 8000)
        self.slider.setValue(2000)
        self.slider.setSingleStep(32)
        self.slider.setPageStep(256)
        self.slider.valueChanged.connect(self.set_budget)
        self.slider.setAccessibleName(t("Token budget", "Бюджет токенов"))
        right.addWidget(self.slider)
        self.full = False
        self.track_limit = 8000
        self.sync_budget()
        for child in self.findChildren(QWidget):
            child.setAcceptDrops(False)

    def eventFilter(self, obj, event):
        if (
            obj is self.urls
            and event.type() == QEvent.Type.KeyPress
            and event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return)
            and not event.modifiers()
        ):
            self.add_links()
            return True
        return super().eventFilter(obj, event)

    def dragEnterEvent(self, event):
        if self.loading is None and (event.mimeData().hasUrls() or event.mimeData().hasText()):
            event.acceptProposedAction()
            self.glow(True)

    def dragLeaveEvent(self, event):
        self.glow(False)

    def glow(self, on):
        self.sheet.setProperty("drag", on)
        self.sheet.style().unpolish(self.sheet)
        self.sheet.style().polish(self.sheet)
        self.sheet.update()

    def dropEvent(self, event):
        self.glow(False)
        if self.loading is not None:
            return
        try:
            origins = source_values(event.mimeData())
            self.load(origins)
        except EyeError as exc:
            self.warn(str(exc))
        else:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def choose(self):
        if self.loading is not None:
            return
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            self.t("Open files", "Открыть файлы"),
            "",
            "PDF, HTML, TXT, MD (*.pdf *.txt *.md *.html *.htm *.xml *.csv *.rss *.atom)",
        )
        if paths:
            self.add(paths)

    def add_links(self):
        self.add(self.urls.toPlainText().split(), files=False)

    def add(self, values, files=True):
        if self.loading is not None:
            return
        try:
            self.load(intake.sources(values, files=files))
        except EyeError as exc:
            self.warn(str(exc))

    def refresh(self):
        if self.items and not self.example and not self.loading:
            self.load([it.origin for it in self.items], refresh=True)

    def load(self, origins, refresh=False):
        base = [] if self.example or refresh else self.items
        more = [x for x in origins if x not in {it.origin for it in base}]
        if not more:
            raise EyeError(self.t("Already open", "Источник уже открыт"))
        if len(more) + len(base) > intake.MAX_SOURCES:
            raise EyeError(
                self.t("Up to five sources at a time", "Не более пяти источников одновременно")
            )
        self.was_diff = refresh and isinstance(self.view, Review)
        self.previous_origin = (
            self.items[self.selected].origin if refresh and self.selected is not None else None
        )
        self.base = base
        self.reloaded = self.items if refresh else []
        self.loading = self.pool.submit(intake.collect, more)
        self.serial += 1
        self.debounce.stop()
        self.queued = False
        self.warn("")
        self.status.setText(self.t("Reading…", "Читаю…"))
        self.controls()

    def poll(self):
        if self.loading is not None and self.loading.done():
            future, self.loading = self.loading, None
            base, self.base = self.base, []
            reloaded, self.reloaded = self.reloaded, []
            try:
                new, notes = future.result()
            except Exception as exc:
                self.status.clear()
                self.controls()
                message = str(exc) if isinstance(exc, EyeError) else type(exc).__name__
                if self.view and not self.report:
                    self.schedule(0)
                    self.view.warnings.append(message)
                self.warn(message)
            else:
                if reloaded:
                    # A source that failed to reload keeps its place and last loaded text.
                    fresh = {it.origin: it for it in new}
                    stale = [it.doc.title for it in reloaded if it.origin not in fresh]
                    new = [fresh.get(it.origin, it) for it in reloaded]
                    if stale:
                        notes.append(
                            self.t(
                                "Not reloaded, showing earlier text: ",
                                "Не обновлено, показан прежний текст: ",
                            )
                            + ", ".join(stale)
                        )
                self.items = base + new
                self.notes = notes
                self.example = False
                self.urls.clear()
                active = next(
                    (i for i, it in enumerate(self.items) if it.origin == self.previous_origin),
                    None,
                )
                self.rebuild(
                    active, self.was_diff and (active is not None or self.previous_origin is None)
                )
        if self.rendering is not None and self.rendering.done():
            future, self.rendering = self.rendering, None
            if self.sent == self.serial:
                try:
                    report = future.result()
                except Exception as exc:
                    self.report = None
                    self.status.clear()
                    self.preview.clear()
                    self.meta.clear()
                    self.warn(str(exc) if isinstance(exc, EyeError) else type(exc).__name__)
                    self.controls()
                else:
                    self.present(report)
            if self.queued:
                self.render()

    def warn(self, note):
        self.warning.setText(note)
        self.warning.setVisible(bool(note))

    def controls(self):
        idle = self.loading is None
        ready = idle and self.report is not None
        reading = isinstance(self.view, Review)
        single = bool(self.view and len(self.view.docs) == 1)
        for w in (
            self.plus,
            self.drop,
            self.open_files,
            self.try_demo,
            self.urls,
            self.list,
            self.demo_button,
            self.slider,
            self.value,
            *self.presets.values(),
        ):
            w.setEnabled(idle)
        self.reload.setEnabled(idle and bool(self.items) and not self.example)
        self.clear.setEnabled(idle and bool(self.items))
        self.all_button.setEnabled(idle and bool(self.items))
        self.remove.setEnabled(idle and self.selected is not None)
        self.context.setChecked(not reading)
        self.diff.setChecked(reading)
        self.diff.setEnabled(idle and single)
        self.context.setEnabled(idle)
        self.focus_field.setEnabled(idle and bool(self.items))
        self.copy_button.setEnabled(ready)
        self.accept.setVisible(reading and not self.example)
        self.accept.setEnabled(ready and reading and not self.report.stats.get("omitted_changes"))

    def reset(self):
        self.serial += 1
        self.debounce.stop()
        self.queued = False
        self.items = []
        self.base = []
        self.reloaded = []
        self.previous_origin = None
        self.saved_view = None
        self.selected = None
        self.report = self.view = None
        self.example = False
        self.notes = []
        self.list.clear()
        self.urls.clear()
        self.focus_field.clear()
        self.preview.clear()
        self.warn("")
        self.meta.clear()
        self.status.clear()
        self.count.setText("0 / 5")
        self.stack.setCurrentIndex(0)
        self.all_button.setChecked(True)
        self.controls()

    def demo(self):
        doc = engine.demo().docs[0]
        self.example = True
        self.items = [intake.Item(doc.url, doc)]
        self.notes = []
        self.set_budget(128)
        self.rebuild()

    def rebuild(self, index=None, compare=False):
        self.count.setText(f"{len(self.items)} / 5")
        self.list.blockSignals(True)
        self.list.clear()
        for i, item in enumerate(self.items, 1):
            doc = item.doc
            line = QListWidgetItem(f"{i:02}   {doc.title}\n       {doc.source.upper()}")
            line.setSizeHint(QSize(215, 56))
            self.list.addItem(line)
        self.list.blockSignals(False)
        self.stack.setCurrentIndex(1)
        self.select(index if index is not None else (0 if len(self.items) == 1 else -1))
        if compare and self.diff.isEnabled():
            self.show_diff()

    def select_all(self):
        self.select(-1)

    def select(self, index):
        if not self.items or self.loading:
            return
        self.list.blockSignals(True)
        self.list.setCurrentRow(index)
        self.list.blockSignals(False)
        self.selected = index if index >= 0 else None
        self.all_button.setChecked(index < 0)
        chosen = [self.items[index]] if index >= 0 else self.items
        self.view = intake.context(chosen, self.notes, self.focus_field.text().strip())
        self.track_limit = None
        self.preview.clear()
        self.meta.clear()
        self.schedule(0)

    def remove_item(self):
        if self.selected is not None:
            self.items.pop(self.selected)
            if self.items:
                self.rebuild()
            else:
                self.reset()

    def show_context(self):
        self.context.setChecked(True)
        if isinstance(self.view, Review):
            self.view = self.view.original()
            self.schedule(0)

    def show_diff(self):
        if not self.view or not self.diff.isEnabled():
            return
        try:
            self.view = review(self.view)
        except EyeError as exc:
            self.warn(str(exc))
            self.controls()
        else:
            self.schedule(0)

    def save_snapshot(self):
        if not self.accept.isEnabled() or self.example:
            return
        try:
            self.view.accept(self.report)
        except EyeError as exc:
            self.warn(str(exc))
        else:
            self.show_context()
            self.saved_view = self.view

    def sync_budget(self):
        for n, preset in self.presets.items():
            preset.setChecked(n == (0 if self.full else self.value.value()))

    def set_budget(self, n):
        if n:
            n = max(32, n)
        self.full = not n
        self.slider.blockSignals(True)
        self.value.blockSignals(True)
        self.value.setMinimum(0 if self.full else 32)
        self.value.setSpecialValueText(self.t("Full", "Всё") if self.full else "")
        self.value.setValue(n)
        if n:
            self.slider.setMaximum(max(self.slider.maximum(), n))
        self.slider.setValue(n or self.slider.maximum())
        self.value.blockSignals(False)
        self.slider.blockSignals(False)
        self.sync_budget()
        self.schedule(50)

    def change_focus(self, text):
        if self.view:
            self.view = replace(self.view, focus=text.strip())
            self.schedule(160)

    def schedule(self, delay):
        if not self.view or self.loading:
            return
        self.serial += 1
        self.report = None
        self.warn("")
        self.status.setText(self.t("Selecting…", "Отбор…"))
        self.controls()
        if not self.debounce.isActive() or delay != 50:
            self.debounce.start(delay)

    def render(self):
        if self.rendering is not None:
            self.queued = True
            return
        self.queued = False
        if self.view is not None and not self.loading:
            self.sent = self.serial
            self.rendering = self.pool.submit(self.view.preview, self.value.value(), self.full)

    def present(self, report):
        self.report = report
        stats = report.stats
        before, after = stats["before"], stats["after"]
        self.slider.blockSignals(True)
        if self.track_limit is None:
            self.track_limit = max(self.value.value(), intake.slider_limit(before))
        self.track_limit = max(self.value.value(), self.track_limit)
        self.slider.setMaximum(self.track_limit)
        self.slider.setValue(self.slider.maximum() if self.full else self.value.value())
        self.slider.blockSignals(False)
        display(self.preview, report)
        self.status.clear()
        if self.saved_view is self.view:
            self.status.setText(self.t("Snapshot saved", "Снимок сохранён"))
        self.saved_view = None
        change = stats.get("change")
        if change == "baseline":
            info = self.t(
                "First read · save a snapshot to track changes",
                "Первое чтение · сохраните снимок для сравнения",
            )
        elif change == "unchanged":
            info = self.t("No changes", "Без изменений")
        elif change:
            info = f"+{stats['added']}   −{stats['removed']}   ·   {after:,} " + self.t(
                "tokens", "ток."
            )
            if self.example:
                info += self.t("   ·   Sample comparison", "   ·   Пример сравнения")
        else:
            info = f"{before:,}  →  {after:,} " + self.t("tokens", "ток.")
            if after < before:
                info += f"    ·    −{stats['saved_pct']:.1f}%"
        self.meta.setText(info)
        self.warn("" if self.example else "   ·   ".join(self.view.warnings_for(report)))
        self.controls()

    def copy_context(self):
        if self.copy_button.isEnabled() and self.report:
            QApplication.clipboard().setText(self.report.text)
            self.status.setText(self.t("Copied for AI", "Скопировано для ИИ"))

    def closeEvent(self, event):
        self.timer.stop()
        self.debounce.stop()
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
    return app.exec()
