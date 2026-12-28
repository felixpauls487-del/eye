"""Colors, line icons and the style sheet for Eye Desktop. No image files."""

import re
from importlib.resources import files

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPainterPath, QPen, QPixmap

# Dark follows the terminal reader, so both interfaces look like the same product.
DARK = {
    "bg": "#0c131e",
    "rail": "#090e17",
    "surface": "#121b29",
    "raised": "#1a2636",
    "hover": "#1f2e40",
    "line": "#223044",
    "strong": "#35485f",
    "text": "#e8eff9",
    "body": "#d3deed",
    "muted": "#98acc5",
    "faint": "#7389a4",
    "accent": "#65edc7",
    "accent_hover": "#8ef5d8",
    "on_accent": "#06231c",
    "soft": "#15342f",
    "soft_line": "#26594d",
    "sky": "#84baff",
    "lilac": "#c3a8ff",
    "gold": "#f7cc87",
    "gold_soft": "#2f2718",
    "gold_line": "#54452a",
    "plus": "#88f5cf",
    "plus_soft": "#123931",
    "minus": "#ffa4aa",
    "minus_soft": "#412631",
    "code": "#b6e1ff",
    "code_soft": "#18273b",
    "select": "#285c57",
    "shade": "#b3060a12",
}
LIGHT = {
    "bg": "#f3f6f7",
    "rail": "#e9eef0",
    "surface": "#ffffff",
    "raised": "#ffffff",
    "hover": "#e8eff0",
    "line": "#dae2e6",
    "strong": "#b9c8ce",
    "text": "#13222b",
    "body": "#22343f",
    "muted": "#526874",
    "faint": "#657a86",
    "accent": "#00755f",
    "accent_hover": "#006250",
    "on_accent": "#ffffff",
    "soft": "#d9f1e9",
    "soft_line": "#a7d8c8",
    "sky": "#1d5fae",
    "lilac": "#6844bd",
    "gold": "#7d4c0c",
    "gold_soft": "#fff3dc",
    "gold_line": "#ecd3a3",
    "plus": "#066448",
    "plus_soft": "#dcf5ea",
    "minus": "#983440",
    "minus_soft": "#ffe8e9",
    "code": "#1c4668",
    "code_soft": "#edf3f8",
    "select": "#b4ead8",
    "shade": "#66202c36",
}

# Strokes on a 24-point grid. M, L, C and Z follow SVG. "O x y r" adds a circle.
ICONS = {
    "search": "O 10.5 10.5 6.5 M 15.4 15.4 L 20.5 20.5",
    "read": "M 5 6 L 19 6 M 5 10 L 19 10 M 5 14 L 19 14 M 5 18 L 13 18",
    "desk": "M 12 3.5 L 20.5 8 L 12 12.5 L 3.5 8 Z M 3.5 12.2 L 12 16.7 L 20.5 12.2 "
    "M 3.5 16.2 L 12 20.7 L 20.5 16.2",
    "ai": "M 4 6.5 C 4 5.1 5.1 4 6.5 4 L 17.5 4 C 18.9 4 20 5.1 20 6.5 L 20 13.5 "
    "C 20 14.9 18.9 16 17.5 16 L 11.5 16 L 7 20 L 7 16 L 6.5 16 C 5.1 16 4 14.9 4 13.5 Z "
    "M 8.5 8.5 L 15.5 8.5 M 8.5 11.8 L 13 11.8",
    "settings": "M 4 7 L 11.5 7 M 16.5 7 L 20 7 O 14 7 2.5 M 4 17 L 7.5 17 M 12.5 17 L 20 17 "
    "O 10 17 2.5",
    "back": "M 14.5 5.5 L 8 12 L 14.5 18.5",
    "forward": "M 9.5 5.5 L 16 12 L 9.5 18.5",
    "up": "M 5.5 14.5 L 12 8 L 18.5 14.5",
    "down": "M 5.5 9.5 L 12 16 L 18.5 9.5",
    "file": "M 3.5 7 C 3.5 5.9 4.4 5 5.5 5 L 9.5 5 L 11.5 7.5 L 18.5 7.5 C 19.6 7.5 20.5 8.4 "
    "20.5 9.5 L 20.5 17 C 20.5 18.1 19.6 19 18.5 19 L 5.5 19 C 4.4 19 3.5 18.1 3.5 17 Z",
    "link": "M 10 14 C 11.6 15.6 14 15.6 15.5 14 L 18.7 10.8 C 20.4 9.1 20.4 6.7 18.8 5.2 "
    "C 17.3 3.6 14.9 3.6 13.3 5.2 L 11.8 6.7 M 14 10 C 12.4 8.4 10 8.4 8.5 10 L 5.3 13.2 "
    "C 3.6 14.9 3.6 17.3 5.2 18.8 C 6.7 20.4 9.1 20.4 10.7 18.8 L 12.2 17.3",
    "reload": "M 19.5 12 C 19.5 16.1 16.1 19.5 12 19.5 C 7.9 19.5 4.5 16.1 4.5 12 C 4.5 7.9 "
    "7.9 4.5 12 4.5 C 14.4 4.5 16.6 5.6 18 7.4 M 18.6 3.8 L 18.4 7.9 L 14.3 7.7",
    "pin": "M 7 3.8 L 17 3.8 L 17 20.2 L 12 16.4 L 7 20.2 Z",
    "save": "M 12 4 L 12 14.5 M 7.5 10.3 L 12 14.8 L 16.5 10.3 M 4.5 19.5 L 19.5 19.5",
    "copy": "M 9 9 L 19.5 9 L 19.5 19.5 L 9 19.5 Z M 15 9 L 15 4.5 L 4.5 4.5 L 4.5 15 L 9 15",
    "close": "M 6.5 6.5 L 17.5 17.5 M 17.5 6.5 L 6.5 17.5",
    "plus": "M 12 5 L 12 19 M 5 12 L 19 12",
    "check": "M 5 12.8 L 9.8 17.5 L 19 7.5",
    "key": "O 8 15.5 4 M 11 12.7 L 19.5 4.5 M 16 8 L 19 11",
    "send": "M 12 19.5 L 12 5 M 6 11 L 12 5 L 18 11",
    "clock": "O 12 12 8 M 12 7.5 L 12 12 L 15 14",
    "stop": "M 7.5 7.5 L 16.5 7.5 L 16.5 16.5 L 7.5 16.5 Z",
    "spark": "M 12 3.5 C 12.6 8.6 15.4 11.4 20.5 12 C 15.4 12.6 12.6 15.4 12 20.5 "
    "C 11.4 15.4 8.6 12.6 3.5 12 C 8.6 11.4 11.4 8.6 12 3.5 Z",
}


