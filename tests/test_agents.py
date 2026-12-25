import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from eye import agents, cli
from eye.desk import Desk
from eye.engine import View
from eye.net import EyeError
from eye.read import Document


@pytest.fixture
def profiles(tmp_path, monkeypatch):
    path = tmp_path / "agents.json"
    monkeypatch.setenv("EYE_AGENTS_FILE", str(path))
    monkeypatch.setenv("EYE_TEST_KEY", "test-secret")
    monkeypatch.setenv("EYE_AGENT", "test")
    return path


@pytest.fixture
def endpoint(profiles):
    calls = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            calls.append((self.path, self.headers, body))
            if self.path == "/redirect":
                self.send_response(307)
                self.send_header("Location", "/chat")
                self.end_headers()
                return
            response = {
                "/chat": {"choices": [{"message": {"content": "hello\nworld"}}]},
                "/messages": {"content": [{"type": "text", "text": "готово"}]},
            }.get(self.path, {"error": "test-secret"})
            self.send_response(200)
            self.end_headers()
            self.wfile.write(json.dumps(response).encode())

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        url = f"http://127.0.0.1:{server.server_port}"
        profiles.write_text(
            json.dumps(
                {
                    name: {
                        "url": url + route,
                        "model": "example",
                        "key_env": "EYE_TEST_KEY",
                        "protocol": "messages" if route == "/messages" else "chat",
                        "instructions": "Use short sentences.",
                    }
                    for name, route in [
                        ("test", "/chat"),
                        ("second", "/messages"),
                        ("bad", "/bad"),
                        ("move", "/redirect"),
                    ]
                }
            )
        )
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield calls
        finally:
            server.shutdown()
            thread.join()


def test_list_and_ask(endpoint, capsys):
    assert cli.main(["--agents", "--json"]) == 0
    listing = capsys.readouterr().out
    assert "test-secret" not in listing and not endpoint
    assert any(row["agent"] == "test" and row["configured"] for row in json.loads(listing))
    assert cli.main(["--demo", "--ask", "Когда?", "--model", "override", "--json"]) == 0
    assert json.loads(capsys.readouterr().out) == {
        "agent": "test",
        "model": "override",
        "text": "hello\nworld",
    }
    ((path, headers, body),) = endpoint
    assert path == "/chat" and headers["Authorization"] == "Bearer test-secret"
    assert body["model"] == "override"
    system, user = body["messages"]
    assert system["role"] == "system" and "Use short sentences." in system["content"]
    assert user["content"].startswith("Когда?") and "demo://maps" in user["content"]


@pytest.mark.parametrize("limited, failed", [(True, False), (True, True), (False, False)])
def test_ask_source_warnings(profiles, monkeypatch, capsys, limited, failed):
    docs = [
        Document("Long " * 100, "https://a.org", "page", ["First"]),
        Document("Short", "https://b.org", "page", ["Second"]),
    ]
    view = View(docs, warnings=["source 3: offline"] if failed else [])
    monkeypatch.setattr(cli, "gather", lambda args: view)

    def send(request):
        warnings = capsys.readouterr().err
        assert warnings.count("1 source(s) omitted") == int(limited)
        assert ("source 3: offline" in warnings) == failed
        if not limited:
            assert not warnings
        assert ("https://a.org" in request.context) != limited
        assert "https://b.org" in request.context
        return "answer"

    monkeypatch.setattr(agents, "send", send)
    args = ["topic", "--agent", "ollama", "--model", "local", "--ask", "Compare", "--json"]
    args.extend(["-b", "40"] if limited else ["--full"])
    assert cli.main(args) == 0
    assert json.loads(capsys.readouterr().out) == {
        "agent": "ollama",
        "model": "local",
        "text": "answer",
    }
    assert len(view.warnings) == int(failed)


def test_messages_protocol(endpoint):
    request = agents.Request(agents.select("second"), "next", "", (("first", "answer"),))
    assert agents.send(request) == "готово"
    ((path, headers, body),) = endpoint
    assert path == "/messages" and headers["x-api-key"] == "test-secret"
    assert "Authorization" not in headers and headers["anthropic-version"]
    assert body["system"] == request.system and body["max_tokens"] > 0
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert "first" in request.preview()


@pytest.mark.parametrize("profile", ["bad", "move"])
def test_no_redirects_or_error_echo(endpoint, capsys, profile):
    assert cli.main(["--agent", profile, "--ask", "hello", "--json"]) == 1
    out = capsys.readouterr().out
    assert "error" in json.loads(out) and "test-secret" not in out
    assert len(endpoint) == 1


@pytest.mark.parametrize(
    "extra",
    [
        {"url": "http://example.org/chat"},
        {"url": "https://key@example.org/chat"},
        {"url": "https://example.org/chat?key=value"},
        {"key_env": "OPENAI_API_KEY"},
        {"api_key": "inline"},
        {"protocol": "unsupported"},
    ],
)
def test_invalid_profiles(profiles, extra):
    profiles.write_text(
        json.dumps({"test": {"url": "https://example.org/chat", "model": "model", **extra}})
    )
    with pytest.raises(EyeError, match="agents.json"):
        agents.profiles()


def test_chat_history_by_profile_and_model(endpoint):
    desk = Desk(agents.select())
    for i in range(6):
        request = desk.prepare("/chat", str(i), None, False)
        desk.answer(request, "ok", True)
    follow = desk.prepare("/chat", "next", None, False)
    assert follow.history == (("3", "ok"), ("4", "ok"), ("5", "ok"))
    assert not desk.prepare("/ask", "separate", None, False).history
    desk.agent = agents.select(model="new")
    assert not desk.prepare("/chat", "next", None, False).history
    desk.agent = agents.select("second")
    assert not desk.prepare("/chat", "next", None, False).history
    assert not endpoint
