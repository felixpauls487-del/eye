"""The start of Eye Desktop: a sleeping eye with the progress, which wakes up and colors the window.

Reading the modules and building the window takes up to a few seconds. This module imports only Qt
and small parts of eye, so that something is on screen at once.
"""

import importlib
import json
import os
import sys
import time
from math import hypot
from threading import Thread

from PySide6.QtCore import QEventLoop, QPointF, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    qGray,
    qRgb,
)
from PySide6.QtWidgets import QApplication, QWidget

from .cache import state_root
from .desktop_theme import mark, palette

SIZE = 132  # Points across the sleeping eye
SHORTEST = 0.7  # Seconds from 0 to 100, so that the number stays readable on a fast computer
# When each part of the wake-up starts and ends, in seconds.
OPEN, COLOR, FADE = (0, 0.42), (0.1, 0.42), (0, 0.2)
GLIDE, MENU, WAVE = (0.38, 0.74), (0.62, 0.86), (0.8, 1.26)
# Loaded one after another. Each one brings the libraries that it needs.
PARTS = ("net", "html", "read", "search", "compact", "engine", "changes", "intake")
PARTS += ("desktop_widgets", "desktop_pages", "desktop_ai", "window")


def moving():
    """Windows has a switch for people who do not want animations."""
    if sys.platform != "win32":
        return True
    import ctypes

    on = ctypes.c_int(1)
    ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(on), 0)
    return bool(on.value)


