"""Keyless search with explicit source attribution, bounded fan-out and ranking by the query."""

import math
import os
import re
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as Late
from email.utils import parsedate_to_datetime
from html import unescape
from textwrap import shorten
from urllib.parse import parse_qs, quote, unquote, urlencode, urljoin, urlsplit
from xml.etree.ElementTree import ParseError

from bs4 import BeautifulSoup
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from . import cache, llms, markdown, sites
from .compact import WORD, fold
from .forms import COMMON, SMALL, keys, related
from .net import EyeError, check_url, get
from .read import Document, clean, feed
from .social import reddit, reddit_host, youtube

RUSSIAN = re.compile("[а-яё]", re.I)
# Words of a question that are not its topic.
FILLER = frozenset(
    "такое простыми словами просто объясни основы против explain explained meaning tutorial basics "
    "vs versus".split()
)
# What a person wants to do with the topic. Alone these words say nothing about it.
ACTIONS = frozenset(
    key
    for word in (
        "best better buy cheap choose create find fix free get good learn make pick start use "
        "way бесплатно болит быстро выбирать выбрать делать начать лучше лучший найти настроить "
        "научиться недорого оформить подключить получить починить приготовить работает самый "
        "сделать скачать создать удалить установить цена"
    ).split()
    for key in keys(word)
)
# When the web search does not answer, start the others after a second and stop asking for a while.
HEDGE = 1
PATIENCE = 2
REST = 600
FALLBACK = ("docs", "stack", "mdn", "wiki", "hn", "github")
# How likely each source answers a question that its title matches.
TRUST = {"docs": 1.5, "stack": 0.8, "mdn": 0.7, "wiki": 0.6, "hn": 0.2}
silent_until = 0.0
OWN = "Using documentation, Stack Overflow, MDN, Wikipedia, Hacker News and GitHub"
OFFER = "To search the whole web, turn on Keenable: eye --keenable on"
CONSENT = "keenable-allowed"
MARKS = re.compile(r"(?:^|(?<=\s))#{1,6}\s|\*\*")  # Headings and bold text in excerpts


def subject(query):
    words = llms.subject(query)
    return words - FILLER or words


def topic(query):
    """The query without the words around its topic, such as "what is" and "how to"."""
    wanted = subject(query)
    words = [w for w in query.split() if w.casefold() not in FILLER]
    keep = [i for i, w in enumerate(words) if wanted & set(WORD.findall(w.casefold()))]
    return " ".join(words[keep[0] : keep[-1] + 1]) if keep else query


def named(query):
    """The words that name a thing, or all of them for a query without any."""
    words = subject(query)
    return {word for word in words if keys(word).isdisjoint(ACTIONS)} or words


def agreed():
    """Whether a person has allowed eye to send queries to Keenable."""
    try:
        return (cache.state_root() / CONSENT).is_file()
    except OSError:
        return False


def agree(on):
    """Remember the answer on this computer."""
    path = cache.state_root() / CONSENT
    try:
        if on:
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.touch()
        else:
            path.unlink(missing_ok=True)
    except OSError as exc:
        raise EyeError("Cannot save the choice. Check EYE_STATE_DIR") from exc


def keenable(query, limit):
    """The whole web, without a key. The service keeps queries, so a person has to agree first."""
    params = {"query": query, "max_results": limit, "keenable_title": "eye"}
    data = get("https://api.keenable.ai/v1/search/public?" + urlencode(params)).json()
    for item in data["results"]:
        text = markdown.inline(item.get("snippet") or "", lambda title, _: title)
        text = MARKS.sub("", text)
        yield item["title"], item["url"], shorten(text, 240, placeholder="…")


def web(query, limit):
    html = get(
        "https://html.duckduckgo.com/html/?" + urlencode({"q": query}), patience=PATIENCE
    ).text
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


def docs(query, limit):
    """Pages from the documentation of the technology the query names. Its words are not sent."""
    site, _, words = sites.known(query)
    if not site:
        raise EyeError("Name a technology, such as react hooks, or type docs:SITE and your words")
    for doc in llms.find(llms.PREFIX + site, words, limit, close=0.5):
        if doc.blocks:  # A site that puts its whole text into one file has no pages to list.
            yield doc.title, doc.url, doc.blocks[0]


