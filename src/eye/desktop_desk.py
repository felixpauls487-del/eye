"""Copy, pin and save text, and collect it on the desk. The window mixes these actions in."""

import json
import re
from pathlib import Path

from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication, QFileDialog

from . import savings
from .net import EyeError
from .phrases import explain
from .shell import Screen

SAVES = "Markdown (*.md);;Text (*.txt);;JSON (*.json)"


class DeskActions:
    """Uses the window's state, pages and messages."""

    # Delivery

    def screen_now(self):
        return Screen(self.view, self.report) if self.view and self.report else None

    def material(self):
        """The text that copy, pin and save apply to on the current page."""
        if self.page == "search":
            return self.pages["search"].text() if self.hits else ""
        if self.page == "desk":
            return self.desk_text()
        if self.page == "ai":
            entries = self.transcript()
            return entries[-1][1] if entries else ""
        return self.report.text if self.report else ""

    def copy(self):
        # A reply of a model is copied for a person.
        self.copy_text(self.material(), prompt=self.page != "ai")
        # The sample is for trying eye out. The desk and lists of results have no full size.
        if self.page == "read" and self.report and not self.example:
            savings.add(self.report.stats["before"], self.report.stats["after"])

    def copy_text(self, text, prompt=False):
        if not text:
            return
        QApplication.clipboard().setText(text)
        if not prompt:
            return self.toast.say(self.t("Copied", "Скопировано"))
        keys = QKeySequence(QKeySequence.StandardKey.Paste)
        keys = keys.toString(QKeySequence.SequenceFormat.NativeText)
        self.toast.say(
            self.t(
                f"Done! Paste it into ChatGPT, Claude or another AI: {keys}",
                f"Готово! Вставьте в ChatGPT, Claude или другой ИИ: {keys}",
            )
        )

    def pin(self):
        if self.page not in ("desk", "settings"):
            self.pin_text(self.material().strip())

    def pin_text(self, text):
        if not text:
            return False
        try:
            self.desk.add(text)
        except EyeError as exc:
            self.toast.say(explain(str(exc), self.ru))
            return False
        self.brief = ""
        self.pin_shown = None
        self.pages["desk"].rebuild()
        self.sync()
        action = None if self.page == "desk" else lambda: self.go("desk")
        self.toast.say(
            self.t("Added to desk", "Добавлено на стол"), self.t("Show", "Показать"), action
        )
        return True

    def save(self):
        text = self.material()
        if text:
            title = ""
            if self.page == "read":
                title = self.report.docs[0].title
            elif self.page == "search":
                title = self.hits_title
            self.save_text(text, title)

    def save_text(self, text, title=""):
        name = re.sub(r"[^\w\s-]", "", title)[:60].strip() or "eye"
        path, _ = QFileDialog.getSaveFileName(
            self, self.t("Save", "Сохранить"), name + ".md", SAVES
        )
        if path:
            self.write(Path(path), text)

    def write(self, path, text):
        mode = "w"
        if path.suffix.lower() not in (".md", ".txt", ".json"):
            # The file dialog confirmed a different name. Never replace this one.
            path, mode = path.with_name(path.name + ".md"), "x"
        if path.suffix.lower() == ".json":
            data = {"text": text}
            if self.page == "read" and self.report and text == self.report.text:
                # The same fields as eye --json.
                data["sources"] = [
                    {"id": i, "title": d.title, "url": d.url, "source": d.source}
                    for i, d in enumerate(self.report.docs, 1)
                ]
                data["stats"] = self.report.stats
                data["warnings"] = self.view.warnings_for(self.report)
            text = json.dumps(data, ensure_ascii=False)
        try:
            with path.open(mode, encoding="utf-8", newline="\n") as file:
                file.write(text)
        except OSError as exc:
            return self.fail(
                self.t("Could not save the file", "Не удалось сохранить файл")
                + f" ({type(exc).__name__})"
            )
        self.toast.say(self.t("Saved: ", "Сохранено: ") + path.name)

    # Desk

    def desk_text(self):
        if self.brief:
            return self.brief
        if self.pin_shown is not None:
            return self.desk.pins[self.pin_shown]
        return self.desk.text

    def add_note(self):
        field = self.pages["desk"].note
        if self.pin_text(field.toPlainText().strip()):
            field.clear()

    def show_pin(self, index):
        self.pin_shown = None if self.pin_shown == index and not self.brief else index
        self.brief = ""
        self.pages["desk"].rebuild()

    def drop_pin(self, index):
        text = self.desk.pins.pop(index)
        self.after_desk()

        def restore():
            self.desk.pins.insert(index, text)
            self.after_desk()

        self.toast.say(self.t("Removed", "Убрано"), self.t("Undo", "Вернуть"), restore)

    def undo_pin(self):
        if self.desk.pins:
            self.drop_pin(len(self.desk.pins) - 1)

    def after_desk(self):
        self.pin_shown = None
        self.brief = ""
        self.pages["desk"].rebuild()
        self.sync()

    def handoff(self):
        page = self.pages["desk"]
        task = page.task.toPlainText().strip()
        if not task:
            page.task.setFocus()
            return self.toast.say(self.t("Describe the task", "Опишите задачу"))
        screen = self.screen_now()
        if not self.desk.context(screen):
            return self.toast.say(
                self.t("Open or pin something first", "Сначала откройте или закрепите материал")
            )
        self.brief = self.desk.handoff(task, screen, self.ru).docs[0].blocks[0]
        page.show_text()
