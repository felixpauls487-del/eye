"""Measure exactly what the CLI prints. Live pages change, so report failures too."""

import argparse
import json
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

CASES = [
    ("Short page", "https://example.org/", "documentation", "documentation"),
    ("Python JSON", "https://docs.python.org/3/library/json.html", "sort_keys", "sort_keys"),
    (
        "Python asyncio",
        "https://docs.python.org/3/library/asyncio-task.html",
        "TaskGroup cancellation",
        "TaskGroup",
    ),
    ("SQLite", "https://www.sqlite.org/whentouse.html", "network filesystem", "network"),
    ("RTK README", "gh:rtk-ai/rtk", "install", "brew install"),
    ("Agent Reach README", "gh:Panniantong/Agent-Reach", "install", "install"),
    (
        "Rust Book",
        "https://doc.rust-lang.org/book/ch04-02-references-and-borrowing.html",
        "mutable references",
        "mutable",
    ),
]


def measure(row):
    name, url, focus, anchor = row
    proc = subprocess.run(
        [sys.executable, "-m", "eye", url, "--focus", focus, "--json"],
        encoding="utf-8",
        capture_output=True,
        check=False,
        timeout=90,
    )
    data = json.loads(proc.stdout)
    if proc.returncode:
        return name, data["error"]
    stats = data["stats"]
    return name, (stats["before"], stats["after"], anchor.casefold() in data["text"].casefold())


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
