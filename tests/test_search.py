import json
import time
from urllib.parse import parse_qs, urlsplit

import pytest

from eye import cache, llms, search, sites
from eye.net import EyeError, Response
from eye.phrases import about_keenable
from eye.read import Document


@pytest.fixture(autouse=True)
def rested(monkeypatch):
    monkeypatch.setattr(search, "silent_until", 0)


def result(source, title, body="", url=None):
    slug = title.replace(" ", "-")
    return Document(title, url or f"https://{source}.example/{slug}", source, [body])


def test_unrelated_results_are_dropped():
    docs = [
        result("wiki", "MrBeast", "He co-founded a cleanup project. Fans react to every video."),
        result("hn", "React 19 released", "120 points"),
        result("stack", "React useEffect cleanup", "9 votes"),
        result("docs", "useEffect", "", "https://react.dev/reference/useEffect.md"),
    ]
    found = [doc.title for doc in search.rank("react useEffect cleanup", docs)]
    assert set(found) == {"React useEffect cleanup", "useEffect"}


def test_an_encyclopedia_article_beats_questions_about_the_word():
    docs = [
        result("stack", "Image moving at the Speed of Light", "3 votes"),
        result("wiki", "Speed of light", "299 792 458 metres per second"),
        result("wiki", "Speed of Light (album)", "An album"),
    ]
    for query in ("speed of light", "what is the speed of light"):
        assert search.rank(query, docs)[0].title == "Speed of light"


def test_the_order_of_a_source_decides_between_equal_results():
    docs = [
        result("wiki", "Гагарин, Юрий Алексеевич", "Советский космонавт"),
        result("wiki", "Гагарины", "Дворянский род"),
        result("wiki", "Гагарин (город)", "Город в Смоленской области"),
    ]
    assert [doc.title for doc in search.rank("кто такой гагарин", docs)][0] == docs[0].title
    hole = [result("stack", "Черная дыра в сети"), result("wiki", "Чёрная дыра", "Область")]
    assert search.rank("черная дыра", hole)[0].source == "wiki"


def test_a_question_without_answers_comes_later():
    docs = [
        result("stack", "Vite proxy fails", "9 votes · 0 answers · vite"),
        result("stack", "Vite proxy setup", "1 votes · 2 answers · answered · vite"),
    ]
    assert search.rank("vite proxy", docs)[0].title == "Vite proxy setup"


def test_several_sources_share_the_first_places():
    docs = [result("stack", f"Docker compose healthcheck {n}", "5 votes") for n in range(5)]
    docs.append(result("docs", "Compose healthcheck", "", "https://docs.docker.com/compose/"))
    assert "docs" in {doc.source for doc in search.rank("docker compose healthcheck", docs)[:3]}


def test_rare_words_decide_and_a_partial_match_is_better_than_nothing():
    docs = [result("docs", f"API part {n}") for n in range(6)] + [result("hn", "API pricing")]
    assert search.rank("api pricing", docs)[0].title == "API pricing"
    lake = result("wiki", "Байкал", "Озеро в Сибири")
    code = result("mdn", "flatMap", "глубина вложенности массива")
    assert search.rank("байкал глубина", [code, lake]) == [lake]
    assert search.rank("zebra", [code, lake]) == []
    assert search.rank("ada lovelace", [result("stack", "Adapter in Android")]) == []


@pytest.mark.parametrize(
    "query,topic",
    [
        ("what is the speed of light", "speed of light"),
        ("что такое docker простыми словами", "docker"),
        ("docker copy vs add", "docker copy add"),
        ("c++ vs rust", "c++ rust"),
        ("the", "the"),
    ],
)
def test_sources_get_the_topic(query, topic):
    assert search.topic(query) == topic


@pytest.mark.parametrize(
    "query,expected",
    [
        ("React hooks", ("react.dev", "react", "hooks")),
        ("next.js route handlers", ("nextjs.org/docs", "next js", "route handlers")),
        ("claude code hooks", ("code.claude.com/docs", "claude code", "hooks")),
        ("reactor design", ("", "", "")),
        ("docker", ("", "", "")),
    ],
)
def test_known_documentation(query, expected):
    assert sites.known(query) == expected


def test_documentation_of_a_technology(monkeypatch):
    asked = []

    def find(value, words, limit, close):
        asked.append((value, words))
        return [Document("Hooks", "https://react.dev/hooks.md", "docs", ["All hooks"])]

    monkeypatch.setattr(llms, "find", find)
    docs, _ = search.search("react hooks", "docs", 3)
    assert asked == [("docs:react.dev", "hooks")] and docs[0].blocks == ["All hooks"]
    with pytest.raises(EyeError, match="Name a technology"):
        search.search("speed of light", "docs", 3)


