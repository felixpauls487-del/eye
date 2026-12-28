"""Small in-memory reader. Commands are interpreted locally, never by a shell."""

import re
from dataclasses import dataclass, replace
from pathlib import Path

from . import engine, search
from .changes import Review, review, snapshot_path
from .compact import Report
from .engine import View
from .intake import PATH, batch, copy_text, split_drop
from .net import EyeError
from .phrases import KEENABLE, about_keenable, keenable_scope
from .read import Document, read_file
from .search import PROVIDERS
from .terminal import DIM

OPENABLE = (*PROVIDERS, "link", "reddit-index")

HELP = """  Enter search terms, a URL, gh:owner/repo, yt:VIDEO_ID or r:Python.
  docs:react.dev hooks reads the matching pages of a documentation site.
  2  or  1 3       Read numbered results together
  /back            Return to the previous view
  /forward         Restore the next view
  /links [words]   List links from the current article
  /focus [words]   Reselect passages, or clear focus
  /budget 300      Set total tokens (or /budget auto)
  /batch PATH URL  Open up to five files and URLs together
  /copy            Copy cited text for AI
  /changes         Compare this source with its saved snapshot
  /accept          Save the reviewed version as the new snapshot
  /context         Leave comparison without saving
  /full            Toggle full extracted text
  /source wiki     Set the search provider
  /keenable        Search the whole web when DuckDuckGo has no quick answer
  /file PATH       Read local text, HTML or PDF
  /save PATH       Save this excerpt to a new .txt or .md file
  /demo            Try the bundled article
  /quit            End this session
  Providers  """ + "  ".join(PROVIDERS)


@dataclass
class Screen:
    view: View
    report: Report


class Session:
    def __init__(self, source="auto", limit=5, budget=None, full=False):
        self.source = source
        self.limit = limit
        self.budget = budget
        self.full = full
        self.current: Screen | None = None
        self.history: list[View] = []
        self.future: list[View] = []

    def display(self, view, *, push=True):
        report = view.preview(
            self.budget, self.full or view.docs[0].source in {"desk", "agent", "handoff"}
        )
        if push and self.current:
            self.future = []
            self.history = (self.history + [self.current.view])[-5:]
        self.current = Screen(view, report)

    def choose(self, line):
        if not self.current:
            raise EyeError("Run a search before choosing a result")
        docs = self.current.report.docs
        ids = list(dict.fromkeys(int(i) for i in line.split()))
        if len(ids) > 5 or not all(1 <= i <= len(docs) for i in ids):
            raise EyeError(f"Choose up to five numbers from 1 to {len(docs)}")
        selected = [docs[i - 1] for i in ids]
        if any(d.source not in OPENABLE for d in selected):
            raise EyeError("Use /links to browse this page or /back for results")
        self.display(engine.open_results(selected, self.current.view.focus))

    def save(self, name, *, text=None):
        if text is None and not self.current:
            raise EyeError("Nothing to save yet")
        path = Path(name.strip('"'))
        if path.suffix.lower() not in {".txt", ".md"}:
            raise EyeError("Use /save notes.txt or /save notes.md")
        try:
            with path.open("x", encoding="utf-8", newline="\n") as file:
                file.write(self.current.report.text if text is None else text)
        except FileExistsError as exc:
            raise EyeError("File exists. Choose a new name") from exc
        except (OSError, ValueError) as exc:
            raise EyeError(f"Could not save file ({type(exc).__name__})") from exc

    def keenable(self, arg, ru=False):
        """Explain the search service, or remember the answer."""
        if arg not in ("", "on", "off"):
            raise EyeError("Use /keenable on or /keenable off")
        if arg:
            search.agree(arg == "on")
        state = (
            (
                "Сейчас включено. Выключить: /keenable off"
                if ru
                else "It is on. Turn it off: /keenable off"
            )
            if search.agreed()
            else (
                "Сейчас выключено. Включить: /keenable on"
                if ru
                else "It is off. Turn it on: /keenable on"
            )
        )
        # The facts come before the command, and a small budget must not hide them.
        full, self.full = self.full, True
        try:
            page = Document(
                "Keenable", KEENABLE, "text", [*about_keenable(ru), keenable_scope(ru), state]
            )
            self.display(View([page]))
        finally:
            self.full = full

    def command(self, line):
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        if cmd == "/source":
            if arg not in PROVIDERS:
                raise EyeError("Choose a source from " + "  ".join(PROVIDERS))
            self.source = arg
            return False
        if cmd == "/file":
            value = arg.strip('"')
            doc = read_file(value)
            self.display(View([doc], baseline_path=snapshot_path(str(Path(value).resolve()), doc)))
        elif cmd == "/batch":
            self.display(batch(split_drop(arg)))
        elif cmd in ("/changes", "/accept", "/context"):
            if not self.current:
                raise EyeError("Read a page or file first")
            view = self.current.view
            if cmd == "/changes":
                self.display(review(view), push=False)
            elif isinstance(view, Review):
                if cmd == "/accept":
                    view.accept(self.current.report)
                self.display(view.original(), push=False)
            else:
                raise EyeError("Use /changes before /accept or /context")
        elif cmd == "/demo":
            self.display(engine.demo())
        elif cmd == "/keenable":
            self.keenable(arg)
        elif cmd in ("/back", "/forward"):
            back = cmd == "/back"
            source, dest = (self.history, self.future) if back else (self.future, self.history)
            if not source or not self.current:
                raise EyeError("No previous view" if back else "No next view")
            old = self.current.view
            self.display(source[-1], push=False)
            dest.append(old)
            source.pop()
        elif cmd in ("/budget", "/full"):
            old = self.budget, self.full
            if cmd == "/full":
                self.full = not self.full
            else:
                if arg != "auto" and not re.fullmatch(r"[1-9]\d{0,8}", arg):
                    raise EyeError("Use /budget 300 or /budget auto")
                self.budget = None if arg == "auto" else int(arg)
                self.full = False
            if not self.current:
                return False
            try:
                self.display(self.current.view, push=False)
            except EyeError:
                self.budget, self.full = old
                raise
        elif cmd in ("/focus", "/links"):
            if not self.current:
                raise EyeError("Read a page first")
            view = self.current.view
            if cmd == "/links":
                self.display(view.links(self.limit, arg))
            else:
                self.display(replace(view, focus=arg), push=False)
        else:
            raise EyeError("Unknown command. Type /help")
        return True

    def submit(self, line):
        if PATH.match(line) and (
            line.startswith(("file:", '"', "'"))
            or re.match(r"^(?:[A-Za-z]:[\\/]|\.{1,2}/|/[^ ]*/)", line)
        ):
            return self.command("/batch " + line)
        if line.startswith("/"):
            return self.command(line)
        if self.current and re.fullmatch(r"\d{1,2}(?:\s+\d{1,2})*", line):
            self.choose(line)
        else:
            items = (
                line.split()
                if line.startswith(("http://", "https://", *engine.PREFIXES))
                else [line]
            )
            self.display(engine.lookup(items, source=self.source, limit=self.limit))
        return True


