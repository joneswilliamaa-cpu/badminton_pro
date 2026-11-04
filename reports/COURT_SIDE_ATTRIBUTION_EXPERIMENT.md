# Court-side-aware hitter attribution: research experiment

**Version:** 1 (2026-10-23). **Label:** `DIAGNOSTIC_ONLY`. **Accuracy:** `NOT_EVALUATED`.

> **Higher coverage is not evidence of higher accuracy.** The candidate rule names a hitter in more places than the production rule. Whether those names are right is unknown: no eligible hitter ground truth exists for any doubles footage. The 270 anchors are shuttle-path turns, **not contacts**.

**What stayed untouched:**
- The production attribution function (`src/contact_events/doubles_attribution.py`) is unchanged, byte for byte.
- No production routing, threshold, feature flag or governance record changed.
- No video was opened, no detector or checkpoint loaded, and no label read.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged.

**Reproduce:** `python scripts/court_side_attribution_experiment.py` writes `outputs/court_side_attribution/experiment.json`.

## 1. Summary

| | value |
|---|---|
| original attribution reproduced from the stored diagnostics | **270 / 270 anchors, identical** (`ORIGINAL_REPRODUCED`) |
| original coverage | 35 / 270 = 0.130 |
| candidate coverage | 74 / 270 = 0.274 (`DIAGNOSTIC_ONLY`) |
| candidate assignments gained | **39** |
| original attributions lost | 0 |
| cases responsible | all 39 are anchors whose only refusal was the overlap, and where every overlapping player stands, measured, on the opposite half of a validated court |
| accuracy of original or candidate | **NOT_EVALUATED** |

## 2. Inputs

The inputs are the same as `scripts/upstream_evidence_audit.py`:
- the stored perception records of 21 BFMD doubles development rallies (7 matches), registered in the data-usage registry as `DEVELOPMENT` for read-only diagnostics;
- the data-usage refusal check (none overlaps a consumed final test or detector training);
- frame sizes from the dry run's stored geometry.

The records' video path is never read. BFMD footage is `LICENSE_BLOCKED`, so these records support diagnosis, never validation.

**Anchors.** These are label-free shuttle-path turns: observed shuttle points turning at least 45°, one per 5-frame tolerance.
- There are 270. Some are bounces, net touches or detection noise.
- The served detector's side is absent, so `SIDE_CONFLICT` cannot occur on an anchor.

**Original attribution.** At each anchor the unchanged `doubles_attribution` rule runs through `DoublesStrokePipeline.attribute_hitter`. The experiment compares its answers with the audit's stored output anchor by anchor: **270 of 270 match** (attribution and reasons).

## 3. Categorisation of the 270 anchors

| category | anchors | what it is |
|---|---|---|
| original attributed | 35 | a track was named; the candidate leaves it untouched |
| other failure reasons | 149 | 82 with no overlap refusal; 67 with the overlap **and** another reason (wrist-motion conflict, ambiguous nearest players, cold tracker, …). The candidate never acts on these |
| same-side overlap | 29 | the overlap is the only refusal, and at least one overlapping player is measured on the hitter's half. Kept |
| far-side overlap, validated court | 40 | the overlap is the only refusal; every overlapping player is measured on the opposite half of a validated court. 39 gained, 1 kept (an overlapping player had no visible wrist) |
| side uncertain or no valid court | 17 | the overlap is the only refusal, but a position is not usable: 13 because an overlapping player's box is Kalman-predicted, 4 because a player stands within the net margin. Kept |

The overlap-only anchors total 86 (29 + 40 + 17). The previous audit's coarse counterfactual estimated 52 gains. This rule is stricter (measured positions, net margin, track continuity, wrist evidence) and gains 39.

## 4. The candidate rule

`src/stroke_doubles/research_court_side_attribution.py` (`court_side_attribution_candidate/1`) reads the production rule's finished record. It never modifies that record; a runtime assertion and test 1 check this.

