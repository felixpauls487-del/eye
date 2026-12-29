import json
import os
import shlex
import subprocess
from types import SimpleNamespace

import pytest

from eye import __version__, cli, clients
from eye.net import EyeError


@pytest.fixture
def fake(monkeypatch, tmp_path):
    """Keep the user's real settings out of the tests, and pretend `eye` is this version."""
    monkeypatch.setattr(clients, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(clients, "command", lambda: ["eye"])
    monkeypatch.setattr(clients, "execute", lambda argv: pytest.fail(f"Started {argv}"))
    monkeypatch.chdir(tmp_path)
    return tmp_path


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_cursor_keeps_other_servers_and_saves_a_backup(fake):
    original = {"mcpServers": {"other": {"command": "x", "args": []}}, "note": "привет"}
    path = write(fake / "home" / ".cursor" / "mcp.json", json.dumps(original))
    backup = path.with_name("mcp.json.bak")

    message = clients.setup("cursor")

    assert str(path) in message
    eye = {"command": "eye", "args": ["--mcp"]}
    assert read(path) == {
        "mcpServers": {**original["mcpServers"], "eye": eye},
        "note": "привет",
    }
    assert read(backup) == original
    clients.setup("cursor")
    assert read(backup) == original, "a second run replaced the backup"


def test_cursor_creates_a_new_file(fake):
    clients.setup("cursor")
    path = fake / "home" / ".cursor" / "mcp.json"
    assert read(path) == {"mcpServers": {"eye": {"command": "eye", "args": ["--mcp"]}}}
    assert not path.with_name("mcp.json.bak").exists()


def test_an_earlier_eye_entry_is_replaced(fake):
    old = {"mcpServers": {"eye": {"command": "old"}}}
    path = write(fake / "home" / ".cursor" / "mcp.json", json.dumps(old))
    clients.setup("cursor")
    assert read(path)["mcpServers"]["eye"] == {"command": "eye", "args": ["--mcp"]}


def test_vscode_writes_the_file_of_the_current_folder(fake):
    clients.setup("vscode")
    assert read(fake / ".vscode" / "mcp.json") == {
        "servers": {"eye": {"type": "stdio", "command": "eye", "args": ["--mcp"]}}
    }


def test_vscode_can_use_another_folder(fake):
    clients.setup("vscode", folder=str(fake / "my project"))
    assert (fake / "my project" / ".vscode" / "mcp.json").exists()
    assert not (fake / ".vscode").exists()


@pytest.mark.parametrize("text", ["", "\ufeff{}", '\ufeff{"servers": {}}'])
def test_empty_files_and_byte_order_marks_are_fine(fake, text):
    path = write(fake / ".vscode" / "mcp.json", text)
    clients.setup("vscode")
    assert read(path)["servers"]["eye"]["command"] == "eye"


@pytest.mark.parametrize(
    "text,reason",
    [
        ('{\n  // my own servers\n  "servers": {}\n}\n', "not plain JSON"),
        ('{"servers": ["eye"]}', "unexpected shape"),
        ('{"servers": null}', "unexpected shape"),
        ("[]", "unexpected shape"),
    ],
)
def test_a_file_eye_does_not_understand_is_left_alone(fake, text, reason):
    path = write(fake / ".vscode" / "mcp.json", text)
    with pytest.raises(EyeError, match=reason):
        clients.setup("vscode")
    assert path.read_text(encoding="utf-8") == text
    assert not path.with_name("mcp.json.bak").exists()


def test_a_folder_that_cannot_be_written_is_reported(fake):
    write(fake / ".vscode", "a file where the folder should be")
    with pytest.raises(EyeError, match="Could not connect eye"):
        clients.setup("vscode")


@pytest.mark.parametrize("client", clients.CLIENTS)
def test_print_changes_and_starts_nothing(fake, client):
    text = clients.setup(client, dry_run=True)
    assert "--mcp" in text
    assert not list(fake.iterdir())


def test_print_quotes_a_path_with_spaces(fake, monkeypatch):
    monkeypatch.setattr(clients, "command", lambda: ["/opt/my tools/eye"])
    line = clients.setup("claude-code", dry_run=True)
    assert shlex.split(line)[-3:] == ["--", "/opt/my tools/eye", "--mcp"]


def answer(code=0, out="", err=""):
    return SimpleNamespace(returncode=code, stdout=out, stderr=err)


def test_claude_code_replaces_an_earlier_entry(fake, monkeypatch):
    calls = []
    monkeypatch.setattr(clients.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(clients, "execute", lambda argv: calls.append(argv) or answer())
    assert "Connected eye to Claude Code" in clients.setup("claude-code")
    remove, add = (" ".join(argv) for argv in calls)
    assert remove == "/bin/claude mcp remove --scope user eye"
    assert add == "/bin/claude mcp add --transport stdio --scope user eye -- eye --mcp"


def test_claude_code_problems_are_explained(fake, monkeypatch):
    monkeypatch.setattr(clients.shutil, "which", lambda name: None)
    with pytest.raises(EyeError, match="not on PATH.*claude mcp add"):
        clients.setup("claude-code")

    monkeypatch.setattr(clients.shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(clients, "execute", lambda argv: answer(1, err="scope is invalid"))
    with pytest.raises(EyeError, match="scope is invalid"):
        clients.setup("claude-code")

    def hang(argv):
        raise subprocess.TimeoutExpired(argv, 60)

    monkeypatch.setattr(clients, "execute", hang)
    with pytest.raises(EyeError, match="Could not connect eye"):
        clients.setup("claude-code")


@pytest.mark.parametrize("problem", ["refuses", "hangs"])
def test_claude_code_keeps_the_earlier_entry_when_adding_fails(fake, monkeypatch, problem):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(fake))
    monkeypatch.setattr(clients.shutil, "which", lambda name: f"/bin/{name}")
    settings = fake / ".claude.json"
    before = {"mcpServers": {"eye": {"command": "old eye"}, "other": {"command": "x"}}}
    write(settings, json.dumps(before))

    def claude(argv):
        data = read(settings)
        if "remove" in argv:
            data["mcpServers"].pop("eye")
        elif "add-json" in argv:
            data["mcpServers"]["eye"] = json.loads(argv[-1])
        elif problem == "hangs":
            raise subprocess.TimeoutExpired(argv, 60)
        else:
            return answer(1, err="scope is invalid")
        write(settings, json.dumps(data))
        return answer()

    monkeypatch.setattr(clients, "execute", claude)
    with pytest.raises(EyeError, match="scope is invalid|Could not connect eye"):
        clients.setup("claude-code")
    assert read(settings) == before


@pytest.fixture
def programs(monkeypatch, tmp_path):
    """Put `eye` programs of chosen versions on PATH and next to this Python."""
    path, scripts = tmp_path / "bin", tmp_path / "scripts"
    versions = {}

    def which(name, path=None):
        folders = [str(tmp_path / "bin")] if path is None else path.split(os.pathsep)
        return next(
            (os.path.join(f, name) for f in folders if os.path.join(f, name) in versions), None
        )

    monkeypatch.setattr(clients.shutil, "which", which)
    monkeypatch.setattr(clients.sysconfig, "get_path", lambda name, scheme=None: str(scripts))
    monkeypatch.setattr(clients, "installed_version", versions.get)
    monkeypatch.setattr(clients.sys, "executable", "/python")

    def add(folder, version):
        program = os.path.join(folder, "eye")
        versions[program] = version
        return program

    return SimpleNamespace(add=add, path=path, scripts=scripts)


def test_command_is_short_when_every_client_can_find_it(programs):
    programs.add(programs.path, __version__)
    programs.add(programs.scripts, __version__)
    assert clients.command() == ["eye"]


def test_command_names_the_program_of_an_activated_environment(programs, monkeypatch):
    own = programs.add(programs.scripts, __version__)
    monkeypatch.setattr(clients.shutil, "which", lambda name, path=None: own)
    assert clients.command() == [own]


def test_command_skips_another_version_on_path(programs):
    programs.add(programs.path, "0.4.0")
    assert clients.command() == ["/python", "-m", "eye"]
    own = programs.add(programs.scripts, __version__)
    assert clients.command() == [own]


def test_windows_executable_starts_itself(programs, monkeypatch):
    programs.add(programs.path, __version__)
    monkeypatch.setattr(clients.sys, "frozen", True, raising=False)
    monkeypatch.setattr(clients.sys, "executable", r"C:\Tools\eye.exe")
    assert clients.command() == [r"C:\Tools\eye.exe"]
    assert clients.server() == {"command": r"C:\Tools\eye.exe", "args": ["--mcp"]}


@pytest.mark.parametrize(
    "out,version", [("eye 0.7.0 (Rust)\n", "0.7.0"), ("0.10.0\n", ""), ("", ""), ("eye\n", "")]
)
def test_only_this_eye_reports_a_version(monkeypatch, out, version):
    monkeypatch.setattr(clients, "execute", lambda argv: answer(out=out))
    assert clients.installed_version("eye") == version


def test_a_program_that_does_not_start_has_no_version(tmp_path):
    assert clients.installed_version(str(tmp_path / "missing")) == ""


def test_an_existing_connection_is_recognized(fake, monkeypatch):
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(fake / "claude"))
    assert not any(map(clients.linked, clients.CLIENTS))
    program = write(fake / "eye.exe", "")
    program.chmod(0o755)
    entry = json.dumps({"mcpServers": {"eye": {"command": str(program)}}})
    write(fake / "home" / ".cursor" / "mcp.json", entry)
    write(fake / "claude" / ".claude.json", entry)
    assert [clients.linked(name) for name in clients.CLIENTS] == [True, True, False]
    program.unlink()
    assert not clients.linked("cursor"), "the program was moved"
    write(fake / "home" / ".cursor" / "mcp.json", "{ // mine")
    assert not clients.linked("cursor")


def test_unknown_client_is_refused():
    with pytest.raises(EyeError, match="Choose one of"):
        clients.setup("emacs")


def test_cli_prints_the_settings(fake, capsys):
    assert cli.main(["--setup", "cursor", "--print"]) == 0
    assert json.loads(capsys.readouterr().out)["mcpServers"]["eye"]["args"] == ["--mcp"]
    assert not (fake / "home").exists()


@pytest.mark.parametrize(
    "args,reason",
    [
        (["--print"], "Use --print with --setup"),
        (["--setup", "vscode", "my-project"], "takes no address"),
    ],
)
def test_cli_refuses_a_misplaced_option(fake, capsys, args, reason):
    assert cli.main(args) == 1
    assert reason in capsys.readouterr().err
    assert not list(fake.iterdir())
