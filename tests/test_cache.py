import os
import time
from collections import OrderedDict
from types import SimpleNamespace

import pytest

from eye import cache, cli, engine, net, server
from eye.net import EyeError, Response
from eye.read import Document

URL = "https://example.org/page"


@pytest.fixture(autouse=True)
def folder(monkeypatch, tmp_path):
    monkeypatch.setenv("EYE_STATE_DIR", str(tmp_path))
    monkeypatch.delenv("EYE_CACHE", raising=False)
    monkeypatch.setattr(cache, "active", False)
    return tmp_path / "pages"


@pytest.fixture
def site(monkeypatch):
    """Count the real requests."""
    asked = []

    def fetch(url, **options):
        asked.append(url)
        if url.endswith(".pdf"):
            return Response(url, b"%PDF-1", "application/pdf")
        return Response(url + "/", f"answer {len(asked)}", "text/html")

    monkeypatch.setattr(net, "fetch", fetch)
    return asked


def test_a_repeated_read_uses_the_copy(site, folder):
    assert [net.get(URL).text for _ in range(2)] == ["answer 1", "answer 2"]
    assert not folder.exists(), "copies are off until a program turns them on"
    cache.turn(True)
    first, second = net.get(URL), net.get(URL)
    assert first == second == Response(URL + "/", "answer 3", "text/html") and len(site) == 3
    assert net.get(URL + "?other").text == "answer 4"


def test_a_copy_expires(site, folder):
    cache.turn(True)
    net.get(URL)
    old = time.time() - cache.KEEP - 1
    os.utime(cache.place(URL), (old, old))
    assert net.get(URL).text == "answer 2"
    net.get(URL + "?new")
    assert len(list(folder.iterdir())) == 2


def test_a_copy_may_look_newer_than_the_clock(site, monkeypatch):
    """Windows counts time in steps of 16 ms, so rounding can put a new file into the future."""
    cache.turn(True)
    net.get(URL)
    cache.mark("busy")
    written = cache.place(URL).stat().st_mtime

    def clock(now):
        monkeypatch.setattr(cache, "time", SimpleNamespace(time=lambda: now))

    clock(written - 0.02)
    assert net.get(URL).text == "answer 1" and cache.marked("busy", 60)
    clock(written - 3600)  # Someone set the clock back: the age is unknown.
    assert not cache.marked("busy", 60) and net.get(URL).text == "answer 2"


def test_a_pdf_stays_a_pdf(site):
    cache.turn(True)
    url = "https://example.org/a.pdf"
    assert net.get(url, allow_pdf=True).text == net.get(url, allow_pdf=True).text == b"%PDF-1"
    assert len(site) == 1
    net.get(url)  # A reader that cannot use a PDF asks the site and gets its usual error.
    assert len(site) == 2


def test_keys_scripts_and_errors_leave_no_copy(site, folder, monkeypatch):
    cache.turn(True)
    net.get(URL, api_key="secret")
    net.get(URL, script=True)

    def fail(url, **options):
        raise EyeError("example.org returned HTTP 503")

    monkeypatch.setattr(net, "fetch", fail)
    with pytest.raises(EyeError, match="503"):
        net.get(URL)
    assert not folder.exists() or not list(folder.iterdir())


@pytest.mark.parametrize("text", ["", "{", "[]", '{"url": 1}', '{"url": "u", "mime": "m"}'])
def test_a_damaged_copy_is_replaced(site, text):
    cache.turn(True)
    net.get(URL)
    cache.place(URL).write_text(text, encoding="utf-8")
    assert net.get(URL).text == "answer 2" and net.get(URL).text == "answer 2"


def test_old_copies_make_room(site, monkeypatch):
    cache.turn(True)
    monkeypatch.setattr(cache, "ROOM", 300)
    for number in range(9):
        net.get(f"{URL}?{number}")
        stamp = time.time() - 100 + number
        os.utime(cache.place(f"{URL}?{number}"), (stamp, stamp))
    assert 0 < cache.size() <= 450
    cache.clear()
    assert cache.size() == 0


def test_a_folder_that_cannot_be_written_does_not_matter(site, tmp_path):
    cache.turn(True)
    (tmp_path / "pages").write_text("a file")
    assert net.get(URL).text == "answer 1" and net.get(URL).text == "answer 2"
    assert cache.size() == 0


def test_an_address_is_checked_before_the_copy(site):
    cache.turn(True)
    with pytest.raises(EyeError):
        net.get("file:///etc/passwd")
    assert not site


@pytest.mark.parametrize(
    "options,uses",
    [([], True), (["--fresh"], False), (["--changes"], False)],
)
def test_the_command_line_chooses(monkeypatch, capsys, options, uses):
    seen = []

    def read(url, pages=None):
        seen.append(cache.active)
        return Document("T", url, "page", ["Text"])

    monkeypatch.setattr(engine, "read", read)
    assert cli.main([URL, *options]) == 0
    assert seen == [uses]
    monkeypatch.setenv("EYE_CACHE", "0")
    cli.main([URL, *options])
    assert seen[1] is False


def test_agents_get_copies_but_compare_live_pages(monkeypatch):
    seen = []

    def read(url, pages=None):
        seen.append(cache.active)
        return Document("T", url, "page", ["Text"])

    monkeypatch.setattr(engine, "read", read)
    for name in ("eye_read", "eye_changes", "eye_read"):
        server.invoke(name, {"url": URL}, OrderedDict())
    assert seen == [True, False, True]
