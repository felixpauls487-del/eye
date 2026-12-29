"""Argument parsing and routing. Both interfaces share the same reader."""

import argparse
import json
import os
import sys
from pathlib import Path

from . import __version__, _native, cache, clients, engine, search
from .engine import View
from .menu import language
from .net import EyeError
from .pdf import page_range
from .phrases import about_keenable, keenable_scope
from .read import clean, read_file, read_input
from .search import PROVIDERS
from .terminal import Terminal


def parser():
    p = argparse.ArgumentParser(
        prog="eye",
        allow_abbrev=False,
        usage="eye [QUERY | URL ... | gh:OWNER/REPO | -] [options]",
        description="Search, collect notes and work with AI agents in one terminal.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Try it
  eye                                    full-screen reader (F1 for commands)
  eye --plain                            line-by-line reader
  eye -i "sqlite fts5"                   search, then pick a number
  eye "python asyncio" --open 2 -b 600   read two pages
  eye gh:rtk-ai/rtk -f install --stats   focus a README
  eye --file report.pdf --pages 2-5      read selected pages
  eye yt:rfscVS0vtbw                     read captions or video details
  eye r:Python                           browse a public subreddit
  eye --setup cursor                     connect eye to Cursor, Claude Code or VS Code
  eye pypi:httpx npm:zod crate:serde     check package versions
  eye docs:react.dev useEffect cleanup   find a page of a documentation site
  eye https://example.org --changes      compare with your last read
  eye --agents                           list API profiles
  eye --chat                             open the agent conversation
  eye --desktop                          open the desktop workspace (desktop extra)
  eye --batch a.pdf b.txt --copy         copy cited context for AI
  eye --demo --json                      inspect compact output

First use downloads the cl100k_base vocabulary. See /help inside the reader.""",
    )
    p.add_argument("target", nargs="*", help=argparse.SUPPRESS)
    search = p.add_argument_group("Search")
    search.add_argument(
        "-s",
        "--source",
        choices=PROVIDERS,
        default="auto",
        metavar="NAME",
        help=" • ".join(PROVIDERS),
    )
    search.add_argument(
        "-n", "--limit", type=int, default=5, metavar="N", help="results or links (1–10, default 5)"
    )
    search.add_argument("--open", type=int, metavar="N", help="read the first N search hits (1–5)")
    read = p.add_argument_group("Read")
    read.add_argument("--file", metavar="PATH", help="local text, HTML, feed or PDF")
    read.add_argument("--batch", nargs="+", metavar="INPUT", help="open up to five files or URLs")
    read.add_argument("--pages", metavar="A-B", help="PDF page or inclusive range, e.g. 2-5")
    read.add_argument("--links", action="store_true", help="list article or feed links")
    read.add_argument(
        "-f", "--focus", default="", metavar="WORDS", help="prioritize matching passages or links"
    )
    read.add_argument(
        "--changes",
        action="store_true",
        help="save one local baseline and show changes on repeat reads",
    )
    read.add_argument(
        "--fresh", action="store_true", help="read live pages, not copies from the last 30 minutes"
    )
    extra = read.add_mutually_exclusive_group()
    extra.add_argument(
        "--ocr", choices=("eng", "rus", "eng+rus"), help="recognize scanned PDF text (ocr extra)"
    )
    extra.add_argument(
        "--render", action="store_true", help="run same-origin page scripts (render extra)"
    )
    budget = read.add_mutually_exclusive_group()
    budget.add_argument(
        "-b", "--budget", type=int, metavar="N", help="maximum tokens including citations"
    )
    budget.add_argument("--full", action="store_true", help="show all extracted text")
    agents = p.add_argument_group("Agents")
    agents.add_argument(
        "--agents", action="store_true", help="list profiles without contacting an API"
    )
    agents.add_argument("--agent", metavar="NAME", help="select a profile for the reader or --ask")
    agents.add_argument("--model", metavar="ID", help="override the profile model")
    agents.add_argument("--chat", action="store_true", help="open the full-screen conversation")
    agents.add_argument(
        "--prompt-key", action="store_true", help="read a hidden API key for one --ask request"
    )
    agents.add_argument(
        "--ask", metavar="QUESTION", help="send a question and optional cited excerpt to the API"
    )
    out = p.add_argument_group("Output")
    out.add_argument("--desktop", action="store_true", help="open the desktop workspace")
    out.add_argument("--copy", action="store_true", help="also copy cited text for AI")
    mode = out.add_mutually_exclusive_group()
    mode.add_argument(
        "-i", "--interactive", action="store_true", help="stay in the terminal reader"
    )
    mode.add_argument(
        "--json", action="store_true", help="text, sources, warnings and stats as JSON"
    )
    out.add_argument("--plain", action="store_true", help="line mode without terminal styling")
    out.add_argument(
        "--lang", choices=["ru", "en"], help="full-screen language (default: system locale)"
    )
    out.add_argument("--stats", action="store_true", help="measure token savings on stderr")
    p.add_argument("--mcp", action="store_true", help="serve read-only agent tools over stdio")
    p.add_argument(
        "--setup",
        choices=clients.CLIENTS,
        metavar="CLIENT",
        help="connect eye to an AI client: claude-code, cursor or vscode",
    )
    p.add_argument(
        "--print",
        dest="print_only",
        action="store_true",
        help="with --setup: show the settings without writing them",
    )
    p.add_argument(
        "--keenable",
        choices=("on", "off"),
        help="search the whole web when DuckDuckGo has no quick answer (asks first)",
    )
    p.add_argument("--demo", action="store_true", help="read a bundled sample")
    backend = " (Rust)" if _native.available() else ""
    p.add_argument("-V", "--version", action="version", version=f"eye {__version__}{backend}")
    return p


def validate(args):
    if args.desktop:
        raise EyeError("Use eye --desktop [--lang en|ru] [URLs or files]")
    if args.copy and (args.ask is not None or args.agents or args.chat or args.interactive):
        raise EyeError("Use --copy with a one-shot read, or Ctrl+Y inside the reader")
    if args.batch and (
        args.target
        or args.file is not None
        or args.demo
        or args.pages
        or args.ocr
        or args.render
        or args.links
        or args.changes
        or args.agents
        or args.chat
        or args.ask is not None
        or args.open
        or args.source != "auto"
    ):
        raise EyeError("Use --batch with URLs or paths and output options")
    if args.prompt_key and (args.ask is None or args.agents):
        raise EyeError("--prompt-key requires --ask")
    if args.chat and (
        args.plain
        or args.json
        or args.agents
        or args.ask is not None
        or args.changes
        or args.target
        or args.file is not None
        or args.demo
        or args.links
    ):
        raise EyeError("Use --chat with an optional --agent, --model or --lang")
    if not 1 <= args.limit <= 10 or (
        args.open is not None and not 1 <= args.open <= min(5, args.limit)
    ):
        raise EyeError("Use --limit 1–10 and --open 1–5 (at most --limit)")
    if args.budget is not None and args.budget < 1:
        raise EyeError("Budget must be positive")
    if args.demo and (args.file is not None or args.target or args.pages or args.links):
        raise EyeError("Use --demo on its own with formatting options")
    if args.file is not None and args.target:
        raise EyeError("Use --file PATH without a search query")
    if "-" in args.target and args.target != ["-"]:
        raise EyeError("Use eye - on its own with formatting options")
    direct = (
        args.file is not None
        or args.demo
        or args.target == ["-"]
        or any("://" in item or item.startswith(engine.PREFIXES) for item in args.target)
    )
    single_url = len(args.target) == 1 and args.target[0].startswith(("https://", "http://"))
    if args.changes and (
        not direct or args.target == ["-"] or len(args.target) > 1 or args.demo or args.links
    ):
        raise EyeError("--changes needs one direct URL, shortcut or --file, without --links")
    if (
        args.ask is None
        and not args.interactive
        and (args.agent or args.model)
        and (args.target or args.file or args.demo or args.batch)
    ):
        raise EyeError("Use --agent or --model with --ask or -i")
    if args.ocr and (not (args.file or single_url) or args.links):
        raise EyeError("--ocr needs one PDF URL or --file")
    if args.render and (not single_url or args.pages):
        raise EyeError("--render needs one public HTML URL")
    if direct and (args.open or args.source != "auto"):
        raise EyeError("--open and --source apply to searches only")
    if args.links and not (direct or args.open):
        raise EyeError("Use --links with a page, feed, or --open N")


def gather(args):
    if args.batch:
        from .intake import batch

        return batch(args.batch, args.focus)
    pages = page_range(args.pages) if args.pages is not None else None
    if args.demo:
        return engine.demo(args.focus)
    if args.ocr or args.render:
        from .extras import render_page, scan

        doc = (
            render_page(args.target[0])
            if args.render
            else scan(args.file or args.target[0], bool(args.file), pages, args.ocr)
        )
        view = View([doc], args.focus, [doc.notice] if doc.notice else [])
    elif args.file is not None:
        view = View([read_file(args.file, pages)], args.focus)
    elif args.target == ["-"]:
        view = View([read_input(sys.stdin.buffer, pages=pages)], args.focus)
    else:
        view = engine.lookup(
            args.target,
            source=args.source,
            limit=args.limit,
            count=args.open,
            focus=args.focus,
            pages=pages,
        )
    if args.file is not None or args.changes:
        from .changes import snapshot_path

        source = str(Path(args.file).resolve()) if args.file is not None else args.target[0]
        view.baseline_path = snapshot_path(source, view.docs[0], args.pages, args.ocr, args.render)
    if args.interactive and args.changes:
        from .changes import review

        return review(view)
    return view.links(args.limit, args.focus) if args.links else view


def prompt_key(agent):
    import getpass
    import warnings

    if not agent.key_env:
        raise EyeError("This profile does not use an API key")
    if not sys.stdin.isatty() or not sys.stderr.isatty():
        raise EyeError("--prompt-key needs a terminal. Use the profile environment variable.")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            value = getpass.getpass(f"{agent.name} · {agent.url}\n{agent.key_env} › ")
    except (EOFError, OSError, getpass.GetPassWarning):
        raise EyeError("Hidden key input unavailable") from None
    agent.set_key(value)


def show_agents(args, ui):
    from .agents import profiles, select

    available = profiles()
    items = (
        [select(args.agent, args.model, available)]
        if args.agent or args.model
        else list(available.values())
    )
    if args.json:
        rows = [
            {
                "agent": a.name,
                "model": a.model,
                "endpoint": a.url,
                "key_env": a.key_env,
                "configured": a.ready,
                "protocol": a.protocol,
                "key_status": a.key_status,
            }
            for a in items
        ]
        print(json.dumps(rows, ensure_ascii=False))
    else:
        ui.agents(items, ru=args.lang == "ru")


def choose_keenable(args):
    """Turn the search on only when a person says so. A program cannot answer for them."""
    if args.target:
        raise EyeError("Use --keenable on or --keenable off without a query")
    if args.keenable == "off":
        search.agree(False)
        print("Keenable is off")
        return
    ru = (args.lang or language()) == "ru"
    print("\n\n".join([*about_keenable(ru), keenable_scope(ru)]) + "\n")
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        raise EyeError("Run eye --keenable on in a terminal, a person has to agree")
    answer = input("Включить? [д/Н] " if ru else "Turn it on? [y/N] ").strip().casefold()
    if answer not in {"y", "yes", "д", "да"}:
        print("Не включено" if ru else "Not turned on")
        return
    search.agree(True)
    print(
        "Включено. Выключить: eye --keenable off"
        if ru
        else "On. To turn it off: eye --keenable off"
    )


def run(args, ui, p):
    if args.print_only and not args.setup:
        raise EyeError("Use --print with --setup")
    if args.setup:
        if args.target:
            raise EyeError("--setup takes no address. For VS Code, run it in the project folder")
        print(clients.setup(args.setup, dry_run=args.print_only))
        return
    if args.keenable:
        return choose_keenable(args)
    if args.desktop and args == p.parse_args(
        ["--desktop", *(["--lang", args.lang] if args.lang else []), "--", *args.target]
    ):
        from .desktop import start

        return start(args.target, args.lang)
    validate(args)
    cache.turn(not args.fresh and not args.changes)
    if args.agents:
        return show_agents(args, ui)
    terminal = sys.stdin.isatty() and sys.stdout.isatty()
    if args.chat and (not terminal or os.getenv("TERM") == "dumb" or "NO_COLOR" in os.environ):
        raise EyeError("--chat needs a full-screen terminal. Use --ask for a single question.")
    empty = not args.target and not args.demo and args.file is None and not args.batch
    if args.copy and empty:
        raise EyeError("--copy needs input")
    if args.ask is not None:
        from .agents import Request, select, send

        if not args.ask.strip() or args.interactive or args.changes:
            raise EyeError("--ask needs a question without -i or --changes")
        agent = select(args.agent, args.model)
        if args.prompt_key:
            prompt_key(agent)
        agent.check()
        context = ""
        if not empty:
            view = gather(args)
            report = view.report(args.budget, args.full)
            context = report.text
            for note in view.warnings_for(report):
                ui.message(note)
            if args.stats:
                ui.stats(report.stats)
        answer = send(Request(agent, args.ask, context))
        print(
            json.dumps(
                {"agent": agent.name, "model": agent.model, "text": answer}, ensure_ascii=False
            )
            if args.json
            else answer
        )
        return
    interactive = args.interactive or (empty and terminal and not args.json)
    if interactive:
        cache.turn(False)
    if interactive and (not terminal or args.target == ["-"]):
        raise EyeError("Interactive mode needs a terminal for both input and output")
    if empty and (args.open or args.pages or args.focus):
        raise EyeError("Enter a search query, URL or --file PATH")
    if empty and not interactive:
        if args.json:
            raise EyeError("Enter a query or use --demo")
        p.print_help()
        return
    if (
        interactive
        and not args.plain
        and os.environ.get("TERM") != "dumb"
        and "NO_COLOR" not in os.environ
    ):
        from .shell import Session
        from .tui import EyeApp

        session = Session(args.source, args.limit, args.budget, args.full)
        initial = None if empty else lambda: gather(args)
        EyeApp(
            session,
            lang=args.lang,
            initial=initial,
            agent=args.agent,
            model=args.model,
            chat=args.chat,
        ).start()
        return
    view = None
    if not empty:
        with ui.working("Reading sources"):
            view = gather(args)
    if args.changes and not interactive:
        from .changes import show_changes

        return show_changes(view, args, ui)
    elif interactive:
        from .shell import Session, interact

        interact(ui, Session(args.source, args.limit, args.budget, args.full), view)
    else:
        report = view.report(args.budget, args.full)
        if args.copy:
            from .intake import copy_text

            copy_text(report.text, report.stats)
        ui.show(view, report, as_json=args.json, stats=args.stats)


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    p = parser()
    args = p.parse_args(argv)
    if args.mcp:
        if len(sys.argv[1:] if argv is None else argv) != 1:
            p.error("--mcp runs on its own")
        from .server import serve

        serve()
        return 0
    ui = Terminal(args.plain or args.json)
    try:
        return run(args, ui, p) or 0
    except EyeError as exc:
        if args.json:
            print(json.dumps({"error": clean(str(exc))}, ensure_ascii=False))
        else:
            ui.message(str(exc), error=True)
        return 1
    except BrokenPipeError:
        return 0
    except KeyboardInterrupt:
        return 130
