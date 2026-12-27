"""Package facts from PyPI, npm and crates.io. Public JSON only, no keys."""

import re
from urllib.parse import quote, unquote, urlencode

from .net import EyeError, get
from .read import Document, clean, feed, parse

SHORTCUTS = {
    "pypi:": (r"[A-Za-z0-9][\w.-]*", "https://pypi.org/project/{}/"),
    "npm:": (r"(?:@[\w.~-]+/)?[\w.~-]+", "https://www.npmjs.com/package/{}"),
    "crate:": (r"[\w-]+", "https://crates.io/crates/{}"),
}
EXAMPLES = "Use pypi:httpx, npm:zod or crate:serde"
LISTED = 40
LONG = (
    "Dependencies",
    "Peer dependencies",
    "Optional dependencies",
    "Optional extras",
    "Features",
)


def package_url(value):
    """Turn a short address into the package page, or return None for other text."""
    for prefix, (name, url) in SHORTCUTS.items():
        if value.startswith(prefix):
            value = value[len(prefix) :]
            if not re.fullmatch(name, value, re.ASCII):
                raise EyeError(EXAMPLES)
            return url.format(value)
    return None


def fetch(url, name):
    try:
        return get(url)
    except EyeError as exc:
        if str(exc).endswith("returned HTTP 404"):
            raise EyeError(f"Package not found: {name}") from exc
        raise


def listed(names):
    names = list(dict.fromkeys(names))
    more = f" and {len(names) - LISTED} more" if len(names) > LISTED else ""
    return ", ".join(names[:LISTED]) + more


def markdown(text):
    """Split a README into paragraphs and fenced code. Badges and HTML tags are dropped."""
    blocks, lines, code = [], [], None

    def paragraph():
        block = clean(re.sub(r"</?[a-zA-Z][^<>]*>|<!--.{0,300}?-->", " ", " ".join(lines)))
        if block and not re.fullmatch(r"[=\-~*_#| ]+", block):
            blocks.append(block)
        lines.clear()

    for line in text.replace("\r", "").split("\n"):
        fence = re.match(r"\s*(```|~~~)", line)
        if code is not None:
            if fence:
                if any(map(str.strip, code)):
                    blocks.append("~~~\n" + "\n".join(code).strip("\n") + "\n~~~")
                code = None
            else:
                code.append(line)
            continue
        line = re.sub(r"\[?!\[[^\]]{0,300}\]\([^)]{0,900}\)(?:\]\([^)]{0,900}\))?", "", line)
        if fence:
            paragraph()
            code = []
        elif not line.strip() or re.match(r"\s*(?:#|[-*+] |\d+\. |\|)", line):
            paragraph()
            lines.append(line.strip().lstrip("#"))
        else:
            lines.append(line.strip())
    if code:
        lines = code
    paragraph()
    return blocks


def document(name, registry, url, version, facts, links, body, pinned):
    """The title carries the version, so it survives any budget."""
    state = next((key for key in ("Yanked", "Deprecated") if facts.get(key)), "")
    title = f"{name} {version} · {registry}" + (f" · {state.lower()}" if state else "")
    rows = [f"{'Version' if pinned else 'Latest version'}: {version}"]
    # Lists can be long, so they follow the facts that always fit.
    order = sorted(facts, key=lambda key: key in LONG)
    rows += [f"{key}: {facts[key]}" for key in order if facts[key]]
    found = {}
    for label, link in links:
        link = re.sub(r"^git\+|\.git$", "", str(link or "")).replace("git://", "https://")
        if link.startswith(("https://", "http://")):
            found.setdefault(link, clean(str(label)))
    # One passage of facts outranks a stray README sentence in a small budget.
    blocks = ["\n".join(rows)]
    if found:
        blocks.append("\n".join(f"{label}: {link}" for link, label in found.items()))
    return Document(
        title, url, "package", blocks + body, [(label, link) for link, label in found.items()]
    )


def stable(version):
    """A sortable key for final releases, None for alpha, beta, rc and dev versions."""
    match = re.fullmatch(r"v?(\d+(?:\.\d+)*)(?:\.post(\d+))?", version)
    if not match:
        return None
    release = [int(part) for part in match[1].split(".")]
    while release and not release[-1]:
        release.pop()
    return release, int(match[2] or 0)


