"""Keyless search with explicit source attribution and bounded fan-out."""

import os
import re
from concurrent.futures import ThreadPoolExecutor
from email.utils import parsedate_to_datetime
from html import unescape
from itertools import zip_longest
from textwrap import shorten
from urllib.parse import parse_qs, quote, urlencode, urljoin, urlsplit
from xml.etree.ElementTree import ParseError

from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from .net import EyeError, check_url, get
from .read import Document, clean, feed
from .social import reddit, reddit_host, youtube


def web(query, limit):
    html = get("https://html.duckduckgo.com/html/?" + urlencode({"q": query})).text
    soup = BeautifulSoup(html, "html.parser")
    for result in soup.select(".result"):
        link = result.select_one("a.result__a[href]")
        if not link:
            continue
        url = urljoin("https://duckduckgo.com/", link["href"])
        if urlsplit(url).hostname in ("duckduckgo.com", "html.duckduckgo.com"):
            url = parse_qs(urlsplit(url).query).get("uddg", [""])[0]
        snippet = result.select_one(".result__snippet")
        yield link.get_text(), url, snippet.get_text() if snippet else ""


def github(query, limit):
    data = get(
        "https://api.github.com/search/repositories?" + urlencode({"q": query, "per_page": limit})
    ).json()
    for item in data["items"]:
        yield (
            item["full_name"],
            item["html_url"],
            f"★ {item['stargazers_count']} · {item['description'] or ''}",
        )


def hn(query, limit):
    data = get(
        "https://hn.algolia.com/api/v1/search?"
        + urlencode({"query": query, "tags": "story", "hitsPerPage": limit})
    ).json()
    for item in data["hits"]:
        discussion = "https://news.ycombinator.com/item?id=" + item["objectID"]
        # A post without a link is its own discussion.
        link = item.get("url")
        points = f"{item['points']} points"
        yield item["title"], link or discussion, f"{points} · {discussion}" if link else points


def wiki(query, limit):
    lang = "ru" if re.search("[а-яё]", query, re.I) else "en"
    data = get(
        f"https://api.wikimedia.org/core/v1/wikipedia/{lang}/search/page?"
        + urlencode({"q": query, "limit": limit})
    ).json()
    for item in data["pages"]:
        url = f"https://{lang}.wikipedia.org/wiki/" + quote(item["key"])
        yield item["title"], url, item.get("excerpt", "")


def stack(query, limit):
    params = {"site": "stackoverflow", "q": query, "sort": "relevance", "pagesize": limit}
    data = get("https://api.stackexchange.com/2.3/search/advanced?" + urlencode(params)).json()
    for item in data["items"]:
        detail = f"{item['score']} votes · {item['answer_count']} answers"
        if item.get("is_answered"):
            detail += " · answered"
        yield unescape(item["title"]), item["link"], detail


def papers(query, limit):
    params = {
        "query.bibliographic": query,
        "rows": limit,
        "select": "title,URL,published,container-title",
    }
    data = get("https://api.crossref.org/works?" + urlencode(params)).json()
    for item in data["message"]["items"]:
        if not item.get("title") or not item.get("URL"):
            continue
        publication = (item.get("container-title") or [""])[0]
        year = item.get("published", {}).get("date-parts", [[""]])[0][0]
        yield item["title"][0], item["URL"], f"{year} · {publication}".strip(" ·")


def wiby(query, limit):
    data = get("https://www.wiby.me/json/?" + urlencode({"q": query})).json()
    for item in data:
        yield item["Title"], item["URL"], item.get("Snippet") or item.get("Description", "")


def bing_news(query, market):
    params = {"q": query, "format": "rss", "mkt": market}
    try:
        root = ElementTree.fromstring(
            get("https://www.bing.com/news/search?" + urlencode(params)).text
        )
    except (ParseError, DefusedXmlException) as exc:
        raise EyeError("Cannot parse XML feed") from exc
    for item in root.iter("item"):
        row = {node.tag.split("}")[-1]: node.text or "" for node in item}
        # The address of the article is a parameter of the tracking link.
        link = parse_qs(urlsplit(row.get("link", "")).query).get("url", [""])[0]
        try:
            day = parsedate_to_datetime(row.get("pubDate", "")).strftime("%Y-%m-%d")
        except ValueError:
            day = ""
        text = shorten(plain(row.get("description", "")), 120, placeholder="…")
        if link:
            yield row.get("title"), link, " · ".join(filter(None, (row.get("Source"), day, text)))


