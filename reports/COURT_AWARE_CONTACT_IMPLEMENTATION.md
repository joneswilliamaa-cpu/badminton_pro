# Court-aware contact: implementation

**For:** engineers and the project owner.

**Date:** 2026-10-10.

**Status:**

- **Built and tested** behind the flag `court_policy`, through a ready-to-wire entry point.
- **Not wired into the dashboard.** The production file is byte-identical to its baseline (§1.1).
- **Default is `production_first_valid`**, today's behaviour. **Not enabled.**
- **No predictive claim.** The fresh evaluation is blocked (`CONTACT_EVALUATION_READINESS.md`).

## 1. Implemented behaviour

### 1.1 Where it sits, and why it is not in the live path

**What was authorised.** The owner authorised a minimal flag-gated edit of `contact_stroke_service.py`. It is recorded verbatim in `outputs/contact_stroke/production_change_authorisations.json`.

**What was done.** The edit was made as four hunks:

- `court_frame_for` dispatched on the flag;
- `analyse` became a thin wrapper over the unchanged body.

It was then tested. With default flags, all three `analyse()` digests were identical, and the candidate layer's parity held.

**Why it was reverted.** A further check found that the file's **bytes** are part of the frozen stroke pipeline fingerprint (`src/stroke_multimodal/fingerprint.py`, `CODE["contact_local_court"]`). The frozen external-validation model manifest (`models/frozen_external_validation/model_manifest.json`) verifies that fingerprint and failed closed:

> frozen model check FAILED - STOP: pipeline fingerprint eac8420c5954 != frozen 870a3bc8db68

The contact baseline compares outputs, so it could not see this.

**The brief's stop condition applies:** "changes to frozen contracts … stop and report the blocker". So:

- **The edit was reverted the same day.** The file was restored from a byte-exact reconstruction (sha256 `6aa2a68c…`, equal to the recorded baseline), and `manifest.verify` passes again.
- **The authorisation record** now carries `status: REVERTED_NOT_APPLIED`.
- **The reverted edit is kept for reference:** `outputs/contact_stroke/rollback/contact_stroke_service.flag_gated_edit.reverted.py` and `contact_stroke_service.doubles.diff`.

**The dispatcher now lives in `src/contact_events/flagged_analysis.py`.**

- `FA.analyse(bundle, frames, analysis, labels)` is a drop-in for `CSS.analyse`.
- With the default flags it **returns `CSS.analyse(...)` itself**.
- With `court_policy: shot_consensus` it runs `shot_court_analysis.analyse`, falling back to `CSS.analyse` on an exception, and the fallback is recorded.

**Wiring it in is the owner's decision** (`DOUBLES_CONTACT_PRODUCTION_READINESS.md` §6).

### 1.2 The per-shot policy (`court_shot_plan/1`, in `src/contact_events/court_policy.py`)

1. **Runs.** Records are ordered by frame and split into contiguous runs at every camera-shot change and every missing frame index (`shot_runs`). A run is the only unit the detector may see in one pass. Duplicate frame indices are dropped, and the drops are counted.
2. **Candidates.** For each camera shot, every third frame flagged `court.valid` is taken (the `/1` sampling), and its homography is inverted to the image quad of the court corners. This uses the same arithmetic production uses.
3. **Rejection.** A candidate is rejected for any of these reasons; the thresholds are those declared in `court_policy/1` and are not re-tuned:
   - `NON_FINITE`;
   - `MALFORMED` (new);
   - `DEGENERATE` (new: coincident corners, or all four collinear);
   - `NON_CONVEX`, which includes self-intersecting quads;
   - `TOO_SMALL` (< 5 % of the frame);
   - `FLIPPED`;
   - `MIRRORED`;
   - `PERSPECTIVE_INVERTED` (far side > 1.05 × near).
   The two new reasons accept nothing `/1` rejected.
4. **Aggregation.** The coordinate-wise median of the survivors (`/1`).
5. **Revalidation.** The median quad is checked again by the same rules. Then `CourtFrame` must accept it and map its own corners back onto the unit court's corners, within 1e-3. A failure gives `AGGREGATE_FAILED_REVALIDATION`.
6. **Typed unavailable state.** `COURT_UNAVAILABLE` with one of these reasons:
   - `NO_VALID_COURT_IN_SHOT`;
   - `ALL_CANDIDATES_REJECTED`;
   - `AGGREGATE_FAILED_REVALIDATION`;
   - `NO_CAMERA_SHOT_ID`.
   Nothing is borrowed from another shot, and nothing is zero-filled.
7. **A quality flag, never acted on.** `MINORITY_OF_VALID_FRAMES_ACCEPTED` is raised when fewer than half the valid-flagged candidates survive. No support threshold was ever measured, so none is applied.

### 1.3 The analysis under the flag (`shot_court_analysis.py`)

**What stays the same:** the served models, thresholds, row builders, stroke classifier, rally block and unified feed are all reused from the service. Only the court changes.

**Contact detection:** `ContactDetector.detect_video` runs **once per run that has a court**. Each pass receives only that run's poses, shuttle and court validity, and that run's frame range. So no 31-frame window, alternation chain or court spans a cut or a gap.

**Strokes:** every contact is classified with its own run's court, its own run's reduced pose rows and its own run's shuttle.

**Runs without a court:** they appear in `contact.suppressed_runs`, and no contact is claimed there. All 96 detector features are court-referenced, so these are exactly the geometry-dependent outputs being suppressed.

