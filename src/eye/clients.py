"""Connect eye to an AI client with one command, or print the settings for a manual change."""

import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

from . import __version__
from .net import EyeError

NAME = "eye"
CLIENTS = ("claude-code", "cursor", "vscode")


def home():
    """Where the per-user settings live. Tests replace this."""
    return Path.home()


def execute(argv):
    """Run a program and collect its output. It cannot ask the user anything."""
    return subprocess.run(
        argv,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        # The desktop has no console, and Windows would open one for each program.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def installed_version(program):
    """The version an `eye` program reports, or an empty string when it is something else."""
    try:
        parts = execute([program, "--version"]).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return ""
    return parts[1] if len(parts) > 1 and parts[0] == "eye" else ""


def command():
    """How a client can start this version of eye later, from any folder."""
    if getattr(sys, "frozen", False):
        return [sys.executable]  # eye.exe and Eye-Desktop.exe carry their own Python.
    scripts = sysconfig.get_path("scripts")
    found = shutil.which("eye")
    if found and installed_version(found) == __version__:
        # A client does not see an activated environment, so a program from there needs its path.
        inside = os.path.realpath(os.path.dirname(found)) == os.path.realpath(scripts)
        return [found] if inside else ["eye"]
    user = sysconfig.get_path("scripts", sysconfig.get_preferred_scheme("user"))
    own = shutil.which("eye", path=os.pathsep.join((scripts, user)))
    if own and installed_version(own) == __version__:
        return [own]
    return [sys.executable, "-m", "eye"]


def server(vscode=False):
    """The server entry shared by all clients: `<command> --mcp`, over stdio."""
    argv = command()
    entry = {"command": argv[0], "args": [*argv[1:], "--mcp"]}
    return {"type": "stdio", **entry} if vscode else entry


def merge(path, key, entry):
    """Add the entry under `key` and keep everything else. Refuse files that are not plain JSON."""
    exists = path.exists()
    try:
        # Notepad and PowerShell can start a UTF-8 file with a byte order mark.
        data = json.loads((path.read_text(encoding="utf-8-sig") if exists else "") or "{}")
    except ValueError as exc:
        raise EyeError(
            f"{path} is not plain JSON, for example because of comments, so eye did not change it. "
            "Repeat the command with --print and add the entry by hand"
        ) from exc
    if not isinstance(data, dict) or not isinstance(data.get(key, {}), dict):
        raise EyeError(f"{path} has an unexpected shape, so eye did not change it")
    servers = data.setdefault(key, {})
    if servers.get(NAME) == entry:
        return  # Keep the backup from the first run.
    servers[NAME] = entry
    if exists:
        shutil.copy2(path, path.with_name(path.name + ".bak"))
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")


def stored(client):
    """The entry for eye that a client has now, or None. VS Code has no common place."""
    claude = Path(os.getenv("CLAUDE_CONFIG_DIR") or home()) / ".claude.json"
    path = {"claude-code": claude, "cursor": home() / ".cursor" / "mcp.json"}.get(client)
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))["mcpServers"][NAME]
    except (AttributeError, OSError, ValueError, KeyError, TypeError):
        return None


def claude_code(dry_run, folder):
    add = ["mcp", "add", "--transport", "stdio", "--scope", "user", NAME, "--", *command(), "--mcp"]
    # Quote a path with spaces the way this system's terminal expects.
    join = subprocess.list2cmdline if os.name == "nt" else shlex.join
    line = join(["claude", *add])
    if dry_run:
        return line
    # On Windows a program such as claude.cmd starts only by its full name.
    program = shutil.which("claude")
    if not program:
        raise EyeError(f"Claude Code is not on PATH. Install it, then run: {line}")
    # Claude Code refuses a second server with the same name, so remove an earlier one first.
    earlier = stored("claude-code")
    execute([program, "mcp", "remove", "--scope", "user", NAME])
    done = None
    try:
        done = execute([program, *add])
    finally:
        entry = json.dumps(earlier)
        # On Windows claude.cmd would read these characters as commands of the shell.
        plain = os.name != "nt" or not re.search(r"[&|<>^%!]", entry)
        if earlier and plain and (done is None or done.returncode):
            execute([program, "mcp", "add-json", "--scope", "user", NAME, entry])
    if done.returncode:
        raise EyeError(f"Claude Code did not add eye: {done.stderr.strip() or done.stdout.strip()}")
    return "Connected eye to Claude Code for all your projects. Start a new session to use it."


def cursor(dry_run, folder):
    entry = server()
    if dry_run:
        return json.dumps({"mcpServers": {NAME: entry}}, indent=2, ensure_ascii=False)
    path = home() / ".cursor" / "mcp.json"
    merge(path, "mcpServers", entry)
    return f"Connected eye to Cursor: {path}\nRestart Cursor to use it."


def vscode(dry_run, folder):
    entry = server(vscode=True)
    if dry_run:
        return json.dumps({"servers": {NAME: entry}}, indent=2, ensure_ascii=False)
    path = Path(folder or Path.cwd()) / ".vscode" / "mcp.json"
    merge(path, "servers", entry)
    return (
        f"Connected eye to VS Code for this folder: {path}\n"
        "Open the folder in VS Code and start eye from the list of MCP servers."
    )


def linked(client):
    """Whether a client already starts an eye that still exists."""
    try:
        return bool(shutil.which(stored(client)["command"]))
    except (AttributeError, OSError, KeyError, TypeError):
        return False


def setup(client, dry_run=False, folder=None):
    """Connect eye to one client. With dry_run, only return what would be written or run.

    VS Code keeps its servers per project, in `folder` or the current one.
    """
    actions = {"claude-code": claude_code, "cursor": cursor, "vscode": vscode}
    if client not in actions:
        raise EyeError(f"Choose one of: {', '.join(CLIENTS)}")
    try:
        return actions[client](dry_run, folder)
    except (OSError, subprocess.SubprocessError) as exc:
        raise EyeError(f"Could not connect eye ({type(exc).__name__}): {exc}") from exc
