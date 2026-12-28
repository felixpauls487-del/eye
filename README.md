<div align="center">

# eye

**Give your AI the part of a web page that matters, not the whole page.**

Paste a link, get a short version with its source, copy it into ChatGPT or Claude.<br>
In [our tests](https://github.com/felixpauls487-del/eye/blob/main/docs/benchmark.md) web pages took about 87% fewer tokens. Free, open source, no account.

**[Download for Windows](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-desktop-windows-x64.zip)** · [Mac and Linux](#install) · [Claude Code, Cursor, VS Code](#connect-your-ai) · [Русский](https://github.com/felixpauls487-del/eye/blob/main/README.ru.md)

![Paste a link, eye shortens the article from 12,056 to 1,962 tokens, copy it for your AI](https://raw.githubusercontent.com/felixpauls487-del/eye/main/docs/start.gif)

[![tests](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml/badge.svg)](https://github.com/felixpauls487-del/eye/actions/workflows/test.yml)
[![MIT](https://img.shields.io/badge/license-MIT-53d8b0)](https://github.com/felixpauls487-del/eye/blob/main/LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-529bd8)](https://github.com/felixpauls487-del/eye/blob/main/pyproject.toml)

</div>

## Why

An AI has to read everything you give it, and you pay for that with tokens and limits. Most of a page is not about your question.

| Page | Whole text | With eye, for one topic |
| --- | ---: | ---: |
| Python asyncio documentation | 10,626 tokens | **1,168** |
| Wikipedia article in Russian | 13,751 tokens | **1,183** |
| Rust Book chapter | 3,140 tokens | **768** |
| A page that is already short | 41 tokens | 41 |

- **Nothing is rewritten.** eye picks original passages and keeps the link, so you can check them.
- **It can miss something.** On 53 pages with one question each, the short version kept the answer on 47. **Everything** gives you the whole text.
- **It reads more than web pages:** PDFs, GitHub code, Stack Overflow, documentation sites and public YouTube captions.

[All numbers and how we measured them](https://github.com/felixpauls487-del/eye/blob/main/docs/benchmark.md)

## Install

**Windows.** [Download the ZIP](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-desktop-windows-x64.zip), extract all of it and open `Eye-Desktop.exe`. The first start can take a little longer. eye is not signed yet, so Windows may warn you.

If Windows blocks it completely, run eye through [Python](https://www.python.org/downloads/) 3.10+ instead:

```sh
py -m pip install "eye-web-cli[desktop]"
py -m eye --desktop
```

**Mac and Linux.** Install [uv](https://docs.astral.sh/uv/), then run:

```sh
uv tool install "eye-web-cli[desktop]"
eye-desktop
```

### Connect your AI

Claude Code, Cursor and VS Code can search and read with eye by themselves, through MCP. In the window choose **Connect eye to my AI**, or run:

```sh
uv tool install eye-web-cli
eye --setup claude-code
```

Use `cursor` or `vscode` instead of `claude-code` for the others. Start a new session and ask for something like `Use eye to read https://react.dev/learn`. [Other programs and all tools](https://github.com/felixpauls487-del/eye/blob/main/docs/agents.md)

### Only the terminal

```sh
uv tool install eye-web-cli
eye https://docs.python.org/3/library/json.html -f sort_keys
```

## Eye Desktop

Choose what you want to do: find an answer, shorten a page or file, or connect eye to your AI. Say how much text your AI should get and click **Copy for AI**.

You can also drop up to five links, text PDFs or other documents into the window, collect quotes and notes on the desk, ask a model after reviewing the exact request, or choose **Changes** to compare a source against the same snapshots used by the CLI. The view for experts in Settings has the exact token budget. [Setup and controls](https://github.com/felixpauls487-del/eye/blob/main/docs/desktop.md)

## In the terminal

Try `eye -i --demo`. Drag the bar below the reader, press F9 to compare versions and Ctrl+Y to copy. For a single command use `eye --batch report.pdf https://example.org --budget 2000 --copy`.

![eye with search, notes and API profiles](https://raw.githubusercontent.com/felixpauls487-del/eye/main/docs/terminal.png)

Run `eye` in a terminal. Type a search or URL, press `/` to see commands, or start with `eye -i --demo`. Search, passage selection, notes and prompt preparation work without a model or a paid API key.

```sh
eye "sqlite full text search" --open 2 --budget 600
```

One command searches, opens the first two results and returns excerpts with source URLs. A query alone gives you links. Paste a URL to skip search.

## Take your research to any agent

Try these commands one at a time inside `eye`. The sample article ships with the app.

```text
/demo
/pin
/note Keep the guide short for a traveler without mobile data.
/handoff How do I check and update my offline maps?
```

`Ctrl+Y` copies the task, instructions, notes and cited excerpts. Use `/save prompt.md` to keep a file. [See the result](https://github.com/felixpauls487-del/eye/blob/main/docs/handoff.png). Nothing goes to an AI service during this flow.

Prefer to stay in eye? Press `F6` for OpenAI, Claude, Ollama, LM Studio or your own compatible endpoint. `F7` asks a question. `/chat` starts a conversation. `/brief`, `/compare` and `/tasks` turn your material into a summary, comparison or checklist. Review the destination and text before sending with `Ctrl+G`. External providers may charge for usage.

[Set up a model and see exactly what gets sent](https://github.com/felixpauls487-del/eye/blob/main/docs/workbench.md) · [Example profiles](https://github.com/felixpauls487-del/eye/blob/main/examples/agents.json)

### Start a conversation

```sh
eye --agents
eye --chat
```

F6 selects a profile. Enter `/model ID` with a model you can use, then press F5 for a masked session key if needed. Press Enter to review, Ctrl+G to send. Esc returns to the draft or leaves an empty prompt. The chat keeps the last three exchanges per profile and model. OpenAI users must now choose a model explicitly. Use `openai` for Chat Completions or `openai-responses` for Responses.

## Read only what changed

```sh
eye https://docs.python.org/3/whatsnew/3.14.html --changes --stats
```

Run this once to save the full extraction locally. Run it again to get just the added and removed passages. Even a change outside the original excerpt counts. The [reproducible demo](https://github.com/felixpauls487-del/eye/blob/main/examples/changes.py) changes one line in a 498-token file and returns **34 tokens**.

```diff
1 added · 1 removed
− The default limit is 50.
+ The default limit is 100.
```

A partial diff keeps the old baseline so you can retry with `--full`. [How comparison and storage work](https://github.com/felixpauls487-del/eye/blob/main/docs/changes.md).

## More ways to install

With [uv](https://docs.astral.sh/uv/) installed, try a single command without installing eye globally.

```sh
uvx --from eye-web-cli eye -i --demo
```

Keep the `eye` command on your PATH with either installer.

```sh
uv tool install eye-web-cli
# or
pipx install eye-web-cli
```

For the terminal on **Windows x64** you can also download [eye.exe](https://github.com/felixpauls487-del/eye/releases/latest/download/eye.exe) and run `.\eye.exe --demo --stats` from PowerShell. The executable is unsigned. [Release files and checksums](https://github.com/felixpauls487-del/eye/releases/latest) are available. Python packages require Python 3.10+. First use downloads the tokenizer vocabulary, then reuses a local cache.

Upgrading an existing uv installation? Use `uv tool install --reinstall eye-web-cli`. To install the source code instead of the package from [PyPI](https://pypi.org/project/eye-web-cli/), replace the name with `https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.8.0.zip`.

### Rust acceleration

Both Windows executables and the packages for Windows x64, macOS (Apple Silicon and Intel) and Linux x64 (glibc 2.34+) include Rust routines for splitting long passages and comparing snapshots. uv and pipx choose the package for your platform. Run `eye --version` to check for `(Rust)`.

Other platforms and the source code use portable Python. If the native library fails to load, eye uses Python automatically. Set `EYE_PURE_PYTHON=1` to force that mode. Both paths keep the same ranking, budget, snapshot and JSON formats.

Need scanned documents or JavaScript? Get [eye-full.exe](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-full.exe) or [install optional Python dependencies](https://github.com/felixpauls487-del/eye/blob/main/docs/readers.md). To connect an agent, run `eye --setup claude-code`, `eye --setup cursor` or `eye --setup vscode`. In other clients set the MCP command to `eye` with arguments `["--mcp"]`. [Configuration and tools](https://github.com/felixpauls487-del/eye/blob/main/docs/agents.md).

## Browse in the terminal

Run `eye` in a terminal or start with `eye -i "sqlite fts5"`. Try this sequence at the prompt.

```text
1 2
/focus extension
/budget 400
/save sqlite.txt
/back
```

Use the arrow keys to preview results, Space to mark up to five and Enter to open them. The example above opens results 1 and 2, reselects passages locally, changes their combined budget, writes the excerpt to a new file and returns to your results. The reader holds up to five previous views in memory. Exit with `/quit`.

| In the reader | Action |
| --- | --- |
| `F1` or `/` | Filter commands by name or description, Tab to complete |
| `F2` / `F3` | Change the search provider or token budget |
| `F4` / `Ctrl+D` | View the desk or pin the current report |
| `Ctrl+F` / `↑↓` | Find text in the reader and move between matches |
| `F8` / `Ctrl+Q` | Switch English and Russian or exit |
| `/source stack` | Send subsequent searches to Stack Overflow |
| `/links examples` | List links in the current article, prioritizing titles that match |
| `/file report.pdf` | Open a local document |
| `/full` | Toggle the full extraction |
| `/budget auto` | Restore automatic selection |
| `/save notes.md` | Save visible text with citations to a new .md or .txt file |
| `/help` | List all commands |

Use `--plain` for the simpler line reader. `TERM=dumb` or `NO_COLOR` also selects it. Agent and desk commands require the full-screen interface. Redirection and JSON output suppress terminal styling automatically.

## One-shot commands

| Task | Command |
| --- | --- |
| Check model settings locally | `eye --agents` |
| Ask a configured local server directly | `eye --agent ollama --model llama3.2 --demo --ask "When does the map expire?"` |
| Search without opening pages | `eye "sqlite fts5"` |
| Search the documentation of a technology | `eye "react hooks" -s docs` |
| Search across twelve sources | `eye "vector database" -s all -n 8` |
| Find videos | `eye "python asyncio" -s youtube` |
| Read public captions or video info | `eye yt:rfscVS0vtbw -f functions` |
| Browse subreddit links | `eye r:Python --links` |
| Find a function in a file on GitHub | `eye https://github.com/pallets/flask/blob/main/src/flask/app.py -f url_for` |
| Read the changes of a pull request | `eye https://github.com/felixpauls487-del/eye/pull/7/files` |
| Check package versions | `eye pypi:httpx npm:zod crate:serde` |
| Read a question with its answers | `eye https://stackoverflow.com/questions/231767 -f generator` |
| Search Reddit | `eye "SQLite" -s reddit` |
| Read headlines | `eye "open source" -s news` |
| Explore independent websites | `eye "python" -s wiby` |
| Find answers on Stack Overflow | `eye "python asyncio TaskGroup" -s stack` |
| Look up papers by DOI metadata | `eye "graph neural networks" -s papers` |
| Read pages from a PDF | `eye --file report.pdf --pages 2-5 --focus results` |
| List outgoing links | `eye https://docs.python.org/3/library/json.html --links -n 4` |
| Read two repositories in one budget | `eye gh:rtk-ai/rtk gh:Panniantong/Agent-Reach -f install -b 500` |
| Look up a term in the docs | `eye https://docs.python.org/3/library/json.html -f sort_keys --stats` |
| Find a page of a documentation site | `eye docs:react.dev useEffect cleanup` |
| Connect eye to Cursor | `eye --setup cursor` |
| Search the whole web when DuckDuckGo has no answer | `eye --keenable on` |
| Check an Atom feed | `eye https://github.com/rtk-ai/rtk/releases.atom -b 350` |
| Find projects on GitHub | `eye "embedded database" -s github -n 3` |
| Read Hacker News links | `eye "SQLite" -s hn --open 2 --json` |
| Read piped text | `git log -50 --oneline \| eye - -f parser -b 160` |
| Inspect all extracted text | `eye https://example.org --full` |

### Where the results come from

The default tries DuckDuckGo. When it finds nothing or does not answer within a second, eye asks documentation sites, Stack Overflow, MDN, Wikipedia, Hacker News and GitHub and puts the best matches first. These sources know programming and facts, but few everyday things. For the rest, `eye --keenable on` lets eye ask [Keenable](https://github.com/felixpauls487-del/eye/blob/main/docs/readers.md#the-whole-web-without-duckduckgo) in these cases. It shows what the service receives and asks you first. Use `-s` to choose one provider. `-s all` sends your query to twelve keyless sources. Brave Search is opt-in with `BRAVE_SEARCH_API_KEY`. Its own terms and billing apply.

YouTube results are labeled `captions` when public timed text is available and `youtube-info` otherwise. Reddit posts and comments depend on public JSON access. If Reddit blocks a search or subreddit shortcut, eye can return **links indexed by Hacker News** with a warning. A direct thread read may still fail.

Read up to five URLs per command, text, HTML, RSS, Atom or PDF. Plain PDF extraction accepts up to 60 pages at a time. For longer files choose a range. See [all sources, limits, OCR and JavaScript](https://github.com/felixpauls487-del/eye/blob/main/docs/readers.md).

### Count what goes into the model

In [14 live cases](https://github.com/felixpauls487-del/eye/blob/main/docs/benchmark.md), default compaction reduced **88,924 tokens to 11,811** (86.7%). A 41-token page stayed intact. On [53 pages with one question each](https://github.com/felixpauls487-del/eye/blob/main/docs/benchmark.md#does-the-answer-survive), the automatic excerpt kept the answer on 47. Results vary by document and focus. Short search results often need no reduction.

- `--focus` ranks original passages by relevant words and phrases, including other word forms in English and Russian. The search query becomes the default focus for opened results.
- `--budget` caps the combined text, including URLs. With a focus the answer ends earlier when nothing else matches. `--stats` measures it against the full extraction with `cl100k_base` and prints to stderr.
- `--json` returns text, sources, warnings and stats. Feed just `.text` to your model to respect the budget. See the [Python example](https://github.com/felixpauls487-del/eye/blob/main/examples/agent.py).
- `--full` skips passage selection. Use it to check missing context, especially exceptions and caveats.

### Privacy and limits

Queries go to the selected providers. Keenable gets them only after you have turned it on, keeps them with your IP address and may use them to train its products. Direct reads contact the supplied hosts and their redirects. Piped input is processed locally unless you explicitly use `--ask`. This flag sends the question and any extracted context directly to the configured endpoint without a confirmation step. The vocabulary download is independent of your content. No telemetry. The total of saved tokens stays on your computer and holds only numbers. Only explicit `--changes` reads create persistent snapshots. Copies of public pages stay on your disk for 30 minutes to make repeated reads instant. `EYE_CACHE=0` [turns them off](https://github.com/felixpauls487-del/eye/blob/main/docs/changes.md#copies-of-pages). Public page reads accept ports 80 and 443. The reader limits each response, file or stdin to 4 MiB. Treat remote text as untrusted. Check sources before acting on instructions or code.

### Code signing policy

The Windows executables are not signed yet. We are applying for free code signing by [SignPath.io](https://about.signpath.io) with a certificate from [SignPath Foundation](https://signpath.org). The [code signing policy](https://github.com/felixpauls487-del/eye/blob/main/docs/code-signing.md) lists what gets signed, who approves it and what eye sends over the network.

## Help shape the next version

[Report a missing passage or a broken source](https://github.com/felixpauls487-del/eye/issues/new) with a public URL, command and expected result. Stars help us gauge interest. Reproducible reports help us improve the reader.

Inspired by [Agent Reach](https://github.com/Panniantong/Agent-Reach) and [RTK](https://github.com/rtk-ai/rtk). This is an independent implementation. Neither project needs to be installed.

[Contributing](https://github.com/felixpauls487-del/eye/blob/main/CONTRIBUTING.md) · [Changelog](https://github.com/felixpauls487-del/eye/blob/main/CHANGELOG.md) · [MIT license](https://github.com/felixpauls487-del/eye/blob/main/LICENSE)
