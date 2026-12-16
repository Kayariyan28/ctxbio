# Claim extraction benchmark · Evidence Inference 2.0

**What it measures.** Two questions decide whether model-drafted claims can be used:

1. **Does the model read the result correctly?** This is scored against doctors' labels.
2. **Does the verifier stop fabricated numbers, and does it accept genuine text?**

[Results](results.json) · [Script](evaluate.py)

## Gold standard

[Evidence Inference 2.0](https://github.com/jayded/evidence-inference) (DeYoung
et al., 2020) asks doctors which way a trial outcome went for a given intervention,
comparator and outcome. The three labels are significantly increased, significantly
decreased and no significant difference. Each doctor also marks the supporting
evidence. This benchmark uses the test split only. It keeps prompts that two or more
doctors answered with validated labels, that every one of them labelled the same
way, and whose evidence lies in the abstract.

| Gold set | Count |
|---|---:|
| Test prompts with two or more validated annotators | 1,013 |
| All annotators agree | 1,010 (99.7%) |
| Evidence in the abstract | 566 |
| Evidence found in the abstract retrieved from Europe PMC | **529** |

The 99.7% agreement applies to labels a second reviewer had already marked valid.
It is not raw agreement between independent annotators.

## Results (16 December 2026)

### Verifier on real text, no model

| Check | Result |
|---|---:|
| Doctor-marked evidence quotes accepted as verbatim | 825 / 835 (98.8%) |
| Numbers printed in those quotes accepted as present in the abstract | 3,177 / 3,182 (99.84%) |
| Decimals changed in their last digit, caught as absent | 2,158 / 2,258 (95.6%) |

The quotes that still fail differ in wording between the full text and the abstract.
A changed number goes uncaught only when the new value is printed elsewhere in
the same abstract. Number matching cannot catch that.

Building this benchmark found two bugs before release:

- Cleaning markup with `<[^>]+>` deleted text after a literal `<`. In
  "p < 0.001), IL 8 …", everything up to the next `>` was removed.
  `ctxbio.sources.clean_abstract` now removes only real tags.
- PubMed prints ± as `+/-` and ° as `degrees`. The quote check now treats each pair
  as the same text and ignores whitespace. All other characters must match.

### Reading the result

| Method | Items | Answered | Accuracy | Accuracy when answered | Macro-F1 |
|---|---:|---:|---:|---:|---:|
| Deterministic rules (no model) | 529 | 276 | 42.7% | 81.9% | 0.557 |
| `claude-opus-5-5` drafts + verification | not run | — | — | — | — |

The rules show that keyword matching answers only about half the questions.
That is why drafting needs a model, and why every model draft needs checking.

**The model row has not been run yet.** The session that built this had no Anthropic
credentials. To fill it in, about 530 short requests, run:

```bash
python -m pip install "ctxbio[extract]"
ant auth login                      # or set ANTHROPIC_API_KEY
python benchmarks/extraction/evaluate.py --data DIR --limit 1000 --model
```

This writes accuracy for all drafts and for verified drafts only. It also writes the
verification pass rate, the count of drafts that passed verification yet carried a
wrong label (`wrong_but_verified`), and the problems found. Raw model output is
cached in DIR, so scoring can be repeated without new requests.

## Limitations

- Labels cover direction and significance, not every field of a claim. Population
  and limitations are reviewed by a researcher before any agent sees a claim.
- A verified draft can still pick the wrong comparison when an abstract reports
  several. That is why the focus (intervention, comparator, outcome) is passed in.
- All papers are randomized trials from PubMed Central.
