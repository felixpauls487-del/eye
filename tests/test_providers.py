import json
from html import escape
from urllib.parse import quote, urlsplit

import pytest

from eye import engine, search, social
from eye.net import EyeError, Response


@pytest.mark.parametrize(
    "url",
    [
        "https://youtu.be/12345678901?t=40",
        "https://youtube.com/shorts/12345678901",
        "https://www.youtube.com/watch?v=12345678901",
    ],
)
def test_video_url(url):
    assert social.youtube_id(urlsplit(url)) == "12345678901"


def test_video_results(monkeypatch):
    vid = {"videoId": "12345678901", "title": {"runs": [{"text": "Tutorial"}]}}
    html = "var ytInitialData = " + json.dumps([vid]) + ";"
    assert social.embedded(html, "ytInitialData") == {}
    html = "var ytInitialData = " + json.dumps({"rows": [{"videoRenderer": vid}] * 2}) + ";"
    monkeypatch.setattr(social, "get", lambda url: Response(url, html, "text/html"))
    docs, notes = search.search("test", "youtube", 3)
    assert not notes and len(docs) == 1
    assert docs[0].title == "Tutorial"


def test_caption_status_and_timestamps(monkeypatch):
    track = "https://www.youtube.com/api/timedtext?v=12345678901"
    player = {
        "videoDetails": {"title": "Learn", "shortDescription": "Overview"},
        "playabilityStatus": {"status": "LOGIN_REQUIRED"},
        "captions": {"playerCaptionsTracklistRenderer": {"captionTracks": [{"baseUrl": track}]}},
    }

    def get(url):
        if url == track:
            assert player["playabilityStatus"]["status"] == "OK"
            return Response(
                url, '<timedtext><body><p t="65000">Welcome</p></body></timedtext>', "text/xml"
            )
        return Response(url, "ytInitialPlayerResponse = " + json.dumps(player), "text/html")

    monkeypatch.setattr(social, "get", get)
    result = engine.lookup(["yt:12345678901"])
    assert result.docs[0].source == "youtube-info" and result.warnings
    player["playabilityStatus"]["status"] = "OK"
    doc = engine.lookup(["yt:12345678901"]).docs[0]
    assert doc.source == "captions" and doc.blocks == ["[01:05] Welcome"]


def test_reddit_thread(monkeypatch):
    thread = [
        {"data": {"children": [{"data": {"title": "A", "selftext": "Post"}}]}},
        {
            "data": {
                "children": [
                    {"kind": "t1", "data": {"body": "Reply"}},
                    {"kind": "t1", "data": {"body": "[removed]"}},
                ]
            }
        },
    ]
    monkeypatch.setattr(
        social, "get", lambda url: Response(url, json.dumps(thread), "application/json")
    )
    doc = engine.lookup(["https://www.reddit.com/r/example/comments/123/title/"]).docs[0]
    assert doc.source == "thread" and doc.blocks == ["Post", "Comment · Reply"]


def test_reddit_fallback_label_and_domain(monkeypatch):
    def unavailable(url):
        raise EyeError("HTTP 403")

    monkeypatch.setattr(social, "get", unavailable)
    monkeypatch.setattr(
        search,
        "hn",
        lambda q, n: [
            ("Title", "https://www.reddit.com/r/example/comments/abc/", "info"),
            ("Other", "https://example.org/r/example/comments/abc/", "info"),
        ],
    )
    docs, notes = search.search("example", "reddit", 2)
    assert len(docs) == 1 and docs[0].source == "reddit-index" and notes
    result = engine.lookup(["r:example"])
    assert result.docs[0].source == "subreddit-index" and result.warnings
    assert len(result.links(2).docs) == 1


def test_wiby_and_news(monkeypatch):
    def get(url):
        if "wiby" in url:
            return Response(
                url,
                '[{"Title":"Result","URL":"https://example.org","Snippet":"hello"}]',
                "application/json",
            )
        return Response(
            url,
            "<rss><item><title>News</title><link>https://example.org</link></item></rss>",
            "application/xml",
        )

    monkeypatch.setattr(search, "get", get)
    assert search.search("topic", "news", 1)[0][0].title == "News"
    assert search.search("topic", "wiby", 1)[0][0].blocks == ["hello"]


