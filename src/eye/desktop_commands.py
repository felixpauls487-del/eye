"""The command palette. The window mixes these actions in."""

from .changes import Review
from .desktop_connect import CLIENTS
from .desktop_pages import Palette
from .menu import COMMANDS, SOURCES
from .search import PROVIDERS


class Commands:
    """Uses the window's state and the actions of its other parts."""

    def open_palette(self, query=""):
        if isinstance(self.overlay.sheet, Palette):
            return
        sheet = Palette(self, query)
        self.overlay.show_sheet(sheet, sheet.input)

    def commands(self):
        """Pair the terminal's commands with their desktop actions."""
        t = self.t
        have = self.report is not None
        single = bool(self.view and len(self.view.docs) == 1)
        web = bool(self.view and any(doc.links for doc in self.view.docs))
        reviewing = isinstance(self.view, Review)
        text = bool(self.material())
        dialog = bool(self.transcript())
        key = bool(self.desk.agent.key_env)
        actions = {
            "/ask": (lambda: (self.set_kind("ask"), self.ask()), True),
            "/chat": (lambda: (self.set_kind("chat"), self.ask()), True),
            "/model": (lambda: (self.go("ai"), self.pages["ai"].model.setFocus()), True),
            "/key": (self.open_key, key),
            "/key clear": (self.clear_key, self.desk.agent.key_status == "session"),
            "/pin": (self.pin, text and self.page not in ("desk", "settings")),
            "/note": (lambda: (self.go("desk"), self.pages["desk"].note.setFocus()), True),
            "/handoff": (lambda: (self.go("desk"), self.pages["desk"].task.setFocus()), True),
            "/desk": (lambda: self.go("desk"), True),
            "/undo": (self.undo_pin, bool(self.desk.pins)),
            "/brief": (lambda: self.prepare("/brief"), have or bool(self.desk.pins)),
            "/compare": (lambda: self.prepare("/compare"), have or bool(self.desk.pins)),
            "/tasks": (lambda: self.prepare("/tasks"), have or bool(self.desk.pins)),
            "/reset": (self.reset_dialogue, dialog),
            "/demo": (self.demo, True),
            "/keenable": (self.open_whole_web, True),
            "/budget": (self.focus_budget, bool(self.items)),
            "/changes": (self.toggle_changes, single and not reviewing),
            "/accept": (self.save_snapshot, self.pages["read"].accept.isEnabled() and reviewing),
            "/context": (self.show_context, reviewing),
            "/file": (self.choose, True),
            "/find": (self.find, bool(self.items)),
            "/focus": (lambda: (self.go("read"), self.focus_field.setFocus()), bool(self.items)),
            "/full": (lambda: self.set_budget(2000 if self.full else "full"), bool(self.items)),
            "/links": (self.show_links, web),
            "/copy": (self.copy, text),
            "/save": (self.save, text),
            "/back": (self.back, bool(self.past)),
            "/forward": (self.forward, bool(self.future)),
            "/home": (self.home, True),
            "/lang": (self.switch_language, True),
            "/quit": (self.close, True),
        }
        rows = [
            (item[1 + int(self.ru)], item[0].strip(), *actions[item[0].strip()])
            for item in COMMANDS
            if item[0].strip() in actions
        ]
        rows += [
            (t("Reload sources", "Обновить источники"), "F5", self.refresh, bool(self.items)),
            (
                t("Reading options", "Параметры чтения"),
                "",
                self.open_options,
                self.selected is not None and not self.example,
            ),
            (t("Close all sources", "Закрыть все источники"), "", self.close_all, bool(self.items)),
            (t("Settings", "Настройки"), "", lambda: self.go("settings"), True),
            (
                t("Simple view", "Простой вид")
                if self.expert
                else t("View for experts", "Вид для опытных"),
                "",
                lambda: self.set_expert(not self.expert),
                True,
            ),
        ]
        rows += [
            (t(en, ru), prefix, lambda prefix=prefix: self.begin(prefix), True)
            for prefix, en, ru in (
                ("docs:", "Search the documentation of a site", "Искать в документации сайта"),
                ("pypi:", "Check a Python package", "Проверить пакет Python"),
                ("npm:", "Check an npm package", "Проверить пакет npm"),
                ("crate:", "Check a Rust package", "Проверить пакет Rust"),
                ("gh:", "Read a GitHub repository", "Прочитать репозиторий GitHub"),
            )
        ]
        rows += [
            (
                t("Connect to ", "Подключить к ") + item[0],
                "",
                lambda name=name: (self.go("settings"), self.link_client(name)),
                "connect" not in self.jobs,
            )
            for name, item in CLIENTS.items()
        ]
        rows += [
            (
                t("Theme: ", "Тема: ") + t(en, ru),
                "",
                lambda name=name: self.set_theme(name),
                self.theme != name,
            )
            for name, en, ru in (
                ("system", "system", "как в системе"),
                ("dark", "dark", "тёмная"),
                ("light", "light", "светлая"),
            )
        ]
        rows += [
            (
                t("Search in: ", "Искать в: ") + SOURCES[name][int(self.ru)],
                "/source " + name,
                lambda name=name: (self.set_source(name), self.focus_query()),
                self.source != name,
            )
            for name in PROVIDERS
        ]
        rows += [
            (
                t("Profile: ", "Профиль: ") + name,
                "/agent " + name,
                lambda name=name: (self.choose_agent(name), self.go("ai")),
                self.desk.agent.name != name,
            )
            for name in self.profiles
        ]
        return rows
