import json
from contextlib import nullcontext

import pytest
import urllib3

from eye import agents, cli
from eye.net import EyeError


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("EYE_AGENTS_FILE", str(tmp_path / "no-profiles"))
    monkeypatch.setenv("EYE_AGENT", "openai")
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(urllib3, "PoolManager", lambda: pytest.fail("unexpected request"))


@pytest.fixture
def api(monkeypatch):
    class Endpoint:
        headers = {}
        status = 200
        calls = []
        payload = {}

        def request(self, method, url, **kwargs):
            assert method == "POST"
            assert not kwargs["redirect"] and not kwargs["retries"]
            self.calls.append((url, kwargs["headers"], json.loads(kwargs["body"])))
            return nullcontext(self)

        def read(self, size):
            if isinstance(self.payload, Exception):
                raise self.payload
            return json.dumps(self.payload).encode()[:size]

    endpoint = Endpoint()
    monkeypatch.setattr(urllib3, "PoolManager", lambda: nullcontext(endpoint))
    return endpoint


def test_explicit_model_and_config_diagnostics(monkeypatch, capsys):
    monkeypatch.setenv("OPENAI_API_KEY", "only-in-environment")
    assert cli.main(["--agents", "--agent", "openai", "--json"]) == 0
    out = capsys.readouterr().out
    (profile,) = json.loads(out)
    assert profile["model"] == "" and not profile["configured"]
    assert profile["key_status"] == "environment" and "only-in-environment" not in out
    assert cli.main(["--ask", "hello", "--json"]) == 1
    assert "--model" in json.loads(capsys.readouterr().out)["error"]
    assert cli.main(["--agents", "--model", "chosen"]) == 0
    out = capsys.readouterr().out
    assert "chosen" in out and "ready" in out and "only-in-environment" not in out


@pytest.mark.parametrize("key", [" ", "a\rb", "a\nb", "a b", "秘密", "\tbad"])
def test_invalid_keys_never_reach_transport(monkeypatch, key):
    monkeypatch.setenv("OPENAI_API_KEY", key)
    profile = agents.select(model="chosen")
    assert not profile.ready
    with pytest.raises(EyeError, match="OPENAI_API_KEY"):
        agents.send(agents.Request(profile, "hello", ""))
    with pytest.raises(EyeError):
        profile.set_key(key)


def test_session_key_separation_and_response_redaction(api, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "from-env")
    profiles = agents.profiles()
    a = agents.select("openai", "chosen", profiles)
    a.set_key("private-token")
    b = agents.select("openai", "other", profiles)
    assert b.credential() == "private-token"
    assert profiles["openai-responses"].credential() == "from-env"
    req = agents.Request(b, "hello", "")
    assert "private-token" not in repr(req) + req.preview()
    api.payload = {
        "choices": [
            {
                "message": {
                    "content": [
                        {"type": "text", "text": "first\r\nline"},
                        {"type": "other", "text": "ignored"},
                        {"type": "text", "text": "private-token"},
                    ]
                }
            }
        ]
    }
    assert agents.send(req) == "first\nline\n[redacted]"
    ((_, headers, body),) = api.calls
    assert headers["Authorization"] == "Bearer private-token"
    assert "private-token" not in json.dumps(body)
    a.clear_key()
    assert b.credential() == "from-env"


def test_responses_request_history_and_output(api):
    a = agents.select("openai-responses", "test-model")
    a.set_key("session-secret")
    req = agents.Request(a, "new", "documents", (("previous", "ok"),))
    api.payload = {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": "do not display"},
            {
                "type": "message",
                "role": "assistant",
                "content": [
                    {"type": "output_text", "text": "answer"},
                    {"type": "output_text", "text": "строка"},
                ],
            },
        ],
    }
    assert agents.send(req) == "answer\nстрока"
    ((url, headers, body),) = api.calls
    assert url.endswith("/v1/responses") and headers["Authorization"] == "Bearer session-secret"
    assert body == {
        "input": req.messages(),
        "instructions": req.system,
        "model": "test-model",
        "store": False,
    }


@pytest.mark.parametrize(
    "payload",
    [
        None,
        [],
        {"choices": []},
        {"choices": [{"message": {"content": "\x1b"}}]},
        {"error": "never echo provider body"},
        {"choices": [{"message": {"content": "\ud800"}}]},
        urllib3.exceptions.ReadTimeoutError(None, "/", "never echo provider body"),
    ],
)
def test_api_failures_are_safe_and_never_replayed(api, payload):
    api.payload = payload
    with pytest.raises(EyeError) as error:
        agents.send(agents.Request(agents.select("ollama", "local"), "test", ""))
    assert "never echo" not in str(error.value) and len(api.calls) == 1


@pytest.mark.parametrize("delay,show", [("12", True), ("private-token", False)])
def test_rate_limit_advice(api, delay, show):
    api.status = 429
    api.headers = {"Retry-After": delay}
    with pytest.raises(EyeError, match="HTTP 429") as error:
        agents.send(agents.Request(agents.select("ollama", "local"), "test", ""))
    assert ("retry after 12 s" in str(error.value)) == show
    assert "private-token" not in str(error.value)
    assert len(api.calls) == 1


def test_prompt_key_requires_terminal(monkeypatch, capsys):
    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: False)
    assert cli.main(["--model", "chosen", "--ask", "hello", "--prompt-key", "--json"]) == 1
    assert "terminal" in json.loads(capsys.readouterr().out)["error"]


def test_prompt_key_for_one_call(api, monkeypatch, capsys):
    import getpass

    monkeypatch.setattr(cli.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(cli.sys.stderr, "isatty", lambda: True)
    monkeypatch.setattr(getpass, "getpass", lambda prompt: "temp-key")
    api.payload = {"choices": [{"message": {"content": "done"}}]}
    assert cli.main(["--model", "chosen", "--ask", "hello", "--prompt-key", "--json"]) == 0
    assert api.calls[0][1]["Authorization"] == "Bearer temp-key"
    assert "temp-key" not in capsys.readouterr().out
    assert agents.select(model="chosen").key_status == "missing"
