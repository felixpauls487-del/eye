import io
import json
import sys
from pathlib import Path

import pytest

from eye import cli, read
from eye.changes import compare, difference, snapshot
from eye.engine import View
from eye.net import EyeError, Response
from eye.read import Document


def test_changes_ignore_moves_but_count_duplicates():
    assert list(difference(["B", "A  b", "B"], ["A b", "B"])) == ["B"]


def test_snapshot_uses_full_text(tmp_path, monkeypatch, capsys):
    root = tmp_path / "state"
    monkeypatch.setenv("EYE_STATE_DIR", str(root))
    path = tmp_path / "guide.txt"

    def run(*args):
        assert cli.main(["--file", str(path), "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)

    original = "".join(f"Unaffected text in paragraph {i}\n" for i in range(150))
    path.write_text(original)
    run()
    assert not root.exists()
    first = run("--changes", "-b", "50", "-f", "Unaffected")
    assert first["stats"]["change"] == "baseline"
    assert "paragraph 117" not in first["text"]
    path.write_text(original.replace("paragraph 117", "paragraph 117 updated"))
    second = run("--changes")
    assert "− Unaffected text in paragraph 117" in second["text"]
    assert "+ Unaffected text in paragraph 117 updated" in second["text"]
    assert second["stats"]["added"] == second["stats"]["removed"] == 1
    assert second["stats"]["before"] == run("--full")["stats"]["after"]
    assert run("--changes")["stats"]["change"] == "unchanged"


def test_nested_list_full_and_changes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "state"))
    path = tmp_path / "rules.html"
    html = "<ul><li>Version 2<ul><li>Enable X</li></ul>Done</li></ul>"

    def run(*args):
        assert cli.main(["--file", str(path), "--json", *args]) == 0
        return json.loads(capsys.readouterr().out)

    path.write_text(html, encoding="utf-8")
    full = run("--full")
    assert set(full) == {"text", "sources", "warnings", "stats"}
    assert full["text"].splitlines()[2:] == ["Version 2", "Enable X", "Done"]
    assert run("--changes")["stats"]["change"] == "baseline"

    path.write_text(html.replace("Version 2", "Version 3"), encoding="utf-8")
    diff = run("--changes")
    assert diff["stats"]["added"] == diff["stats"]["removed"] == 1
    assert diff["text"].splitlines()[3:] == ["− Version 2", "+ Version 3"]
    assert run("--changes")["stats"]["change"] == "unchanged"


