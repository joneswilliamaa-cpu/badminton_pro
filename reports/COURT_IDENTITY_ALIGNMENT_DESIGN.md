# Court and identity alignment: design and implementation

**For:** engineers and the project owner.

**Date:** 2026-10-11.

**Status: implemented, tested, and DISABLED by default.**

- **Files:** `src/contact_events/court_alignment.py` (`court_alignment/1`), `src/contact_events/identity_alignment.py` (`contact_identity_alignment/1`), and the switch `config/court_identity_alignment.json` (`"enabled": false`).
- **Unchanged:** the legacy contact path, `contact_identity_service.py` and identity resolution, byte for byte.
- **What enabling would need:**
  - your authorisation;
  - the flagged dashboard route;
  - `court_policy: shot_consensus`;
  - an identity evaluation, which doesn't exist (§7).

## 1. Court geometry, from the video to the hitter

```
video file ──OpenCV decode (VideoReader)──▶ frames, index i, timestamp i / fps, decoded W×H
  │
  ├─ ShotBoundaryDetector (per frame, causal histogram; cut 0.45, min shot 8 frames, dissolves)
  │     → record.shot = {shot_id, is_boundary, is_dissolve}
  │
  ├─ CourtComponent.detect_chunk (24-keypoint model; homography RE-SOLVED EVERY FRAME)
  │     → record.court = {homography_image_to_court (image px → court metres),
  │                       valid (fit residual ≤ 50 cm), confidence, reason_invalid}
  │
  ├─ PlayerTrackerComponent.update(detections, frame, court_frame, cut)   ← per-frame court
  │     ByteTrack + Kalman; RE-INITIALISES at a cut; is_player filter uses the frame's court;
  │     court_position = this frame's homography at the foot point (only if this frame's court valid)
  │
  └─ ViTPose-base, RF-DETR racket / shuttle (image px, boxes NOT clipped to the frame)
        → outputs/analysis/<session>.jsonl (one record per frame)

post-pass  src/identity/player_identity.py   identity evidence "court" = each record's OWN homography,
           only where that frame's court validated; chains split at cuts → player_identity block

display    contact_stroke_service.analyse (LEGACY)  ONE court: first valid-flagged homography,
           unvalidated, for the whole video → 96 court-normalised features, side association
           (sides_by_rank on court y), discipline, stroke classification
           contact_identity_service.apply   court_frame_for AGAIN (same legacy court) →
           track_at_contact → resolution.event_contract(track, frame) → persistent player
```

## 2. Conventions

| item | convention |
|---|---|
| image coordinates | decoded-frame pixels, origin top-left, x right, y down. The decoded size is the shape OpenCV returns, for example 720×1280 for the portrait uploads. Detector boxes can extend past the frame: a measured case overflowed by 1.9 % |
| court metres | `homography_image_to_court` maps image px to metres. The court corners (0, 0), (W, 0), (W, L), (0, L) with W = 6.10 m and L = 13.40 m are taken from `player_performance` and never restated |
| corner order | `quad_from_homography` inverts the homography and maps the four corners in that order, giving the image quad **TL far-left, TR far-right, BR near-right, BL near-left** |
| unit court (`CourtFrame`) | x ∈ [0, 1] across, y ∈ [0, 1] along; **y = 0 is the far baseline**; net at y = 0.5 (no net line is published). `PLAYER_01` = top = far half |
| canonical order only | **Of the 24 orderings of a quad, only the canonical one passes the quad rules.** Tested on three shapes, including portrait (alignment test 06). A court model that labelled (0, 0) at the near corner would yield a FLIPPED quad and be rejected; nothing is re-ordered to make it pass |
| frame dimensions | from the first decoded frame (`contact_analysis_router.decoded_frame_geometry`), validated (whole pixels, 16–16,384), never defaulted |
| transformations | quad → unit court via `CourtFrame`, a 4-point homography. Quads are never rescaled; the frame size is used for the area share only |
| camera cuts | perception: tracker re-initialised, shot id increments. Identity: chains split. Legacy contact path: **no reset**; one court and 31-frame windows span cuts. Flagged path: runs split at cuts and frame gaps; trajectory segments reset; evidence windows clipped. Alignment: one court per shot, abstention outside runs |

## 3. Every point where two consumers choose different courts

