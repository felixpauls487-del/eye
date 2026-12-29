import json
from urllib.parse import parse_qs, urlsplit

import pytest

from eye import answers, engine
from eye.compact import render
from eye.net import EyeError, Response, refused
from eye.read import Document

SITE = "https://stackoverflow.com"
CODE = "<p>Use a generator:</p><pre><code>for x in rows:\n    yield x &lt; 5\n</code></pre>"


def post(number, score, body=CODE, **extra):
    return {
        "answer_id": number,
        "question_id": 7,
        "owner": {"display_name": "Ann &amp; Bob"},
        "score": score,
        "creation_date": 1262304000,  # 2010-01-01
        "body": body,
        **extra,
    }


def question(count, **extra):
    return {
        "question_id": 7,
        "title": "What does &quot;yield&quot; do?",
        "link": SITE + "/questions/7/what-does-yield-do",
        "answer_count": count,
        "owner": {},
        "score": 12,
        "creation_date": 1230768000,  # 2009-01-01
        "body": "<p>I see it in a loop.</p>",
        **extra,
    }


@pytest.fixture
def serve(monkeypatch):
    """Answer API paths from a table."""
    pages, seen = {}, []

    def get(url):
        parts = urlsplit(url)
        assert (parts.scheme, parts.hostname) == ("https", "api.stackexchange.com")
        path = parts.path.removeprefix("/2.3/")
        seen.append((path, parse_qs(parts.query)))
        if isinstance(pages.get(path), EyeError):
            raise pages[path]
        return Response(url, json.dumps({"items": pages.get(path, [])}), "application/json")

    monkeypatch.setattr(answers, "get", get)
    return pages, seen


def test_question_with_answers(serve):
    pages, seen = serve
    pages["questions/7"] = [question(9, accepted_answer_id=2)]
    pages["questions/7/answers"] = [
        post(1, 90, last_edit_date=1704067200),  # 2024-01-01
        post(2, 40, is_accepted=True),
        *(post(n, 10 - n) for n in range(3, 8)),
    ]
    doc = engine.lookup([SITE + "/questions/7/what-does-yield-do"]).docs[0]
    assert (doc.title, doc.source) == ('What does "yield" do?', "answers")
    assert doc.blocks[:5] == [
        "Question by unknown · 9 answers, 4 shown · 12 votes · 2009-01-01",
        "[question] I see it in a loop.",
        f"Answer by Ann & Bob · accepted · 40 votes · 2010-01-01 · {SITE}/a/2",
        "[a/2 accepted 2010] Use a generator:",
        "~~~ a/2\nfor x in rows:\n    yield x < 5\n~~~",
    ]
    assert doc.blocks[5].startswith(
        "Answer by Ann & Bob · 90 votes · 2010-01-01, edited 2024-01-01"
    )
    assert doc.blocks[6] == "[a/1 2024] Use a generator:"
    assert sum(block.startswith("Answer by") for block in doc.blocks) == answers.SHOWN
    assert all(query["site"] == ["stackoverflow.com"] for _, query in seen) and len(seen) == 2


def test_accepted_answer_with_few_votes_is_fetched(serve):
    pages, seen = serve
    pages["questions/7"] = [question(30, accepted_answer_id=50)]
    pages["questions/7/answers"] = [post(n, 100 - n) for n in range(1, 11)]
    pages["answers/50"] = [post(50, 1, is_accepted=True)]
    doc = engine.lookup([SITE + "/q/7/123"]).docs[0]
    replies = [block for block in doc.blocks if block.startswith("Answer by")]
    assert len(replies) == 4 and replies[0].endswith("/a/50") and "accepted" in replies[0]
    assert len(seen) == 3