The candidate differs from the original **only when all** of the following hold:
1. The original is UNKNOWN, and its only reason is `OCCLUSION_OR_OVERLAP_AT_CONTACT`.
2. The contact's camera shot has a validated court (`court_policy` shot plan: `COURT_AVAILABLE`), with no quality flag.
3. The chosen hitter and every overlapping player have a **measured** position (`detected` or `recovered`, never Kalman-`predicted`) at every frame where their boxes touch. Each position must be finite, inside the court's extended bounds, and at least `side_margin` = 0.05 unit-court lengths (about 0.67 m) from the net line.
4. Each player stays on one half across those frames, and every overlapping player is on the half opposite the hitter. One same-half overlapping player keeps the refusal.
5. Every overlapping player's **wrist** was measured at the shuttle frames.
6. Neither the hitter's track nor any overlapping track breaks (a box jump or a duplicated id) within 2 frames of the contact.

When the candidate applies, it names the hitter the production rule had chosen before refusing (the nearest eligible wrist). It records why it differs, with full provenance:
- the court's shot, status, support and net source;
- every player's per-frame court position and provenance;
- the overlap frames and track continuity.

It gives no score.

**A defect found while testing the rule (condition 5).** The first version lacked condition 5. In a synthetic rally where the true near-court hitter's wrists were hidden, the production rule's nearest visible wrist became the far player's, and its only refusal was the overlap. The candidate then **named the far player**, the wrong hitter. An overlapping player without wrist evidence may be the real, occluded hitter, so condition 5 now keeps the refusal (test 5). On the development records it holds back 1 of the 40 far-side cases.

## 5. Results

### Coverage and reasons

| | original | candidate |
|---|---|---|
| coverage | 35 / 270 (0.130) | 74 / 270 (0.274) |
| `OCCLUSION_OR_OVERLAP_AT_CONTACT` | 153 | 114 |
| `NO_PLAYER_WITHIN_REACH` | 69 | 69 |
| `MOTION_EVIDENCE_CONFLICT` | 59 | 59 |
| `AMBIGUOUS_NEAREST_PLAYERS` | 48 | 48 |
| `TRACKER_COLD` / `NO_WRIST_AT_SHUTTLE_FRAMES` / `NO_PLAUSIBLE_PLAYER_IN_WINDOW` | 4 / 4 / 1 | 4 / 4 / 1 |

Only the overlap refusal moves, and only on the 39 gained anchors.

### By match

The gains are spread across all 7 matches.

| match | anchors | original | candidate | gained |
|---|---|---|---|---|
| 119e769e | 41 | 5 | 12 | 7 |
| 1d0a1311 | 34 | 5 | 7 | 2 |
| 62276bce | 38 | 6 | 12 | 6 |
| 69a410de | 18 | 0 | 6 | 6 |
| 6f7d7b55 | 38 | 8 | 12 | 4 |
| b91f16bb | 42 | 4 | 7 | 3 |
| bed74904 | 59 | 7 | 18 | 11 |

Per-match counts are small (18–59 anchors), and the matches differ. The pooled figure hides that spread.

### The 39 gained cases

Listed in `experiment.json` (`gained_cases`).

| property | value |
|---|---|
| hitter half | far 28, near 11 |
| overlapping players | one in 29 cases, two in 10 |
| a runner-up eligible wrist existed | 4 cases (margins 0.16–0.31); 35 had none |
| nearest wrist reach | median 0.28 box heights (all under the 0.6 limit) |
| closest approach to the net line | hitter 0.055, overlapping player 0.091 unit-court lengths (the margin is 0.05) |
| court support share of the shots involved | 1.0 in every case |

## 6. Sensitivity

