# Next contact evaluation: pre-registered plan

**For:** the project owner, and the engineers who will run the next contact evaluation.

**Status:** PRE_REGISTERED_NOT_RUN.

- **The plan file:** `outputs/contact_stroke/next_eval/contact_evaluation_plan.v1.json`, sha256 `0c6b1098…` (the full hash is beside it in `.sha256`).
- **Write-once:** any change is a new version (v2), never an edit.
- **Enforcement:** `src/contact_events/eval_plan.py` enforces it, and `tests/test_contact_evidence_diagnostics.py` tests 16–20 check the enforcement.

**Nothing has been evaluated under this plan. The data it requires does not exist yet** (`CONTACT_ANNOTATION_PROTOCOL.md`).

## 1. Acceptance thresholds: the existing bar, unchanged

The block is **copied** from `CONTACT_GROUND_TRUTH_FINAL.json` (`acceptance_criteria`), with the source file's sha256 recorded. `eval_plan.check_acceptance` refuses any plan whose block differs, unless an owner-approved change is recorded in `config/contact_acceptance_policy_changes.json`. That file does not exist; no change is approved.

| criterion | bar |
|---|---|
| event precision | lower bound of the clip-level 95 % interval ≥ **0.80** |
| event recall | lower bound ≥ **0.70** |
| false contacts | ≤ **2.0 per minute**: the pooled rate as written, with its clip-level interval reported beside it |
| missed-contact rate | ≤ 0.30 |
| timing | median absolute error ≤ 2 frames; p90 ≤ 5 frames |
| clips | ≥ 3 in the frozen test; no clip > 50 % of contacts |
| ambiguity | abstained share ≤ 0.40; **0** forced decisions on adjudicated AMBIGUOUS truth |
| dataset minimum | ≥ 60 contact and ≥ 60 no-contact labels, ≥ 4 clips, **2 independent reviewers, complete adjudication** |
| hard rule | a strong point estimate from a tiny test never promotes; the interval must clear the bar |

**For reference, the consumed evaluation's doubles result fails 3 primary criteria.**

| criterion | consumed result | bar |
|---|---|---|
| precision lower bound | 0.669 | ≥ 0.80 |
| recall lower bound | 0.500 | ≥ 0.70 |
| false contacts per minute | 14.8 | ≤ 2 |

That figure is used only as a regression check of `decide`, never as evidence (test 20).

## 2. Matching

- **Tolerance:** 166.7 ms, which is 5 frames at 30 fps.
- **Conversion:** per clip, through that clip's authoritative frame table (`video_timebase/1`), **never `index / nominal fps`**.
- **Rule:** one-to-one, greedy by smallest time difference.
- **Event kind:** RACKET_SHUTTLE_CONTACT only. Flight onsets, rally ends, bounces and net hits are never matched to contacts (`timebase.require_same_kind`).

## 3. Dataset

**Included:**

- consented, rights-recorded footage;
- labelled under protocol v2 (two independent annotators plus an adjudicator);
- every clip probed for its timebase, with labels and perception sharing it;
- exhaustive scoring intervals.

**Excluded:**

- every unit in the data-usage registry; `check_dataset` refuses them;
- VFR clips not decoded by pts on both the tool and the perception side;
- half a detector window at each perceived-span edge.

**At registration the registry held 4 entries:**

- the 12 BFMD singles matches (DETECTOR_TRAINING);
- 211 consumed final-test units (30 doubles rallies, 181 High Serve windows);
- 12 DEV units;
- the 21-rally development sample from this round.

**Sample-design targets** (for strata, not acceptance):

- ≥ 8 sessions;
- ≥ 300 contacts;
- ≥ 4 doubles matches;
- ≥ 60 serves, of which ≥ 30 High Serves;
- ≥ 30 occluded contacts;
- ≥ 20 camera-cut windows;
- ≥ 2 sub-720p sources;
- each shuttle-visibility stratum ≥ 30.

## 4. Metrics

| | metrics |
|---|---|
| **primary** | precision (clip-level lower bound); recall (clip-level lower bound); false contacts per minute of exhaustive interval; median and p90 timing error |
| **secondary** | recall by stratum: doubles or singles, serve or rally shot, occlusion, camera cut, resolution, shuttle visibility at contact. False contacts by kind: at a bounce, at a net hit, near a true contact, unexplained. Abstention share and reasons. Per-match precision, recall and false-contact rate |

## 5. Intervals

- **The decision interval** is a **match-cluster percentile bootstrap**: 10,000 resamples, seed 20261010 (`eval_plan.cluster_bootstrap`). Contacts inside one match are not independent; the consumed evaluation's per-match recall ranged from 0.17 to 0.72.
- **Wilson and Garwood intervals** are reported beside it, labelled as assuming independence.

## 6. Calibration and final-test separation

- **Splits:** by whole source video, assigned by seeded hash at intake.
- **Calibration** (about 40 %) is for thresholds, abstention rules and debugging.
- **FINAL_TEST** is sealed by hash, read once by a logged run, and a second read is refused. The same mechanism ran the consumed evaluation (`final_runs.jsonl`).

## 7. Missing evidence and abstention

| case | scoring |
|---|---|
| UNAVAILABLE truth (the contact moment is not visible) | excluded from every denominator; detections within the tolerance neighbourhood are neutral |
| AMBIGUOUS truth | excluded from precision and recall. A **CONFIRMED** detection on it is a forced decision, and the bar allows 0. An abstention there is correct |
| PARTIAL visibility | counted; reported as its own stratum |
| abstained candidate | not a prediction (neither TP nor FP); its truth counts as missed; abstention share reported |
| missing evidence | never imputed; reported by stratum |

## 8. Comparison with the baseline

**The baseline is the served detector, unchanged:**

- checkpoint sha256 and event-threshold sha256 are pinned in the plan;
- it runs once on the same FINAL_TEST clips under the same protocol.

**An improvement is claimed only if both hold:**

- the paired match-cluster bootstrap interval of the difference excludes 0;
- the changed detector clears the acceptance bar.

**The consumed evaluation** (`outputs/contact_stroke/eval/final_results.json`) is context only. It is never re-read as evidence, and nothing is tuned on it.

## 9. Not allowed after registration

- **Edits:** changing the tolerance, metrics, interval method, exclusions or acceptance.
- **Early looks:** looking at FINAL_TEST before the run.
- **Repeat runs:** a second FINAL_TEST run.
- **Tuning:** on the consumed evaluation or on FINAL_TEST.

## 10. How it is run, once the data exists

```
python -c "from src.contact_events import eval_plan as EP; EP.check_acceptance(EP.load())"   # plan intact, bar intact
# build the dataset per CONTACT_ANNOTATION_PROTOCOL.md; check_dataset(units) must return []
# calibrate on CALIBRATION only; freeze; run FINAL_TEST once for the changed detector and the baseline
# decide(results, plan) -> PASS only if every primary criterion holds on its declared bound
```
