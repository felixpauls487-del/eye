"""The desktop and CLI share the same local views and delivery rules."""

import asyncio
import json

import pyperclip
import pytest
from textual import events

from eye import cli, compact, engine, intake
from eye.changes import Review, load, review, snapshot
from eye.net import EyeError
from eye.presentation import article
from eye.read import Document
from eye.shell import Session
from eye.tui import EyeApp


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setenv("EYE_AGENTS_FILE", str(tmp_path / "missing.json"))
    monkeypatch.setattr(engine, "read", lambda *args: pytest.fail("unexpected page read"))
    monkeypatch.setattr(engine, "search", lambda *args: pytest.fail("unexpected search"))


def test_selection_cache_matches_cli(monkeypatch):
    view = engine.View(
        [
            Document(
                "One",
                "example.txt",
                "text",
                [f"Statement {n} about holidays." for n in range(1200)],
            ),
            Document("PDF", "report.pdf", "pdf", [f"[p.{n}] Important report" for n in range(50)]),
        ],
        "important",
    )
    budgets = (48, 2000, 8000, 230, 70, 2000, 448, 12000)
    expected = [view.report(n) for n in budgets]
    calls = []
    original = compact.ranked

    def rank(blocks, focus):
        calls.append(focus)
        return original(blocks, focus)

    monkeypatch.setattr(compact, "ranked", rank)
    assert [view.preview(n) for n in budgets] == expected
    assert len(calls) == 2
    assert view.preview(full=True) == view.report(full=True)


def test_import_order_dedup_and_copy(tmp_path, monkeypatch, capsys):
    seen = []

    def read(url, pages):
        seen.append(url)
        return Document("Page", url, "page", ["One"])

    monkeypatch.setattr(engine, "read", read)
    clip = []
    monkeypatch.setattr(pyperclip, "copy", clip.append)
    path = tmp_path / "user data.txt"
    path.write_text("Two")
    web = "https://example.org/a?b=3"
    assert cli.main(["--batch", web, str(path), web, "--json", "--copy", "--full"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert seen == [web]
    assert clip == [result["text"]]
    assert [s["url"] for s in result["sources"]] == [web, path.name]
    assert str(tmp_path) not in clip[0] and "Two" in clip[0]
    assert intake.sources([path.as_uri()]) == [path]
    assert intake.split_drop(f'"{path}" {web}') == [str(path), web]
    assert intake.split_drop(r"/tmp/file\ name.pdf") == ["/tmp/file name.pdf"]
    assert intake.split_drop(r'"C:\My Documents\file.pdf"') == [r"C:\My Documents\file.pdf"]


@pytest.mark.parametrize(
    "values",
    [
        ["file://server/test.pdf"],
        ["ftp://example.org/test.pdf"],
        ["http://name:key@example.org/"],
        ["file:///tmp/a.exe"],
        [r"\\server\file.pdf"],
        ["https://example.org"] * 6,
        [],
    ],
)
def test_drop_constraints(values):
    with pytest.raises(EyeError):
        intake.sources(values)


def test_partial_read(tmp_path):
    good = tmp_path / "a.txt"
    good.write_text("ok")
    view = intake.batch([good, tmp_path / "bad.pdf"])
    assert len(view.docs) == 1 and len(view.warnings) == 1 and "#2" in view.warnings[0]


def test_frozen_diff_and_explicit_commit(tmp_path, capsys):
    path = tmp_path / "text.txt"
    path.write_text("first")
    session = Session()
    session.submit(f'/file "{path}"')
    session.submit("/changes")
    assert isinstance(session.current.view, Review)
    identity = session.current.view.baseline_path
    assert session.current.report.stats["change"] == "baseline" and not identity.exists()
    session.submit("/accept")
    path.write_text("second\n" + "paragraph " * 400)
    session.submit(f'/batch "{path}"')
    session.submit("/changes")
    session.submit("/budget 45")
    assert session.current.report.stats["omitted_changes"]
    with pytest.raises(EyeError, match="Review"):
        session.submit("/accept")
    session.submit("/full")
    report = session.current.report
    assert report.stats["removed"] == 1 and report.stats["added"] == 2
    visual = article(report, "")
    assert "− first" in visual.plain and "+ second" in visual.plain
    assert any("#ffa4aa" in str(s.style) for s in visual.spans)
    assert any("#88f5cf" in str(s.style) for s in visual.spans)
    old = session.current.view
    assert load(identity)[-1] == "first"
    session.submit("/context")
    assert cli.main(["--file", str(path), "--changes", "--json", "--full"]) == 0
    assert json.loads(capsys.readouterr().out)["stats"]["removed"] == 1
    with pytest.raises(EyeError, match="changed"):
        old.accept(report)
    assert load(identity) == snapshot(session.current.view.docs[0])
    assert review(session.current.view).preview().stats["change"] == "unchanged"


def test_failed_clipboard_does_not_advance(tmp_path, monkeypatch, capsys):
    path = tmp_path / "file.txt"
    path.write_text("content")

    def fail(value):
        raise pyperclip.PyperclipException("headless")

    monkeypatch.setattr(pyperclip, "copy", fail)
    args = ["--file", str(path), "--changes", "--json"]
    assert cli.main([*args, "--copy"]) == 1
    assert "Clipboard" in json.loads(capsys.readouterr().out)["error"]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["stats"]["change"] == "baseline"


def test_interactive_clipboard_slider_changes(tmp_path, monkeypatch):
    copies = []
    monkeypatch.setattr(pyperclip, "copy", copies.append)
    path = tmp_path / "example file.txt"
    path.write_text("\n".join(f"Paragraph {n} about the road" for n in range(600)))

    async def run():
        app = EyeApp(lang="ru")
        async with app.run_test(size=(90, 28)) as p:
            app.line.post_message(events.Paste("https://example.org/a\nhttps://example.org/b"))
            await p.pause()
            assert app.line.value == '/batch "https://example.org/a" "https://example.org/b"'
            await p.press("escape")
            app.line.post_message(events.Paste(f'"{path}"'))
            await p.pause()
            assert app.line.value.startswith("/batch ")
            await p.press("enter")
            await app.workers.wait_for_complete()
            await p.pause()
            assert app.mode == "read"
            view = app.current.view
            await p.click("#slider", offset=(20, 0))
            await app.workers.wait_for_complete()
            assert app.session.budget >= 2000
            await p.press("alt+minus")
            await app.workers.wait_for_complete()
            assert app.session.budget < 4000
            for value in [2000, 7000, 300]:
                app.adjust_budget(value)
            await app.workers.wait_for_complete()
            assert app.current.view is view and app.current.report == view.report(300)
            await p.press("ctrl+y", "f9")
            await app.workers.wait_for_complete()
            assert copies == [view.report(300).text]
            assert app.current.report.stats["change"] == "baseline"
            app.execute("/accept")
            assert app.current.view.baseline_path.exists()
            await p.resize_terminal(46, 16)
            await p.pause()
            assert app.query_one("#slider").display

    asyncio.run(run())
