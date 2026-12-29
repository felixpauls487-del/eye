"""Old pages and files name their encoding in many ways, or not at all."""

import io

import pytest

from eye import net
from eye.net import EyeError, Response, decode
from eye.read import parse, read_file, read_input

RUSSIAN = "Привет, мир. Это обычная проверка старой страницы, ещё раз."


@pytest.mark.parametrize(
    ("codec", "charset"),
    [
        ("cp1251", "windows-1251"),
        ("cp1251", '"Windows-1251"; boundary=x'),
        ("koi8-r", "koi8-r"),
        ("koi8-r", "KOI8-R"),
        ("cp866", "ibm866"),
        ("utf-8", "windows-1251"),  # The server is wrong, the bytes are not.
        ("utf-16-le", "utf-16"),
        ("utf-16", ""),
        ("utf-8-sig", ""),
    ],
)
def test_encoding_from_the_server(codec, charset):
    assert decode(RUSSIAN.encode(codec), charset) == RUSSIAN


def test_the_name_of_the_header_field_can_be_in_capitals(monkeypatch):
    text = "Το όριο είναι τριάντα δευτερόλεπτα"

    class Pool:
        """Answers like urllib3, without a network."""

        status, headers = 200, {"Content-Type": "text/html; Charset=Windows-1253"}

        def __init__(self, *args):
            self.parts = [text.encode("cp1253"), b""]

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def urlopen(self, *args, **options):
            return self

        def read(self, size):
            return self.parts.pop(0)

        read1 = read

    monkeypatch.setattr(net, "public_ip", lambda host, port: "192.0.2.1")
    monkeypatch.setattr(net.urllib3, "HTTPConnectionPool", Pool)
    assert net.fetch("http://example.org/").text == text


@pytest.mark.parametrize("codec", ["cp1251", "koi8-r", "cp866"])
def test_russian_without_a_declared_encoding(codec, tmp_path):
    assert decode(RUSSIAN.encode(codec)) == RUSSIAN
    path = tmp_path / "note.txt"
    path.write_bytes(RUSSIAN.encode(codec))
    assert read_file(path).blocks == [RUSSIAN]


@pytest.mark.parametrize(
    ("head", "codec"),
    [
        ('<meta charset="windows-1251">', "cp1251"),
        ("<meta http-equiv=Content-Type content='text/html; charset=koi8-r'>", "koi8-r"),
        ('<?xml version="1.0" encoding="windows-1251"?>', "cp1251"),
    ],
)
def test_encoding_from_the_page(head, codec):
    text = head + "<p>МИР</p>"  # Capitals alone would mislead the guess.
    assert decode(text.encode(codec), "") == text


@pytest.mark.parametrize(
    ("text", "codec", "charset"),
    [
        ("Café déjà vu, naïve “quotes”", "cp1252", ""),
        ("Café déjà vu, “quotes”", "cp1252", "iso-8859-1"),
        ("日本語のページ", "shift_jis", "Shift_JIS"),
        ("简体中文网页", "gbk", "gb2312"),
        ("한국어 문서", "euc-kr", "euc-kr"),
        ("Zażółć gęślą jaźń", "iso8859-2", "iso-8859-2"),
    ],
)
def test_other_languages(text, codec, charset):
    assert decode(text.encode(codec), charset) == text


def test_one_broken_byte_keeps_the_rest():
    data = RUSSIAN.encode() + b"\xff" + RUSSIAN.encode()
    assert decode(data) == RUSSIAN + "\ufffd" + RUSSIAN


@pytest.mark.parametrize("charset", ["rot13", "zlib", "unknown-8", "utf-7", "idna"])
def test_unknown_names_are_not_trusted(charset):
    assert decode(RUSSIAN.encode("cp1251"), charset) == RUSSIAN


def test_utf16_file_is_text_but_binary_is_not():
    doc = read_input(io.BytesIO(RUSSIAN.encode("utf-16")), "note.txt")
    assert doc.blocks == [RUSSIAN]
    with pytest.raises(EyeError, match="Expected UTF-8 text"):
        read_input(io.BytesIO(b"MZ\x00\x01\x00"), "tool.exe")


def test_plain_xml_and_sitemaps():
    text = (
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url>'
        "<loc>https://example.org/a</loc><lastmod>2026-01-02</lastmod></url></urlset>"
    )
    doc = parse(Response("https://example.org/sitemap.xml", text, "application/xml"))
    assert doc.blocks == ["loc: https://example.org/a", "lastmod: 2026-01-02"]
    text = '<config><server name="a" port="80"/><note>Keep it</note></config>'
    doc = parse(Response("https://example.org/c.xml", text, "text/xml"))
    assert doc.blocks == ["server: name=a port=80", "note: Keep it"]


def test_xml_without_text_is_reported():
    with pytest.raises(EyeError, match="No readable text"):
        parse(Response("https://example.org/a.xml", "<a><b/></a>", "text/xml"))
