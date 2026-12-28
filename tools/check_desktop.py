"""Exercise the installed desktop offscreen in CI. No live network, clipboard or user files."""

import json
import os
import runpy
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QTextLayout
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from eye import (
    __version__,
    _native,
    agents,
    cache,
    clients,
    desktop_connect,
    desktop_intro,
    desktop_sounds,
    desktop_sources,
    engine,
    phrases,
    savings,
    search,
)
from eye.changes import Review, load
from eye.desktop_widgets import fenced
from eye.intake import Source
from eye.net import EyeError
from eye.read import Document, read_file
from eye.window import Window, source_values

WEB = "https://example.org/"


def settle(app, window):
    until = time.monotonic() + 35
    while time.monotonic() < until:
        app.processEvents()
        if window.idle:
            return
        time.sleep(0.01)
    raise TimeoutError(window.warning.text())


def wait(app, window):
    settle(app, window)
    assert window.report is not None, window.warning.text()
    return window.report


def check_glyphs(widget):
    # Validate shaped output including Qt's fallback fonts. The primary
    # font alone does not determine what a reader sees on screen.
    text = "Eye В буфер для ИИ"
    layout = QTextLayout(text, widget.font())
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(1000)
    layout.endLayout()
    runs = layout.glyphRuns()
    glyphs = [glyph for run in runs for glyph in run.glyphIndexes()]
    print("Desktop fonts", [(run.rawFont().familyName(), list(run.glyphIndexes())) for run in runs])
    assert len(glyphs) >= len(text.replace(" ", "")) and all(glyphs), glyphs


def fake_search(query, source, limit):
    assert (query, source, limit) == ("sqlite search", "wiki", 5)
    hits = [
        Document("First <b>hit</b>", WEB + "one", "wiki", ["Snippet about sqlite"]),
        Document("Second hit", WEB + "two", "wiki", ["Another snippet"]),
        Document("Broken hit", WEB + "broken", "wiki", ["Kept snippet"]),
    ]
    return hits, ["web: no results. Using Wikipedia, GitHub, Hacker News and Wiby"]


def fake_read(url, pages=None):
    if url.endswith("broken"):
        raise EyeError("example.org returned HTTP 404")
    if url.endswith("long.pdf") and pages != (2, 3):
        raise EyeError("PDF has 214 pages. Select up to 60 with --pages 1-60")
    name = url.rsplit("/", 1)[-1]
    links = [("Runners guide", WEB + "runners"), ("Streams guide", WEB + "streams")]
    return Document(name, url, "page", [f"Text of {name} about sqlite search"], links)


