"""Measure exactly what the CLI prints. Live pages change, so report failures too."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

ASYNCIO = "https://docs.python.org/3/library/asyncio-task.html"
GIT_RU = "https://git-scm.com/book/ru/v2/Основы-Git-Операции-отмены"
GC_RU = "https://ru.wikipedia.org/wiki/Сборка_мусора"

# Name, query or URL, focus, anchor, then any extra CLI options.
CASES = [
    ("Short page", "https://example.org/", "documentation", "documentation"),
    ("Python JSON", "https://docs.python.org/3/library/json.html", "sort_keys", "sort_keys"),
    ("Python asyncio", ASYNCIO, "TaskGroup cancellation", "TaskGroup"),
    ("SQLite", "https://www.sqlite.org/whentouse.html", "network filesystem", "network"),
    ("RTK README", "gh:rtk-ai/rtk", "install", "brew install"),
    ("Agent Reach README", "gh:Panniantong/Agent-Reach", "install", "install"),
    (
        "Rust Book",
        "https://doc.rust-lang.org/book/ch04-02-references-and-borrowing.html",
        "mutable references",
        "mutable",
    ),
    ("Search, Russian results", "сборка мусора", "", "wiki/Сборка_мусора", "-s", "wiki"),
    (
        "Search, two pages read",
        "garbage collection",
        "mark and sweep",
        "typically a single bit",
        *("-s", "wiki", "--open", "2"),
    ),
    ("Git Book, Russian", GIT_RU, "отмена индексации файла", "для исключения из индекса"),
    ("Wikipedia, Russian", GC_RU, "утечка памяти", "утечка памяти проявляется"),
    # No focus word matches the passage exactly. It has shield, отменим and утечка instead.
    ("Python asyncio, other form", ASYNCIO, "shielding tasks", "wrap it in shield"),
    ("Git Book, other form", GIT_RU, "отменить индексацию", "для исключения из индекса"),
    ("Wikipedia, other form", GC_RU, "утечками", "утечка памяти проявляется"),
]


def run(target, *options):
    proc = subprocess.run(
        [sys.executable, "-m", "eye", target, *options, "--json", "--fresh"],
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=90,
    )
    return json.loads(proc.stdout)


def measure(row):
    name, target, focus, anchor, *options = row
    data = run(target, "--focus", focus, *options)
    if "error" in data:
        return name, data["error"]
    # A failed page falls back to its search snippet, which would shrink both counts.
    if failed := [note for note in data["warnings"] if note.startswith("source ")]:
        return name, " | ".join(failed)
    hit = anchor.casefold() in data["text"].casefold()
    if not hit:
        # Tell a passage that eye dropped from one that is no longer on the page.
        page = run(target, *options, "--full")
        if anchor.casefold() not in page.get("text", "").casefold():
            return name, page.get("error", "anchor is not on the page")
    return name, (data["stats"]["before"], data["stats"]["after"], hit)


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    before = after = hits = count = 0
    print("| Page | Full | eye | Saved | Anchor kept |")
    print("| --- | ---: | ---: | ---: | :---: |")
    with ThreadPoolExecutor(max_workers=3) as pool:
        for name, result in pool.map(measure, CASES):
            if isinstance(result, str):
                print(f"| {name} | error | | | {result} |")
                continue
            a, b, hit = result
            print(
                f"| {name} | {a:,} | {b:,} | {100 * (1 - b / a):.1f}% | {'yes' if hit else 'no'} |"
            )
            before += a
            after += b
            hits += hit
            count += 1
    if before:
        print(
            f"| **Total** | {before:,} | {after:,} | **{100 * (1 - after / before):.1f}%** | {hits}/{count} |"
        )
    return int(count != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
