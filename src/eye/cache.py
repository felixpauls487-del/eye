"""Copies of public pages, so that reading a page again is instant and spares the site.

Off until a program turns it on. Comparisons, reloads and the terminal reader always read live pages.
"""

import base64
import hashlib
import json
import os
import time
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

KEEP = 30 * 60  # Seconds
ROOM = 50 * 1024 * 1024
SLACK = 2  # Seconds a new file may look newer than now: clocks and disks round differently
active = False


def state_root():
    """The folder for snapshots, desktop settings and page copies."""
    if base := os.getenv("EYE_STATE_DIR"):
        return Path(base)
    return Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "state") / "eye"


def folder():
    return state_root() / "pages"


def turn(on):
    """Use copies from now on, or stop. EYE_CACHE=0 keeps them off."""
    global active
    active = bool(on) and os.getenv("EYE_CACHE") != "0"


def place(url):
    return folder() / (hashlib.sha256(url.encode()).hexdigest() + ".json")


def recent(path, seconds):
    """Whether a file was written less than this many seconds ago."""
    return -SLACK < time.time() - path.stat().st_mtime < seconds


def load(url):
    """The address, content and type of a recent copy, or None."""
    if not active:
        return None
    path = place(url)
    try:
        if not recent(path, KEEP):
            return None
        row = json.loads(path.read_text(encoding="utf-8"))
        text = base64.b64decode(row["data"]) if "data" in row else row["text"]
        return str(row["url"]), text, str(row["mime"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(url, final, text, mime):
    """Keep one page. A full disk or a read-only folder must not break reading."""
    if not active:
        return
    row = {"url": final, "mime": mime}
    if isinstance(text, bytes):
        row["data"] = base64.b64encode(text).decode()
    else:
        row["text"] = text
    temp = None
    try:
        folder().mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=folder(), delete=False) as file:
            temp = Path(file.name)
            json.dump(row, file)
        temp.replace(place(url))
        trim()
    except OSError:
        if temp:
            with suppress(OSError):
                temp.unlink()


def mark(name):
    """Remember that something happened now, for the next command."""
    if active:
        with suppress(OSError):
            folder().mkdir(mode=0o700, parents=True, exist_ok=True)
            (folder() / name).touch()


def marked(name, seconds):
    if not active:
        return False
    try:
        return recent(folder() / name, seconds)
    except OSError:
        return False


def files():
    """(time, size, path) of every copy, newest first."""
    found = []
    with suppress(OSError):
        for path in folder().iterdir():
            with suppress(OSError):
                info = path.stat()
                found.append((info.st_mtime, info.st_size, path))
    return sorted(found, reverse=True)


def trim():
    """Delete copies that are too old, and the oldest ones when they take too much room."""
    room, now = ROOM, time.time()
    for changed, size, path in files():
        room -= size
        if room < 0 or now - changed >= KEEP:
            with suppress(OSError):
                path.unlink()


def size():
    return sum(size for _, size, _ in files())


def clear():
    for _, _, path in files():
        with suppress(OSError):
            path.unlink()
