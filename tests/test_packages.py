import json
import time
from urllib.parse import urlsplit

import pytest

from eye import engine, packages
from eye.compact import render
from eye.net import EyeError, Response
from eye.packages import markdown, package_page, stable

FEED = "<rss><channel>{}</channel></rss>"


def item(version):
    return f"<item><title>{version}</title><link>https://pypi.org/{version}/</link></item>"


def project(version, **info):
    base = {
        "name": "demo",
        "version": version,
        "summary": "A demo client.",
        "requires_python": ">=3.10",
        "requires_dist": ["anyio>=4", "idna", 'h2; extra == "http2"'],
        "provides_extra": ["http2"],
        "license": "MIT License\n\nPermission is hereby granted",
        "project_urls": {"Docs": "https://demo.example/", "Bad": "javascript:alert(1)"},
        "description": "# Demo\n\n![badge](https://x/y.svg)\n\nText.\n\n```sh\npip install demo\n```",
    }
    return {"info": base | info, "urls": [{"upload_time_iso_8601": "2026-11-26T10:00:00Z"}]}


def serve(monkeypatch, pages):
    """Answer only the listed addresses. Anything else is a missing package."""
    asked = []

    def get(url, **options):
        asked.append(url)
        if url not in pages:
            raise EyeError(f"{urlsplit(url).hostname} returned HTTP 404")
        body = pages[url]
        text = body if isinstance(body, str) else json.dumps(body)
        mime = "text/html" if text.startswith("<p") else "application/json"
        return Response(url, text, mime)

    monkeypatch.setattr(packages, "get", get)
    return asked


def page(value):
    return package_page(urlsplit(engine.expand(value)))


def test_pypi_picks_the_newest_final_release(monkeypatch):
    api = "https://pypi.org/pypi/demo"
    asked = serve(
        monkeypatch,
        {
            "https://pypi.org/rss/project/demo/releases.xml": FEED.format(
                "".join(map(item, ("1.9.3", "2.1.0rc1", "2.0.10", "2.0.11", "2.0.9")))
            ),
            f"{api}/2.0.11/json": project("2.0.11", yanked=True),
            f"{api}/2.0.10/json": project("2.0.10")
            | {
                "vulnerabilities": [
                    {"id": "PYSEC-1", "aliases": ["CVE-2026-1"], "fixed_in": ["2.0.11"]},
                    {"id": "GHSA-1", "aliases": ["CVE-2026-1"], "fixed_in": ["2.0.11"]},
                    {"id": "PYSEC-2", "withdrawn": "2026-01-01"},
                ]
            },
        },
    )
    doc = page("pypi:demo")
    assert doc.title == "demo 2.0.10 · PyPI" and doc.source == "package"
    text = "\n".join(doc.blocks)
    assert "Latest version: 2.0.10\nReleased: 2026-11-26" in text
    assert "Known vulnerabilities: CVE-2026-1 (fixed in 2.0.11)\n" in text
    assert "License: MIT License\nSummary: A demo client.\nDependencies: anyio>=4, idna\n" in text
    assert "Optional extras: http2" in text
    assert "badge" not in text and "javascript" not in text
    assert doc.blocks[-3:] == ["Demo", "Text.", "~~~\npip install demo\n~~~"]
    assert doc.links == [("Docs", "https://demo.example/")]
    # The JSON of the whole project can exceed the size limit.
    assert f"{api}/json" not in asked


def test_links_keep_their_version(monkeypatch):
    serve(
        monkeypatch,
        {
            "https://pypi.org/pypi/demo/1.0/json": project(
                "1.0", yanked=True, yanked_reason="Broken"
            ),
            "https://registry.npmjs.org/zod/3.22.0": {"name": "zod", "version": "3.22.0"},
        },
    )
    doc = page("https://pypi.org/project/demo/1.0/")
    assert doc.title == "demo 1.0 · PyPI · yanked"
    assert doc.blocks[0].startswith("Version: 1.0\nYanked: Broken\n")
    assert doc.url == "https://pypi.org/project/demo/1.0/"
    assert (
        page("https://www.npmjs.com/package/zod/v/3.22.0").blocks[0].startswith("Version: 3.22.0\n")
    )


def test_scoped_npm_package(monkeypatch):
    serve(
        monkeypatch,
        {
            "https://registry.npmjs.org/@types/node/latest": {
                "name": "@types/node",
                "version": "26.6.12",
                "deprecated": "Use another package",
                "engines": {"node": ">=18"},
                "dependencies": {"undici-types": "~8.9.0"},
                "types": "index.d.ts",
                "license": "MIT",
                "repository": {"url": "git+https://github.com/types/node.git"},
            },
            "https://registry.npmjs.org/-/v1/search?text=%40types%2Fnode&size=3": {
                "objects": [
                    {"package": {"name": "node", "version": "26.6.12", "date": "2020-01-01"}},
                    {
                        "package": {
                            "name": "@types/node",
                            "version": "26.6.12",
                            "date": "2026-12-10T06:00:00Z",
                        }
                    },
                ]
            },
        },
    )
    doc = page("npm:@types/node")
    assert doc.title == "@types/node 26.6.12 · npm · deprecated"
    assert doc.url == "https://www.npmjs.com/package/@types/node"
    assert doc.blocks[0].split("\n") == [
        "Latest version: 26.6.12",
        "Deprecated: Use another package",
        "Released: 2026-12-10",
        "Requires Node: >=18",
        "Includes types: yes",
        "License: MIT",
        "Dependencies: undici-types ~8.9.0",
    ]
    assert doc.blocks[1:] == ["Repository: https://github.com/types/node"]


