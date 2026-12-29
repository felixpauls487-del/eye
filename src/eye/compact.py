"""Extractive selection. Budget the rendered text, including attribution."""

import math
import re
from collections import Counter
from functools import lru_cache
from typing import NamedTuple
from urllib.parse import unquote

import tiktoken

from . import _native
from .code import definition
from .forms import MINOR, related, subject
from .html import Caption
from .net import EyeError
from .read import Document

WORD = re.compile(r"\w+", re.UNICODE)
# Russian encyclopedias mark the stress in the first words of an article, which splits them.
STRESS = re.compile("(?<=[аеёиоуыэюяіїє])[\u0300\u0301]", re.I)
FORM = 0.6  # How much another form of a focus word counts next to an exact match
UNDER = 0.5  # How much a focus word in the heading counts for the passages below it
SECTION = 12  # How many passages below a heading still belong to it
INSIDE = 0.6  # How much a focus word inside a longer name in code counts, as in MAX_RETRIES
NAMED = 14  # What a line of code earns when it sets a name made of the focus words
BELOW = 0.5  # How much a match in the caption of a picture counts
BLANK = 50_000  # Characters. No real text has so many spaces in a row
CUT = 300  # Longer paragraphs compete as groups of whole sentences
FLOOR = 600  # Cutting a short page further loses answers and saves little
NEAR = 300  # How many characters away a bracket still encloses the end of a sentence
# The words inside a name: MAX_RETRIES, maxRetries and HTTPServer have two each.
PART = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
# A name that gets a value: NAME = 1, "name": 1, name: int = 1 or #define NAME 1.
SETS = re.compile(
    r"(?:(?:export|const|let|var|final|static|public|private|readonly|#define)\s+)*"
    r"(?:[\w$]+\.)*[\"']?([\w$]{3,})[\"']?\s*(?::[^=\n]{0,80})?(?:=(?!=)|:|\s(?=\d))"
)
STOP = re.compile(r"[.!?。！？]\s+")
# A page or answer number that every part of a passage needs, such as [p.3] or [a/231855 2024].
MARK = re.compile(r"\[(?:p\.|a/)[^\]\n]{1,60}\] ")


class Report(NamedTuple):
    text: str
    docs: list[Document]
    stats: dict


@lru_cache(maxsize=1)
def encoding():
    try:
        return tiktoken.get_encoding("cl100k_base")
    except (OSError, ValueError) as exc:
        raise EyeError("Cannot load cl100k_base. Connect once to download the tokenizer.") from exc


def encode(text):
    """Token numbers. The tokenizer crashes on about a million spaces in a row, so split those."""
    if len(text) < BLANK or not re.search(rf"\s{{{BLANK}}}", text):
        return encoding().encode_ordinary(text)
    parts = (text[i : i + BLANK] for i in range(0, len(text), BLANK))
    return [number for part in parts for number in encoding().encode_ordinary(part)]


def tokens(text):
    return len(encode(text))


def fold(text):
    """Text for comparing words."""
    return STRESS.sub("", text).casefold()


def words(text):
    return {w for w in WORD.findall(fold(text)) if len(w) > 1}


def parts(name):
    """The words inside a name in code, in lower case."""
    return {part.casefold() for part in PART.findall(name) if len(part) > 1}


def inner(piece):
    """Words inside the longer names of a code passage."""
    return {part for name in set(WORD.findall(piece)) for part in parts(name)}


def naming(piece, target, forms):
    """How well a line that sets a name matches the focus, from 0 to 1."""
    best = 0
    for line in piece.split("\n"):
        if not (match := SETS.match(line.lstrip("+- \t")[:300])):
            continue
        own = parts(match[1])
        # Two words of a question can be one in code: "pool size" and POOLSIZE.
        solid = match[1].casefold()
        count = sum(
            w in own or not forms[w].isdisjoint(own) or (len(w) > 3 and w in solid) for w in target
        )
        if count > 1 or count == len(target):
            best = max(best, count / len(target) * (0.8 + 0.2 * count / max(count, len(own))))
    return best


def topics(focus):
    """Focus words, including one-letter names such as C."""
    return {w for w in WORD.findall(fold(focus)) if len(w) > 1 or w not in MINOR}


