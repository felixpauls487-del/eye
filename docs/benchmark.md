# How much context does eye save?

We ran 14 live cases twice on 2026-12-27 UTC with v0.6.0. The counts and anchor checks matched across both runs. There were no manual token budgets, and every case except the list of search results had a focus phrase. The set is small and weighted toward developer documentation. Run it again from a checkout with eye installed.

```sh
python examples/benchmark.py
```

## v0.6.0, 2026-12-27

| Page | Full | eye | Saved | Anchor kept |
| --- | ---: | ---: | ---: | :---: |
| Short page | 41 | 41 | 0.0% | yes |
| Python JSON | 5,837 | 1,182 | 79.7% | yes |
| Python asyncio | 10,626 | 1,176 | 88.9% | yes |
| SQLite | 2,908 | 711 | 75.6% | yes |
| RTK README | 3,638 | 894 | 75.4% | yes |
| Agent Reach README | 4,477 | 1,108 | 75.3% | yes |
| Rust Book | 3,140 | 769 | 75.5% | yes |
| Search, Russian results | 477 | 477 | 0.0% | yes |
| Search, two pages read | 10,680 | 1,186 | 88.9% | yes |
| Git Book, Russian | 4,421 | 1,096 | 75.2% | yes |
| Wikipedia, Russian | 13,594 | 1,185 | 91.3% | yes |
| Python asyncio, other form | 10,626 | 1,181 | 88.9% | no |
| Git Book, other form | 4,421 | 1,095 | 75.2% | no |
| Wikipedia, other form | 13,594 | 1,185 | 91.3% | yes |
| **Total** | **88,480** | **13,286** | **85.0%** | **12/14** |

The first seven rows are the original set. They total 30,667 tokens before and 5,881 after (80.8%, 7/7). On 2026-12-24 v0.1.0 and v0.2.0 both gave 30,635 and 5,874 (80.8%, 7/7). Only the SQLite row differs, up from 2,876 and 704. We did not check whether the page or the extraction changed.

The new rows cover two searches, two Russian pages, and three focus phrases in another word form:

- A list of search results is short, so eye returns it whole and saves nothing.
- In the "other form" rows no focus word matches the passage exactly. Focus compares exact words, so "shielding tasks" missed "wrap it in shield()", and "отменить индексацию" missed "отменим индексирование".
- "утечками" kept its passage about "утечка", but not because of the focus. eye found no match for that word and fell back to its general ranking.

**Full** counts the text that `--full` would render from the same fetch, after extracting the main content and removing navigation. **eye** counts the actual plain text including titles, URLs and newlines. Both use tiktoken's `cl100k_base`. The total is 1 − sum(after) / sum(before). Live content and availability vary. Failures are reported and excluded from the total. If a page no longer contains the anchor, that is reported as a failure, not a miss.

An anchor is a preselected substring such as `brew install` or `TaskGroup`. The [script](../examples/benchmark.py) contains the queries, source URLs, phrases and exact checks. This checks presence only. Excerpts can omit negations, qualifications and context. A human or model answering questions from these excerpts could still make mistakes.

## Selection

1. Extract paragraphs, lists, code and tables. Normalize whitespace outside code.
2. For an ordinary read, target 25% of the extracted token count, with a floor of 256 tokens per document and a ceiling of 1,200 tokens for the batch. Keep small inputs intact. The bundled demo uses a fixed budget of 42.
3. Deduplicate passages while compacting, prioritize matching terms, exact phrases, early content, and relevant code, then restore source order. A long first passage can be clipped around a match.
4. Count the final text again. An explicit `--budget` applies to the whole batch. Very small budgets can omit sources or fail if even one citation and excerpt cannot fit.

The percentage measures the change in document tokens. It does not predict total conversation cost, network traffic or the behavior of a different tokenizer. In JSON mode the budget covers the `text` field only. Pass that field to your model.
