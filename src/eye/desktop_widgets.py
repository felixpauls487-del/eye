"""Reusable pieces of Eye Desktop. Document text is always inserted literally."""

import time
from contextlib import suppress

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontDatabase,
    QPainter,
    QPainterPath,
    QPen,
    QSyntaxHighlighter,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from .compact import WORD, words
from .desktop_theme import outline
from .presentation import excerpt

COLUMN = 780
# Paragraph properties. Backgrounds are painted by the reader, with room around the text.
SHADE = QTextFormat.Property.UserProperty + 1
LITERAL = QTextFormat.Property.UserProperty + 2


def row(parent=None, gap=8, margins=(0, 0, 0, 0)):
    layout = QHBoxLayout()
    layout.setSpacing(gap)
    layout.setContentsMargins(*margins)
    if parent is not None:
        parent.addLayout(layout)
    return layout


def column(widget, gap=8, margins=(0, 0, 0, 0)):
    layout = QVBoxLayout(widget)
    layout.setSpacing(gap)
    layout.setContentsMargins(*margins)
    return layout


def frame(name, parent=None, stretch=0):
    box = QFrame()
    box.setObjectName(name)
    if parent is not None:
        parent.addWidget(box, stretch)
    return box


def label(parent, name="", wrap=False):
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(name)
    w.setWordWrap(wrap)
    if parent is not None:
        parent.addWidget(w)
    return w


def restyle(widget, name, value):
    """Qt evaluates property selectors only when a widget is polished again."""
    if widget.property(name) != value:
        widget.setProperty(name, value)
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()


def clear(layout):
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear(item.layout())


class Segment(QFrame):
    """Mutually exclusive buttons. The window decides which one is active."""

    chosen = Signal(object)

    def __init__(self):
        super().__init__()
        self.setObjectName("segment")
        self.box = QHBoxLayout(self)
        self.box.setContentsMargins(3, 3, 3, 3)
        self.box.setSpacing(2)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.buttons = {}

    def add(self, value):
        button = QPushButton()
        button.setObjectName("choice")
        button.setCheckable(True)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        # A click on the active segment must not leave the group without a selection.
        button.clicked.connect(lambda _=False: (self.select(self.value), self.chosen.emit(value)))
        self.box.addWidget(button)
        self.buttons[value] = button
        return button

    value = None

    def select(self, value):
        self.value = value
        for key, button in self.buttons.items():
            button.setChecked(key == value)


class Elided(QPushButton):
    """A button that shortens its text to the space available."""

    def __init__(self, text):
        super().__init__()
        self.full = text
        self.setToolTip("")
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumWidth(48)

    def sizeHint(self):
        width = self.fontMetrics().horizontalAdvance(self.full) + 24
        return QSize(min(230, width), 32)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        # A literal ampersand would otherwise become a keyboard mnemonic.
        text = self.fontMetrics().elidedText(
            self.full, Qt.TextElideMode.ElideRight, self.width() - 22
        )
        self.setText(text.replace("&", "&&"))