def test_feed_tail_changes(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "state"))
    path = tmp_path / "news.xml"
    args = ["--file", str(path), "--json"]
    prefix = "Обновление " * 150

    def write(tail):
        path.write_text(
            '<feed><entry><title>News</title><link href="https://example.org/item"/>'
            f"<content>{prefix}{tail}</content></entry></feed>",
            encoding="utf-8",
        )

    write("Первый")
    assert cli.main([*args, "--full"]) == 0
    assert json.loads(capsys.readouterr().out)["text"].endswith("Первый\n")
    assert cli.main([*args, "--changes", "-b", "72"]) == 0
    assert json.loads(capsys.readouterr().out)["stats"]["change"] == "baseline"
    write("Второй")
    assert cli.main([*args, "--changes", "--full"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["stats"]["added"] == result["stats"]["removed"] == 1
    assert "Первый" in result["text"] and "Второй" in result["text"]


def test_partial_preview_does_not_advance(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "state"))
    path = tmp_path / "notes.txt"
    args = ["--file", str(path), "--changes", "--json"]
    path.write_text("Old")
    assert cli.main(args) == 0
    capsys.readouterr()
    path.write_text("Many words " * 300)
    assert cli.main([*args, "-b", "45"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["stats"]["after"] <= 45 and data["stats"]["omitted_changes"]
    assert cli.main([*args, "--full"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert "− Old" in data["text"] and data["stats"]["added"] == 1


def test_tiny_budget_fails_before_write():
    view = View([Document("Example", "https://example.org", "page", ["body"])])
    with pytest.raises(EyeError, match="Budget"):
        compare(view, snapshot(view.docs[0]), budget=2)


def test_snapshot_preparation_failure_returns_one_json_error(tmp_path, monkeypatch, capsys):
    path = tmp_path / "terms.txt"
    path.write_text("Example")
    monkeypatch.setenv("EYE_STATE_DIR", str(path))
    assert cli.main(["--file", str(path), "--changes", "--json"]) == 1
    assert "baseline" in json.loads(capsys.readouterr().out)["error"]


@pytest.mark.parametrize("failure", ["write", "flush", "replace"])
@pytest.mark.parametrize("initial", [True, False])
def test_failed_delivery_keeps_baseline(tmp_path, monkeypatch, capsys, failure, initial):
    root = tmp_path / "state"
    monkeypatch.setenv("EYE_STATE_DIR", str(root))
    path = tmp_path / "terms.txt"
    args = ["--file", str(path), "--changes", "--json"]
    if not initial:
        path.write_text("Old")
        assert cli.main(args) == 0
        capsys.readouterr()
    path.write_text("New")
    before = {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def fail(*args):
        raise BrokenPipeError if failure == "write" else OSError

    stream = io.StringIO()
    with monkeypatch.context() as patch:
        patch.setattr(sys, "stdout", stream)
        patch.setattr(Path if failure == "replace" else stream, failure, fail)
        assert cli.main(args) == 1
    assert "baseline" in capsys.readouterr().err.lower()
    if failure == "replace":
        assert "text" in json.loads(stream.getvalue())
    assert {p: p.read_bytes() for p in root.rglob("*") if p.is_file()} == before
    assert cli.main(args) == 0
    retry = json.loads(capsys.readouterr().out)
    assert retry["stats"]["change"] == ("baseline" if initial else "changed")
    if not initial:
        assert "− Old" in retry["text"] and "+ New" in retry["text"]
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out)["stats"]["change"] == "unchanged"


def test_a_robot_check_does_not_replace_the_snapshot(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path))
    rules = "".join(f"<p>Plan {n} allows {n * 10} requests per minute.</p>" for n in range(30))
    check = "<title>Just a moment...</title><p>Checking your browser before opening the site.</p>"
    pages = [rules, check, check, rules.replace("allows 30 ", "allows 99 ")]
    monkeypatch.setattr(
        read, "get", lambda url, **options: Response(url, pages.pop(0), "text/html")
    )

    def run(*args):
        code = cli.main(["https://example.org/plans", "--changes", "--json", *args])
        return code, json.loads(capsys.readouterr().out)

    assert run()[1]["stats"]["change"] == "baseline"
    for option in ([], ["--full"]):
        code, reply = run(*option)
        assert code == 1 and "snapshot is unchanged" in reply["error"]
        assert str(next(tmp_path.rglob("snapshots/*.json"))) in reply["error"]
    code, reply = run()
    assert code == 0 and (reply["stats"]["added"], reply["stats"]["removed"]) == (1, 1)


def test_a_page_that_is_always_short_can_be_compared(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path))
    filler = "<script>" + "x" * 60_000 + "</script>"
    pages = [f"{filler}<p>Status: {word}</p>" for word in ("open", "closed")]
    monkeypatch.setattr(
        read, "get", lambda url, **options: Response(url, pages.pop(0), "text/html")
    )
    for change in ("baseline", "changed"):
        assert cli.main(["https://example.org/status", "--changes", "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["stats"]["change"] == change


@pytest.mark.parametrize("args", [["query"], ["-"], ["--demo"], ["https://example.org", "--links"]])
def test_changes_require_single_input(args, capsys):
    assert cli.main([*args, "--changes", "--json"]) == 1
    assert "--changes" in json.loads(capsys.readouterr().out)["error"]
