# Opponent-feature ablation: the pre-registered analysis, implemented and tested on synthetic data

**Date:** 2026-10-26.

**Statuses (they coexist):**

| status | meaning |
|---|---|
| `ANALYSIS_IMPLEMENTED_SYNTHETIC_TESTS_PASS` | the analysis code exists and passes synthetic tests |
| `ABLATION_BLOCKED_NO_ELIGIBLE_EVALUATION_SET` | no eligible singles set exists |
| `ABLATION_BLOCKED_RESEARCH_USE_UNRESOLVED` | the checkpoint's research use is not decided |

Passing synthetic tests does **not** authorise a real ablation. Nothing was run on the real checkpoint or on any real video.

## 1. What was missing, and what now exists

`compare_opponent_masking()` returned macro-F1 and accuracy per condition and nothing more. The new module `src/eval/ablation_analysis.py` (`ablation_analysis/1`) adds:

- per-class precision, recall and F1 in a fixed class order;
- confusion matrices;
- the paired change and degradation;
- a paired bootstrap over **whole matches**, with per-class losses from the same replicates;
- the approved minimum-sample checks;
- the decision against the registered limits;
- explicit INVALID, BLOCKED and INCONCLUSIVE statuses.

`compare_opponent_masking()` calls it with its own predictions, only when every input is given: event ids, match ids, labels, declared classes and settings. Partial inputs raise an error. Without them, the output is unchanged.

The F1 formula now exists once. `_scores` uses `ablation_analysis.f1_from_counts`.

The module sits in the neutral evaluation package (`src/eval/`), not the doubles package. It is pure statistics, and that placement keeps the BST and doubles isolation scans intact without adding entries to their allow-lists.

## 2. Definitions (fixed before any result)

| quantity | definition |
|---|---|
| A, B | A: predictions with the opponent group as built; B: the same events with only that group blanked |
| class order | the checkpoint's class order, passed explicitly; used for confusion matrices and per-class results |
| declared classes | the classes the owner-approved mapping makes reportable. Events of other classes still count, as false positives when predicted as a declared class. |
| per-class F1 | 2TP / (2TP + FP + FN). **Undefined** (null) when the class has no ground-truth support; never replaced by 0 or 1. Precision is null without predictions of the class, recall null without support. |
| macro-F1 | the mean F1 over the **reported** classes; undefined if any of them is undefined |
| change | macro-F1(B) − macro-F1(A): negative means the ablation is worse. This is the configuration's "B minus A". |
| degradation | macro-F1(A) − macro-F1(B) = −change: positive means the ablation is worse. This is the acceptance rule's quantity. |
| per-class loss | F1_c(A) − F1_c(B) |
| bootstrap | **paired, whole matches**: each replicate draws as many matches as exist, with replacement, and takes every event of each drawn match, as often as it is drawn, under **both** conditions. Replicates use `numpy.random.default_rng(seed)`; seed and replicate count come from the configuration (20261026; 2,000). |
| interval | two-sided 95 % percentile interval (`numpy.percentile`, method `linear`). The interval of change is exactly the negated interval of degradation. |
| undefined replicates | a replicate in which a reported class has no support has undefined metrics. **Any** such replicate makes the result `INCONCLUSIVE`; no tolerance is assumed. |
| decision | `MEETS_PREREGISTERED_CRITERIA` only if the **upper** end of the degradation interval ≤ 0.05 **and** every reported class's point-estimate loss ≤ 0.10. Otherwise `FAILS_PREREGISTERED_CRITERIA`, listing each failed rule. Comparisons use values rounded to 12 decimals. |
| checks before scoring | `INVALID_INPUT` for: duplicated or mismatched event ids; mismatched match ids or labels between conditions; missing labels or matches; labels or predictions outside the class order; mismatched class order or lengths; any missing setting. `BLOCKED_INSUFFICIENT_SAMPLE` for fewer than 3 matches, or the low-support rule below. |

The registered values are used unchanged, read from `ablation_config.proposed.json` by `settings_from_config()`: 3 matches, 30 events per reported class, 0.05, 0.10, 2,000 replicates, seed 20261026.

## 3. A conflict in the registered protocol: owner decision required

What happens to a **declared** class that has fewer than 30 ground-truth events?

- **The configuration:** "classes below 30 events are listed, not scored", and the primary metric covers "classes meeting the minimum sample".
- **The brief:** "fewer than 30 events for a reported class" must **block** the result.

The implementation supports both behaviours: `low_support_policy` = `BLOCK` or `LIST_NOT_SCORE`. It has **no default**. With the setting absent, as `settings_from_config()` leaves it, the analysis returns `INVALID_INPUT` (`SETTING_MISSING:low_support_policy`). The registered configuration was not changed by the implementation.