class BusyLine(QWidget):
    """A quiet progress line under the search bar."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(2)
        self.color = QColor("white")
        self.phase = 0.0
        self.timer = QTimer(self)
        self.timer.setInterval(24)
        self.timer.timeout.connect(self.advance)

    def run(self, on):
        if on and not self.timer.isActive():
            self.phase = 0.0
            self.timer.start()
        elif not on:
            self.timer.stop()
        self.update()

    def advance(self):
        self.phase = (self.phase + 0.018) % 1.3
        self.update()

    def paintEvent(self, event):
        if self.timer.isActive():
            painter = QPainter(self)
            painter.fillRect(
                QRectF((self.phase - 0.3) * self.width(), 0, self.width() * 0.3, 2), self.color
            )


class Terms(QSyntaxHighlighter):
    """Mark words of the focus phrase, one paragraph at a time."""

    def __init__(self, document):
        super().__init__(document)
        self.terms = frozenset()
        self.style = QTextCharFormat()

    def highlightBlock(self, text):
        if not self.terms or self.currentBlock().blockFormat().property(LITERAL):
            return
        wide = bool(text) and max(text) > "\uffff"
        for match in WORD.finditer(text):
            if match[0].casefold() in self.terms:
                start, size = match.start(), len(match[0])
                if wide:  # Qt counts UTF-16 units.
                    start = len(text[:start].encode("utf-16-le")) // 2
                    size = len(match[0].encode("utf-16-le")) // 2
                self.setFormat(start, size, self.style)


def code_font():
    """Windows still names Courier New as its fixed font. Prefer the ones editors use."""
    installed = set(QFontDatabase.families())
    default = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()
    if default != "Courier New":
        return default
    return next((name for name in ("Cascadia Mono", "Consolas") if name in installed), default)


class Reader(QTextEdit):
    """Literal text in a centered column. Long documents load without blocking input."""

    loaded = Signal()
    MATCHES = 1000

    def __init__(self, *, wide=False):
        super().__init__()
        self.setReadOnly(True)
        self.setAcceptDrops(False)
        self.setAcceptRichText(False)
        self.setUndoRedoEnabled(False)
        self.setWordWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTabChangesFocus(True)
        self.document().setDocumentMargin(4)
        self.wide = wide
        self.colors = {}
        self.queue = None
        self.position = None
        self.needle = ""
        self.hits = []
        self.hit = 0
        self.terms = Terms(self.document())
        self.timer = QTimer(self)
        self.timer.setInterval(0)
        self.timer.timeout.connect(self.step)
        self.mono = code_font()

    def resizeEvent(self, event):
        side = 22 if self.wide else max(26, (self.width() - COLUMN) // 2)
        if self.viewportMargins().left() != side:
            self.setViewportMargins(side, 10, side, 6)
        super().resizeEvent(event)

    def paintEvent(self, event):
        """Draw rounded backgrounds for code and changes under the visible paragraphs."""
        layout = self.document().documentLayout()
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        shift = self.verticalScrollBar().value()
        block = self.cursorForPosition(QPoint(0, 0)).block()
        while block.isValid():
            rect = layout.blockBoundingRect(block)
            if rect.top() - shift > self.viewport().height():
                break
            shade = block.blockFormat().property(SHADE)
            if shade and shade in self.colors:
                box = QRectF(2, rect.top() - shift - 5, self.viewport().width() - 4, rect.height())
                painter.setBrush(QColor(self.colors[shade]))
                painter.drawRoundedRect(box.adjusted(0, 0, 0, 10), 7, 7)
            block = block.next()
        painter.end()
        super().paintEvent(event)

    def wheelEvent(self, event):
        self.position = None
        super().wheelEvent(event)

    def paint(self, colors):
        self.colors = colors
        style = QTextCharFormat()
        style.setForeground(QColor(colors["accent"]))
        style.setFontWeight(QFont.Weight.DemiBold)
        self.terms.style = style

    def show_report(self, report, focus="", keep=False):
        self.load(paragraphs(report), words(focus), keep)

    def show_text(self, text):
        self.load(plain(text), set(), False)

    def load(self, content, terms=frozenset(), keep=False):
        self.position = self.verticalScrollBar().value() if keep else 0
        self.terms.terms = frozenset(terms)
        self.clear()
        self.setExtraSelections([])
        self.hits = []
        self.end = QTextCursor(self.document())
        self.moved = False
        self.queue = iter(content)
        self.step(0.03)

    def reset(self):
        self.timer.stop()
        self.queue = None
        self.needle = ""
        self.hits = []
        self.setExtraSelections([])
        self.clear()

    def step(self, budget=0.012):
        """Insert paragraphs for a few milliseconds, then return to the event loop."""
        if self.queue is None:
            return
        until = time.monotonic() + budget
        done = False
        self.end.beginEditBlock()
        while time.monotonic() < until:
            item = next(self.queue, None)
            if item is None:
                done = True
                break
            self.insert(*item)
        self.end.endEditBlock()
        bar = self.verticalScrollBar()
        if not self.moved:
            # The caret follows the first insertion. Later focus would scroll to it.
            self.setTextCursor(QTextCursor(self.document()))
            self.moved = True
        if self.position is not None:
            bar.setValue(min(self.position, bar.maximum()))
        if done:
            self.queue = None
            self.position = None
            self.timer.stop()
            self.search(self.needle, self.hit, move=False)
            self.loaded.emit()
        elif not self.timer.isActive():
            self.timer.start()

    def insert(self, text, kind):
        c = self.colors
        color, size, weight, margin, shade = {
            "kicker": (c["accent"], 12, 650, 4, None),
            "title": (c["text"], 23, 700, 3, None),
            "url": (c["sky"], 13, 400, 16, None),
            "place": (c["muted"], 12, 400, 2, None),
            "body": (c["body"], 16, 400, 10, None),
            "gap": (c["body"], 16, 400, 14, None),
            "heading": (c["text"], 17, 650, 8, None),
            "label": (c["gold"], 13, 650, 3, None),
            "you": (c["accent"], 13, 650, 3, None),
            "agent": (c["lilac"], 13, 650, 3, None),
            "muted": (c["muted"], 14, 400, 12, None),
            "code": (c["code"], 14, 400, 20, "code_soft"),
            "plus": (c["plus"], 16, 400, 17, "plus_soft"),
            "minus": (c["minus"], 16, 400, 17, "minus_soft"),
        }[kind]
        block = QTextBlockFormat()
        block.setBottomMargin(margin)
        block.setLineHeight(
            145 if kind != "title" else 118,
            QTextBlockFormat.LineHeightTypes.ProportionalHeight.value,
        )
        style = QTextCharFormat()
        style.setForeground(QColor(color))
        font = QFont(self.font())
        if kind == "code":
            font.setFamily(self.mono)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight(weight))
        style.setFont(font)
        if shade:
            block.setProperty(SHADE, shade)
            block.setLeftMargin(12)
            block.setRightMargin(12)
            block.setTopMargin(6)
        if kind in ("kicker", "url", "place"):
            block.setProperty(LITERAL, True)
        self.end.movePosition(QTextCursor.MoveOperation.End)
        if self.end.atStart():
            self.end.setBlockFormat(block)
        else:
            self.end.insertBlock(block)
        self.end.insertText(text, style)

    def search(self, needle, hit=0, move=True):
        """Find literal text. Repeats after the document finishes loading."""
        self.needle = needle
        self.hits = []
        if needle and self.queue is None:
            cursor = QTextCursor(self.document())
            while len(self.hits) < self.MATCHES:
                cursor = self.document().find(needle, cursor, QTextDocument.FindFlag(0))
                if cursor.isNull():
                    break
                self.hits.append(QTextCursor(cursor))
        self.hit = hit % len(self.hits) if self.hits else 0
        self.mark(move)

    def move_hit(self, direction):
        if self.hits:
            self.hit = (self.hit + direction) % len(self.hits)
            self.mark(True)

    def mark(self, move):
        marks = []
        for i, cursor in enumerate(self.hits):
            item = QTextEdit.ExtraSelection()
            item.cursor = cursor
            active = i == self.hit
            item.format.setBackground(QColor(self.colors["gold" if active else "gold_line"]))
            item.format.setForeground(QColor(self.colors["bg" if active else "text"]))
            marks.append(item)
        self.setExtraSelections(marks)
        if self.hits and move:
            bar = self.verticalScrollBar()
            place = self.cursorRect(self.hits[self.hit]).top()
            if not 0 <= place <= self.viewport().height() - 60:
                bar.setValue(bar.value() + place - self.viewport().height() // 3)


def fenced(lines):
    """Group plain lines and show code without its markers."""
    code = None
    body = []
    for line in lines:
        fence = line.strip()[:3]
        if fence in ("~~~", "```") and code in (None, fence):
            if body:
                yield ("\u2028" if code else "\n").join(body), "code" if code else "body"
                body = []
            code = None if code else fence
            if code and (place := line.strip()[3:].strip()):
                yield place, "place"
        elif code:
            # One paragraph with line separators keeps a single background.
            body.append(line)
            if len(body) >= 200:
                yield "\u2028".join(body), "code"
                body = []
        elif line.strip():
            body.append(line)
            if len(body) >= 40:
                yield "\n".join(body), "body"
                body = []
    if body:
        yield ("\u2028" if code else "\n").join(body), "code" if code else "body"


def paragraphs(report):
    """Show the budgeted passages, never text that the copied report leaves out."""
    for i, doc in enumerate(report.docs):
        url, body = excerpt(report, i)
        if i:
            yield "", "gap"
        yield f"{i + 1:02}   {doc.source.upper()}", "kicker"
        yield doc.title, "title"
        yield url, "url"
        if doc.source == "changes":
            for change in doc.blocks[1:]:
                yield change, "plus" if change.startswith("+ ") else "minus"
        elif body:
            yield from fenced(body.split("\n"))


def plain(text):
    yield from fenced(text.split("\n"))


def answer(text):
    """Headings and code only. Links and markup in a reply stay literal."""
    lines = []
    fence = None
    for line in text.split("\n"):
        mark = line.lstrip()[:3]
        if mark in ("~~~", "```") and fence in (None, mark):
            fence = None if fence else mark
        if not fence and line.startswith(("# ", "## ", "### ")):
            yield from fenced(lines)
            lines = []
            yield line.lstrip("#").strip(), "heading"
        elif line.strip() or fence:
            lines.append(line)
    yield from fenced(lines)


class Prose(Reader):
    """A reader as tall as its text, for a list of messages."""

    def __init__(self):
        super().__init__(wide=True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(self.fit)
        self.setFixedHeight(30)

    def fit(self, size):
        margins = self.viewportMargins()
        self.setFixedHeight(int(size.height()) + margins.top() + margins.bottom() + 2)

    def resizeEvent(self, event):
        if self.viewportMargins().left() != 14:
            self.setViewportMargins(14, 8, 14, 4)
        QTextEdit.resizeEvent(self, event)

    def wheelEvent(self, event):
        event.ignore()


DOC = Qt.ItemDataRole.UserRole
MARKED = Qt.ItemDataRole.UserRole + 1


class ResultRow(QStyledItemDelegate):
    """Paint a hit: a check box, the title, its host and up to two lines of text."""

    def __init__(self, view):
        super().__init__(view)
        self.view = view
        self.colors = {}

    def fonts(self):
        base = QFont(self.view.font())
        result = []
        for size, weight in ((15, 650), (12, 500), (14, 400)):
            font = QFont(base)
            font.setPixelSize(size)
            font.setWeight(QFont.Weight(weight))
            result.append(font)
        return result

    def sizeHint(self, option, index):
        doc = index.data(DOC)
        return QSize(200, 102 if any(doc.blocks) else 62)

    def paint(self, painter, option, index):
        c = self.colors
        doc = index.data(DOC)
        marked = index.data(MARKED)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(option.rect).adjusted(1, 3, -1, -3)
        current = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver)
        edge = c["accent"] if current else c["strong"] if hover else c["line"]
        painter.setPen(QPen(QColor(edge), 1))
        painter.setBrush(QColor(c["soft"] if marked else c["surface"]))
        painter.drawRoundedRect(box, 11, 11)
        check = QRectF(box.left() + 15, box.top() + 14, 18, 18)
        painter.setPen(QPen(QColor(c["accent"] if marked else c["strong"]), 1.2))
        painter.setBrush(QColor(c["accent"]) if marked else Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(check, 5, 5)
        if marked:
            painter.save()
            painter.translate(check.left() + 2, check.top() + 2)
            painter.scale(14 / 24, 14 / 24)
            pen = QPen(QColor(c["on_accent"]), 3)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(outline("check"))
            painter.restore()
        title, meta, text = self.fonts()
        left, width = int(box.left()) + 47, int(box.width()) - 64
        top = int(box.top()) + 11
        painter.setFont(title)
        painter.setPen(QColor(c["text"]))
        metrics = painter.fontMetrics()
        painter.drawText(
            QRect(left, top, width, 22),
            Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(doc.title, Qt.TextElideMode.ElideRight, width),
        )
        painter.setFont(meta)
        metrics = painter.fontMetrics()
        origin = doc.url.split("://", 1)[-1]
        source = "" if doc.source == "link" else doc.source.upper()
        painter.setPen(QColor(c["accent"]))
        painter.drawText(QRect(left, top + 22, width, 18), Qt.AlignmentFlag.AlignVCenter, source)
        shift = metrics.horizontalAdvance(source) + 9 if source else 0
        painter.setPen(QColor(c["sky"]))
        painter.drawText(
            QRect(left + shift, top + 22, width - shift, 18),
            Qt.AlignmentFlag.AlignVCenter,
            metrics.elidedText(origin, Qt.TextElideMode.ElideMiddle, width - shift),
        )
        snippet = " ".join(doc.blocks).strip()
        if snippet:
            painter.setPen(QColor(c["muted"]))
            self.lines(painter, snippet, text, QRect(left, top + 43, width, 40))
        painter.restore()

    @staticmethod
    def lines(painter, text, font, rect):
        layout = QTextLayout(text, font)
        layout.beginLayout()
        first = layout.createLine()
        first.setLineWidth(rect.width())
        end = first.textLength()
        layout.endLayout()
        first.draw(painter, QPointF(rect.left(), rect.top()))
        # Qt line lengths are UTF-16 units.
        rest = text.encode("utf-16-le")[end * 2 :].decode("utf-16-le", "ignore").strip()
        if rest:
            painter.setFont(font)
            painter.drawText(
                QRect(rect.left(), rect.top() + 20, rect.width(), 20),
                Qt.AlignmentFlag.AlignVCenter,
                painter.fontMetrics().elidedText(rest, Qt.TextElideMode.ElideRight, rect.width()),
            )


class Results(QListWidget):
    """Search hits or page links. Space marks up to five, Enter opens them."""

    opened = Signal()
    changed = Signal()
    refused = Signal()
    LIMIT = 5

    def __init__(self):
        super().__init__()
        self.row = ResultRow(self)
        self.setItemDelegate(self.row)
        self.setMouseTracking(True)
        self.setSpacing(1)
        self.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.itemDoubleClicked.connect(lambda item: self.opened.emit())
        self.currentRowChanged.connect(lambda _: self.changed.emit())

    def fill(self, docs):
        self.clear()
        for doc in docs:
            item = QListWidgetItem()
            item.setData(DOC, doc)
            item.setData(MARKED, False)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, doc.title + " " + doc.url)
            self.addItem(item)
        if docs:
            self.setCurrentRow(0)

    def narrow(self, text):
        text = text.strip().casefold()
        first = None
        for i in range(self.count()):
            item = self.item(i)
            doc = item.data(DOC)
            hidden = text not in (doc.title + " " + doc.url + " ".join(doc.blocks)).casefold()
            item.setHidden(hidden)
            if hidden:
                item.setData(MARKED, False)
            elif first is None:
                first = i
        if self.currentItem() is None or self.currentItem().isHidden():
            self.setCurrentRow(-1 if first is None else first)
        self.changed.emit()

    def marked(self):
        items = [self.item(i) for i in range(self.count())]
        return [item.data(DOC) for item in items if item.data(MARKED)]

    def chosen(self):
        current = self.currentItem()
        return self.marked() or ([current.data(DOC)] if current and not current.isHidden() else [])

    def toggle(self, item):
        if item is None:
            return
        if not item.data(MARKED) and len(self.marked()) >= self.LIMIT:
            self.refused.emit()
            return
        item.setData(MARKED, not item.data(MARKED))
        self.changed.emit()

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        item = self.itemAt(event.position().toPoint())
        if item and event.button() == Qt.MouseButton.LeftButton:
            if event.position().x() - self.visualItemRect(item).left() < 44:
                self.toggle(item)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space:
            self.toggle(self.currentItem())
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.opened.emit()
        else:
            super().keyPressEvent(event)


class Overlay(QWidget):
    """A centered sheet inside the window. Esc or a click outside closes it."""

    closed = Signal()

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("shade")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.sheet = None
        self.back = None
        self.hide()
        parent.installEventFilter(self)

    def show_sheet(self, sheet, focus=None):
        self.dismiss()
        self.back = self.window().focusWidget()
        self.sheet = sheet
        sheet.setParent(self)
        if focus:
            sheet.setFocusProxy(focus)
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        sheet.show()
        self.place()
        (focus or sheet).setFocus()

    def place(self):
        if self.sheet:
            self.sheet.adjustSize()
            x = (self.width() - self.sheet.width()) // 2
            self.sheet.move(x, max(16, min(110, (self.height() - self.sheet.height()) // 2)))

    def dismiss(self):
        if self.sheet is None:
            return False
        sheet, self.sheet = self.sheet, None
        self.hide()
        sheet.hide()
        sheet.deleteLater()
        # A list can be rebuilt while the sheet is open.
        with suppress(RuntimeError):
            if self.back:
                self.back.setFocus()
        self.closed.emit()
        return True

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self.setGeometry(self.parentWidget().rect())
            self.place()
        return False

    def mousePressEvent(self, event):
        if self.sheet and not self.sheet.geometry().contains(event.position().toPoint()):
            self.dismiss()


class Toast(QFrame):
    """A short confirmation in the corner, away from text fields and buttons."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setObjectName("toast")
        box = row(None, 8, (14, 8, 14, 8))
        self.setLayout(box)
        self.text = label(box)
        self.button = QPushButton()
        self.button.clicked.connect(self.act)
        box.addWidget(self.button)
        self.action = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def say(self, text, name="", action=None):
        self.text.setText(text)
        self.button.setText(name)
        self.button.setVisible(bool(action))
        self.action = action
        self.adjustSize()
        self.place()
        self.show()
        self.raise_()
        # A sentence takes longer to read than a word.
        self.timer.start(6000 if action or len(text) > 32 else 2600)

    def place(self):
        parent = self.parentWidget()
        self.move(parent.width() - self.width() - 20, 76)

    def act(self):
        action, self.action = self.action, None
        self.hide()
        if action:
            action()


class ArrowBox:
    """Mixin: draw a small chevron on combo boxes without shipping an image."""

    chevron = "#888888"

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor(self.chevron), 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        x, y = self.width() - 15, self.height() / 2 - 2
        path = QPainterPath(QPointF(x - 4, y))
        path.lineTo(x, y + 4)
        path.lineTo(x + 4, y)
        painter.drawPath(path)
