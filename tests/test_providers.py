import json
from urllib.parse import urlsplit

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
