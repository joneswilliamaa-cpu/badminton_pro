# Step 9 — B-10 versus B-5 comparison

Generated 2026-09-16T17:00:55. **Final status: `PROVISIONAL_COMPARISON`**

## Executive summary

The two runs share their protocol exactly: same seed, same 58 matches assigned
to the same partitions, same label policy, same candidates, same selection rule.
They were nevertheless scored on **different test populations** — B-10 rejects
strokes with no preceding stroke, so its test partition is 17838 rows against
B-5's 19988. B-10's set is a strict subset of B-5's.

So the as-run headline figures are not like-for-like. To settle it, B-5's saved
checkpoint was re-scored on B-10's exact test samples — inference only, nothing
retrained:

| run | samples | accuracy | balanced acc | macro-F1 | weighted-F1 |
|---|---:|---:|---:|---:|---:|
| B10 | 17838 | 0.6019 | 0.4595 | **0.4229** | 0.6194 |
| B5_as_run | 19988 | 0.2942 | 0.2445 | **0.2039** | 0.3144 |
| B5_paired | 17838 | 0.2974 | 0.2441 | **0.2037** | 0.3159 |

**The population difference accounts for almost none of the gap.** On the
shared 17838 samples B-5 scores 0.2037 macro-F1 against 0.2039 as-run, a difference
of -0.0002. The distance from B-10's 0.4229 is therefore a FEATURE effect, not an
artefact of the two runs having scored different strokes.

## Protocol audit

| field | result |
|---|---|
| fields compared | 10 |
| mismatches | **none** |
| matches assigned | {'B10': 58, 'B5': 58} |
| assigned differently | **0** |
| seed | 20260916 |
| connected components | {'B10': 2, 'B5': 2} |
| train/test player-disjoint | {'B10': True, 'B5': True} |

## Label-policy audit

| field | result |
|---|---|
| policy file | `reports/label_review/shuttleset22_label_decisions.json` |
| policy sha256 | `be83b5f24251d1df3c0b3fde145bb20a` |
| same policy file | True |
| class count | {'B10': 18, 'B5': 18} |
| class names identical | True |
| class ORDER identical | True |
| excluded by policy | {'B10': 1078, 'B5': 1078} |
| serve classes absent | {'B10': ['發短球', '發長球'], 'B5': ['發短球', '發長球']} |
| serve handling identical | True |

Recorded decisions: `過度切球` → KEEP_AS_ITS_OWN_CLASS, `未知球種` → EXCLUDE_FROM_TRAINING

## Population audit

```
test samples      {'B10': 17838, 'B5': 19988}
shared            17838
only in B10       0
only in B5        2150
B10 ⊂ B5          True
```

Both runs assign the same matches to the same partitions. They differ only in which ROWS survive feature construction: the motion features need a preceding stroke and a landing coordinate, so B-10 rejects rows B-5 keeps.

## Feature-definition validation

| run | strategy | features | schema version | needs predecessor | forbidden |
|---|---|---:|---|---|---|
| B10 | OPTION_B_10_FEATURE | 10 | `shuttleset22_option_b_10/1` | True | none |
| B5 | OPTION_B_5_FEATURE | 5 | `shuttleset22_option_b_5/1` | False | none |

B-5's features are a strict subset of B-10's (True) and the two lists are not the
same (True), so B-5 did not inherit B-10's hardcoded list. Each run's stored
vectors carry exactly the keys its strategy declares.

## Per-class metrics

Same class order for both, taken from the class map. Zero-support classes are
listed, not hidden.

| class | B10 support | B10 F1 | B5 paired support | B5 paired F1 | Δ F1 |
|---|---:|---:|---:|---:|---:|
| `切球` | 1886 | 0.544 | 1886 | 0.212 | -0.332 |
| `勾球` | 224 | 0.460 | 224 | 0.098 | -0.362 |
| `小平球` | 6 | 0.000 | 6 | 0.000 | +0.000 |
| `平球` | 204 | 0.241 | 204 | 0.112 | -0.130 |
| `後場抽平球` | 294 | 0.236 | 294 | 0.129 | -0.107 |
| `挑球` | 3204 | 0.740 | 3204 | 0.514 | -0.226 |
| `推球` | 948 | 0.356 | 948 | 0.220 | -0.136 |
| `撲球` | 239 | 0.269 | 239 | 0.094 | -0.175 |
| `擋小球` | 2098 | 0.823 | 2098 | 0.542 | -0.282 |
| `放小球` | 2776 | 0.841 | 2776 | 0.276 | -0.564 |
| `殺球` | 1362 | 0.400 | 1362 | 0.303 | -0.096 |
| `發短球` | 0 | — | 0 | — | zero support |
| `發長球` | 0 | — | 0 | — | zero support |
| `過度切球` | 438 | 0.294 | 438 | 0.152 | -0.142 |
| `長球` | 2818 | 0.685 | 2818 | 0.249 | -0.436 |
| `防守回抽` | 195 | 0.190 | 195 | 0.102 | -0.089 |
| `防守回挑` | 265 | 0.452 | 265 | 0.091 | -0.361 |
| `點扣` | 881 | 0.236 | 881 | 0.167 | -0.069 |

