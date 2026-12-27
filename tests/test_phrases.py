"""Every fixed error a desktop action can raise needs Russian text without CLI flags."""

import ast
import re
from importlib.resources import files

import pytest

from eye.phrases import explain

# Messages for programs, developers or commands that the desktop never runs.
SKIP = {"--pages needs a PDF URL, --file or stdin", "For a local document use eye --file PATH"}
SKIP |= {"Pass up to 5 URLs or shortcuts. Use --focus for terms"}
SKIP |= {"Clipboard unavailable. Try /save or redirect the output"}
MODULES = "net pdf read intake engine search social compact changes extras desk agents".split()


def messages():
    for module in MODULES:
        source = files("eye").joinpath(module + ".py").read_text(encoding="utf-8")
        for node in ast.walk(ast.parse(source)):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", "") != "EyeError":
                continue
            for arg in node.args:
                if isinstance(arg, ast.Constant) and arg.value not in SKIP:
                    yield arg.value


@pytest.mark.parametrize("message", sorted(set(messages())))
def test_translation(message):
    ru, en = explain(message, True), explain(message, False)
    assert re.search("[а-яё]", ru, re.I), ru
    for text in (ru, en):
        assert not re.search(r"--\w|(?<!\w)/(?:full|save)\b|\beye -", text), text


def test_dynamic_parts_and_joined_notes():
    text = "example.org returned HTTP 404 (kept search snippet) | wiki: no results"
    assert explain(text, False) == text
    assert "example.org ответил ошибкой HTTP 404" in explain(text, True)
    assert "wiki: ничего не найдено" in explain(text, True)
    note = "PDF has 214 pages. Select up to 60 with --pages 1-60"
    assert "214" in explain(note, True) and "--pages" not in explain(note, False)
    reply = "openai · HTTP 429 · rate limit or quota reached · retry after 30 s"
    assert explain(reply, True).endswith("квота · повторить через 30 с")
