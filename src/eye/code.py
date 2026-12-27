"""Split source code into passages that keep a definition and its line numbers together."""

import re

# Characters. A passage may grow past SOFT, but then ends at the next blank line.
SOFT, HARD, TINY = 900, 1800, 200
KEYWORD = re.compile(
    r"\s*(?:(?:export|default|public|private|protected|internal|static|async|abstract|final|"
    r"pub(?:\([^)]*\))?|unsafe|extern|override|inline|virtual|sealed|partial|open|data|suspend|"
    r"declare)\s+)*"
    r"(?:def|class|function\*?|fn|func|fun|interface|struct|enum|trait|type|module|namespace|"
    r"object|record|protocol|extension|impl(?:<[^>]*>)?)\s+(?:\([^)]*\)\s*)?([\w$]+)"
)
ASSIGNED = re.compile(
    r"\s*(?:export\s+)?(?:(?:const|let|var)\s+)?(?:[\w$]+\.)*([\w$]+)\s*(?::[^=]*)?=\s*"
    r"(?:async\s*)?(?:function\b|\([^)]*\)\s*(?::[^=]*)?=>|[\w$]+\s*=>)"
)
# name(...) { in JavaScript, C, C++, Java and shell
BRACED = re.compile(r"\s*(?:[\w<>\[\],:*&.~]+\s+)*[*&]*([\w$:~#]+)\s*\([^;]*\)[^;=]*\{\s*$")
STATEMENTS = frozenset("if for while switch catch return else do try with when match using".split())
PREFIX = ("@", "#", "//", "/*", "*", "--")
CLOSING = re.compile(r"\s*(?:[)\]}]|(?:end|else|elif|except|finally|catch|esac|fi|done)\b)")


def definition(line):
    """The name a line defines, or an empty string."""
    line = line[:300]
    if match := KEYWORD.match(line) or ASSIGNED.match(line):
        return match[1]
    match = BRACED.match(line) if line.rstrip().endswith("{") else None
    if match and match[1] not in STATEMENTS and line.split()[0] not in STATEMENTS:
        return match[1]
    return ""


def indent(line):
    line = line.expandtabs(4)
    return len(line) - len(line.lstrip())


def passages(lines):
    """Yield (first, last, names of the enclosing definitions), counting lines from 0."""
    scopes = []
    start = lead = None
    base = size = 0
    label = ""
    opened = blank = False
    for i, line in enumerate(lines):
        if not line.strip():
            blank = True
            continue
        depth = indent(line)
        name = definition(line)
        closing = CLOSING.match(line)
        comment = line.lstrip().startswith(PREFIX)
        if lead and not name and (blank or not (depth > lead[1] or closing or comment)):
            lead = None
        at = lead[0] if name and lead and lead[1] == depth else i
        if start is None:
            cut = True
        elif closing:
            cut = size > HARD * 2
        elif name:
            cut = depth <= base or (size >= TINY and (blank or at != i))
        elif blank:
            cut = depth < base or (opened and depth == base) or size > SOFT
        else:
            cut = size > HARD
        if not closing:
            while scopes and scopes[-1][0] >= depth:
                scopes.pop()
        if cut:
            if start is not None:
                yield start, at - 1, label
            start, base = at, depth
            size = sum(len(row) + 1 for row in lines[at:i])
            opened = bool(name)
            label = ".".join(scope for _, scope in scopes[-3:])
        if name:
            scopes.append((depth, name))
            lead = None
        elif lead is None and comment:
            lead = (i, depth)
        size += len(line) + 1
        blank = False
    if start is not None:
        yield start, len(lines) - 1, label


def fence(lines, first, label="", last=None):
    """One code block. The marker names its lines and the definitions around it."""
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    last = first + len(lines) - 1 if last is None else last
    span = f"L{first}-{last}" if last > first else f"L{first}"
    return "\n".join([f"~~~ {span} {label}".rstrip(), *lines, "~~~"])


def blocks(lines, first=1, last=None):
    """Passages between two line numbers, both included."""
    last = min(last or len(lines), len(lines))
    for start, end, label in passages(lines):
        start, end = max(start, first - 1), min(end, last - 1)
        if start <= end and any(row.strip() for row in lines[start : end + 1]):
            yield fence(lines[start : end + 1], start + 1, label)
