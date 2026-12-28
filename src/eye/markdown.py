"""Read Markdown, such as a README or the pages that documentation sites publish for AI tools."""

import re
from html import unescape
from urllib.parse import urljoin

from .html import CONTROLS, clean
from .net import EyeError, check_url

# Every repeat has a limit, so a hostile page cannot make a pattern run for minutes.
CODE = r"``.{1,300}?``|`[^`]{1,300}`"
SPANS = re.compile(f"({CODE})")
BADGE = re.compile(r"\[?!\[[^\]]{0,900}\]\([^)]{0,900}\)(?:\]\([^)]{0,900}\))?")
# A title can contain brackets, and an address can contain a pair of parentheses.
TITLE = r"\[((?:[^\[\]]|\[[^\[\]]{0,100}\]){1,300})\]"
ADDRESS = r"\(\s{0,9}<?((?:[^()\s<>]|\([^()\s]{0,200}\)){1,900})>?(?:\s[^()]{0,300})?\)"
LINK = re.compile(f"({CODE})|{TITLE}{ADDRESS}")
# Components such as <Tab title="Windows"> name the part that follows.
NAMED = re.compile(r"<[A-Z]\w{0,40}\s(?:[^<>]{0,300}\s)?title=\"([^\"<>]{1,200})\"[^<>]{0,300}>")
TAG = re.compile(
    r"</?[a-zA-Z](?![^<>\s]{0,20}://)[^<>]{0,900}>|<!--.{0,300}?-->|\{/\*.{0,300}?\*/\}"
)
ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+.!|<>~-])")
ANCHOR = re.compile(r"\s+(?:\{#[\w.:-]{1,100}\}|#+)$")
FENCE = re.compile(r"([\s>]{0,20})(`{3,}|~{3,})(.*)")
FILE = re.compile(r"[\w@~./-]{1,100}\.[a-zA-Z]\w{0,5}\b")
FRONT = re.compile(r"\s{0,9}---\n(.{0,20000}?)\n---[ \t]*(?:\n|$)", re.S)
# A new passage starts at a heading, a list item, a table row or the address of a [name].
START = re.compile(r"\s*(?:#{1,6}(?=\s)|[-*+]\s|\d{1,4}[.)]\s|\||\[[^\]]{1,100}\]:\s)")
NAME = re.compile(r"\[([^\]]{1,100})\]:\s{1,9}<?(\S{1,900}?)>?(?:\s.*)?")
RULE = re.compile(r"[\s=\-~*_#|:>]*")
LINKS = 500


def split(text):
    """Yield (kind, text) for paragraphs, headings and whole code samples, in order."""
    lines = []
    mark = name = ""
    indent = quoted = 0
    for line in text.split("\n"):
        fence = FENCE.match(line)
        if mark:
            if fence and fence[2].startswith(mark) and not fence[3].strip():
                yield "code" + name, "\n".join(lines)
                lines, mark = [], ""
                continue
            if quoted:
                line = re.sub(r"^\s*>\s?", "", line)
            lines.append(line[indent:] if not line[:indent].strip() else line.lstrip())
            continue
        if fence and "`" not in fence[3]:
            yield "text", " ".join(lines)
            lines, mark = [], fence[2]
            quoted = ">" in fence[1]
            indent = 0 if quoted else len(fence[1])
            name = " " + file[0] if (file := FILE.search(fence[3])) else ""
            continue
        line = re.sub(r"^\s*(?:>\s?|:{2,}\s*)+", "", line)
        # Blank lines, rulers and the lines under a title or a table head.
        if RULE.fullmatch(line):
            yield "text", " ".join(lines)
            lines = []
        elif START.match(line):
            yield "text", " ".join(lines)
            lines = [line.strip()]
            if line.lstrip().startswith("#"):
                yield "heading", lines.pop()
        else:
            lines.append(line.strip())
    # An unclosed fence is more likely a mistake than a sample of code.
    yield "text", " ".join(lines)


def inline(text, follow=None):
    """Plain text of one passage. Without `follow`, links keep their addresses."""

    def link(match):
        return match[0] if match[1] else follow(match[2], match[3])

    if follow:
        text = LINK.sub(link, text)
    parts = SPANS.split(text)
    # Tags, entities and escapes mean something only outside code.
    for i in range(0, len(parts), 2):
        part = NAMED.sub(r" \1 ", parts[i])
        parts[i] = ESCAPE.sub(r"\1", unescape(TAG.sub(" ", part)))
    return clean("".join(parts))


def read(text, base=""):
    """Title, passages and links. A README has no base address and keeps its links in the text."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    title = ""
    if base and (front := FRONT.match(text)):
        text = text[front.end() :]
        if found := re.search(r"^title:[ \t]*([^\s|>].{0,300})$", front[1], re.M):
            title = clean(found[1].strip().strip("\"'"))
    found, blocks = {}, []

    def follow(label, address):
        if not address.startswith("#") and len(found) < LINKS:
            try:
                url = urljoin(base, address)
                check_url(url)
                if url.split("#")[0] != base.split("#")[0]:
                    found.setdefault(url, inline(label))
            except (ValueError, EyeError):
                pass
        return label

    for kind, part in split(text):
        if kind.startswith("code"):
            code = CONTROLS.sub("", part).strip("\n")
            # Search engines get a description of the page as JSON-LD. It repeats the text.
            if code.strip() and not code.lstrip().startswith('{"@context"'):
                blocks.append(f"~~~{kind[4:]}\n{code}\n~~~")
            continue
        if base and (name := NAME.fullmatch(part)):
            follow(name[1], name[2])
            continue
        part = inline(BADGE.sub("", part), follow if base else None)
        if kind == "heading":
            level = len(part) - len(part.lstrip("#"))
            part = ANCHOR.sub("", part.lstrip("# "))
            if level == 1 and not title:
                title = part
            if base and part == title and not blocks:
                continue
        if part.startswith("|"):
            part = part.strip("| ")
        if part and not RULE.fullmatch(part):
            blocks.append(part)
    return title, blocks, [(label, url) for url, label in found.items() if label]
