"""Text-layer PDF reading with a bounded, one-based page range."""

from io import BytesIO

from .net import LIMIT, EyeError

PAGE_LIMIT = 60


def page_range(value: str) -> tuple[int, int]:
    try:
        start, _, end = value.partition("-")
        first = int(start)
        last = int(end or start)
    except ValueError:
        raise EyeError("Use --pages 3 or --pages 2-6") from None
    if value.endswith("-") or not 1 <= first <= last or last - first >= PAGE_LIMIT:
        raise EyeError(f"Choose 1–{PAGE_LIMIT} consecutive pages, starting at page 1 or later")
    return first, last


def extract_pdf(data: bytes, pages: tuple[int, int] | None):
    from pypdf import PdfReader
    from pypdf.errors import DependencyError

    try:
        reader = PdfReader(BytesIO(data))
        # Many files only forbid printing or editing and open without a password.
        if reader.is_encrypted and not reader.decrypt(""):
            raise EyeError("This PDF needs a password")
        count = len(reader.pages)
        first, last = pages or (1, count)
        if last > count or last - first >= PAGE_LIMIT:
            raise EyeError(
                f"PDF has {count} pages. Select up to {PAGE_LIMIT} with --pages 1-{min(count, PAGE_LIMIT)}"
            )
        title = reader.metadata.title if reader.metadata else None
        blocks = []
        size = 0
        for n in range(first, last + 1):
            text = reader.pages[n - 1].extract_text()
            size += len(text.encode("utf-8"))
            if size > LIMIT:
                raise EyeError("Too much PDF text. Choose fewer pages with --pages")
            blocks.extend((n, paragraph) for paragraph in text.split("\n\n") if paragraph.strip())
    except EyeError:
        raise
    except DependencyError as exc:  # AES needs a large library
        raise EyeError("eye cannot read this kind of protected PDF. Print it to a new PDF") from exc
    except Exception as exc:  # A damaged file can break the parser anywhere, even its assertions.
        raise EyeError("Could not parse PDF. Try a PDF with a readable text layer") from exc
    if not blocks:
        raise EyeError("No PDF text found. Scanned pages need OCR first")
    return title, blocks