def mdn(query, limit):
    params = {"q": topic(query), "size": limit}
    params["locale"] = "ru" if RUSSIAN.search(query) else "en-US"
    data = get("https://developer.mozilla.org/api/v1/search?" + urlencode(params)).json()
    for item in data["documents"]:
        yield item["title"], "https://developer.mozilla.org" + item["mdn_url"], item["summary"]


def wiki(query, limit):
    lang = "ru" if RUSSIAN.search(query) else "en"
    wanted = named(query)
    # An encyclopedia knows bicycles, not how to choose one.
    words = " ".join(w for w in topic(query).split() if wanted & set(WORD.findall(w.casefold())))
    data = get(
        f"https://{lang}.wikipedia.org/w/rest.php/v1/search/page?"
        + urlencode({"q": words or topic(query), "limit": limit})
    ).json()
    for item in data["pages"]:
        url = f"https://{lang}.wikipedia.org/wiki/" + quote(item["key"])
        yield item["title"], url, item.get("excerpt", "")


def stack(query, limit):
    site = "ru.stackoverflow" if RUSSIAN.search(query) else "stackoverflow"
    params = {"site": site, "q": topic(query), "sort": "relevance", "pagesize": limit}
    data = get("https://api.stackexchange.com/2.3/search/advanced?" + urlencode(params)).json()
    for item in data["items"]:
        detail = f"{item['score']} votes · {item['answer_count']} answers"
        if item.get("is_answered"):
            detail += " · answered"
        if tags := item.get("tags"):
            detail += " · " + ", ".join(tags[:4])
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
    return clean(unescape(s))


