"""Small launcher. Import Qt only when the desktop is requested."""

import argparse
import sys

from .net import EyeError


def start(values, lang=None):
    try:
        from .desktop_intro import run
    except ImportError as exc:
        raise EyeError(
            "Desktop needs Qt. Install the eye-web-cli[desktop] extra or download Eye Desktop."
        ) from exc
    return run(values, lang)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="eye-desktop")
    parser.add_argument("sources", nargs="*", help="URLs or local files")
    parser.add_argument("--lang", choices=("en", "ru"))
    parser.add_argument("--mcp", action="store_true", help="serve agent tools, without a window")
    args = parser.parse_args(argv)
    if args.mcp:
        # The Windows ZIP has no eye.exe, so AI clients start the desktop itself.
        from .server import serve

        sys.stdout.reconfigure(encoding="utf-8", newline="\n")
        serve()
        return 0
    try:
        return start(args.sources, args.lang)
    except EyeError as exc:
        if sys.stderr:
            print(str(exc), file=sys.stderr)
        return 1
