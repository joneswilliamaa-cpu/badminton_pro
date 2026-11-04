# Court geometry and identity alignment

**For:** the project owner and the engineers who will enable or extend the contact path.

**Date:** 2026-10-11.

**Status: implemented, tested, DISABLED by default.**

- **The live dashboard still uses the legacy court:** the first valid-flagged homography of the video, unvalidated, for the whole video.
- **The shot-aware court service (`court_alignment/1`) runs only when all three hold:**
  - the dashboard route is `flagged_analysis`;
  - `court_policy` is `shot_consensus`;
  - `config/court_identity_alignment.json` says `"enabled": true`.
- **None of those hold today.**

**What it builds on:** the round-3 design in `COURT_IDENTITY_ALIGNMENT_DESIGN.md`. It still holds, and covers the full geometry chain, the conventions, and the six places where two consumers pick different courts (D1–D6). This report records:

- what round 4 added;
- each §2 requirement against its code and test;
- the parts that are still not consistent.

## 1. The interface (versioned; one per analysis)

`court_alignment.build(records, frame_geometry, analysis, video_id, times)` → `CourtProvider`. It is deterministic for the same records and frame size.

**Each camera shot is described by:**

| field | meaning |
|---|---|
| `shot_id`, `runs` | the camera shot, and the contiguous frame runs it covers. A run ends at a cut or a frame gap |
| `status` | `COURT_ALIGNED` or `COURT_ABSTAINED` |
| `reasons` | why it abstained: `NO_VALID_COURT_IN_SHOT`, `ALL_CANDIDATES_REJECTED`, `INSUFFICIENT_CONSENSUS`, `INCONSISTENT_WITHIN_SHOT`, `AGGREGATE_FAILED_REVALIDATION`, `SHOT_DETECTIONS_EXCEED_FRAME`, `FRAME_DIMENSIONS_UNAVAILABLE`, `NO_CAMERA_SHOT_ID` |
| `rejected` | a count of rejected candidates per rule (new in round 4), e.g. `{"MALFORMED_KEYPOINTS": 10, "FLIPPED": 3}` |
| `quad`, `frame_wh` | the court corners in image pixels, in the order far-left, far-right, near-right, near-left; and the decoded frame size they belong to |
| `valid_from_s`, `valid_to_s` | **new.** The shot's validity interval in seconds, taken from the analysis timeline (`frame_timeline/1`, §3 of `CONTACT_PRODUCTION_READINESS_AUDIT.md`). `None` when the timeline gives no reliable time |
| `source` | **new.** Where the court came from: the median of N per-frame court-model homographies in this shot |
| `geometry_confidence` | **new.** The evidence, not a probability: accepted candidates, the share of valid-flagged frames that agreed, dispersion in metres, and `calibrated: false` |
| `flags` | `COURT_EXTENDS_BEYOND_FRAME` (a clipped near baseline is accepted, not rejected) |
| `fingerprint` | a sha256 prefix of the version, shot, span, quad and size. Every consumer stamps it, so a mismatch is detectable |

**Access is by frame.** `court_at(frame)` returns either that frame's shot court or an abstention with its reason:

- A frame in a gap or outside every run gets `NO_RUN_FOR_FRAME`.
- **There is no code path by which a frame receives another shot's court, an earlier court, or a default.**

`as_plan()` gives the same courts in the per-shot plan structure, so every flagged consumer reads the same quads.

## 2. The §2 requirements, one by one

| requirement | where | test |
|---|---|---|
| keypoints validated | `_keypoints_problem`: a published keypoint list that is not a list of finite (x, y) pairs rejects the candidate (`MALFORMED_KEYPOINTS`). Absent keypoints are the production norm (the court layer publishes a homography) and are not an error | production pipeline test 14 |
| corner ordering | the quad comes from the homography in canonical order; **of the 24 orderings, only the canonical one passes** (non-convex or flipped otherwise). Nothing is re-ordered to make a quad pass | alignment test 06 (3 shapes, including portrait) |
| orientation, mirrored, flipped | rejected by the quad rules (`court_policy.check_quad`) | alignment test 05 |
| scale, tiny courts | a quad under 5 % of the frame area is rejected | inference-hardening test 20; flagged-integration suite (`TOO_SMALL` per shot) |
| invalid homographies | singular, NaN, wrong shape, a corner mapped to infinity, near-zero: all rejected | alignment test 05 |
| degenerate, malformed | rejected (degenerate, non-convex, non-finite) | alignment test 05 |
| stale courts | a shot with no valid court of its own **abstains**; it never inherits the previous shot's court | alignment test 02; production pipeline test 14 |
| only the current shot's candidates; reset at cuts | candidates are grouped by shot id and run; consensus is per shot | alignment tests 02 and 09 |
| recovery after a cut | the next shot with its own consensus gets its own court, with its own validity interval | production pipeline test 14 |
| resolution changes | the decoded size is validated globally, and each shot's detections must fit it within 10 %. A shot at another scale abstains (`SHOT_DETECTIONS_EXCEED_FRAME`) while the others align | alignment test 03 |
| clipped detections | a court extending past the frame edge is accepted and flagged | alignment test 04 |
| missing keypoints | not an error (see the first row); a shot with no valid-flagged frame abstains with `NO_VALID_COURT_IN_SHOT` | production pipeline test 14 |
| inconsistency within a shot | candidates more than 0.5 m (median corner deviation) from their median court → `INCONSISTENT_WITHIN_SHOT`. The 0.5 m bound is the court layer's own fit-residual rule, not a tuned value | alignment test 08 |
| ambiguity | fewer than 3 agreeing candidates → `INSUFFICIENT_CONSENSUS` | alignment test 09 |
| confidence, validity, source, timestamp, reasons | §1 fields | production pipeline test 14 |
| abstain rather than guess | every failure above is an abstention with a reason; no fallback court | all of the above |