**Owner decision (2026-10-26): `BLOCK`.** It is recorded in `ablation_config.proposed.json` under `minimum_sample.low_support_policy`, before any result existed, with a note that it resolves the earlier wording. The analysis code still takes the policy as an explicit setting, and a real run passes the recorded value.

## 4. Limitations

- **With only 3 matches** the whole-match bootstrap has just 10 distinct match multisets. The interval is coarse, and a class concentrated in one match makes replicates without support likely, which yields `INCONCLUSIVE`. That is the honest outcome, not a defect.
- **Per-class losses use the point estimate**, as registered. Per-class intervals are reported for information only.
- **The analysis measures sensitivity to the blanked features on the evaluated events.** It does not establish doubles generalisation, hitter attribution, label semantics, or end-to-end accuracy.

## 5. Tests

**`tests/test_ablation_analysis.py`, 18 tests, synthetic only** (also added to the regression runner's list). They cover:

- perfect predictions;
- identical imperfect predictions giving exactly zero degradation, with hand-computed F1;
- ablation worse and ablation better, with confusion matrices checked;
- zero predictions and zero support staying undefined, never 0 or 1;
- fewer than 3 matches;
- fewer than 30 events, under both policies, and none reaching 30;
- duplicated or mismatched ids;
- mismatched labels, class order, lengths, unknown classes, and missing or unknown policy;
- **whole-match resampling.** Every replicate is rebuilt independently from the drawn matches and must reproduce the interval exactly. An event-level bootstrap gives an interval less than two-thirds as wide, which the test demonstrates.
- reproducibility for one seed, and difference for another;
- passing and failing the macro limit;
- one class losing more than 0.10 while the macro limit holds;
- `INCONCLUSIVE` from replicates lacking support;
- the registered configuration's values;
- no file opened during an analysis, and no model, decoder or process code in the module;
- **the upper end deciding:** a small point estimate with an interval straddling 0.05 must fail.

**Adapter test 18 (integration):** the experiment feeds its own predictions, in the checkpoint's class order, to the analysis. It uses synthetic untrained weights, 90 windows and 3 matches. Partial inputs are refused, and the plain output is unchanged.

| check | result |
|---|---|
| analysis suite | 18/18 |
| adapter suite | 18/18 |
| BST, doubles, research, court-side, upstream suites | pass |
| analysis mutants | **14/14 killed**: event-level resampling, unpaired bootstrap, lower-end decision, sign flip, 90 % interval, undefined→0 for F1 and precision, undefined replicates skipped, minimum matches, BLOCK policy, per-class limit, label pairing, duplicate ids, policy default |
| safe-loader mutants (re-run) | 11/11 killed |
| restricted-video guard | 0 attempts |
| protected files | 59 unchanged; live fingerprint identical |
| guarded full regression | see §6 |

## 6. Regression

Guarded full regression `ablan21_RUN_20261026T035313`, compared with `loaderA20_RUN_20261026T015944`:

| measure | result |
|---|---|
| verdict | **VALID_PASS** |
| modules | 73 of 73 (one new: `tests/test_ablation_analysis.py`) |
| tests | 3,255 passed, up from 3,236: 18 new analysis tests and adapter test 18 |
| failures | 4 failed, the same pre-existing four (`test_bfmd_contact_recall`, `test_rally_segmentation`, `test_stroke_inference`, `test_stroke_model_training`) |
| new failures | **0** |
| restricted-video guard | 114 guarded processes, **0** attempts |

It is now `CURRENT_RUN`.

## 7. Files changed

Backups are in `outputs/stroke_classification/rollback/ablation_analysis_20261026/before/`.

| file | sha256 before → after |
|---|---|
| `src/stroke_doubles/four_player_stroke_adapter.py` | `5aa4ff09…` → `0199ae4a…` (optional analysis inputs; `_scores` uses the single F1 definition) |
| `tests/test_four_player_stroke_adapter.py` | `f1ede084…` → `534cca9a…` (test 18) |
| `scripts/contact_stroke_tests.py` | `ec96627d…` → `53d78700…` (one module added to the list; LF kept) |
| `src/eval/ablation_analysis.py` | new, `71503bf2…` |
| `tests/test_ablation_analysis.py` | new, `a5c9b44b…` |

Nothing changed in fingerprinted or frozen files, flags, rights records, the adapter switch (still disabled), Option B, or the registered acceptance and minimum-sample values.

## 8. Rollback

1. Copy the three backups over their files.
2. Delete `src/eval/ablation_analysis.py` and `tests/test_ablation_analysis.py`.
3. Point `CURRENT_RUN` back to `loaderA20_RUN_20261026T015944`, and copy that run's `test_results.json` to `outputs/contact_stroke/test_results.json`.
4. Optionally restore `ablation_config.proposed.json` from the same backup folder, which removes the recorded BLOCK policy and the implementation status.
