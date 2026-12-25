import json

import pytest

from eye import cli
from eye.changes import compare, difference, snapshot
from eye.engine import View
from eye.net import EyeError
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


@pytest.mark.parametrize("args", [["query"], ["-"], ["--demo"], ["https://example.org", "--links"]])
def test_changes_require_single_input(args, capsys):
    assert cli.main([*args, "--changes", "--json"]) == 1
    assert "--changes" in json.loads(capsys.readouterr().out)["error"]
