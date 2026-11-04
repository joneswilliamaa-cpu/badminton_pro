# Stroke Classification Training Report

Phases 3–7 deliverable. Source-specific (MODE A) temporal stroke classification.

Artefacts: `outputs/stroke_models/BFMD_{offline,online}_training_report.json`,
`outputs/stroke_windows/BFMD_{offline,online}_manifest.json`.

---

## 1. Mode: MODE A, and why

`APPROVED_STROKE_LABEL_MAPPINGS.json` records `approved_mappings: 0` of 12 with an empty
reviewer registry. `src.stroke.labels.assert_no_unification()` reads that file at the top
of every build and every training run, and **raises** if approvals ever appear without
this package being updated to handle them. So:

```json
{"classification_mode": "source_specific",
 "mode_reason": "MODE_A_ZERO_APPROVED_MAPPINGS",
 "approved_mappings": 0, "total_source_labels": 12,
 "unified_taxonomy_used": false}
```

Twelve label strings occur in **both** Han-script corpora (`平球`, `挑球`, `殺球`, `切球`,
`發短球`, `長球`, `放小球`, `擋小球`, `小平球`, `後場抽平球`, `防守回挑`, `防守回抽`).
`labels.shared_label_strings()` reports them; nothing acts on them. Two annotation teams
spelling a word the same way is not evidence they meant the same stroke.

## 2. What was trained, and what was not

| corpus | strokes | outcome |
|---|---|---|
| **BFMD** | 11,301 / 12 videos / 12 latin labels | **TRAINED** — two models (offline + online) |
| ShuttleSet22 | 52,356 / 58 videos / 19 Han labels | **NOT TRAINED** under this spec |
| S2 doubles | 1,907 / 3 videos / 15 Han labels | **NOT TRAINED** under this spec |

`labels.TEMPORAL_TRAINABILITY` records the measured reason, and
`temporal_dataset.build_dataset` **refuses** to run on the two blocked corpora rather than
producing something:

```
DatasetBuildError: ShuttleSet22 is BLOCKED_NO_CONTACT_FRAME_NO_PER_FRAME_EVIDENCE:
frame_num is the stroke's frame, which the source does not label as a contact instant.
No imagery exists, so no window can be built without fabricating one. ...
No window is fabricated for it.
```

Measured basis: **0 of 52,356** ShuttleSet22 strokes and **0 of 1,907** S2 strokes carry a
contact frame; neither corpus ships video, pose, or a per-frame shuttle track. A temporal
window over them would have to be invented. ShuttleSet22 keeps its existing tabular model
(`artifacts/shuttleset22/20260916T045933Z`, macro-F1 0.4467 over 18 classes), which is a
different feature space and is **not** comparable to the numbers below.

## 3. BFMD source taxonomy — verbatim, lexicographically indexed

Ordering is lexicographic on the **source string**, never by frequency: a frequency
ordering renumbers every class when one sample is added and a checkpoint then predicts the
right index under the wrong name.

| idx | source label | corpus n | train | val | test | unseen |
|---:|---|---:|---:|---:|---:|---:|
| 0 | block | 919 | 441 | 156 | 54 | 53 |
| 1 | clear | 606 | 444 | 79 | 12 | 49 |
| 2 | drive | 868 | 512 | 148 | 47 | 79 |
| 3 | drop | 905 | 600 | 124 | 40 | 102 |
| 4 | flick_serve | 85 | 53 | 1 | 1 | 3 |
| 5 | lift | 2098 | 1325 | 317 | 97 | 226 |
| 6 | net_kill | 93 | 50 | 20 | 5 | 6 |
| 7 | net_shot | 2875 | 1654 | 573 | 173 | 288 |
| 8 | press | 155 | 93 | 24 | 16 | 14 |
| 9 | push | 510 | 310 | 60 | 61 | 41 |
| 10 | serve | 833 | 377 | 60 | 38 | 74 |
| 11 | smash | 1354 | 866 | 196 | 68 | 137 |

Imbalance **33.8 : 1** (net_shot 2,875 vs flick_serve 85). `flick_serve` has **1** sample
in validation and **1** in test — its per-class scores there are single-sample events and
must not be read as measurements.

## 4. Temporal windows (Phase 4)

Contact frame `t` is the anchor. Two modes were built and trained **separately**:

| | OFFLINE | ONLINE (causal) |
|---|---|---|
| window | `[t-15 … t … t+15]` | `[t-30 … t]` |
| length | 31 frames (1.03 s @ 30 fps) | 31 frames (1.03 s) |
| reads future frames | **yes** | **no** |
| `causal_safe` | false | true |
| differencing | central | backward only |

Both are 31 frames so the comparison isolates *causality* rather than window size. The
checkpoint stores its mode and `stroke_inference` **refuses** to serve an offline model
under an online request:

```
StrokeInferenceError: checkpoint window mode is 'offline' but 'online' was requested.
An offline model reads frames after the contact and cannot be served causally.
```

### Window yield

10,167 windows from 11,301 labelled contacts = **90.0%**. Every loss is counted:

| reason | n |
|---|---:|
| `HITTER_NOT_ASSOCIATED_NO_CANDIDATE_ON_SIDE` | 569 |
| `HITTER_NOT_ASSOCIATED_NO_POSE` | 430 |
| `HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE` | 135 |
| **total lost** | **1,134** |

All three are player-association losses, not feature failures. A stroke whose hitter
cannot be identified produces **no sample** rather than a sample attributed to a guess.

## 5. Features (Phase 5) — 104 per frame, 3,224 per window

| group | dims | contents |
|---|---:|---|
| pose shape | 34 | 17 COCO keypoints, **bbox-relative** (scale/position invariant) |
| pose visibility | 17 | per-keypoint confidence |
| player | 6 | present flag, court x/y (feet), bbox w/h normalised, aspect |
| player kinematics | 6 | vx, vy, speed, ax, ay, accel |
| joints | 16 | wrists/elbows/shoulders in court coords + wrist speed & accel |
| shuttle | 11 | present, court x/y, vx, vy, speed, ax, ay, accel, dir sin/cos |
| interaction | 7 | shuttle→nearest-wrist, →feet, →torso, signed net distances, shuttle−player Δy, shuttle-above-head |
| opponent | 4 | present, court x/y, distance to hitter |
| context | 3 | court valid, is-contact-frame, relative position in window |

Verified on the built arrays: **0 zero-variance columns**, all values finite, and
`context.is_contact_frame` peaks at index **15** on every offline sample — the anchor is
where the schema says it is.

### Coordinates

Spatial features are in **normalised court coordinates** via a 4-point homography from the
annotated court quad onto the unit rectangle. A pixel is a statement about a camera; two
BFMD matches are both 1280×720 but their court quads differ by tens of pixels. Values
outside [0, 1] are **kept, not clipped** — a player behind the baseline is a real position,
and the shuttle in flight legitimately projects off the ground plane (measured
`shuttle.court_y` range −2.51 … 0.95), which acts as a height proxy.

### Missing evidence is masked, not imputed

Every optional group carries a `*_present` flag; when evidence is absent the flag is 0 and
the group is 0. Measured absence rate: shuttle **1.7%** of window frames, player **1.1%**.
Nothing is interpolated, forward-filled or smoothed across a gap.

### Racket features are absent, deliberately

BFMD publishes **no racket annotation family** — the unified racket directory is empty.
The two rejected alternatives and why:

* Train on racket-detector output → training on unvalidated pseudo-labels.
* Include a racket group that is always zero in training and populated at inference →
  precisely the train/inference distribution mismatch that broke the previous stroke arm.

So v1 carries no racket features and uses the **wrist** as the documented proxy
(`RACKET_STATUS` in `feature_builder.py`). Racket detections are still rendered in the
annotated video and remain available for a v2 trained on detector output throughout.

## 6. The player-association fix

The audit found `player_id: null` on **all 623,611** pose rows, and
`player_index_in_frame` is a per-frame ordering rather than an identity. The fix uses data
that was already there:

1. Every BFMD contact carries a side — `side=bottom` 5,661, `side=top` 5,640.
2. `dataset/BFMD_data/annotations/court/<video>_court.json` carries the net base line.
3. The hitter is the pose row whose **feet** fall on the annotated side of the net.

Feet, not box centre: a player lunging at the net has his head across the net line while
his feet are still on his own side, and the box centre follows the head.

Sides are **not** cached per player — measured, 24 of 24 player-video pairs show both
sides, because players change ends between games. A per-player side lookup would have been
wrong for roughly half of all strokes.

Across the window the hitter is linked frame to frame by nearest feet in court space,
walking outward from the anchor whose identity is already established. Where two candidates
sit on the same half, or the margin between them is under 0.02 court units (~27 cm), the
sample is **refused** rather than resolved by picking index 0.

