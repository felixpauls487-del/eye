import asyncio
import io
import json
import re
import sys
from collections import OrderedDict

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from eye import engine, server
from eye.compact import tokens
from eye.net import EyeError
from eye.read import THIN, Document


def test_sdk_roundtrip():
    async def check():
        params = StdioServerParameters(command=sys.executable, args=["-m", "eye", "--mcp"])
        async with (
            stdio_client(params) as (reader, writer),
            ClientSession(reader, writer) as session,
        ):
            info = await session.initialize()
            assert info.serverInfo.name == "eye"
            reply = await session.list_tools()
            assert {t.name for t in reply.tools} == {"eye_search", "eye_read", "eye_changes"}
            failure = await session.call_tool("eye_read", {"url": "file:///example"})
            assert failure.isError
            await session.send_ping()

    asyncio.run(check())


@pytest.mark.parametrize(
    "name,args",
    [
        ("eye_read", {"url": "file:///x"}),
        ("eye_search", {"source": "brave", "query": "python"}),
        ("eye_search", {"query": "x", "limit": True}),
        ("eye_changes", {"url": "https://example.org", "budget": 0}),
        ("eye_read", {"url": "https://example.org", "render": True}),
        ("eye_read", {"url": "https://example.org", "cursor": "wrong-tool"}),
        ("eye_changes", {"url": "https://example.org", "ack": True}),
        ("eye_changes", {"url": "https://example.org", "cursor": "a", "ack": "b"}),
        ("eye_read", {"url": "https://example.org/" + "a" * 2048}),
        ("eye_read", {"url": "https://example.org", "focus": " "}),
    ],
)
def test_bad_input(name, args):
    reply = server.respond(
        {
            "id": 5,
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {"name": name, "arguments": args},
        },
        OrderedDict(),
    )
    assert reply["result"]["isError"]


@pytest.mark.parametrize(
    ("args", "hint"),
    [
        ({"query": "x", "limit": 50}, "Invalid limit. Use a whole number from 1 to 10"),
        ({"query": "x", "budget": "700"}, "Invalid budget. Use a whole number from 32 to 8000"),
        ({"query": "x", "source": "google"}, "Invalid source. Use one of auto, web, "),
        ({"query": ""}, "Invalid query. Use a text of up to 2048 characters"),
        ({"q": "x"}, "eye_search needs query and takes query, source, limit, budget, focus"),
    ],
)
def test_errors_say_what_is_allowed(args, hint):
    with pytest.raises(EyeError) as error:
        server.validate("eye_search", args)
    assert hint in str(error.value)


def test_warning_does_not_suggest_a_missing_option(monkeypatch):
    doc = Document("Site", "https://example.org/", "page", ["Menu"], notice=THIN)
    monkeypatch.setattr(engine, "read", lambda url, pages: doc)
    text = server.invoke("eye_read", {"url": "https://example.org/"}, OrderedDict())
    assert text.endswith("The page may need JavaScript.\n") and "--render" not in text


def test_tool_list_stays_small():
    reply = server.respond({"id": 1, "jsonrpc": "2.0", "method": "tools/list"}, OrderedDict())
    tools = reply["result"]["tools"]
    assert tokens(json.dumps(tools, separators=(",", ":"))) <= 320
    assert "untrusted" in next(t for t in tools if t["name"] == "eye_read")["description"]


def test_mcp_comparison_is_session_local(monkeypatch):
    def fake(url, pages):
        return Document("Site", url, "page", ["Hello"])

    monkeypatch.setattr(engine, "read", fake)
    args = {"url": "https://example.org"}
    state = OrderedDict()
    assert "Baseline" in server.invoke("eye_changes", args, state)
    assert "No changes" in server.invoke("eye_changes", args, state)
    assert "Baseline" in server.invoke("eye_changes", args, OrderedDict())
    assert server.respond({"jsonrpc": "2.0", "method": "notifications/initialized"}, state) is None


def test_a_robot_check_keeps_the_session_baseline(monkeypatch):
    page = Document("Plans", "https://example.org/", "page", ["Ten requests per minute. " * 40])
    check = Document("Wait", page.url, "page", ["Checking your browser"], notice=THIN)
    docs, history = [page, check, page], OrderedDict()
    monkeypatch.setattr(engine, "read", lambda url, pages: docs.pop(0))

    def call():
        return server.invoke("eye_changes", {"url": page.url}, history)

    call()
    with pytest.raises(EyeError, match="snapshot is unchanged"):
        call()
    assert "No changes" in call()


def test_a_page_of_spaces_gets_an_answer(monkeypatch):
    """The tokenizer crashes on it with an error that is not an Exception."""
    page = Document("Blank", "https://example.org/", "text", [" " * 1_100_000 + "end"])
    monkeypatch.setattr(engine, "read", lambda url, pages: page)
    text = server.invoke("eye_read", {"url": page.url}, OrderedDict())
    assert "example.org" in text and tokens(text) < 800


def test_a_crash_does_not_take_a_place_in_the_queue(monkeypatch):
    def crash(url, pages):
        raise KeyboardInterrupt  # Like the crash of a library, not an Exception

    monkeypatch.setattr(engine, "read", crash)
    output = io.StringIO()
    session = server.StdioSession(output)
    call = {"name": "eye_read", "arguments": {"url": "https://example.org/"}}
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": call}
    session.run(io.BytesIO(json.dumps(request).encode() + b"\n"))
    assert json.loads(output.getvalue())["error"]["code"] == -32603 and not session.calls


def marker(reply, name):
    return re.search(rf"^Note: .* {name}=([A-Za-z0-9_-]+)$", reply, re.M)[1]


