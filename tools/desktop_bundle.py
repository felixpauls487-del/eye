"""Distribute Qt as replaceable shared libraries, separately from eye.exe."""

import os
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path

from windows_bundle import notices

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
            "--copy-metadata",
            "eye-web-cli",
            "--collect-all",
            "eye",
            "--hidden-import",
            "tiktoken_ext.openai_public",
            "--exclude-module",
            "PySide6.QtWebEngineCore",
            "examples/desktop.py",
        ],
        check=True,
    )
    folder = Path("dist") / name
    files = {file.name for file in folder.rglob("*")}
    assert {
        "Eye-Desktop.exe",
        "_eye.dll",
        "desktop.qss",
        "Qt6Core.dll",
        "Qt6Widgets.dll",
        "qwindows.dll",
    } <= files
    notices()
    shutil.copyfile("dist/NOTICES.txt", folder / "NOTICES.txt")
    (folder / "README.txt").write_text(
        f"Eye Desktop {version} for Windows x64\n\n"
        "Extract this folder before opening Eye-Desktop.exe. Keep the _internal folder beside it.\n"
        "Drop up to five local files or web links into the window. First use of token counting "
        "downloads a vocabulary. No AI service is contacted by the desktop.\n\n"
        f"Qt / PySide6 / Shiboken {qt}. Dynamically linked libraries may be replaced "
        "with compatible versions. See NOTICES.txt for third-party licenses.\n"
        f"Qt sources: https://download.qt.io/official_releases/qt/{qt.rsplit('.', 1)[0]}/{qt}/\n"
        f"Qt for Python sources: https://code.qt.io/cgit/pyside/pyside-setup.git/?h=v{qt}\n"
        f"Eye sources: https://github.com/felixpauls487-del/eye/tree/v{version}\n",
        encoding="utf8",
    )
    check = subprocess.run([folder / "Eye-Desktop.exe", "--help"], timeout=60, check=True)
    archive = shutil.make_archive("dist/eye-desktop-windows-x64", "zip", "dist", name)
    print("Packaged", archive, version, qt)
