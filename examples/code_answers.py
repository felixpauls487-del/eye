"""Does eye find the line of code that answers a question asked in plain words?

Each case: a public file, a question in ordinary words, the exact text of the answer.
A case counts only if the answer is still in the file, so later edits do not count as misses.
Run it where eye is installed:

  python code_answers.py              21 questions that were used while fixing eye
  python code_answers.py --control    19 questions that were kept aside
  python code_answers.py -b 700       the limit that AI programs get by default
"""

import json
import subprocess
import sys

G = "https://github.com/"
TUNING = [
    (
        "encode/httpx/blob/master/httpx/_config.py",
        "default timeout",
        "DEFAULT_TIMEOUT_CONFIG = Timeout(timeout=5.0)",
    ),
    (
        "encode/httpx/blob/master/httpx/_config.py",
        "maximum number of redirects",
        "DEFAULT_MAX_REDIRECTS = 20",
    ),
    (
        "encode/httpx/blob/master/httpx/_config.py",
        "max keepalive connections",
        "max_keepalive_connections=20",
    ),
    (
        "psf/requests/blob/main/src/requests/models.py",
        "redirect limit",
        "DEFAULT_REDIRECT_LIMIT = 30",
    ),
    (
        "psf/requests/blob/main/src/requests/adapters.py",
        "default pool size",
        "DEFAULT_POOLSIZE = 10",
    ),
    ("psf/requests/blob/main/src/requests/adapters.py", "default retries", "DEFAULT_RETRIES = 0"),
    (
        "pallets/flask/blob/main/src/flask/app.py",
        "session cookie name default",
        '"SESSION_COOKIE_NAME": "session"',
    ),
    (
        "pallets/flask/blob/main/src/flask/app.py",
        "permanent session lifetime",
        '"PERMANENT_SESSION_LIFETIME": timedelta(days=31)',
    ),
    (
        "urllib3/urllib3/blob/main/src/urllib3/util/retry.py",
        "default maximum backoff",
        "DEFAULT_BACKOFF_MAX = 120",
    ),
    (
        "python/cpython/blob/main/Lib/http/client.py",
        "maximum number of headers",
        "_MAXHEADERS = 100",
    ),
    ("python/cpython/blob/main/Lib/json/encoder.py", "item separator", "item_separator = ', '"),
    (
        "python/cpython/blob/main/Lib/functools.py",
        "lru cache default size",
        "def lru_cache(maxsize=128",
    ),
    ("python/cpython/blob/main/Lib/smtplib.py", "smtp ssl port", "SMTP_SSL_PORT = 465"),
    ("python/cpython/blob/main/Lib/smtplib.py", "maximum line length", "_MAXLINE = 8192"),
    (
        "django/django/blob/main/django/conf/global_settings.py",
        "data upload max memory size",
        "DATA_UPLOAD_MAX_MEMORY_SIZE = 2621440",
    ),
    (
        "django/django/blob/main/django/conf/global_settings.py",
        "session cookie age",
        "SESSION_COOKIE_AGE = 60 * 60 * 24 * 7 * 2",
    ),
    (
        "django/django/blob/main/django/conf/global_settings.py",
        "password reset timeout",
        "PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 3",
    ),
    (
        "scrapy/scrapy/blob/master/scrapy/settings/default_settings.py",
        "download timeout",
        "DOWNLOAD_TIMEOUT = 180",
    ),
    (
        "scrapy/scrapy/blob/master/scrapy/settings/default_settings.py",
        "concurrent requests per domain",
        "CONCURRENT_REQUESTS_PER_DOMAIN =",
    ),
    ("axios/axios/blob/v1.x/lib/defaults/index.js", "max content length", "maxContentLength: -1"),
    (
        "axios/axios/blob/v1.x/lib/defaults/index.js",
        "xsrf cookie name",
        "xsrfCookieName: 'XSRF-TOKEN'",
    ),
    (
        "encode/uvicorn/blob/master/uvicorn/config.py",
        "timeout keep alive",
        "timeout_keep_alive: int = 5",
    ),
    (
        "vitejs/vite/blob/main/packages/vite/src/node/constants.ts",
        "default dev server port",
        "DEFAULT_DEV_PORT = 5173",
    ),
]