FREE = {
    "web": web,
    "docs": docs,
    "mdn": mdn,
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


def collect(name, query, limit, again=True):
    special = {"brave": brave, "keenable": keenable, "reddit-index": reddit_links}
    provider = {**FREE, **special}[name]
    source = "web" if name == "keenable" else name
    docs = []
    try:
        for title, url, body in provider(query, limit):
            try:
                check_url(url)
            except EyeError:
                continue
            docs.append(Document(plain(title or url), url, source, [plain(body or "")]))
            if len(docs) >= limit:
                break
    except EyeError as exc:
        if again and "returned HTTP 5" in str(exc):
            return collect(name, query, limit, again=False)
        if name == "reddit":
            docs, issue = collect("reddit-index", query, limit)
            return docs, f"Reddit unavailable ({exc}). " + (
                issue or "Only Reddit links indexed by Hacker News are shown."
            )
        return [], f"{name}: {exc}"
    except (KeyError, ValueError, TypeError, AttributeError, IndexError):
        return [], f"{name}: invalid provider response"
    return docs, "" if docs else f"{name}: no results"


def plainly(text):
    return fold(text).replace("ё", "е")


def matched(target, text):
    """Words of the query in a text, also in another form or as the start of a longer word."""
    words = {part for w in WORD.findall(text.casefold()) for part in (w, *w.split("_"))}
    forms = related(target, words)
    long = [w for w in words if len(w) > 3]  # Not ada in adapter
    return {
        w
        for w in target
        if w in words
        or forms[w]
        or (len(w) > 3 and any(x.startswith(w) or w.startswith(x) for x in long))
    }


def rank(query, docs):
    """Results that share the words of the query, best first and from different sources."""
    target, wanted = subject(query), named(query)
    name = sites.known(query)[1]
    rows = []
    for doc in docs:
        path = unquote(urlsplit(doc.url).path).replace("-", " ")
        head = matched(target, f"{doc.title} {path} {name if doc.source == 'docs' else ''}")
        every = head | matched(target, " ".join(doc.blocks))
        if every & wanted:
            rows.append((doc, head, every))
    count = Counter(word for _, _, every in rows for word in every)
    # A word that few results have says more about them. One that nobody has says nothing.
    weight = {word: math.log1p(len(rows) / count[word]) for word in count}
    whole = sum(weight.values()) or 1

    def part(words):
        return sum(weight[word] for word in words) / whole

    # A word in the text alone is often a coincidence. Keep such results only without better ones.
    rows = [row for row in rows if row[1]] or [row for row in rows if row[2]]
    # Half of the query is enough, or less when nothing has that much.
    floor = min(0.5, 0.7 * max((part(every) for _, _, every in rows), default=0))
    scores, place = [], Counter()
    asked = set(WORD.findall(plainly(query)))
    for doc, head, every in rows:
        title, share = part(head), part(every)
        place[doc.source] += 1
        if share < floor:
            continue
        # Each source has its own idea of the best result, such as the best known person.
        score = TRUST.get(doc.source, 0.3) + 2 * title + share - 0.1 * place[doc.source]
        if doc.source == "stack" and " · 0 answers" in doc.blocks[0]:
            score -= 1
        words = {w for w in WORD.findall(plainly(doc.title)) if len(w) > 1} - COMMON - SMALL
        if doc.source in ("wiki", "mdn", "docs") and words and words <= asked:
            score += title  # The title is the query itself, as in an encyclopedia.
        scores.append((score, doc))
    found, used = [], Counter()
    while scores:
        # Each further result of one source has to be better, so that others get a place.
        best = max(scores, key=lambda row: row[0] - 0.3 * used[row[1].source])
        scores.remove(best)
        used[best[1].source] += 1
        found.append(best[1])
    return found


def merge(results):
    """One list without repeated addresses."""
    found = {}
    for docs in results:
        for doc in docs:
            key = re.sub(r"(?:/index)?(?:\.html)?(?:\.md)?$", "", doc.url.split("#")[0].rstrip("/"))
            found.setdefault(key, doc)
    return list(found.values())


def fallback(query, limit):
    """Ask the sources that need no web search. A source without an answer stays silent."""
    size = max(limit, 5)
    with ThreadPoolExecutor(max_workers=len(FALLBACK)) as pool:
        results = list(pool.map(lambda name: collect(name, query, size), FALLBACK))
    found = rank(query, merge(docs for docs, _ in results))
    return found[:limit], [note for _, note in results if note]


def instead(query, limit):
    """Results without DuckDuckGo, what went wrong and where they come from."""
    trouble = []
    if agreed():
        docs, note = collect("keenable", query, limit)
        if docs:
            return docs, [], "Using Keenable"
        trouble.append(note)
    docs, notes = fallback(query, limit)
    return (
        docs,
        trouble + notes,
        f"Keenable did not answer. {OWN}" if trouble else f"{OWN}. {OFFER}",
    )


def nothing(note, trouble):
    """One sentence for the usual reasons, and every source for the rest."""
    if sum("internet connection" in issue for issue in trouble) > 1:
        return "No source answers. Check your internet connection"
    if all(issue.endswith(": no results") or issue.startswith("docs: ") for issue in trouble):
        return f"Nothing found. Try other words. {note}"
    return " | ".join([note, *trouble])


def automatic(query, limit):
    """The web search, or everything else when it is slow, blocked or empty."""
    global silent_until
    pool = ThreadPoolExecutor(max_workers=2)
    first = second = None
    note = "web: DuckDuckGo did not answer a moment ago"
    try:
        if time.monotonic() >= silent_until and not cache.marked("web-silent", REST):
            first = pool.submit(collect, "web", query, limit)
            try:
                docs, note = first.result(HEDGE)
                if docs:
                    return docs, []
            except Late:
                note = "web: DuckDuckGo is slow"
        second = pool.submit(instead, query, limit)
        docs, trouble, used = second.result()
        if first and first.done() and first.result()[0]:
            return first.result()[0], []
        # An empty answer is an answer. Only a slow or blocked search gets a pause.
        if first and not note.endswith(": no results"):
            silent_until = time.monotonic() + REST
            cache.mark("web-silent")
    finally:
        pool.shutdown(wait=False)
    note += f". {used}"
    if not docs:
        raise EyeError(nothing(note, trouble))
    return docs, [note]


def search(query, source, limit):
    if source == "auto":
        return automatic(query, limit)
    if source != "all":
        docs, note = collect(source, query, limit)
        if not docs:
            raise EyeError(note)
        return docs, [note] if note else []
    names = list(FREE)
    with ThreadPoolExecutor(max_workers=len(names)) as pool:
        results = list(pool.map(lambda name: collect(name, query, limit), names))
    docs = merge(docs for docs, _ in results)
    notes = [note for _, note in results if note and not (docs and note.endswith(": no results"))]
    if not docs:
        raise EyeError(" | ".join(notes))
    # Results without the words come last here, because the user asked for everything.
    best = rank(query, docs)
    return (best + [doc for doc in docs if doc not in best])[:limit], notes
