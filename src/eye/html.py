"""Turn an HTML page into passages without losing text between or outside its tags."""

import re

from bs4 import BeautifulSoup, Tag
from bs4.element import PreformattedString

# Also halves of a character, which JSON can contain where a site cut an emoji. No file takes them.
CONTROLS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069\ud800-\udfff]")
HEADINGS = frozenset(("h1", "h2", "h3", "h4", "h5", "h6"))
# Text directly in these elements is a passage of its own.
PASSAGE = HEADINGS | {"p", "li", "dt", "dd", "blockquote", "figcaption", "caption", "summary"}
BLOCK = PASSAGE | frozenset(
    "address article aside body center details dir div dl fieldset figure footer form header hr "
    "html legend main menu nav ol pre section table tbody td tfoot th thead tr ul".split()
)
# An element that contains one of these is a container, not a single passage.
PARTS = PASSAGE | {"pre", "tr", "ul", "ol", "dl", "table"}
# A start tag that ends an open element, and the ancestors that stop the search for it.
# Authors may leave out these end tags, and html.parser would nest the elements instead.
CELL = frozenset(("td", "th"))
ITEMS = frozenset(("ul", "ol", "menu", "dir"))
ENDS = {
    "li": (frozenset(("li",)), ITEMS),
    "dt": (frozenset(("dt", "dd")), frozenset(("dl",))),
    "dd": (frozenset(("dt", "dd")), frozenset(("dl",))),
    "tr": (frozenset(("tr",)), frozenset(("table",))),
    "td": (CELL, frozenset(("tr", "table"))),
    "th": (CELL, frozenset(("tr", "table"))),
    **dict.fromkeys(
        ("tbody", "thead", "tfoot"),
        (frozenset(("tbody", "thead", "tfoot")), frozenset(("table",))),
    ),
}
PARAGRAPH = frozenset(("p",))
ENDS_PARAGRAPH = (
    BLOCK - CELL - {"body", "html", "tr", "tbody", "thead", "tfoot", "caption", "legend"}
)
SCOPE = CELL | {"table", "caption", "button", "object", "template", "body", "html"}
# Captions on wikis and blogs that do not use figcaption.
CAPTIONS = frozenset(
    ("thumbcaption", "infobox-caption", "media-caption", "gallerytext", "wp-caption-text")
)
DEPTH = 60  # How far up to look for an open element.
ROW = 600  # Characters. A longer row with several paragraphs in a cell is split into them.
NESTED = 400  # Browsers stop at about 500 levels. Text further down is kept.


class Caption(str):
    """A passage below a picture. Excerpts prefer the text around it."""


def clean(text):
    return " ".join(CONTROLS.sub("", text).split())


class Page(BeautifulSoup):
    """A soup that closes paragraphs, list items and table cells as browsers do."""

    def handle_starttag(self, name, *args, **options):
        if name in ENDS_PARAGRAPH:
            self.finish(PARAGRAPH, SCOPE)
        if name in ENDS:
            self.finish(*ENDS[name])
        if len(self.tagStack) > NESTED:
            return None
        return super().handle_starttag(name, *args, **options)

    def finish(self, names, scope):
        tag = self.currentTag
        for _ in range(DEPTH):
            if tag is None or tag is self or tag.name in scope:
                return
            if tag.name in names:
                self.handle_endtag(tag.name)
                return
            tag = tag.parent


def strings(tag):
    """The text of an element in order, without comments. Blocks inside it stay apart."""
    for node in tag.descendants:
        if isinstance(node, Tag):
            if node.name == "br" or node.name in BLOCK:
                yield " "
        elif not isinstance(node, PreformattedString):
            yield str(node)


