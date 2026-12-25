"""Terminal-only presentation. Plain pipes and JSON never contain decorations."""

import json
import os
import shutil
import sys
from contextlib import contextmanager

from . import __version__
from .compact import WORD, header, words
from .read import clean

MINT = "1;92"
BLUE = "96"
DIM = "90"
BOLD = "1"
AMBER = "93"


class Terminal:
    def __init__(self, plain=False):
        self.pretty = sys.stdout.isatty() and not plain
        self.color = self.pretty and "NO_COLOR" not in os.environ and os.getenv("TERM") != "dumb"
        if self.color and sys.platform == "win32":
            from colorama import just_fix_windows_console

            just_fix_windows_console()

    def ink(self, text, style):
        return f"\033[{style}m{text}\033[0m" if self.color else text

    @property
    def width(self):
        return min(82, shutil.get_terminal_size().columns)

    @contextmanager
    def working(self, message):
        visible = self.color and sys.stderr.isatty()
        if visible:
            print(self.ink(f"  ◌  {message}…", BLUE), end="", flush=True, file=sys.stderr)
        try:
            yield
        finally:
            if visible:
                print("\r\033[2K", end="", flush=True, file=sys.stderr)

    def welcome(self):
        print()
        print(self.ink("  ◉  eye", MINT) + self.ink(f"  /  {__version__}", DIM))
        print("  Search the web or paste a URL.")
        print()
        for action, detail in [
            ("sqlite fts5", "search"),
            ("gh:rtk-ai/rtk", "read a README"),
            ("/demo", "try a short article"),
        ]:
            print("  " + self.ink(f"{action:<19}", BLUE) + detail)
        print(self.ink("  /help  ·  /quit", DIM))

    def agents(self, profiles, *, ru=False):
        print(
            self.ink("Профили API" if ru else "API profiles", BOLD)
            + self.ink("   локальная проверка" if ru else "   local settings only", DIM)
        )
        for a in profiles:
            state = (
                self.ink("● готов" if ru else "● ready", MINT)
                if a.ready
                else self.ink("○ настроить" if ru else "○ setup", AMBER)
            )
            print(f"\n{state}  {self.ink(a.name, BOLD)}  ·  {a.protocol}")
            print(("  Модель  " if ru else "  Model   ") + (clean(a.model) or "--model ID"))
            status = (
                {"environment": "задан", "missing": "нет ключа", "invalid": "проверь формат"}.get(
                    a.key_status, a.key_status
                )
                if ru
                else a.key_status
            )
            key = f"{a.key_env} ({status})" if a.key_env else ("не нужен" if ru else "not required")
            print(("  Ключ    " if ru else "  Key     ") + key)
            print("  URL     " + a.url)
        print(
            self.ink(
                "\neye --chat  ·  F6 профиль  ·  /model ID  ·  F5 ключ на сеанс"
                if ru
                else "\neye --chat  ·  F6 profile  ·  /model ID  ·  F5 session key",
                DIM,
            )
        )

    def prompt(self, source):
        label = "eye" if source == "auto" else f"eye/{source}"
        return input("\n" + self.ink(f"  {label} › ", MINT)).strip()

    def message(self, text, *, error=False):
        style = AMBER if error else DIM
        prefix = "eye: "
        if self.pretty and sys.stderr.isatty():
            prefix = self.ink("  ! " if error else "  · ", style)
        print(prefix + clean(text), file=sys.stderr)

    def styled_text(self, report, focus):
        # Style words only within body lines. Search input never becomes a regex.
        terms = words(focus)
        headings = {}
        for i, doc in enumerate(report.docs, 1):
            title, url = header(doc, i).split("\n", 1)
            headings[title] = (
                self.ink(f"[{i}]", MINT)
                + " "
                + self.ink(doc.title, BOLD)
                + self.ink(" · " + doc.source, BLUE)
            )
            headings[url] = self.ink(url, DIM)

        def highlight(match):
            token = match[0]
            return self.ink(token, BLUE) if token.casefold() in terms else token

        def style(line):
            if report.stats.get("change") == "changed" and line.startswith(("+ ", "− ")):
                return self.ink(line, MINT if line[0] == "+" else AMBER)
            if line in headings:
                return headings[line]
            return WORD.sub(highlight, line) if terms else line

        return "\n".join(style(line) for line in report.text.split("\n"))

    def stats(self, data):
        before, after = data["before"], data["after"]
        saved = data["saved_pct"]
        if saved < 0:
            print(
                f"eye · {before:,} → {after:,} tokens · {abs(saved):.1f}% larger than current source",
                file=sys.stderr,
            )
            return
        if self.pretty and sys.stderr.isatty():
            size = min(18, max(0, self.width - 48))
            if before == after:
                print(self.ink(f"{after:,} tokens · uncut", DIM), file=sys.stderr)
                return
            kept = min(size, max(1, round(size * after / before)))
            bar = self.ink("━" * kept, MINT) + self.ink("─" * (size - kept), DIM)
            line = f"{bar}  {before:,} → {after:,} tokens  " + self.ink(f"{saved:.1f}% saved", MINT)
        else:
            line = f"eye · {before:,} → {after:,} tokens · {saved:.1f}% saved · cl100k_base"
        print(line, file=sys.stderr)

    def show(self, view, report, *, as_json=False, stats=False):
        notes = view.warnings_for(report)
        if as_json:
            sources = [
                {"id": i, "title": d.title, "url": d.url, "source": d.source}
                for i, d in enumerate(report.docs, 1)
            ]
            print(
                json.dumps(
                    dict(text=report.text, sources=sources, stats=report.stats, warnings=notes),
                    ensure_ascii=False,
                )
            )
            sys.stdout.flush()
        else:
            sys.stdout.write(self.styled_text(report, view.focus) if self.color else report.text)
            sys.stdout.flush()
            for note in notes:
                self.message(note)
        if stats:
            self.stats(report.stats)
