# Contact Label Validation

Phase 3 deliverable. Every BFMD contact annotation checked against the evidence actually on
disk. **Nothing was discarded; every contact is counted in some category.**

Artefact: `outputs/contact/contact_label_validation.json`
Generator: `scripts/validate_contact_labels.py`, `src/contact/labels.py`

---

## 1. Headline

| | |
|---|---:|
| total contacts | **11,301** |
| videos | 12 |
| **trainable** (window buildable, ≥1 shuttle, ≥1 pose, side known) | **11,121 — 98.41%** |
| not trainable | 180 — 1.59% |
| fully valid (no problem of any kind) | 10,598 — 93.78% |
| with at least one problem | 703 — 6.22% |
| duplicate contact frames | **0** |

The labels are in good shape. The 27% recall is not an annotation problem.

---

## 2. Identity and timing — clean

| check | result |
|---|---|
| `video_id` present | **11,301 / 11,301 (100%)** |
| `player_id` present | **11,301 / 11,301 (100%)** |
| `side` (`top`/`bottom`) present | **11,301 / 11,301 (100%)** |
| `contact_frame` ≥ 0 | 11,301 / 11,301 |
| window extends before frame 0 | **0** |
| duplicate (video, frame) pairs | **0** |

### The timestamp cross-check passed exactly

`timestamp_ms` was verified against `contact_frame × 1000 / 30` on every row.

| | |
|---|---:|
| rows consistent within one frame | **11,301 / 11,301 (100%)** |
| median absolute disagreement | **0.333 ms** |
| maximum absolute disagreement | **0.333 ms** |

0.333 ms is exactly one third of a millisecond — the rounding residue of 1/30 s expressed in
integer milliseconds. **The frame index and the timestamp describe the same instant.** This
matters because every temporal threshold downstream is expressed in frames; had the two
clocks disagreed, every measurement in this work would have been against the wrong one.

`contact_frame` and `frame_id` are the same field in this corpus — the converter writes the
`hit_inferred` layer's explicit `frame` to both — so there is no second indexing convention
to reconcile.

---

## 3. Evidence availability

Measured over a ±15 frame window, which is the window the detector will use.

| evidence | on the contact frame | anywhere in window | full 31-frame window |
|---|---:|---:|---:|
| **shuttle** | 10,869 (96.18%) | 11,285 (99.86%) | 10,173 (90.02%) |
| **pose** | 10,871 (96.20%) | 11,129 (98.48%) | 10,063 (89.05%) |
| two players posed | — | — | 8,891 (78.67%) |
| **racket** | **0 (0%)** | **0** | **0** |

### Racket annotation is absent, confirmed by measurement

```json
{"directory": "badminton_dataset/unified/annotations/racket",
 "directory_exists": true, "files": 0, "racket_annotation_available": false}
```

The directory exists and is **empty**. BFMD publishes pose, player bbox, shuttle, court, net,
shot type and hit events — no racket family. This is the single most consequential fact in
this report, and it cuts in the project's favour:

* A supervised contact detector trained on BFMD **cannot** use racket features.
* The audit established that the existing rule-based detector fails *because* it makes
  contact a function of racket detection (G4/G5/G6; median missed-contact gap 0.4969 racket
  diagonals against a 0.08 threshold).
* Therefore the learned detector is **structurally incapable of inheriting that failure
  mode.** The wrist substitutes for the racket-bearing hand, which is what the racket box was
  standing in for.

---

## 4. Problems, itemised — nothing hidden

703 contacts carry at least one problem. Every one is counted:

| problem | count | share |
|---|---:|---:|
| `NO_SHUTTLE_ON_CONTACT_FRAME` | 432 | 3.82% |
| `NO_POSE_ON_CONTACT_FRAME` | 430 | 3.81% |
| `MISSING_VIDEO_ID` | 0 | — |
| `MISSING_PLAYER_ID` | 0 | — |
| `MISSING_SIDE` | 0 | — |
| `MISSING_STROKE_LABEL` | 0 | — |
| `MISSING_TIMESTAMP` | 0 | — |
| `TIMESTAMP_FRAME_MISMATCH` | 0 | — |
| `NEGATIVE_FRAME` | 0 | — |
| `WINDOW_BEFORE_FRAME_ZERO` | 0 | — |