def test_russian_queries_go_to_russian_sites(monkeypatch):
    asked = []

    def get(url, **options):
        asked.append(url)
        page = {"title": "Docker", "key": "Docker", "mdn_url": "/ru/docs/Docker", "summary": "S"}
        item = {"title": "Docker", "link": "https://ru.stackoverflow.com/q/1", "score": 2}
        item |= {"answer_count": 1, "tags": ["docker", "linux"]}
        data = {"pages": [page], "documents": [page], "items": [item]}
        return Response(url, json.dumps(data), "application/json")

    monkeypatch.setattr(search, "get", get)
    for name in ("wiki", "mdn", "stack"):
        docs, note = search.collect(name, "что такое docker", 5)
        assert docs[0].title == "Docker" and not note
    assert docs[0].blocks == ["2 votes · 1 answers · docker, linux"]
    wiki, mdn, stack = asked
    assert urlsplit(wiki).hostname == "ru.wikipedia.org" and "locale=ru" in mdn
    assert parse_qs(urlsplit(stack).query)["site"] == ["ru.stackoverflow"]
    assert all("docker" in url and "%D1%87" not in url for url in asked), "only the topic is sent"


def test_a_server_error_is_tried_once_more(monkeypatch):
    calls = []

    def get(url, **options):
        calls.append(url)
        if len(calls) == 1:
            raise EyeError("en.wikipedia.org returned HTTP 500")
        return Response(url, '{"pages": []}', "application/json")

    monkeypatch.setattr(search, "get", get)
    assert search.collect("wiki", "test", 5) == ([], "wiki: no results") and len(calls) == 2


def sources(monkeypatch, web):
    """Replace the providers. `web` returns its results or raises. Returns the calls to it."""
    asked = []

    def collect(name, query, limit):
        if name == "web":
            asked.append(query)
            return web()
        if name == "stack":
            return [result("stack", "Useful topic answer", "1 votes")], ""
        return [], f"{name}: HTTP 403"

    monkeypatch.setattr(search, "collect", collect)
    return asked


def test_the_web_search_comes_first(monkeypatch):
    page = result("web", "Page")
    sources(monkeypatch, lambda: ([page], ""))
    assert search.search("useful topic", "auto", 5) == ([page], [])


def test_a_slow_web_search_is_replaced_and_rests(monkeypatch):
    monkeypatch.setattr(search, "HEDGE", 0.05)

    def slow():
        time.sleep(2)
        return [], "web: Could not read"

    asked = sources(monkeypatch, slow)
    started = time.perf_counter()
    for _ in range(2):
        docs, notes = search.search("useful topic", "auto", 5)
        assert [doc.source for doc in docs] == ["stack"]
        assert len(notes) == 1 and "Using documentation, Stack Overflow" in notes[0]
    assert len(asked) == 1 and time.perf_counter() - started < 1.5


def test_the_next_command_remembers_the_silence(monkeypatch, tmp_path):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path))
    monkeypatch.setattr(cache, "active", True)
    asked = sources(monkeypatch, lambda: ([], "web: Could not read"))
    for _ in range(2):
        search.search("useful topic", "auto", 5)
        monkeypatch.setattr(search, "silent_until", 0)  # A new process
    assert len(asked) == 1
    cache.clear()
    search.search("useful topic", "auto", 5)
    assert len(asked) == 2


def test_an_empty_answer_does_not_pause_the_web_search(monkeypatch):
    asked = sources(monkeypatch, lambda: ([], "web: no results"))
    for _ in range(2):
        assert search.search("useful topic", "auto", 5)[0]
    assert len(asked) == 2


def test_the_usual_reasons_for_nothing_take_one_sentence(monkeypatch):
    offline = "Cannot find the site x.org. Check the address and your internet connection"

    def collect(name, query, limit):
        return [], "docs: Name a technology" if name == "docs" else f"{name}: {answer}"

    monkeypatch.setattr(search, "collect", collect)
    answer = offline
    with pytest.raises(EyeError) as error:
        search.search("zebra", "auto", 5)
    assert str(error.value) == "No source answers. Check your internet connection"
    monkeypatch.setattr(search, "silent_until", 0)
    answer = "no results"
    with pytest.raises(EyeError) as error:
        search.search("zebra", "auto", 5)
    assert str(error.value).startswith("Nothing found. Try other words. web: no results.")
    assert "|" not in str(error.value) and "eye --keenable on" in str(error.value)


def test_nothing_found_explains_every_source(monkeypatch):
    sources(monkeypatch, lambda: ([], "web: DuckDuckGo unavailable"))
    with pytest.raises(EyeError, match="DuckDuckGo unavailable.*wiki: HTTP 403"):
        search.search("zebra", "auto", 5)


def test_words_for_an_action_are_not_the_topic(monkeypatch):
    editor = result("mdn", "Как выбрать текстовый редактор?", "О чём подумать")
    bicycle = result("wiki", "Велосипед", "Колёсное транспортное средство")
    assert search.rank("как выбрать велосипед", [editor, bicycle]) == [bicycle]
    assert search.rank("как выбрать велосипед", [editor]) == []
    # Without another word the action is the topic.
    assert search.rank("как выбрать", [editor]) == [editor]
    asked = []

    def get(url, **options):
        asked.append(parse_qs(urlsplit(url).query)["q"][0])
        return Response(url, '{"pages": []}', "application/json")

    monkeypatch.setattr(search, "get", get)
    search.collect("wiki", "как выбрать горный велосипед", 5)
    assert asked == ["горный велосипед"]