def outline(name):
    path = QPainterPath()
    parts = ICONS[name].split()
    i = 0
    while i < len(parts):
        op = parts[i]
        count = {"M": 2, "L": 2, "C": 6, "O": 3, "Z": 0}[op]
        n = [float(v) for v in parts[i + 1 : i + 1 + count]]
        if op == "M":
            path.moveTo(*n)
        elif op == "L":
            path.lineTo(*n)
        elif op == "C":
            path.cubicTo(*n)
        elif op == "O":
            path.addEllipse(QPointF(n[0], n[1]), n[2], n[2])
        else:
            path.closeSubpath()
        i += count + 1
    return path


def icon(name, color, disabled=None, size=20):
    """Render at three times the logical size, enough for common display scales."""
    result = QIcon()
    path = outline(name)
    for tint, mode in ((color, QIcon.Mode.Normal), (disabled, QIcon.Mode.Disabled)):
        if tint is None:
            continue
        pix = QPixmap(size * 3, size * 3)
        pix.setDevicePixelRatio(3)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.scale(size / 24, size / 24)
        pen = QPen(QColor(tint), 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        painter.end()
        result.addPixmap(pix, mode)
    return result


def mark(size, colors=DARK, *, tile=False):
    """Draw the iris. The window icon needs a tile to stay visible on any taskbar."""
    pix = QPixmap(size * 3, size * 3)
    pix.setDevicePixelRatio(3)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(size / 100, size / 100)
    painter.setPen(Qt.PenStyle.NoPen)
    hole = colors["bg"]
    if tile:
        painter.setBrush(QColor(hole))
        painter.drawRoundedRect(QRectF(0, 0, 100, 100), 24, 24)
    eye = QPainterPath(QPointF(5, 50))
    eye.cubicTo(30, 8, 70, 8, 95, 50)
    eye.cubicTo(70, 92, 30, 92, 5, 50)
    painter.setBrush(QColor(colors["accent"]))
    painter.drawPath(eye)
    painter.setBrush(QColor(hole))
    painter.drawEllipse(QPointF(50, 50), 20, 20)
    painter.setBrush(QColor(colors["accent"]))
    painter.drawEllipse(QPointF(56.5, 43.5), 6.5, 6.5)
    painter.end()
    return pix


def palette(theme):
    """Apply a saved theme and return its colors. Anything else follows the system."""
    hints = QGuiApplication.styleHints()
    scheme = {"dark": Qt.ColorScheme.Dark, "light": Qt.ColorScheme.Light}.get(theme)
    if hasattr(hints, "setColorScheme"):  # Qt 6.8. Title bars and file dialogs match.
        hints.setColorScheme(scheme or Qt.ColorScheme.Unknown)
    return LIGHT if (scheme or hints.colorScheme()) == Qt.ColorScheme.Light else DARK


def stylesheet(colors):
    text = files("eye").joinpath("desktop.qss").read_text(encoding="utf-8")
    return re.sub(r"@(\w+)", lambda match: colors[match[1]], text)