def google_news(query, market):
    lang, region = market.split("-")
    params = {"q": query, "hl": lang, "gl": region, "ceid": f"{region}:{lang}"}
    response = get("https://news.google.com/rss/search?" + urlencode(params))
    # The title already names the publisher.
    for article in feed(response.text, response.url):
        yield article.title, article.url.split("?")[0], ""


def news(query, limit):
    """Bing links to the articles. Google has long links that only open in a browser."""
    market = "ru-RU" if re.search("[а-яё]", query, re.I) else "en-US"
    found = []
    # The feed is sometimes empty for one short word.
    for text in (query, query + (" новости" if market == "ru-RU" else " news")):
        try:
            found = list(bing_news(text, market))
        except EyeError:
            break
        if found:
            break
    # msn.com shows its copies of articles with scripts only.
    found.sort(key=lambda row: (urlsplit(row[1]).hostname or "").endswith("msn.com"))
    return found or google_news(query, market)


def reddit_links(query, limit):
    for title, url, detail in hn("reddit.com " + query, 40):
        parts = urlsplit(url)
        if reddit_host(parts.hostname) and "/comments/" in parts.path:
            yield title, url, detail


def brave(query, limit):
    key = os.environ.get("BRAVE_SEARCH_API_KEY")
    if not key:
        raise EyeError("Set BRAVE_SEARCH_API_KEY or choose --source auto")
    data = get(
        "https://api.search.brave.com/res/v1/web/search?" + urlencode({"q": query, "count": limit}),
        api_key=key,
    ).json()
    for item in data["web"]["results"]:
        yield item["title"], item["url"], item.get("description", "")


def plain(s):
    if "<" in s:
        s = BeautifulSoup(s, "html.parser").get_text(" ")
    return clean(s)


FREE = {
    "web": web,
    "wiki": wiki,
    "github": github,
    "hn": hn,
    "wiby": wiby,
    "stack": stack,
    "papers": papers,
    "news": news,
    "youtube": youtube,
    "reddit": reddit,
}
PROVIDERS = ("auto", *FREE, "all", "brave")


def collect(name, query, limit):
    provider = {**FREE, "brave": brave, "reddit-index": reddit_links}[name]
    docs = []
    try:
        for title, url, body in provider(query, limit):
            try:
                check_url(url)
            except EyeError:
                continue
            docs.append(Document(plain(title or url), url, name, [plain(body or "")]))
            if len(docs) >= limit:
                break
    except EyeError as exc:
        if name == "reddit":
            docs, issue = collect("reddit-index", query, limit)
            return docs, f"Reddit unavailable ({exc}). " + (
                issue or "Only Reddit links indexed by Hacker News are shown."
            )
        return [], f"{name}: {exc}"
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        return [], f"{name}: invalid provider response"
    return docs, "" if docs else f"{name}: no results"


def search(query, source, limit):
    notes = []
    if source == "auto":
        docs, note = collect("web", query, limit)
        if docs:
            return docs, notes
        notes.append(note + ". Using Wikipedia, GitHub, Hacker News and Wiby")
        names = ["wiki", "github", "hn", "wiby"]
    elif source == "all":
        names = list(FREE)
    else:
        names = [source]
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(lambda n: collect(n, query, limit), names))
    notes.extend(
        note
        for _, note in results
        if note and not (note.endswith(": no results") and any(items for items, _ in results))
    )
    seen = set()
    docs = []
    for row in zip_longest(*(items for items, _ in results)):
        for doc in row:
            if doc:
                key = doc.url.split("#")[0].rstrip("/")
                if key not in seen:
                    docs.append(doc)
                    seen.add(key)
    if not docs:
        raise EyeError(" | ".join(notes))
    return docs[:limit], notes
