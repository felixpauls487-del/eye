# Changelog

## 0.8.4 • 2026-12-29

This version is about text that eye lost without saying so. An excerpt could even say the opposite of its source.

Added

- Download eye for Windows as a folder, `eye-windows-x64.zip`. It starts in 0.2 seconds, while `eye.exe` unpacks itself for 1.8 seconds before every command.

Changed

- Show Eye Desktop about twice as fast at the first start. Antivirus programs check a new program before it runs, and it is now half the size. The download is 13 MB smaller.
- Give up on a page after 45 seconds. A site that sent a byte now and then could keep eye, and every later request of an AI, waiting forever.
- Tell AI programs which values an argument can have.

Fixed

- Keep warnings and notes that a page puts beside its text, for example on the sites of Cloudflare, Google and Firebase and in RFCs.
- Keep sentences whole in text files and PDFs. "In no event shall" no longer gets lost before "the authors be liable".
- Read pages that lie inside one form, such as those of nalog.gov.ru, and pages with a single small card.
- Keep the rows of a table together when its cells contain paragraphs, as in the Python documentation.
- Read folded answers and hidden tabs, and the whole text of RSS and Atom entries.
- Keep the snapshot when a site shows a robot check instead of the page.
- Answer an AI program also after a page that crashes the tokenizer. Eight such pages stopped the MCP server.
- Read PDFs that only forbid printing, and report a damaged PDF instead of stopping.
- Leave the terminal reader at once while a page loads.
- Open the sample in the desktop while another source is selected.
- Give the earlier entry back when Claude Code refuses the new one.
- Refuse local addresses in outdated forms of IPv6.
- Follow redirects to addresses with Cyrillic letters or spaces, and read the encoding of a page in any spelling.
- Bring back the hints about sites without `llms.txt` and the daily limit of Stack Overflow. Name the limit of GitHub.

The first comparison with an older snapshot can show recovered text as new.

## 0.8.0 • 2026-12-28

This version is for people who do not know words such as "token" or "MCP".

Added

- Start Eye Desktop with three buttons: find an answer, shorten a page or file, or connect eye to your AI.
- Choose how much text your AI gets in words: short, medium, detailed or everything. The exact token budget and the short addresses are in the view for experts, which you can turn on in Settings.
- See where to paste after **Copy for AI**.
- Search the whole web with Keenable when DuckDuckGo finds nothing, is unavailable or takes longer than a second. It is off until you turn it on with `eye --keenable on`, with `/keenable` in the terminal reader or in the desktop settings. eye shows first what the service receives: your query and your IP address, which it keeps and may use to train its products.
- See how many tokens eye has saved your AI in total. The count stays on your computer and holds no addresses, queries or texts.
- Watch the eye wake up while the desktop loads, with a soft sound if you turn sounds on. A click skips it.

Changed

- Say in plain words why a page did not open and what to do, in English and Russian. Before, it was "Could not read example.org (gaierror)". The part "returned HTTP 404" stays the same for scripts.
- Give one sentence when there is no internet connection or nothing was found, instead of an error for each source.
- Drop search results that share only a word such as "choose" or "best" with the query, and ask Wikipedia for the topic itself.

Eye Desktop opens in the simple view for everyone. If you used the token slider, choose **For experts** under **View** in Settings once.

## 0.7.7 • 2026-12-28

Changed

- Prefer the text over the captions of pictures in excerpts. Captions often repeat the words of the question and say little about them. On 90 Wikipedia articles, excerpts of the usual size have 2 captions instead of 60 and short ones have none, with as many definitions as before. The full text of a page still has its captions.

## 0.7.6 • 2026-12-28

Added

- Hear a quiet click for buttons, tabs and results in Eye Desktop on Windows. The sound is off until you turn it on in Settings.

Fixed

- Keep abbreviations, initials and text in brackets inside their sentence. A definition such as "Фотосинтез (от др.-греч. φῶς) — …" is no longer cut after "греч.". For "what is X" the excerpt contains the definition on 85 of 90 Wikipedia articles instead of 70.
- Find a definition below a long table, or with a footnote or brackets before it.

## 0.7.5 • 2026-12-28

Added

