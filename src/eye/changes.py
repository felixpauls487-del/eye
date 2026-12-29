"""Compare extracted passages, not HTML or a previously shortened excerpt."""

import hashlib
import json
import re
from collections import Counter
from contextlib import suppress
from dataclasses import dataclass, field, replace
from functools import cached_property
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import _native
from .cache import state_root
from .compact import full, render, tokens
from .engine import View
from .net import EyeError
from .read import LITTLE, THIN, Document


def snapshot(doc):
    # Line numbers in a code marker move with every edit above them.
    return [doc.title, *(re.sub(r"\A~~~ [^\n]*", "~~~", block) for block in doc.blocks)]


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


class Delta:
    """One comparison with its token costs. Moving a slider only reselects rows."""

    def __init__(self, doc, previous, focus):
        self.doc, self.added, self.removed = build_delta(doc, previous, focus)
        self.rows = self.doc.blocks[1:]
        self.current = doc

    @cached_property
    def before(self):
        return tokens(full(self.current, 1) + "\n")

    @cached_property
    def costs(self):
        return [tokens(row + "\n") + 1 for row in self.rows]


def compare(view, previous, budget=None, unlimited=False, delta=None):
    doc = view.docs[0]
    if previous is None:
        report = view.report(budget, unlimited)
        report.stats.update(change="baseline", added=0, removed=0)
        return report
    delta = delta or Delta(doc, previous, "" if unlimited else view.focus)
    message, rows = delta.doc.blocks[0], delta.rows
    # Omission of a sign can reverse the meaning of a change. Only show whole
    # entries and keep the old baseline when a user asks for a short preview.
    before = delta.before
    target = None if unlimited else (budget or 1200)
    if target is not None:
        available = target - tokens(
            full(Document(doc.title, doc.url, "changes", [message]), 1) + "\n"
        )
        if available < 0:
            raise EyeError("Budget too small for the change summary. Increase --budget")
        shown = []
        for row, cost in zip(rows, delta.costs, strict=True):
            if cost <= available:
                shown.append(row)
                available -= cost
    else:
        shown = rows
    report = render([replace(delta.doc, blocks=[message, *shown])], unlimited=True)
    stats = report.stats
    if target is not None and stats["after"] > target:
        raise EyeError("Budget too small for whole changes. Increase --budget")
    omitted = len(rows) - len(shown)
    if omitted:
        view.warnings.append(
            f"{omitted} changes omitted. Use --full to review and advance the baseline."
        )
    stats.update(
        change="changed" if rows else "unchanged",
        added=delta.added,
        removed=delta.removed,
        omitted_changes=omitted,
        before=before,
        budget=target or stats["after"],
        saved_pct=round(100 * (1 - stats["after"] / before), 1),
    )
    return report


def state_path(identity):
    name = hashlib.sha256(identity.encode()).hexdigest()
    return state_root() / "snapshots" / (name + ".json")


def snapshot_path(source, doc, pages=None, ocr=None, rendered=False):
    return state_path(json.dumps([source, pages, ocr, rendered, doc.source]))


def check(doc, previous, path=None):
    """Refuse to compare a robot check or a load error with the page. It would replace the snapshot."""
    if doc.notice == THIN and previous and sum(map(len, previous)) >= LITTLE:
        raise EyeError(
            "Almost no text this time. The site may check for robots. The snapshot is unchanged, "
            "try again later" + (f". If the page is this short now, delete {path}" if path else "")
        )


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


@dataclass
class Review(View):
    """A frozen comparison. Moving a slider must never write a snapshot."""

    previous: list[str] | None = None
    deltas: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    def original(self):
        return View(self.docs, self.focus, self.warnings.copy(), self.baseline_path)

    def preview(self, budget=None, full=False):
        if self.previous is not None:
            focus = "" if full else self.focus
            if focus not in self.deltas:
                self.deltas[focus] = Delta(self.docs[0], self.previous, focus)
            return compare(self.original(), self.previous, budget, full, self.deltas[focus])
        report = super().preview(budget, full)
        report.stats.update(change="baseline", added=0, removed=0)
        return report

    def warnings_for(self, report):
        notes = super().warnings_for(report)
        if report.stats.get("omitted_changes"):
            notes.append("Incomplete comparison. Use /full or increase the budget.")
        return notes

    def accept(self, report):
        if report.stats.get("omitted_changes") or "change" not in report.stats:
            raise EyeError("Review all changes before saving the snapshot")
        path = self.baseline_path
        if not path:
            raise EyeError("No snapshot for this source")
        temp = stage_snapshot(path, snapshot(self.docs[0]))
        try:
            if load(path) != self.previous:
                raise EyeError("The snapshot has changed. Review again before saving")
            temp.replace(path)
        except OSError as exc:
            raise EyeError("Could not save the snapshot") from exc
        finally:
            with suppress(OSError):
                temp.unlink()


def review(view):
    if len(view.docs) == 1 and view.docs[0].url == "demo://maps":
        old = [line.replace("30 days", "14 days") for line in snapshot(view.docs[0])]
        return Review(view.docs, view.focus, ["Sample comparison"], previous=old)
    if not view.baseline_path or len(view.docs) != 1:
        raise EyeError("Open one direct URL or local file to compare versions")
    return Review(
        view.docs, view.focus, view.warnings.copy(), view.baseline_path, load(view.baseline_path)
    )


def show_changes(view, args, ui):
    doc = view.docs[0]
    source = str(Path(args.file).resolve()) if args.file else args.target[0]
    path = snapshot_path(source, doc, args.pages, args.ocr, args.render)
    previous = load(path)
    check(doc, previous, path)
    report = compare(view, previous, args.budget, args.full)
    if report.stats["change"] == "baseline":
        view.warnings.append("First read. Repeat this command to see changes.")
    if getattr(args, "copy", False):
        from .intake import copy_text

        copy_text(report.text, report.stats)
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
