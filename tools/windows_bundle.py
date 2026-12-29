"""Build one Windows release asset in a clean CI environment with its extras installed."""

import json
import os
import shutil
import subprocess
import sys
from importlib import metadata
from pathlib import Path
from tempfile import TemporaryDirectory


def notices():
    python = Path(sys.base_prefix) / "LICENSE.txt"
    sections = [
        Path("LICENSE").read_text(encoding="utf-8"),
        f"Python {sys.version.split()[0]}\n" + python.read_text(encoding="utf-8"),
    ]
    for dist in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        for file in sorted(dist.files or []):
            name = file.name.lower()
            if "licenses" not in file.parts and not any(
                key in name for key in ("license", "notice", "copying")
            ):
                continue
            if file.suffix.lower() in {".py", ".pyc", ".pyd", ".dll"}:
                continue
            path = Path(file.locate())
            if path.is_file():
                title = f"{dist.metadata['Name']} {dist.version} / {file.name}"
                sections.append(title + "\n" + path.read_text(encoding="utf-8", errors="replace"))
    text = "\n\n".join(sections)
    if "COPYRIGHT-library.html" not in text:
        raise ValueError("Missing Rust notices in the installed wheel")
    Path("dist/NOTICES.txt").write_text(text, encoding="utf-8")


def version_file(name, description):
    """Describe the executable in its properties. Code signing checks the name and version."""
    version = metadata.version("eye-web-cli")
    numbers = (*map(int, version.split(".")), 0)
    strings = {
        "CompanyName": "eye contributors",
        "FileDescription": description,
        "FileVersion": version,
        "InternalName": name,
        "LegalCopyright": "MIT License",
        "OriginalFilename": name + ".exe",
        "ProductName": "eye",
        "ProductVersion": version,
    }
    pairs = ", ".join(f"StringStruct({key!r}, {value!r})" for key, value in strings.items())
    path = Path("build", name + "-version.txt").resolve()
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        f"VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), kids=["
        f"StringFileInfo([StringTable('040904B0', [{pairs}])]), "
        "VarFileInfo([VarStruct('Translation', [1033, 1200])])])\n",
        encoding="utf-8",
    )
    return str(path)


def verify(exe, full):
    version = metadata.version("eye-web-cli")
    with TemporaryDirectory() as temp:
        env = dict(os.environ, EYE_STATE_DIR=temp)

        def read(*args):
            return subprocess.check_output([exe, *args], env=env, encoding="utf-8", timeout=90)

        assert read("--version").strip() == f"eye {version} (Rust)"
        assert json.loads(read("--demo", "--json"))["text"]
        file = Path(temp) / "input.txt"
        file.write_text("Example. " * 200 + "End.", encoding="utf-8")
        assert "End." in json.loads(read("--file", file, "-f", "End", "-b", "60", "--json"))["text"]
        args = ["--file", file, "--changes", "--json", "--full"]
        assert json.loads(read(*args))["stats"]["change"] == "baseline"
        file.write_text("Updated.", encoding="utf-8")
        stats = json.loads(read(*args))["stats"]
        assert stats["added"] == stats["removed"] == 1
        if full:
            # Reject plain text after importing OCR dependencies, before requesting models.
            probe = subprocess.run(
                [exe, "--file", file, "--ocr", "eng", "--json"],
                env=env,
                capture_output=True,
                encoding="utf-8",
                timeout=90,
            )
            assert probe.returncode == 1
            assert json.loads(probe.stdout)["error"] == "Use --ocr on a PDF"
        print(f"Verified {exe} v{version}")


def pack(layout, options):
    """One file unpacks itself before every start. A folder starts at once, but comes as a ZIP."""
    subprocess.run(
        [sys.executable, "-m", "PyInstaller", layout, *options, "examples/launch.py"], check=True
    )


def build(name):
    full = name == "eye-full"
    options = [
        "--name",
        name,
        "--version-file",
        version_file(name, "eye web reader"),
        "--copy-metadata",
        "eye-web-cli",
        "--hidden-import",
        "tiktoken_ext.openai_public",
        "--collect-all",
        "eye",
        "--collect-data",
        "textual",
    ]
    if full:
        for package in ("tesserocr", "pypdfium2_raw", "playwright"):
            options.extend(["--collect-all", package])
    pack("--onefile", options)
    verify(Path("dist", name + ".exe").resolve(), full)
    if full:
        return notices()
    pack("--onedir", options)
    folder = Path("dist", name).resolve()
    verify(folder / f"{name}.exe", full)
    notices()
    shutil.copyfile("dist/NOTICES.txt", folder / "NOTICES.txt")
    shutil.make_archive(f"dist/{name}-windows-x64", "zip", "dist", name)


if __name__ == "__main__":
    if sys.platform != "win32" or sys.argv[1:] not in (["eye"], ["eye-full"]):
        raise SystemExit("Expected eye or eye-full on Windows")
    build(sys.argv[1])
