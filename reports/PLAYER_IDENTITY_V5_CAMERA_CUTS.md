# Player identity V5 - camera cuts

## 1. Detection

V5 builds a `CAMERA_CUT` event for every scene boundary. Each event records the frame,
timestamp, confidence, previous / new shot id, the reason, the detectors that fired, and the
pixel signal (see PLAYER_IDENTITY_V5_ARCHITECTURE.md section 2).

**No labelled cut ground truth exists.** Detection and confidence are therefore NOT_VALIDATED.
The counts below are what the detectors report, not a measured accuracy.

| clip | role | cuts | hard (pixels) | hard (shot detector + pixels) | shot detector only | gradual (pixels) | confidence range | below 0.5 |
|---|---|---|---|---|---|---|---|---|
| upload_85833c4c32 | development | 11 | 3 | 2 | 3 | 3 | 0.48-0.95 | 2 |
| video5_s0 | regression | 4 | 1 | 2 | 0 | 1 | 0.48-0.95 | 1 |
| upload_acde4ff912 | regression | 0 | - | - | - | - | - | - |
| upload_0e46ae10d1 | regression | 2 | 0 | 0 | 0 | 2 | 0.48-0.49 | 2 |
| heldout_compilation_560 (full 180 s) | consumed | 19 | 19 | 0 | 0 | 0 | 0.69-0.95 | 0 |
| heldout_ashith_1000 | consumed | 4 | 2 | 0 | 0 | 2 | 0.48-0.95 | 2 |
| v4_dev_compilation_120 | new, development | 12 | 12 | 0 | 0 | 0 | 0.66-0.89 | 0 |
| v4_val_ashith_140 | new, validation | 13 | 9 | 2 | 0 | 2 | 0.48-0.95 | 1 |

**Findings.**

- The perception shot detector fires on 0-5 boundaries per clip.
- The pixel detector finds 4-19 per 180 s.
- Highlights compilations cut every 9-15 s.
- A gradual transition (a graphic or wipe) appears as a start / end pair of boundaries a few
  frames apart, for example Tokyo f226 / f229. That leaves a 3-frame scene: V5 reports it, and
  the cross-cut metrics ignore scenes with fewer than 15 labelled observations of a person.
- Weak boundaries (below 0.5) are labelled `LOW_CONFIDENCE_BOUNDARY` but still separate scenes.
- **Not run on the new final test** (`v4_test_compilation_900`). It stays untouched until the
  human ground truth exists.

## 2. Validation clip integrity (brief section 28)

The validation clip `heldout_compilation_560` first crashed at 713.8 s, producing 154 of 180 s.
It was reprocessed in full and verified (`heldout_compilation_560_full.verification.json`,
VERIFIED):

| check | result |
|---|---|
| frames | 5,400 / 5,400 |
| frame indices | 16800-22199, contiguous |
| timestamps | 560.0-739.97 s (180.0 s) |
| schema validation (frozen contract) | 0 errors |
| shot features on invalid-court frames | 2 withheld (including the crash frame 21413), 0 leaks |
| the 4,613 frames of the first run | identical in the reprocess, so the frozen labels apply to them unchanged |
| identity records | legacy and V4 resolve all 5,400 frames |
| camera-cut records | 19 events |
| tracklets | 31 (legacy) |

The clip is used only as consumed supporting evidence. Its labels cover the first 4,613 frames
and are model-made.

## 3. Cross-cut identity: before (legacy / V4) and after (V5)

### 3.1 Labelled clips

**Returning event:** a labelled player who carried an id before a cut and has at least 15
observations in the scene the cut opens.

**Successful re-identification:** the scene's majority id equals the player's last id before
the cut.

| clip | arm | returning events | re-identified | failed (uncertain / merge / split) | cross-cut identity accuracy | cross-cut false merges |
|---|---|---|---|---|---|---|
| development | legacy | 10 | 0 | 9 / 0 / 1 | 0.000 | 0 |
| | V4 | 10 | 2 | 7 / 0 / 1 | 0.137 | 0 |
| | **V5** | 10 | 2 | 7 / 0 / 1 | 0.137 | 0 |
| video5 singles | V4 | 6 | 3 | 1 / 0 / 2 | 0.501 | 0 |
| | **V5** | 6 | **4** | 1 / 0 / 1 | **0.789** | 0 |
| Tokyo singles | V4 | 2 | 2 | 0 / 0 / 0 | 1.000 | 0 |
| | **V5** | 2 | 2 | 0 / 0 / 0 | 1.000 | 0 |
| consumed validation (compilation) | V4 | 68 | 0 | 63 / 0 / 5 | 0.000 | 0 |
| | **V5** | 68 | **22** | 35 / **11** / 0 | 0.305 | **11** |
| consumed test (Ashith) | V4 | 6 | 3 | 3 / 0 / 0 | 0.509 | 0 |
| | **V5** | 6 | **6** | 0 / 0 / 0 | **1.000** | 0 |

All 11 cross-cut false merges on the consumed validation clip are between same-kit teammates.
Cross-team merges are zero everywhere (FAILURE_ANALYSIS F-V5-1).

### 3.2 Confirmed-identity coverage

This is the brief's "85-93% unconfirmed" problem: the share of player observations whose
canonical state is CONFIRMED_PLAYER.

| clip | legacy | V4 | V5 | V5: any id (incl. pending) |
|---|---|---|---|---|
| new development (label-free, in-court obs) | 0.070 | 0.081 | **0.162** | 0.370 |
| new validation (label-free, in-court obs) | 0.149 | 0.114 | **0.426** | 0.799 |
| consumed validation (labelled) | 0.128 | 0.105 | 0.184 | 0.563 |
| consumed test (labelled) | 0.680 | 0.438 | 0.637 | 0.993 |
| development (labelled) | 0.465 | 0.370 | 0.333 | 0.500 |
| video5 (labelled) | 0.887 | 0.807 | 0.646 | 0.886 |
| Tokyo (labelled) | 0.990 | 0.726 | 0.639 | 0.990 |

**Unconfirmed share on the new footage:**

| clip | legacy / V4 | V5 |
|---|---|---|
| development | 93% / 92% | 84% |
| validation | 85% / 89% | 57% |

**Why "confirmed" is lower than "any id".** V5 deliberately keeps a RECOVERY_PENDING interval
from a cut until its evidence alone is decisive: at least 30 real frames, up to the whole chain.
The identity is assigned and certainty is pending; these frames are not counted as confirmed.

- That is why V5's confirmed coverage can be below V4's on clips where V4 already linked the
  same players without checking: video5, Tokyo.
- On video5 V5's links are more often right: cross-cut identity accuracy 0.79 vs 0.50.
- The window was declared before any V5 run and was not shortened to raise this number.
