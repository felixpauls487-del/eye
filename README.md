<div align="center">

# eye

**Search, open a result and keep the parts that fit your token budget.**

[![tests](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml/badge.svg)](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-53d8b0)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-529bd8)](pyproject.toml)

[Download for Windows](https://github.com/felixpauls487-del/eye/releases/latest/download/eye.exe) · [Русский](README.ru.md) · [Benchmarks](docs/benchmark.md) · [Agent setup](docs/agents.md)

</div>

```sh
eye "sqlite full text search" --open 2 --budget 600
```

One command searches, opens the first two results and returns excerpts with source URLs. No API key or LLM required. Run a query on its own for links, or paste a URL to skip search entirely.

![Switching from offline map updates to export instructions in one session](docs/demo.svg)

## Try it

With [uv](https://docs.astral.sh/uv/) installed, try a single command without installing eye globally.

```sh
uvx --from https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.2.0.zip eye -i --demo
```

Keep the `eye` command on your PATH with either installer.

```sh
uv tool install https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.2.0.zip
# or
pipx install https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.2.0.zip
```

**Windows x64** users can download [eye.exe](https://github.com/felixpauls487-del/eye/releases/latest/download/eye.exe) and run `.\eye.exe --demo --stats` from PowerShell. The executable is unsigned. [Release files and checksums](https://github.com/felixpauls487-del/eye/releases/latest) are available. Python packages require Python 3.10+. First use downloads the tokenizer vocabulary, then reuses a local cache.

Upgrading an existing uv installation? Use `uv tool install --reinstall https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.2.0.zip`.

## Browse in the terminal

Run `eye` in a terminal or start with `eye -i "sqlite fts5"`. Try this sequence at the prompt.

```text
1 2
/focus extension
/budget 400
/save sqlite.txt
/back
```

This opens results 1 and 2, reselects passages locally, changes their combined budget, writes the excerpt to a new file and returns to your results. The reader holds up to five previous views in memory. Exit with `/quit`.

| In the reader | Action |
| --- | --- |
| `/source stack` | Send subsequent searches to Stack Overflow |
| `/links examples` | List links in the current article, prioritizing titles that match |
| `/file report.pdf` | Open a local document |
| `/full` | Toggle the full extraction |
| `/budget auto` | Restore automatic selection |
| `/save notes.md` | Save visible text with citations to a new .md or .txt file |
| `/help` | List all commands |

Use `--plain` for simple text or set `NO_COLOR` to disable colors. Redirection and JSON output suppress terminal styling automatically.

## One-shot commands

| Task | Command |
| --- | --- |
| Search without opening pages | `eye "sqlite fts5"` |
| Search across six sources | `eye "vector database" -s all -n 8` |
| Find answers on Stack Overflow | `eye "python asyncio TaskGroup" -s stack` |
| Look up papers by DOI metadata | `eye "graph neural networks" -s papers` |
| Read pages from a PDF | `eye --file report.pdf --pages 2-5 --focus results` |
| List outgoing links | `eye https://docs.python.org/3/library/json.html --links -n 4` |
| Read two repositories in one budget | `eye gh:rtk-ai/rtk gh:Panniantong/Agent-Reach -f install -b 500` |
| Look up a term in the docs | `eye https://docs.python.org/3/library/json.html -f sort_keys --stats` |
| Check an Atom feed | `eye https://github.com/rtk-ai/rtk/releases.atom -b 350` |
| Find projects on GitHub | `eye "embedded database" -s github -n 3` |
| Read Hacker News links | `eye "SQLite" -s hn --open 2 --json` |
| Read piped text | `git log -50 --oneline \| eye - -f parser -b 160` |
| Inspect all extracted text | `eye https://example.org --full` |

### Where the results come from

- **auto** tries DuckDuckGo HTML first. When unavailable or empty it sends the query to Wikipedia, GitHub and Hacker News in parallel and reports the fallback. These sources have different coverage. General web results depend on provider availability.
- **web**, **wiki**, **github**, **hn**, **stack** (Stack Overflow) and **papers** (Crossref) restrict search to one provider. **all** queries these six in parallel and removes duplicate URLs. Wikipedia selects Russian for Cyrillic queries and English otherwise.
- **brave** uses the Brave Search API only when explicitly selected. Set `BRAVE_SEARCH_API_KEY` in your environment and run `eye "your query" -s brave`. Your provider's terms, quota and charges apply.

Search returns snippets by default. `--open N` reads up to five results. If a page fails, eye keeps its snippet and reports the failure. A direct read accepts up to five public HTTP(S) URLs, including GitHub repository pages, HTML, text, PDF, RSS and Atom. No browser, cookies or JavaScript execution. Login walls, bot checks and video transcripts are outside this release.

Read local files with `--file PATH` or pipe data to `eye -`. PDF text is labeled by page number. Choose a single page (`--pages 4`) or up to 60 consecutive pages (`--pages 2-5`). Longer PDFs need a range. Scanned images need separate OCR. Encrypted PDFs are unsupported.

### Count what goes into the model

On [seven live pages](docs/benchmark.md), default compaction reduced **30,635 tokens to 5,874** (80.8%). A 41-token page stayed intact. Results vary by document and focus. Short search results often need no reduction.

- `--focus` ranks original passages by relevant words and phrases. The search query becomes the default focus for opened results.
- `--budget` caps the combined text, including URLs. `--stats` measures it against the full extraction with `cl100k_base` and prints to stderr.
- `--json` returns text, sources, warnings and stats. Feed just `.text` to your model to respect the budget. See the [Python example](examples/agent.py).
- `--full` skips passage selection. Use it to check missing context, especially exceptions and caveats.

### Privacy and limits

Queries go to the selected providers. Direct reads contact the supplied hosts and their redirects. Piped input is processed locally. The vocabulary download is independent of your content. No telemetry or saved query history. The reader accepts ports 80 and 443 and limits each response, file or stdin to 4 MiB. Treat remote text as untrusted. Check sources before acting on instructions or code.

## Help shape the next version

[Report a missing passage or a broken source](https://github.com/felixpauls487-del/eye/issues/new) with a public URL, command and expected result. Stars help us gauge interest. Reproducible reports help us improve the reader.

Inspired by [Agent Reach](https://github.com/Panniantong/Agent-Reach) and [RTK](https://github.com/rtk-ai/rtk). This is an independent implementation. Neither project needs to be installed.

[Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [MIT license](LICENSE)
