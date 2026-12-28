"""The same public behavior must hold for portable and native wheels."""

from random import Random

import pytest

from eye import _native, changes, compact
from eye.read import Document


@pytest.mark.parametrize(
    "block,expected",
    [
        ("Ab. " + "B" * 595, ["Ab. " + "B" * 595]),
        ("Ab. " + "B" * 596, ["Ab.", "B" * 596]),
        ("x" * 239 + " " + "y" * 361, ["x" * 239 + " " + "y" * 360, "y"]),
        ("x" * 240 + " " + "y" * 360, ["x" * 240, "y" * 360]),
        ("😀" * 599 + "。\t音！\x1c文？  ", ["😀" * 599 + "。", "音！", "文？"]),
        ("я" * 600 + "\u2003 \t!" + "z" * 600, ["я" * 600, "!" + "z" * 599, "z"]),
        ("~~~\n" + "a. " * 800 + "\n~~~", ["~~~\n" + "a. " * 800 + "\n~~~"]),
        ("Ab.\n" * 1000, ["Ab."] * 1000),
        ("A.\n" * 200, ["A.\n" * 199 + "A."]),
        ("Ab (нем. Ab. Ab) г. Ab. ab. " + "Я" * 600, ["Ab (нем. Ab. Ab) г. Ab. ab.", "Я" * 600]),
        ("a" * 120_003, ["a" * 600] * 200 + ["aaa"]),
    ],
    ids=[
        "short",
        "exact",
        "239",
        "240",
        "unicode",
        "spaces",
        "code",
        "dense",
        "initials",
        "brackets",
        "long",
    ],
)
def test_segment_boundaries(block, expected):
    assert list(compact.segments(block)) == expected


def test_unicode_duplicate_counts_and_order():
    previous = ["Old", " b  c ", "b\tc", "A", "A", "\x1f", "語"]
    blocks = ["A", " A ", "A  ", "語", "b\u00a0c", "😀", ""]
    doc = Document("New", "stdin", "text", blocks)
    delta, added, removed = changes.build_delta(doc, previous, "😀")
    assert (added, removed) == (3, 2)
    assert delta.blocks == ["3 added · 2 removed", "+ 😀", "− Old", "− b\tc", "+ New", "+ A  "]


@pytest.mark.parametrize("special", ["\x00", "\ud800"])
def test_unrepresentable_input_uses_python(special):
    row = "a" * 600 + special
    assert list(compact.segments(row)) == ["a" * 600, special]
    delta, added, removed = changes.build_delta(Document("Doc", "stdin", "text", [row]), ["Doc"])
    assert (added, removed, delta.blocks[1]) == (1, 0, "+ " + row)


def test_portable_mode(monkeypatch):
    monkeypatch.setenv("EYE_PURE_PYTHON", "1")
    assert _native._load() is None


def test_native_matches_python(monkeypatch):
    if not _native.available():
        pytest.skip("Portable build")
    rng = Random(587)
    vocabulary = ["A", "a", "A\tA", " A  A ", "\x1c", "😀。", "Café", "語", ""]
    for _ in range(120):
        current = rng.choices(vocabulary, k=rng.randrange(1, 60))
        previous = rng.choices(vocabulary, k=rng.randrange(60))
        assert _native.changes(current, previous) == (
            list(changes.difference(current, previous)),
            list(changes.difference(previous, current)),
        )
    blocks = [
        "".join(rng.choice(vocabulary) * rng.randint(1, 650) for _ in range(8)) + "x" * 600
        for _ in range(50)
    ]
    # Abbreviations, initials and brackets, near each other and far apart.
    parts = [
        "Ab. ",
        "ab. ",
        "г. ",
        "Я.",
        "(",
        ") ",
        "([",
        "! ",
        "？",
        "\u2003",
        "é",
        "ǅ. ",
        "x" * 290,
    ]
    blocks += ["".join(rng.choices(parts, k=400)) for _ in range(150)]
    doc = Document("Mixed", "stdin", "text", blocks[:3])
    pieces = [_native.segments(b) for b in blocks]
    result = compact.render([doc], "Café", 95)
    with monkeypatch.context() as patch:
        patch.setattr(_native, "_lib", None)
        assert pieces == [list(compact.segments(b)) for b in blocks]
        assert compact.render([doc], "Café", 95) == result
