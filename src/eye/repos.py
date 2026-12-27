"""Files, folders and pull request changes on GitHub, without an API key."""

import json
import re
from urllib.parse import quote, unquote, urlsplit

from .code import HARD, SOFT, blocks, definition, fence, passages
from .net import EyeError, get
from .read import CONTROLS, Document, clean, parse

SITE = "https://github.com"
TREE = re.compile(r"/([^/]+/[^/]+)/(blob|tree|raw)/(.+?)/?")
PULL = re.compile(r"/([^/]+/[^/]+)/pull/(\d+)(?:/(files|changes|commits|checks))?/?")
LINES = re.compile(r"L(\d+)(?:C\d+)?(?:-L?(\d+)(?:C\d+)?)?")
PROSE = re.compile(
    r".*\.(?:md|mdx|markdown|rst|txt|adoc)|readme|licen[sc]e|copying|notice|authors|changelog",
    re.I,
)
DATA = re.compile(r'<script[^>]*"react-app\.embeddedData"[^>]*>(.*?)</script>', re.S)
HUNK = re.compile(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@ ?(.*)")


def rows(text):
    """Lines as GitHub counts them, without control characters."""
    text = text.replace("\r\n", "\n").removesuffix("\n")
    return [CONTROLS.sub("", line) for line in text.split("\n")]


def prose(lines):
    """Paragraphs of a text file. Keep fenced examples whole."""
    part = []
    mark = ""
    for line in lines:
        ticks = re.match(r"\s*(```|~~~)", line)
        if mark:
            if ticks and ticks[1] == mark:
                if part:
                    yield "\n".join(["~~~", *part, "~~~"])
                part, mark = [], ""
            else:
                part.append(line.rstrip())
        elif ticks or not line.strip():
            if part:
                yield "\n".join(part)
            part, mark = [], ticks[1] if ticks else ""
        else:
            part.append(line.rstrip())
    if part:
        yield "\n".join(["~~~", *part, "~~~"] if mark else part)


def file_page(response, url, fragment):
    lines = rows(response.text)
    name = clean(unquote(url.rsplit("/", 1)[1]))
    first, last = 1, len(lines)
    if chosen := LINES.fullmatch(fragment):
        first, last = sorted((int(chosen[1]), int(chosen[2] or chosen[1])))
        if not 1 <= first <= len(lines):
            raise EyeError(f"This file has {len(lines)} lines")
        url += "#" + fragment
    if PROSE.fullmatch(name):
        source, found = "text", list(prose(lines[first - 1 : last]))
    else:
        source, found = "code", list(blocks(lines, first, last))
    if not found:
        # A link can point at a blank line. Show the definition around it instead.
        if not any(line.strip() for line in lines):
            raise EyeError("This file is empty")
        near = next((p for p in passages(lines) if p[0] < first <= p[1] + 1), (0, HARD // 40, ""))
        found = [fence(lines[near[0] : near[1] + 1], near[0] + 1, near[2])]
    return Document(name, url, source, found)


def listing(html):
    """The folder data GitHub embeds in its page."""
    for script in DATA.finditer(html):
        try:
            todo = [json.loads(script[1])]
        except (ValueError, RecursionError):
            continue
        while todo:
            node = todo.pop()
            if isinstance(node, dict):
                tree = node.get("tree")
                if isinstance(tree, dict) and isinstance(tree.get("items"), list):
                    return tree["items"], tree.get("totalCount") or len(tree["items"])
                todo.extend(node.values())
    return [], 0


def folder_page(response):
    items, total = listing(response.text)
    if not items:
        return parse(response)
    url = response.url.split("?")[0].split("#")[0].rstrip("/")
    repo, _, place = TREE.fullmatch(urlsplit(url).path).groups()
    links = []
    for item in items:
        folder = item["contentType"] == "directory"
        link = f"{SITE}/{repo}/{'tree' if folder else 'blob'}/{place}/{quote(item['name'])}"
        links.append((clean(item["name"]) + "/" * folder, link))
    count = f"{total} entries" if total <= len(items) else f"first {len(items)} of {total} entries"
    title = f"{clean(unquote(url.rsplit('/', 1)[1]))}/ · {count}"
    return Document(title, url, "folder", [name for name, _ in links], links)


def hunks(path, body):
    """Split one file's changes. Line numbers refer to the new version."""
    for part in re.split(r"(?m)^(?=@@ )", body):
        head, _, text = part.partition("\n")
        if not (match := HUNK.match(head)):
            continue
        line = int(match[1])
        label = f"{path} " + definition(match[2])
        chunk, first, size = [], line, 0
        for row in rows(text):
            if row.startswith("\\"):  # No newline at end of file
                continue
            if size > SOFT * 2 or (size > SOFT and not row.strip()):
                yield fence(chunk, first, label, last=line - 1)
                chunk, first, size = [], line, 0
            chunk.append(row)
            size += len(row) + 1
            line += not row.startswith("-")
        yield fence(chunk, first, label, last=line - 1)


def unquoted(name):
    """Git writes other alphabets as octal bytes between quotes."""
    if len(name) > 1 and name[0] == name[-1] == '"':
        name = re.sub(
            r"\\([0-7]{3}|.)",
            lambda m: chr(int(m[1], 8) & 255) if len(m[1]) == 3 else m[1],
            name[1:-1],
        )
        name = name.encode("latin-1", "replace").decode("utf-8", "replace")
    return clean(name)


def file_name(head, mark, renamed):
    """The path in one header line of a diff, or an empty string."""
    if match := re.search(rf"^{renamed} (.+)$", head, re.M):
        return unquoted(match[1])
    match = re.search(rf"^{mark} (.+)$", head, re.M)
    name = unquoted(match[1].rstrip("\t")) if match else ""
    return "" if name == "/dev/null" else name[2:]


def changes(diff):
    """One passage that lists the changed files, then their changes."""
    names, found = [], []
    for part in re.split(r"(?m)^(?=diff --git )", diff):
        if not part.strip():
            continue
        head, mark, body = part.partition("\n@@ ")
        old = file_name(head, "---", "rename from")
        new = file_name(head, "[+]{3}", "rename to")
        first = head.split("\n", 1)[0]
        path = new or old or unquoted(re.split(r' (?="?b/)', first)[-1]).removeprefix("b/")
        signs = [row[:1] for row in body.split("\n")[1:]]
        state = [f"+{signs.count('+')} −{signs.count('-')}"]
        if "\nnew file" in head:
            state.append("new")
        elif "\ndeleted file" in head:
            state.append("deleted")
        elif "\nrename from " in head:
            state.append("was " + old)
        if "\nBinary files" in head:
            state[0] = "binary"
        names.append(f"{path} ({', '.join(state)})")
        if mark:
            found.extend(hunks(path, "@@ " + body))
    if not names:
        return []
    shown = names[:60] + [f"{len(names) - 60} more"] * (len(names) > 60)
    return ["\n".join([f"Changed files: {len(names)}", *shown]), *found]


def pull_page(repo, number, view):
    url = f"{SITE}/{repo}/pull/{number}"
    doc = parse(get(url))
    try:
        response = get(url + ".diff")
        if response.text.strip() and not response.text.startswith("diff --git "):
            raise EyeError("Not a diff")
        found = changes(response.text)
    except EyeError:
        doc.notice = "Changes are not available. Showing the description only."
        return doc
    talk = [] if found and view in ("files", "changes") else doc.blocks
    doc.blocks = [*found[:1], *talk, *found[1:]]
    return doc


def github_page(parts):
    """Read a file, folder or pull request. Leave every other page to the HTML reader."""
    if parts.hostname not in ("github.com", "www.github.com"):
        return None
    if match := PULL.fullmatch(parts.path):
        return pull_page(*match.groups())
    if not (match := TREE.fullmatch(parts.path)):
        return None
    repo, kind, place = match.groups()
    # GitHub redirects a file link to a folder, and the other way around.
    response = get(f"{SITE}/{repo}/{'tree' if kind == 'tree' else 'raw'}/{place}")
    path = urlsplit(response.url).path
    if kind == "tree" and "/blob/" in path:
        response = get(f"{SITE}/{repo}/raw/{place}")
    elif urlsplit(response.url).hostname == "github.com" and "html" in response.mime:
        return folder_page(response)
    return file_page(response, f"{SITE}/{repo}/blob/{place}", parts.fragment)