@pytest.mark.parametrize(
    "link", ["/a/2", "/a/2/99", "/questions/7/what-does-yield-do/2", "/questions/7/title#2"]
)
def test_answer_link_puts_that_answer_first(serve, link):
    pages, seen = serve
    pages["answers/2"] = [post(2, 40)]
    pages["questions/7"] = [question(9)]
    doc = engine.lookup([SITE + link]).docs[0]
    assert doc.url == SITE + "/a/2" and doc.title == 'What does "yield" do?'
    assert doc.blocks[0].startswith("Answer by") and doc.blocks[-1].startswith("[question]")
    assert len(seen) == 2


def test_question_text_can_be_missing(serve):
    pages, _ = serve
    bare = question(1)
    del bare["body"]
    pages["questions/7"], pages["questions/7/answers"] = [bare], [post(1, 90)]
    doc = engine.lookup([SITE + "/questions/7"]).docs[0]
    assert doc.blocks[0].startswith("Question by unknown · 1 answer")
    assert doc.blocks[1].startswith("Answer by Ann & Bob") and "~~~ a/1" in doc.blocks[3]


def test_question_without_answers(serve):
    pages, seen = serve
    pages["questions/7"] = [question(0)]
    doc = engine.lookup([SITE + "/questions/7"]).docs[0]
    assert doc.blocks[0].startswith("Question by unknown · 0 answers · 12 votes")
    assert len(doc.blocks) == 2 and len(seen) == 1


def test_missing_question(serve):
    with pytest.raises(EyeError, match="does not exist or was deleted"):
        engine.lookup([SITE + "/questions/8"])


@pytest.mark.parametrize("status", [400, 403, 429])
def test_daily_limit_keeps_the_search_snippet(serve, status):
    pages, _ = serve
    pages["questions/7"] = refused("api.stackexchange.com", status)
    found = Document("Yield", SITE + "/questions/7/yield", "stack", ["12 votes · 9 answers"])
    view = engine.open_results([found], "yield")
    assert view.docs == [found]
    assert "daily limit" in view.warnings[0] and "kept search snippet" in view.warnings[0]


def test_other_network_errors_stay_as_they_are(serve):
    pages, _ = serve
    pages["questions/7"] = EyeError("api.stackexchange.com returned HTTP 500")
    with pytest.raises(EyeError, match="HTTP 500"):
        engine.lookup([SITE + "/questions/7"])


def test_every_passage_names_its_answer(serve):
    pages, _ = serve
    text = "This sentence explains one more detail of it. " * 60
    body = f"<p>{text}</p><ul><li>One</li><li>Two</li></ul><p>{'x' * 1500}</p>{CODE}"
    pages["answers/2"] = [post(2, 40, body)]
    pages["questions/7"] = [question(1)]
    doc = engine.lookup([SITE + "/a/2"]).docs[0]
    own = doc.blocks[1 : doc.blocks.index("Question by unknown · 1 answer · 12 votes · 2009-01-01")]
    assert len(own) > 6
    assert all(block.startswith(("[a/2 2010] ", "~~~ a/2\n")) for block in own)
    assert all(len(block) < 600 for block in own)
    assert "[a/2 2010]" in render([doc], "detail", 120).text


@pytest.mark.parametrize(
    ("link", "site"),
    [
        ("https://www.stackoverflow.com/q/7", "stackoverflow.com"),
        ("https://ru.stackoverflow.com/questions/7", "ru.stackoverflow.com"),
        ("https://superuser.com/questions/7/title", "superuser.com"),
        ("https://unix.stackexchange.com/questions/7", "unix.stackexchange.com"),
    ],
)
def test_sister_sites(serve, link, site):
    pages, seen = serve
    pages["questions/7"] = [question(0)]
    engine.lookup([link])
    assert seen[0][1]["site"] == [site]


@pytest.mark.parametrize(
    "link",
    [
        SITE + "/questions/tagged/python",
        SITE + "/questions",
        SITE + "/users/7/ann",
        "https://example.org/questions/7",
        "https://notstackoverflow.com/questions/7",
        "https://stackoverflow.com.example.org/questions/7",
    ],
)
def test_other_links_are_left_alone(link):
    assert answers.answer_link(urlsplit(link)) is None
