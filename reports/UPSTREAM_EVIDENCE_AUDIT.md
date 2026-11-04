# Upstream evidence audit for four-player stroke inference

**Version:** 1 (2026-10-22). **Kind:** read-only, label-free diagnostic. Not an evaluation.

This report ranks the upstream evidence bottlenecks that limit four-player stroke inference. It re-derives the earlier headline figures from their original artifacts and records what was changed.

**No accuracy is reported anywhere.** No eligible ground truth exists. Every accuracy is `NOT_EVALUATED`.

- No video was opened or decoded.
- No label was used as ground truth.
- No model or checkpoint was loaded.
- No governance record, flag or protected file changed.
- `TRAINING_BLOCKED`, `INTEGRATED_DISABLED` and `LEGACY_ALL_OFF` are unchanged (section 10).

**Data used.** The stored perception records of the 21 BFMD doubles development rallies (7 matches, 5,669 frames). The project's data-usage registry lists them as `DEVELOPMENT`, "for read-only evidence diagnostics", and none overlaps a consumed final test or detector training. The audit re-checks that before reading. BFMD footage is `LICENSE_BLOCKED`, so these records support diagnosis only, never validation. The records' own video path is never read. Frame size comes from the dry run's stored geometry.

**Reproduce everything below:** `python scripts/upstream_evidence_audit.py`. It writes `outputs/upstream_evidence_audit/audit.json`.

## 1. Ranked bottlenecks

| rank | bottleneck | evidence (denominators in sections 3–6) | effect on stroke inference | implementable now? |
|---|---|---|---|---|
| 1 | **hitter attribution refuses most contacts, mainly through the overlap rule** | 13.0% coverage on 270 label-free anchors (0–21% by match). Overlap is a reason at 153 anchors and the only reason at 86. 217 of 291 overlapping partners stand on the **opposite** half | no hitter means the stroke always abstains (`HITTER_UNKNOWN`) | **no.** Any looser rule trades visible UNKNOWNs for unmeasured errors; no hitter ground truth exists |
| 2 | **shuttle evidence near contacts** | an observed shuttle in 43.5% of frames (7.5–60% by rally); 72 gaps longer than 10 frames. Stored: contact recall 0.04 where 0–3 detections surround the contact | no direction change, no speed, no contact check; the attribution needs an observed shuttle within 2 frames | **no.** The detector is the limit, and the inference-time fixes and retraining were refuted earlier |
| 3 | **racket evidence per player** | 2.1 racket boxes per frame for 3.9 players. The research wrist link holds for 53.4% of measured player-frames; most failures are a player whose own racket was never detected | racket-head position missing for about half the players | **no** for detection. Its evaluation metric had a recall defect, **fixed** (section 5) |
| 4 | **measured player rows dropped by the research component** | 1,087 `recovered` rows (5.3% of measured rows; 793 with pose) were treated as missing | lost pose and racket evidence | **yes, fixed** (section 7) |
| 5 | court availability | 21 of 43 camera shots have a court, but those shots hold 91.8% of frames and 97.8% of anchors | small at contacts; the earlier "22 of 43 shots" overstated it | nothing needed |
| 6 | track continuity | 1 box jump above half a box height, 0 duplicated ids, 114 tracks over 21 rallies (4–8 per rally) | rare inside a contact window | nothing needed here; cross-cut identity is the identity system's |

## 2. Baseline reproduction (Phase 1)

All figures were re-derived from their original stored artifacts by `reproduce()` in the audit script.

| figure | stored | re-derived | status | denominator and data | comparable across matches? |
|---|---|---|---|---|---|
| hitter attribution coverage | 0.072 (10/139) | 10/139 = 0.0719 [Wilson 0.040, 0.127, contact-level] | **REPRODUCED, but STALE** | all 139 **predicted** contacts, including 24 false ones (TP 115 + FP 24). 21 BFMD doubles development rallies, 7 matches. Source: `outputs/contact_stroke/doubles/dry_run.json` | **no.** By match: 0, 0, 0, 0.04, 0.11, 0.14, 0.14. The pooled interval ignores this clustering |
| court validation | 22 of 43 shots without a court | 22/43 | **REPRODUCED** | camera shots, replays and cutaways included; every rally has exactly one court shot | contact-level court availability was never measured. It is **UNVERIFIED** in that artifact; the anchors give 97.8% (section 6) |
| shuttle recall | 0.6767 candidate / 0.6087 emitted | 1,254/1,853 and 1,128/1,853 from the per-annotation rows | **REPRODUCED** | **frame-level detection** on the `shuttle_merged` frozen test (1,926 frames, 640×640, clip-grouped split). It is **not** a doubles contact-window measure | **limited.** Per-clip recall runs 0.24–0.86 over the 42 clips in the per-clip table (1,710 of 1,853 annotations); clip-clustered 0.68 [0.59, 0.77] |
| racket association | P 0.733 (11/15), R 0.579 (11/19) | P 11/15; R **11/20 = 0.55** | **REPRODUCED_WITH_CORRECTION** | 32 scoreable episodes, 7 clips, 6 each, including a non-badminton football clip; 10 "uncertain" episodes excluded | **no.** About 6 episodes per clip |
| contact detection (context) | P 0.731 (158/216), R 0.558 (158/283) | results hash matches its run log; k/n consistent | **VERIFIED_STORED_ONLY** | 30 doubles rallies, 6 matches, single-annotator BFMD hits; the `FINAL_TEST` is consumed | **no.** Recall by match runs 0.17–0.72 |

