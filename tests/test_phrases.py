"""Every fixed error on screen needs Russian text. The desktop never shows CLI flags."""

import ast
import re
import socket
import ssl
from importlib.resources import files

import pytest
from urllib3 import exceptions as errors

from eye import net
from eye.llms import EXAMPLE
from eye.net import EyeError, refused, unreachable
from eye.packages import EXAMPLES
from eye.phrases import explain, explain_terminal
from eye.read import THIN
from eye.search import OFFER, OWN

# Messages for programs, developers or commands that the desktop never runs.
SKIP = {"--pages needs a PDF URL, --file or stdin", "For a local document use eye --file PATH"}
SKIP |= {"Pass up to 5 URLs or shortcuts. Use --focus for terms"}
SKIP |= {"Clipboard unavailable. Try /save or redirect the output"}
# Caught by its own reader and never shown.
INTERNAL = {"Not a diff"}
SKIP |= INTERNAL
MODULES = "net pdf read intake engine search social compact changes extras desk agents repos packages answers llms".split()


def messages(modules=MODULES, skip=SKIP):
    for module in modules:
        source = files("eye").joinpath(module + ".py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") != "EyeError":
                continue
            for arg in node.args:
                if isinstance(arg, ast.Constant) and arg.value not in skip:
                    yield arg.value


@pytest.mark.parametrize("message", sorted(set(messages())))
def test_translation(message):
    ru, en = explain(message, True), explain(message, False)
    assert re.search("[а-яё]", ru, re.I), ru
    for text in (ru, en):
        assert not re.search(r"--\w|(?<!\w)/(?:full|save)\b|\beye -", text), text


@pytest.mark.parametrize("message", sorted(set(messages([*MODULES, "shell"], INTERNAL))))
def test_terminal_translation(message):
    ru = explain_terminal(message)
    assert re.search("[а-яё]", ru, re.I), ru
    # The terminal has no reading options, buttons or list of open sources.
    assert not re.search("параметрах чтения|нажмите|один источник|другом окне", ru, re.I), ru


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("No previous view", "Назад идти некуда"),
        ("No next view", "Вперёд идти некуда"),
        ("Choose a source from auto  web", "Выберите источник поиска: auto  web"),
        ("Choose a source", "Укажите файлы или ссылки после /batch"),
        ("Choose up to five numbers from 1 to 7", "Выберите до пяти номеров от 1 до 7"),
        ("Could not save file (OSError)", "Не удалось сохранить файл (OSError)"),
        (
            "PDF has 5 pages. Select up to 60 with --pages 1-5",
            "В PDF страниц: 5. Запустите eye с --pages 1-5, не больше 60 за раз",
        ),
        (
            "source 2: example.org returned HTTP 404 (kept search snippet)",
            "источник 2: example.org ответил ошибкой HTTP 404 (оставлено описание из поиска)",
        ),
        (
            "Incomplete comparison. Use /full or increase the budget.",
            "Часть изменений скрыта. Введите /full или увеличьте бюджет.",
        ),
    ],
)
def test_terminal_hints(message, expected):
    assert explain_terminal(message) == expected


def test_the_offer_of_a_wider_search():
    note = f"web: DuckDuckGo unavailable. {OWN}. {OFFER}"
    assert explain_terminal(note).endswith("введите /keenable")
    for ru, place in ((True, "в настройках"), (False, "in Settings")):
        assert explain(note, ru).endswith(place) and "--" not in explain(note, ru)
    assert "Использую Keenable" in explain("web: DuckDuckGo is slow. Using Keenable", True)


@pytest.mark.parametrize(
    ("exc", "en", "ru"),
    [
        (socket.gaierror(11001, "x"), "Cannot find the site x.org.", "Сайт x.org не найден."),
        (errors.SSLError("x"), "The certificate of x.org is not", "У x.org недействительный"),
        (ssl.SSLError("x"), "The certificate of x.org is not", "У x.org недействительный"),
        (errors.ReadTimeoutError(None, "", ""), "x.org did not answer", "x.org не ответил"),
        (TimeoutError(), "x.org did not answer", "x.org не ответил"),
        (errors.NewConnectionError(None, ""), "Cannot connect to x.org.", "Не удалось подключит"),
        (ConnectionResetError(), "Cannot connect to x.org.", "Не удалось подключит"),
    ],
)
def test_reasons_without_an_answer(exc, en, ru):
    message = str(unreachable("x.org", exc))
    assert message.startswith(en) and explain(message, True).startswith(ru)
    assert "Error" not in message and "(" not in message