def saved():
    try:
        data = json.loads((state_root() / "desktop.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, RecursionError):
        return {}


def part(now, span):
    """How far a movement is, from 0 to 1, slow at both ends."""
    x = min(1, max(0, (now - span[0]) / (span[1] - span[0])))
    return x * x * (3 - 2 * x)


def blend(first, second, share):
    a, b = QColor(first), QColor(second)
    pairs = zip(a.getRgb(), b.getRgb(), strict=True)
    return QColor(*(round(x + (y - x) * share) for x, y in pairs))


def asleep(picture, colors):
    """The same picture without the accent: only shades between the background and the text."""
    image = picture.toImage().convertToFormat(QImage.Format.Format_Grayscale8)
    image.reinterpretAsFormat(QImage.Format.Format_Indexed8)
    dark, light = (qGray(QColor(colors[name]).rgb()) for name in ("bg", "text"))
    first, last = QColor(colors["bg"]).getRgb()[:3], QColor(colors["text"]).getRgb()[:3]
    table = []
    for gray in range(256):
        share = (gray - dark) / (light - dark)
        pairs = zip(first, last, strict=True)
        table.append(qRgb(*(min(255, max(0, round(a + (b - a) * share))) for a, b in pairs)))
    image.setColorTable(table)
    return QPixmap.fromImage(image)


def draw_eye(painter, center, size, colors, opened, colored):
    """The mark of eye with its lids. Closed, both lids meet in one line with lashes."""
    ink = blend(colors["faint"], colors["accent"], colored)
    painter.save()
    painter.translate(center)
    painter.scale(size / 100, size / 100)
    painter.translate(-50, -50)
    shut = 78  # Where the lids meet
    upper, lower = shut + (8 - shut) * opened, shut + (92 - shut) * opened
    eye = QPainterPath(QPointF(5, 50))
    eye.cubicTo(30, upper, 70, upper, 95, 50)
    eye.cubicTo(70, lower, 30, lower, 5, 50)
    closed = 1 - opened
    if closed > 0:
        pen = QPen(ink, 6 * closed, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
    else:
        painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ink)
    painter.drawPath(eye)
    lashes = max(0, 1 - opened * 3)
    if lashes:
        painter.setPen(QPen(ink, 5 * lashes, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        for x, y, dx, dy in ((22, 65, -6, 10), (50, 71, 0, 12), (78, 65, 6, 10)):
            painter.drawLine(QPointF(x, y), QPointF(x + dx * lashes, y + dy * lashes))
    if opened > 0:
        painter.setClipPath(eye)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(colors["bg"]))
        painter.drawEllipse(QPointF(50, 50), 20, 20)
        painter.setBrush(ink)
        painter.drawEllipse(QPointF(56.5, 43.5), 6.5, 6.5)
    painter.restore()


def middle(rect):
    return QPointF(rect.center()) - QPointF(0, 30)


def draw_sleep(painter, rect, colors, share, visible=1.0):
    """The number and the line below the eye."""
    center = middle(rect)
    painter.save()
    painter.setOpacity(painter.opacity() * visible)
    font = QFont(painter.font())
    font.setPixelSize(24)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.setPen(QColor(colors["muted"]))
    text = QRectF(center.x() - 100, center.y() + 62, 200, 34)
    painter.drawText(text, Qt.AlignmentFlag.AlignCenter, f"{int(share * 100)}%")
    painter.setPen(Qt.PenStyle.NoPen)
    line = QRectF(center.x() - 80, center.y() + 108, 160, 4)
    painter.setBrush(QColor(colors["line"]))
    painter.drawRoundedRect(line, 2, 2)
    if share > 0:
        line.setWidth(max(4, 160 * share))
        painter.setBrush(QColor(colors["faint"]))
        painter.drawRoundedRect(line, 2, 2)
    painter.restore()


class Sleep(QWidget):
    """The window while eye loads. The number follows finished work and never runs ahead of it."""

    def __init__(self, colors, shortest=SHORTEST):
        super().__init__()
        self.colors = colors
        self.shortest = shortest
        self.done = self.shown = 0.0
        self.closed = False
        # Not the title of the main window, which the check of the packaged app waits for.
        self.setWindowTitle("Eye")
        self.setWindowIcon(QIcon(mark(96, tile=True)))
        self.setMinimumSize(920, 620)
        self.resize(1180, 780)
        self.last = time.monotonic()
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.timer.start(16)

    def tick(self):
        now = time.monotonic()
        # A pause of the event loop must not turn into a jump.
        passed, self.last = min(0.1, now - self.last), now
        step = passed / self.shortest if self.shortest else 1
        self.shown = min(self.done, self.shown + step)
        self.update()

    def advance(self, share):
        """Building the window keeps the event loop busy, so paint right away."""
        self.done = max(self.done, share)
        self.tick()
        self.repaint()

    def wait(self, ready):
        while not ready() and not self.closed:
            QApplication.processEvents(QEventLoop.ProcessEventsFlag.WaitForMoreEvents)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(self.rect(), QColor(self.colors["bg"]))
        draw_eye(painter, middle(self.rect()), SIZE, self.colors, 0, 0)
        draw_sleep(painter, self.rect(), self.colors, self.shown)

    def closeEvent(self, event):
        self.closed = True
        self.timer.stop()
        super().closeEvent(event)


class Wake(QWidget):
    """Covers the finished window: the eye opens, takes its place, and color spreads from it."""

    def __init__(self, window, logo):
        # Taken before this widget covers the window.
        picture = window.grab()
        super().__init__(window)
        self.colors, self.sounds = window.colors, window.sounds
        self.picture = picture
        self.gray = asleep(picture, self.colors)
        self.logo = QRect(logo.mapTo(window, logo.rect().topLeft()), logo.size())
        self.logo.setWidth(76)
        # The moving eye arrives here, so the gray picture keeps the place free.
        painter = QPainter(self.gray)
        painter.fillRect(self.logo, QColor(self.colors["bg"]))
        painter.end()
        self.setGeometry(window.rect())
        self.now = 0.0
        self.started = None
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.tick)
        self.show()
        self.raise_()
        self.timer.start(16)

    def tick(self):
        now = time.monotonic()
        if self.started is None:
            self.started = now
            self.sounds.wake()
        self.now = now - self.started
        if self.now >= WAVE[1] or self.size() != self.parentWidget().size():
            return self.finish()
        self.update()

    def finish(self):
        self.timer.stop()
        self.hide()
        self.deleteLater()

    def mousePressEvent(self, event):
        self.sounds.hush()
        self.finish()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        now, colors, rect = self.now, self.colors, self.rect()
        painter.fillRect(rect, QColor(colors["bg"]))
        glide, menu, wave = (part(now, span) for span in (GLIDE, MENU, WAVE))
        if menu:
            painter.setOpacity(menu)
            painter.drawPixmap(0, 0, self.gray)
            painter.setOpacity(1)
        start, end = middle(rect), QRectF(self.logo).center()
        center = start + (end - start) * glide
        if wave:
            corners = (rect.topLeft(), rect.topRight(), rect.bottomLeft(), rect.bottomRight())
            far = max(hypot(c.x() - end.x(), c.y() - end.y()) for c in corners)
            radius = 40 + far * wave
            circle = QPainterPath()
            circle.addEllipse(end, radius, radius)
            painter.save()
            painter.setClipPath(circle)
            painter.drawPixmap(0, 0, self.picture)
            painter.restore()
            ring = QColor(colors["accent"])
            ring.setAlphaF(0.55 * (1 - wave))
            painter.setPen(QPen(ring, 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(end, radius, radius)
        else:
            size = SIZE + (76 - SIZE) * glide
            draw_eye(painter, center, size, colors, part(now, OPEN), part(now, COLOR))
        if (fade := part(now, FADE)) < 1:
            draw_sleep(painter, rect, colors, 1, 1 - fade)


def load(sleep, sound=False):
    """Read the modules in a thread, so that the number can move meanwhile."""
    trouble = []

    def work():
        try:
            for i, name in enumerate(PARTS, 1):
                importlib.import_module("." + name, __package__)
                sleep.done = 0.6 * i / len(PARTS)
            if sound:
                # Kept for the moment when the eye opens.
                importlib.import_module(".desktop_sounds", __package__).chime()
        except BaseException as exc:
            trouble.append(exc)

    thread = Thread(target=work, daemon=True)
    thread.start()
    sleep.wait(lambda: not thread.is_alive())
    if trouble:
        raise trouble[0]


def run(values, lang):
    app = QApplication.instance() or QApplication(["eye-desktop"])
    app.setApplicationName("Eye Desktop")
    app.setStyle("Fusion")
    animate, settings = moving(), saved()
    sleep = Sleep(palette(settings.get("theme")), SHORTEST if animate else 0)
    sleep.show()
    load(sleep, animate and sys.platform == "win32" and settings.get("sounds") is True)
    if sleep.closed:
        return 0
    from .window import Window

    window = Window(lang, lambda share: sleep.advance(0.6 + 0.4 * share))
    sleep.done = 1.0
    sleep.wait(lambda: sleep.shown >= 1)
    if sleep.closed:
        window.close()
        return 0
    window.setGeometry(sleep.geometry())
    window.setWindowState(sleep.windowState())
    if animate:
        # Kept by its parent until it ends.
        Wake(window, window.pages["search"].logos[int(window.expert)])
    window.show()
    window.activateWindow()
    sleep.close()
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
