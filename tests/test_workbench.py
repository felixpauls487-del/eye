import asyncio
import os
import subprocess
import sys
import threading

import pytest

from eye import agents, engine
from eye.net import EyeError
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


def test_each_mode_shows_its_own_parts(monkeypatch):
    hits = [Document("One", "https://example.org/", "web", ["Text"])]
    monkeypatch.setattr(engine, "search", lambda query, source, limit: (hits, []))

    async def exercise():
        app = EyeApp(lang="en")
        async with app.run_test(size=(80, 30)) as p:

            async def shown():
                await app.workers.wait_for_complete()
                await p.pause()
                parts = ("logo", "query", "secret", "choices", "reader", "meter", "slider")
                return app.mode, [name for name in parts if app.query_one("#" + name).display]

            assert await shown() == ("home", ["logo", "query", "choices"])
            await submit(p, "/demo")
            assert await shown() == ("read", ["query", "reader", "meter", "slider"])
            await submit(p, "sqlite")
            assert await shown() == ("results", ["query", "choices", "meter"])
            app.line.value = "/"
            assert await shown() == ("menu", ["query", "choices"])
            app.line.value = "/file "
            assert await shown() == ("results", ["query", "choices", "meter"])
            await p.press("f5")
            assert await shown() == ("key", ["secret", "reader"])
            await p.press("escape")
            await submit(p, "/ask Why?")
            assert await shown() == ("confirm", ["query", "reader"])
            await p.press("escape")
            await submit(p, "/chat")
            assert await shown() == ("chat", ["query", "reader", "meter"])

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


