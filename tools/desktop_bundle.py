"""Distribute Qt as replaceable shared libraries, separately from eye.exe."""

import json
import os
import shutil
import subprocess
import sys
import time
from importlib import metadata
from pathlib import Path

from windows_bundle import notices, version_file

# Parts of the terminal reader and of installers. Antivirus programs read the whole executable
# before its first start, which takes about 0.7 seconds for each megabyte.
UNUSED = (
    "textual pygments markdown_it setuptools _distutils_hack distutils pkg_resources pydoc".split()
)
LARGEST = 7_000_000  # Bytes


def verify_window(path):
    """Wait for the packaged app's own main window, then close it normally."""
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.FindWindowW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowW.restype = wintypes.HWND
    user.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    proc = subprocess.Popen([path, "--lang", "ru"])
    try:
        until = time.monotonic() + 60
        while proc.poll() is None and time.monotonic() < until:
            hwnd = user.FindWindowW(None, "Eye Desktop")
            if hwnd:
                owner = wintypes.DWORD()
                user.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
                if owner.value == proc.pid:
                    assert user.PostMessageW(hwnd, 0x0010, 0, 0)  # WM_CLOSE
                    assert proc.wait(timeout=30) == 0
                    print("Verified packaged desktop window opened and closed")
                    return
            time.sleep(0.25)
        raise RuntimeError(f"Missing desktop window, exit code {proc.poll()}")
    finally:
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)


def verify_agents(path):
    """The program has no console, but AI clients talk to it through pipes."""
    requests = (
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    )
    reply = subprocess.run(
        [path, "--mcp"],
        input="".join(json.dumps(request) + "\n" for request in requests),
        capture_output=True,
        encoding="utf-8",
        timeout=60,
        check=True,
    )
    tools = json.loads(reply.stdout.splitlines()[1])["result"]["tools"]
    assert {tool["name"] for tool in tools} == {"eye_search", "eye_read", "eye_changes"}
    print("Verified agent tools of the packaged desktop")


if __name__ == "__main__":
    if sys.platform != "win32" or os.getenv("GITHUB_ACTIONS") != "true":
        raise SystemExit("Windows release job only")
    version = metadata.version("eye-web-cli")
    qt = metadata.version("PySide6-Essentials")
    name = "Eye-Desktop"
    subprocess.run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--onedir",
            "--windowed",
            "--name",
            name,
            "--version-file",
            version_file(name, "Eye Desktop"),
            "--copy-metadata",
            "eye-web-cli",
            "--collect-all",
            "eye",
            "--hidden-import",
            "tiktoken_ext.openai_public",
            "--exclude-module",
            "PySide6.QtWebEngineCore",
            *(option for name in UNUSED for option in ("--exclude-module", name)),
            "examples/desktop.py",
        ],
        check=True,
    )
    folder = Path("dist") / name
    # Draws OpenGL without a graphics card. The window does not use OpenGL.
    (folder / "_internal" / "PySide6" / "opengl32sw.dll").unlink()
    files = {file.name for file in folder.rglob("*")}
    assert {
        "Eye-Desktop.exe",
        "_eye.dll",
        "desktop.qss",
        "Qt6Core.dll",
        "Qt6Widgets.dll",
        "qwindows.dll",
    } <= files
    size = (folder / "Eye-Desktop.exe").stat().st_size
    assert size < LARGEST, f"Eye-Desktop.exe has grown to {size:,} bytes and will start slowly"
    notices()
    shutil.copyfile("dist/NOTICES.txt", folder / "NOTICES.txt")
    (folder / "README.txt").write_text(
        f"Eye Desktop {version} for Windows x64\n\n"
        "Extract this folder before opening Eye-Desktop.exe. Keep the _internal folder beside it.\n"
        "Drop up to five local files or web links into the window. First use of token counting "
        "downloads a vocabulary. A model receives a request only after you review and send it.\n\n"
        f"Qt / PySide6 / Shiboken {qt}. Dynamically linked libraries may be replaced "
        "with compatible versions. See NOTICES.txt for third-party licenses.\n"
        f"Qt sources: https://download.qt.io/official_releases/qt/{qt.rsplit('.', 1)[0]}/{qt}/\n"
        f"Qt for Python sources: https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v{qt}\n"
        f"Eye sources: https://github.com/felixpauls487-del/eye/tree/v{version}\n",
        encoding="utf8",
    )
    verify_window(folder / "Eye-Desktop.exe")
    verify_agents(folder / "Eye-Desktop.exe")
    archive = shutil.make_archive("dist/eye-desktop-windows-x64", "zip", "dist", name)
    print("Packaged", archive, version, qt)