def interact(ui, session, initial=None):
    if initial is None:
        ui.welcome()
    else:
        session.display(initial)
        show_screen(ui, session)
    while True:
        try:
            line = ui.prompt(session.source)
            if line in {"/quit", "/exit", ":q"}:
                break
            if not line:
                continue
            if line in {"/help", "?"}:
                print(HELP)
                continue
            if line.partition(" ")[0] == "/save":
                filename = line.partition(" ")[2].strip()
                session.save(filename)
                ui.message(f"Saved {filename}")
                continue
            if line == "/copy":
                if not session.current:
                    raise EyeError("Read a page first")
                copy_text(session.current.report.text, session.current.report.stats)
                ui.message("Copied for AI")
                continue
            with ui.working(
                "Reading"
                if line.startswith(("/", "http", *engine.PREFIXES)) or line[:1].isdigit()
                else "Searching"
            ):
                changed = session.submit(line)
            if changed:
                show_screen(ui, session)
            else:
                ui.message(
                    f"Source {session.source} · budget {session.budget or 'auto'} · {'full' if session.full else 'compact'}"
                )
        except EyeError as exc:
            ui.message(str(exc), error=True)
        except (EOFError, KeyboardInterrupt):
            print()
            break


def show_screen(ui, session):
    screen = session.current
    print()
    ui.show(screen.view, screen.report, stats=True)
    if isinstance(screen.view, Review):
        print(ui.ink("  /accept save snapshot  ·  /context cancel  ·  /full", DIM))
        return
    can_open = screen.report.docs[0].source in OPENABLE
    hint = (
        "1 open" if can_open else "/links" if any(d.links for d in screen.report.docs) else "/full"
    )
    back = "  ·  /back" if session.history else ""
    tips = [hint + back, "/focus", "/budget", "/save", "/help"]
    while len("  ·  ".join(tips)) > ui.width and len(tips) > 2:
        tips.pop(-2)
    print(ui.ink("  ·  ".join(tips), DIM))