@pytest.mark.parametrize(
    ("status", "en", "ru"),
    [
        (403, "Open it in a browser", "Откройте её в браузере"),
        (404, "There is no such page", "Такой страницы нет"),
        (429, "try again later", "попробуйте позже"),
        (503, "The site has a problem, try again later", "На сайте неполадки, попробуйте позже"),
    ],
)
def test_answers_without_a_page(status, en, ru):
    message = str(refused("x.org", status))
    # Other modules look for this part.
    assert message.startswith(f"x.org returned HTTP {status}")
    assert explain(message, False).endswith(en) and explain(message, True).endswith(ru)


@pytest.mark.parametrize(
    ("left", "ru"), [("0", "Слишком много запросов"), ("9", "не показывает эту страницу")]
)
def test_a_used_up_limit_is_not_a_closed_page(monkeypatch, left, ru):
    class Pool:
        """Answers like urllib3, without a network."""

        status, headers = 403, {"X-RateLimit-Remaining": left}

        def __init__(self, *args, **options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def urlopen(self, *args, **options):
            return self

    monkeypatch.setattr(net, "public_ip", lambda host, port: "192.0.2.1")
    monkeypatch.setattr(net.urllib3, "HTTPSConnectionPool", Pool)
    with pytest.raises(EyeError) as error:
        net.fetch("https://api.github.com/search/repositories?q=x")
    assert "returned HTTP 403" in str(error.value) and ru in explain(str(error.value), True)


def test_the_kind_of_a_file():
    note = "eye reads pages, text and PDF, but this is image/png"
    assert explain(note, True).endswith("а по этой ссылке image/png")


def test_page_without_content():
    note = f"source 1: {THIN}"
    assert explain_terminal(note).startswith("источник 1: Текста почти нет.")
    assert "--render" in explain_terminal(note)
    for ru in (True, False):
        assert "--" not in explain(THIN, ru) and explain(THIN, ru) != THIN


def test_source_messages():
    assert explain("Package not found: zod", True) == "Пакет не найден: zod"
    assert explain(EXAMPLES, True).startswith("Нужен адрес вида pypi:httpx")
    assert explain(EXAMPLE, True).startswith("Нужен адрес вида docs:react.dev")
    assert explain("These pages do not mention: cron", True) == "На этих страницах нет слов: cron"
    note = "x.org has no llms.txt, so eye cannot find its pages. Use a search"
    assert (
        explain(note, True) == "На сайте x.org нет списка страниц llms.txt. Воспользуйтесь поиском"
    )
    note = (
        "No page in https://x.org/llms.txt matches these words. Try its other lists: docs:x.org/a"
    )
    assert explain(note, True).endswith("словами. На сайте есть другие списки: docs:x.org/a")
    assert explain("This file has 12 lines", True) == "Строк в файле: 12"
    note = "source 1: Changes are not available. Showing the description only."
    assert explain_terminal(note) == ("источник 1: Изменения недоступны. Показано только описание.")


def test_connection_errors_name_no_flags():
    place = r"C:\Users\me\.cursor\mcp.json"
    for message, ru, en in (
        (
            f"{place} is not plain JSON, for example because of comments, so eye did not change it. "
            "Repeat the command with --print and add the entry by hand",
            "добавьте её вручную",
            "by hand",
        ),
        (f"{place} has an unexpected shape, so eye did not change it", "устроен необычно", "shape"),
        (
            "Claude Code is not on PATH. Install it, then run: claude mcp add --transport stdio eye",
            "Установите его",
            "Install it",
        ),
        ("Claude Code did not add eye: scope is invalid", "не добавил eye: scope", "scope"),
        ("Could not connect eye (PermissionError): denied", "(PermissionError): denied", "denied"),
    ):
        for text, part in ((explain(message, True), ru), (explain(message, False), en)):
            assert part in text and "--" not in text, text
        assert place not in message or place in explain(message, True)


def test_dynamic_parts_and_joined_notes():
    text = "example.org returned HTTP 404 (kept search snippet) | wiki: no results"
    assert explain(text, False) == text
    assert "example.org ответил ошибкой HTTP 404" in explain(text, True)
    assert "wiki: ничего не найдено" in explain(text, True)
    note = "PDF has 214 pages. Select up to 60 with --pages 1-60"
    assert "214" in explain(note, True) and "--pages" not in explain(note, False)
    reply = "openai · HTTP 429 · rate limit or quota reached · retry after 30 s"
    assert explain(reply, True).endswith("квота · повторить через 30 с")
