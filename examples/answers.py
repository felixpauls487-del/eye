"""Does a short excerpt keep the passage that answers the question? Live pages change."""

import sys
from concurrent.futures import ThreadPoolExecutor

from eye import engine
from eye.net import EyeError

BUDGETS = (None, 700, 300)
# Page, question, and a part of the passage that answers it.
CASES = [
    (
        "https://docs.python.org/3/library/subprocess.html",
        "run command with timeout",
        "TimeoutExpired",
    ),
    ("https://docs.python.org/3/library/re.html", "non-greedy quantifier", "non-greedy"),
    ("https://docs.python.org/3/library/pathlib.html", "read file as text", "read_text"),
    (
        "https://docs.python.org/3/library/argparse.html",
        "mutually exclusive options",
        "add_mutually_exclusive_group",
    ),
    ("https://docs.python.org/3/library/csv.html", "write dictionary rows", "DictWriter"),
    ("https://docs.python.org/3/library/datetime.html", "parse date from string", "strptime"),
    (
        "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference/Global_Objects/Array/reduce",
        "empty array without initial value",
        "TypeError",
    ),
    (
        "https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/CORS",
        "send cookies cross origin",
        "Access-Control-Allow-Credentials",
    ),
    ("https://www.sqlite.org/lang_upsert.html", "insert or update existing row", "DO UPDATE"),
    ("https://www.sqlite.org/pragma.html", "enable foreign key enforcement", "foreign_keys"),
    (
        "https://kubernetes.io/docs/concepts/workloads/pods/pod-lifecycle/",
        "how pods restart after failure",
        "restartPolicy",
    ),
    ("https://git-scm.com/docs/git-rebase", "combine commits interactively", "squash"),
    (
        "https://docs.docker.com/reference/dockerfile/",
        "copy files from another build stage",
        "COPY --from",
    ),
    (
        "https://www.postgresql.org/docs/current/sql-createindex.html",
        "build index without blocking writes",
        "CONCURRENTLY",
    ),
    (
        "https://en.wikipedia.org/wiki/Photosynthesis",
        "where does the released oxygen come from",
        "oxidation of water",
    ),
    ("https://ru.wikipedia.org/wiki/Чёрная_дыра", "кто предложил термин чёрная дыра", "Уилер"),
    ("https://ru.wikipedia.org/wiki/Байкал", "максимальная глубина озера", "1642"),
    (
        "https://doc.rust-lang.org/book/ch09-02-recoverable-errors-with-result.html",
        "shortcut for propagating errors",
        "? operator",
    ),
    ("https://fastapi.tiangolo.com/tutorial/cors/", "allow all origins", "allow_origins"),
    ("https://go.dev/doc/effective_go", "close file when function returns", "defer f.Close()"),
    ("https://nodejs.org/api/fs.html", "read file with promises", "readFile"),
    (
        "https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax",
        "run workflow on a schedule",
        "cron",
    ),
    (
        "https://nginx.org/en/docs/http/websocket.html",
        "proxy websocket upgrade",
        "proxy_set_header Upgrade",
    ),
    (
        "https://requests.readthedocs.io/en/latest/user/quickstart/",
        "set timeout for request",
        "timeout=",
    ),
    ("https://tailwindcss.com/docs/dark-mode", "toggle dark mode manually", "@custom-variant"),
    ("https://www.rust-lang.org/tools/install", "install on linux", "curl"),
    (
        "https://docs.python.org/3/library/functools.html",
        "cache results of a function",
        "lru_cache",
    ),
    ("https://docs.python.org/3/library/sqlite3.html", "prevent sql injection", "placeholder"),
    (
        "https://docs.python.org/3/library/asyncio-task.html",
        "run several coroutines at once",
        "gather(",
    ),
    ("https://docs.python.org/3/library/logging.html", "log exception traceback", "exc_info"),
    (
        "https://docs.python.org/3/tutorial/venv.html",
        "create virtual environment",
        "python -m venv",
    ),
    (
        "https://developer.mozilla.org/en-US/docs/Web/API/Fetch_API/Using_Fetch",
        "cancel a request",
        "AbortController",
    ),
    (
        "https://developer.mozilla.org/en-US/docs/Web/CSS/position",
        "keep element visible while scrolling",
        "sticky",
    ),
    (
        "https://react.dev/reference/react/useEffect.md",
        "avoid race conditions when fetching data",
        "ignore",
    ),
    (
        "https://react.dev/learn/you-might-not-need-an-effect.md",
        "reset state when a prop changes",
        "`key`",
    ),
    (
        "https://docs.astral.sh/uv/concepts/projects/dependencies/index.md",
        "add development dependency",
        "--dev",
    ),
    ("https://www.sqlite.org/whentouse.html", "how much traffic can a website have", "100K"),
    ("https://www.sqlite.org/wal.html", "readers and writers at the same time", "do not block"),
    ("https://git-scm.com/docs/git-stash", "save untracked files too", "--include-untracked"),
    (
        "https://kubernetes.io/docs/tasks/configure-pod-container/configure-liveness-readiness-startup-probes/",
        "wait before first probe",
        "initialDelaySeconds",
    ),
    ("https://en.wikipedia.org/wiki/Eiffel_Tower", "when was the tower completed", "1889"),
    ("https://en.wikipedia.org/wiki/Mount_Everest", "first people to reach the summit", "Tenzing"),
    ("https://en.wikipedia.org/wiki/Penicillin", "who discovered penicillin", "Fleming"),
    (
        "https://ru.wikipedia.org/wiki/Гагарин,_Юрий_Алексеевич",
        "дата первого полёта в космос",
        "12 апреля 1961",
    ),
    ("https://ru.wikipedia.org/wiki/Python", "кто создал язык", "Гвидо ван Россум"),
    ("https://ru.wikipedia.org/wiki/Луна", "расстояние от Земли до Луны", "384"),
    ("https://www.postgresql.org/docs/current/functions-json.html", "extract field as text", "->>"),
    ("https://nodejs.org/api/events.html", "listen to an event only once", "once("),
    (
        "https://expressjs.com/en/guide/error-handling.html",
        "define error handling middleware",
        "err, req, res, next",
    ),
    (
        "https://pandas.pydata.org/docs/user_guide/missing_data.html",
        "replace missing values",
        "fillna",
    ),
    (
        "https://numpy.org/doc/stable/user/basics.broadcasting.html",
        "when are shapes compatible",
        "one of them is 1",
    ),
    (
        "https://doc.rust-lang.org/book/ch04-01-what-is-ownership.html",
        "what happens when a variable goes out of scope",
        "drop",
    ),
    (
        "https://www.typescriptlang.org/docs/handbook/2/narrowing.html",
        "check the type of a primitive value",
        "typeof",
    ),
]


def measure(case):
    url, question, answer = case
    try:
        view = engine.lookup([url], focus=question)
    except EyeError as exc:
        return url, str(exc)
    if not any(answer in block for block in view.docs[0].blocks):
        return url, "the answer is not on the page"
    reports = [view.report(budget) for budget in BUDGETS]
    return url, [(answer in report.text, report.stats["after"]) for report in reports]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    kept, size, count = [0] * len(BUDGETS), [0] * len(BUDGETS), 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        for url, result in pool.map(measure, CASES):
            if isinstance(result, str):
                print(f"skipped  {url}  {result}")
                continue
            count += 1
            print("".join("+" if hit else "-" for hit, _ in result), url)
            for i, (hit, tokens) in enumerate(result):
                kept[i] += hit
                size[i] += tokens
    print("\n| Budget | Answer kept | Tokens per page |\n| --- | ---: | ---: |")
    for budget, hits, tokens in zip(BUDGETS, kept, size, strict=True):
        print(f"| {budget or 'automatic'} | {hits} of {count} | {tokens // max(1, count):,} |")
    return int(count != len(CASES))


if __name__ == "__main__":
    raise SystemExit(main())
