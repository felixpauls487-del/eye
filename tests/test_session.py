import io
import json
import re
import sys

import pytest

from eye import __version__, cli, engine, search
from eye.net import EyeError
from eye.read import Document
from eye.shell import Session, interact
from eye.terminal import Terminal


def test_session_reuses_view(monkeypatch):
    opened = []

    def read(url, pages):
        opened.append(url)
        return Document("article", url, "page", ["long " * 80, "important fact"])

    monkeypatch.setattr(engine, "read", read)
    session = Session()
    session.display(
        engine.View(
            [Document(str(i), f"https://example.org/{i}", "wiki", ["desc"]) for i in range(1, 4)]
        )
    )
    session.submit("3 1 3")
    session.submit("/focus important")
    session.submit("/budget 100")
    assert "important fact" in session.current.report.text
    assert session.current.report.stats["after"] <= 100
    session.submit("/full")
    assert session.current.report.stats["saved_pct"] == 0
    session.submit("/back")
    assert len(session.current.report.docs) == 3
    assert sorted(opened) == ["https://example.org/1", "https://example.org/3"]


def test_selection_uses_visible_result_numbers(monkeypatch):
    docs = [
        Document("long " * 90, "https://a.org", "web", ["no"]),
        Document("short", "https://b.org", "web", ["yes"]),
    ]
    session = Session(budget=40)
    session.display(engine.View(docs))
    assert session.current.report.stats["omitted_sources"] == 1
    monkeypatch.setattr(engine, "read", lambda url, pages: Document("Title", url, "page", ["text"]))
    session.submit("1")
    assert session.current.report.docs[0].url == "https://b.org"


def test_failed_command_does_not_destroy_view(tmp_path):
    session = Session()
    session.submit("/demo")
    original = session.current
    for invalid in ("/budget 0", "/budget 1", "/source nope", "/bad", "/back", "/links", "7", "1"):
        with pytest.raises(EyeError):
            session.submit(invalid)
        assert session.current is original
        assert session.budget is None
    dest = tmp_path / "notes.txt"
    session.save(str(dest))
    assert dest.read_text(encoding="utf-8") == original.report.text
    with pytest.raises(EyeError, match="exists"):
        session.save(str(dest))


def test_keenable_in_the_reader():
    session = Session(budget=40)
    assert session.command("/keenable")
    assert "accept the terms" in session.current.report.text and not session.full
    assert "AI programs connected to eye" in session.current.report.text
    assert (
        "It is off" in session.current.report.text and "IP address" in session.current.report.text
    )
    session.command("/keenable on")
    assert search.agreed() and "It is on" in session.current.report.text
    session.keenable("off", ru=True)
    assert not search.agreed() and "Сейчас выключено" in session.current.report.text
    with pytest.raises(EyeError, match="/keenable on or"):
        session.command("/keenable yes")


@pytest.mark.parametrize(("answer", "on"), [("y", True), ("Да", True), ("", False), ("n", False)])
def test_a_person_turns_keenable_on(monkeypatch, capsys, answer, on):
    monkeypatch.setattr("sys.stdin", type("Keyboard", (io.StringIO,), {"isatty": lambda _: True})())
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda _: answer)
    assert cli.main(["--keenable", "on", "--lang", "en"]) == 0
    assert search.agreed() is on
    assert "IP address" in capsys.readouterr().out
    assert cli.main(["--keenable", "off"]) == 0 and not search.agreed()


def test_a_program_cannot_turn_keenable_on(monkeypatch, capsys):
    monkeypatch.setattr("sys.stdin", io.StringIO("y\n"))
    assert cli.main(["--keenable", "on"]) == 1
    assert not search.agreed() and "a person has to agree" in capsys.readouterr().err


def test_interactive_dialog(monkeypatch, capsys):
    answers = iter(["/help", "/source wiki", "/demo", "/focus storage", "/budget 80", "/quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(answers))
    session = Session()
    interact(Terminal(plain=True), session)
    output = capsys.readouterr()
    assert __version__ in output.out and "storage runs low" in output.out
    assert "Source wiki" in output.err
    assert "\x1b" not in output.out


def test_color_only_changes_styling(monkeypatch):
    ui = Terminal(plain=True)
    ui.color = True
    report = engine.demo().report()
    styled = ui.styled_text(report, "offline")
    assert "\x1b[" in styled
    assert re.sub(r"\033\[[0-9;]+m", "", styled) == report.text
    monkeypatch.setattr(sys.stdout, "isatty", lambda: True)
    monkeypatch.setenv("NO_COLOR", "1")
    assert not Terminal().color


@pytest.mark.parametrize(
    "args",
    [
        ["--file", "missing.txt"],
        ["--demo", "query"],
        ["--demo", "--links"],
        ["--pages", "2"],
        ["--open", "8", "query"],
        ["--file", "x", "-s", "wiki"],
    ],
)
def test_json_errors(args, capsys):
    assert cli.main([*args, "--json"]) == 1
    assert json.loads(capsys.readouterr().out)["error"]


def test_pipe_output_and_stats_are_separate(capsys):
    assert cli.main(["--demo", "--stats", "--json"]) == 0
    streams = capsys.readouterr()
    data = json.loads(streams.out)
    assert "saved" in streams.err and "\x1b" not in streams.out
    assert set(data) == {"text", "warnings", "sources", "stats"}
