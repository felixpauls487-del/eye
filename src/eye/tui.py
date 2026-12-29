"""Keyboard-first terminal workbench. Loaded only for interactive terminals."""

import asyncio
import os
import sys
from concurrent.futures import Future
from copy import copy
from dataclasses import replace
from threading import Thread

from rich.text import Text
from textual import events, on
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Input, OptionList, Static

from . import __version__, agents
from .changes import Review
from .desk import TASKS, Desk
from .intake import PATH, WEB, copy_text, slider_limit, sources, split_drop
from .menu import Choice, choices, language
from .net import EyeError
from .phrases import explain_terminal
from .presentation import (
    GOLD,
    LILAC,
    MINT,
    MUTED,
    SKY,
    WHITE,
    article,
    chips,
    conversation,
    find_matches,
    logo,
    meter,
    request_preview,
    result_row,
)
from .read import clean
from .shell import OPENABLE, Session


def detached(work):
    """Run in a thread that nobody waits for at exit, unlike the ones of asyncio.to_thread."""
    future = Future()
    future.set_running_or_notify_cancel()

    def run():
        try:
            future.set_result(work())
        except BaseException as exc:
            future.set_exception(exc)

    Thread(target=run, daemon=True).start()
    return future


class Query(Input):
    def on_paste(self, event):
        if self.value or self.app.desk.chat:
            return
        raw = event.text.strip()
        if raw.startswith(WEB) or PATH.match(raw):
            if raw.startswith("/") and raw.split(" ", 1)[0] in ("/file", "/batch"):
                return
            try:
                values = split_drop(raw)
                sources(values)
            except EyeError as exc:
                if raw.startswith("/") and "/" not in raw[1:].split(" ", 1)[0]:
                    return
                self.app.problem(exc)
            else:
                line = "/batch " + " ".join('"' + v + '"' for v in values)
                if len(line) <= self.max_length and not any('"' in v for v in values):
                    self.app.action_fill(line)
                else:
                    self.app.notice(self.app.tr("Input too long", "Слишком длинный ввод"))
            event.prevent_default()
            event.stop()

    def check_consume_key(self, key, character):
        # Leave Space available to the results list only at an empty prompt.
        if key == "space" and not self.value and self.app.mode == "results":
            return False
        return super().check_consume_key(key, character)


class BudgetBar(Static):
    dragging = False

    def adjust(self, event):
        fraction = (event.screen_x - self.region.x) / max(1, self.track - 1)
        self.app.adjust_budget(round(32 + (self.limit - 32) * min(1, max(0, fraction))))
        event.stop()

    def on_mouse_down(self, event):
        if event.button == 1 and event.x < self.track:
            self.capture_mouse()
            self.dragging = True
            self.adjust(event)

    def on_mouse_move(self, event):
        if self.dragging:
            self.adjust(event)

    def on_mouse_up(self, event):
        if self.dragging:
            self.dragging = False
            self.release_mouse()
            self.adjust(event)

    def show_budget(self, screen, width, ru):
        stats = screen.report.stats
        self.track = max(7, min(width - 22, 42))
        self.limit = slider_limit(stats["before"])
        pos = max(
            0,
            min(
                self.track - 1, round((self.track - 1) * (stats["budget"] - 32) / (self.limit - 32))
            ),
        )
        bar = Text("━" * pos + "●", MINT, no_wrap=True, overflow="ellipsis")
        bar.append("─" * (self.track - pos - 1), "#486481")
        bar.append(f"  {stats['budget']:,} ", "bold " + WHITE)
        bar.append("ток." if ru else "tokens", MUTED)
        if width >= 64:
            bar.append("  Alt+−/=", SKY)
        self.update(bar)


class SecretInput(Input):
    """Separate key entry from the command line, its suggestions and clipboard."""

    def action_copy(self):
        pass

    def action_cut(self):
        pass


