"""Questions and answers from Stack Overflow and its sister sites, without an API key."""

import re
from datetime import datetime, timezone
from html import unescape
from textwrap import wrap
from urllib.parse import urlencode

from .net import EyeError, Response, get
from .read import Document, clean, html_page

API = "https://api.stackexchange.com/2.3/"
SITES = re.compile(
    r"(?:www\.)?((?:(?:\w+\.)?stackoverflow|superuser|serverfault|askubuntu|"
    r"[\w.-]+\.stackexchange)\.com)"
)
QUESTION = re.compile(r"/(?:questions|q)/(\d+)(?:/[^/]*(?:/(\d+))?)?/?")
ANSWER = re.compile(r"/a/(\d+)(?:/\d+)?/?")
SHOWN = 4
ROOM = 480  # Characters. Longer passages are split later and would lose their marker.


def ask(path, site, **options):
    query = urlencode({"site": site, "filter": "withbody", **options})
    try:
        return get(f"{API}{path}?{query}").json()["items"]
    except EyeError as exc:
        # The service answers HTTP 400 when an address has used up its requests.
        if re.search(r"HTTP (?:400|403|429)$", str(exc)):
            raise EyeError(
                "Stack Overflow refused the request, probably its daily limit. Try again later"
            ) from exc
        raise


def day(stamp):
    return datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%d")


def credit(post, *facts):
    """One line that says who wrote a post, when, and how readers rated it."""
    author = clean(unescape(post.get("owner", {}).get("display_name", ""))) or "unknown"
    dates = day(post["creation_date"])
    if edited := post.get("last_edit_date"):
        dates += f", edited {day(edited)}"
    return " · ".join([f"by {author}", *filter(None, facts), f"{post['score']} votes", dates])


def pieces(block):
    """Split a long paragraph between sentences."""
    part = ""
    for sentence in re.split(r"(?<=[.!?])\s+", block) if len(block) > ROOM else [block]:
        for text in (
            wrap(sentence, ROOM, break_on_hyphens=False) if len(sentence) > ROOM else [sentence]
        ):
            if part and len(part) + len(text) >= ROOM:
                yield part
                part = ""
            part += " " * bool(part) + text
    if part:
        yield part


def passages(page, name, mark=""):
    """Join short paragraphs and mark each passage, since a budget can pick any of them."""
    label = f"[{name}{mark}] "
    part = []
    for block in filter(None, page.blocks):
        if block.startswith("~~~\n"):
            if part:
                yield label + "\n".join(part)
                part = []
            yield f"~~~ {name}\n{block[4:]}"
            continue
        for text in pieces(block):
            if part and sum(map(len, part)) + len(text) > ROOM:
                yield label + "\n".join(part)
                part = []
            part.append(text)
    if part:
        yield label + "\n".join(part)


def answer_blocks(post, site):
    """The year in the marker makes old advice easy to notice."""
    link = f"https://{site}/a/{post['answer_id']}"
    accepted = post.get("is_accepted")
    year = day(post.get("last_edit_date") or post["creation_date"])[:4]
    page = html_page(Response(link, f"<main>{post.get('body', '')}</main>", "text/html"))
    mark = (" accepted" if accepted else "") + f" {year}"
    title = f"Answer {credit(post, 'accepted' if accepted else '')} · {link}"
    return [title, *passages(page, f"a/{post['answer_id']}", mark)], page.links


def question_page(site, number, chosen=None):
    """One chosen answer, or the accepted one followed by those with the most votes."""
    answers = []
    if chosen:
        answers = ask(f"answers/{chosen}", site)
        if not answers:
            raise EyeError("This answer does not exist or was deleted")
        number = answers[0]["question_id"]
    found = ask(f"questions/{number}", site)
    if not found:
        raise EyeError("This question does not exist or was deleted")
    question = found[0]
    total = question["answer_count"]
    if not chosen and total:
        answers = ask(f"questions/{number}/answers", site, sort="votes", order="desc", pagesize=10)
        best = question.get("accepted_answer_id")
        if best and all(post["answer_id"] != best for post in answers):
            answers += ask(f"answers/{best}", site)
        answers.sort(key=lambda post: (not post.get("is_accepted"), -post["score"]))
        answers = answers[:SHOWN]
    url = f"https://{site}/a/{chosen}" if chosen else question["link"]
    # The service sometimes leaves out the text of a question. Its answers still help.
    page = html_page(Response(url, f"<main>{question.get('body', '')}</main>", "text/html"))
    shown = f"{total} answer" + "s" * (total != 1)
    shown += f", {len(answers)} shown" * (len(answers) < total)
    asked = [f"Question {credit(question, shown)}", *passages(page, "question")]
    replies, links = [], list(page.links)
    for post in answers:
        blocks, more = answer_blocks(post, site)
        replies += blocks
        links += more
    blocks = [*replies, *asked] if chosen else [*asked, *replies]
    title = clean(unescape(question["title"]))
    return Document(title, url, "answers", blocks, list(dict.fromkeys(links)))


def answer_link(parts):
    """Read a question or answer link. Leave every other page to the HTML reader."""
    if not (host := SITES.fullmatch(parts.hostname or "")):
        return None
    if match := ANSWER.fullmatch(parts.path):
        return question_page(host[1], None, match[1])
    if match := QUESTION.fullmatch(parts.path):
        named = parts.fragment if parts.fragment.isdigit() else None
        return question_page(host[1], match[1], match[2] or named)
    return None