def check_files(root, app, window):
    window.close_all()
    window.presets.buttons["full"].click()
    first = root / "example file.txt"
    first.write_text("\n".join(f"Line {n} about water" for n in range(1500)), encoding="utf-8")
    pdf = root / "guide.pdf"
    # A headless Qt paint device can rasterize glyphs. Reuse the reader's
    # PDF fixture with an explicit PDF text stream independent of OS fonts.
    make_pdf = runpy.run_path(str(Path(__file__).resolve().parents[1] / "tests/test_reader.py"))[
        "make_pdf"
    ]
    pdf.write_bytes(make_pdf("Local PDF fixture").getvalue())
    assert read_file(pdf).blocks == ["[p.1] Local PDF fixture"]
    mime = QMimeData()
    mime.setText("https://example.org/a\nhttps://example.org/b")
    assert source_values(mime) == mime.text().split()
    mime.setUrls([QUrl.fromLocalFile(str(value)) for value in (first, pdf)])
    event = QDropEvent(
        QPointF(100, 80),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(event)
    assert event.isAccepted(), window.warning.text()
    both = wait(app, window)
    page = window.pages["read"]
    assert len(both.docs) == 2 and "[p.1] Local PDF fixture" in both.text, window.warning.text()
    assert window.page == "read" and not page.view.buttons["changes"].isEnabled()
    window.select(0)
    window.presets.buttons[2000].click()
    small = wait(app, window)
    assert small.stats["after"] <= 2000
    window.slider.setValue(8000)
    assert not page.copy.isEnabled()
    large = wait(app, window)
    assert small.stats["after"] < large.stats["after"] <= 8000
    window.presets.buttons["auto"].click()
    auto = wait(app, window)
    assert window.value.text() == "Авто" and auto == window.view.preview(None)
    window.slider.setValue(1800)
    window.slider.setValue(320)
    window.focus_field.setText("Line 1193")
    final = wait(app, window)
    assert final.stats["after"] <= 320 and "1193" in final.text
    page.copy.click()
    assert app.clipboard().text() == final.text
    window.find()
    page.needle.setText("line 1193")
    assert len(window.preview.hits) == 1 and page.hits.text() == "1 / 1"
    window.escape()
    assert page.finder.isHidden() and not window.preview.hits

    # Snapshots. Only an explicit click on a complete comparison writes one.
    page.view.buttons["changes"].click()
    assert wait(app, window).stats["change"] == "baseline"
    path = window.view.baseline_path
    assert not path.exists()
    page.accept.click()
    wait(app, window)
    before = load(path)
    first.write_text("Only this line remains.")
    page.view.buttons["changes"].click()
    wait(app, window)
    page.reload.click()
    preview = wait(app, window)
    assert preview.stats["omitted_changes"] and not page.accept.isEnabled()
    assert "Часть изменений скрыта" in window.warning.text()
    assert load(path) == before
    window.presets.buttons["full"].click()
    assert wait(app, window).stats["removed"] == 1500
    page.accept.click()
    wait(app, window)
    assert load(path)[-1] == "Only this line remains."

    # A failed reload keeps the last loaded text and says that it is not fresh.
    moved = pdf.rename(root / "moved.pdf")
    page.reload.click()
    assert wait(app, window).docs[0].title == first.name
    assert [item.origin for item in window.items] == [first, pdf] and window.selected == 0
    assert "guide.pdf: Файл не найден" in window.warning.text(), window.warning.text()
    window.select(1)
    assert "[p.1] Local PDF fixture" in wait(app, window).text
    window.show_changes()
    wait(app, window)
    assert window.meta.text() == "Источник не обновлён" and not page.accept.isEnabled()
    moved.rename(pdf)
    page.reload.click()
    wait(app, window)
    assert len(window.items) == 2 and window.selected == 1 and not window.warning.text()
    assert isinstance(window.view, Review) and page.accept.isEnabled()
    window.close_source(0)
    assert wait(app, window).docs[0].source == "pdf"
    window.back()
    assert len(wait(app, window).docs) == 1 and len(window.items) == 2
    target = root / "report.json"
    window.write(target, window.report.text)
    saved = json.loads(target.read_text(encoding="utf-8"))
    assert saved["text"] == window.report.text and saved["stats"] == window.report.stats
    (root / "notes.md").write_text("keep")
    window.write(root / "notes", "new")
    assert (root / "notes.md").read_text() == "keep" and "FileExistsError" in window.warning.text()
    window.close_all()
    window.query.setText(f'"{first}" {pdf}')
    window.submit()
    assert len(wait(app, window).docs) == 2


def check_search(app, window):
    engine.search, engine.read = fake_search, fake_read
    window.close_all()
    window.presets.buttons[2000].click()
    window.set_source("wiki")
    window.query.setText("sqlite search")
    QTest.keyClick(window.query, Qt.Key.Key_Return)
    assert window.busy and window.halt.isVisibleTo(window)
    settle(app, window)
    results = window.pages["search"]
    assert window.page == "search" and results.list.count() == 3
    assert "ничего не найдено. Ищу в Википедии" in window.warning.text()
    QTest.keyClick(results.list, Qt.Key.Key_Space)
    results.list.setCurrentRow(2)
    QTest.keyClick(results.list, Qt.Key.Key_Space)
    results.open.click()
    report = wait(app, window)
    # A page that fails to open keeps its search snippet, as in the terminal.
    assert [doc.title for doc in report.docs] == ["one", "Broken hit"]
    assert "Kept snippet" in report.text and "оставлено описание" in window.warning.text()
    assert window.focus_field.text() == "sqlite search"
    window.select(0)
    wait(app, window)
    window.show_links()
    assert results.list.count() == 2 and window.hits_kind == "links"
    results.filter.setText("streams")
    assert [doc.url for doc in results.list.chosen()] == [WEB + "streams"]
    results.more.click()
    wait(app, window)
    assert [item.origin for item in window.items][-1] == WEB + "streams"
    window.back()
    assert window.page == "search" and results.list.count() == 2
    window.back()
    settle(app, window)
    assert window.page == "read" and len(window.items) == 2
    window.back()
    assert window.page == "search" and window.hits_title == "sqlite search"
    window.forward()
    settle(app, window)
    assert window.page == "read" and len(window.items) == 2

    # A long PDF explains the limit and offers a page range.
    window.query.setText(WEB + "long.pdf")
    window.submit()
    settle(app, window)
    assert "страниц: 214" in window.warning.text() and "--" not in window.warning.text()
    assert window.fix.isVisibleTo(window)
    window.fix.click()
    sheet = window.overlay.sheet
    sheet.pages.setText("2-3")
    sheet.accept()
    wait(app, window)
    assert window.items[-1].source == Source(WEB + "long.pdf", "2-3")
    window.query.setText("gh:owner/repo r:Python")
    window.submit()
    settle(app, window)
    assert [item.origin for item in window.items][-2:] == ["gh:owner/repo", "r:Python"]
    window.query.setText(WEB + "sixth")
    window.submit()
    assert "Открыто пять источников" in window.warning.text()

    # Stopping a read ignores its late result.
    window.close_all()
    engine.read = lambda url, pages: (time.sleep(0.4), fake_read(url, pages))[1]
    window.query.setText(WEB + "slow")
    window.submit()
    window.escape()
    settle(app, window)
    time.sleep(0.5)
    app.processEvents()
    assert not window.items and not window.busy
    engine.read = fake_read

    # Words after a documentation site list its pages, and become their focus.
    load = engine.llms.load
    pages = engine.llms.entries("- [Hooks](/hooks.md)\n- [State](/state.md)", WEB + "llms.txt")
    engine.llms.load = lambda url, above=True: engine.llms.Index("Docs", url, "", pages)
    window.query.setText("docs:example.org hooks")
    window.submit()
    settle(app, window)
    assert window.hits_kind == "search" and window.hits.focus == "hooks"
    assert [doc.url for doc in window.hits.docs] == [WEB + "hooks.md"]
    engine.llms.load = load


def check_agents(app, window):
    window.query.setText(WEB + "article")
    window.submit()
    report = wait(app, window)
    window.pin()
    desk = window.pages["desk"]
    assert window.desk.pins == [report.text.strip()]
    window.go("desk")
    desk.note.setPlainText("Короткий ответ")
    QTest.keyClick(desk.note, Qt.Key.Key_Return)
    assert window.desk.pins[-1] == "Короткий ответ" and not desk.note.toPlainText()
    window.drop_pin(1)
    window.toast.act()
    assert window.desk.pins[-1] == "Короткий ответ"
    desk.task.setPlainText("Сравни версии")
    desk.build.click()
    window.copy()
    assert app.clipboard().text().startswith("## Задача\nСравни версии")
    assert WEB + "article" in app.clipboard().text()

    page = window.pages["ai"]
    sent = []

    def send(request):
        sent.append(request)
        if len(sent) == 1:
            raise EyeError("openai · HTTP 401 · check API key")
        return "# Итог\nОтвет <img src=x>"

    agents.send = send
    window.go("ai")
    page.text.setPlainText("Что нового?")
    window.prepare_text()
    assert window.pending is None  # No model yet.
    page.model.setText("test-model")
    window.prepare_text()
    sheet = window.overlay.sheet
    assert window.pending is None and sheet.input.echoMode() == sheet.input.EchoMode.Password
    sheet.input.setText("secret-key")
    sheet.accept()
    assert window.desk.agent.key_status == "session" and window.overlay.sheet is None
    window.prepare_text()
    app.processEvents()
    review = page.request.toPlainText()
    assert "Что нового?" in review and WEB + "article" in review and "secret-key" not in review
    # The Enter that opened the review must not send it.
    QTest.keyClick(app.focusWidget(), Qt.Key.Key_Return)
    window.escape()
    assert not sent and window.pending is None and page.text.toPlainText() == "Что нового?"
    window.prepare_text()
    window.send()
    settle(app, window)
    assert len(sent) == 1 and "проверьте ключ" in window.warning.text()
    assert page.text.toPlainText() == "Что нового?" and not window.transcript()
    window.prepare_text()
    window.send()
    settle(app, window)
    assert window.transcript()[0][:2] == ("Что нового?", "# Итог\nОтвет <img src=x>")
    assert not window.desk.dialogue and not page.text.toPlainText()
    window.set_kind("chat")
    page.text.setPlainText("Продолжай")
    window.prepare_text()
    window.send()
    settle(app, window)
    assert len(window.desk.dialogue) == 1 and "1 / 3" in page.context.text()
    window.copy_reply(0)
    assert app.clipboard().text() == "# Итог\nОтвет <img src=x>"
    window.pin_reply(0)
    assert len(window.desk.pins) == 3
    page.quick[0].click()
    assert "сводку" in window.pending.question
    window.escape()
    window.clear_key()
    assert window.desk.agent.key_status != "session"
    window.reset_dialogue()
    assert not window.transcript() and not window.desk.dialogue


def check_connect(root, app, window):
    """Settings connect AI programs, and the start page shows what the top bar understands."""
    asked = []
    folder = str(root / "my project")

    def setup(name, dry_run=False, folder=None):
        asked.append((name, dry_run, folder))
        if name == "claude-code":
            raise EyeError("Claude Code is not on PATH. Install it, then run: claude mcp add eye")
        return '{"mcpServers": {}}' if dry_run else "Connected"

    clients.setup = setup
    clients.linked = lambda name: name == "claude-code"
    desktop_connect.QFileDialog.getExistingDirectory = lambda *args: folder
    window.go("settings")
    page = window.pages["settings"]
    assert [button.text() for button in page.links.values()] == [
        "Подключено",
        "Подключить",
        "Выбрать папку",
    ]
    for button in (
        page.entry,
        page.links["cursor"],
        page.links["vscode"],
        page.links["claude-code"],
    ):
        button.click()
        settle(app, window)
    assert asked == [
        ("cursor", True, None),
        ("cursor", False, None),
        ("vscode", False, folder),
        ("claude-code", False, None),
    ]
    assert app.clipboard().text() == '{"mcpServers": {}}'
    assert {button.text() for button in page.links.values()} == {"Подключено"}
    assert "Установите его" in window.warning.text() and "--" not in window.warning.text()

    # Copies of pages are shown with their size and can be deleted.
    cache.turn(True)
    cache.save(WEB, WEB, "text " * 40000, "text/plain")
    window.go("settings")
    page.sync()
    assert page.copies.isEnabled() and "0,2 МБ" in page.copies.text()
    page.copies.click()
    assert not page.copies.isEnabled() and not cache.size()

    window.home()
    window.pages["search"].samples[0].click()
    assert window.query.text() == "docs:react.dev hooks" and window.query.completer() is None
    # Known sites appear after docs: and never for an ordinary query.
    window.begin("docs:reac")
    assert window.sites.model().stringList() == ["docs:react.dev"]
    window.sites.activated.emit("docs:react.dev")
    app.processEvents()
    assert window.query.text() == "docs:react.dev "
    window.offer_sites("docs of react")
    assert window.query.completer() is None
    window.open_palette("документации")
    sheet = window.overlay.sheet
    assert sheet.list.count() == 1
    sheet.run()
    assert window.query.text() == "docs:" and window.sites.model().rowCount() > 20
    window.sites.popup().hide()
    window.query.clear()


def check_shell(root, app, window):
    window.open_palette("/links")
    sheet = window.overlay.sheet
    assert sheet.list.count() == 1
    sheet.run()
    assert window.page == "search" and window.hits_kind == "links"
    window.query.setText("/desk")
    window.submit()
    assert window.overlay.sheet is not None
    window.overlay.sheet.run()
    assert window.page == "desk"
    window.set_language("en")
    assert window.pages["read"].copy.text() == "Copy for AI"
    window.set_theme("light")
    window.set_limit(7)
    for page in ("search", "read", "desk", "ai", "settings"):
        window.nav[page].click()
        app.processEvents()
        assert window.page == page
    again = Window()
    assert (again.ru, again.theme, again.limit) == (False, "light", 7)
    again.close()
    window.set_language("ru")

    # Web text never becomes markup, not even in a tooltip.
    window.items = [
        window.items[0].__class__(Source(WEB), Document("<img src=x>", WEB, "page", ["Text"]))
    ]
    window.select(0)
    wait(app, window)
    tabs = [w for w in window.findChildren(QPushButton) if w.toolTip()]
    assert not any("<img" in w.toolTip() for w in tabs)
    assert "<img src=x>" in window.preview.toPlainText()

    # A large document arrives in small steps while the window keeps answering.
    big = root / "big.txt"
    big.write_text("\n".join(f"Line {n} about water" for n in range(60000)), encoding="utf-8")
    window.close_all()
    window.presets.buttons["full"].click()
    window.add([str(big)])
    longest = 0
    until = time.monotonic() + 60
    while time.monotonic() < until and not (window.report and window.idle):
        started = time.monotonic()
        app.processEvents()
        longest = max(longest, time.monotonic() - started)
        time.sleep(0.001)
    assert window.preview.document().blockCount() > 60000
    print(f"Longest pause with a large document: {longest:.2f} s")


def check_sounds(app, window):
    """Only real clicks tick, only while the sound is on, and the choice is kept."""
    played = []
    speaker, available = window.sounds.speaker, desktop_sounds.Sounds.available
    window.sounds.speaker = SimpleNamespace(
        open=lambda: None, close=lambda: None, stop=lambda: None, play=played.append
    )
    desktop_sounds.Sounds.available = True

    def click(button):
        before = len(played)
        QTest.mouseClick(button, Qt.MouseButton.LeftButton)
        return len(played) - before

    try:
        window.go("settings")
        page = window.pages["settings"]
        assert not window.sounds.on and click(window.nav["desk"]) == 0
        page.sounds.buttons[True].click()
        assert window.sounds.on and window.saved()["sounds"] is True
        assert page.sounds.buttons[True].isChecked(), "the switch must show its new state"
        assert len(played) == 1
        assert click(window.nav["search"]) == 1 and window.page == "search"
        for action in (QTest.mousePress, QTest.mouseRelease, QTest.mouseDClick, QTest.mouseRelease):
            action(window.nav["search"], Qt.MouseButton.LeftButton)
        assert len(played) == 4  # Two quick clicks
        window.nav["ai"].setEnabled(False)
        assert click(window.nav["ai"]) == 0
        window.nav["ai"].setEnabled(True)
        window.nav["ai"].click()  # A shortcut or the keyboard stays silent.
        assert len(played) == 4
        page.sounds.buttons[False].click()
        assert not window.saved()["sounds"] and page.sounds.buttons[False].isChecked()
        assert click(window.nav["search"]) == 0
        window.sounds.wake()
        assert set(played) == {desktop_sounds.tick()}
    finally:
        window.sounds.speaker, desktop_sounds.Sounds.available = speaker, available


def check_simple(app, window):
    """Newcomers start with three choices and plain words. Experts keep the exact controls."""
    start, read = window.pages["search"], window.pages["read"]
    settings = window.pages["settings"]
    window.close_all()
    window.set_budget(2000)
    window.home()
    assert not window.expert and start.stack.currentWidget() is start.simple
    assert "вопрос" in window.query.placeholderText()
    window.query.setText("old text")
    find, shorten, connect = start.choices
    find.click()
    assert not window.query.text() and "Enter" in window.toast.text.text()
    start.examples[0].click()
    assert window.query.text() == "что такое API"
    window.set_language("en")
    start.examples[0].click()
    assert window.query.text() == "what is an API"
    window.set_language("ru")
    window.query.clear()

    connect.click()
    app.processEvents()
    app.processEvents()
    assert window.page == "settings" and settings.area.verticalScrollBar().value() > 0
    window.home()

    # The sheet takes an address without its beginning and explains what is not a link.
    shorten.click()
    sheet = window.overlay.sheet
    assert not sheet.open.isEnabled()
    for text in ("как центрировать div", "привет", "javascript:alert(1)", "file:///etc/passwd"):
        sheet.link.setText(text)
        sheet.accept()
        assert window.overlay.sheet is sheet and "не ссылка" in sheet.problem.text(), text
    sheet.link.setText("example.org/article")
    assert not sheet.problem.text()
    QTest.keyClick(sheet.link, Qt.Key.Key_Return)
    report = wait(app, window)
    assert window.overlay.sheet is None and window.items[0].source == Source(WEB + "article")

    # Amounts in words stand for budgets, and the size is given without tokens.
    window.go("read")
    assert read.amounts.isVisibleTo(window) and not read.slider.isVisibleTo(window)
    assert read.amounts.value == "medium" and window.meta.text() == "Весь текст"
    read.copy.click()
    assert app.clipboard().text() == report.text and "ChatGPT" in window.toast.text.text()
    for name, budget in (("short", 500), ("long", 8000), ("medium", 2000)):
        read.amounts.buttons[name].click()
        assert wait(app, window).stats["budget"] == budget and read.amounts.value == name
    window.nudge(1)
    assert wait(app, window).stats["budget"] == 8000
    window.nudge(1)
    wait(app, window)
    assert window.full and read.amounts.value == "full"
    window.nudge(1)
    assert window.full
    window.demo()
    wait(app, window)
    assert window.meta.text() == "Короче на 48%" and "233" in window.meta.toolTip()

    settings.mode.buttons[True].click()
    assert window.saved()["expert"] is True and settings.mode.value is True
    assert read.slider.isVisibleTo(read) and not read.amounts.isVisibleTo(read)
    assert "233" in window.meta.text() and "docs:" in window.query.placeholderText()
    window.close_all()
    window.home()
    assert start.stack.currentWidget() is start.expert
    again = Window()
    assert again.expert
    again.close()
    window.open_palette("простой вид")
    window.overlay.sheet.run()
    assert not window.expert and start.stack.currentWidget() is start.simple


def check_intro(app):
    """The number follows finished work, then the eye opens over the finished window."""
    seen = []
    window = Window("ru", seen.append)
    assert seen == sorted(seen) and len(seen) > 5 and seen[-1] < 1

    sleep = desktop_intro.Sleep(window.colors)
    # The check of the packaged app waits for the title of the main window.
    assert sleep.windowTitle() != window.windowTitle()
    sleep.show()
    sleep.done = 0.3
    until = time.monotonic() + 5
    sleep.wait(lambda: sleep.shown >= 0.3 or time.monotonic() > until)
    assert sleep.shown == 0.3
    started = time.monotonic()
    desktop_intro.load(sleep)
    assert sleep.done == 0.6 and time.monotonic() - started < 10
    parts, desktop_intro.PARTS = desktop_intro.PARTS, ("missing",)
    try:
        desktop_intro.load(sleep)
    except ImportError:
        pass
    else:
        raise AssertionError("a failed import must stop the start")
    finally:
        desktop_intro.PARTS = parts
    sleep.close()
    sleep.wait(lambda: False)  # A closed window ends the wait.

    window.show()
    logo = window.pages["search"].logos[0]
    wake = desktop_intro.Wake(window, logo)
    for now in (0, 0.2, 0.5, 0.75, 1, desktop_intro.WAVE[1]):
        wake.now = now
        assert not wake.grab().isNull()
    # At the end only the window itself is left.
    assert wake.grab().toImage().pixelColor(5, 5) == window.grab().toImage().pixelColor(5, 5)
    QTest.mouseClick(wake, Qt.MouseButton.LeftButton)
    assert wake.isHidden() and not wake.timer.isActive()
    # The sound belongs to the opening eye. It plays once, and a click ends both.
    heard = []
    window.sounds = SimpleNamespace(
        wake=lambda: heard.append("wake"), hush=lambda: heard.append("hush"), turn=lambda on: None
    )
    wake = desktop_intro.Wake(window, logo)
    wake.tick()
    wake.tick()
    QTest.mouseClick(wake, Qt.MouseButton.LeftButton)
    assert heard == ["wake", "hush"]
    wake = desktop_intro.Wake(window, logo)
    until = time.monotonic() + 5
    while wake.timer.isActive() and time.monotonic() < until:
        app.processEvents()
        time.sleep(0.005)
    assert wake.isHidden() and heard == ["wake", "hush", "wake"]
    window.close()
    sound = memoryview(desktop_sounds.chime()).cast("h")
    assert 3000 < max(sound) < 12000 and abs(sound[0]) < 50 and abs(sound[-1]) < 50


def check_whole_web(app, window):
    """No search goes to Keenable before a person has seen the text and clicked the button."""
    page = window.pages["settings"]
    found, asked = engine.search, []

    def look(query, source, limit):
        asked.append((query, source, search.agreed()))
        used = "Using Keenable" if search.agreed() else f"{search.OWN}. {search.OFFER}"
        return [Document("Bread", WEB + "bread", "web", ["How to bake"])], [
            f"web: DuckDuckGo unavailable. {used}"
        ]

    engine.search = look
    try:
        search.agree(False)
        window.set_source("auto")
        window.query.setText("bake bread")
        window.submit()
        settle(app, window)
        assert window.widen.isVisibleTo(window) and "--" not in window.warning.text()
        window.widen.click()
        sheet = window.overlay.sheet
        shown = " ".join(part.text() for part in sheet.findChildren(QLabel))
        assert all(text in shown for text in phrases.about_keenable(True))
        # Enter, Esc and Not now all leave it off.
        QTest.keyClick(app.focusWidget(), Qt.Key.Key_Return)
        assert not search.agreed()
        window.escape()
        window.widen.click()
        window.overlay.sheet.cancel.click()
        assert window.overlay.sheet is None and not search.agreed() and len(asked) == 1

        window.set_source("wiki")
        window.widen.click()
        window.overlay.sheet.agree.click()
        settle(app, window)
        assert search.agreed() and asked[1:] == [("bake bread", "auto", True)]
        assert not window.widen.isVisibleTo(window)

        window.go("settings")
        assert page.whole.value is True
        page.whole.buttons[False].click()
        assert not search.agreed() and page.whole.value is False
        page.whole.buttons[True].click()
        assert page.whole.value is False, "the switch waits for the answer"
        assert not search.agreed()
        window.overlay.sheet.agree.click()
        assert search.agreed() and page.whole.value is True
        assert page.whole.buttons[True].isChecked() and len(asked) == 2

        save, desktop_sources.agree = desktop_sources.agree, refuse
        page.whole.buttons[False].click()
        desktop_sources.agree = save
        assert page.whole.value is True and "выбор" in window.warning.text()
        window.dismiss_trouble()
    finally:
        search.agree(False)
        engine.search = found


def refuse(on):
    raise EyeError("Cannot save the choice. Check EYE_STATE_DIR")


def check_total(app, window):
    """The start page shows what copying for AI has saved, and only that."""
    start, read = window.pages["search"], window.pages["read"]
    savings.path().unlink(missing_ok=True)
    window.close_all()
    window.home()
    assert not any(part.isVisibleTo(start) for part in start.totals)
    window.demo()
    wait(app, window)
    read.copy.click()
    assert savings.total() == 0, "the sample does not count"

    engine.read = lambda url, pages: Document("Long", url, "page", ["Some words here. "] * 900)
    window.close_all()
    window.query.setText(WEB + "long")
    window.submit()
    wait(app, window)
    read.amounts.buttons["short"].click()
    stats = wait(app, window).stats
    window.pin()
    assert savings.total() == 0, "only a copy goes to an AI"
    read.copy.click()
    read.copy.click()
    saved = stats["before"] - stats["after"]
    assert saved > 1000 and savings.total() == saved
    window.go("desk")
    window.copy()
    window.home()
    total = start.totals[0]
    assert total.isVisibleTo(window) and total.number.text() == window.num(saved)
    window.set_language("en")
    assert total.number.text() == f"{saved:,}"
    window.set_language("ru")
    engine.read = fake_read


def check_code():
    """Line numbers stand above the code, and the fence itself stays hidden."""
    lines = ["Text", "~~~ L3-4 Client", "def send():", "    pass", "~~~", "~~~", "plain", "~~~"]
    assert list(fenced(lines)) == [
        ("Text", "body"),
        ("L3-4 Client", "place"),
        ("def send():\u2028    pass", "code"),
        ("plain", "code"),
    ]


def test_window(root, app, *, screenshots=False):
    check_code()
    window = Window("ru")
    window.set_theme("dark")
    if screenshots:
        window.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen)
    window.show()

    def capture(name):
        if screenshots:
            app.processEvents()
            pictures = Path("desktop-preview")
            pictures.mkdir(exist_ok=True)
            assert window.grab().save(str(pictures / f"{name}.png"))

    app.processEvents()
    capture("welcome")
    page = window.pages["read"]
    window.demo()
    sample = wait(app, window)
    assert sample.stats["after"] <= 128 and "demo://maps" in sample.text
    page.view.buttons["changes"].click()
    change = wait(app, window)
    assert change.stats["added"] == change.stats["removed"] == 1
    assert "14 days" in window.preview.toPlainText() and not page.accept.isVisibleTo(window)
    capture("changes")
    page.view.buttons["text"].click()
    window.presets.buttons["full"].click()
    assert wait(app, window).stats["saved_pct"] == 0
    assert window.value.text() == "Всё" and window.slider.value() == window.slider.maximum()
    capture("context")
    window.slider.setValue(120)
    assert wait(app, window).stats["after"] <= 120
    assert window.value.text() == "120" and not window.full
    window.demo()
    window.close_all()
    assert window.value.value() == 2000
    window.back()
    wait(app, window)
    if screenshots:
        for name in ("desk", "ai", "settings"):
            window.go(name)
            capture(name)
        window.set_theme("light")
        window.go("read")
        capture("light")
        check_glyphs(page.copy)
        check_glyphs(window.preview)
        window.close()
        print("Verified native desktop rendering and Cyrillic glyphs")
        return
    check_files(root, app, window)
    check_search(app, window)
    check_agents(app, window)
    check_connect(root, app, window)
    check_shell(root, app, window)
    check_simple(app, window)
    check_whole_web(app, window)
    check_total(app, window)
    check_sounds(app, window)
    window.close()
    check_intro(app)
    print(
        "Verified desktop",
        __version__,
        sys.platform,
        "files, budget, snapshots, search, links, history, desk, agents, themes, language, simple view, whole web, saved tokens, sounds, start",
    )


if __name__ == "__main__":
    native = sys.argv[1:] == ["--screenshots"]
    if native:
        assert os.environ.get("GITHUB_ACTIONS") == "true" and sys.platform == "win32"
    else:
        assert os.environ.get("QT_QPA_PLATFORM") == "offscreen"
    assert _native.available()
    with TemporaryDirectory() as temp:
        os.environ["EYE_STATE_DIR"] = temp
        os.environ["EYE_AGENTS_FILE"] = str(Path(temp) / "missing.json")
        for name in ("EYE_AGENT", "EYE_LANG", "OPENAI_MODEL", "OPENAI_API_KEY"):
            os.environ.pop(name, None)
        app = QApplication(["eye-desktop"])
        assert app.platformName() == ("windows" if native else "offscreen")
        app.setStyle("Fusion")
        test_window(Path(temp).resolve(), app, screenshots=native)
