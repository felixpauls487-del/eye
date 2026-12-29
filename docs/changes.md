# Read only the changes

Run the same command whenever you revisit a source.

```sh
eye https://docs.python.org/3/whatsnew/3.14.html --changes --stats
eye --file pricing.txt --changes --json
```

Each input has its own baseline. On the first read, eye returns a normal excerpt and saves the **full extracted text** locally. Later reads display additions and removals. If nothing changed, you get a source header and `No changes`. There is no background polling.

## Try the three-read demo

From a checkout with eye installed, run `python examples/changes.py`. The script creates a temporary document, changes a single line and reads it again unchanged. The second run returns the following text.

```diff
[1] pricing.txt · changes
pricing.txt
1 added · 1 removed
− The default limit is 50.
+ The default limit is 100.
```

The example uses 34 tokens for that update compared to 498 for the full document. This is a synthetic example. A long deletion can make a diff larger than the new document.

## Rules

- Use one direct URL, shortcut or local file at a time. You can combine the option with selected PDF pages, OCR or rendering. Search queries, stdin, interactive sessions and link listings cannot serve as baselines.
- Title and passage comparisons ignore moves and whitespace differences. Duplicate counts matter. Rearranging steps or changing indentation alone does not appear in the comparison. Use a file diff for exact source code changes.
- A replacement shows up as one removed and one added block. The default change budget is 1,200 tokens. Focus terms move matching changes up. When the report cannot show every block intact, eye tells you how many are missing and keeps the previous baseline. Repeat with `--full` to review all changes and advance it.
- JSON adds `stats.change` (baseline, changed or unchanged), `added`, `removed` and, after the first read, `omitted_changes`. The savings comparison uses the current full text, including its citation.
- When a page suddenly has almost no text, such as a robot check, eye reports an error and keeps the snapshot. If the page really is that short now, delete the file named in the message.
- Eye replaces the snapshot only after writing and flushing the complete report. If output fails or the replacement fails, the previous snapshot remains available for retry. Check the exit code even if you received JSON. A late failure returns 1 and writes a diagnostic to stderr. Avoid concurrent writes to the same snapshot.

## Copies of pages

A page that was read in the last 30 minutes comes from a copy on your disk. This makes a second read with another focus instant and saves requests to sites with daily limits, such as Stack Overflow. Search results are copied too, and for ten minutes eye remembers that DuckDuckGo did not answer.

- Comparisons, **Reload** in the desktop, the MCP tool `eye_changes` and the terminal reader always read the live page.
- `--fresh` reads live pages for one command. `EYE_CACHE=0` turns the copies off.
- The copies are in the folder `pages` next to the snapshots, at most 50 MB. Copies older than 30 minutes are never used and are deleted with the next read. The desktop shows their size in Settings and can delete them.

## Local storage

Snapshots contain plaintext extracted content, named by a hash of the input and read options. Use this feature only with documents you want to retain. The default folder is `%LOCALAPPDATA%\eye\snapshots` on Windows or `~/.local/state/eye/snapshots` on other platforms. Set `EYE_STATE_DIR` to choose a different parent. Removing a snapshot resets that baseline. Ordinary reads do not create snapshots.

The MCP tool `eye_changes` keeps independent in-memory baselines for up to eight inputs. It has no access to these files. For large comparisons, [follow the cursor and confirm the final page](agents.md#reading-large-changes).