def news_item(title, url, date="Tue, 08 Oct 2024 14:59:00 GMT", text="Short text."):
    link = "http://www.bing.com/news/apiclick.aspx?tid=1&url=" + quote(url, safe="")
    return (
        f"<item><title>{title}</title><link>{escape(link)}</link><pubDate>{date}</pubDate>"
        f"<description>{text}</description><News:Source>Site</News:Source></item>"
    )


def serve_news(monkeypatch, bing):
    asked = []

    def get(url):
        asked.append(url)
        if "bing.com" in url:
            if bing is None:
                raise EyeError("www.bing.com returned HTTP 503")
            body = f'<rss xmlns:News="https://bing.example/news"><channel>{bing}</channel></rss>'
        else:
            body = (
                "<rss><channel><item><title>Story - Site</title>"
                "<link>https://news.google.com/rss/articles/CBMi?oc=5</link></item></channel></rss>"
            )
        return Response(url, body, "application/xml")

    monkeypatch.setattr(search, "get", get)
    return asked


def test_news_links_lead_to_the_article(monkeypatch):
    asked = serve_news(
        monkeypatch,
        news_item("Copy", "https://www.msn.com/en-us/story")
        + news_item("Original", "https://example.org/story?id=1&b=2", text="word " * 60)
        + news_item("No date", "https://example.org/other", date="soon"),
    )
    docs, notes = search.search("python", "news", 5)
    assert [doc.title for doc in docs] == ["Original", "No date", "Copy"] and not notes
    assert docs[0].url == "https://example.org/story?id=1&b=2"
    assert (
        docs[0].blocks[0].startswith("Site · 2024-10-08 · word word")
        and len(docs[0].blocks[0]) < 150
    )
    assert docs[1].blocks == ["Site · Short text."]
    assert len(asked) == 1 and "mkt=en-US" in asked[0]


@pytest.mark.parametrize("bing", [None, "", "<broken"])
def test_google_news_is_the_fallback(monkeypatch, bing):
    asked = serve_news(monkeypatch, bing)
    docs, _ = search.search("космос", "news", 5)
    assert docs[0].title == "Story - Site" and docs[0].blocks == [""]
    assert docs[0].url == "https://news.google.com/rss/articles/CBMi"
    assert "mkt=ru-RU" in asked[0] and "ceid=RU%3Aru" in asked[-1]


def test_empty_news_feed_gets_one_more_try(monkeypatch):
    asked = []

    def get(url):
        asked.append(url)
        items = news_item("Story", "https://example.org/") if "+news&" in url else ""
        body = f'<rss xmlns:News="https://bing.example/news"><channel>{items}</channel></rss>'
        return Response(url, body, "application/xml")

    monkeypatch.setattr(search, "get", get)
    assert search.search("ai", "news", 5)[0][0].title == "Story" and len(asked) == 2


def test_five_news_results_fit_the_default_mcp_budget(monkeypatch):
    text = "Астронавты провели второй выход в открытый космос для ремонта телескопа. " * 4
    link = "https://www.example.ru/social/2026/12/27/astronavty-proveli-vyhod-v-otkrytyj-kosmos-{}.html"
    items = (
        news_item(f"Астронавты вышли в открытый космос {i}", link.format(i), text=text)
        for i in range(5)
    )
    serve_news(monkeypatch, "".join(items))
    docs, _ = search.search("космос", "news", 5)
    report = engine.View(docs, "космос").report(700)
    assert len(report.docs) == 5 and report.stats["after"] <= 700


def test_hacker_news_does_not_repeat_the_discussion_link(monkeypatch):
    rows = [
        {"title": "Ask", "url": None, "points": 3, "objectID": "1"},
        {"title": "Link", "url": "https://example.org/", "points": 5, "objectID": "2"},
    ]
    monkeypatch.setattr(
        search, "get", lambda url: Response(url, json.dumps({"hits": rows}), "application/json")
    )
    ask, link = search.search("topic", "hn", 5)[0]
    assert ask.url.endswith("item?id=1") and ask.blocks == ["3 points"]
    assert link.blocks == ["5 points · https://news.ycombinator.com/item?id=2"]