**Commands:**

- `python -X utf8 tests/test_court_identity_alignment.py` → **12 / 12**
- `python -X utf8 tests/test_contact_production_pipeline.py` → **15 / 15**, including test 14

## 3. One court across consumers: what is aligned and what is not

| consumer | court it uses on the flagged path with alignment on | aligned? |
|---|---|---|
| contact detection (per-run detector, event detector) | the provider's plan: one court per shot | **yes** |
| shuttle trajectory (`OUTSIDE_COURT_REGION` flag) | the plan's quads, per shot. A flag only, never a rejection or proof | **yes** |
| player evidence (court position of each player) | re-projected through the shot court (`VALID_SHOT_COURT`). The records' own per-frame `court_position` / `court_half` are **not read** | **yes** |
| doubles attribution (side rule) | the shot court, through player evidence | **yes** |
| stroke classification | the plan | **yes** |
| contact → persistent player (`contact_identity_alignment/1`) | the provider, per contact frame. It abstains (`ALIGNMENT_ABSTAINED:<reason>`) when the contact's frame has no aligned court | **yes**. The result says `court_identity_consistency: ALIGNED`, never "validated" |
| **tracker** (`is_player` filter, `court_position`, re-init at cuts) | **each frame's own homography**, inside the analysis subprocess (perception) | **no.** Perception runs before any of this and was not changed: the brief keeps production defaults, and the unified perception config is protected. The flagged layers avoid the records' per-frame court fields, but the tracker's own player filter still used them when the analysis ran |
| **identity resolution** (`player_identity`, post-pass) | each frame's own homography, valid frames only | **no.** Same reason; the identity mode stays `legacy` |
| **pose** (ViTPose) | none: image pixels only | not applicable |
| **legacy route** (the live default) | the first valid-flagged homography, for the whole video | **no.** This is known defect D1 (CRITICAL) |

**Conclusion:** on the flagged path, every **contact-side** consumer reads one court per shot. Perception (tracker, identity post-pass) still uses per-frame courts. Aligning those would mean changing the analysis subprocess, which is production perception: out of scope without an owner decision, and listed as follow-up work in `CONTACT_PRODUCTION_ROLLOUT_AND_ROLLBACK.md` §7.

## 4. What was observed (development, not validation)

| observation | source |
|---|---|
| **fresh upload through the real dashboard path (sandboxed):** with every flagged layer on, all six layers returned `OK`; frame geometry came from the decoded first frame (720 × 1280, portrait) | `scripts/upload_path_verification.py` → `outputs/contact_stroke/production_readiness/upload_path_verification.json` |
| `upload_af9cbeec82`: aligns, 18 agreeing candidates, median dispersion 0.20 m | round 3 |
| two other stored uploads (the same footage): 1 accepted candidate each → `INSUFFICIENT_CONSENSUS`, where the /1 plan accepted | round 3 |
| deliberately flipped courts: every shot `COURT_UNAVAILABLE`, 0 contacts. **The legacy path still emits all 8 contacts** | `runtime_verification.json` |
| the per-shot court is the **only** change that raised development recall (doubles recall 0.62 → 0.74, arm B vs A) | `CONTACT_INDEPENDENT_EVALUATION.md` |

**None of these figures is an accuracy measure of the court.** No court ground truth was scored this round.

## 5. Before the court service could be enabled (not done; not claimed)

1. **An independent evaluation** of arm B (`court_policy: shot_consensus`) on rights-cleared, never-used footage (`CONTACT_INDEPENDENT_EVALUATION.md`).
2. **An identity evaluation** of the aligned bridge against the identity ground-truth system. That system is NOT_READY: no reviewers with scope.
3. **A decision on perception:** whether the tracker and identity post-pass should consume the shot court. This changes production perception and needs its own evaluation.
4. **Your recorded authorisation**, per feature, through the rollout gate.