def crate_pages(**version):
    api = "https://crates.io/api/v1/crates/serde"
    row = {"num": "1.0.2", "created_at": "2026-12-08T22:29:31Z", "features": {"std": []}}
    return {
        api: {
            "crate": {"name": "serde", "max_stable_version": "1.0.2", "max_version": "1.1.0-rc1"},
            "versions": [{"num": "1.1.0-rc1"}, row | version],
        },
        f"{api}/1.0.2/dependencies": {
            "dependencies": [
                {"crate_id": "serde_core", "req": "=1.0.2", "kind": "normal", "optional": False},
                {"crate_id": "serde_derive", "req": "^1", "kind": "normal", "optional": True},
                {"crate_id": "trybuild", "req": "^1", "kind": "dev", "optional": False},
            ]
        },
    }


def test_crate_without_and_with_readme(monkeypatch):
    pages = crate_pages(rust_version="1.71")
    serve(monkeypatch, pages)
    doc = page("crate:serde")
    assert doc.title == "serde 1.0.2 · crates.io"
    assert doc.blocks[0].split("\n") == [
        "Latest version: 1.0.2",
        "Released: 2026-12-08",
        "Requires Rust: 1.71",
        "Dependencies: serde_core =1.0.2",
        "Optional dependencies: serde_derive",
        "Features: std",
    ]
    pages["https://crates.io/api/v1/crates/serde/1.0.2/readme"] = "<p>Serde is a framework.</p>"
    assert page("crate:serde").blocks[-1] == "Serde is a framework."


def test_tabs_of_a_crate_show_the_crate(monkeypatch):
    serve(monkeypatch, crate_pages())
    assert page("https://crates.io/crates/serde/versions").title == "serde 1.0.2 · crates.io"
    doc = page("https://crates.io/crates/serde/1.0.2/dependencies")
    assert doc.blocks[0].startswith("Version: 1.0.2\n")


@pytest.mark.parametrize("value", ["pypi:missing", "npm:missing", "crate:missing"])
def test_missing_package(monkeypatch, value):
    serve(monkeypatch, {})
    with pytest.raises(EyeError, match="^Package not found: missing$"):
        page(value)


def test_other_failures_keep_their_reason(monkeypatch):
    def fail(url, **options):
        raise EyeError("registry.npmjs.org returned HTTP 503")

    monkeypatch.setattr(packages, "get", fail)
    with pytest.raises(EyeError, match="HTTP 503"):
        page("npm:zod")


@pytest.mark.parametrize("value", ["pypi:", "npm:a b", "npm:../x", "crate:a/b", "pypi:a/../b"])
def test_invalid_short_addresses(value):
    with pytest.raises(EyeError, match="Use pypi:httpx"):
        engine.expand(value)


@pytest.mark.parametrize(
    "url",
    [
        "https://pypi.org/",
        "https://pypi.org/help/",
        "https://www.npmjs.com/~name",
        "https://pypi.org.example.com/project/httpx/",
    ],
)
def test_other_links_are_left_alone(url):
    assert package_page(urlsplit(url)) is None


def test_version_and_dependencies_survive_a_small_budget(monkeypatch):
    many = {f"package-number-{i}": f"^{i}.0.0" for i in range(28)}
    long = "\n\n".join(f"Paragraph {i} explains the client in detail." * 4 for i in range(60))
    serve(
        monkeypatch,
        {
            "https://pypi.org/pypi/demo/2.0/json": project("2.0", description=long),
            "https://registry.npmjs.org/big/latest": {"version": "5.0.0", "dependencies": many},
        },
    )
    text = render([page("https://pypi.org/project/demo/2.0/")], budget=300).text
    assert "demo 2.0 · PyPI" in text and "Dependencies: anyio>=4, idna" in text
    text = render([page("npm:big")], "unrelated", 300).text
    assert "big 5.0.0 · npm" in text and "Dependencies: package-number-0 ^0.0.0" in text


def test_facts_outrank_the_readme_with_several_packages(monkeypatch):
    story = "It is acceptable to file an issue here, but many more eyes watch the other channels. "
    serve(
        monkeypatch,
        {"https://pypi.org/pypi/demo/2.0/json": project("2.0", description=story * 40)},
    )
    docs = [page("https://pypi.org/project/demo/2.0/") for _ in range(3)]
    text = render(docs, budget=330).text
    assert text.count("Dependencies: anyio>=4, idna") == text.count("License: MIT License") == 3


def test_versions_are_compared_as_numbers():
    assert stable("2.0.10") > stable("2.0.9") > stable("1.9.3")
    assert stable("1.0") == stable("1") and stable("1.0.post1") > stable("1.0")
    assert not any(map(stable, ("2.0rc1", "2.0a1", "2.0.dev3", "main")))


def test_unclosed_code_and_lists_in_a_readme():
    assert markdown("* one\n* two\n  more\n\n---\n\n<b>Bold</b> text") == [
        "* one",
        "* two more",
        "Bold text",
    ]
    assert markdown("```\nlast line") == ["last line"]


@pytest.mark.parametrize("part", ["<!--", "<a ", "![", "![a](", "[![a](b)](", "`", "| "])
def test_hostile_readme_takes_linear_time(part):
    start = time.perf_counter()
    markdown(part * 60000)
    assert time.perf_counter() - start < 2


def test_short_address_reaches_the_reader(monkeypatch):
    serve(monkeypatch, {"https://pypi.org/pypi/demo/2.0/json": project("2.0")})
    view = engine.lookup(["https://pypi.org/project/demo/2.0/"])
    assert view.docs[0].source == "package" and not view.warnings
    serve(monkeypatch, {"https://registry.npmjs.org/zod/latest": {"version": "4.0.0"}})
    assert engine.lookup(["npm:zod"]).docs[0].title == "zod 4.0.0 · npm"
