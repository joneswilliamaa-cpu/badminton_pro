# Dashboard cache, frame dimensions and court / identity consistency

**For:** engineers and the project owner.

**Date:** 2026-10-10.

**Companion to:** `DASHBOARD_FLAGGED_ANALYSIS_INTEGRATION.md`.

## 1. Cache-key behaviour

### 1.1 Two cached functions, two caches

| route | cached function | hashed arguments | holds |
|---|---|---|---|
| legacy (default) | `_analysis(_cache_key, session_id, _labels_key)`, **unchanged** | `session_id` only. Streamlit does not hash parameters named with a leading `_`; this is pre-existing behaviour, deliberately left as it was | legacy results only |
| flagged | `_flagged_analysis(config_key, session_id, _labels_key)`, new | `config_key` and `session_id` | flagged-route results only |

**Each `st.cache_data` function has its own store,** so a legacy result can never be returned for a flagged request, or the reverse (test 07).

**Legacy invalidation is exactly as before.** Disabling everything changes no legacy result: test 02 checks the three stored analyses through the view, and `verify` checks the digests.

### 1.2 What `config_key` covers (`contact_analysis_router.key_parts`)

| component | value |
|---|---|
| route and router version | `flagged_analysis`, `contact_analysis_router/1` |
| video identity | the session id and the dashboard's own content key (`dashboard_state.cache_key`: video digest, pipeline, config and model digests, folded with the video scope) |
| every experimental flag | the five values, plus the flags fingerprint and the flags contract version |
| court policy | its id plus `court_policy/1` (quad rules), `court_shot_plan/1` and `frame_geometry/1` |
| model versions | contact and stroke model versions, **and the sha256 of both checkpoints** |
| contract and layer versions | `contact_temporal_contract/1`, `contact_features/2`, trajectory, player evidence, attribution, layers, entry point, service |
| display labels | a sha256 **digest** of the labels map. Labels change the `player_name` column, but no name enters the key |

**The key itself** is `flagged_analysis:` followed by 32 hex characters of a sha256. **No path and no name can appear in it** (test 06).

**Proven in test 06:**

- Each flag on its own changes the key, and so does the full combination.
- A different video changes it, and so do different labels and a feature-contract version bump.
- The same inputs always give the same key.

### 1.3 Switching, staleness and failures

**Switching flags in one process cannot return a stale result.** The flags and their fingerprint are in the key (test 07):

- trajectory on gives a trajectory block;
- switching to attribution gives an attribution block and no trajectory block;
- switching back reuses the earlier entry, with the same fingerprint;
- returning to legacy gives the legacy result.

**Normal operation:** both config files are read once per process, so a configuration change also needs a restart, and the restart empties both caches.

**A failed experimental result is never cached.** `contact_analysis_router.cacheable` raises `Uncacheable` from inside `_flagged_analysis`; Streamlit does not store exceptions, and `_flagged_result` returns the result for that render only. "Failed" means any of:

- the entry point failed;
- the per-shot court fell back to the legacy court;
- any experimental layer reports `LAYER_FAILED`;
- the video could not be read for its frame size.

**Test 07 shows the next request recomputes:** a forced failure is followed by a clean result, not the cached failure.

**State isolation:** nothing in the router or the layers keeps state between calls.

- **Across videos:** a run of video A after video B equals a fresh run of A (test 08).
- **Within a video:** each camera shot gets one detector pass with only its own frames and its own court. A court never crosses a cut (test 08, with a stub detector).

## 2. Frame dimensions

### 2.1 What changed

**The per-shot court's area test** (`TOO_SMALL`: a court quad under 5 % of the frame) used to assume 1280×720 whenever no size was declared, and production analyses declare none. **That default is removed.**

**The size now comes from the first decoded frame of the analysis's video,** via `contact_analysis_router.decoded_frame_geometry`. It uses OpenCV, the decoder family the pipeline used, and the result is the image shape that decoder returns.

**It is validated before any geometry check** (`court_policy.validate_frame_size`). Each side must be:

- a number;
- finite;
- whole pixels;
- between 16 and 16,384.

**It is then cross-checked against the records' own coordinates** (`court_policy.records_extent`):

- Only **detections** count. Kalman-predicted boxes are extrapolations and do drift off-frame: on `upload_84103b506e`, 30 predicted boxes extend past the 720-pixel width, up to x = 1089, while every detection stays within it.
- A detection past the frame by more than 10 % of its side means the records were measured in another coordinate frame. The size is then `INCONSISTENT_WITH_RECORDS`.

**A missing, invalid or inconsistent size** makes every shot `COURT_UNAVAILABLE` (`FRAME_DIMENSIONS_UNAVAILABLE`, plus the specific reason). **It is never replaced by a default.**

**Quads are never rescaled.** The size is used only for the area share, in the records' own pixels.