def header(doc, index):
    # Decode UTF-8 runs only. Preserve escaped delimiters, spaces and controls.
    def readable(match):
        raw = match[0]
        try:
            decoded = unquote(raw, errors="strict")
        except UnicodeDecodeError:
            return raw
        return decoded if decoded.isprintable() else raw

    url = re.sub(r"(?:%[89a-fA-F][0-9a-fA-F])+", readable, doc.url)
    return f"[{index}] {doc.title} · {doc.source}\n{url}"


def full(doc, index):
    return "\n".join([header(doc, index), *filter(None, doc.blocks)])


def cased(char):
    return char.islower() or char.isupper()


def ends(text, stop, start):
    """Whether the mark at stop ends a sentence, so that the next one begins at start.

    It does not after an abbreviation, an initial or inside brackets. Rust has the same rules.
    """
    if start == len(text):
        return True
    if text[start].islower():
        return False
    if text[stop] == "." and cased(text[stop - 1 : stop]) and not cased(text[stop - 2 : stop - 1]):
        return False
    before, after = text[max(0, stop - NEAR) : stop], text[start : start + NEAR]
    if before.rfind("(") <= before.rfind(")"):
        return True
    closed = after.find(")")
    return closed < 0 or 0 <= after.find("(") < closed


def sentences(text):
    start = 0
    for mark in STOP.finditer(text):
        if ends(text, mark.start(), mark.end()):
            yield text[start : mark.start() + 1]
            start = mark.end()
    if start < len(text):
        yield text[start:]


def segments(block):
    if len(block) < 600 or block.startswith("~~~"):
        yield block
        return
    if (pieces := _native.segments(block)) is not None:
        yield from pieces
        return
    for sentence in sentences(block):
        start = 0
        while len(sentence) - start > 600:
            cut = sentence.rfind(" ", start + 240, start + 600)
            if cut == -1:
                cut = start + 600
            yield sentence[start:cut]
            start = cut
            while start < len(sentence) and sentence[start].isspace():
                start += 1
        if start < len(sentence):
            yield sentence[start:]


# Questions that a definition answers, and the words between a name and its definition.
MEANING = re.compile(
    r"\s*(?:what|who)(?:'s| is| are| was| were)\s+(?:an? |the )?(.+)|\s*(?:что|кто) (?:это )?так\w+\s+(.+)",
    re.I,
)
# The origin of a word often stands between them in brackets, with abbreviations and dashes.
ORIGIN = r"\((?:[^()\n]|\([^()\n]*\)){0,400}\)"
MEANS = (
    rf"\b(?:[^.!?()\n]|{ORIGIN}){{0,160}}?"
    r"(?:\s[—–-]\s|\b(?:is|are|was|were|это|является)\b)"
)


def definition_of(focus):
    """A pattern for the passage that defines the subject of a question, or None."""
    if not (question := MEANING.match(focus)):
        return None
    name = WORD.findall(question[1] or question[2])[:1]
    return re.compile(rf"\W*(?:\w+\W+){{0,3}}?{re.escape(name[0])}{MEANS}", re.I) if name else None


def shorter(piece):
    """Split a long paragraph after its sentences, so that one of them does not bring all others."""
    if len(piece) < CUT or piece.startswith("~~~"):
        yield piece
        return
    mark = found[0] if (found := MARK.match(piece)) else ""
    part = ""
    for sentence in sentences(piece[len(mark) :]):
        if part and len(part) + len(sentence) > CUT:
            yield mark + part
            part = ""
        part = f"{part} {sentence}" if part else sentence
    if part:
        yield mark + part


def ranked(blocks, focus):
    return rank(blocks, focus)[0]


