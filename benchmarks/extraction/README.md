# Claim extraction benchmark · Evidence Inference 2.0

**Result.** A local 4-billion-parameter open-weights model (`qwen3:4b`) read 80.7%
of doctor-labelled trial results correctly, against 42.7% for keyword rules. The
verifier blocked every draft with a number not printed in the abstract (26% of
drafts). It cannot tell a correct reading from a wrong one, so a researcher still
reviews each claim.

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

| Method | Runs where | Items | Accuracy | Macro-F1 |
|---|---|---:|---:|---:|
| Deterministic rules (no model) | Local | 529 | 42.7% (answers only 276) | 0.557 |
| `qwen3:4b` through Ollama, thinking off (default backend) | Local, 4B open weights | 529 | **80.7%** (427 / 529) | **0.805** |
| `claude-opus-5-5` (optional backend) | Anthropic API | not run | — | — |

The doctors agree on 99.7% of these items, so 80.7% is well below human level.
The local model answered every item without a schema or backend error. It took
about 35 s per item with four concurrent requests on an Apple-silicon laptop
with 48 GB of memory.

**What verification does and does not do.** Splitting the `qwen3:4b` drafts by the
verifier's decision:

| | Label correct | Label wrong | Accuracy |
|---|---:|---:|---:|
| Passed verification (336) | 267 | 69 | 79.5% |
| Rejected (193) | 160 | 33 | 82.9% |

- **Numbers.** 138 drafts (26%) contained a number not printed in the abstract,
  usually a sample size the model added up itself despite the instruction not
  to calculate. The verifier stopped all of them, so none of those numbers can
  reach a claim or a pooled estimate.
- **Reading.** Verification does not catch a misread direction or significance.
  The two groups are about equally accurate. The wrong labels were 42
  increased/decreased swaps, often where an outcome is a reduction, such as a pain
  score. A further 49 significant results were called non-significant, and 11
  the other way round.

That is why every draft is stored as `unreviewed` and local-only. A model makes
the first pass over hundreds of abstracts. A researcher confirms the direction
and significance before any agent sees a claim.

Errors that verification caught, by type: sample size not printed (114),
direction contradicting the point estimate (34), confidence limits not printed
(64), point estimate not printed (22), quote not verbatim (21), estimate outside
its interval (16), significance contradicting the interval (19), ages (20).

Reproduce the local row with no account and no cost:

```bash
ollama pull qwen3:4b
python benchmarks/extraction/evaluate.py --data DIR --limit 1000 --model --workers 4
```

Other backends add their own row to `results.json`: `--backend openai --base-url
URL --model-name NAME` for llama.cpp, LM Studio, vLLM or a hosted API, and
`--backend claude` with `ctxbio[claude]` and an Anthropic sign-in. Drafts are
cached per backend and model in DIR, so scoring can be rerun without new requests.

## Limitations

- Labels cover direction and significance, not every field of a claim. Population
  and limitations are reviewed by a researcher before any agent sees a claim.
- A verified draft can still pick the wrong comparison when an abstract reports
  several. That is why the focus (intervention, comparator, outcome) is passed in.
- All papers are randomized trials from PubMed Central.