| perturbation | candidate gains | what it shows |
|---|---|---|
| no court for any shot | **0** | the rule cannot act without validated geometry. One original answer also changes, because the production rule admits a track as a plausible player when it is flagged a player **or** stands in a validated court; original coverage stays 35 |
| court corners jittered, σ = 2 px (20 seeds) | 38–40 (mean 39.2); 38.9 of the 39 kept, 0.3 new | stable |
| σ = 5 px | 36–40 (mean 38.8); 38.5 kept, 0.3 new | stable |
| σ = 10 px | 36–40 (mean 38.7); 38.3 kept, 0.4 new | stable |
| σ = 20 px | 35–40 (mean 37.6); 37.0 kept, 0.6 new | mostly stable; the cases near the net margin flip |
| side margin 0.00 / 0.05 / 0.10 / 0.15 | 40 / 39 / 34 / 33 | about 6 gains depend on players 0.05–0.15 from the net line |
| court quality flags allowed | 39 | no involved court carried a flag |

No jittered court failed the plan's own quad rules, even at σ = 20 px. Jitter leaves the original answers unchanged in every run.

## 7. Uncertainties

1. **Accuracy is unknown.** The 39 names may be right or wrong. The synthetic wrist-hidden case shows the candidate *can* name the wrong player when evidence is missing; condition 5 covers that case, not every case.
2. **The anchors are not contacts.** Gains on anchors are not gains on contacts. On real contacts, the served detector's side would add a side check the anchors lack.
3. **The net line is the unit-court midline**, not a measured net. The margin absorbs small errors only.
4. **The court is validated by the plan's geometric rules, not against ground truth.** The jitter test shows robustness to corner noise, not to a systematically wrong court.
5. **Far-side hitters dominate the gains (28 of 39).**
   - A far player's box is small in the image, and near players' boxes reach up across it.
   - Image-space wrist reach for a small far box is coarse.
   - Whether the near player really did not hit is exactly what cannot be checked.
6. **The data is a small development sample** (21 rallies, 7 matches) from licence-blocked footage. It is suitable for diagnosis only.

## 8. Tests and checks

All tests are synthetic. None measures whether any hitter is right.

| check | result |
|---|---|
| `tests/test_court_side_attribution.py` (new) | **10 passed, 0 failed** |
| related modules (allow-lists updated) | `test_four_player_stroke_research` 18/18, `test_upstream_evidence_audit` 11/11, `test_doubles_stroke_classification` 35/35, `test_bst_stroke_classifier` 36/36, `test_four_player_stroke_adapter` 16/16, `test_four_player_event_adapter` 17/17, `test_four_player_training_readiness` 15/15 |
| mutation check (in memory; candidate module and experiment script) | **26 of 26 killed**. The first pass left 1 survivor (the gained-case filter, untested with mixed records); an assertion closed it |
| full regression `courtside15_RUN_20261023T112427` | 69 of 69 modules, **3,100 passed, 4 failed**. The 4 are the same pre-existing baseline failures as the previous record; 0 new failures |
| record check | `VALID_PASS`; release gate on this record `INTEGRATED_DISABLED`; `CURRENT_RUN` moved from `upstream14_RUN_20261022T184240` |

**What each test covers, mapped to the brief's list:**

| brief requirement | test |
|---|---|
| invalid or absent court geometry never lets the candidate bypass the overlap safeguard | 2: invalid court flags; a plan-rejected (flipped) court; a court removed from the context; a plan saying "unavailable" while a court object exists; a quality-flagged court |
| same-side overlap behaviour unchanged | 3, alone and together with a far-side player |
| far-side changes recorded as candidate-only | 1, with the original record identical before and after, the provenance and the difference reason |
| uncertain positions | 4: Kalman-predicted, near the net, absent, off the court, a side change |
| other reasons never overridden | 5: cold tracker, hidden hitter wrist, no shuttle, and five synthetic reason sets |
| track switches | 6: a hitter box jump; a duplicated id on the overlapping player |
| original outputs reproducible and unmodified | 7: two runs byte-identical, reproduction against a stored audit, a tampered audit reported `MISMATCH`, `doubles_attribution.py` hash and config unchanged, no assignment into it |
| no restricted video, detector model or ground-truth label read | 8: an audit hook (no video, checkpoint, dataset or annotation file opened; nothing written outside the output; no label or model module imported) |
| sensitivity to missing and noisy court geometry | 9 |
| no training and no production gate change | 10: release states, flags, isolation, banned words |