# Written before any change to the ranking and never used to choose it.
CONTROL = [
    (
        "psf/requests/blob/main/src/requests/sessions.py",
        "max redirects",
        "self.max_redirects = DEFAULT_REDIRECT_LIMIT",
    ),
    ("python/cpython/blob/main/Lib/tarfile.py", "block size", "BLOCKSIZE = 512"),
    (
        "python/cpython/blob/main/Lib/zipfile/__init__.py",
        "zip64 limit",
        "ZIP64_LIMIT = (1 << 31) - 1",
    ),
    ("python/cpython/blob/main/Lib/ftplib.py", "default ftp port", "FTP_PORT = 21"),
    ("python/cpython/blob/main/Lib/imaplib.py", "imap ssl port", "IMAP4_SSL_PORT = 993"),
    ("python/cpython/blob/main/Lib/pickle.py", "default protocol", "DEFAULT_PROTOCOL = "),
    ("python/cpython/blob/main/Lib/shutil.py", "copy buffer size", "COPY_BUFSIZE = "),
    ("python/cpython/blob/main/Lib/logging/__init__.py", "warning level value", "WARNING = 30"),
    (
        "django/django/blob/main/django/conf/global_settings.py",
        "csrf cookie name",
        'CSRF_COOKIE_NAME = "csrftoken"',
    ),
    ("django/django/blob/main/django/conf/global_settings.py", "email port", "EMAIL_PORT = 25"),
    ("django/django/blob/main/django/core/paginator.py", "ellipsis", "ELLIPSIS = "),
    (
        "scrapy/scrapy/blob/master/scrapy/settings/default_settings.py",
        "retry times",
        "RETRY_TIMES = 2",
    ),
    (
        "scrapy/scrapy/blob/master/scrapy/settings/default_settings.py",
        "maximum redirects",
        "REDIRECT_MAX_TIMES = 20",
    ),
    (
        "pallets/flask/blob/main/src/flask/app.py",
        "max content length",
        '"MAX_CONTENT_LENGTH": None',
    ),
    ("pallets/click/blob/main/src/click/formatting.py", "forced width", "FORCED_WIDTH"),
    (
        "urllib3/urllib3/blob/main/src/urllib3/util/retry.py",
        "retry after status codes",
        "RETRY_AFTER_STATUS_CODES = frozenset",
    ),
    (
        "vitejs/vite/blob/main/packages/vite/src/node/constants.ts",
        "default preview port",
        "DEFAULT_PREVIEW_PORT = 4173",
    ),
    ("expressjs/express/blob/master/lib/response.js", "send file", "res.sendFile = function"),
    (
        "tornadoweb/tornado/blob/master/tornado/websocket.py",
        "default max message size",
        "_default_max_message_size = 10 * 1024 * 1024",
    ),
    ("aio-libs/aiohttp/blob/master/aiohttp/client.py", "default timeout", "DEFAULT_TIMEOUT"),
]
CASES = CONTROL if "--control" in sys.argv else TUNING


def eye(*args):
    out = subprocess.run(["eye", *args, "--json"], capture_output=True, text=True, encoding="utf-8")
    return json.loads(out.stdout)


def main():
    good = total = tokens = full = 0
    budget = sys.argv[sys.argv.index("-b") :][:2] if "-b" in sys.argv else []
    for path, question, answer in CASES:
        whole = eye(G + path, "--full")
        if answer not in whole.get("text", ""):
            print(
                f"skip  {question}: {whole.get('error') or 'the answer is no longer in the file'}"
            )
            continue
        got = eye(G + path, "-f", question, *budget)
        hit = answer in got["text"]
        total += 1
        good += hit
        tokens += got["stats"]["after"]
        full += got["stats"]["before"]
        print(
            f"{'found' if hit else 'MISS '} {got['stats']['before']:>6} -> {got['stats']['after']:>5}  {question}"
        )
    print(f"\n{good} of {total} answers kept. {full:,} -> {tokens:,} tokens")


if __name__ == "__main__":
    main()
