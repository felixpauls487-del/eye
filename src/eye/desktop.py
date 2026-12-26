"""Small launcher. Import Qt only when the desktop is requested."""

import argparse
import sys

from .menu import language
from .net import EyeError


def start(values, lang=None):
    try:
        from .window import run
    except ImportError as exc:
        raise EyeError(
            "Desktop needs Qt. Install the eye-web-cli[desktop] extra or download Eye Desktop."
        ) from exc
    return run(values, lang or language())


def main():
    parser = argparse.ArgumentParser(prog="eye-desktop")
    parser.add_argument("sources", nargs="*", help="URLs or local files")
    parser.add_argument("--lang", choices=("en", "ru"))
    args = parser.parse_args()
    try:
        return start(args.sources, args.lang)
    except EyeError as exc:
        if sys.stderr:
            print(str(exc), file=sys.stderr)
        return 1
