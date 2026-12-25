# Sources and optional readers

## Public search

| Source | What it returns |
| --- | --- |
| `auto` | DuckDuckGo HTML first. If empty or unavailable, Wikipedia, GitHub, Hacker News and Wiby in parallel |
| `web` | DuckDuckGo HTML only |
| `wiby` | Independent web pages indexed by Wiby |
| `news` | Google News RSS headlines with aggregator links |
| `wiki` | Wikipedia in Russian for Cyrillic queries and English otherwise |
| `github` | Public repositories with star counts |
| `hn` | Hacker News stories via Algolia |
| `stack` | Stack Overflow questions |
| `papers` | Crossref publication metadata |
| `youtube` | Video links, channel and length when available |
| `reddit` | Public posts, falling back to links previously indexed by Hacker News on provider errors |
| `all` | The ten keyless sources, interleaved and deduplicated. Use `-n 10` for maximum coverage |
| `brave` | Brave Search API with your own `BRAVE_SEARCH_API_KEY` (CLI only, provider billing applies) |

Queries are sent to the named providers. Use a specific source to limit where they go. Public services can be slow, rate-limited or unavailable. Aggregator links may lead to a consent page. A failed `--open` retains its search snippet and adds a warning.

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
uv tool install --reinstall "eye-web-cli[ocr,render] @ https://github.com/felixpauls487-del/eye/archive/refs/tags/v0.5.1.zip"
```

**Scans.** Use `eye --file scan.pdf --ocr eng+rus --pages 1-3` or supply a direct PDF URL. The OCR language can be `eng`, `rus` or `eng+rus`. Scans stay local. The first run downloads the selected [Tesseract language models](https://github.com/tesseract-ocr/tessdata_fast) and checks their SHA-256 hashes. To use installed models instead, set `TESSDATA_PREFIX` to their directory. OCR accepts up to ten pages per read, 4 MiB input, and can misread numbers or symbols. Some platforms require native Tesseract and Leptonica development libraries to install tesserocr.

**JavaScript.** Use `eye https://example.org --render` on a trusted public HTML URL. The reader uses a fresh headless browser context with no personal browser profile. It supplies a limited set of same-origin GET resources through the HTTP reader, blocks service workers and WebSockets and waits for network idle. It can miss content from external domains or sites that never settle. It cannot sign in, solve challenges or access paywalled content. Windows uses Edge when the matching Chromium install is absent. On other platforms install Chromium for the same Playwright version with `uvx --from playwright playwright install chromium`.

These features run only when requested. They are unavailable to MCP tools.