The two non-zero problems overlap heavily and concentrate on **serves**. Inspected examples
from the first video:

```
frame 16201  serve        NO_POSE_ON_CONTACT_FRAME
frame 17691  serve        NO_SHUTTLE_ON_CONTACT_FRAME, NO_POSE_ON_CONTACT_FRAME
frame 19169  flick_serve  NO_POSE_ON_CONTACT_FRAME
frame 20082  serve        NO_SHUTTLE_ON_CONTACT_FRAME, NO_POSE_ON_CONTACT_FRAME
```

This is coherent: a serve opens a rally, and both the shuttle track and the pose track begin
*at or just after* the rally's first frame. The contact that starts the rally therefore sits
at the very edge of the annotated evidence.

**These are difficult examples, not bad labels.** They are retained wherever a window can
still be built (the window only needs ≥1 shuttle and ≥1 pose frame), which is why the
trainable rate is 98.41% while the fully-valid rate is 93.78%.

---

## 5. Per stroke type

| stroke | contacts | trainable | rate |
|---|---:|---:|---:|
| net_shot | 2,875 | 2,837 | 98.68% |
| lift | 2,098 | 2,078 | 99.05% |
| smash | 1,354 | 1,344 | 99.26% |
| block | 919 | 914 | 99.46% |
| drop | 905 | 900 | 99.45% |
| drive | 868 | 850 | 97.93% |
| **serve** | 833 | 770 | **92.44%** |
| clear | 606 | 605 | 99.83% |
| push | 510 | 497 | 97.45% |
| press | 155 | 153 | 98.71% |
| net_kill | 93 | 91 | 97.85% |
| flick_serve | 85 | 82 | 96.47% |
| **total** | **11,301** | **11,121** | **98.41%** |

`serve` is the worst at 92.44% and `flick_serve` second at 96.47% — the rally-edge effect
from §4. Every other class is above 97%.

**Note the contrast with the rule-based detector's miss profile.** That detector misses
*smash* 76%, *clear* 77% and *serve* 76% while missing *net_kill* only 7%. Label availability
here is 99.26% for smash and 99.83% for clear. **The strokes the detector misses are not the
strokes whose labels are weak.** The two distributions are close to opposite, which rules out
label availability as an explanation for the recall profile and points back at the proximity
gate.

---

## 6. Corpora refused as contact ground truth

| corpus | strokes | contact frames | refused because |
|---|---:|---:|---|
| **ShuttleSet22** | 52,356 | **0** | `frame_num` is the stroke's frame; the source does not label it a contact instant |
| **S2 doubles** | 1,907 | **0** | `start_frame`/`end_frame` bound a window; the source marks no contact moment |

`src/contact/labels.load_contacts` **raises** on either:

```
ContactLabelError: ShuttleSet22 carries no contact instant: 0 of 52,356 strokes carry a
contact_frame; `frame_num` is the stroke's frame and the source does not label it a contact
instant. Using it as contact ground truth would be inventing the label.
```

Only BFMD is used, as Phase 2 directs.

---

## 7. What the dataset builder will and will not get

| | count |
|---|---:|
| positives available | **11,121** |
| positives lost to absent evidence | 180 |
| labels requiring no repair | 11,301 |

The 180 losses are reported, not silently dropped, and the builder reports its own rejections
separately so the two accountings can be reconciled.

**Conclusion: the contact labels are sound. 98.41% are usable, identity and timing are
exact, there are no duplicates, and the only material gap — 3.8% missing shuttle or pose on
the contact frame itself — concentrates on rally-opening serves for a structural reason. The
recall problem is downstream of the labels.**
