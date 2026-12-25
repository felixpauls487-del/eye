"""Compare both implementations on the same synthetic input with a warm tokenizer."""

from statistics import median
from timeit import repeat

from eye import _native, changes, compact
from eye.engine import View
from eye.read import Document


def measure(name, run):
    lib = _native._lib
    try:
        _native._lib = None
        reference = run()
        python = median(repeat(run, number=1, repeat=7))
    finally:
        _native._lib = lib
    assert run() == reference, name
    rust = median(repeat(run, number=1, repeat=7))
    print(f"{name:22} {python * 1000:8.2f} {rust * 1000:8.2f} {python / rust:6.2f}x")


def benchmark(template):
    blocks = [template.format(i=i) for i in range(5000)]
    previous = ["Test", *(s if i % 17 else s + "!" for i, s in enumerate(blocks))]
    doc = Document("Test", "https://test.example", "text", blocks)
    view = View([doc])
    line = " ".join(blocks).replace(".", "")
    measure("build_delta", lambda: changes.build_delta(doc, previous))
    measure("compare (full report)", lambda: changes.compare(view, previous, unlimited=True))
    measure("segments (one line)", lambda: list(compact.segments(line)))
    long_doc = Document(doc.title, doc.url, doc.source, [line])
    measure("render (one line)", lambda: compact.render([long_doc], "documents август", 180))


if __name__ == "__main__":
    if not _native.available():
        raise SystemExit("This benchmark needs the Rust wheel.")
    compact.tokens("warm up")
    print("Median milliseconds       Python     Rust   ratio")
    print("English")
    benchmark(
        "Section {i} includes information on laws and regulations, payment instructions "
        "and ticket processing.  Deadline for review in August."
    )
    print("Russian")
    benchmark(
        "Данные о стране №{i} и регионах. Сведения об изменениях в расписании "
        "и документы о пересмотре правил."
    )
