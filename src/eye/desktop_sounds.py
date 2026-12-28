"""A quiet tick when something is clicked. Windows only, off until switched on in the settings."""

import ctypes
import math
import struct
import sys

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QAbstractButton, QAbstractItemView, QApplication, QComboBox

RATE = 44100


def tick():
    """Two short tones that fade within a few milliseconds, as 16-bit mono samples."""
    frames = bytearray()
    for n in range(RATE // 20):
        t = n / RATE
        body = 0.7 * math.sin(math.tau * 1150 * t) * math.exp(-t / 0.007)
        edge = 0.3 * math.sin(math.tau * 3100 * t) * math.exp(-t / 0.002)
        value = 0.25 * min(t / 0.0006, 1) * (body + edge)
        frames += struct.pack("<h", round(32767 * value))
    return bytes(frames)


class Format(ctypes.Structure):
    """WAVEFORMATEX"""

    _pack_ = 1
    _layout_ = "ms"
    _fields_ = [
        ("tag", ctypes.c_uint16),
        ("channels", ctypes.c_uint16),
        ("rate", ctypes.c_uint32),
        ("bytes_per_second", ctypes.c_uint32),
        ("block", ctypes.c_uint16),
        ("bits", ctypes.c_uint16),
        ("extra", ctypes.c_uint16),
    ]


class Header(ctypes.Structure):
    """WAVEHDR"""

    _fields_ = [
        ("data", ctypes.c_char_p),
        ("length", ctypes.c_uint32),
        ("recorded", ctypes.c_uint32),
        ("user", ctypes.c_size_t),
        ("flags", ctypes.c_uint32),
        ("loops", ctypes.c_uint32),
        ("next", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


class Speaker:
    """Keep the sound device open. PlaySound opens it for each sound, which takes 0.2 seconds
    and loses short or frequent ones."""

    def __init__(self):
        self.device = None
        self.header = None

    def open(self):
        self.api = ctypes.WinDLL("winmm")
        for name in ("Reset", "Close"):
            getattr(self.api, "waveOut" + name).argtypes = [ctypes.c_void_p]
        for name in ("PrepareHeader", "UnprepareHeader", "Write"):
            getattr(self.api, "waveOut" + name).argtypes = [
                ctypes.c_void_p,
                ctypes.POINTER(Header),
                ctypes.c_uint,
            ]
        device = ctypes.c_void_p()
        form = Format(1, 1, RATE, RATE * 2, 2, 16, 0)
        default = ctypes.c_uint(-1)
        if self.api.waveOutOpen(ctypes.byref(device), default, ctypes.byref(form), None, None, 0):
            return False  # No sound device. The click itself still works.
        sound = tick()
        self.device, self.header = device, Header(sound, len(sound))
        self.api.waveOutPrepareHeader(device, self.header, ctypes.sizeof(Header))
        return True

    def play(self):
        for _ in range(2):
            if self.device is None and not self.open():
                return
            self.api.waveOutReset(self.device)
            if not self.api.waveOutWrite(self.device, self.header, ctypes.sizeof(Header)):
                return
            self.close()  # The device is gone. Try the current one.

    def close(self):
        if self.device is not None:
            self.api.waveOutReset(self.device)
            self.api.waveOutUnprepareHeader(self.device, self.header, ctypes.sizeof(Header))
            self.api.waveOutClose(self.device)
            self.device = None


class Sounds(QObject):
    available = sys.platform == "win32"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.on = False
        self.speaker = Speaker()

    def turn(self, on):
        on = on and self.available
        if on == self.on:
            return
        self.on = on
        app = QApplication.instance()
        if on:
            self.speaker.open()  # Takes a moment, so not at the first click.
            app.installEventFilter(self)
        else:
            app.removeEventFilter(self)
            self.speaker.close()

    def click(self):
        self.speaker.play()

    def eventFilter(self, obj, event):
        if (
            # The second of two quick clicks arrives as a double click.
            event.type() in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonDblClick)
            and event.button() == Qt.MouseButton.LeftButton
            and self.clickable(obj, event)
        ):
            self.click()
        return False

    @staticmethod
    def clickable(obj, event):
        if isinstance(obj, (QAbstractButton, QComboBox)):
            return obj.isEnabled()
        view = obj.parent()
        return (
            isinstance(view, QAbstractItemView)
            and obj is view.viewport()
            and view.indexAt(event.position().toPoint()).isValid()
        )