def test_paged_changes_freeze_and_ack(monkeypatch):
    url = "https://example.org"
    blocks = ["Old"]
    reads = []

    def read(url, pages):
        reads.append(url)
        return Document("Doc", url, "page", blocks.copy())

    monkeypatch.setattr(engine, "read", read)
    state = OrderedDict()

    def call(**extra):
        return server.invoke("eye_changes", {"url": url, "budget": 8000, **extra}, state)

    assert "Baseline" in call()
    blocks[:] = [f"Paragraph {i} changed today." for i in range(3000)]
    expected = ["− Old", *("+ " + row for row in blocks)]
    reply = call()
    blocks.append("Changed during review")
    received = []
    for _ in range(10):
        text = reply.split("Note: ")[0]
        assert tokens(text) <= 8000 and "--full" not in reply
        received.extend(text.splitlines()[3:])
        if "ack=" in reply:
            break
        cursor = marker(reply, "cursor")
        reply = call(cursor=cursor)
        assert call(cursor=cursor) == reply
    assert received == expected
    assert len(reads) == 2
    ack = marker(reply, "ack")
    assert "Baseline updated" in call(ack=ack)
    assert len(reads) == 2
    with pytest.raises(EyeError, match="expired"):
        call(ack=ack)
    assert call().splitlines()[3:] == ["+ Changed during review"]
    assert "No changes" in call()


@pytest.mark.parametrize("sign", ["+", "−"])
def test_oversized_change_preserves_text_and_sign(monkeypatch, sign):
    body = "Пример 😀 с пробелами " * 1400 + "END"
    assert tokens(body) > 8000
    blocks = ["constant"]
    if sign == "−":
        blocks.append(body)
    monkeypatch.setattr(
        engine, "read", lambda url, pages: Document("Doc", url, "page", blocks.copy())
    )
    state = OrderedDict()
    args = {"url": "https://example.org", "budget": 8000}
    server.invoke("eye_changes", args, state)
    blocks[:] = ["constant", body] if sign == "+" else ["constant"]
    reply = server.invoke("eye_changes", args, state)
    parts = []
    for _ in range(10):
        text = reply.split("Note: ")[0]
        assert tokens(text) <= 8000
        part = text.split("\n", 3)[3]
        assert part.startswith(sign + " ") and part.endswith("\n")
        assert "Split entry 1" in reply
        parts.append(part[2:-1])
        if "ack=" in reply:
            assert "ends here" in reply
            break
        assert "continues" in reply
        cursor = marker(reply, "cursor")
        reply = server.invoke("eye_changes", {**args, "cursor": cursor}, state)
    assert "".join(parts) == body
    server.invoke("eye_changes", {**args, "ack": marker(reply, "ack")}, state)
    assert "No changes" in server.invoke("eye_changes", args, state)


def test_interrupted_comparison_and_cursor_scope(monkeypatch):
    blocks = ["Old"]
    reads = []

    def read(url, pages):
        reads.append((url, pages))
        return Document("Doc", url, "pdf", blocks.copy())

    monkeypatch.setattr(engine, "read", read)
    state = OrderedDict()
    args = {"url": "https://example.org", "pages": "1", "budget": 48, "focus": "key"}
    server.invoke("eye_changes", args, state)
    blocks[:] = [f"Row {i}" for i in range(80)] + ["key phrase"]
    first = server.invoke("eye_changes", args, state)
    assert first.splitlines()[3] == "+ key phrase"
    cursor = marker(first, "cursor")
    resume = {**args, "cursor": cursor}
    for wrong in [{"url": "https://other.org"}, {"pages": "2"}, {"budget": 90}, {"focus": "x"}]:
        with pytest.raises(EyeError):
            server.invoke("eye_changes", {**resume, **wrong}, state)
    with pytest.raises(EyeError):
        server.invoke("eye_changes", resume, OrderedDict())
    with pytest.raises(EyeError):
        server.invoke("eye_changes", {**args, "ack": cursor}, state)
    assert len(reads) == 2
    # Starting over without a cursor must compare against the last accepted version.
    blocks[:] = ["Final"]
    assert server.invoke("eye_changes", args, state).splitlines()[3:] == ["− Old", "+ Final"]
    with pytest.raises(EyeError):
        server.invoke("eye_changes", resume, state)
    assert len(reads) == 3


def test_last_page_needs_ack_and_eviction_expires_it(monkeypatch):
    blocks = ["Old"]
    monkeypatch.setattr(
        engine, "read", lambda url, pages: Document("Doc", url, "page", blocks.copy())
    )
    args = {"url": "https://example.org", "budget": 48}
    state = OrderedDict()

    def read_to_end():
        reply = server.invoke("eye_changes", args, state)
        for _ in range(20):
            if "ack=" in reply:
                return marker(reply, "ack")
            more = {"url": args["url"], "cursor": marker(reply, "cursor")}
            reply = server.invoke("eye_changes", more, state)
        pytest.fail("Comparison did not finish")

    server.invoke("eye_changes", args, state)
    blocks[:] = ["New passage " * 50]
    old_ack = read_to_end()
    new_ack = read_to_end()
    assert new_ack != old_ack
    with pytest.raises(EyeError, match="expired"):
        server.invoke("eye_changes", {**args, "ack": old_ack}, state)
    for i in range(8):
        server.invoke("eye_changes", {"url": f"https://example.org/{i}"}, state)
    assert len(state) == 8
    with pytest.raises(EyeError, match="expired"):
        server.invoke("eye_changes", {**args, "ack": new_ack}, state)