def pypi(name, version=""):
    base = f"https://pypi.org/pypi/{quote(name)}"
    if version:
        data = fetch(f"{base}/{quote(version)}/json", f"{name} {version}").json()
    else:
        # The JSON of a whole project can exceed the size limit. The release feed is small.
        page = fetch(f"https://pypi.org/rss/project/{quote(name)}/releases.xml", name)
        versions = [doc.title for doc in feed(page.text, page.url)]
        final = sorted(filter(stable, versions), key=stable, reverse=True) or versions
        for found in final[:3]:
            data = get(f"{base}/{quote(found)}/json").json()
            if not data["info"].get("yanked"):
                break
        else:
            data = get(f"{base}/json").json()
    info = data["info"]
    needs = info.get("requires_dist") or []
    license = info.get("license_expression") or (info.get("license") or "").split("\n")[0]
    if not license or len(license) > 80:
        rows = [c for c in info.get("classifiers") or [] if c.startswith("License ::")]
        license = rows[0].split(" :: ")[-1] if rows else ""
    issues = [
        next((a for a in v.get("aliases") or [] if a.startswith("CVE-")), v["id"])
        + (f" (fixed in {', '.join(v['fixed_in'])})" if v.get("fixed_in") else "")
        for v in data.get("vulnerabilities") or []
        if not v.get("withdrawn")
    ]
    facts = {
        "Yanked": info.get("yanked") and (info.get("yanked_reason") or "yes"),
        "Released": (data.get("urls") or [{}])[0].get("upload_time_iso_8601", "")[:10],
        "Known vulnerabilities": listed(issues),
        "Requires Python": info.get("requires_python"),
        "Dependencies": listed(n for n in needs if "extra ==" not in n) or "none",
        "Optional extras": listed(info.get("provides_extra") or []),
        "License": license,
        "Summary": clean(info.get("summary") or ""),
    }
    links = [("Homepage", info.get("home_page")), *(info.get("project_urls") or {}).items()]
    body = markdown(info.get("description") or "")
    url = f"https://pypi.org/project/{info['name']}/" + (f"{version}/" if version else "")
    return document(info["name"], "PyPI", url, info["version"], facts, links, body, version)


def npm_date(name, version):
    """The package document has no date, and the full one can be huge. Ask the search instead."""
    query = urlencode({"text": name, "size": 3})
    try:
        rows = get(f"https://registry.npmjs.org/-/v1/search?{query}").json()["objects"]
        for row in rows:
            item = row["package"]
            if item["name"] == name and item["version"] == version:
                return item.get("date", "")[:10]
    except (EyeError, KeyError, TypeError):
        pass
    return ""


def npm(name, version=""):
    path = quote(name, safe="@/")
    data = fetch(
        f"https://registry.npmjs.org/{path}/{quote(version or 'latest')}",
        f"{name} {version}".strip(),
    ).json()

    def pairs(key):
        rows = data.get(key)
        return listed(f"{k} {v}" for k, v in rows.items()) if isinstance(rows, dict) else ""

    license, source = data.get("license"), data.get("repository")
    engines = data.get("engines")
    facts = {
        "Deprecated": clean(str(data.get("deprecated") or "")),
        "Released": "" if version else npm_date(name, data["version"]),
        "Requires Node": engines.get("node") if isinstance(engines, dict) else "",
        "Dependencies": pairs("dependencies") or "none",
        "Peer dependencies": pairs("peerDependencies"),
        "Includes types": "yes" if data.get("types") or data.get("typings") else "",
        "License": license.get("type") if isinstance(license, dict) else license,
        "Summary": clean(data.get("description") or ""),
    }
    links = [
        ("Homepage", data.get("homepage")),
        ("Repository", source.get("url") if isinstance(source, dict) else source),
        ("Documentation for AI", data.get("llms")),
    ]
    url = f"https://www.npmjs.com/package/{name}" + (f"/v/{version}" if version else "")
    return document(name, "npm", url, data["version"], facts, links, [], version)


def crate(name, version=""):
    base = f"https://crates.io/api/v1/crates/{quote(name)}"
    data = fetch(base, name).json()
    info = data["crate"]
    wanted = version or info.get("max_stable_version") or info["max_version"]
    row = next((v for v in data["versions"] if v["num"] == wanted), None)
    if row is None:
        raise EyeError(f"Package not found: {name} {wanted}")
    base += "/" + quote(wanted)
    needs = [d for d in get(base + "/dependencies").json()["dependencies"] if d["kind"] == "normal"]
    facts = {
        "Yanked": row.get("yanked") and (row.get("yank_message") or "yes"),
        "Released": row["created_at"][:10],
        "Requires Rust": row.get("rust_version"),
        "Dependencies": listed(f"{d['crate_id']} {d['req']}" for d in needs if not d["optional"])
        or "none",
        "Optional dependencies": listed(d["crate_id"] for d in needs if d["optional"]),
        "Features": listed(row.get("features") or []),
        "License": row.get("license"),
        "Summary": clean(info.get("description") or ""),
    }
    links = [(key.title(), info.get(key)) for key in ("homepage", "documentation", "repository")]
    try:
        body = parse(get(base + "/readme")).blocks
    except EyeError:  # A crate can come without a README.
        body = []
    url = f"https://crates.io/crates/{info['name']}" + (f"/{version}" if version else "")
    return document(info["name"], "crates.io", url, wanted, facts, links, body, version)


PAGES = (
    ("pypi.org", r"/project/([^/]+)(?:/(v?\d[^/]*))?/?", pypi),
    ("npmjs.com", r"/package/((?:@[^/]+/)?[^/]+)(?:/v/(v?\d[^/]*))?/?", npm),
    # Tabs such as /versions and /1.0/dependencies belong to the same package.
    ("crates.io", r"/crates/([^/]+)(?:/(?:(\d[^/]*)(?:/[a-z_]+)?|[a-z_]+))?/?", crate),
)


def package_page(parts):
    """Read a package page through its registry, or return None for other links."""
    host = (parts.hostname or "").removeprefix("www.")
    for site, path, reader in PAGES:
        if host == site and (match := re.fullmatch(path, unquote(parts.path))):
            return reader(match[1], match[2] or "")
    return None
