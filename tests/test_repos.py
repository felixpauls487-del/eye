import json

import pytest

from eye import engine, repos, server
from eye.changes import build_delta, snapshot
from eye.code import definition, passages
from eye.compact import render
from eye.net import EyeError, Response

REPO = "https://github.com/me/app"
PYTHON = """import os

LIMIT = 5


def first(value):
    return value + LIMIT


class Client:
    \"\"\"Talks to the server.\"\"\"

    def __init__(self, url):
        self.url = url
        self.timeout = 30
        self.headers = {"accept": "text/html", "language": "en", "encoding": "identity"}
        self.retries = [1, 2, 4, 8, 16, 32]

    @property
    def host(self):
        return self.url.split("/")[2]

    def send(self, body):
        # first() prepares the body
        data = first(body)

        return os.write(1, data)
"""
DIFF = """diff --git a/src/app.py b/src/app.py
index 1..2 100644
--- a/src/app.py
+++ b/src/app.py
@@ -10,3 +10,4 @@ def load(path):
     data = read(path)
-    return data
+    check(data)
+    return clean(data)
 
diff --git a/old.txt b/new.txt
similarity index 100%
rename from old.txt
rename to new.txt
diff --git a/logo.png b/logo.png
new file mode 100644
Binary files /dev/null and b/logo.png differ
"""


def serve(monkeypatch, pages):
    seen = []

    def get(url, **options):
        seen.append(url)
        if url not in pages:
            raise EyeError("github.com returned HTTP 404")
        final, text, mime = pages[url]
        return Response(final or url, text, mime)

    monkeypatch.setattr(repos, "get", get)
    return seen


def python_file(monkeypatch, text=PYTHON):
    raw = "https://raw.githubusercontent.com/me/app/main/src/client.py"
    serve(monkeypatch, {REPO + "/raw/main/src/client.py": (raw, text, "text/plain")})
    return REPO + "/blob/main/src/client.py"


@pytest.mark.parametrize(
    ("line", "name"),
    [
        ("async def load(path):", "load"),
        ("    class Client(Base):", "Client"),
        ("export default async function start() {", "start"),
        ("export const useThing = (a, b) => {", "useThing"),
        ("app.render = function render(name) {", "render"),
        ("func (c *Context) Bind(obj any) error {", "Bind"),
        ("pub(crate) fn walk<T>(x: T) -> bool {", "walk"),
        ("impl<T> Display for Row<T> {", "Display"),
        ("  public static int count(String s) {", "count"),
        ("  handle(event) {", "handle"),
        ("    if (ready) {", ""),
        ("    } else if (x) {", ""),
        ("    return call(value)", ""),
        ("    data = first(body)", ""),
        ("for (const x of rows) {", ""),
        ("a " * 5000 + "{", ""),
    ],
)
def test_definition(line, name):
    assert definition(line) == name


def test_passages_cover_every_line_once():
    lines = PYTHON.split("\n")
    parts = list(passages(lines))
    covered = [n for start, end, _ in parts for n in range(start, end + 1)]
    assert covered == list(range(len(lines)))
    send = next(p for p in parts if lines[p[0]].strip().startswith("def send"))
    assert send[2] == "Client" and "os.write" in "\n".join(lines[send[0] : send[1] + 1])


def test_file_with_focus(monkeypatch):
    url = python_file(monkeypatch)
    doc = engine.lookup([url]).docs[0]
    assert (doc.title, doc.url, doc.source) == ("client.py", url, "code")
    text = render([doc], "first", 60).text
    # The definition wins over the comment and the call in send().
    assert "~~~ L6-7\ndef first(value):\n    return value + LIMIT\n~~~" in text
    # A decorator stays with its method, and the marker names the class.
    assert "~~~ L19-21 Client\n    @property\n    def host(self):" in render([doc], "host", 60).text


def test_mcp_reads_the_same_file(monkeypatch):
    url = python_file(monkeypatch)
    reply = server.invoke("eye_read", {"url": url, "focus": "send", "budget": 90}, {})
    assert "def send(self, body):" in reply


@pytest.mark.parametrize(
    ("lines", "expected"),
    [
        ("L6-L7", ["~~~ L6-7\ndef first(value):\n    return value + LIMIT\n~~~"]),
        ("L7", ["~~~ L7\n    return value + LIMIT\n~~~"]),
        ("L7C5-L6C1", ["~~~ L6-7\ndef first(value):\n    return value + LIMIT\n~~~"]),
    ],
)
def test_line_links(monkeypatch, lines, expected):
    url = python_file(monkeypatch) + "#" + lines
    doc = engine.lookup([url]).docs[0]
    assert doc.blocks == expected and doc.url == url


def test_lines_outside_the_file(monkeypatch):
    url = python_file(monkeypatch)
    with pytest.raises(EyeError, match=r"This file has \d+ lines"):
        engine.lookup([url + "#L900"])


def test_moved_lines_are_not_changes(monkeypatch):
    before = snapshot(engine.lookup([python_file(monkeypatch)]).docs[0])
    after = engine.lookup([python_file(monkeypatch, "# A comment\n\n" + PYTHON)]).docs[0]
    delta, added, removed = build_delta(after, before)
    assert (added, removed) == (1, 1)  # Only the passage that gained the comment
    assert not any("Client" in row for row in delta.blocks)


def test_text_file_keeps_examples_whole(monkeypatch):
    text = "# Guide\n\nInstall it.\n\n```sh\npip install app\n\napp run\n```\nDone.\n"
    serve(monkeypatch, {REPO + "/raw/main/README.md": (None, text, "text/plain")})
    doc = engine.lookup([REPO + "/blob/main/README.md?plain=1"]).docs[0]
    assert doc.source == "text"
    assert doc.blocks == [
        "# Guide",
        "Install it.",
        "~~~\npip install app\n\napp run\n~~~",
        "Done.",
    ]