### What each figure can and cannot stand for

**Attribution 7%: reproduced, but stale.**
- The dry run is dated 2026-10-10. `doubles_attribution` gained its wrist-motion agreement rule (`require_motion_agreement`) on 2026-10-11.
- The stored figure therefore describes an **earlier rule**.
- The current rule cannot be re-run on the same contacts. Those came from the served contact detector, and running it would mean loading its checkpoint.
- The label-free anchors in section 3 show the current rule refusing on wrist motion at 59 of 270 anchors. In 57 of them another refusal also applies.

**The shuttle recall's provenance.**
- The corpus is two Roboflow sets declared CC BY 4.0, with the source video unrecorded.
- So footage rights and participant consent are unknown.
- Its annotations are third-party reference labels.

**The racket labels.**
- One blind reviewer labelled the episodes, but the reviewer's identity is not recorded and there was no second pass.
- Those labels are not eligible ground truth under the current rules.
- The figure belongs to `src/components/racket_association.py` (disabled). It does not measure the research wrist link, which remains unmeasured.

**The contact figure** rests on single-annotator BFMD hit labels, which are reference labels from licence-blocked footage. It is reported as historical context, not re-computed.

## 3. Hitter attribution (Phase 2)

**Anchors.** No eligible contact set exists, and the detector's contacts cannot be regenerated without loading a model. The audit therefore uses **label-free anchors**: observed shuttle points where the trajectory's own turn is at least 45°, one per 5-frame tolerance.

There are 270 anchors. **They are not contacts.** Some are bounces, net touches or detection noise. The served side is absent, so `SIDE_CONFLICT` cannot occur on an anchor.

`doubles_attribution` runs **unchanged** at each anchor.

| measure | value | denominator |
|---|---|---|
| coverage (a track attributed) | **0.130** [0.095, 0.175] | 35 / 270 anchors |
| coverage by match | 0.00, 0.10, 0.12, 0.12, 0.15, 0.16, 0.21 | 18–59 anchors per match |
| abstention | 0.870 | 235 / 270 |
| identity accuracy | **NOT_EVALUATED** | no hitter ground truth for any doubles footage |

**Abstention reasons.** An anchor can have several reasons.

| reason | anchors | the only reason |
|---|---|---|
| overlap at the contact | 153 | 86 |
| no player within reach | 69 | 69 |
| wrist-motion conflict | 59 | 2 |
| ambiguous nearest players | 48 | 3 |
| tracker cold | 4 | — |
| no wrist at the shuttle frames | 4 | 3 |
| no plausible player | 1 | — |

**What the inspection shows:**

- **Overlap is the main blocker, and it mostly involves the other half of the court.** Of 291 overlapping partners at the 153 overlap anchors, 217 stand on the opposite half and 74 on the same half. At 79 anchors every overlapping player is on the opposite half.
- **Ignoring opposite-half overlaps** (a counterfactual, never applied) would add 52 anchors, raising coverage to 0.322. Its accuracy is `NOT_EVALUATED`. A far player's box touching the near hitter's box in the image does not by itself show occlusion. It may still hide a wrong attribution near the net, and nothing available can say which.
- **Kalman-predicted partner boxes** are a negligible blocker: ignoring them would add 1 anchor. Keeping them is defensible, because a track coasts exactly when a player is occluded.
- **Reach.** 69 anchors fail reach alone. The nearest wrist was at 0.6–1.0 box heights for 36 of them, 1.0–2.0 for 30, and above 2.0 for 3. The 0.6 limit binds, but loosening it cannot be validated.
- **Wrist visibility is not a bottleneck.** 94.3% of measured player rows have a visible wrist (19,167 / 20,323).
- **Track state:** WARM at 250 anchors, re-initialised by a cut at 16, cold at 4. Four plausible players were in the window at 268 of 270 anchors.
- **Identity switches inside contact windows are rare:** 1 large box jump and 0 duplicated ids across 5,669 frames.

