"""Public video and discussion pages. No sign-in state, audio or video downloads."""

import json
import re
from urllib.parse import parse_qs, urlencode

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .answers import answer_link
from .net import EyeError, check_url, get
from .packages import package_page
from .read import Document, clean
from .repos import github_page

VIDEO = re.compile(r"[\w-]{11}", re.ASCII)
YOUTUBE = "https://www.youtube.com"
REDDIT = "https://www.reddit.com"


def youtube_id(parts):
    host = parts.hostname
    if host == "youtu.be":
        value = parts.path.strip("/")
    elif host in {"youtube.com", "www.youtube.com", "m.youtube.com"}:
        pieces = parts.path.strip("/").split("/")
        if len(pieces) == 2 and pieces[0] in {"shorts", "embed", "live"}:
            value = pieces[1]
        elif parts.path == "/watch":
            value = parse_qs(parts.query).get("v", [""])[0]
        else:
            return None
    else:
        return None
    if not VIDEO.fullmatch(value):
        raise EyeError("Expected an 11-character YouTube video ID")
    return value


def embedded(html, name):
    marker = re.search(r"\b" + name + r"\s*=\s*", html)
    if marker:
        try:
            obj, _ = json.JSONDecoder().raw_decode(html, marker.end())
            if isinstance(obj, dict):
                return obj
        except (ValueError, RecursionError):
            pass
    return {}


def renderers(root, key):
    todo = [root]
    while todo:
        obj = todo.pop()
        if isinstance(obj, list):
            todo.extend(reversed(obj))
        elif isinstance(obj, dict):
            if isinstance(obj.get(key), dict):
                yield obj[key]
            else:
                todo.extend(reversed(obj.values()))


def label(node):
    return clean(node.get("simpleText") or "".join(r.get("text", "") for r in node.get("runs", [])))


def youtube(query, limit):
    html = get(YOUTUBE + "/results?" + urlencode({"search_query": query})).text
    seen = set()
    for video in renderers(embedded(html, "ytInitialData"), "videoRenderer"):
        vid = video.get("videoId", "")
        if not VIDEO.fullmatch(vid) or vid in seen:
            continue
        seen.add(vid)
        detail = [
            label(video.get(key, {})) for key in ("ownerText", "lengthText", "publishedTimeText")
        ]
        yield label(video["title"]), YOUTUBE + "/watch?v=" + vid, " · ".join(filter(None, detail))


def captions(player):
    if player.get("playabilityStatus", {}).get("status") != "OK":
        return []
    tracks = (
        player.get("captions", {})
        .get("playerCaptionsTracklistRenderer", {})
        .get("captionTracks", [])
    )
    for track in sorted(tracks, key=lambda item: item.get("kind") == "asr")[:2]:
        url = track.get("baseUrl", "")
        try:
            parts = check_url(url)
            if (
                parts.hostname != "www.youtube.com"
                or parts.path != "/api/timedtext"
                or parts.scheme != "https"
            ):
                continue
            xml = ElementTree.fromstring(get(url).text)
            lines = []
            for item in xml.iter():
                if item.tag not in ("text", "p"):
                    continue
                value = clean("".join(item.itertext()))
                if value:
                    t = (
                        int(float(item.get("start", "0")))
                        if item.tag == "text"
                        else int(item.get("t", "0")) // 1000
                    )
                    lines.append(f"[{t // 60:02}:{t % 60:02}] {value}")
            if lines:
                return lines
        except (EyeError, ElementTree.ParseError, DefusedXmlException, ValueError, OverflowError):
            continue
    return []


def video_page(vid):
    url = YOUTUBE + "/watch?v=" + vid
    html = get(url).text
    player = embedded(html, "ytInitialPlayerResponse")
    data = embedded(html, "ytInitialData")
    details = player.get("videoDetails", {})
    main = next(renderers(data, "videoPrimaryInfoRenderer"), {})
    extra = next(renderers(data, "videoSecondaryInfoRenderer"), {})
    title = details.get("title") or label(main.get("title", {}))
    description = details.get("shortDescription") or extra.get("attributedDescription", {}).get(
        "content", ""
    )
    author = details.get("author") or label(
        next(renderers(extra, "videoOwnerRenderer"), {}).get("title", {})
    )
    if not title:
        info = get(YOUTUBE + "/oembed?" + urlencode({"url": url, "format": "json"})).json()
        title = info["title"]
        author = info.get("author_name", "")
    lines = captions(player)
    if lines:
        return Document(clean(title), url, "captions", lines)
    blocks = [clean(author), *(clean(line) for line in description.splitlines() if line.strip())]
    return Document(
        clean(title),
        url,
        "youtube-info",
        list(filter(None, blocks)),
        notice="No public captions returned. Showing YouTube metadata only.",
    )


def reddit_host(host):
    return host in {"www.reddit.com", "old.reddit.com", "reddit.com", "m.reddit.com"}


def reddit_listing(data):
    for item in data["data"]["children"]:
        if item.get("kind") != "t3":
            continue
        post = item["data"]
        path = post["permalink"]
        if path.startswith("/r/"):
            yield (
                post["title"],
                REDDIT + path,
                f"r/{post['subreddit']} · {post.get('num_comments', 0)} comments",
            )


def reddit(query, limit):
    params = urlencode({"q": query, "limit": limit, "raw_json": 1})
    yield from reddit_listing(get(REDDIT + "/search.json?" + params).json())


def reddit_page(parts):
    path = parts.path.removesuffix(".json").rstrip("/")
    data = get(REDDIT + path + ".json?raw_json=1&limit=20").json()
    if isinstance(data, list):
        post = data[0]["data"]["children"][0]["data"]
        blocks = [clean(post.get("selftext", "")) or clean(post.get("url", ""))]
        for item in data[1]["data"]["children"]:
            comment = item["data"]
            if item.get("kind") == "t1" and comment.get("body") not in {
                None,
                "[deleted]",
                "[removed]",
            }:
                blocks.append("Comment · " + clean(comment["body"]))
        return Document(clean(post["title"]), REDDIT + path, "thread", list(filter(None, blocks)))
    entries = list(reddit_listing(data))
    if not entries:
        raise EyeError("Reddit returned no public posts")
    return Document(
        clean(path),
        REDDIT + path,
        "subreddit",
        [f"{clean(title)}  {link}" for title, link, _ in entries],
        [(clean(title), link) for title, link, _ in entries],
    )


def youtube_link(parts):
    vid = youtube_id(parts)
    return video_page(vid) if vid else None


def reddit_link(parts):
    if reddit_host(parts.hostname) and re.match(r"^/r/[\w]+(?:/|$)", parts.path):
        return reddit_page(parts)
    return None


# Each reader returns a document, or None for a link it does not know.
READERS = (
    youtube_link,
    reddit_link,
    github_page,
    package_page,
    answer_link,
)


def social_page(url):
    parts = check_url(url)
    try:
        for reader in READERS:
            doc = reader(parts)
            if doc is not None:
                return doc
    except (IndexError, KeyError, TypeError, ValueError, AttributeError) as exc:
        raise EyeError("Unrecognized public page format") from exc
    return None