def folder(names, total=None):
    items = [
        {"name": n.rstrip("/"), "contentType": "directory" if n.endswith("/") else "file"}
        for n in names
    ]
    data = {"payload": {"route": {"tree": {"items": items, "totalCount": total or len(items)}}}}
    data = json.dumps(data)
    return f'<script type="application/json" data-target="react-app.embeddedData">{data}</script>'


@pytest.mark.parametrize("kind", ["tree", "blob"])
def test_folder(monkeypatch, kind):
    page = (REPO + "/tree/fix/a/src", folder(["lib/", "my file.py"]), "text/html")
    asked = REPO + ("/tree" if kind == "tree" else "/raw") + "/fix/a/src"
    serve(monkeypatch, {asked: page})
    doc = engine.lookup([f"{REPO}/{kind}/fix/a/src"]).docs[0]
    assert doc.title == "src/ · 2 entries" and doc.blocks == ["lib/", "my file.py"]
    assert doc.links == [
        ("lib/", REPO + "/tree/fix/a/src/lib"),
        ("my file.py", REPO + "/blob/fix/a/src/my%20file.py"),
    ]


def test_long_folder_says_it_is_incomplete(monkeypatch):
    page = (None, folder(["a.py", "b.py"], total=900), "text/html")
    serve(monkeypatch, {REPO + "/tree/main/src": page})
    doc = engine.lookup([REPO + "/tree/main/src"]).docs[0]
    assert doc.title == "src/ · first 2 of 900 entries"


def test_folder_link_to_a_file(monkeypatch):
    pages = {
        REPO + "/tree/main/app.py": (REPO + "/blob/main/app.py", "<html></html>", "text/html"),
        REPO + "/raw/main/app.py": (None, "x = 1\n", "text/plain"),
    }
    serve(monkeypatch, pages)
    doc = engine.lookup([REPO + "/tree/main/app.py"]).docs[0]
    assert doc.blocks == ["~~~ L1\nx = 1\n~~~"]


PAGE = "<title>Fix it</title><main><p>Please review this pull request today.</p></main>"
SUMMARY = (
    "Changed files: 3\nsrc/app.py (+2 −1)\nnew.txt (+0 −0, was old.txt)\nlogo.png (binary, new)"
)
CHANGE = """~~~ L10-13 src/app.py load
     data = read(path)
-    return data
+    check(data)
+    return clean(data)
~~~"""


@pytest.mark.parametrize("view", ["", "/files"])
def test_pull_request(monkeypatch, view):
    link = REPO + "/pull/7"
    serve(
        monkeypatch, {link: (None, PAGE, "text/html"), link + ".diff": (None, DIFF, "text/plain")}
    )
    doc = engine.lookup([link + view]).docs[0]
    talk = [] if view else ["Please review this pull request today."]
    assert doc.blocks == [SUMMARY, *talk, CHANGE]
    assert "check(data)" in render([doc], "load", 90).text


@pytest.mark.parametrize("diff", [None, "<!DOCTYPE html><p>Too large</p>"])
def test_pull_request_without_changes(monkeypatch, diff):
    link = REPO + "/pull/7"
    pages = {link: (None, PAGE, "text/html")}
    if diff:
        pages[link + ".diff"] = (None, diff, "text/html")
    serve(monkeypatch, pages)
    view = engine.lookup([link])
    assert view.docs[0].blocks == ["Please review this pull request today."]
    assert "Changes are not available" in view.warnings[0]


@pytest.mark.parametrize("path", ["", "/issues/3", "/releases", "/pull/new/fix", "/pulls"])
def test_other_pages_use_the_html_reader(monkeypatch, path):
    serve(monkeypatch, {})
    assert repos.github_page(repos.urlsplit(REPO + path)) is None
    assert repos.github_page(repos.urlsplit("https://example.org/me/app/blob/main/a.py")) is None


def test_link_to_a_blank_line_shows_the_code_around_it(monkeypatch):
    lines = PYTHON.split("\n")
    blank = next(
        n for n, line in enumerate(lines, 1) if not line and "data = first" in lines[n - 2]
    )
    doc = engine.lookup([f"{python_file(monkeypatch)}#L{blank}"]).docs[0]
    assert len(doc.blocks) == 1 and "def send(self, body):" in doc.blocks[0]
    assert doc.blocks[0].startswith("~~~ L") and "Client" in doc.blocks[0].split("\n")[0]


def test_empty_file(monkeypatch):
    with pytest.raises(EyeError, match="This file is empty"):
        engine.lookup([python_file(monkeypatch, "\n\n") + "#L1"])


def test_file_names_in_other_alphabets():
    name = '"{}/\\320\\277\\321\\200 \\"1\\".txt"'
    old, new = name.format("a"), name.format("b")
    diff = f"diff --git {old} {new}\n--- {old}\n+++ {new}\n@@ -1 +1 @@\n-a\n+b\n"
    assert repos.changes(diff) == [
        'Changed files: 1\nпр "1".txt (+1 −1)',
        '~~~ L1 пр "1".txt\n-a\n+b\n~~~',
    ]
    assert repos.changes(f"diff --git {old} {new}\nold mode 1\n")[0].endswith('пр "1".txt (+0 −0)')


def test_deleted_file_keeps_its_name():
    head = "diff --git a/x.py b/x.py\ndeleted file mode 1\n--- a/x.py\n+++ /dev/null\n"
    assert repos.changes(head + "@@ -1 +0,0 @@\n-a\n")[0] == (
        "Changed files: 1\nx.py (+0 −1, deleted)"
    )