def whole(tag):
    """The text of a simple passage or table row, or None if it has parts of its own."""
    breaks = 0
    paragraphs = False
    for node in tag.descendants:
        if isinstance(node, Tag):
            if node.name == "p" and tag.name == "tr":
                paragraphs = True
            elif node.name in PARTS:
                return None
            breaks += node.name == "br"
        elif breaks < 2 and not node.isspace():
            breaks = 0
        if breaks > 1:  # An empty line separates paragraphs on old pages.
            return None
    if tag.name != "tr":
        return clean("".join(strings(tag)))
    cells = tag.find_all(CELL)
    texts = [clean("".join(strings(cell))) for cell in cells]
    if paragraphs:
        # Sphinx puts every cell into a paragraph. A page laid out with a table has one filled
        # cell or long ones with many paragraphs.
        many = any(len(cell.find_all("p", limit=2)) > 1 for cell in cells)
        if sum(map(bool, texts)) < 2 or (many and sum(map(len, texts)) > ROW):
            return None
    return " | ".join(texts) if any(texts) else ""


def fenced(tag):
    """Code with its line breaks, also where a site draws each line as an element."""
    parts = [""]
    for node in tag.descendants:
        if isinstance(node, Tag):
            if node.name == "br" or node.name in BLOCK and parts[-1][-1:] not in ("", "\n"):
                parts.append("\n")
        elif not isinstance(node, PreformattedString) and node:
            parts.append(str(node))
    code = CONTROLS.sub("", "".join(parts).replace("\r", "")).strip("\n")
    return "~~~\n" + code + "\n~~~" if code.strip() else ""


def captioned(tag):
    return not CAPTIONS.isdisjoint(tag.get("class") or ())


def only_caption(row, text):
    """Whether a table row has nothing but a caption, as in the side card of a wiki."""
    caption = row.find(captioned)
    return caption is not None and clean("".join(strings(caption))) == text


def below_picture(tag, figures):
    """Whether a tag holds the caption of a picture. A caption of code or a table is text."""
    if tag.name != "figcaption":
        return captioned(tag)
    figure = tag.find_parent("figure")
    if id(figure) not in figures:  # A page can have thousands of captions in one figure.
        figures[id(figure)] = figure is None or not figure.find(["pre", "table"])
    return figures[id(figure)]


def useful(text, linked):
    """Tell a sentence in a plain div from a label, a button or a menu."""
    return len(text) >= 40 and len(text.split()) >= 6 and linked < len(text) / 2


class Run:
    """Inline text collected until the next block starts or ends."""

    def __init__(self):
        self.parts = []
        self.linked = 0
        self.breaks = 0

    def take(self):
        text = clean("".join(self.parts))
        linked = self.linked
        self.__init__()
        return text, linked


def passages(main):
    """Walk the tree once. Yield (text, certain), where a loose sentence is not certain."""
    run = Run()
    stack = [(main, iter(main.children))]
    inside = int(main.name in PASSAGE)
    links = pictures = 0
    figures = {}

    def flush():
        text, linked = run.take()
        if text:
            certain = inside > 0 or useful(text, linked)
            yield Caption(text) if pictures else text, certain

    while stack:
        tag, children = stack[-1]
        node = next(children, None)
        if node is None:
            stack.pop()
            if tag.name in BLOCK or not stack:
                yield from flush()
                inside -= tag.name in PASSAGE
                pictures -= below_picture(tag, figures)
            links -= tag.name == "a"
        elif not isinstance(node, Tag):
            if isinstance(node, PreformattedString):
                continue
            run.parts.append(str(node))
            if not node.isspace():
                run.breaks = 0
                run.linked += len(node) if links else 0
        elif node.name == "br":
            run.parts.append(" ")
            run.breaks += 1
            if run.breaks == 2:
                yield from flush()
        elif node.name == "pre":
            yield from flush()
            if code := fenced(node):
                yield code, True
        elif (node.name in PASSAGE or node.name == "tr") and (text := whole(node)) is not None:
            yield from flush()
            if text:
                caption = pictures or below_picture(node, figures)
                caption = caption or node.name == "tr" and only_caption(node, text)
                yield Caption(text) if caption else text, True
        else:
            if node.name in BLOCK:
                yield from flush()
                inside += node.name in PASSAGE
                pictures += below_picture(node, figures)
            links += node.name == "a"
            stack.append((node, iter(node.children)))


def blocks(main):
    """Passages in reading order. Short labels outside paragraphs stay out."""
    found = list(passages(main))
    chosen = [text for text, certain in found if certain]
    # A page without a single real passage keeps everything it has.
    return chosen or [text for text, _ in found]