**Proposed, not implemented:** an "own-half overlap" rule as a separate, disabled research arm.
- It can be judged only when adjudicated hitter labels exist on rights-cleared doubles footage.
- Those labels would come from the four-player annotation app's blind two-pass workflow.
- The comparison must report coverage, accuracy on covered contacts, and accuracy with abstention counted wrong, each separately.

## 4. Shuttle and contact evidence (Phase 3)

| measure | value | denominator |
|---|---|---|
| frames with an OBSERVED shuttle | **0.435** | 2,464 / 5,669 |
| observed share by rally | 0.075 – 0.600 (median 0.425) | 21 rallies |
| INTERPOLATED / PREDICTED / MISSING / rejected | 217 / 400 / 2,587 / 1 | trajectory points |
| non-observed points treated as evidence | **0** | 617 interpolated or predicted |
| gaps without an observed shuttle, by length | 1–2: 163; 3–5: 107; 6–10: 66; 11–30: 48; 31+: 24 | 408 gaps |
| detected shuttle size in the detector's 640×640 frame | per-rally median 7.5–10.2 px; **0** below the 5 px collapse point; 5.5% in the steep 4–7 px band | 2,464 detections |
| detection recall on doubles | **NOT_EVALUATED** | no shuttle boxes are annotated on these frames |
| contact timing accuracy | **NOT_EVALUATED** | no eligible contact labels |

**What this establishes:**
- The trajectory **never counts a Kalman or interpolated position as observed**: the stored records carry `provenance: DETECTOR` on every shuttle, and 0 non-observed points carry evidence.
- The detected population contains no shuttle below the size where the detector fails. That is survivorship: those shuttles were never detected.
- So the frame-corpus recall cannot be transferred to doubles footage.

**Detection recall and contact timing are different quantities and stay apart:**
- the 0.68 measures boxes found per annotated frame on another corpus;
- the stored contact figures measure event timing against reference labels (median +1 frame; 91% within 3 frames on matched contacts; historical, not eligible).

Neither is measured on eligible doubles data.

**Why nothing is implemented:**
- the detector is the binding limit;
- four inference-time fixes and a retraining attempt were already measured and refuted;
- training is out of scope.

What would move this rank: shuttle box ground truth and contact ground truth on rights-cleared doubles footage, so that detection recall and contact timing can be measured where they matter.

## 5. Racket association (Phase 4)

| measure | value | denominator |
|---|---|---|
| racket boxes per frame | mean 2.12 (0: 402 frames, 1: 1,041, 2: 2,204, 3: 1,506, 4+: 516) | 5,669 frames, about 3.9 players each |
| research wrist link: LINKED / AMBIGUOUS / MISSING | 10,855 / 227 / 9,241 (**0.534** linked) | 20,323 measured player-frames |
| why not linked | racket nearer another player 7,382; no visible wrist 1,156; no racket detected 650; two rackets within margin 227; none within reach 53 | 9,468 |
| linked share by rally | 0.39 – 0.67 (median 0.51) | 21 rallies |
| linked racket moving more than half a box height between frames | 0.4% | 9,094 consecutive linked pairs |
| linked racket box index changing while the count stays the same | 15.9% (an instability **upper bound**: detections are confidence-sorted) | 9,094 |
| orientation | **UNAVAILABLE** | axis-aligned boxes have none |
| association accuracy | **NOT_EVALUATED** | no eligible labels |

**What this establishes:**
- "Racket nearer another player" means, in most cases, that this player's own racket was never detected: frames hold about two rackets for four players.
- The **detector's per-player recall** is the binding limit, not the link rule.
- Every racket observation is a detector box (`{bbox, confidence}`); none is interpolated or predicted. Confidence is raw and uncalibrated.

**Defect fixed in `scripts/eval_racket_association.py`:**
- The recall denominator counted only correct answers and misses. A positive episode answered with the **wrong player** fell into neither positives nor negatives, which overstated recall.
- The new `denominators()` counts every episode whose truth is a player.
- Threshold selection maximises correct answers under a zero-false-association constraint and never used recall, so the locked configuration is unaffected.
- The original frozen test had no false associations, so its stored recall is unaffected. The broader revalidation's recall becomes 11/20 = 0.55.
- The stored model card is **not** rewritten. This report records the correction.

## 6. Court

| measure | value |
|---|---|
| camera shots with a validated court | 21 / 43 (0.488) |
| frames inside those shots | 5,206 / 5,669 (**0.918**) |
| anchors inside those shots | 264 / 270 (**0.978**) |

