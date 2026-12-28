"""Local menu choices for the full-screen reader."""

import locale
import os
from dataclasses import dataclass

from .search import PROVIDERS

# A trailing space means the command needs input before it can run.
COMMANDS = (
    ("/ask ", "Ask about the current text", "Спросить по материалам"),
    ("/chat", "Toggle agent chat", "Переключить чат с агентом"),
    ("/agent ", "Select an API profile", "Выбрать профиль API"),
    ("/model ", "Set model for this session", "Указать модель на сеанс"),
    ("/key", "Enter a hidden session key", "Ввести ключ на сеанс"),
    ("/key clear", "Forget the session key", "Забыть ключ сеанса"),
    ("/pin", "Add current text to desk", "На стол • добавить текст"),
    ("/note ", "Write a local note", "Записать заметку"),
    ("/handoff ", "Prepare a prompt locally", "Собрать промпт локально"),
    ("/desk", "Review notes and excerpts", "Открыть рабочий стол"),
    ("/drop ", "Remove desk item by number", "Убрать со стола по номеру"),
    ("/undo", "Remove last desk item", "Убрать последнее со стола"),
    ("/brief", "Summarize the material", "Сделать сводку"),
    ("/compare", "Compare sources", "Сравнить источники"),
    ("/tasks", "Extract action items", "Выделить задачи"),
    ("/reset", "Forget this agent's dialogue", "Забыть диалог с агентом"),
    ("/demo", "Try the sample article", "Открыть пример статьи"),
    ("/source ", "Choose a search provider", "Выбрать источник поиска"),
    ("/keenable", "Search the whole web", "Искать по всему интернету"),
    ("/budget ", "Set a token limit", "Задать лимит токенов"),
    ("/batch ", "Open files and URLs", "Открыть файлы и ссылки"),
    ("/changes", "Review changes", "Показать изменения"),
    ("/accept", "Accept snapshot", "Принять снимок"),
    ("/context", "Close comparison", "Закрыть сравнение"),
    ("/file ", "Open a local file", "Открыть локальный файл"),
    ("/find ", "Find text in the reader", "Найти в тексте"),
    ("/focus ", "Rank passages by topic", "Отобрать фрагменты по теме"),
    ("/full", "Toggle full text", "Полный текст или выжимка"),
    ("/links", "Browse outgoing links", "Ссылки на странице"),
    ("/copy", "Copy for AI", "В буфер для ИИ"),
    ("/save ", "Save to a new .txt or .md", "Сохранить в новый .txt или .md"),
    ("/back", "Go back", "Назад"),
    ("/forward", "Go forward", "Вперёд"),
    ("/home", "Start a new search", "На главный экран"),
    ("/lang", "Switch language", "Сменить язык"),
    ("/quit", "Exit eye", "Выйти из eye"),
)

SOURCES = {
    "auto": ("Web with fallbacks", "Веб с резервными источниками"),
    "web": ("DuckDuckGo", "DuckDuckGo"),
    "docs": ("Documentation of a technology", "Документация технологии из запроса"),
    "mdn": ("MDN web documentation", "MDN, документация для веба"),
    "wiki": ("Wikipedia", "Википедия"),
    "github": ("GitHub repositories", "Репозитории GitHub"),
    "hn": ("Hacker News", "Hacker News"),
    "wiby": ("Independent sites", "Независимые сайты"),
    "stack": ("Stack Overflow", "Stack Overflow"),
    "papers": ("Crossref publications", "Публикации Crossref"),
    "news": ("Bing News", "Новости Bing"),
    "youtube": ("YouTube videos", "Видео YouTube"),
    "reddit": ("Reddit discussions", "Обсуждения Reddit"),
    "all": ("All keyless providers", "Все источники без ключа"),
    "brave": ("Brave Search · API key", "Brave Search · нужен ключ API"),
}

BUDGETS = (
    ("auto", "Automatic", "Автоматически"),
    ("150", "Quick look", "Быстрый обзор"),
    ("400", "Short read", "Краткая выжимка"),
    ("800", "Details and examples", "Детали и примеры"),
    ("1500", "Extended context", "Расширенный контекст"),
    ("2000", "Long read", "Длинный текст"),
    ("8000", "Large context", "Большой контекст"),
)


def language():
    value = os.getenv("EYE_LANG") or locale.getlocale()[0] or "en"
    return "ru" if value.lower().startswith("ru") else "en"


@dataclass(frozen=True)
class Choice:
    value: str
    label: str
    detail: str


def choices(line, lang, home):
    ru = int(lang == "ru")
    if home and not line:
        commands = {item[0].strip(): item for item in COMMANDS}
        return [
            Choice(commands[key][0], commands[key][1 + ru], key)
            for key in ("/agent", "/chat", "/note", "/file", "/demo")
        ]
    if not line.startswith("/"):
        return []
    cmd, space, query = line.partition(" ")
    if space and cmd == "/source":
        items = [Choice("/source " + s, s, SOURCES[s][ru]) for s in PROVIDERS]
    elif space and cmd == "/budget":
        items = [Choice("/budget " + item[0], item[0], item[1 + ru]) for item in BUDGETS]
    elif space:
        return []
    else:
        items = [Choice(item[0], item[0].strip(), item[1 + ru]) for item in COMMANDS]
        query = cmd[1:]
    query = query.casefold().strip()
    matches = [
        item for item in items if query in item.label.casefold() or query in item.detail.casefold()
    ]
    return sorted(matches, key=lambda item: not item.label.casefold().lstrip("/").startswith(query))