def rank(blocks, focus):
    """Passages by score, and the source positions of those that match the focus."""
    seen = set()
    rows = []
    for block in blocks:
        for piece in (part for segment in segments(block) for part in shorter(segment)):
            key = " ".join(piece.casefold().split())
            if key and key not in seen:
                seen.add(key)
                caption = isinstance(block, Caption)
                rows.append((Caption(piece) if caption else piece, words(piece)))
    freq = Counter(w for _, terms in rows for w in terms)
    # "What" is rare in most texts. It would outweigh the subject of the question.
    target = subject(topics(focus))
    # One-letter words count only when the focus asks for them.
    found = [terms | (target & set(WORD.findall(fold(piece)))) for piece, terms in rows]
    exact = Counter(w for terms in found for w in terms & target)
    weights = {w: math.log1p(len(rows) / exact[w]) for w in target if exact[w]}
    # In code a word of the question often stands inside a name.
    inside = [inner(p) - t if p.startswith("~~~") else frozenset() for p, t in rows]
    deep = Counter(w for terms in inside for w in terms)
    forms = related(target, {**freq, **deep}) if target else {}
    loose, within = {}, {}
    for w, others in forms.items():
        if count := sum(w in t or not others.isdisjoint(t) for t in inside):
            within[w] = INSIDE * math.log1p(len(rows) / count)
        if count := sum(not others.isdisjoint(terms) for _, terms in rows):
            loose[w] = FORM * math.log1p(len(rows) / count)
    scores = []
    hits = set()
    meaning = definition_of(focus)
    above, title, defined = 0, {}, 0
    for i, (piece, terms) in enumerate(rows):
        own = {}
        for w in sorted(target):
            if w in found[i]:
                own[w] = weights[w]
            elif w in loose and not forms[w].isdisjoint(terms):
                own[w] = loose[w]
            elif w in inside[i] or not forms[w].isdisjoint(inside[i]):
                own[w] = within[w]
        hit = sum(own.values())
        if heading(piece):
            above, title = i, own
        elif hit and i - above <= SECTION:
            # The heading names the topic, and the text below often does not repeat it.
            hit += UNDER * sum(value for w, value in title.items() if w not in own)
        lead = 2 / (1 + i * 0.35)
        if caption := isinstance(piece, Caption):
            hit *= BELOW
            lead = 0
        detail = min(len(terms) / 18, 1)
        specificity = sum(math.log1p(len(rows) / freq[w]) for w in sorted(terms)) / max(
            1, len(terms)
        )
        score = hit * 6 + lead + detail + 0.12 * specificity
        if focus and fold(focus) in fold(piece):
            score += 10
            hits.add(i)
        if hit:
            hits.add(i)
            # Articles define their subject first. One passage above it may look the same.
            if meaning and defined < 2 and not caption and meaning.match(STRESS.sub("", piece)):
                defined += 1
                score += 12
        if hit and piece.startswith("~~~"):
            score += 3 + NAMED * naming(piece, target, forms)
            # The place that defines a name explains more than the places that use it.
            if any(definition(row.lstrip("+- ")).casefold() in target for row in piece.split("\n")):
                score += 8
        scores.append((score, i, piece))
    return sorted(scores, key=lambda x: (-x[0], x[1])), hits


def heading(piece):
    """Guess, because passages do not keep their HTML tags."""
    if isinstance(piece, Caption):
        return False
    return len(piece) < 80 and "\n" not in piece and piece[-1] not in ".:;,!?…)"


def nearby(rows, chosen, hits):
    """Passages that explain the chosen matches: the line above, the text or code below."""
    source = {row[1]: row for row in rows}
    found = {}
    for i, piece in chosen:
        above = source[i - 1][2] if i - 1 in source else ""
        places = [i - 1] if above and (heading(above) or above.endswith(":")) else []
        # A matching heading brings its section. Code and captions need nothing after them.
        alone = piece.startswith("~~~") or isinstance(piece, Caption)
        room = 4 if heading(piece) else 0 if alone else 1
        n = i + 1
        while room and n <= i + 8 and n in source and not heading(source[n][2]):
            if isinstance(source[n][2], Caption):
                n += 1
                continue
            places.append(n)
            # "For example:" is of no use without the example.
            room -= not source[n][2].endswith(":")
            n += 1
        found.update(dict.fromkeys(n for n in places if n not in hits))
    return [source[n] for n in found]


