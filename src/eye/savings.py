"""Tokens saved in total, counted when a text goes to an AI. Only two numbers per text are kept."""

import os
import time

from .cache import state_root

if os.name == "nt":
    import msvcrt
else:
    import fcntl

PLACE = 1 << 30  # Locked instead of the text, so that others can read meanwhile
last = None


def path():
    return state_root() / "saved-tokens.txt"


def lock(file, on):
    if os.name == "nt":
        os.lseek(file.fileno(), PLACE, os.SEEK_SET)
        msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK if on else msvcrt.LK_UNLCK, 1)
    else:
        fcntl.lockf(file, fcntl.LOCK_EX | fcntl.LOCK_NB if on else fcntl.LOCK_UN, 1, PLACE)


def add(before, after):
    """Count a text that an AI gets. Trouble with the file must not break or delay copying."""
    global last
    if (before, after) == last:  # The same text again, such as a second Ctrl+Y
        return
    try:
        line = b"%d %d\n" % (before, after)
        path().parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with path().open("ab", buffering=0) as file:
            # Without the lock, Windows loses lines of programs that write at the same moment.
            end = time.monotonic() + 0.5
            while True:
                try:
                    lock(file, True)
                    break
                except OSError:
                    if time.monotonic() > end:
                        return
                    time.sleep(0.005)
            try:
                file.write(line)
            finally:
                lock(file, False)
        last = before, after
    except (OSError, ValueError, TypeError):
        pass


def total():
    """How many tokens fewer the AI has read on this computer. A longer text counts against it."""
    saved = 0
    try:
        with path().open(encoding="ascii", errors="replace") as file:
            for line in file:
                before, _, after = line.partition(" ")
                if before.isdecimal() and after.strip().isdecimal():
                    saved += int(before) - int(after)
    except OSError:
        pass
    return max(0, saved)
