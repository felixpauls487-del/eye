"""Prepare, review and send requests to a model. The window mixes these actions in.

Requests leave only after review.
"""

from dataclasses import replace

from . import agents
from .desktop_pages import KeySheet
from .net import EyeError
from .phrases import explain


class AiActions:
    """Uses the window's state, background jobs, pages and messages."""

    def transcript(self):
        return self.log.get(self.desk.agent, [])

    def choose_agent(self, name):
        self.desk.agent = self.profiles[name]
        self.pages["ai"].fill_profiles()
        self.pages["ai"].rebuild()

    def set_model(self, text):
        text = text.strip()
        if text != self.desk.agent.model:
            self.desk.agent = replace(self.desk.agent, model=text)
            self.profiles[self.desk.agent.name] = self.desk.agent
            self.pages["ai"].rebuild()

    def open_key(self):
        if self.desk.agent.key_env:
            sheet = KeySheet(self)
            self.overlay.show_sheet(sheet, sheet.input)

    def set_key(self, value):
        try:
            self.desk.agent.set_key(value)
        except EyeError as exc:
            return explain(str(exc), self.ru)
        self.overlay.dismiss()
        self.toast.say(self.t("Key set for this session", "Ключ задан до выхода"))
        self.sync()
        return ""

    def clear_key(self):
        self.desk.agent.clear_key()
        self.overlay.dismiss()
        self.toast.say(self.t("Session key forgotten", "Ключ удалён из памяти"))
        self.sync()

    def reset_dialogue(self):
        self.desk.past.pop(self.desk.agent, None)
        self.log.pop(self.desk.agent, None)
        self.pages["ai"].rebuild()

    def set_kind(self, kind):
        self.kind = kind
        self.sync()
        self.pages["ai"].text.setFocus()

    def prepare_text(self):
        text = self.pages["ai"].text.toPlainText().strip()
        if text:
            self.prepare("/ask" if self.kind == "ask" else "/chat", text)

    def prepare(self, cmd, text=""):
        """Build the request for review. Nothing leaves the computer here."""
        if self.waiting or self.pending:
            return
        self.go("ai")
        self.set_model(self.pages["ai"].model.text())
        agent = self.desk.agent
        if not agent.model:
            self.pages["ai"].model.setFocus()
            return self.toast.say(self.t("Enter a model ID", "Укажите ID модели"))
        if agent.key_status in ("missing", "invalid"):
            return self.open_key()
        try:
            self.pending = self.desk.prepare(cmd, text, self.screen_now(), self.ru)
        except EyeError:
            return self.toast.say(
                self.t("Open or pin something first", "Сначала откройте или закрепите материал")
            )
        self.pending_kind = "chat" if cmd == "/chat" else "ask"
        self.draft = text
        self.pages["ai"].show_request(self.pending)
        self.sync()
        # Enter opened this review. A second Enter must not send it.
        self.pages["ai"].request.setFocus()

    def cancel_request(self):
        self.pending = None
        self.sync()
        self.pages["ai"].text.setFocus()

    def send(self):
        if not self.pending or self.waiting or self.page != "ai":
            return
        request, kind = self.pending, self.pending_kind
        self.pending = None
        self.waiting, self.waiting_kind = request, kind
        self.trouble = []
        page = self.pages["ai"]
        page.text.clear()

        def done(reply):
            self.waiting = None
            self.desk.answer(request, reply, kind == "chat")
            entries = [*self.log.get(request.agent, []), (request.question, reply, kind)]
            self.log[request.agent] = [
                (question, text, mode, i) for i, (question, text, mode, *_) in enumerate(entries)
            ]
            page.rebuild()
            if self.page != "ai":
                self.toast.say(
                    self.t("The reply is ready", "Ответ готов"),
                    self.t("Show", "Показать"),
                    lambda: self.go("ai"),
                )

        def failed(message):
            self.waiting = None
            self.restore_draft()
            page.rebuild()
            self.fail(message)

        self.start("send", lambda: agents.send(request), done, failed)
        page.rebuild()

    def restore_draft(self):
        text = self.pages["ai"].text
        if self.draft and not text.toPlainText().strip():
            text.setPlainText(self.draft)

    def stop_waiting(self):
        if self.drop("send"):
            self.waiting = None
            self.restore_draft()
            self.pages["ai"].rebuild()
            self.toast.say(
                self.t(
                    "Stopped waiting. The API may still respond.",
                    "Ожидание прервано. Запрос мог дойти до API.",
                )
            )

    def reply(self, index):
        return self.transcript()[index][1]

    def copy_reply(self, index):
        self.copy_text(self.reply(index))

    def pin_reply(self, index):
        self.pin_text(self.reply(index))

    def save_reply(self, index):
        self.save_text(self.reply(index), self.transcript()[index][0])
