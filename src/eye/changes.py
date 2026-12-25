"""Compare extracted passages, not HTML or a previously shortened excerpt."""

import hashlib
import json
import os
from collections import Counter
from contextlib import suppress
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import _native
from .compact import full, render, tokens
from .net import EyeError
from .read import Document


def snapshot(doc):
    return [doc.title, *doc.blocks]


def difference(now, then):
    """Keep duplicate counts, but ignore moves and whitespace-only changes."""
    remaining = Counter(" ".join(item.split()) for item in then)
    for item in now:
        key = " ".join(item.split())
        if remaining[key]:
            remaining[key] -= 1
        elif key:
            yield item


def build_delta(doc, previous, focus=""):
    current = snapshot(doc)
    result = _native.changes(current, previous)
    if result is None:
        added = list(difference(current, previous))
        removed = list(difference(previous, current))
    else:
        added, removed = result
    rows = ["− " + item for item in removed] + ["+ " + item for item in added]
    if focus:
        term = focus.casefold()
        rows.sort(key=lambda row: term not in row.casefold())
    message = f"{len(added)} added · {len(removed)} removed" if rows else "No changes"
    return Document(doc.title, doc.url, "changes", [message, *rows]), len(added), len(removed)


def compare(view, previous, budget=None, unlimited=False):
    doc = view.docs[0]
    if previous is None:
        report = view.report(budget, unlimited)
        report.stats.update(change="baseline", added=0, removed=0)
        return report
    delta, added, removed = build_delta(doc, previous, "" if unlimited else view.focus)
    message, *rows = delta.blocks
    # Omission of a sign can reverse the meaning of a change. Only show whole
    # entries and keep the old baseline when a user asks for a short preview.
    before = tokens(full(doc, 1) + "\n")
    target = None if unlimited else (budget or 1200)
    if target is not None:
        available = target - tokens(
            full(Document(doc.title, doc.url, "changes", [message]), 1) + "\n"
        )
        if available < 0:
            raise EyeError("Budget too small for the change summary. Increase --budget")
        shown = []
        for row in rows:
            cost = tokens(row + "\n") + 1
            if cost <= available:
                shown.append(row)
                available -= cost
        delta.blocks = [message, *shown]
    report = render([delta], unlimited=True)
    stats = report.stats
    if target is not None and stats["after"] > target:
        raise EyeError("Budget too small for whole changes. Increase --budget")
    omitted = len(rows) + 1 - len(delta.blocks)
    if omitted:
        view.warnings.append(
            f"{omitted} changes omitted. Use --full to review and advance the baseline."
        )
    stats.update(
        change="changed" if rows else "unchanged",
        added=added,
        removed=removed,
        omitted_changes=omitted,
        before=before,
        budget=target or stats["after"],
        saved_pct=round(100 * (1 - stats["after"] / before), 1),
    )
    return report


def state_path(identity):
    base = os.getenv("EYE_STATE_DIR")
    root = (
        Path(base)
        if base
        else Path(os.getenv("LOCALAPPDATA") or Path.home() / ".local" / "state") / "eye"
    )
    name = hashlib.sha256(identity.encode()).hexdigest()
    return root / "snapshots" / (name + ".json")


def load(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list) and all(isinstance(item, str) for item in data):
            return data
    except FileNotFoundError:
        return None
    except (ValueError, OSError, RecursionError):
        pass
    raise EyeError(f"Unreadable baseline at {path}")


def stage_snapshot(path, data):
    temp = None
    try:
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as f:
            temp = Path(f.name)
            json.dump(data, f, ensure_ascii=False)
        return temp
    except OSError as exc:
        if temp:
            with suppress(OSError):
                temp.unlink()
        raise EyeError("Cannot store baseline. Check EYE_STATE_DIR") from exc


def show_changes(view, args, ui):
    doc = view.docs[0]
    source = str(Path(args.file).resolve()) if args.file else args.target[0]
    path = state_path(json.dumps([source, args.pages, args.ocr, args.render, doc.source]))
    report = compare(view, load(path), args.budget, args.full)
    if report.stats["change"] == "baseline":
        view.warnings.append("First read. Repeat this command to see changes.")
    temp = None
    if not report.stats.get("omitted_changes"):
        temp = stage_snapshot(path, snapshot(doc))
    # Terminal.show flushes stdout. Never consume a diff on a failed write.
    action = "write changes"
    try:
        ui.show(view, report, as_json=args.json, stats=args.stats)
        if temp is not None:
            action = "save baseline"
            temp.replace(path)
            temp = None
    except OSError as exc:
        # Output may already contain a JSON report. Keep errors off stdout.
        ui.message(f"Cannot {action} ({type(exc).__name__}). Baseline unchanged.", error=True)
        return 1
    finally:
        if temp is not None:
            with suppress(OSError):
                temp.unlink()
    return 0
