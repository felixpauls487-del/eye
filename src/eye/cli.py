"""The eye command line."""

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from importlib.resources import files

from .compact import render
from .net import LIMIT, EyeError, Response
from .read import clean, parse, read
from .search import PROVIDERS, search


def parser():
    p = argparse.ArgumentParser(
        prog="eye",
        description="Search the web. Read only what fits.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Examples:
  eye "sqlite full text search"
  eye "structured concurrency" --open 2 --budget 600
  eye https://docs.python.org/3/library/asyncio-task.html -f cancellation -b 240
  eye gh:rtk-ai/rtk -f install --stats
  eye "vector database" -s github --json
  cat build.log | eye - -f error -b 300

First run downloads the cl100k_base vocabulary. Web content is untrusted.""",
    )
    p.add_argument(
        "target",
        nargs="*",
        metavar="QUERY|URL|-",
        help="search terms, URLs, gh:owner/repo, or stdin",
    )
    p.add_argument(
        "-s",
        "--source",
        choices=PROVIDERS,
        default="auto",
        help="search provider (default: web with free fallbacks)",
    )
    p.add_argument("-n", "--limit", type=int, default=5, help="search results (1–10, default 5)")
    p.add_argument("--open", type=int, metavar="N", help="read the first N search results (1–5)")
    p.add_argument("-f", "--focus", default="", help="prefer passages matching these terms")
    group = p.add_mutually_exclusive_group()
    group.add_argument("-b", "--budget", type=int, help="maximum tokens for the total cited text")
    group.add_argument("--full", action="store_true", help="show all extracted text")
    p.add_argument("--stats", action="store_true", help="print measured savings to stderr")
    p.add_argument(
        "--json", action="store_true", help="return text, sources, warnings and stats as JSON"
    )
    p.add_argument("--demo", action="store_true", help="try a bundled article about offline maps")
    p.add_argument("-V", "--version", action="version", version="eye " + version("eye-web-cli"))
    return p


def expand(value):
    if value.startswith("gh:"):
        if not re.fullmatch(r"gh:[\w.-]+/[\w.-]+", value):
            raise EyeError("Use gh:owner/repository")
        return "https://github.com/" + value[3:]
    return value


def fetch_pages(urls, results=None):
    notes = []
    docs = []
    with ThreadPoolExecutor(max_workers=5) as pool:
        tasks = [pool.submit(read, url) for url in urls]
        for i, task in enumerate(tasks):
            try:
                docs.append(task.result())
            except EyeError as exc:
                note = f"source {i + 1}: {exc}"
                if results:
                    docs.append(results[i])
                    note += "; kept search snippet"
                notes.append(note)
    if not docs:
        raise EyeError(" | ".join(notes))
    return docs, notes


def gather(args):
    items = args.target
    if args.demo:
        if items or args.open or args.source != "auto":
            raise EyeError("Use --demo without a URL or search query")
        html = files("eye").joinpath("demo.html").read_text(encoding="utf-8")
        return [parse(Response("demo://maps", html, "text/html"))], [], args.focus or "offline"
    if "-" in items:
        if len(items) != 1 or args.open or args.source != "auto":
            raise EyeError("Use eye - on its own with formatting options")
        data = sys.stdin.buffer.read(LIMIT + 1)
        if len(data) > LIMIT:
            raise EyeError("Input exceeds 4 MiB")
        return (
            [parse(Response("stdin", data.decode("utf-8-sig", "replace"), "text/plain"))],
            [],
            args.focus,
        )
    if any("://" in x or x.startswith("gh:") for x in items):
        if (
            args.open
            or args.source != "auto"
            or len(items) > 5
            or not all(x.startswith(("https://", "http://", "gh:")) for x in items)
        ):
            raise EyeError("Pass up to 5 HTTP(S) URLs or gh:owner/repo. Use --focus for terms")
        docs, notes = fetch_pages([expand(x) for x in items])
        return docs, notes, args.focus
    query = " ".join(items).strip()
    if not query:
        raise EyeError("Enter a search query")
    docs, notes = search(query, args.source, args.limit)
    if args.open:
        results = docs[: args.open]
        docs, failures = fetch_pages([d.url for d in results], results)
        notes.extend(failures)
    return docs, notes, args.focus or query


def run(args):
    if not 1 <= args.limit <= 10 or (
        args.open is not None and not 1 <= args.open <= min(args.limit, 5)
    ):
        raise EyeError("Use --limit 1–10 and --open 1–5 (at most --limit)")
    if args.budget is not None and args.budget < 1:
        raise EyeError("Budget must be positive")
    docs, notes, focus = gather(args)
    budget = 42 if args.demo and args.budget is None else args.budget
    text, used, stats = render(docs, focus, budget, args.full)
    if stats["omitted_sources"]:
        notes.append(f"{stats['omitted_sources']} source(s) omitted to fit budget")
    if args.json:
        sources = [
            {"id": i, "title": d.title, "url": d.url, "source": d.source}
            for i, d in enumerate(used, 1)
        ]
        print(
            json.dumps(
                dict(text=text, sources=sources, stats=stats, warnings=notes), ensure_ascii=False
            )
        )
    else:
        sys.stdout.write(text)
        for note in notes:
            print("eye: " + clean(note), file=sys.stderr)
    if args.stats:
        print(
            f"eye · {stats['before']:,} → {stats['after']:,} tokens · "
            f"{stats['saved_pct']:.1f}% saved · cl100k_base",
            file=sys.stderr,
        )


def main(argv=None):
    for stream in [sys.stdout, sys.stderr]:
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", newline="\n")
    p = parser()
    args = p.parse_args(argv)
    if not args.target and not args.demo:
        p.print_help()
        return 0
    try:
        run(args)
    except EyeError as exc:
        if args.json:
            print(json.dumps({"error": clean(str(exc))}, ensure_ascii=False))
        else:
            print("eye: " + clean(str(exc)), file=sys.stderr)
        return 1
    except (BrokenPipeError, KeyboardInterrupt):
        return 130
    return 0