## 7. Split (Phase 7) — by video, read not invented

The split comes from `badminton_dataset/unified/splits/*.txt`, which already partitions at
video level. Constructing a new one would be a second opinion about what is held out and
would make the unseen-video test meaningless.

| partition | videos | windows |
|---|---:|---:|
| train | 8 | 6,725 |
| val | 2 | 1,758 |
| test | 1 | 612 |
| unseen_video_test | 1 | 1,072 |

`verify_no_video_leakage` is run on the **built artefact** (not the manifest's intent) and
reports `{"videos": 12, "overlaps": [], "clean": true}`. `partition_of` raises if a video
is ever declared in two partitions. Training aborts on unclean leakage rather than warning.

## 8. Imbalance handling

Class-weighted **focal loss** (γ = 1.0) on the **training partition only**. Weights are
inverse-frequency normalised to mean 1.0, computed from the counts the loss actually sees:

| label | weight | | label | weight |
|---|---:|---|---|---:|
| net_shot | 0.110 | | clear | 0.409 |
| lift | 0.137 | | block | 0.411 |
| smash | 0.210 | | serve | 0.481 |
| drop | 0.302 | | push | 0.585 |
| drive | 0.354 | | press | 1.951 |
| | | | flick_serve | 3.423 |
| | | | net_kill | 3.628 |

`oversampling: none`, `synthetic_samples: none`,
`validation_and_test_distributions: unchanged as measured`. Rebalancing a validation set
would measure a corpus that does not exist.

## 9. Architecture comparison (Phase 6)

Three models, fitted on TRAIN, selected on **VALIDATION macro-F1**. TEST was not read
during training — not for early stopping, not for selection. The checkpoint records
`test_read_during_training: false`.

### OFFLINE

| arch | params | val macro-F1 | val acc | best epoch | epochs | train s |
|---|---:|---:|---:|---:|---:|---:|
| **tcn** | **303,117** | **0.6002** | 0.6786 | 21 | 33 | 18.9 |
| gru | 511,629 | 0.5887 | 0.6758 | 33 | 45 | 20.3 |
| mlp | 860,044 | 0.5353 | 0.6837 | 9 | 21 | 5.6 |

### ONLINE (causal)

| arch | params | val macro-F1 | val acc | best epoch | epochs | train s |
|---|---:|---:|---:|---:|---:|---:|
| **tcn** | **303,117** | **0.5068** | 0.5472 | 21 | 33 | 18.3 |
| gru | 511,629 | 0.4512 | 0.4801 | 4 | 16 | 7.2 |
| mlp | 860,044 | 0.4025 | 0.5023 | 12 | 24 | 6.0 |

**The MLP baseline earned its place.** It is the *largest* model and the *worst* on
macro-F1 in both modes, while matching or beating the sequence models on plain accuracy
(0.6837 offline — the best of the three). That is the imbalance signature: flattening the
window lets a model do well on `net_shot` and `lift` and give up on the rare classes. The
gap of +0.065 (offline) and +0.104 (online) macro-F1 from TCN over MLP is what the temporal
structure is worth.

**TCN selected in both modes** — best macro-F1 and the smallest of the three at 303k
parameters, receptive field 29 frames. No transformer was tried: with ~6,700 training
windows, attention has more parameters than there are samples, and its advantage over 31
frames is nil.

## 10. Determinism and environment

Seed 20260918, `cudnn.deterministic = True`, `cudnn.benchmark = False`, seeded DataLoader
generator. Python 3.13.14, torch 2.13.0+cu126, Windows 11, **NVIDIA GeForce RTX 3060**.
Both modes' three models train in under 45 s total on the 3060, so the whole comparison is
cheap to repeat.

## 11. Honest caveats

1. **Train/held-out gap.** Per-video macro-F1 is 0.867–0.924 on the 8 training videos and
   0.413–0.782 on the 4 held-out ones. The model overfits the training matches. With 12
   videos and 8 in train, more *videos* is the fix, not more capacity.
2. **One video per test partition.** Held-out per-video macro-F1 has std 0.142 (§ the
   evaluation report). Any single-partition number carries that much noise.
3. **`flick_serve` and `net_kill` are effectively unmeasured** on held-out data: 1 and 5
   test samples respectively.
4. **Racket evidence is absent** (§5).
5. **Offline is not deployable as real-time.** It reads 15 frames after the contact — half
   a second of latency. The online model is the real-time one and is 0.09–0.15 macro-F1
   worse.
