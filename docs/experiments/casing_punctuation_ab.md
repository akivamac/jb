# Casing and punctuation A/B check + baseline run

Date: 2026-12-15

## Casing/punctuation A/B (`training/eval_casing_ab.py`)

Setup: 20 held-out one-turn questions per expert from
`data/experts/<expert>/<expert>_test.txt`; same question content prompted as:

- **cased** — first letter capitalized, terminal `?`/`.` added if missing
- **casual** — all lowercase and sentence punctuation (`, ? ! ; :` and non-token periods) removed

Metrics: reference-answer NLL (lower better) and keyword-F1 between the
generated reply (greedy `generate_fast`, `max_new=30`) and reference answer
(higher better).

| Expert | cased NLL | casual NLL | cased F1 | casual F1 |
|---|---:|---:|---:|---:|
| greeting | 6.55 | 6.63 | 0.091 | 0.072 |
| emotion | 9.42 | 9.46 | 0.041 | 0.024 |
| knowledge | 12.70 | 12.79 | 0.023 | 0.040 |
| coding | 14.73 | 14.82 | 0.020 | 0.057 |
| python | 9.45 | 9.46 | 0.013 | 0.038 |
| cot | 8.11 | 8.26 | 0.064 | 0.101 |
| horse | 10.04 | 10.09 | 0.052 | 0.053 |
| fish | 13.45 | 13.45 | 0.078 | 0.098 |
| reptiles | 10.05 | 10.04 | 0.078 | 0.079 |
| tree | 10.24 | 10.31 | 0.054 | 0.056 |
| **early5 avg** | **10.57** | **10.63** | **0.038** | **0.046** |
| later5 avg | 10.38 | 10.43 | 0.065 | 0.077 |

Notes: absolute scores are low because the current checkpoints are weak, so
this is directional only. NLL is essentially tied/slightly favors cased, while
generated-reply overlap favors casual prompts on 7/10 experts, including the
early experts `knowledge`, `coding`, and `python`. This supports the prompt-style
mismatch diagnosis for the early/Claude-era experts.

## Baseline eval run

- `python3 test_deep.py`: grand avg `0.535`; per-expert averages:
  greeting 0.597, emotion 0.566, knowledge 0.570, coding 0.549, cot 0.490,
  python 0.511, horse 0.532, fish 0.511, reptiles 0.525, tree 0.504
  (heuristic scorer; 12/12 "good" per expert).
- `python3 test_all.py`: script currently has prompts for 9 experts (tree
  omitted) and scores ~0.41–0.62 using its prose heuristic.
