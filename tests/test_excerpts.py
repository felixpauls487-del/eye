"""An excerpt should keep the passage that answers the question."""

import pytest

from eye.compact import CUT, FLOOR, rank, render, sentences, shorter, tokens
from eye.html import Caption
from eye.read import Document

FILLER = [f"Paragraph {i} describes gardens, music and the weather of spring." for i in range(60)]


def test_a_long_paragraph_competes_by_its_sentences():
    noise = " ".join(f"Sentence {i} is about trains and stations." for i in range(6))
    text = f"{noise} The cache expires after ten minutes. {noise}"
    found = render([Document("T", "u", "text", [*FILLER, text])], "cache expires", 90).text
    assert "The cache expires after ten minutes." in found
    assert found.count("trains") < 8


@pytest.mark.parametrize("mark", ["", "[p.12] ", "[a/231855 accepted 2024] "])
def test_every_part_keeps_its_page_or_answer_number(mark):
    text = mark + " ".join(f"This is sentence number {i} of the passage." for i in range(20))
    parts = list(shorter(text))
    assert len(parts) > 2 and all(part.startswith(mark) for part in parts)
    assert all(len(part) <= CUT + len(mark) for part in parts)
    assert " ".join(part.removeprefix(mark) for part in parts) == text.removeprefix(mark)


def test_code_and_single_long_sentences_stay_whole():
    code = "~~~\n" + "\n".join(f"line_{i} = call({i}). Next" for i in range(40)) + "\n~~~"
    assert list(shorter(code)) == [code]
    assert list(shorter("word " * 200)) == [("word " * 200)]


@pytest.mark.parametrize(
    "text",
    [
        "Свет (от др.-греч. φῶς — «свет», нем. Licht. Ср. лат. Lux) виден. Он быстрый.",
        "А. С. Пушкин родился в 1799 г. в Москве. Он поэт.",
        "J. R. R. Tolkien wrote it, e.g. in Oxford. It sold well.",
        "It costs approx. five euros, i.e. little. Try it.",
        "Yahoo! is a company (see p. 5. Also Note 2). It is old.",
        "Use a map (see below. A list is slow. Try it! Then compare.",
        "First: a) read. b) write. Then stop.",
    ],
)
def test_a_sentence_goes_on_after_an_abbreviation_and_in_brackets(text):
    ends = {"Он", "It", "Try", "A", "Then"}
    parts = list(sentences(text))
    assert " ".join(parts) == text and len(parts) == text.count("See") + (4 if "map" in text else 2)
    assert all(part.split()[0] in ends for part in parts[1:])


def test_a_heading_counts_for_the_text_below_it():
    answer = "Set the timeout as a number of seconds."

    def score(gap):
        between = [f"Something else entirely, part {i}." for i in range(gap)]
        rows = rank(
            [*FILLER, "Requests", *between, answer, "Requests are sent."], "requests timeout"
        )
        return next(value for value, _, text in rows[0] if text == answer)

    # Far below, the heading no longer describes the text.
    assert score(0) > score(20) + 3


@pytest.mark.parametrize(
    "question,answer",
    [
        ("что такое docker", "Docker — программное обеспечение для запуска приложений."),
        ("кто такой Гагарин", "Ю\u0301рий Гага\u0301рин — первый человек в космосе."),
        ("what is a goroutine", "A goroutine is a lightweight thread."),
        ("What's photosynthesis", "In plants, photosynthesis is how light becomes food."),
        ("что такое свет", "Свет[1] (от др.-греч. φῶς, лат. Lux (люкс)) — вид излучения."),
        (
            "что такое машинное обучение",
            "Машинное обучение (англ. Machine learning) — класс методов.",
        ),
    ],
)
def test_a_question_about_meaning_gets_the_definition(question, answer):
    name = answer.split(" is ")[0].split(" — ")[0].split()[-1].replace("\u0301", "")
    noise = [f"{name} appears in example {i}, {name} again." for i in range(30)]
    text = render([Document("T", "u", "text", [*noise[:8], answer, *noise[8:]])], question, 70).text
    assert answer in text


def test_the_first_definition_counts_most():
    answer = "A volcano is an opening in the crust of a planet."
    later = [f"The volcano is number {i} on the list of the tallest mountains." for i in range(90)]
    table = [f"Row {i} | {i * 7}" for i in range(80)]
    rows = rank([*table, "The volcano - a photo", answer, *later], "what is a volcano")[0]
    assert answer in [text for _, _, text in rows[:2]]


def test_a_caption_stands_behind_the_text():
    caption = Caption("Hypnosis is shown to students in Paris")
    text = ["Hypnosis is a state of focused attention.", "Some doctors use hypnosis against pain."]
    blocks = [caption, *FILLER[:9], text[1], *FILLER[9:], text[0]]
    rows, hits = rank(blocks, "what is hypnosis")
    assert [piece for _, _, piece in rows[:3]] == [*text, caption] and len(hits) == 3
    # It is no heading, so the paragraph below it does not follow.
    found = render([Document("T", "u", "text", [caption, *FILLER])], "hypnosis", 200).text
    assert caption in found and FILLER[0] not in found
    # The text next to a match explains it, a caption between them does not.
    found = render(
        [Document("T", "u", "text", [*FILLER, "Hypnosis:", Caption("Paris"), "A nap."])],
        "hypnosis",
        99,
    )
    assert "A nap." in found.text and "Paris" not in found.text


def test_question_words_are_not_the_subject():
    blocks = [*FILLER, "This is what happens.", "The log keeps every change until a checkpoint."]
    first = rank(blocks, "what is the log")[0][0][2]
    assert first.startswith("The log keeps")
    # Without other words they still count.
    assert rank([*FILLER, "To be or not to be."], "to be")[0][0][2].startswith("To be")


def test_a_short_page_is_not_cut_to_a_quarter():
    doc = Document("T", "u", "text", [f"Step {i}: turn the wheel {i} times." for i in range(60)])
    report = render([doc], "wheel")
    assert report.stats["before"] > FLOOR > report.stats["before"] / 4
    assert FLOOR * 0.9 < tokens(report.text) <= FLOOR
