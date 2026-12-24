# Changelog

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
