"""Rough English and Russian word forms for ranking. Related words share at least one key.

These rules trade precision for size. A false match only adds a reduced score to a passage.
"""

import re
from functools import lru_cache

# Single letters that are ordinary words. Others, such as C or R, can name a topic.
MINOR = frozenset("aiавикосуя")
# Function words match only themselves. Otherwise notes finds every "not".
COMMON = frozenset(
    "about after again also and any are because been before being but can could did does doing done "
    "during each else even ever every few for from had has have having her here his how into its "
    "just less many may more most much must new nor not now off once one only other our out over "
    "same she should since some still such than that the their them then there these they this "
    "those through too under until use very via was were what when where which while who why will "
    "with would yet you your "
    "без более больше был была были было быть вам вас ведь весь вместе вот все всегда всего всей "
    "всем всех всю где даже для его ему если есть еще ещё здесь или иногда как какая какие какой "
    "когда которая которого которой которые который которых кто куда лишь между меня мне много "
    "может можно мой мы над надо нам нас него нее неё ней нет нибудь никогда них ничего ним ними "
    "однако она они оно очень перед под пока после потом потому почти при про раз сам сама сами "
    "само своей свои своих свой свою себе себя сейчас сначала снова также такая такие такой там "
    "тебя тем теперь тех том тоже той только тому тот тут уже хотя часто чем через чего чем что "
    "чтобы чуть эта эти этих это этого этой этом этому этот эту".split()
)
# Short words of a question. Like COMMON, they say nothing about its subject.
SMALL = frozenset(
    "an as at be by do if in is it my no of on or so to up us we во да до за из ко ли на не ни но об "
    "от по со то уж это такое".split()
)
VOWEL = re.compile("[aeiouy]")
# The shortest stem wins, so the longest ending is removed.
RUSSIAN = re.compile(
    r"(\w{3,}?)(?:"
    r"ирова(?:ть|н\w*|л\w*)|иру(?:ет|ют|ем|й\w*|ю\w*)|аци(?:я|и|ю|ей|й|ям|ями|ях)|"
    r"[ае]ни(?:е|я|ю|ем|й|ям|ями|ях)|"
    r"[аяиеу]ть|[аяе]ет|[ая]ют|ешь|ишь|ет|ит|ут|ют|"
    r"[оы]го|[ое]му|[иы]ми|[иыое]й|[ая]я|[ое]е|[иы]е|[ую]ю|[иы]х|[иыоея]м|"
    r"[ая]ми|[ая]х|[оеё]в|ам|и[яиюе]|и(?:ем|ям|ях|ями)|ь[яиюе]|"
    r"[аяоеуюыиьй])"
)


def english(word):
    if word.endswith(("ies", "ied")) and len(word) > 4:
        return {word[:-3] + "y"}
    if word.endswith("s") and not word.endswith(("ss", "us", "is")) and len(word) > 3:
        word = word[:-1]
    found = {word}
    for ending, least in (("ation", 3), ("ing", 3), ("ed", 4), ("ion", 5)):
        stem = word.removesuffix(ending)
        if stem == word or len(stem) < least or not VOWEL.search(stem) or word.endswith("eed"):
            continue
        found.add(stem)
        # running and cancelled, but not filled
        if stem[-1] == stem[-2] and (stem[-1] not in "lsz" or len(stem) > 5):
            found.add(stem[:-1])
    return {w[:-1] if w.endswith("e") and len(w) > 3 else w for w in found}


def russian(word):
    word = word.replace("ё", "е")
    found = {word}
    if word.endswith("ся") and len(word) > 5:
        word = word[:-2]
    if match := RUSSIAN.fullmatch(word):
        found.add(match[1])
    # память is a noun, not a verb in -ять
    if word.endswith("ь") and len(word) > 3:
        found.add(word[:-1])
    return found


@lru_cache(maxsize=16384)
def keys(word):
    if word in COMMON:
        return frozenset()
    if len(word) > 3 and word.isalpha():
        if word.isascii():
            return frozenset(english(word))
        if "а" <= word[0] <= "я" or word[0] == "ё":
            return frozenset(russian(word))
    return frozenset((word,))


def subject(words):
    """The words that name the subject of a question, or all of them when nothing else is left."""
    return words - COMMON - SMALL or words


def related(target, vocabulary):
    """Map each target word to its other forms in the text."""
    wanted = {word: keys(word) for word in target}
    every = frozenset().union(*wanted.values())
    found = {word: set() for word in target}
    for other in vocabulary:
        if every.isdisjoint(shared := keys(other)):
            continue
        for word, options in wanted.items():
            if other != word and not options.isdisjoint(shared):
                found[word].add(other)
    return found