- Connect eye to Claude Code, Cursor or VS Code with one command, such as `eye --setup cursor`, or with a button in the desktop settings. Your other settings stay, and the previous file is saved as `mcp.json.bak`.
- Find a page of a documentation site, such as `eye docs:react.dev useEffect cleanup`. eye chooses pages from the site's `llms.txt`, reads them and returns the passages about your words. `docs:react.dev` alone shows the list of pages. It works in the terminal, the desktop and the MCP tool `eye_read`.
- Search the documentation of about 30 technologies with `-s docs` and MDN with `-s mdn`.
- See examples on the start page of the desktop and pick a documentation site after typing `docs:`. `Eye-Desktop.exe --mcp` serves AI programs without a window.
- Install eye from PyPI with `uv tool install eye-web-cli` or `pipx install eye-web-cli`. They choose the package for your platform, with the Rust routines.
- Read a page again at once. Copies stay on your disk for 30 minutes. Comparisons and reloads still read the live page, and `--fresh` does so for one command.
- Show the product name and version in the properties of the Windows executables.

Changed

- Rank search results by the words of the query and drop unrelated ones. When DuckDuckGo does not answer within a second, eye asks documentation sites, Stack Overflow, MDN, Wikipedia, Hacker News and GitHub. On 26 new queries without DuckDuckGo the expected page came first for 20 instead of 7, in 0.7 seconds instead of 4.8.
- Keep the answer in short excerpts more often. On 53 pages with one question each, the automatic excerpt contains the answer on 47 instead of 41, with 2% more tokens. Long paragraphs are split, headings count for the text below them, and short pages are no longer cut below 600 tokens.

Fixed

- Answer questions such as "what is X" and "кто такой X" with the definition. Question words no longer outweigh the subject.
- Recognize Russian words with stress marks, such as the name in the first sentence of a Wikipedia article.
- Read Markdown pages, such as `https://react.dev/learn.md`, with their own title, paragraphs, links and whole code samples. Before, every line was a separate passage under the name of the site.
- Show characters such as & in search results instead of their HTML codes.

The first comparison with an older snapshot of a Markdown page can show its text as new.

## 0.7.0 • 2026-12-27

Added

- Read code on GitHub: files, chosen lines such as `#L10-L40`, folders and the changes of a pull request. Code is split at functions and classes, with line numbers.
- Check packages with `pypi:httpx`, `npm:zod` and `crate:serde`, or paste a link to the package page. eye shows the version, date, dependencies, license and, for PyPI, known vulnerabilities.
- Read Stack Overflow questions with their answers: the accepted one first, with votes, author and year. Sister sites work too, and so does `-s stack --open 2`.
- Stop when nothing else on the page matches the focus. The token budget is now a limit, not a target, so answers are often shorter. A focus also prefers the code that defines a name.
- Warn when a page has almost no text, such as an app shell, a menu or a load error.
- Link news to the articles, with publisher and date. News queries now go to Bing first and to Google as the fallback.
- Show code in the desktop in a clearer font, with line numbers in a quiet color.

Fixed

- Keep all text on pages with unclosed or loose tags, and sentences outside paragraphs. eye read 22% of the Lua manual before and 98% now.
- Keep the line breaks in code samples on react.dev and similar sites.
- Read pages in koi8-r, cp866 and other old encodings, local files in UTF-16 and old Russian encodings, plain XML and sitemaps.
- Read pages with deeply nested or endless unclosed tags without hanging.

The first comparison with an older snapshot can show recovered text as new.

## 0.6.1 • 2026-12-27

- Show errors and reading notes in Russian in the full-screen terminal. Hints name terminal commands and options.
- Match other forms of a focus word in English and Russian, such as "cancelled" for "cancel" and "отмены" for "отмена". Exact matches still rank higher. One-letter names such as C count too.
- Shrink the MCP tool definitions from 393 to 293 tokens. Input limits and warnings about untrusted content stay the same.
- Extend the token benchmark with search, Russian pages and other word forms.

## 0.6.0 • 2026-12-27

- Rebuild Eye Desktop around separate sections for search, reading, the desk, AI and settings, in dark and light themes. Search all providers, follow page links, go back and forward, find text, pin quotes, write notes and prepare a prompt.
- Ask a model or hold a conversation from the desktop with the same profiles as the terminal. Every request opens a preview first. Session keys stay in memory.
- Set a page range, scan recognition or page scripts for one source. Save cited text as Markdown, plain text or JSON. Open every action with Ctrl+K.
- Keep a source and its earlier text when a reload fails. Show errors in the interface language without command-line flags.
- Load long documents in small steps, reuse a comparison while the budget changes and exit at once when the window closes during a download.

## 0.5.2 • 2026-12-26