**The resolution, its source** (`DECODED_FIRST_FRAME`, `DECLARED_BY_ANALYSIS`, `DECLARED_BY_RECORD`) **and the records' extent are recorded** in `court_plan.frame_geometry` and in `contact_flags.frame_geometry`.

**This needed no change to the frozen service.** The view boundary already has the analysis, and so the video, and the size flows into the flagged entry point as an argument.

### 2.2 A correction made during this round (stated plainly)

**The first tolerance was 1 % + 2 px,** on the assumption that detector boxes are clipped to the frame. **They are not.**

**What it broke:** on one development rally, an RF-DETR person box in a close-up reached x = 1303.9 on a 1280-pixel frame, which is 1.9 % over. The 1 % rule called the frame size inconsistent and refused the whole rally (0 of 13 contacts).

**The new value is 10 % of the side.** It is above the measured 1.9 % overflow and below the smallest ratio between two common resolutions (1.33×, 1080 → 1440; 720 → 1080 is 1.5×), so a frame measured at another resolution is still caught.

**After the correction,** the development dry run reproduces the earlier diagnostic exactly: per-shot court 115 / 24 / 41, and 22 of 43 shots without a court. Every development video decodes at 1280×720, which is the size that was previously assumed.

### 2.3 Tests (test 09)

- **Each frame size gets the size-appropriate decision:**
  - 1280×720 and 720×1280 (portrait, the same area) accept a court of 54,600 px²;
  - 1920×1080 rejects it as `TOO_SMALL`;
  - the same court scaled by 1.5 is accepted at 1920×1080.
- **Invalid metadata is refused with a named reason.** The cases are 0, negative, NaN, a string, a boolean, oversize, fractional pixels and `None`.
- **Size checks that fail:**
  - no size → unavailable;
  - a declared size the detections exceed → inconsistent.
- **Size checks that pass:** a predicted box past the edge, and an unclipped detection 2 % over.
- **Decoded sizes:** read from synthetic landscape (320×176) and portrait (176×320) videos. A missing file is `VIDEO_NOT_AVAILABLE`. No path appears in the output.
- **The real portrait upload** decodes at 720×1280, which is consistent with its detections.

### 2.4 What remains

**The production upload videos are portrait (720×1280).** That is the same area as the old 1280×720 assumption, so no court decision on them changes.

**A size larger than the true frame is not detected.** Detections cannot prove a frame is not larger than they reach. Only the decoded size, which is correct by construction, guards that case.

## 3. Court and identity consistency

### 3.1 The mismatch

**What uses which court:**

- `contact_identity_service.apply` matches each contact to a track (for persistent player names) through `contact_stroke_service.court_frame_for`. That is the **legacy first-valid** court, and identity code was not changed.
- Under `court_policy: shot_consensus`, the **contacts** are found with the **per-shot** court.
- The **doubles attribution layer** always uses the per-shot plan.

**So under the flag, identity matching and contact geometry can use different courts.**

### 3.2 What the integration does about it: report it, never reconcile it

On the flagged route, with any non-default flag, the result carries `court_identity_consistency` (`court_identity_consistency/1`):

| field | meaning |
|---|---|
| `status` | `CONSISTENT` (both legacy), `POLICY_MISMATCH` (per-shot contacts **and** an identity resolution exists, so a named player came from the other court), or `NOT_APPLICABLE_NO_IDENTITY_RESOLUTION` (per-shot contacts, but no identity matching ran) |
| `contact_geometry_policy` / `identity_matching_policy` | the two courts' policies |
| `identity_behaviour` | always `UNCHANGED_LEGACY` |
| `attribution_geometry` / `attribution_aligned_with_identity` | `PER_SHOT_PLAN` / `false` when doubles attribution is on |
| `attribution_validated` | always `false` |

**The doubles attribution block also states `identity_alignment: NOT_ALIGNED…`** whenever it is present. Nothing presents court-based attribution as validated (test 10).

**The interim rules hold:**

- Identity behaviour is unchanged.
- `doubles_attribution` stays disabled.
- The provenance is recorded.

### 3.3 Proposed follow-up: `contact_identity_alignment/1` (not implemented; needs its own authorisation)

1. **A new, versioned bridge** beside `contact_identity_service` (which stays untouched as the legacy path). It reads, per contact, the court that found it: the camera-shot id and the validated quad from `court_plan`.
2. **The bridge looks up the track through that same court:**
   - `sides_by_rank` / `associate_player` with the per-shot `CourtFrame`;
   - then the identity resolution's `event_contract(track, frame)`, unchanged.
3. **It outputs the same five-field contract** (player id, persistent id, track, segment, confidence), plus `alignment_version` and `court_policy`.
4. **Gated by its own flag**, default off, and valid only when `court_policy` is `shot_consensus`. **The legacy bridge remains the default.**
5. **Evaluation before enabling:**
   - identity agreement against the identity ground-truth system (`identity-gt-infrastructure`, currently NOT_READY on people);
   - for doubles, against contact annotations that name the hitter.
   Neither exists yet.