def keenable(monkeypatch, answer):
    """Replace the network. Returns the addresses that eye asks."""
    asked = []

    def get(url, **options):
        asked.append(url)
        host = urlsplit(url).hostname
        if host == "html.duckduckgo.com":
            raise EyeError("DuckDuckGo unavailable")
        if host != "api.keenable.ai":
            raise EyeError(f"{host} returned HTTP 403")
        if isinstance(answer, str):
            raise EyeError(answer)
        return Response(url, json.dumps({"results": answer}), "application/json")

    monkeypatch.setattr(search, "get", get)
    return asked


PAGE = {
    "title": "Как выбрать велосипед",
    "url": "https://velo.example/guide",
    "snippet": "# Выбор\n`__init__` **Рама** и [колёса](https://velo.example/w) " + "важны " * 90,
}


def test_no_query_goes_to_keenable_without_permission(monkeypatch):
    asked = keenable(monkeypatch, [PAGE])
    with pytest.raises(EyeError, match="DuckDuckGo.*eye --keenable on"):
        search.search("как выбрать велосипед", "auto", 5)
    assert "keenable" not in search.PROVIDERS, "no program may choose it as a source"
    assert asked and not any("keenable" in url for url in asked)


def test_keenable_answers_with_permission(monkeypatch):
    asked = keenable(monkeypatch, [PAGE])
    search.agree(True)
    docs, notes = search.search("как выбрать велосипед", "auto", 5)
    assert [(doc.title, doc.url, doc.source) for doc in docs] == [
        (PAGE["title"], PAGE["url"], "web")
    ]
    assert (
        docs[0].blocks[0].startswith("Выбор `__init__` Рама и колёса важны")
        and len(docs[0].blocks[0]) <= 240
    )
    assert notes == ["web: DuckDuckGo unavailable. Using Keenable"]
    query = parse_qs(urlsplit(asked[-1]).query)
    assert query == {
        "query": ["как выбрать велосипед"],
        "max_results": ["5"],
        "keenable_title": ["eye"],
    }
    search.agree(False)
    search.agree(False)  # Twice is fine
    assert not search.agreed()


def test_the_text_names_every_case_that_asks_keenable(monkeypatch):
    """People agree to this text, so it has to match what `automatic` does."""

    def slow():
        time.sleep(0.3)
        return [result("web", "Late")], ""

    cases = {
        "finds nothing": lambda: ([], "web: no results"),
        "is unavailable": lambda: ([], "web: DuckDuckGo unavailable"),
        "takes longer than a second": slow,
    }
    monkeypatch.setattr(search, "HEDGE", 0.05)
    search.agree(True)
    for words, web in cases.items():
        asked = []

        def collect(name, query, limit, web=web, asked=asked):
            asked.append(name)
            return web() if name == "web" else ([result("web", "Page")], "")

        monkeypatch.setattr(search, "collect", collect)
        monkeypatch.setattr(search, "silent_until", 0)
        search.search("page", "auto", 5)
        assert asked == ["web", "keenable"], words
        assert words in " ".join(about_keenable(False))
    assert "ничего не нашёл, недоступен или не ответил за секунду" in " ".join(about_keenable(True))


def test_keenable_stays_silent_while_duckduckgo_answers(monkeypatch):
    asked = []

    def collect(name, query, limit):
        asked.append(name)
        return [result("web", "Page")], ""

    monkeypatch.setattr(search, "collect", collect)
    search.agree(True)
    assert search.search("page", "auto", 5)[1] == [] and asked == ["web"]


def test_a_limit_of_keenable_leaves_the_other_sources(monkeypatch):
    def collect(name, query, limit):
        if name == "stack":
            return [result("stack", "Useful topic answer", "1 votes")], ""
        return [], f"{name}: HTTP 429"

    monkeypatch.setattr(search, "collect", collect)
    search.agree(True)
    docs, notes = search.search("useful topic", "auto", 5)
    assert [doc.source for doc in docs] == ["stack"]
    assert "Keenable did not answer. Using" in notes[0] and "turn on" not in notes[0]


def test_all_sources_show_the_best_first_and_keep_the_rest(monkeypatch):
    def collect(name, query, limit):
        title = {"hn": "Rust tokio select", "papers": "Something else"}.get(name)
        return ([result(name, title)], "") if title else ([], f"{name}: no results")

    monkeypatch.setattr(search, "collect", collect)
    docs, notes = search.search("tokio select", "all", 5)
    assert [doc.source for doc in docs] == ["hn", "papers"] and not notes


def test_one_page_has_one_place():
    same = ["https://x.org/learn.md", "https://x.org/learn/", "https://x.org/learn#top"]
    docs = [result("docs", "Learn", url=url) for url in same]
    assert search.merge([docs]) == docs[:1]