- Open Eye Desktop with the optional Qt interface. Read up to five links and local files, tune the token budget, compare snapshots and copy cited text for AI.
- Drag the token bar in the terminal reader. Use F9 for a highlighted comparison, then `/accept` to save the reviewed version. Previewing a diff never advances the snapshot.
- Paste multiple links or quoted file paths into the reader, or run `eye --batch ... --copy`. Scripts can still use the same JSON and noninteractive `--changes` output.

## 0.5.1 • 2026-12-25

- Choose the OpenAI model explicitly through `OPENAI_MODEL`, `--model` or `/model`. Keep `openai` for Chat Completions or choose `openai-responses`. Read multipart text and report timeouts and rate limits without repeating paid requests.
- Start a dedicated conversation with `eye --chat`. Review the destination, instructions, recent turns and pinned context before sending. Restore a draft after failure or cancellation. Copy, pin or save the last reply without losing the original page.
- Enter a masked key for the selected profile with F5, or use `--prompt-key` for a single terminal question. Inspect local model, key status and protocol with `eye --agents`.
- Keep MCP ping and discovery responsive during lookups. Bound incoming lines and queued calls, discard cancelled results and return machine-readable continuation tokens to compatible clients.

## 0.5.0 • 2026-12-25

- Accelerate long passage splitting and snapshot comparisons with optional Rust routines. Both Windows executables and platform wheels include the library. Portable installations use Python, with linear splitting for long unpunctuated lines. Check the active backend with `eye --version`.
- Preserve parent and trailing text around nested HTML lists. Keep RSS and Atom entries beyond 1,000 characters. The first comparison with an older feed snapshot can show newly recovered text.
- Save CLI snapshots only after the report is written and flushed. Warn before sending incomplete source context through `--ask`.
- Read large MCP comparisons one page at a time with `cursor`. Confirm the final page with `ack`. Existing single-page comparisons still advance automatically.
- Check the same tests on Apple Silicon, Intel Macs, Windows and Linux with Python 3.10 and 3.13.

## 0.4.0 • 2026-12-24

- Launch a bilingual full-screen interface with `eye`. Preview results, mark several pages, search within text, copy citations and navigate back or forward. Keep `--plain` for line mode.
- Collect excerpts and notes on a session desk. Build a prompt locally with `/handoff`, then copy it or save it as Markdown.
- Choose a model profile, review the exact text and endpoint, then ask a question, chat, compare, summarize or extract tasks. Support OpenAI Chat Completions and Anthropic Messages formats, including compatible local servers.
- List profiles with `eye --agents` or use `--ask` for direct scripted requests. Existing search, JSON and MCP commands continue to work without an AI provider.
- Test keyboard navigation, resize behavior, request previews, local handoffs, conversation isolation and both wire formats against a loopback server.

## 0.3.0 • 2026-12-24

- Compare the complete extracted text across repeat visits with `--changes`. Preserve the previous baseline if the diff is too large.
- Serve search, read and session-local comparisons over MCP stdio.
- Search YouTube, Reddit, Wiby and Google News RSS. Use `yt:` and `r:` shortcuts. Identify unavailable captions and third-party discussion indexes explicitly.
- Add optional local English and Russian OCR for scanned PDFs and opt-in JavaScript rendering. Offer standard and full Windows builds.
- Run 81 tests including the MCP SDK handshake and snapshot regression checks.

## 0.2.0 • 2026-12-24

- Run `eye` in a terminal to start the interactive reader. Choose results by number, follow links, refocus locally, go back or save an excerpt.
- Read local documents and text PDFs with page labels, including selected ranges from a public PDF URL.
- Search Stack Overflow and Crossref with `-s stack` and `-s papers`. The `all` provider now queries all six keyless sources. Default fallback providers are unchanged.
- Add `--links`, `--plain`, focus highlighting and token bars. Preserve plain output in pipes and the JSON result schema.
- Keep code fences and PDF labels around clipped passages. Avoid opening the same input URL twice per read.
- Separate command parsing, retrieval, session state and terminal output. Increase test coverage from 29 to 58 cases.

## 0.1.0 • 2026-12-24

First public release.

- Search from a single prompt. Switch between DuckDuckGo, GitHub, Hacker News, Wikipedia and opt-in Brave Search.
- Read URLs, GitHub READMEs, RSS, Atom and piped UTF-8 text. Open up to five search results in parallel.
- Select cited passages using a focus phrase and token budget. Inspect the full extraction and measured savings.
- Use JSON from agents, run the built-in demo and repeat the live benchmark.
