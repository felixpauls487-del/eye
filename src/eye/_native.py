"""Optional, versioned Rust routines. Only load the library packaged next to this file."""

import os
import sys
from itertools import chain, compress
from pathlib import Path


def _load():
    suffix = {"win32": ".dll", "darwin": ".dylib"}.get(sys.platform, ".so")
    path = Path(__file__).resolve().with_name("_eye" + suffix)
    if os.getenv("EYE_PURE_PYTHON") == "1" or not path.is_file():
        return None
    try:
        import ctypes as c

        lib = c.CDLL(str(path))
        buffers = [c.c_char_p, c.c_size_t, c.POINTER(c.c_char), c.c_size_t]
        lib.eye_segments_v1.argtypes = buffers
        lib.eye_changes_v1.argtypes = [*buffers, c.c_size_t]
        lib.eye_segments_v1.restype = lib.eye_changes_v1.restype = c.c_ssize_t
        return lib
    except (ImportError, OSError, AttributeError):
        return None


_lib = _load()


def available():
    return _lib is not None


def segments(block):
    if _lib is None:
        return None
    from ctypes import create_string_buffer

    try:
        data = block.encode("utf-8")
    except UnicodeEncodeError:
        return None
    # A sentence separator replaces whitespace. A hard wrap adds at most one
    # separator per 240 characters. Rust never returns a pointer to its own memory.
    out = create_string_buffer(len(data) + len(block) // 240 + 1)
    size = _lib.eye_segments_v1(data, len(data), out, len(out))
    if size < 0:
        return None
    return out[:size].decode("utf-8").split("\0")


def changes(current, previous):
    if _lib is None:
        return None
    from ctypes import create_string_buffer

    try:
        data = "\0".join(chain(current, previous)).encode("utf-8")
    except UnicodeEncodeError:
        return None
    # Rust rejects unexpected separators, including an embedded NUL in any row.
    n = len(current)
    mask = create_string_buffer(n + len(previous))
    if _lib.eye_changes_v1(data, len(data), mask, len(mask), n) != len(mask):
        return None
    return list(compress(current, mask[:n])), list(compress(previous, mask[n:]))
