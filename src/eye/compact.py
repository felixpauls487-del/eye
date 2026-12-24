"""Extractive selection. Budget the rendered text, including attribution."""

import math
import re
from collections import Counter
from functools import lru_cache
from urllib.parse import unquote

import tiktoken

from .net import EyeError

WORD = re.compile(r"\w+", re.UNICODE)


@lru_cache(maxsize=1)
def encoding():
    try:
        return tiktoken.get_encoding("cl100k_base")
    except (OSError, ValueError) as exc:
        raise EyeError("Cannot load cl100k_base. Connect once to download the tokenizer.") from exc


def tokens(text):
    return len(encoding().encode_ordinary(text))


def words(text):
    return {w for w in WORD.findall(text.casefold()) if len(w) > 1}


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


def segments(block):
    if len(block) < 600 or block.startswith("~~~"):
        yield block
        return
    for sentence in re.split(r"(?<=[.!?。！？])\s+", block):
        while len(sentence) > 600:
            cut = sentence.rfind(" ", 0, 600)
            if cut < 240:
                cut = 600
            yield sentence[:cut]
            sentence = sentence[cut:].lstrip()
        if sentence:
            yield sentence


def ranked(blocks, focus):
    seen = set()
    rows = []
    for block in blocks:
        for piece in segments(block):
            key = " ".join(piece.casefold().split())
            if key and key not in seen:
                seen.add(key)
                rows.append((piece, words(piece)))
    freq = Counter(w for _, terms in rows for w in terms)
    target = words(focus)
    weights = {w: math.log1p(len(rows) / freq[w]) for w in target if freq[w]}
    scores = []
    for i, (piece, terms) in enumerate(rows):
        hit = sum(weights.get(w, 0) for w in sorted(terms & target))
        lead = 2 / (1 + i * 0.35)
        detail = min(len(terms) / 18, 1)
        specificity = sum(math.log1p(len(rows) / freq[w]) for w in sorted(terms)) / max(
            1, len(terms)
        )
        score = hit * 6 + lead + detail + 0.12 * specificity
        if focus and focus.casefold() in piece.casefold():
            score += 10
        if hit and piece.startswith("~~~"):
            score += 3
        scores.append((score, i, piece))
    return sorted(scores, key=lambda x: (-x[0], x[1]))


def excerpt(doc, index, limit, focus):
    original = full(doc, index)
    if tokens(original) <= limit and len(set(doc.blocks)) == len(doc.blocks):
        return original
    label = header(doc, index)
    remaining = limit - tokens(label) - 1
    if remaining < 3:
        return ""
    chosen = []
    target = words(focus)
    for _, i, piece in ranked(doc.blocks, focus):
        if remaining < 3:
            break
        ids = encoding().encode_ordinary(piece)
        if len(ids) + 1 <= remaining:
            chosen.append((i, piece))
            remaining -= len(ids) + 1
        elif not chosen and remaining >= 8:
            # If a paragraph is too long, keep a window near the first match.
            match = next((m for m in WORD.finditer(piece) if m[0].casefold() in target), None)
            offset = tokens(piece[: match.start()]) if match else 0
            start = max(0, min(offset - remaining // 3, len(ids) - remaining + 4))
            fragment = (
                encoding().decode(ids[start : start + remaining - 4], errors="ignore").strip()
            )
            chosen.append((i, ("… " if start else "") + fragment + " …"))
            break
    while chosen:
        result = "\n".join([label, *(s for _, s in sorted(chosen))])
        if tokens(result) <= limit:
            return result
        chosen.pop()
    return "" if any(doc.blocks) else label


def render(docs, focus="", budget=None, unlimited=False):
    originals = [full(d, i) for i, d in enumerate(docs, 1)]
    before = tokens("\n\n".join(originals) + "\n")
    if unlimited:
        budget = before
    elif budget is None:
        budget = min(1200, max(256 * len(docs), math.ceil(before * 0.25)))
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
            part = excerpt(doc, len(used) + 1, share, focus)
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
    return text, used, stats