The shots without a court are mostly short cutaways and replays. Remaining court risks:
- the net is the unit-court midline, not a measured net;
- the court plan itself is not validated against ground truth.

## 7. What was changed (Phase 5)

| change | defect or purpose | validated by | flag |
|---|---|---|---|
| `src/stroke_doubles/research_features.py`: `MEASURED_PROVENANCE = ("detected", "recovered")` | the research component treated `recovered` player rows as missing. These are the tracker's low-confidence match of a real detection: the schema maps tracker `recovered_low_confidence` to it, `frames_since_real_detection` is 0, and the identity layer and pose allowlist treat it as real. `predicted` stays unmeasured | research test 4 (new assertions) and audit test 8; 3 mutants killed (2 in the research set, 1 in the audit set) | none: a defect fix inside an already disabled component (`enabled: false`) |
| `scripts/eval_racket_association.py`: `denominators()` | the recall denominator omitted wrong-player answers | audit test 1; 3 mutants killed | none: an evaluation-arithmetic fix; nothing in the pipeline changes |
| `scripts/upstream_evidence_audit.py` (new) | reproducible baseline and label-free diagnostics | audit tests 2–11; 26 mutants killed | none: a read-only script that changes no behaviour and is imported by nothing |

**No experimental behaviour change was implemented, so no new research flag was needed.**
- The coverage-raising attribution ideas (own-half overlap, a wider reach) exist only as never-applied counterfactuals inside the audit.
- They cannot be validated with existing permitted evidence.

## 8. Proposed changes, and what would validate each

| proposal | expected effect | what is needed before it may be built as a disabled research arm and judged |
|---|---|---|
| overlap refusal limited to same-half players (court known) | coverage on anchors 0.13 → up to 0.32 | adjudicated hitter labels (drawn person boxes) on rights-cleared doubles footage. Report coverage, accuracy on covered contacts, and accuracy with abstention counted wrong, separately |
| reach limit above 0.6 box heights | up to 36 more sole-reach anchors | the same labels; the limit chosen on a development split, judged once on a held-out split |
| shuttle detection on small, fast doubles shuttles | more observed points near contacts | shuttle box ground truth on rights-cleared doubles footage (detection recall), contact ground truth (timing). Detector work is out of this phase |
| racket detection recall per player | more linked players | racket box ground truth per player on rights-cleared footage; a two-reviewer association set for the link |
| attribution re-measured with the current rule on real contacts | replaces the stale 7% | the served detector's contacts on eligible footage; regenerating them needs the model, out of scope here |

## 9. Tests and checks

Every test below is synthetic or structural. None measures the accuracy of any evidence.

| check | result |
|---|---|
| `tests/test_upstream_evidence_audit.py` (new) | **11 passed, 0 failed** |
| `tests/test_four_player_stroke_research.py` (new assertions for `recovered`) | 18 passed, 0 failed |
| related modules, run on their own | `test_doubles_stroke_classification` 35/35, `test_bst_stroke_classifier` 36/36, `test_four_player_stroke_adapter` 16/16, `test_four_player_event_adapter` 17/17, `test_four_player_training_readiness` 15/15, `src/tests/test_racket_association` 33/33 |
| mutation check, this round (in memory) | **30 of 30 killed**: 26 in the audit script, 3 in the recall fix, 1 in the provenance rule. The first pass left 4 survivors. One was an equivalent mutant (swapping the x and y scale factors leaves their product unchanged) and was replaced. The other three were test gaps (a counterfactual firing when overlap is not the sole reason; mixed provenance; wrong-player vs no-player counts), closed with new assertions |
| mutation check, research component (re-run) | **52 of 52 killed** |
| full regression `upstream14_RUN_20261022T184240` | 68 of 68 modules, **3,090 passed, 4 failed**. The 4 are the same pre-existing baseline failures as the previous record; 0 new failures |
| record check | `VALID_PASS`; release gate on this record `INTEGRATED_DISABLED`; `CURRENT_RUN` moved from `research13_RUN_20261022T140237` |

**What the 11 audit tests cover:**
1. the racket-recall denominator, including the revalidation's own counts;
2. anchors are observed sharp turns, one per tolerance; interpolated and predicted turns are ignored;
3. overlap decomposed by half; both counterfactuals counted but never applied, and lifting only sole-overlap anchors;
4. registry refusals (consumed final test, detector training) and a missing frame size;
5. an audit hook: no video, label, dataset or checkpoint file opened, nothing written outside the output, the records' video path never followed, no label or model module imported;
6. predicted and interpolated shuttle points never counted as observed; gap lengths; size in the 640 frame;
7. racket link states, stability and the missing orientation;
8. track jumps, duplicated ids, `recovered` measured and `predicted` not;
9. court shots, frames and anchors counted separately;
10. read-only, isolated, release states unchanged;
11. the baseline reproduction on synthetic artifacts (match, mismatch, stale rule, tampered hash) and on the project's own artifacts.

