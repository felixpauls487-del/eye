import asyncio
import sys
from collections import OrderedDict

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from eye import engine, server
from eye.read import Document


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