| # | consumer A (court) | consumer B (court) | where | effect |
|---|---|---|---|---|
| D1 | tracker / `court_position` / `court_half` (each frame's own homography) | legacy contact features and side ranking (first valid-flagged homography of the video) | perception vs `contact_stroke_service.analyse` | a flipped or replay first court gives every contact the wrong frame of reference, while per-frame positions stay right. Measured flipped or degenerate on 23.7 % of held-out windows |
| D2 | identity resolution (each frame's own homography, valid frames only) | `contact_identity_service.track_at_contact` (legacy first-valid court) | post-pass vs display | the track chosen for a contact comes from one court and the person behind it from another |
| D3 | flagged per-shot plan (`court_shot_plan/1`) for contacts, strokes, evidence and attribution | `contact_identity_service` (legacy first-valid) | flagged route | **the mismatch reported per result as `court_identity_consistency: POLICY_MISMATCH`** |
| D4 | doubles attribution (per-shot plan) | identity (legacy) | flagged route with attribution on | attribution marked `NOT_ALIGNED` |
| D5 | trial path's `/1 select` (dominant scored shot) | flagged per-shot plan | `trial_inference.run_trial` vs `flagged_analysis` | trial candidates and trial-display contacts can differ (trial only) |
| D6 | legacy `discipline` (one court) | flagged `discipline` (per-shot, summed) | display | different singles / doubles verdicts on multi-shot footage |

**On the default (legacy) path, D1 and D2 exist today.** They are pre-existing and unchanged; legacy behaviour must be preserved. **D3 and D4 exist only on the flagged route** and are what alignment removes.

## 4. The alignment layer (`court_alignment/1`)

**One representation per camera shot**, built from the call's own records (`court_alignment.build`):

1. **Frame size.** The decoded size is validated globally (`validate_frame_size`). The detections of **each shot** must fit it within 10 %; detections, not Kalman predictions, count. A resolution change mid-video costs only the shots it affects (`SHOT_DETECTIONS_EXCEED_FRAME`).
2. **Candidates.** Every third valid-flagged frame of the shot is taken, with its homography inverted to the canonical quad. The /1 rules then reject any quad that is:
   - non-finite or malformed;
   - degenerate;
   - non-convex, which includes self-intersecting quads and every non-canonical order;
   - too small (< 5 % of the frame);
   - flipped or mirrored;
   - perspective-inverted.
   **Invalid homographies are rejected the same way:** singular, NaN, wrong shape, or one that maps a corner to infinity.
3. **Consensus.** At least **3** agreeing candidates are needed, because a median of fewer cannot out-vote one bad candidate. Otherwise the shot is `INSUFFICIENT_CONSENSUS`.
4. **Aggregate.** The coordinate-wise median, **revalidated** by the same rules and by `CourtFrame` round-trip.
5. **Within-shot consistency.** The median corner deviation of the candidates from the median court must be ≤ **0.5 m**, the court layer's own documented fit-residual bound. A camera that pans or zooms inside a shot has no single court, so the shot is `INCONSISTENT_WITHIN_SHOT`.
6. **Clipped courts are accepted.** A near baseline below the frame edge is normal in broadcast; it gets the flag `COURT_EXTENDS_BEYOND_FRAME`.
7. **The record.** `ShotCourt` carries the shot id, runs, quad, frame size, accepted count, dispersion (median and maximum, in metres), flags, reasons and a **fingerprint** (sha256 prefix of version, shot, span, quad and size).

**Access is by frame only** (`CourtProvider.court_at(frame)`):

- A frame in an aligned shot's run gets that shot's court and its fingerprint.
- A frame outside every run, including inside a frame gap, gets `NO_RUN_FOR_FRAME`.
- A frame in an abstaining shot gets that shot's reasons.
- **There is no path by which a frame receives another shot's court** (alignment test 02).

**One court for every consumer.** `provider.as_plan()` has the plan's own structure, so the per-run contact detector, the stroke classifier, the player evidence windows and doubles attribution all read **the same quads** (alignment test 10). The aligned bridge then:

- looks up each contact's track through the court of **its** shot (`contact_identity_alignment/1`, which reuses the legacy `track_at_contact` lookup);
- reads the resolution's `event_contract`, unchanged;
- stamps every contact with `court_alignment: {shot_id, fingerprint}`.

**What the bridge never does:**

- **No identity resolution:** nothing is re-keyed (`NO_IDENTITY_RESOLUTION`).
- **No aligned court at the contact's frame:** the contact gets no player (`ALIGNMENT_ABSTAINED:<reason>`).
- **The input result is not mutated** (alignment test 07).

## 5. How it is switched, and what stays legacy

**It is applied only when all of these hold** (`contact_analysis_router.alignment_decision`):

1. `config/court_identity_alignment.json` is valid and `"enabled": true`;
2. the dashboard route is `flagged_analysis`;
3. `court_policy` is `shot_consensus`, and did not fall back.

**Otherwise:**

- the legacy `contact_identity_service.apply` runs, unchanged;
- the result records `court_alignment: {applied: false, reason}` with `DISABLED`, `REQUIRES_COURT_POLICY_SHOT_CONSENSUS` or `COURT_POLICY_FELL_BACK_TO_LEGACY`.

**Applied, the result says `court_identity_consistency: ALIGNED`.** It is never "validated".

**The cache key includes the alignment configuration** (enabled, versions, minimum candidates, tolerance), so switching it cannot return a stale result.

**Unchanged by construction:**

- the legacy route, `contact_stroke_service.py` (sha256 `6aa2a68c…`), `contact_identity_service.py`;
- identity resolution, `player_identity.mode: legacy`, hybrid identity (production config disabled);
- the stroke pipeline fingerprint and the external-validation manifest.

## 6. Tests (`tests/test_court_identity_alignment.py`, 12 / 12)

| # | brief item | what is proven |
|---|---|---|
| 01 | default off | shipped config disabled; 5 malformed configs and a missing file are disabled; existence alone enables nothing; the dependency on `shot_consensus` |
| 02 | camera cuts, stale geometry | each shot's own court; a shot with no valid court never inherits the previous one; frames in a gap get no court |
| 03 | changing frame dimensions | a shot whose detections are at another resolution's scale abstains while the other aligns; no or invalid size → every shot abstains; the same court scaled to 1920×1080 aligns on its own frame |
| 04 | clipped court detections | accepted and flagged; an in-frame court is not flagged |
| 05 | invalid homographies | singular, NaN, wrong shape, corner at infinity and near-zero all rejected; a mirrored court rejected |
| 06 | court-order permutations | of 24 orderings, exactly the canonical one passes, on three shapes including portrait |
| 07 | missing identity | `NO_IDENTITY_RESOLUTION` re-keys nothing; an abstaining shot gives `ALIGNMENT_ABSTAINED`; the lookup runs only with an aligned court; input not mutated |
| 08 | inconsistent within a shot | a 100 px pan inside one shot → `INCONSISTENT_WITHIN_SHOT`; ±2 px jitter → aligned |
| 09 | ambiguity | 2 candidates → `INSUFFICIENT_CONSENSUS`; 3 → aligned |
| 10 | one court for every consumer | detector passes, the identity lookup per contact, and the plan read by attribution all use the provider's quads; `ALIGNED`; monitoring has no raw video id |
| 11 | determinism | the same description under record reversal |
| 12 | legacy bridge without alignment | `contact_identity_service.apply` runs; no alignment keys; the identity file is byte-identical |

## 7. Before it could be enabled (not done; not claimed)

1. **An identity evaluation of the aligned bridge**, against the identity ground-truth system (`identity-gt-infrastructure`), which is NOT_READY: no reviewers with scope.
2. **For doubles,** contact annotations that name the hitter (`CONTACT_EVALUATION_READINESS.md` §4).
3. **The court policy's own evaluation** (experiment E0) on an untouched, rights-cleared set.
4. **Your authorisation,** recorded per feature (the rollout gate: `PRODUCTION_ROLLOUT_AND_ROLLBACK.md`).

**Development observation:**

- **What happens on the stored uploads** (portrait, decoded 720×1280):
  - `upload_af9cbeec82` aligns, with 18 agreeing candidates and a median dispersion of 0.20 m (maximum 0.89 m);
  - `upload_84103b506e` and `upload_0e46ae10d1` (the same footage) have only 1 accepted candidate in their sampled frames, so they abstain (`INSUFFICIENT_CONSENSUS`) where the /1 plan accepted.
- **Why that is the intended behaviour:** one candidate cannot be checked against anything.
- **What it is not:** a measure of how often alignment abstains on real footage.
