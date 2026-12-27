"""Exercise the installed desktop offscreen in CI. No live clipboard or user files."""

import os
import runpy
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent, QTextLayout
from PySide6.QtWidgets import QApplication

from eye import __version__, _native
from eye.changes import load
from eye.read import read_file
from eye.window import Window, source_values


def wait(app, window):
    until = time.monotonic() + 35
    while time.monotonic() < until:
        app.processEvents()
        if (
            window.loading is None
            and window.rendering is None
            and not window.debounce.isActive()
            and not window.queued
        ):
            assert window.report is not None, window.warning.text()
            return window.report
        time.sleep(0.012)
    raise TimeoutError(window.warning.text())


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


def test_window(root, app, *, screenshots=False):
    window = Window("ru")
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
    window.demo_button.click()
    sample = wait(app, window)
    assert sample.stats["after"] <= 128 and "demo://maps" in sample.text
    window.diff.click()
    change = wait(app, window)
    assert change.stats["added"] == change.stats["removed"] == 1
    assert "14 days" in window.preview.toPlainText()
    capture("changes")
    window.context.click()
    window.presets[0].click()
    assert wait(app, window).stats["saved_pct"] == 0
    assert window.value.text() == "Всё" and window.slider.value() == window.slider.maximum()
    capture("context")
    window.slider.setValue(120)
    assert wait(app, window).stats["after"] <= 120
    assert window.value.text() == "120" and not window.full
    if screenshots:
        check_glyphs(window.copy_button)
        check_glyphs(window.preview)
        window.close()
        print("Verified native desktop rendering and Cyrillic glyphs")
        return
    window.clear.click()
    window.presets[0].click()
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
    assert len(both.docs) == 2 and "[p.1] Local PDF fixture" in both.text, window.warning.text()
    assert not window.diff.isEnabled()
    window.select(0)
    window.presets[2000].click()
    small = wait(app, window)
    assert small.stats["after"] <= 2000
    window.slider.setValue(8000)
    assert not window.copy_button.isEnabled()
    large = wait(app, window)
    assert small.stats["after"] < large.stats["after"] <= 8000
    window.slider.setValue(1800)
    window.slider.setValue(320)
    window.focus_field.setText("Line 1193")
    final = wait(app, window)
    assert final.stats["after"] <= 320 and "1193" in final.text
    window.copy_button.click()
    assert app.clipboard().text() == final.text
    window.diff.click()
    assert wait(app, window).stats["change"] == "baseline"
    path = window.view.baseline_path
    assert not path.exists()
    window.accept.click()
    wait(app, window)
    before = load(path)
    first.write_text("Only this line remains.")
    window.diff.click()
    wait(app, window)
    window.reload.click()
    preview = wait(app, window)
    assert preview.stats["omitted_changes"] and not window.accept.isEnabled()
    assert load(path) == before
    window.presets[0].click()
    assert wait(app, window).stats["removed"] == 1500
    window.accept.click()
    wait(app, window)
    assert load(path)[-1] == "Only this line remains."
    # A failed reload keeps the last loaded text and says that it is not fresh.
    moved = pdf.rename(root / "moved.pdf")
    window.reload.click()
    assert wait(app, window).docs[0].title == first.name
    assert [item.origin for item in window.items] == [first, pdf] and window.selected == 0
    assert "Не обновлено" in window.warning.text(), window.warning.text()
    window.select(1)
    assert "[p.1] Local PDF fixture" in wait(app, window).text
    moved.rename(pdf)
    window.reload.click()
    wait(app, window)
    assert len(window.items) == 2 and window.selected == 1 and not window.warning.text()
    window.select(0)
    wait(app, window)
    window.remove.click()
    assert wait(app, window).docs[0].source == "pdf"
    window.close()
    print(
        "Verified desktop",
        __version__,
        sys.platform,
        "text, PDF, drop, focus, budget, snapshot, diff, clipboard",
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
        app = QApplication(["eye-desktop"])
        assert app.platformName() == ("windows" if native else "offscreen")
        app.setStyle("Fusion")
        test_window(Path(temp), app, screenshots=native)
