# How much context does eye save?

We ran 14 live cases twice on 2026-12-28 UTC with v0.7.5. The counts and anchor checks matched across both runs. There were no manual token budgets, and every case except the list of search results had a focus phrase. The set is small and weighted toward developer documentation. Run it again from a checkout with eye installed.

```sh
python examples/benchmark.py
```

## v0.7.5, 2026-12-28

| Page | Full | eye | Saved | Anchor kept |
| --- | ---: | ---: | ---: | :---: |
| Short page | 41 | 41 | 0.0% | yes |
| Python JSON | 5,837 | 681 | 88.3% | yes |
| Python asyncio | 10,626 | 1,168 | 89.0% | yes |
| SQLite | 2,922 | 710 | 75.7% | yes |
| RTK README | 3,642 | 896 | 75.4% | yes |
| Agent Reach README | 4,513 | 355 | 92.1% | yes |
| Rust Book | 3,140 | 768 | 75.5% | yes |
| Search, Russian results | 477 | 477 | 0.0% | yes |
| Search, two pages read | 10,756 | 1,170 | 89.1% | yes |
| Git Book, Russian | 4,421 | 1,092 | 75.3% | yes |
| Wikipedia, Russian | 13,751 | 1,183 | 91.4% | yes |
| Python asyncio, other form | 10,626 | 1,175 | 88.9% | yes |
| Git Book, other form | 4,421 | 1,090 | 75.3% | yes |
| Wikipedia, other form | 13,751 | 1,005 | 92.7% | yes |
| **Total** | **88,924** | **11,811** | **86.7%** | **14/14** |

| Version | Full | eye | Anchors kept |
| --- | ---: | ---: | ---: |
| v0.6.0 | 88,480 | 13,286 | 12/14 |
| v0.6.1 | 88,480 | 13,283 | 14/14 |
| v0.7.0 | 88,924 | 11,987 | 14/14 |
| v0.7.5 | 88,924 | 11,811 | 14/14 |

- v0.7.5 splits long paragraphs, so a match brings fewer other sentences with it.
- v0.7.0 stops when nothing else matches the focus. This saves the most on "Python JSON" and "Agent Reach README". Pages where matching text fills the budget stay the same.
- **Full** is slightly higher, because v0.7.0 keeps text outside paragraphs that earlier versions dropped.
- The first seven rows are the original set: 30,721 tokens before and 4,619 after (85.0%). On 2026-12-24 v0.1.0 and v0.2.0 both gave 30,635 and 5,874 (80.8%).
- A list of search results is short, so eye returns it whole and saves nothing.
- In the "other form" rows no focus word matches the passage exactly. v0.6.0 compared exact words and lost two of the three passages.

**Full** counts the text that `--full` would render from the same fetch, after extracting the main content and removing navigation. **eye** counts the actual plain text including titles, URLs and newlines. Both use tiktoken's `cl100k_base`. The total is 1 − sum(after) / sum(before). Live content and availability vary. Failures are reported and excluded from the total. If a page no longer contains the anchor, that is reported as a failure, not a miss.

An anchor is a preselected substring such as `brew install` or `TaskGroup`. The [script](../examples/benchmark.py) contains the queries, source URLs, phrases and exact checks. This checks presence only. Excerpts can omit negations, qualifications and context. A human or model answering questions from these excerpts could still make mistakes.

## Does the answer survive?

Fewer tokens help only if the answer is still there. [Another script](../examples/answers.py) asks 53 pages one question each and looks for a known part of the answer. The questions are worded like those of a person, not like the page. The settings were chosen on half of them, and the other half confirmed the gain. Live run on 2026-12-28:

| Budget | Before | Now | Tokens per page |
| --- | ---: | ---: | ---: |
| automatic | 41 of 53 | 47 of 53 | 1,055 |
| 700 | 43 of 53 | 45 of 53 | 669 |
| 300 | 31 of 53 | 36 of 53 | 291 |

Long paragraphs now compete as groups of two or three sentences, a heading counts for the text below it, and short pages are no longer cut below 600 tokens. Words such as "what" no longer count as the subject, and a question like "what is X" prefers the passage that defines it. Most of the remaining misses use other words than the page: "send cookies" does not find `Access-Control-Allow-Credentials`. Ask with the terms of the page, or raise the budget.

## Selection

1. Extract paragraphs, lists, code and tables. Normalize whitespace outside code.
2. For an ordinary read, target 25% of the extracted token count, with a floor of 600 tokens, or 256 per document, and a ceiling of 1,200 tokens for the batch. Keep small inputs intact. The bundled demo uses a fixed budget of 42.
3. Deduplicate passages while compacting, split long paragraphs after their sentences, prioritize matching terms, their other word forms at a lower weight, terms in the heading above, exact phrases, early content, and relevant code, then restore source order. A match in the caption of a picture counts half. A long first passage can be clipped around a match. With a focus, eye stops when the matching passages run out. It adds only their context: the line above, the text or code below, and the section under a matching heading. If nothing matches, it selects as it does without a focus.
4. Count the final text again. An explicit `--budget` applies to the whole batch. It is a limit, not a target, so an answer can be much shorter. Very small budgets can omit sources or fail if even one citation and excerpt cannot fit.

The percentage measures the change in document tokens. It does not predict total conversation cost, network traffic or the behavior of a different tokenizer. In JSON mode the budget covers the `text` field only. Pass that field to your model.
