# How much context does eye save?

We ran the same seven live pages on 2026-12-24 UTC with v0.1.0 and v0.2.0. The counts and anchor checks matched across both runs. We used a focus phrase per page and no manual token budgets. The set is small and weighted toward developer documentation. Run it again from a checkout with eye installed.

```sh
python examples/benchmark.py
```

| Page | Full | eye | Saved | Anchor kept |
| --- | ---: | ---: | ---: | :---: |
| Short page | 41 | 41 | 0.0% | yes |
| Python JSON | 5,837 | 1,182 | 79.7% | yes |
| Python asyncio | 10,626 | 1,176 | 88.9% | yes |
| SQLite | 2,876 | 704 | 75.5% | yes |
| RTK README | 3,638 | 894 | 75.4% | yes |
| Agent Reach README | 4,477 | 1,108 | 75.3% | yes |
| Rust Book | 3,140 | 769 | 75.5% | yes |
| **Total** | **30,635** | **5,874** | **80.8%** | **7/7** |

**Full** counts the text that `--full` would render from the same fetch, after extracting the main content and removing navigation. **eye** counts the actual plain text including titles, URLs and newlines. Both use tiktoken's `cl100k_base`. The total is 1 − sum(after) / sum(before). Live content and availability vary. Failures are reported and excluded from the total.

An anchor is a preselected substring such as `brew install` or `TaskGroup`. The [script](../examples/benchmark.py) contains the source URLs, phrases and exact checks. This checks presence only. Excerpts can omit negations, qualifications and context. A human or model answering questions from these excerpts could still make mistakes.

## Selection

1. Extract paragraphs, lists, code and tables. Normalize whitespace outside code.
2. For an ordinary read, target 25% of the extracted token count, with a floor of 256 tokens per document and a ceiling of 1,200 tokens for the batch. Keep small inputs intact. The bundled demo uses a fixed budget of 42.
3. Deduplicate passages while compacting, prioritize matching terms, exact phrases, early content, and relevant code, then restore source order. A long first passage can be clipped around a match.
4. Count the final text again. An explicit `--budget` applies to the whole batch. Very small budgets can omit sources or fail if even one citation and excerpt cannot fit.

The percentage measures the change in document tokens. It does not predict total conversation cost, network traffic or the behavior of a different tokenizer. In JSON mode the budget covers the `text` field only. Pass that field to your model.
