"""Focus should find other forms of a word without losing exact matches."""

import time

import pytest

from eye.compact import nearby, ranked, render, tokens
from eye.forms import keys
from eye.read import Document

FILLER = [f"Unrelated paragraph {i} covers weather, gardens and music." for i in range(40)]


def best(focus, *passages):
    """The top passage when the relevant ones come last."""
    return ranked([*FILLER, *passages], focus)[0][2]


@pytest.mark.parametrize(
    "pair",
    [
        "cancel cancelled",
        "cancel cancellation",
        "shielding shield",
        "queries query",
        "caching caches",
        "installation install",
        "documentation document",
        "running run",
        "embedding embed",
        "отмена отмены",
        "отменить отменим",
        "индексацию индексирование",
        "утечками утечка",
        "память памяти",
        "система систем",
        "удаление удалить",
        "объём объема",
    ],
)
def test_forms_share_a_key(pair):
    first, second = pair.split()
    assert keys(first) & keys(second)


@pytest.mark.parametrize(
    "pair",
    [
        "station state",
        "string str",
        "filled file",
        "general generate",
        "format form",
        "float flow",
        "порт портал",
        "страница страна",
        "поток потолок",
        "notes not",
        "notation not",
        "duration during",
        "news new",
        "тема тем",
        "часть часто",
    ],
)
def test_different_words_stay_apart(pair):
    first, second = pair.split()
    assert not keys(first) & keys(second)


@pytest.mark.parametrize(
    ("focus", "passage"),
    [
        ("cancel task", "Tasks can be cancelled at any time."),
        ("отмена", "Перед выходом дождитесь отмены."),
        ("C", "The C library is small."),
        ("c", "The C library is small."),
    ],
)
def test_focus_finds_the_passage(focus, passage):
    assert best(focus, passage) == passage


def test_function_words_add_no_noise():
    noise = [f"Item {i} is not available here." for i in range(20)]
    answer = "Meeting notes are saved as Markdown."
    scores = {piece: score for score, _, piece in ranked([*FILLER, *noise, answer], "notes")}
    plain = {piece: score for score, _, piece in ranked([*FILLER, *noise, answer], "")}
    assert scores[answer] > plain[answer]
    assert all(scores[piece] == plain[piece] for piece in noise)


def test_exact_match_wins():
    exact, other = "Notes on how to cancel it.", "Notes on how it cancelled."
    assert best("cancel", other, exact) == exact


def test_common_letters_are_not_topics():
    order = [piece for _, _, piece in ranked(FILLER, "a")]
    assert order == [piece for _, _, piece in ranked(FILLER, "")]


def test_long_passage_is_clipped_around_another_form():
    text = "Filler words here. " * 30 + "The shield protects it. " + "More filler words. " * 30
    doc = Document("Doc", "https://example.org", "page", ["~~~\n" + text + "\n~~~"])
    report = render([doc], "shielding", 80)
    assert "shield" in report.text and tokens(report.text) <= 80


def read(*blocks, focus="install", budget=700):
    doc = Document("Doc", "https://example.org", "page", list(blocks))
    return render([doc], focus, budget).text.split("\n", 2)[2].rstrip("\n")


LONG = [f"Paragraph {i} describes " + "gardens and weather, " * 12 + "today." for i in range(40)]


def test_stops_when_the_matches_run_out():
    answer = "Run the setup file to install it."
    assert read(*LONG[:20], answer, *LONG[20:]) == answer + "\n" + LONG[20]


def test_heading_brings_its_section():
    section = [
        "Download the archive first.",
        "For example:",
        "~~~\ncurl -O a.zip\n~~~",
        "Unpack it.",
    ]
    text = read(*LONG[:20], "How to install", *section, "Next steps", *LONG[20:])
    assert text == "\n".join(["How to install", *section])


def test_code_after_a_match_stays_with_it():
    code = "~~~\napp --quick\n~~~"
    text = read(*LONG[:20], "Setup", "To install, run:", code, "Usage", *LONG[20:])
    assert text == "\n".join(["Setup", "To install, run:", code])


def test_line_above_matching_code_stays_with_it():
    code = "~~~\napp install\n~~~"
    assert read(*LONG[:20], "Do this once:", code, *LONG[20:]) == "Do this once:\n" + code


@pytest.mark.parametrize("focus", ["", "zebra"])
def test_without_a_match_the_budget_is_used(focus):
    doc = Document("Doc", "https://example.org", "page", LONG)
    assert render([doc], focus, 700).stats["after"] > 550


def test_each_source_stops_on_its_own():
    first = Document("A", "https://example.org/a", "page", [*LONG, "Use pip to install it."])
    other = Document("B", "https://example.org/b", "page", LONG)
    report = render([first, other], "install", 1000)
    text, rest = report.text.split("[2] B")
    assert "Use pip to install it." in text and tokens(text) < 100
    assert tokens(rest) > 500


def test_matching_text_still_fills_the_budget():
    rows = [f"Step {i}: install part {i} of the system." for i in range(300)]
    doc = Document("Doc", "https://example.org", "page", rows)
    assert render([doc], "install", 700).stats["after"] > 600


def test_context_after_a_match_is_short():
    # Every line promises something, so none of them ends the search for context.
    rows = [(1, 0, "Install it:"), *((0, i, f"Item {i}:") for i in range(1, 50000))]
    start = time.perf_counter()
    assert len(nearby(rows, [(0, "Install it:")], {0})) == 8
    every = [(i, piece) for _, i, piece in rows]
    assert len(nearby(rows, every, set())) == len(rows)
    assert time.perf_counter() - start < 15  # Quadratic time takes minutes


def test_words_inside_names_find_the_line_that_sets_them():
    code = [
        "~~~ L1-6\ndef wait(timeout):\n    # The default is used without a timeout.\n    return timeout\n~~~",
        "~~~ L10-14\nclass Timeout:\n    def __init__(self, timeout):\n        self.timeout = timeout\n~~~",
        "~~~ L20-21\nDEFAULT_TIMEOUT_CONFIG = Timeout(timeout=5.0)\nDEFAULT_POOLSIZE = 10\n~~~",
        "~~~ L30\nmaxContentLength: -1,\n~~~",
    ]
    for question in ("default timeout", "default pool size"):
        assert "DEFAULT_TIMEOUT_CONFIG" in ranked(code, question)[0][2]
    assert "maxContentLength" in ranked(code, "max content length")[0][2]


def test_names_in_ordinary_text_stay_whole():
    text = ["Set DEFAULT_TIMEOUT in the settings.", "The default timeout is five seconds."]
    assert ranked(text, "default timeout")[0][2] == text[1]