## Confusion matrices

Raw counts, same class order, written only inside the Step 9 directory:

- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b10.csv`
- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b5_as_run.csv`
- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b10_normalised.csv`
- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b5_as_run_normalised.csv`
- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b5_paired.csv`
- `artifacts\shuttleset22\comparison\step9\confusion_matrix_b5_paired_normalised.csv`

## Partition-leakage audit

| run | sample overlap | match overlap | rally overlap | player train/val |
|---|---|---|---|---|
| B10 | 0 | 0 | 0 | 7 |
| B5 | 0 | 0 | 0 | 7 |

No sample, match or rally appears in two partitions in either run. The 7 players
shared between TRAIN and VALIDATION are the known two-component limitation; TEST
shares no player with either, which is what makes the test figures unseen-player.

## Label-integrity audit

| run | rows | repeated ids | conflicting labels | unknown classes | empty |
|---|---:|---:|---:|---|---:|
| B10 | 41762 | 0 | 0 | none | 0 |
| B5 | 46542 | 0 | 0 | none | 0 |

## Training/inference feature consistency

The stored vectors were rebuilt from the raw corpus and compared value by value.
If the adapter produced different numbers today, every metric in the run would
describe a feature space that no longer exists.

| run | rows compared | value mismatches | not reproducible | identical |
|---|---:|---:|---:|---|
| B10 | 17838 | 0 | 0 | **True** |
| B5 | 19988 | 0 | 0 | **True** |

## Missing evidence

Neither original run wrote a predictions file. Step 9 regenerated per-sample
predictions by inference from the saved checkpoints and stored them under its
own directory — they are **new evidence produced here**, not artifacts recovered
from the runs, and the report says so rather than presenting them as original.

## Reproducibility and checksums

16 artifacts hashed per run; every required artifact present for both.
Missing: B10 none, B5 none.
Full sha256 list is in the JSON report.

## Badminton-task validity

**What this measures.** Stroke-type classification over 16 of the corpus's 18
labels, scored on a player-disjoint test partition — no player in test appears
in training, so the figures are unseen-player.

**What it does not cover.** Neither strategy represents the two serve classes:
ShuttleSet22 records no hit coordinate for any serve, so `發短球` (3,054) and
`發長球` (1,029) have zero usable rows under B-10 and under B-5 alike. A system
built on either cannot recognise a serve, and a rally always begins with one.

**Imbalance.** The corpus runs about 356:1 largest to smallest. Macro-F1 gives
the 6-sample `小平球` the same weight as the 3,204-sample `挑球`, so it is the
honest headline here and it is far below accuracy for both runs — that gap is
the imbalance showing, not a defect.

**Suitability.** Research comparison only. Neither result is at a level that
would support a coaching dashboard: B-10's 0.4229 unseen-player macro-F1 means
most rare classes are scored poorly, and the serve gap is disqualifying for any
product that reports on rallies.

## Limitations

- The test populations differ; the paired figures are the comparable ones.
- B-5's run was executed before it was authorised (recorded honestly in the
  session that produced it) and is treated as PROVISIONAL here.
- The split is this project's own, not ShuttleSet22's published benchmark
  partition, which was unavailable at the fetched paths.
- Validation shares players with training; only the test split is player-disjoint.

## Test commands and results

```bash
python scripts/run_step9_comparison.py
python scripts/run_tests.py step9_comparison
python scripts/run_tests.py step9_comparison b5_comparison_execution \
    b5_comparison_config comparison_scope phase1_gate bfmd_training \
    stroke_governance shuttleset domain_review_approval
```

Results are reported in the session that generated this file; the suite is not
re-run by the report writer, so no result here is asserted without having been
observed.

## Final status

```
PROVISIONAL_COMPARISON
```

- the two runs scored different test populations ({'B10': 17838, 'B5': 19988}); the as-run headline figures are not like-for-like and a paired evaluation on the 17838 shared samples is reported alongside them

**No strategy was promoted.** The official strategy remains
`OPTION_B_10_FEATURE`; this report compares and does not choose.