def window(piece, target, remaining):
    """Fit a long match without dropping PDF references or breaking code fences."""
    prefix = suffix = ""
    if (marker := re.match(r"~~~[^\n]*\n", piece)) and piece.endswith("\n~~~"):
        prefix, piece, suffix = marker[0], piece[marker.end() : -4], "\n~~~"
    elif marker := MARK.match(piece):
        prefix = marker[0]
        piece = piece[len(prefix) :]
    size = remaining - tokens(prefix + suffix) - 5
    if size < 3:
        return ""
    match = next((m for m in WORD.finditer(piece) if m[0].casefold() in target), None)
    if match is None and target:
        others = set().union(*related(target, words(piece)).values())
        match = next((m for m in WORD.finditer(piece) if m[0].casefold() in others), None)
    offset = tokens(piece[: match.start()]) if match else 0
    ids = encode(piece)
    start = max(0, min(offset - size // 3, len(ids) - size))
    fragment = encoding().decode(ids[start : start + size], errors="ignore").strip()
    if not fragment:
        return ""
    left = "… " if start else ""
    right = " …" if start + size < len(ids) else ""
    return prefix + left + fragment + right + suffix


class Selection:
    """Per-view cache. Never keep document text in a process-wide cache."""

    def __init__(self, docs, focus):
        self.docs = docs
        self.focus = focus
        self.originals = [full(d, i) for i, d in enumerate(docs, 1)]
        self.before = tokens("\n\n".join(self.originals) + "\n")
        self.ranking = {}
        self.lengths = {}
        self.complete = {}

    def report(self, budget=None, unlimited=False):
        return render(self.docs, self.focus, budget, unlimited, selection=self)


def excerpt(doc, index, limit, focus, selection=None):
    key = id(doc)
    if selection is not None:
        if (key, index) not in selection.complete:
            original = full(doc, index)
            selection.complete[key, index] = (
                len(set(doc.blocks)) == len(doc.blocks),
                tokens(original),
            )
        unique, count = selection.complete[key, index]
        if unique and count <= limit:
            return full(doc, index)
    elif tokens(full(doc, index)) <= limit and len(set(doc.blocks)) == len(doc.blocks):
        return full(doc, index)
    label = header(doc, index)
    remaining = limit - tokens(label) - 1
    if remaining < 3:
        return ""
    chosen = []
    target = subject(topics(focus))
    if selection is not None:
        if key not in selection.ranking:
            selection.ranking[key] = rank(doc.blocks, focus)
        rows, hits = selection.ranking[key]
    else:
        rows, hits = rank(doc.blocks, focus)
    # Without a match every passage competes, as it does without a focus.
    stages = [lambda: [row for row in rows if row[1] in hits], lambda: nearby(rows, chosen, hits)]
    clipped = False
    for stage in stages if hits else [lambda: rows]:
        for _, i, piece in stage():
            if remaining < 3 or clipped:
                break
            if selection is None:
                cost = tokens(piece) + 1
            else:
                if (key, i) not in selection.lengths:
                    selection.lengths[key, i] = tokens(piece) + 1
                cost = selection.lengths[key, i]
            if cost <= remaining:
                chosen.append((i, piece))
                remaining -= cost
            elif not chosen and remaining >= 8:
                fragment = window(piece, target, remaining)
                if fragment:
                    chosen.append((i, fragment))
                    clipped = True
    while chosen:
        result = "\n".join([label, *(s for _, s in sorted(chosen))])
        if tokens(result) <= limit:
            return result
        chosen.pop()
    return "" if any(doc.blocks) else label


def render(docs, focus="", budget=None, unlimited=False, *, selection=None):
    if selection is None:
        originals = [full(d, i) for i, d in enumerate(docs, 1)]
        before = tokens("\n\n".join(originals) + "\n")
    else:
        originals, before = selection.originals, selection.before
    if unlimited:
        budget = before
    elif budget is None:
        budget = min(1200, max(FLOOR, 256 * len(docs), math.ceil(before * 0.25)))
    if before <= budget:
        output = originals
        used = docs
    else:
        output = []
        used = []
        left = budget - 1
        for i, doc in enumerate(docs):
            share = left // (len(docs) - i)
            label = header(doc, len(used) + 1)
            share = min(left, max(share, tokens(label) + 16))
            part = excerpt(doc, len(used) + 1, share, focus, selection)
            if part and tokens("\n\n".join([*output, part]) + "\n") <= budget:
                used.append(doc)
                output.append(part)
                left = budget - tokens("\n\n".join(output) + "\n\n")
        if not output:
            raise EyeError("Budget too small for a source citation. Increase --budget")
    text = "\n\n".join(output) + "\n"
    after = tokens(text)
    stats = {
        "encoding": "cl100k_base",
        "before": before,
        "after": after,
        "saved_pct": round(100 * (before - after) / before, 1),
        "budget": budget,
        "omitted_sources": len(docs) - len(used),
    }
    return Report(text, used, stats)
