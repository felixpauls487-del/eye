import asyncio
import json
from concurrent.futures import ThreadPoolExecutor

import pytest

from eye import cli, savings, server
from eye.read import Document
from eye.shell import Session
from eye.tui import EyeApp


@pytest.fixture(autouse=True)
def fresh(monkeypatch, tmp_path):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "state"))
    monkeypatch.setattr(savings, "last", None)


def test_total_adds_up_and_survives_a_restart(monkeypatch):
    assert savings.total() == 0
    savings.add(1000, 100)
    savings.add(1000, 100)  # Copied twice
    assert savings.total() == 900
    savings.add(50, 60)
    monkeypatch.setattr(savings, "last", None)  # A new process
    savings.add(1000, 100)
    assert savings.total() == 1790
    assert savings.path().read_text() == "1000 100\n50 60\n1000 100\n"


def test_a_total_is_never_negative():
    savings.add(10, 30)
    assert savings.total() == 0


def test_a_damaged_file_loses_only_its_broken_lines():
    savings.add(500, 100)
    with savings.path().open("ab") as file:
        file.write("12\nabc 5\n\xff\xfe \n-5 1\n²  1\n".encode("latin-1"))
    savings.add(300, 100)
    assert savings.total() == 600


def test_trouble_with_the_file_is_silent(monkeypatch, tmp_path):
    (tmp_path / "file").write_text("")
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path / "file"))
    savings.add(500, 100)
    savings.add("many", None)
    assert savings.total() == 0


def test_programs_can_count_at_the_same_time():
    with ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda n: savings.add(1000 + n, n), range(400)))
    assert savings.total() == 400_000


def test_copies_for_ai_count(monkeypatch, capsys):
    monkeypatch.setattr("pyperclip.copy", lambda text: None)
    assert cli.main(["--demo", "--budget", "120"]) == 0
    assert savings.total() == 0, "text on the screen is not a copy for AI"
    assert cli.main(["--demo", "--budget", "120", "--copy", "--json"]) == 0
    stats = json.loads(capsys.readouterr().out.splitlines()[-1])["stats"]
    assert savings.total() == stats["before"] - stats["after"] > 0


def test_a_failed_copy_does_not_count(monkeypatch):
    def broken(text):
        raise RuntimeError

    monkeypatch.setattr("pyperclip.copy", broken)
    assert cli.main(["--demo", "--budget", "120", "--copy"]) == 1
    assert savings.total() == 0


def test_the_terminal_reader_counts(monkeypatch):
    monkeypatch.setattr("pyperclip.copy", lambda text: None)
    app = EyeApp(Session(budget=120), lang="en")

    async def exercise():
        async with app.run_test() as p:
            app.session.command("/demo")
            app.reveal()
            await p.pause()
            app.action_copy()
            app.action_copy()

    asyncio.run(exercise())
    stats = app.session.current.report.stats
    assert savings.total() == stats["before"] - stats["after"] > 0


def test_answers_over_mcp_count(monkeypatch):
    page = Document(
        "Page", "https://x.example/", "page", ["Tea needs hot water."] + ["Filler."] * 400
    )
    monkeypatch.setattr(server.engine, "lookup", lambda *a, **k: server.engine.View([page], "tea"))
    server.invoke("eye_read", {"url": page.url, "focus": "tea"}, {})
    assert savings.total() > 700
