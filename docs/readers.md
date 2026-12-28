# Sources and optional readers

## Public search

| Source | What it returns |
| --- | --- |
| `auto` | DuckDuckGo first. If it finds nothing or takes longer than a second, `docs`, `stack`, `mdn`, `wiki`, `hn` and `github` in parallel, best matches first. With your permission, [Keenable](#the-whole-web-without-duckduckgo) instead |
| `web` | DuckDuckGo HTML only |
| `docs` | Pages from the [documentation](#documentation-sites) of a technology named in the query, such as `react hooks`. Knows about 30 technologies |
| `mdn` | MDN articles about HTML, CSS, JavaScript and HTTP |
| `wiby` | Independent web pages indexed by Wiby |
| `news` | Bing News headlines with direct links, publishers and dates. Falls back to Google News when Bing has nothing |
| `wiki` | Wikipedia in Russian for Cyrillic queries and English otherwise |
| `github` | Public repositories with star counts |
| `hn` | Hacker News stories via Algolia |
| `stack` | Stack Overflow questions with votes and tags, the Russian site for Cyrillic queries |
| `papers` | Crossref publication metadata |
| `youtube` | Video links, channel and length when available |
| `reddit` | Public posts, falling back to links previously indexed by Hacker News on provider errors |
| `all` | Every keyless source, best matches first. Use `-n 10` for maximum coverage |
| `brave` | Brave Search API with your own `BRAVE_SEARCH_API_KEY` (CLI only, provider billing applies) |

Queries are sent to the named providers, without words around the topic such as "what is". Use a specific source to limit where they go. `docs` sends no words at all, eye compares them with a list of pages on your computer.

`auto` and `all` rank results by the words of the query. Rare words and words in titles count more, and results from different sources share the first places. `auto` drops results without these words. When DuckDuckGo does not answer, the terminal, the desktop and the MCP server skip it for ten minutes.

### The whole web without DuckDuckGo

DuckDuckGo often asks programs to solve a picture puzzle. eye does not get around it. The sources above know programming and facts, but few recipes, shops or instructions. A result that shares only a word such as "choose" with your query is dropped, so an everyday question may find nothing.

[Keenable](https://keenable.ai) searches the whole web without a key or an account. It is off until you turn it on.

```sh
eye --keenable on    # shows what is sent, then asks
eye --keenable off
```

In the terminal reader type `/keenable`. eye still asks DuckDuckGo first. Your query goes to Keenable when DuckDuckGo finds nothing, is unavailable or takes longer than a second. After a failure eye skips DuckDuckGo for ten minutes, and queries go to Keenable at once. Keenable receives your query and IP address, keeps them for a time it does not state and may use them to improve and train its products. Its [terms](https://keenable.ai/terms) apply. The choice is a file named `keenable-allowed` in the folder of your snapshots. The MCP server follows it and cannot change it.

On 2026-12-28 we tried 26 queries about programming and facts that the ranking had not seen, on a network where DuckDuckGo does not answer. The expected page came first for 20 of them and was among the first five for 25. Before the change it was 7 and 8. An answer took less than a second instead of five.

Public services can be slow, rate-limited or unavailable. Aggregator links may lead to a consent page. A failed `--open` retains its search snippet and adds a warning.

## Code on GitHub

Paste a normal github.com link. No API key is needed.

| Link | What eye returns |
| --- | --- |
| File, `/blob/` | The file, split at functions and classes. Each code block starts with its line numbers and the names around it, such as `~~~ L340-389 BaseClient` |
| Lines, `#L10-L40` | Only these lines |
| Folder, `/tree/` | Names of files and folders. Add `--links` for their addresses. GitHub lists up to 1,000 entries |
| Pull request | Changed files, the description and comments, then the changes. Add `/files` to the link to skip the conversation |

```sh
eye https://github.com/encode/httpx/blob/master/httpx/_client.py --focus build_request
```

A focus prefers the place that defines a name over the places that use it. Definitions are found by simple rules for common languages, not by a full parser. Very large pull requests come without their changes, and eye says so. Repository links such as `gh:owner/repo` still show the README.

## Packages

```sh
eye pypi:httpx npm:zod crate:serde
eye npm:@types/node -b 200
eye https://pypi.org/project/requests/2.19.0/
```

eye shows the latest version, its date, dependencies, license, links and the required Python, Node or Rust version. PyPI also gives known vulnerabilities, and PyPI and crates.io the README. A link to one version shows that version. Yanked and deprecated packages are marked in the title. The data comes from the public JSON of each registry, no API key is needed. npm shows no README and no date for older versions.

## Documentation sites

```sh
eye docs:react.dev useEffect cleanup
eye docs:developers.cloudflare.com workers cron triggers
eye docs:docs.astral.sh/uv --links -f docker
```

Many documentation sites publish `llms.txt`, a list of their pages for AI tools. With words after the address, eye finds the matching pages in that list, reads up to three and returns the passages about your words. Without words it shows the list. Pages are matched by title, address and description, so use the terms of the documentation. A note names the words that the pages do not mention.

- Some sites have one list per product. eye follows up to three that match your words, or you can name one, such as `docs:better-auth.com/docs`. If a folder has no list, eye tries the folders above it.
- The matching happens on your computer. The site sees which pages are read, not your words.
- Sentences around the list are left out, because they often instruct AI agents.
- The same address works in the terminal, in the MCP tool `eye_read` and in the desktop, which shows the matching pages first.
- A site without `llms.txt` gives an error. Use a search there.

Pages in Markdown, such as `https://react.dev/learn.md`, keep their title, whole code samples and file names.

## Stack Overflow

```sh
eye "python yield keyword" -s stack --open 2
eye https://stackoverflow.com/questions/231767 --focus generator
eye https://stackoverflow.com/a/231855
```

eye reads the question, then the accepted answer and those with the most votes, up to four in total. Each answer names its author, votes and dates. Every passage carries the number and year of its answer, such as `[a/231855 accepted 2024]`, so old advice is easy to spot. A link to one answer puts that answer first. Other Stack Exchange sites and `ru.stackoverflow.com` work the same way.

No API key is needed, but Stack Exchange limits the requests per day for each address. When the limit is reached, eye says so and keeps the search snippet.

## YouTube and Reddit

```sh
eye "python asyncio" -s youtube -n 3
eye yt:rfscVS0vtbw -f functions -b 300
eye "python" -s reddit
eye r:Python --links
```

YouTube watch, short, embed and youtu.be URLs are supported. When the public page advertises an accessible timed text track, eye displays timestamped captions. Otherwise it returns `youtube-info` with title, author and available description. No media downloads, account cookies or sign-in. The description is not a transcript.

Reddit thread URLs use the public JSON response to read the post and top-level comments. A blocked thread produces an error. The `r:NAME` shortcut and Reddit search may send the subreddit name or query to Hacker News on failure. Results marked `reddit-index` or `subreddit-index` are indexed links, which may be old. They contain no retrieved Reddit comments. Use a direct Reddit URL to skip the index fallback.

## Optional features

The Windows [full build](https://github.com/felixpauls487-del/eye/releases/latest/download/eye-full.exe) includes the Python dependencies. The smaller eye.exe omits them. When installing from Python, select the extras you need.

```sh
uv tool install --reinstall "eye-web-cli[ocr,render]"
```

**Scans.** Use `eye --file scan.pdf --ocr eng+rus --pages 1-3` or supply a direct PDF URL. The OCR language can be `eng`, `rus` or `eng+rus`. Scans stay local. The first run downloads the selected [Tesseract language models](https://github.com/tesseract-ocr/tessdata_fast) and checks their SHA-256 hashes. To use installed models instead, set `TESSDATA_PREFIX` to their directory. OCR accepts up to ten pages per read, 4 MiB input, and can misread numbers or symbols. Some platforms require native Tesseract and Leptonica development libraries to install tesserocr.

**JavaScript.** Use `eye https://example.org --render` on a trusted public HTML URL. The reader uses a fresh headless browser context with no personal browser profile. It supplies a limited set of same-origin GET resources through the HTTP reader, blocks service workers and WebSockets and waits for network idle. It can miss content from external domains or sites that never settle. It cannot sign in, solve challenges or access paywalled content. Windows uses Edge when the matching Chromium install is absent. On other platforms install Chromium for the same Playwright version with `uvx --from playwright playwright install chromium`.

These features run only when requested. They are unavailable to MCP tools.
