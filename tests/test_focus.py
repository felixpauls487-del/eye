"""Focus should find other forms of a word without losing exact matches."""

import pytest

from eye.compact import ranked, render, tokens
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