## 9. Protected files and release states

| check | before | after |
|---|---|---|
| `src/contact_events/doubles_attribution.py` (sha256) | `cead2b09f195…` | **byte-identical** |
| `outputs/upstream_evidence_audit/audit.json` (the stored original outputs) | `ebd359e5d190…` | **byte-identical** |
| `release_gates.evaluate()` | `INTEGRATED_DISABLED` | `INTEGRATED_DISABLED` |
| `rollout.state()` | `LEGACY_ALL_OFF`, no violations | `LEGACY_ALL_OFF`, no violations |
| `scripts/four_player_training_readiness.py --check` | exit 3, `TRAINING_BLOCKED` | exit 3, `TRAINING_BLOCKED` |
| 27 rights / consent / approval / taxonomy / checkpoint / flag records | captured | **identical** |
| protected files (`dashboard_wiring_protection.py compare`) | captured | `protected_changed: []`, live fingerprint identical, same git HEAD |
| full rights-gate results for the 10 videos | every real video `BLOCKED` | **byte-identical** |

No flag file was created or changed. The candidate is reached only by its experiment script and tests; test 10 checks that nothing else references it.

## 10. Files and rollback

**New files:**

| file | lines | sha256 (first 12) |
|---|---|---|
| `src/stroke_doubles/research_court_side_attribution.py` | 298 | `22ee5a98fe2c` |
| `scripts/court_side_attribution_experiment.py` | 307 | `32b9ec0424a1` |
| `tests/test_court_side_attribution.py` | 439 | `9ff4ed7fde09` |
| `outputs/court_side_attribution/experiment.json` (`DIAGNOSTIC_ONLY`) | — | `250ff41bde0b` |
| `reports/COURT_SIDE_ATTRIBUTION_EXPERIMENT.md` | — | in `SNAPSHOT.json` |

**Edited files.** Each edit is allow-list entries only; all five files are untracked by git, so the diff is kept in the rollback folder.

| file | change | before → after |
|---|---|---|
| `scripts/contact_stroke_tests.py` | the new test appended to `NEW` | `5773d62b2454` → `fcaec69320b4` |
| `tests/test_doubles_stroke_classification.py` | allow-list (test 22) | `6242c5d4f7d7` → `a6d3ad33941f` |
| `tests/test_bst_stroke_classifier.py` | allow-list (test 32) | `838beb24d9d9` → `ce9ddf7acbad` |
| `tests/test_four_player_stroke_research.py` | allow-lists (test 15) | `ca5f7e5ec003` → `2741a87ff4f0` |
| `tests/test_upstream_evidence_audit.py` | allow-list (test 10) | `ecc1b0aa8291` → `3dc7350337a7` |

**Standard procedures also wrote:**
- `production_verify.json` and `test_results.json`;
- the regression run folder, `INDEX.json` and `CURRENT_RUN`;
- the before/after baselines.

**Rollback** (`outputs/stroke_classification/rollback/court_side_20261023/`):
1. Copy the five byte-exact backups in `before/` over their files. The diff is in `diff_edited_files.patch`, and the hashes are in `SNAPSHOT.json`.
2. Delete the new files.
3. Write `upstream14_RUN_20261022T184240` into `regression_history/CURRENT_RUN`.

The folder also holds reference copies of `doubles_attribution.py` and the stored `audit.json`, recorded in `SNAPSHOT.json` as unchanged. Nothing in production needs restoring.

## 11. What would be needed to judge this rule

1. Rights-cleared doubles footage.
2. Adjudicated hitter labels from the four-player app's blind two-pass workflow, with drawn person boxes resolved to tracks.
3. The rule run on the **served detector's contacts**, not on anchors.
4. Coverage, accuracy on covered contacts, and accuracy with abstention counted wrong, reported separately for the original and the candidate. Accuracy on the far-side-overlap cases should be reported apart, since they are what the candidate changes.

Until then the candidate stays a diagnostic, and the production rule stays as it is.
