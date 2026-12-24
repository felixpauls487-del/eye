"""Opt-in readers. Neither runs in ordinary search or the MCP server."""

import hashlib
import os
import sys
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .net import LIMIT, EyeError, Response, get
from .read import Document, clean, parse

MODELS = {
    "eng": "7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2",
    "rus": "e16e5e036cce1d9ec2b00063cf8b54472625b9e14d893a169e2b0dedeb4df225",
}


def language_dir(lang):
    if os.getenv("TESSDATA_PREFIX"):
        return Path(os.environ["TESSDATA_PREFIX"])
    folder = Path(os.getenv("LOCALAPPDATA") or Path.home() / ".cache") / "eye" / "tessdata"
    for code in lang.split("+"):
        dest = folder / f"{code}.traineddata"
        if dest.is_file() and hashlib.sha256(dest.read_bytes()).hexdigest() == MODELS[code]:
            continue
        url = "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/" + dest.name
        with urlopen(url, timeout=20) as response:
            raw = response.read(8 * 1024 * 1024)
        if hashlib.sha256(raw).hexdigest() != MODELS[code]:
            raise EyeError(
                "Unrecognized OCR model. Set TESSDATA_PREFIX to your local tessdata folder"
            )
        folder.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(raw)
    return folder


def ocr_pdf(data, url, pages, lang):
    try:
        import pypdfium2 as pdfium
        import tesserocr
        from PIL import Image  # noqa: F401  (verify the optional image backend up front)
    except ImportError as exc:
        raise EyeError("OCR needs the Python package with the ocr extra. See README") from exc
    if not isinstance(data, bytes) or b"%PDF-" not in data[:1024]:
        raise EyeError("Use --ocr on a PDF")
    try:
        with pdfium.PdfDocument(data) as pdf:
            first, last = pages or (1, len(pdf))
            if last > len(pdf) or last - first >= 10:
                raise EyeError("OCR reads up to 10 pages. Choose a range with --pages")
            blocks = []
            with tesserocr.PyTessBaseAPI(path=str(language_dir(lang)), lang=lang) as api:
                for n in range(first, last + 1):
                    page = pdf[n - 1]
                    scale = min(3.0, 3200 / max(page.get_size()))
                    bitmap = page.render(scale=scale)
                    try:
                        image = bitmap.to_pil().convert("RGB")
                        api.SetImage(image)
                        text = api.GetUTF8Text()
                    finally:
                        bitmap.close()
                        page.close()
                    blocks.extend(f"[p.{n}] {clean(p)}" for p in text.split("\n\n") if clean(p))
    except (
        OSError,
        RuntimeError,
        ValueError,
        ZeroDivisionError,
        URLError,
        pdfium.PdfiumError,
    ) as exc:
        raise EyeError("OCR failed. Check the PDF, language data and TESSDATA_PREFIX") from exc
    if not blocks:
        raise EyeError("OCR found no readable text")
    return Document("Scanned PDF", url, "ocr", blocks, notice="OCR can misread words and numbers.")


def scan(target, local, pages, lang):
    if local:
        path = Path(target)
        try:
            with path.open("rb") as f:
                data = f.read(LIMIT + 1)
        except OSError as exc:
            raise EyeError("Cannot read PDF file") from exc
        if len(data) > LIMIT:
            raise EyeError("Input exceeds 4 MiB")
        return ocr_pdf(data, clean(path.name), pages, lang)
    response = get(target, allow_pdf=True)
    return ocr_pdf(response.text, response.url, pages, lang)


def render_page(url):
    from urllib.parse import urlsplit

    try:
        from playwright.sync_api import Error, sync_playwright
    except ImportError as exc:
        raise EyeError(
            "Rendering needs the Python package with the render extra. See README"
        ) from exc

    root = get(url)
    if "html" not in root.mime:
        raise EyeError("--render requires an HTML page")
    origin = urlsplit(root.url)[:2]
    remaining = 24

    def serve(route):
        nonlocal remaining
        request = route.request
        if (
            request.method != "GET"
            or request.resource_type not in {"document", "script", "xhr", "fetch", "stylesheet"}
            or urlsplit(request.url)[:2] != origin
            or remaining <= 0
        ):
            route.abort()
            return
        remaining -= 1
        try:
            item = root if request.resource_type == "document" else get(request.url, script=True)
            if urlsplit(item.url)[:2] != origin:
                route.abort()
                return
            route.fulfill(status=200, content_type=item.mime + "; charset=utf-8", body=item.text)
        except EyeError:
            route.abort()

    try:
        with sync_playwright() as pw:
            opts = {"headless": True, "chromium_sandbox": True}
            if sys.platform == "win32" and not Path(pw.chromium.executable_path).exists():
                opts["channel"] = "msedge"
            browser = pw.chromium.launch(**opts)
            try:
                context = browser.new_context(service_workers="block", accept_downloads=False)
                context.route("**/*", serve)
                context.route_web_socket("**/*", lambda ws: ws.close())
                page = context.new_page()
                page.goto(root.url, wait_until="networkidle", timeout=18000)
                html = page.content()
            finally:
                browser.close()
    except Error as exc:
        raise EyeError(
            "Rendering failed. Check Chromium installation or read the static URL"
        ) from exc
    if len(html.encode()) > LIMIT:
        raise EyeError("Rendered HTML exceeds 4 MiB")
    return parse(Response(root.url, html, "text/html"))