**Court-independent results are preserved.** The rally block is produced even when no shot has a court; production returns early in that case.

**`discipline`** is measured per shot, with each shot's own court, and the counts are summed.

**Every contact row gains `camera_shot_id`,** and the result gains `court_plan`.

### 1.4 Configuration, caching, rollback

**The switch:** `config/contact_production_flags.json`, key `court_policy`. The shipped file holds today's values. Any invalid file yields every default (`CONFIG_ERROR_FAIL_SAFE`).

**The flags are read once per process.** The dashboard caches results on the session id alone, for 30 minutes, in memory (`views/contact_stroke.py`). So once wired, a policy change would take effect only on a restart, which clears that cache. Two policies can never be mixed in one process's cache.

**Rollback:** see `DOUBLES_CONTACT_ROLLBACK.md`.

## 2. Verified integration correctness

| check | result |
|---|---|
| default flags reproduce the recorded `analyse()` digests (3 production uploads) | identical, 3/3, both through `CSS.analyse` and through `FA.analyse` (test 17); `contact_stroke_baseline.py verify`: 0 protected files changed |
| frozen contracts | `contact_stroke_service.py` byte-identical to baseline; external-validation manifest verifies (test 20) |
| the candidate layer still reproduces production's frames | 3/3 |
| per-shot isolation (stub detector, test 02) | one pass per shot; pass 1 sees frames 0–59 only, pass 2 frames 60–119 only, each with its own shot's court |
| no reuse across cuts (test 02) | a shot without a valid court gets no court; a shot with its own court gets its own, never the first one's |
| missing court (test 03) | `LAYER_NO_COURT`, typed reasons, rally kept, detector and stroke never called; under the default, production's early return is unchanged |
| aggregation (test 04) | flipped outliers rejected; the median sits within 2 px of the true quad; the plan is identical under record reordering; a revalidation failure becomes `COURT_UNAVAILABLE` |
| fallback | an exception in the per-shot path runs `CSS.analyse`, and `court_policy_fallback` records why |
| flags fixed per process, rollback, fail-safe (test 18) | pass |

## 3. Diagnostic observations

**These are not an evaluation.** The data is development data that earlier rounds already read, and the labels are single-annotator and research-only.

The runs are from `scripts/doubles_contact_dry_run.py` (through `flagged_analysis.analyse`), in `outputs/contact_stroke/doubles/dry_run.json`. They use 21 BFMD doubles DEVELOPMENT rallies and 5,669 frames, scored inside each rally's interval at ±5 frames:

| policy | TP | FP | FN | precision | recall [Wilson 95 %, contact-level, not match-clustered] |
|---|---|---|---|---|---|
| production first-valid (default) | 97 | 22 | 59 | 0.815 | 0.622 [0.544, 0.694] |
| `shot_consensus` through the flagged entry point | 115 | 24 | 41 | 0.827 | 0.737 [0.663, 0.800] |

**Rallies and shots:**

- **5 of 21 rallies** change; the rest are identical.
- **43 camera shots:** 22 have no reliable court. In 15 the court layer flagged no frame valid (`NO_VALID_COURT_IN_SHOT`), and in 7 every candidate was rejected (`ALL_CANDIDATES_REJECTED`).
- **463 frames** are suppressed.
- **Candidates rejected:** too small 8, mirrored 7, non-convex 7, flipped 4, degenerate 2, perspective-inverted 1.

**This repeats the direction of the isolated diagnostic** in `CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md` (0.617 → 0.718 on 26 rallies through the trial path). So the flagged path behaves like the isolated policy it wraps.

**Singles production uploads** (single camera shot; no labels):

- `upload_af9cbeec82`: one contact moves from frame 98 to 99.
- `upload_84103b506e`: the same contact frames.
- **What differs:**
  - the uncalibrated probabilities, by at most 0.03;
  - the association scores and NMS spans, slightly;
  - the rally block's bound contact details.
- **What stays the same:** every contact's side and every stroke label.
- **Shot courts:** built from 18 accepted candidates on the first upload and from 1 on the second.

## 4. Fresh predictive evaluation results

**None.** `PREDICTIVE_EVALUATION_BLOCKED` (`CONTACT_EVALUATION_READINESS.md`).

## 5. Untested hypotheses and known limitations

**Untested hypotheses:**

- **That the policy improves contact detection on new footage.** Shown only on data seen before; its rule set was designed after seeing flipped courts there. It is experiment E0 in the evaluation plan.
- **That suppressing court-less shots costs no true contacts worth keeping.** Replay and close-up shots are suppressed wholesale. Whether a coach wants contacts from them is a product decision, not a measured one.

**Known limitations:**

- **Frame size (superseded 2026-10-10):** this round first judged `TOO_SMALL` against an assumed 1280×720 frame. The default is removed. The size now comes from the decoded video and is validated and cross-checked against the detections; without a valid size, the plan refuses (`DASHBOARD_CACHE_AND_COURT_CONSISTENCY.md` §2).
- **`contact_identity_service.apply`** (identity, not edited) calls the production `court_frame_for`, which is now unchanged. So under the flag, contacts found with per-shot courts would be matched to tracks through the first-valid court. `court_policy.dominant_court` exists for a caller that takes one court per video, but nothing calls it on the live path. Recorded as a blocker for enabling the flag on footage that has an identity resolution.
