<div align="center">

# eye

**Search the web. Give your agent only the passages that fit.**

[![tests](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml/badge.svg)](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-53d8b0)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-529bd8)](pyproject.toml)

[Download for Windows](https://github.com/felixpauls487-del/eye/releases/latest/download/eye.exe) · [Русский](README.ru.md) · [Benchmarks](docs/benchmark.md) · [Agent setup](docs/agents.md)

</div>

```sh
eye "sqlite full text search" --open 2 --budget 600
```

One command searches, opens the first two results and returns excerpts with source URLs. No API key or LLM required. Run a query on its own for links, or paste a URL to skip search entirely.

![Terminal demo of eye showing 233 tokens reduced to 37 with citations](docs/demo.svg)

## Try it

With [uv](https://docs.astral.sh/uv/) installed, try a single command without installing eye globally.

```sh
uvx --from https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.1.0.zip eye --demo --stats
```

Keep the `eye` command on your PATH with either installer.

```sh
uv tool install https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.1.0.zip
# or
pipx install https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.1.0.zip
```

**Windows x64** users can download [eye.exe](https://github.com/felixpauls487-del/eye/releases/latest/download/eye.exe) and run `.\eye.exe --demo --stats` from PowerShell. The executable is unsigned. [Release files and checksums](https://github.com/felixpauls487-del/eye/releases/latest) are available. Python packages require Python 3.10+. First use downloads the tokenizer vocabulary, then reuses a local cache.

## What can I ask?

| Task | Command |
| --- | --- |
| Search without opening pages | `eye "sqlite fts5"` |
| Search across four sources | `eye "vector database" -s all -n 8` |
| Read two repositories in one budget | `eye gh:rtk-ai/rtk gh:Panniantong/Agent-Reach -f install -b 500` |
| Look up a term in the docs | `eye https://docs.python.org/3/library/json.html -f sort_keys --stats` |
| Check an Atom feed | `eye https://github.com/rtk-ai/rtk/releases.atom -b 350` |
| Find projects on GitHub | `eye "embedded database" -s github -n 3` |
| Read Hacker News links | `eye "SQLite" -s hn --open 2 --json` |
| Read piped text | `git log -50 --oneline \| eye - -f parser -b 160` |
| Inspect all extracted text | `eye https://example.org --full` |

### Where the results come from

- **auto** tries DuckDuckGo HTML first. When unavailable or empty it sends the query to Wikipedia, GitHub and Hacker News in parallel and reports the fallback. These sources have different coverage. General web results depend on provider availability.
- **web**, **wiki**, **github** and **hn** restrict search to one provider. **all** merges and deduplicates those four. Wikipedia selects Russian for Cyrillic queries and English otherwise.
- **brave** uses the Brave Search API only when explicitly selected. Set `BRAVE_SEARCH_API_KEY` in your environment and run `eye "your query" -s brave`. Your provider's terms, quota and charges apply.

Search returns snippets by default. `--open N` reads up to five results. If a page fails, eye keeps its snippet and reports the failure. A direct read accepts up to five public HTTP(S) URLs, including GitHub repository pages, HTML, text, RSS and Atom. No browser, cookies or JavaScript execution. Login walls, bot checks, PDFs and video transcripts are outside this release.

### Count what goes into the model

On [seven live pages](docs/benchmark.md), default compaction reduced **30,635 tokens to 5,874** (80.8%). A 41-token page stayed intact. Results vary by document and focus. Short search results often need no reduction.

- `--focus` ranks original passages by relevant words and phrases. The search query becomes the default focus for opened results.
- `--budget` caps the combined text, including URLs. `--stats` measures it against the full extraction with `cl100k_base` and prints to stderr.
- `--json` returns text, sources, warnings and stats. Feed just `.text` to your model to respect the budget. See the [Python example](examples/agent.py).
- `--full` skips passage selection. Use it to check missing context, especially exceptions and caveats.

### Privacy and limits

Queries go to the selected providers. Direct reads contact the supplied hosts and their redirects. Piped input is processed locally. The vocabulary download is independent of your content. No telemetry or saved query history. The reader accepts ports 80 and 443 and limits each response or stdin to 4 MiB. Treat remote text as untrusted. Check sources before acting on instructions or code.

## Help shape the next version

[Report a missing passage or a broken source](https://github.com/felixpauls487-del/eye/issues/new) with a public URL, command and expected result. Stars help us gauge interest. Reproducible reports help us improve the reader.

Inspired by [Agent Reach](https://github.com/Panniantong/Agent-Reach) and [RTK](https://github.com/rtk-ai/rtk). This is an independent implementation. Neither project needs to be installed.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE)
