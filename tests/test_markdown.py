import time

import pytest

from eye import markdown, read
from eye.net import Response

PAGE = """---
title: "useThing"
---
<Intro>

`useThing` lets you [use a `thing`](/learn/things.md "Things"). See [the end](#end).

</Intro>

## Reference {/*reference*/}

> **Note:** wrap it in `<Suspense>` &amp; wait.

<Tab title="Windows">

  ```js src/App.js {1}
  const [a](b) = `<b>`;
    call();
  ```

</Tab>

| Name | Type |
| --- | :-: |
| a | [Text](https://other.example/text) |

[ref]: https://example.org/ref

```json
{"@context":"https://schema.org","headline":"useThing"}
```
"""


def test_a_page_keeps_its_title_code_and_links():
    title, blocks, links = markdown.read(PAGE, "https://example.org/reference/useThing.md")
    assert title == "useThing"
    assert blocks == [
        "`useThing` lets you use a `thing`. See the end.",
        "Reference",
        "**Note:** wrap it in `<Suspense>` & wait.",
        "Windows",
        "~~~ src/App.js\nconst [a](b) = `<b>`;\n  call();\n~~~",
        "Name | Type",
        "a | Text",
    ]
    assert links == [
        ("use a `thing`", "https://example.org/learn/things.md"),
        ("Text", "https://other.example/text"),
        ("ref", "https://example.org/ref"),
    ]


def test_a_readme_keeps_addresses_and_lists():
    assert markdown.read("* one\n* [two](x)\n  more\n\n---\n\n<b>Bold</b> text")[1] == [
        "* one",
        "* [two](x) more",
        "Bold text",
    ]
    assert markdown.read("```\nlast line")[1] == ["last line"]


def test_a_longer_fence_holds_a_shorter_one():
    blocks = markdown.read("````md\n```js\nx\n```\n````\nEnd")[1]
    assert blocks == ["~~~\n```js\nx\n```\n~~~", "End"]


@pytest.mark.parametrize(
    "url,mime,title",
    [
        ("https://example.org/guide.md", "text/plain", "Guide"),
        ("https://example.org/guide", "text/markdown", "Guide"),
        ("https://example.org/llms.txt", "text/markdown", "example.org"),
        ("guide.md", "text/plain", "stdin"),
    ],
)
def test_only_web_pages_are_read_as_markdown(url, mime, title):
    assert read.parse(Response(url, "# Guide\n\nText.", mime)).title == title


@pytest.mark.parametrize(
    "part",
    ["<!--", "<a ", "![", "![a](", "[![a](b)](", "`", "| ", "[", "[a](", "<A t ", ">", ":: "],
)
def test_hostile_text_takes_linear_time(part):
    start = time.perf_counter()
    markdown.read(part * 60000, "https://example.org/")
    assert time.perf_counter() - start < 15
