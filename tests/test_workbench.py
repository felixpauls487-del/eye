import asyncio

import pytest

from eye import agents, engine
from eye.read import Document
from eye.tui import EyeApp


@pytest.fixture(autouse=True)
def isolated(monkeypatch, tmp_path):
    monkeypatch.setenv("EYE_AGENTS_FILE", str(tmp_path / "none"))
    monkeypatch.setenv("EYE_AGENT", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "test-only")
    monkeypatch.setenv("OPENAI_MODEL", "test-model")
    monkeypatch.setattr(agents, "send", lambda request: pytest.fail("unexpected send"))


async def submit(pilot, line):
    app = pilot.app
    app.action_fill(line)
    await pilot.pause()
    await pilot.press("enter")
    await app.workers.wait_for_complete()
    await pilot.pause()


def test_workbench(monkeypatch, tmp_path):
    sent = []

    def answer(req):
        sent.append(req)
        return "Line one\nLine two"

    monkeypatch.setattr(agents, "send", answer)

    async def exercise():
        app = EyeApp(lang="en")
        async with app.run_test(size=(98, 28)) as p:
            assert app.mode == "home"
            await p.press("f8", "f1")
            assert app.ru and app.mode == "menu"
            await p.press("escape", "f6")
            assert app.menu[0].label == "openai"
            await p.press("escape")
            await submit(p, "/demo")
            assert "demo://maps" in app.current.report.text
            await submit(p, "/brief")
            assert app.pending.context == app.current.report.text
            await p.press("escape")
            assert not app.pending and not sent
            await submit(p, "/note Weekend plan")
            await submit(p, "/demo")
            await submit(p, "/tasks")
            assert "Weekend plan" in app.pending.context and "maps" not in app.pending.context
            assert not sent
            await p.press("ctrl+g")
            await app.workers.wait_for_complete()
            await p.pause()
            assert len(sent) == 1 and "Line one\nLine two" in app.current.report.text
            await p.press("ctrl+d", "f4")
            assert len(app.desk.pins) == 2 and "Weekend plan" in app.current.report.text
            await submit(p, "/undo")
            assert len(app.desk.pins) == 1
            await submit(p, "/chat")
            await submit(p, "first")
            await p.press("ctrl+g")
            await app.workers.wait_for_complete()
            await submit(p, "second")
            assert app.pending.history == (("first", "Line one\nLine two"),)
            await p.press("escape")
            await submit(p, "/reset")
            assert not app.desk.past
            await submit(p, "/desk")
            target = tmp_path / "notes.md"
            await submit(p, f"/save {target}")
            assert "Weekend plan" in target.read_text(encoding="utf-8")

    asyncio.run(exercise())


def test_selection_reader_and_resize(monkeypatch):
    docs = [
        Document(f"Result {i}", f"https://example.org/{i}", "web", ["snippet"]) for i in range(3)
    ]
    monkeypatch.setattr(engine, "search", lambda *args: (docs, []))
    monkeypatch.setattr(
        engine, "read", lambda url, pages: Document("Title", url, "page", ["needle", "needle"])
    )

    async def exercise():
        app = EyeApp(lang="en")
        async with app.run_test(size=(104, 29)) as p:
            await submit(p, "search")
            assert app.mode == "results" and app.reader.display
            await p.press("space", "down", "space")
            assert app.marked == {1, 3}
            await p.press("enter")
            await app.workers.wait_for_complete()
            assert [d.url for d in app.current.report.docs] == [docs[0].url, docs[2].url]
            await submit(p, "/find needle")
            await p.press("down")
            assert app.hit == 1
            await p.press("escape", "escape")
            await app.workers.wait_for_complete()
            assert app.mode == "results"
            await p.resize_terminal(49, 15)
            await p.pause()
            assert app.options.display and not app.reader.display
            await p.press("a", "space", "b")
            assert app.line.value == "a b"
            await p.press("escape")
            await submit(p, "/forward")
            assert app.mode == "read"
            await submit(p, "/home")
            await submit(p, "/ask hello")
            assert app.pending and not app.pending.context

    asyncio.run(exercise())


def test_local_handoff_without_keys(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")

    async def exercise():
        app = EyeApp(lang="ru")
        async with app.run_test(size=(52, 17)) as p:
            await submit(p, "/demo")
            await p.press("ctrl+d")
            await submit(p, "/note удалить это")
            await submit(p, "/note короткий ответ")
            await submit(p, "/drop 2")
            await submit(p, "/handoff Напиши инструкцию")
            report = app.current.report
            assert report.docs[0].source == "handoff"
            assert "demo://maps" in report.text and "короткий ответ" in report.text
            assert "Напиши инструкцию" in report.text and "удалить это" not in report.text
            assert not app.pending and report.stats["before"] == report.stats["after"]
            await submit(p, "/brief")
            assert not app.pending and app.current.report is report

    asyncio.run(exercise())


def test_cancel_preserves_draft_and_session_model():
    async def exercise():
        app = EyeApp(lang="en")
        async with app.run_test() as p:
            await submit(p, "/agent ollama")
            await submit(p, "/model my-model")
            await submit(p, "/agent openai")
            await submit(p, "/agent ollama")
            await submit(p, "/ask Hello there")
            assert app.pending.agent.model == "my-model"
            await p.press("escape")
            assert not app.pending and app.line.value == "/ask Hello there" and app.line.has_focus

    asyncio.run(exercise())