class EyeApp(App):
    CSS_PATH = "reader.tcss"
    ENABLE_COMMAND_PALETTE = False
    TITLE = "eye"
    BINDINGS = [
        Binding(key, action, show=False, priority=True)
        for key, action in (
            ("up", "move(-1)"),
            ("down", "move(1)"),
            ("pageup", "page(-1)"),
            ("pagedown", "page(1)"),
            ("space", "mark"),
            ("escape", "escape"),
            ("tab", "complete"),
            ("f1", "fill('/')"),
            ("f2", "fill('/source ')"),
            ("f3", "fill('/budget ')"),
            ("alt+minus", "nudge(-1)"),
            ("alt+equals", "nudge(1)"),
            ("f9", "changes"),
            ("f4", "desk"),
            ("f5", "key"),
            ("f6", "fill('/agent ')"),
            ("f7", "fill('/ask ')"),
            ("f8", "language"),
            ("ctrl+f", "fill('/find ')"),
            ("ctrl+s", "fill('/save ')"),
            ("ctrl+y", "copy"),
            ("ctrl+g", "send"),
            ("ctrl+l", "fill('')"),
            ("ctrl+d", "pin"),
            ("alt+left", "back"),
            ("alt+right", "forward"),
            ("ctrl+q", "quit"),
        )
    ]

    def __init__(
        self, session=None, *, lang=None, initial=None, agent=None, model=None, chat=False
    ):
        super().__init__()
        self.session = session or Session()
        self.lang = lang or language()
        self.initial = initial
        self.profile_error = ""
        try:
            self.profiles = agents.profiles()
        except EyeError as exc:
            self.profiles = agents.builtins()
            self.profile_error = str(exc)
        self.desk = Desk(agents.select(agent, model, self.profiles), chat=chat)
        self.profiles[self.desk.agent.name] = self.desk.agent
        self.pending = None
        self.draft = ""
        self.dialogue = False
        self.editing_key = False
        self.sending = None
        self.busy = False
        self.ticket = 0
        self.loads = []
        self.budget_generation = 0
        self.budget_target = None
        self.budget_worker = False
        self.menu = []
        self.marked = set()
        self.mode = ""
        self.find = ""
        self.hit = 0
        self.places = {}
        self.show_home = False

    @property
    def ru(self):
        return self.lang == "ru"

    def tr(self, en, ru):
        return ru if self.ru else en

    def compose(self) -> ComposeResult:
        with Horizontal(id="top"):
            yield Static(id="brand")
            for name in ("source", "budget", "agent", "lang"):
                yield Static(id=name, classes="hot")
        with Vertical(id="frame"):
            yield Static(id="logo")
            yield Query(id="query", select_on_focus=False, max_length=4096)
            yield SecretInput(id="secret", password=True, select_on_focus=False)
            yield Static(id="caption")
            with Horizontal(id="workspace"):
                yield OptionList(id="choices", markup=False)
                with VerticalScroll(id="reader"):
                    yield Static(id="article", markup=False)
            yield Static(id="notice", markup=False)
            yield Static(id="meter")
            yield BudgetBar(id="slider")
        yield Static(id="shortcuts")

    def on_mount(self):
        self.line = self.query_one(Query)
        self.secret = self.query_one(SecretInput)
        self.secret.display = False
        self.options = self.query_one(OptionList)
        self.reader = self.query_one(VerticalScroll)
        self.options.can_focus = False
        self.reader.can_focus = False
        self.line.focus()
        self.paint()
        if self.profile_error:
            self.problem(self.profile_error)
        if self.initial:
            self.launch("", initial=self.initial)

    def on_resize(self, event):
        if hasattr(self, "line"):
            self.call_after_refresh(self.paint)

    def put(self, name, text):
        self.query_one("#" + name, Static).update(text)

    @property
    def current(self):
        return None if self.show_home else self.session.current

    def banner(self):
        short = self.size.width < 70
        agent = self.desk.agent.name
        name = self.session.source
        budget = "full" if self.session.full else str(self.session.budget or "auto")
        brand = Text("◉ eye", style="bold " + MINT)
        if self.desk.chat and self.size.width >= 44:
            brand.append(self.tr("   CHAT", "   ЧАТ"), LILAC)
        elif not short:
            brand.append("   " + __version__, MUTED)
        if self.desk.pins and self.size.width >= 80:
            brand.append(f"   ◆ {len(self.desk.pins)}", LILAC)
        self.put("brand", brand)
        for key, slot, label in (
            ("F2", "source", name),
            ("F3", "budget", budget + " tk"),
            ("F6", "agent", self.tr("Profile", "Профиль") if self.desk.chat else agent[:16]),
            ("F8", "lang", self.lang.upper()),
        ):
            widget = self.query_one("#" + slot)
            widget.display = not (
                (self.size.width < 54 or self.desk.chat) and slot in ("source", "budget")
            )
            self.put(slot, chips([(key, label)], 26))

    def notice(self, text="", color=GOLD):
        bar = self.query_one("#notice", Static)
        bar.display = bool(text)
        bar.update(Text(clean(text), style=color))

    def problem(self, text):
        """Show an error or reading note, which other modules write in English."""
        self.notice(explain_terminal(str(text)) if self.ru else str(text))

    def command_choices(self, line, home):
        if line.startswith("/agent "):
            needle = line[7:].strip().casefold()
            items = []
            for a in self.profiles.values():
                if needle in a.name.casefold():
                    label = a.model or "/model"
                    if a.key_status in {"missing", "invalid"}:
                        label += "  ·  F5 " + (
                            a.key_env if self.size.width >= 68 else self.tr("key", "ключ")
                        )
                    elif a.key_status == "session":
                        label += self.tr("  ·  session key", "  ·  ключ сеанса")
                    elif a.ready:
                        label += self.tr("  ·  ready", "  ·  готов")
                    items.append(Choice("/agent " + a.name, a.name, label))
            return sorted(items, key=lambda item: item.label.casefold() != needle)
        return choices(line, self.lang, home)

    def paint(self):
        """Lay out the screen and fill the part that the current mode shows."""
        width, height = self.size
        small = height < 23 or width < 64
        self.screen.set_class(small, "small")
        self.screen.set_class(height < 15, "tiny")
        self.banner()
        value, current = self.line.value, self.current
        plain = not value.startswith("/") and not self.desk.chat
        home = not current and not self.pending and not self.editing_key and plain
        self.menu = [] if self.pending or self.editing_key else self.command_choices(value, home)
        old, self.mode = self.mode, self.find_mode(value, home)
        index = self.options.highlighted if old == self.mode else 0
        width = self.lay_out(small)
        self.label_line(value)
        if self.mode == "home":
            self.put("logo", logo(small, self.ru))
        shown = {
            "home": lambda: self.show_menu(value, width, small),
            "menu": lambda: self.show_menu(value, width, small),
            "results": lambda: self.show_results(index),
            "key": self.show_key,
            "chat": lambda: self.show_chat(old, width),
            "read": self.show_article,
            "confirm": lambda: self.show_request(old),
            "empty": lambda: self.show_guide(value),
        }
        caption = shown[self.mode]()
        caption.truncate(max(12, self.size.width - 7), overflow="ellipsis")
        self.put("caption", caption)
        if self.mode in ("read", "results"):
            self.put("meter", meter(current.report, self.size.width - 6, self.ru))
        self.hints()

    def find_mode(self, value, home):
        if self.editing_key:
            return "key"
        if self.pending:
            return "confirm"
        if home:
            return "home"
        if self.menu or (value.startswith("/") and " " not in value):
            return "menu"
        if self.desk.chat:
            return "chat"
        if self.current:
            hits = all(doc.source in OPENABLE for doc in self.current.report.docs)
            return "results" if hits else "read"
        return "empty"

    def lay_out(self, small):
        """Show the widgets of the mode, and return the width of the frame around them."""
        mode, width = self.mode, self.size.width
        chat, home = self.desk.chat, mode == "home"
        talking = bool(self.desk.dialogue or self.sending)
        self.reader.set_class(mode == "chat" and not talking, "empty-chat")
        self.reader.anchor(mode == "chat" and talking)
        frame = self.query_one("#frame")
        frame.set_class(home, "home")
        frame.set_class(chat, "chat")
        frame.set_class(mode == "confirm", "review")
        margin = max(0, (width - (78 if home else 96 if chat else 132)) // 2)
        frame.styles.margin = (0, margin)
        frame.styles.width = width - 2 * margin
        self.query_one("#logo").display = home
        self.line.display = not self.editing_key
        self.secret.display = self.editing_key
        split = mode == "results" and width >= 92
        self.options.set_class(split, "split")
        self.options.set_class(mode == "results", "results")
        listed = mode == "results" or (mode in ("menu", "home") and bool(self.menu))
        self.options.display = listed
        self.reader.display = split or not listed
        self.query_one("#meter").display = mode in ("read", "results", "chat")
        slider = self.query_one(BudgetBar)
        own = ("agent", "handoff", "desk")
        slider.display = mode == "read" and self.current.view.docs[0].source not in own
        if slider.display:
            slider.show_budget(self.current, width - 2 * margin - 6, self.ru)
        return width - 2 * margin

    def label_line(self, value):
        """What the input line is for right now."""
        t = self.tr
        hint = t("Search or paste a URL • / commands", "Поиск или ссылка • / команды")
        title = t(" Search ", " Поиск ")
        if self.desk.chat:
            hint = t("Write a question  ·  / commands", "Задай вопрос  ·  / команды")
            title = t(" Message ", " Сообщение ")
        if self.pending:
            hint = t("Ctrl+G to send  ·  Esc to cancel", "Ctrl+G отправить  ·  Esc отменить")
            title = t(" Review request ", " Проверь запрос ")
        elif value.startswith("/"):
            title = t(" Command ", " Команда ")
        self.line.placeholder = hint
        self.line.border_title = title

    # One method per mode. Each fills its widgets and returns the caption above them.

    def show_menu(self, value, width, small):
        home, profiles = self.mode == "home", value.startswith("/agent ")
        limit = max(12, width - (4 if small else 10))
        options = []
        for item in self.menu:
            if home:
                label = Text(item.label)
                label.truncate(min(39, max(6, limit - 10)) - 1, overflow="ellipsis", pad=True)
                row = Text(" ").append(label).append(" " + item.detail, MUTED)
            elif profiles:
                active = item.label == self.desk.agent.name
                row = Text("● " if active else "  ", style=MINT if active else WHITE)
                label = Text(item.label)
                label.truncate(16, overflow="ellipsis", pad=True)
                row.append(label).append("  " + item.detail, MUTED)
            else:
                row = Text(f"  {item.label:<15}").append(item.detail, MUTED)
            row.truncate(limit, overflow="ellipsis")
            options.append(row)
        self.options.set_options(options)
        if options:
            self.options.highlighted = 0
        else:
            none = ("No matches. Press F1 for commands.", "Нет совпадений. F1 — список команд.")
            self.put("article", self.tr(*none))
        if home:
            title = self.tr("Quick actions", "Быстрые действия")
        elif profiles:
            title = self.tr("API profiles", "Профили API")
        else:
            title = self.tr("Commands", "Команды")
        return Text().append(title, LILAC)

    def show_results(self, index):
        view, docs = self.current.view, self.current.report.docs
        width = self.size.width - 6
        column = int(width * 0.44) if self.size.width >= 92 else width
        place = self.places.get(id(view), (index, 0))[0]
        rows = [result_row(i, doc, i in self.marked, column) for i, doc in enumerate(docs, 1)]
        self.options.set_options(rows)
        self.options.highlighted = min(place or 0, len(docs) - 1)
        caption = Text().append(self.tr("Results", "Результаты") + f"  {len(docs)}", LILAC)
        if self.marked:
            caption.append(self.tr("   Selected ", "   Выбрано ") + str(len(self.marked)), MINT)
        self.preview()
        return caption.append("   " + view.focus, MUTED)

    def show_key(self):
        agent, t = self.desk.agent, self.tr
        self.secret.border_title = t(" Session key ", " Ключ на сеанс ")
        self.secret.placeholder = agent.key_env
        info = Text(agent.url + "\n\n", style=SKY, overflow="fold")
        info.append(
            t(
                "Only for this profile in this session. Enter saves in memory. Esc cancels.",
                "Только для этого профиля до выхода. Enter сохранит в памяти. Esc отменит.",
            ),
            WHITE,
        )
        forget = t("/key clear   Forget the session key", "/key clear   Забыть ключ сеанса")
        self.put("article", info.append("\n\n" + forget, MUTED))
        self.reader.scroll_home(animate=False)
        return Text().append(agent.name + "  ·  " + agent.protocol, LILAC)

    def show_chat(self, old, width):
        agent, t = self.desk.agent, self.tr
        color = MINT if agent.ready else GOLD
        waiting = self.sending.question if self.sending and self.dialogue else ""
        self.put("article", conversation(self.desk, self.ru, waiting))
        status = {
            "session": t("F5 session key", "F5 ключ сеанса"),
            "environment": t("F5 env key", "F5 ключ из среды"),
            "none": t("No key needed", "Без ключа"),
            "missing": t("F5 set key", "F5 ввести ключ"),
            "invalid": t("F5 fix key", "F5 проверить ключ"),
        }[agent.key_status]
        info = Text(status, color)
        info.append(t("   Pinned ", "   На столе ") + str(len(self.desk.pins)), SKY)
        info.append(t("   History ", "   Диалог ") + f"{len(self.desk.dialogue)}/3", MUTED)
        info.truncate(max(8, width - 6), overflow="ellipsis")
        self.put("meter", info)
        if not (self.desk.dialogue or self.sending):
            self.reader.scroll_home(animate=False)
        elif old != "chat" or waiting:
            self.call_after_refresh(self.reader.scroll_end, animate=False)
        caption = Text().append("● " if agent.ready else "○ ", color)
        caption.append(agent.name, "bold " + WHITE)
        caption.append("  ·  " + (agent.model or "/model ID"), LILAC)
        if self.size.width >= 73:
            caption.append("  ·  " + agent.protocol, MUTED)
        return caption

    def show_article(self):
        view, report = self.current.view, self.current.report
        if isinstance(view, Review):
            caption = Text(self.tr("Changes", "Изменения"), style="bold " + LILAC)
            if report.stats["change"] == "baseline":
                caption.append(self.tr("   First snapshot", "   Первый снимок"), GOLD)
            else:
                caption.append(f"  +{report.stats['added']}", MINT)
                caption.append(f"  −{report.stats['removed']}", "#ff999f")
        else:
            reply = report.docs[0].source == "agent"
            title = self.tr("Reply", "Ответ") if reply else self.tr("Reader", "Чтение")
            caption = Text().append(title, LILAC)
        if view.focus:
            caption.append("   " + view.focus, SKY)
        self.page_text = article(report, view.focus)
        self.read_page()
        return caption

    def show_request(self, old):
        request = self.pending
        self.put("article", request_preview(request, self.ru))
        if old != "confirm":
            self.reader.scroll_home(animate=False)
        caption = Text()
        caption.append(request.agent.name + "  ·  " + request.agent.model + "  ·  ", LILAC)
        size = f"{len(request.preview()):,}" + self.tr(" chars", " симв.")
        return caption.append(size, GOLD)

    def show_guide(self, value):
        self.put("article", Text(self.guide(value)))
        return Text().append(self.tr("Workspace", "Рабочее место"), LILAC)

    def guide(self, line):
        guide = {
            "/file": ("Enter a local file path", "Введи путь к локальному файлу"),
            "/handoff": ("Enter a task to prepare a prompt locally", "Введи задание для промпта"),
            "/drop": ("Enter a desk item number", "Введи номер материала на столе"),
            "/note": ("Write a note for your desk", "Запиши заметку для рабочего стола"),
            "/ask": (
                "Write a question. Review before sending.",
                "Напиши вопрос. Перед отправкой будет предпросмотр.",
            ),
            "/model": ("Enter the model ID for this session", "Введи ID модели для этого сеанса"),
            "/save": ("Save as notes.md or notes.txt", "Сохранить в notes.md или notes.txt"),
        }
        if self.desk.chat and not line.startswith("/"):
            return self.tr(
                "Chat mode. Review every request before sending. /chat returns to search.",
                "Режим чата. Перед отправкой можно проверить запрос. /chat вернёт к поиску.",
            )
        return self.tr(
            *guide.get(line.partition(" ")[0], ("F1 for commands", "F1 — список команд"))
        )

    def hints(self):
        t = self.tr
        pairs = [
            ("F1", t("menu", "меню")),
            ("F4", t("desk", "стол")),
            ("F7", t("ask", "спросить")),
            ("Ctrl+Q", t("exit", "выход")),
        ]
        if self.mode == "key":
            pairs = [("Enter", t("save for session", "на сеанс")), ("Esc", t("cancel", "отмена"))]
        elif self.mode == "confirm":
            pairs = [
                ("Ctrl+G", t("send to API", "отправить в API")),
                ("Esc", t("cancel", "отмена")),
                ("PgDn", t("review", "читать")),
            ]
        elif self.busy:
            pairs = [("Esc", t("stop waiting", "перестать ждать"))]
        elif self.mode == "chat":
            pairs = [
                ("Enter", t("review", "проверить")),
                (
                    "Esc",
                    t("leave chat", "выйти из чата")
                    if self.size.width >= 48
                    else t("back", "назад"),
                ),
                ("F6", t("profile", "профиль")),
                ("Ctrl+Y", t("copy reply", "ответ")),
                ("F1", t("menu", "меню")),
            ]
        elif self.mode == "menu":
            pairs = [
                ("↑↓", t("choose", "выбор")),
                ("Enter", t("apply", "выбрать")),
                ("Tab", t("complete", "дополнить")),
                ("Esc", t("cancel", "отмена")),
            ]
        elif self.mode == "results":
            pairs = [
                ("↑↓", t("move", "выбор")),
                ("Space", t("mark", "отметить")),
                ("Enter", t("read", "открыть")),
                ("Esc", t("back", "назад")),
            ] + pairs
        elif self.mode == "read":
            pairs = [
                ("Ctrl+Y", t("copy for AI", "в буфер для ИИ")),
                ("F9", t("changes", "изменения")),
                ("F3", t("budget", "бюджет")),
                ("Esc", t("back", "назад")),
                ("Ctrl+F", t("find", "найти")),
                ("Ctrl+D", t("pin", "на стол")),
                ("F7", t("ask", "спросить")),
                ("F1", t("menu", "меню")),
            ]
            if self.current.report.docs[0].source in {"desk", "agent", "handoff"}:
                pairs = [
                    ("Ctrl+Y", t("copy", "копировать")),
                    ("Ctrl+S", t("save", "сохранить")),
                    ("Esc", t("back", "назад")),
                    ("F1", t("menu", "меню")),
                ]
            if self.find:
                pairs = [("↑↓", t("matches", "совпадения")), ("Esc", t("close", "закрыть"))]
            elif isinstance(self.current.view, Review):
                pairs = [
                    ("/accept", t("save snapshot", "принять")),
                    ("F9", t("close", "закрыть")),
                    ("/full", t("all", "всё")),
                    ("Ctrl+Y", t("copy", "в буфер")),
                ]
                if self.current.view.baseline_path is None:
                    pairs = pairs[1:]
        elif self.mode == "home":
            pairs = [("↑↓", t("choose", "выбор")), ("Enter", t("open", "открыть"))] + pairs
        self.put("shortcuts", chips(pairs, self.size.width - 4))

    def preview(self):
        if self.current and self.mode == "results" and self.reader.display:
            i = self.options.highlighted or 0
            if i < len(self.current.report.docs):
                self.put("article", article(self.current.report, self.current.view.focus, i))
                self.reader.scroll_home(animate=False)

    @on(OptionList.OptionHighlighted)
    def highlight(self):
        self.preview()

    @on(OptionList.OptionSelected)
    def selected(self):
        self.line.focus()
        if not self.busy:
            self.activate()

    def read_page(self):
        text = self.page_text.copy()
        if self.find:
            matches = find_matches(text, self.find)
            if not matches:
                self.notice(self.tr("No matches", "Совпадений нет"))
            else:
                self.hit %= len(matches)
                begin, end = matches[self.hit]
                text.stylize("bold #071519 on " + GOLD, begin, end)
                self.notice(f"{self.hit + 1}/{len(matches)}   {self.find}", SKY)
                width = max(8, self.reader.scrollable_content_region.width)
                row = len(text[:begin].wrap(self.console, width)) - 1
                self.call_after_refresh(self.reader.scroll_to, y=max(0, row - 2), animate=False)
        self.put("article", text)

    @on(Input.Changed, "#query")
    def typing(self, event):
        if self.pending or self.editing_key or event.value != self.line.value:
            return
        if event.value.startswith("/") and self.mode in ("read", "results"):
            self.remember()
        if (
            self.mode in ("menu", "empty")
            or event.value.startswith("/")
            or (not self.current and self.mode != "chat")
        ):
            self.paint()

    def check_action(self, action, parameters):
        if self.editing_key and action not in {"escape", "quit", "page"}:
            return False
        if action == "mark":
            return self.mode == "results" and not self.line.value and not self.busy
        if self.busy and action not in {"escape", "quit", "page", "move"}:
            return False
        if self.pending and action not in {"escape", "send", "quit", "page", "move"}:
            return False
        return True

    def action_fill(self, value):
        self.line.focus()
        self.line.value = value
        self.line.cursor_position = len(value)

    def on_click(self, event: events.Click):
        if self.pending or self.busy or self.editing_key or not event.widget:
            return
        key = event.widget.id
        if key in ("source", "budget", "agent"):
            self.action_fill("/" + key + " ")
        elif key == "lang":
            self.action_language()
        elif key == "brand":
            self.execute("/home")

    def action_language(self):
        self.lang = "en" if self.ru else "ru"
        self.paint()

    def action_changes(self):
        if self.mode == "read":
            self.execute("/context" if isinstance(self.current.view, Review) else "/changes")

    def action_nudge(self, direction):
        if self.mode == "read" and self.query_one(BudgetBar).display:
            limit = self.query_one(BudgetBar).limit
            old = self.budget_target or self.current.report.stats["budget"]
            self.adjust_budget(max(32, min(limit, old + direction * max(8, limit // 40))))

    def adjust_budget(self, target):
        if self.busy or self.mode != "read":
            return
        self.budget_target = target
        self.budget_generation += 1
        if self.budget_worker:
            return
        self.budget_worker = True

        async def update():
            try:
                while self.budget_target is not None:
                    await asyncio.sleep(0.035)
                    if self.budget_target is None or self.mode != "read":
                        break
                    budget, self.budget_target = self.budget_target, None
                    generation = self.budget_generation
                    old = self.current
                    try:
                        report = await asyncio.to_thread(old.view.preview, budget)
                    except EyeError as exc:
                        if generation == self.budget_generation:
                            self.problem(exc)
                        continue
                    if (
                        generation == self.budget_generation
                        and old is self.current
                        and self.mode == "read"
                    ):
                        self.session.budget = budget
                        self.session.full = False
                        self.session.current = replace(old, report=report)
                        self.paint()
                        self.problem(" · ".join(old.view.warnings_for(report)))
            finally:
                self.budget_target = None
                self.budget_worker = False

        self.run_worker(update())

    def action_mark(self):
        i = self.options.highlighted or 0
        if i + 1 not in self.marked and len(self.marked) >= 5:
            return self.notice(self.tr("Select up to five", "Можно выбрать до пяти"))
        self.marked.symmetric_difference_update({i + 1})
        self.remember()
        self.paint()
        self.options.highlighted = min(i + 1, self.options.option_count - 1)

    def action_page(self, direction):
        if self.reader.display:
            if self.mode == "chat" and direction < 0:
                self.reader.release_anchor()
            self.reader.scroll_relative(
                y=direction * max(1, self.reader.size.height - 3), animate=False
            )
        elif self.options.display:
            (self.options.action_page_down if direction > 0 else self.options.action_page_up)()

    def action_move(self, direction):
        if self.mode == "chat" and direction < 0:
            self.reader.release_anchor()
        if self.options.display:
            (self.options.action_cursor_down if direction > 0 else self.options.action_cursor_up)()
        elif self.mode == "read" and self.find:
            self.hit += direction
            self.read_page()
        else:
            self.reader.scroll_relative(y=direction * 2, animate=False)

    def action_complete(self):
        if self.menu:
            self.action_fill(self.menu[self.options.highlighted or 0].value)

    def activate(self):
        if self.menu:
            cmd = self.menu[self.options.highlighted or 0].value
            if cmd.endswith(" "):
                self.action_fill(cmd)
            else:
                self.execute(cmd)
        elif self.mode == "results":
            ids = sorted(self.marked) or [(self.options.highlighted or 0) + 1]
            self.execute(" ".join(map(str, ids)))

    def action_key(self):
        if not self.desk.agent.key_env:
            return self.notice(
                self.tr("No key needed for this profile", "У этого профиля нет ключа")
            )
        self.editing_key = True
        self.notice("")
        self.paint()
        self.secret.focus()

    def close_key(self):
        self.secret.clear()
        self.editing_key = False
        self.paint()
        self.line.focus()

    @on(Input.Submitted, "#secret")
    def submit_key(self, event):
        event.stop()
        if not self.editing_key:
            return
        try:
            self.desk.agent.set_key(event.value)
        except EyeError:
            self.secret.clear()
            return self.notice(self.tr("Enter a key without spaces", "Введи ключ без пробелов"))
        self.close_key()
        self.notice(self.tr("Key set for this session", "Ключ задан на сеанс"), MINT)

    @on(Input.Submitted, "#query")
    def submit(self, event):
        if self.busy or self.pending or self.editing_key:
            return
        value = event.value.strip()
        if not value and self.mode == "read" and self.find:
            return self.action_move(1)
        if not value or (
            self.menu
            and event.value.startswith("/")
            and (value not in ("/focus", "/links") or " " not in event.value)
        ):
            return self.activate()
        if value == "/help" or (value == "?" and not self.desk.chat):
            return self.action_fill("/")
        if value in ("/agent", "/budget", "/source"):
            return self.action_fill(value + " ")
        self.execute(value)

    def action_copy(self):
        if self.budget_worker:
            return self.notice(self.tr("Updating the excerpt…", "Обновляю цитаты…"))
        if self.desk.chat and not self.desk.dialogue:
            return self.notice(self.tr("No reply yet", "Ответов пока нет"))
        if not self.current and not self.desk.chat:
            return
        try:
            if self.desk.chat:
                copy_text(self.desk.dialogue[-1][1])
                self.notice(self.tr("Reply copied", "Ответ скопирован"), MINT)
            else:
                copy_text(self.current.report.text, self.current.report.stats)
                self.notice(self.tr("Copied for AI", "Контекст для ИИ скопирован"), MINT)
        except EyeError:
            self.notice(
                self.tr(
                    "Clipboard unavailable. Use /save", "Буфер обмена недоступен. Используй /save"
                )
            )

    def action_pin(self):
        self.execute("/pin")

    def action_desk(self):
        self.execute("/desk")

    def action_back(self):
        self.execute("/back")

    def action_forward(self):
        self.execute("/forward")

    def action_escape(self):
        if self.editing_key:
            self.close_key()
        elif self.busy:
            self.ticket += 1
            self.busy = False
            self.line.disabled = False
            self.line.focus()
            if self.sending:
                self.sending = None
                self.action_fill(self.draft)
                self.paint()
                return self.notice(
                    self.tr(
                        "Stopped waiting. The API may still respond.",
                        "Ожидание прервано. Запрос мог дойти до API.",
                    )
                )
        elif self.pending:
            self.pending = None
            self.line.disabled = False
            self.action_fill(self.draft)
        elif self.line.value:
            self.action_fill("")
        elif self.find:
            self.find = ""
        elif self.marked:
            self.marked.clear()
        elif self.desk.chat:
            self.desk.chat = False
        elif self.current:
            return self.execute("/back" if self.session.history else "/home")
        self.notice("")
        self.paint()

    def remember(self):
        if self.current and self.mode in ("results", "read"):
            self.places[id(self.current.view)] = (
                self.options.highlighted or 0,
                self.reader.scroll_y,
            )

    def execute(self, line):
        self.budget_generation += 1
        self.budget_target = None
        cmd, _, arg = line.partition(" ")
        arg = arg.strip()
        self.notice("")
        self.remember()
        self.action_fill("")
        try:
            if cmd in ("/quit", "/exit", ":q"):
                self.exit()
                return
            if self.desk.chat and cmd in ("/save", "/pin") and not self.desk.dialogue:
                raise EyeError(self.tr("No reply yet", "Ответов пока нет"))
            if (
                not self.current
                and not self.desk.chat
                and cmd in ("/copy", "/save", "/focus", "/links")
            ):
                raise EyeError(self.tr("Open material first", "Сначала открой материал"))
            if cmd in (
                "/back",
                "/forward",
                "/home",
                "/file",
                "/batch",
                "/changes",
                "/accept",
                "/context",
                "/demo",
                "/desk",
                "/links",
                "/find",
                "/focus",
                "/handoff",
            ):
                self.desk.chat = False
            if cmd == "/back" and self.show_home and self.session.current:
                return self.reveal()
            if cmd == "/home":
                self.show_home = True
                self.desk.chat = False
                self.find = ""
                self.marked.clear()
            elif cmd == "/lang":
                return self.action_language()
            elif cmd == "/keenable":
                self.session.keenable(arg, self.ru)
                return self.reveal()
            elif cmd == "/accept":
                self.session.command(line)
                self.reveal()
                return self.notice(self.tr("Snapshot saved", "Снимок сохранён"), MINT)
            elif cmd == "/copy":
                self.action_copy()
            elif cmd == "/save":
                self.session.save(arg, text=self.desk.dialogue[-1][1] if self.desk.chat else None)
                self.notice(self.tr("Saved ", "Сохранено ") + arg, MINT)
            elif cmd == "/find":
                if not self.current or self.current.report.docs[0].source in OPENABLE:
                    raise EyeError(self.tr("Open an article first", "Сначала открой статью"))
                self.find, self.hit = arg, 0
            elif cmd == "/agent":
                self.desk.agent = agents.select(arg, available=self.profiles)
                self.notice(self.desk.agent.url + " · " + (self.desk.agent.model or "/model"), SKY)
            elif cmd == "/key":
                if arg == "clear":
                    self.desk.agent.clear_key()
                    self.notice(self.tr("Session key cleared", "Ключ сеанса удалён"), SKY)
                elif arg:
                    raise EyeError(
                        self.tr("Press F5 to enter a key privately", "Вводи ключ только через F5")
                    )
                else:
                    return self.action_key()
            elif cmd == "/model":
                if not arg:
                    raise EyeError(self.tr("/model NAME", "/model ИМЯ"))
                self.desk.agent = replace(self.desk.agent, model=arg)
                self.profiles[self.desk.agent.name] = self.desk.agent
                self.notice(self.desk.agent.name + " · " + arg, SKY)
            elif cmd == "/chat":
                self.desk.chat = not self.desk.chat
                self.find = ""
                self.marked.clear()
            elif cmd == "/reset":
                self.desk.past.pop(self.desk.agent, None)
                self.notice(self.tr("Chat history reset", "История чата сброшена"), MINT)
            elif cmd == "/pin":
                if self.desk.chat:
                    self.desk.add(self.desk.dialogue[-1][1])
                elif not self.current or self.current.report.docs[0].source == "desk":
                    raise EyeError(self.tr("Open material first", "Сначала открой материал"))
                else:
                    self.desk.add(self.current.report.text.strip())
                self.notice(self.tr("Pinned · F4 desk", "Добавлено на стол · F4"), MINT)
            elif cmd == "/handoff":
                self.session.display(self.desk.handoff(arg, self.current, self.ru))
                self.reveal()
                self.notice(
                    self.tr(
                        "Prepared locally · Ctrl+Y to copy",
                        "Готово на устройстве · Ctrl+Y скопировать",
                    ),
                    MINT,
                )
                return
            elif cmd in ("/note", "/undo", "/desk", "/drop"):
                if cmd == "/note":
                    self.desk.add(arg)
                if cmd == "/undo" and self.desk.pins:
                    self.desk.pins.pop()
                if cmd == "/drop":
                    if not arg.isdecimal() or not 1 <= int(arg) <= len(self.desk.pins):
                        raise EyeError(
                            self.tr("Choose a number from /desk", "Выбери номер из /desk")
                        )
                    self.desk.pins.pop(int(arg) - 1)
                if self.desk.chat:
                    self.paint()
                    return self.notice(self.tr("Desk updated", "Стол обновлён"), MINT)
                if cmd in ("/undo", "/drop") and not self.desk.pins:
                    self.execute("/home")
                    self.notice(self.tr("Desk empty", "Стол пуст"), SKY)
                    return
                self.session.display(self.desk.view(self.ru))
                return self.reveal()
            elif cmd in {*TASKS, "/ask"} or (self.desk.chat and not cmd.startswith("/")):
                if not cmd.startswith("/"):
                    cmd, arg = "/chat", line
                self.draft = line if cmd in ("/ask", "/chat") else ""
                self.pending = self.desk.prepare(
                    cmd, arg, None if self.desk.chat else self.current, self.ru
                )
                self.dialogue = cmd == "/chat"
                self.line.disabled = True
                self.notice(
                    self.tr(
                        "Verify the text and endpoint. API charges may apply.",
                        "Проверь текст и адрес. Запрос может быть платным.",
                    )
                )
            else:
                return self.launch(line)
        except EyeError as exc:
            if cmd in ("/ask", "/chat") and self.draft:
                self.action_fill(self.draft)
            self.problem(exc)
        self.paint()

    def action_send(self):
        if self.pending and not self.busy:
            req = self.pending
            self.pending = None
            self.sending = req
            self.launch("", request=req)

    def launch(self, line, initial=None, request=None):
        # Work on a detached navigation stack. Late network results cannot overwrite
        # a newer screen after Esc, even if the underlying socket is still open.
        self.ticket += 1
        ticket = self.ticket
        self.busy = True
        self.line.disabled = True
        self.paint()
        self.notice(
            self.tr(
                "Waiting for agent…" if request else "Loading…",
                "Ожидание агента…" if request else "Загрузка…",
            ),
            MINT,
        )
        session = copy(self.session)
        session.history = self.session.history.copy()
        session.future = self.session.future.copy()

        if self.show_home and session.current:
            session.history = (session.history + [session.current.view])[-5:]
            session.current = None
            session.future.clear()

        def load():
            if request:
                return agents.send(request)
            if initial:
                session.display(initial())
                return True
            return session.submit(line)

        future = detached(load)
        self.loads = [job for job in self.loads if not job.done()] + [future]

        async def work():
            try:
                result = await asyncio.wrap_future(future)
                if ticket != self.ticket:
                    return
                if request and self.dialogue:
                    self.sending = None
                    self.desk.answer(request, result, True)
                    self.draft = ""
                    self.notice("")
                    self.paint()
                    self.call_after_refresh(self.reader.scroll_end, animate=False)
                    return
                if request:
                    self.sending = None
                    session.display(self.desk.answer(request, result, False))
                    self.desk.chat = False
                    self.draft = ""
                self.session = session
                self.notice("")
                if result:
                    self.reveal()
                else:
                    self.paint()
            except asyncio.CancelledError:
                self.ticket += 1  # The app is closing, and its widgets are gone.
                raise
            except Exception as exc:
                if ticket == self.ticket:
                    if request:
                        self.sending = None
                        self.line.value = self.draft
                        self.line.cursor_position = len(self.draft)
                    self.problem(exc if isinstance(exc, EyeError) else type(exc).__name__)
                    self.paint()
            finally:
                if ticket == self.ticket:
                    self.busy = False
                    self.line.disabled = False
                    self.line.focus()
                    self.hints()

        self.run_worker(work())

    def start(self):
        """Run until the user leaves. A page or a reply that still loads must not hold the terminal."""
        self.run()
        if any(not job.done() for job in self.loads):
            # Python joins the threads of a download at exit. Loading never writes files.
            for stream in (sys.stdout, sys.stderr):
                stream.flush()
            os._exit(self.return_code or 0)

    def reveal(self):
        self.show_home = False
        self.find = ""
        self.marked.clear()
        current = self.current
        keep = {id(v) for v in [*self.session.history, *self.session.future, current.view]}
        self.places = {key: value for key, value in self.places.items() if key in keep}
        self.paint()
        if self.mode == "read":
            pos = self.places.get(id(current.view), (0, 0))[1]
            self.call_after_refresh(self.reader.scroll_to, y=pos, animate=False)
        warnings = current.view.warnings_for(current.report)
        if current.report.stats["omitted_sources"]:
            warnings[-1] = self.tr(
                "Some results exceed the budget", "Часть результатов не влезла в лимит"
            )
        self.problem(" · ".join(warnings))