## 10. Release states and protected records

| check | before | after |
|---|---|---|
| `release_gates.evaluate()` | `INTEGRATED_DISABLED` | `INTEGRATED_DISABLED` |
| `rollout.state()` | `LEGACY_ALL_OFF`, no violations | `LEGACY_ALL_OFF`, no violations |
| `scripts/four_player_training_readiness.py --check` | exit 3, `TRAINING_BLOCKED` | exit 3, `TRAINING_BLOCKED` |
| 27 rights / consent / approval / taxonomy / checkpoint / flag records (sha256) | captured | **identical** |
| protected files (`dashboard_wiring_protection.py compare`) | captured | `protected_changed: []`, live fingerprint identical, same git HEAD |
| full rights-gate results for the 10 videos the app would offer | every real video `BLOCKED` | **byte-identical** |
| `config/four_player_stroke_research.json` | `enabled: false` | `enabled: false` (unchanged) |

**Nothing was opened, loaded or written beyond this round's scope:**
- No video was opened, no model loaded, and no training run.
- Nothing was written to the data-usage registry. The read matches the registered `DEVELOPMENT` purpose.
- The racket model card was not rewritten.

## 11. Files and rollback

**New files:**

| file | lines | sha256 (first 12) |
|---|---|---|
| `scripts/upstream_evidence_audit.py` | 621 | `d6c64fba09c5` |
| `tests/test_upstream_evidence_audit.py` | 444 | `ecc1b0aa8291` |
| `outputs/upstream_evidence_audit/audit.json` (the audit's output) | — | `ebd359e5d190` |
| `reports/UPSTREAM_EVIDENCE_AUDIT.md` | — | in `SNAPSHOT.json` |

**Edited files.** All seven are untracked by git, so the diff is kept in the rollback folder.

| file | change | before → after (sha256, first 12) |
|---|---|---|
| `src/stroke_doubles/research_features.py` | `MEASURED_PROVENANCE` (3 lines changed) | `050793a00b78` → `643585be2852` |
| `scripts/eval_racket_association.py` | `denominators()`, `wrong_player_association` | `85939c63cc49` → `7f6496b80f50` |
| `tests/test_four_player_stroke_research.py` | `recovered` assertions; allow-list for the audit script | `f4252426a88c` → `ca5f7e5ec003` |
| `scripts/contact_stroke_tests.py` | the new test appended to `NEW` | `46ee9edf28c5` → `5773d62b2454` |
| `tests/test_doubles_stroke_classification.py` | allow-list (test 22) | `eaaa3e1bdb56` → `6242c5d4f7d7` |
| `tests/test_bst_stroke_classifier.py` | allow-list (test 32) | `cfa921f74be3` → `838beb24d9d9` |
| `reports/FOUR_PLAYER_STROKE_RESEARCH_INFERENCE.md` | a corrections section appended | `d1d74b511fa1` → `ac91f47c7314` |

**Standard procedures also wrote:**
- `outputs/contact_stroke/production_verify.json`;
- `outputs/contact_stroke/test_results.json`;
- the run folder, `INDEX.json` and `CURRENT_RUN` under `outputs/contact_stroke/regression_history/`;
- the before/after baselines.

**Rollback** (`outputs/stroke_classification/rollback/upstream_evidence_20261022/`):
1. Copy the seven byte-exact backups in `before/` over their files. The hashes are in `SNAPSHOT.json`, and the diff is in `diff_edited_files.patch`.
2. Delete the new files.
3. Write `research13_RUN_20261022T140237` into `regression_history/CURRENT_RUN`.

No record, flag or protected file needs restoring.

## 12. Remaining blockers

1. **No eligible ground truth** for hitter identity, shuttle detection on doubles, contact timing or racket association. Every accuracy is `NOT_EVALUATED`.
2. **All real footage is rights-blocked.** The development records support diagnosis, never validation.
3. **The 7% attribution figure is stale.** Re-measuring the current rule on real contacts needs the served detector's output on eligible footage.
4. **The detectors are the binding limits** for shuttle and racket evidence. Training is out of scope.
5. **The racket model card's broader-revalidation recall (0.579) is overstated.** The corrected value (0.55) is recorded here, not in the card.