def test_session_key_is_separate_and_masked(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY")

    async def exercise():
        app = EyeApp(lang="ru", chat=True)
        async with app.run_test(size=(49, 15)) as p:
            app.action_fill("черновик")
            await p.press("f5")
            assert app.mode == "key" and app.secret.has_focus and app.secret.password
            app.secret.value = "masked-secret"
            await p.pause()
            assert "masked-secret" not in app.export_screenshot()
            await p.press("f6", "enter")
            assert app.desk.agent.key_status == "session"
            assert app.line.value == "черновик" and not app.secret.value
            await p.press("enter")
            assert app.pending and "masked-secret" not in app.pending.preview()
            await p.press("escape", "escape")
            await submit(p, "/model alternate")
            assert app.desk.agent.credential() == "masked-secret"
            await submit(p, "/agent claude")
            assert app.desk.agent.credential() != "masked-secret"
            await submit(p, "/agent openai")
            await submit(p, "/key clear")
            assert app.desk.agent.key_status == "missing"
            await submit(p, "/key")
            app.secret.value = "cancelled"
            await p.press("escape")
            assert not app.secret.value and not app.desk.agent.ready and app.mode == "chat"

    asyncio.run(exercise())


def test_chat_transcript_and_draft_recovery(monkeypatch, tmp_path):
    sent = []

    def answer(request):
        sent.append(request)
        if len(sent) == 1:
            raise EyeError("HTTP 429")
        return "line\n" * 18 + "[red]literal[/red]"

    monkeypatch.setattr(agents, "send", answer)

    async def exercise():
        app = EyeApp(lang="en")
        async with app.run_test(size=(96, 29)) as p:
            await submit(p, "/demo")
            before = app.current
            await submit(p, "/chat")
            await submit(p, "What about this?")
            assert app.mode == "confirm" and not app.pending.context
            await p.press("ctrl+g")
            await app.workers.wait_for_complete()
            await p.pause()
            assert app.line.value == "What about this?" and not app.desk.dialogue
            assert "HTTP 429" in str(app.query_one("#notice").content)
            await p.press("enter", "ctrl+g")
            await app.workers.wait_for_complete()
            await p.resize_terminal(47, 15)
            await p.pause()
            assert app.mode == "chat" and app.current is before
            assert app.reader.scroll_y == app.reader.max_scroll_y > 0
            assert app.line.region.y >= app.reader.region.bottom
            assert "[red]literal[/red]" in app.query_one("#article").content.plain
            await p.press("pageup")
            assert app.reader.scroll_y < app.reader.max_scroll_y
            target = tmp_path / "reply.txt"
            await submit(p, f"/save {target}")
            assert target.read_text(encoding="utf-8") == app.desk.dialogue[-1][1]
            await submit(p, "/reset")
            assert not app.desk.dialogue
            await p.press("escape")
            assert app.mode == "read" and app.current is before

    asyncio.run(exercise())


def test_leaving_does_not_wait_for_a_page(tmp_path):
    script = """
import time
from concurrent.futures import ThreadPoolExecutor
from eye.tui import EyeApp

def slow():
    with ThreadPoolExecutor() as pool:  # As reading several pages does
        return pool.submit(time.sleep, 30).result()

async def leave(pilot):
    await pilot.pause(0.3)
    await pilot.press("ctrl+q")

app = EyeApp(lang="en", initial=slow)
run = app.run
app.run = lambda: run(headless=True, auto_pilot=leave)
getattr(app, "start", app.run)()
"""
    env = {**os.environ, "EYE_STATE_DIR": str(tmp_path)}
    done = subprocess.run(
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, timeout=15
    )
    assert done.returncode == 0 and not done.stderr


def test_stop_waiting_discards_late_reply(monkeypatch):
    started, release = threading.Event(), threading.Event()

    def slow(request):
        started.set()
        assert release.wait(8)
        return "late reply"

    monkeypatch.setattr(agents, "send", slow)

    async def exercise():
        app = EyeApp(lang="en", chat=True)
        async with app.run_test() as p:
            try:
                await submit(p, "retain me")
                await p.press("ctrl+g")
                assert await asyncio.to_thread(started.wait, 3)
                await p.press("escape")
                assert app.line.value == "retain me" and not app.pending and not app.busy
            finally:
                release.set()
            await app.workers.wait_for_complete()
            assert not app.desk.dialogue and app.current is None
            assert "late reply" not in app.query_one("#article").content.plain

    asyncio.run(exercise())


@pytest.mark.parametrize(
    ("lang", "unknown", "failed", "partial"),
    [
        (
            "ru",
            "Нет такой команды. Введите /help",
            "example.org ответил ошибкой HTTP 404",
            "источник 2: Слишком много перенаправлений",
        ),
        (
            "en",
            "Unknown command. Type /help",
            "example.org returned HTTP 404",
            "source 2: Too many redirects",
        ),
    ],
)
def test_errors_follow_the_language(monkeypatch, lang, unknown, failed, partial):
    def lookup(items, **options):
        if items == ["broken"]:
            raise EyeError("example.org returned HTTP 404")
        doc = Document("Page", "https://example.org/", "page", ["Text"])
        return engine.View([doc], warnings=["source 2: Too many redirects"])

    monkeypatch.setattr(engine, "lookup", lookup)

    async def exercise():
        app = EyeApp(lang=lang)

        def shown():
            return str(app.query_one("#notice").content)

        async with app.run_test(size=(98, 28)) as p:
            await submit(p, "/nope")
            assert shown() == unknown
            await submit(p, "broken")
            assert shown() == failed
            await submit(p, "works")
            assert shown() == partial and app.current.report.docs

    asyncio.run(exercise())


def test_russian_startup_and_budget_errors(monkeypatch, tmp_path):
    broken = tmp_path / "agents.json"
    broken.write_text("{", encoding="utf-8")
    monkeypatch.setenv("EYE_AGENTS_FILE", str(broken))

    async def exercise():
        app = EyeApp(lang="ru")

        def shown():
            return str(app.query_one("#notice").content)

        async with app.run_test(size=(98, 28)) as p:
            await p.pause()
            assert shown().startswith("Ошибка в agents.json")
            await submit(p, "/model ")
            assert shown() == "/model ИМЯ"
            await submit(p, "/demo")
            await submit(p, "/budget 12")
            assert shown() == "В такой объём не помещается даже одна цитата. Выберите больше текста"

    asyncio.run(exercise())
