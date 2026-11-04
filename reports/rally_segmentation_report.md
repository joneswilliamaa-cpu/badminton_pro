# Rally Segmentation Report

Phases 11–15 deliverable. Contact-anchored rally segmentation, calibrated against
source-stated boundaries and evaluated on held-out videos.

Artefacts: `outputs/rally/BFMD_rally_policy.json`,
`outputs/rally/BFMD_rally_evaluation.json`,
`outputs/rally/BFMD_rally_failure_isolation.json`.

---

## 1. Read this first: what the headline number does and does not mean

**Held-out rally F1 = 1.000 across 4 videos (402 annotated, 402 predicted, 0 FP, 0 FN),
temporal IoU 0.941.**

That number is produced with **ground-truth contact events as input.** The segmenter is
contact-anchored, so supplying correct contacts tells it where the rallies are. It is a
legitimate and useful measurement — *given a working contact detector, can the segmenter
place boundaries correctly?* — and the answer is yes, to within about 6 frames.

It is **not** a measure of rally detection from raw video. That number is in
`reports/stroke_rally_integration_report.md`, it is much lower, and the difference is the
contact layer, not the segmenter.

Anyone quoting 1.000 without that sentence is misreporting this work.

---

## 2. Architecture (Phase 11)

A rally is represented exactly as Phase 11 asks:

```
RALLY
 ├── start          (contact-anchored, optionally back-dated to the shuttle's appearance)
 ├── stroke 1       (contact event + its stroke label, if any)
 ├── stroke 2
 ├── ...
 └── end            (confirmed quiet period, camera cut, or end of video)
```

### What it consumes

| signal | role |
|---|---|
| **contact events** | **the anchor.** A rally opens on a contact and never on anything else |
| shuttle visibility | keeps the rally alive; drives one of the two end clocks |
| temporal gaps | the end condition, in seconds, converted with source fps |
| player activity | recorded, non-deciding |
| camera cut | opens the end window (still needs confirmation) |
| stroke events | **carried on the record, read by no transition** |
| source rally annotations | calibration and evaluation only, never at inference |

### Why contact-anchored rather than shuttle-anchored

The existing layer's own report records the decisive negative control: a **football** clip
produced **3 rally candidates — the same count as real badminton**, because the shuttle
detector false-fires and court validity does not discriminate the sport (real 1080p
badminton validated on 6/240 frames, *worse* than football's 3/240). Its conclusion was that
it "does not detect badminton, and no signal currently available to it does."

A contact event is a much stronger badminton prior. Measured consequence:
`test_shuttle_presence_alone_never_opens_a_rally` pushes 300 frames of continuous
shuttle-and-player activity through the machine and gets **zero** rallies.

`src/components/rally_segmentation.py` was **not modified.** It remains as shipped.

---

## 3. State machine (Phase 12)

```
IDLE
 │  contact observed
 ▼
RALLY_ACTIVE ◄──────────────────┐
 │  shuttle quiet AND           │  contact or shuttle returns
 │  contact quiet               │  (HYSTERESIS — recovery, not a new rally)
 ▼                              │
RALLY_END_CANDIDATE ────────────┘
 │  the quiet period survives the confirmation window
 ▼
RALLY_COMPLETE   (terminal; auto-resets to IDLE on the same frame)
```

`LEGAL_TRANSITIONS` is declared, and a move outside it raises `IllegalTransition` rather
than degrading — a graph violation is a bug, not a degraded input.

`RALLY_COMPLETE` auto-resets, so a closed rally's object is released on the frame it closes.
Reopening is structurally impossible: by the next frame there is no state that leads back to
it, and only `_open_rally` creates one, which always mints a fresh sequence number. Rally
ids are `sha1(video | policy | start_frame | sequence)` and the sequence is monotonic, so an
id can never be reissued.

### The hysteresis is the load-bearing part

Reaching `RALLY_END_CANDIDATE` is **not** ending. Recovery is a first-class edge, and
`end_candidate_entries` / `recoveries` are counted on every rally so the behaviour is visible
rather than assumed. On the 8 training videos the machine entered `END_CANDIDATE` 656 times
and completed 651 rallies — the difference is recoveries that correctly did not become
boundaries.

---

## 4. Calibration (the thing the original gate said was impossible)

The shipped layer refuses to run because five parameters are null and, in its words, *"no
rally ground truth exists to calibrate a start threshold or an end gap against."* That
premise was false — see `reports/rally_failure_audit.md`. 1,265 source-stated rally intervals
exist.

`src/rally/calibrate.py` fits the thresholds by coordinate sweep over declared grids,
**on TRAIN videos only.** Passing any other partition raises:

```
CalibrationError: calibration partition is 'test'. Thresholds are fitted on TRAIN only;
fitting on 'test' would contaminate the evaluation that reads it.
```

The **evaluation constants were declared before the search** and are not tuned by it —
`iou_threshold = 0.5`, `tolerance_frames = 15` — because fitting the ruler alongside the
thresholds would let the search choose how it is measured.

### Fitted policy

| parameter | value | meaning |
|---|---:|---|
| `shuttle_gap_seconds` | 1.0 | shuttle absent this long before its clock is quiet |
| `contact_gap_seconds` | 1.6 | no contact this long before its clock is quiet |
| `end_confirm_seconds` | 0.4 | both must stay quiet this long to complete |
| `start_backdate_seconds` | 1.2 | how far before the opening contact the rally starts |
| `minimum_duration_seconds` | 0.5 | shorter rallies are flagged, not dropped |
| `minimum_contacts` | 1 | declared, not fitted |
| `end_on_camera_cut` | true | declared, not fitted |

53 evaluations, 8 videos. Train score: mean rally F1 **0.9940**, min 0.9778, temporal IoU
0.9366, mean absolute boundary error 6.59 frames.

Only `start_backdate_seconds` moved from its seed (0.5 → 1.2). The other four were already
at their optimum, and the sweep history in the artefact shows the optimum is flat — which is
worth more than a sharp one, because it means the result does not hinge on a lucky value.

### Per-video, train

| video | annotated | predicted | rally F1 | IoU | start err | end err |
|---|---:|---:|---:|---:|---:|---:|
| KAPAL-API-Indonesia-Open-2025-Antonsen-vs-Chou-F | 77 | 77 | 1.0000 | 0.948 | 6.84f | 3.79f |
| KAPAL-API-Indonesia-Open-2025-Chou-vs-Kunlavut-SF | 81 | 81 | 1.0000 | 0.952 | 5.67f | 4.91f |
| PETRONAS-Malaysia-Open-2025-Naraoka-vs-Antonsen-SF | 70 | 69 | 0.9928 | 0.937 | 10.10f | 8.07f |
| PETRONAS-Malaysia-Open-2025-Shi-vs-Antonsen-F | 65 | 65 | 1.0000 | 0.933 | 7.52f | 5.95f |
| PETRONAS-Malaysia-Open-2025-Shi-vs-Li-SF | 96 | 95 | 0.9948 | 0.946 | 7.42f | 5.32f |
| VICTOR-China-Open-2025-Chou-vs-Shi-SF | 76 | 74 | 0.9867 | 0.944 | 5.26f | 3.88f |
| YONEX-All-England-Open-2025-Lee-vs-Lanier-SF | 113 | 112 | 0.9778 | 0.918 | 7.09f | 7.01f |
| YONEX-All-England-Open-2025-Shi-vs-Lee-F | 78 | 78 | 1.0000 | 0.915 | 9.28f | 7.32f |

---

## 5. Evaluation (Phase 14)

Truth is source-stated only. `evaluate_video` **raises** if handed a derived boundary:

```
RallyEvaluationError: 77 truth interval(s) carry boundary_source ['derived'] rather than
'ground_truth'. A derived boundary is a computation and scoring against it would measure
the derivation, not the segmenter.
```

### Held-out, 4 videos (val ×2, test ×1, unseen ×1)

| metric | value |
|---|---|
| annotated rallies | 402 |
| predicted rallies | 402 |
| matched | 402 |
| false positives | 0 |
| false negatives | 0 |
| **pooled rally precision / recall / F1** | **1.000 / 1.000 / 1.000** |
| rally F1 per video | mean 1.000, std 0.000 |
| temporal IoU per video | mean **0.941**, min 0.932, max 0.956, std 0.009 |
| start-frame error, mean abs per video | **6.31 frames** (~210 ms), range 4.50 – 7.28 |
| end-frame error, mean abs per video | **5.22 frames** (~174 ms), range 3.26 – 6.57 |
| over-segmentation rate | 0.000 |
| under-segmentation rate | 0.000 |

At the declared 15-frame tolerance on the test video: start within tolerance 89.6%, end
96.1%.

Boundary error is **systematically signed**: starts run late (mean +7.3 frames on one video)
and ends run early (mean −3.8). Both make the predicted rally slightly narrower than the
annotation, which is expected — the annotator brackets the rally generously, and the machine
anchors on the first and last observable evidence. The IoU of 0.94 is that narrowing, not
misplacement.

### Held out scoring higher than train

Train mean F1 0.994 vs held-out 1.000. Not a generalisation gain: the training set contains
the 113-rally video that scores 0.978, which is the hardest in the corpus. With 4 held-out
videos the F1 ceiling is reached trivially, and the informative number is the IoU spread
(std 0.009), which is genuinely tight.

### What is excluded, and why

| corpus | excluded because |
|---|---|
| **ShuttleSet22** (4,944 rallies) | boundaries are **derived** from first/last stroke frame; the converter documents them as narrower than the rally. `evaluate_video` refuses them. |
| **S2** (207 rallies) | boundaries are source-stated and usable, but S2 ships **no video and no per-frame shuttle track**, so the segmenter has no evidence to run on. |

So the measurement rests on BFMD alone: 12 videos, 1,058 rallies, all 1280×720 BWF
broadcast at 30 fps.

---

## 6. Failure isolation (Phase 17), measured on a held-out video

Evidence is **deleted**, never synthesised — a deleted detection is exactly what a detector
dropout produces. Seeded and repeatable. Video: the test-partition match, 75 annotated
rallies.

### A bad stroke classification cannot affect a boundary

| condition | rallies | boundaries identical |
|---|---:|---|
| real stroke labels | 75 | — |
| every label removed | 75 | **yes** |
| every label replaced with a wrong one | 75 | **yes** |

This is structural, not statistical: `_decide` is pure and never reads `stroke_label`.
`test_the_state_machine_decision_never_reads_a_stroke_label` asserts that two evidence
frames differing only in the label produce the identical transition.

### A missed shuttle detection does not terminate a rally

| shuttle dropped | rallies | rally F1 | IoU | start err |
|---:|---:|---:|---:|---:|
| 0% | 75 | 1.000 | 0.938 | 7.28f |
| 10% | 75 | 1.000 | 0.937 | 7.32f |
| 30% | 75 | **1.000** | 0.934 | 7.47f |
| 50% | 75 | 1.000 | 0.931 | 7.63f |
| 70% | 75 | 1.000 | 0.920 | 8.08f |
| 90% | 75 | 0.987 | 0.888 | 8.81f |

Shuttle recall in this repository plateaus near **0.68** — a 32% miss rate — and at 30%
deletion the F1 is still exactly 1.000. A rule that ended a rally on the first missing
detection would have ended roughly a third of all rallies mid-flight.

### A missed contact event does not terminate a rally

| contacts dropped | rallies | rally F1 | IoU | start err |
|---:|---:|---:|---:|---:|
| 0% | 75 | 1.000 | 0.938 | 7.28f |
| 20% | 75 | **1.000** | 0.931 | 8.57f |
| 30% | 74 | 0.993 | 0.926 | 9.74f |
| 50% | 73 | 0.986 | 0.907 | 14.78f |
| 70% | 67 | 0.901 | 0.879 | 24.19f |
| 90% | 38 | 0.584 | 0.844 | 42.27f |

### Both together

| both dropped | rallies | rally F1 | IoU |
|---:|---:|---:|---:|
| 10% | 75 | 1.000 | 0.933 |
| 30% | 74 | 0.993 | 0.926 |
| 50% | 70 | 0.966 | 0.908 |
| 70% | 64 | 0.921 | 0.868 |
| 90% | 50 | 0.544 | 0.752 |

Degradation is graceful and monotonic. The asymmetry is informative: the segmenter is far
more tolerant of shuttle loss than contact loss, because contacts are the anchor. Losing
**all** contacts yields **zero** rallies rather than rallies invented from shuttle motion —
which is the correct failure, not a graceful one.

---

## 7. The rally record (Phase 13)

Every required field is present, and `boundary_source` is always one of
`ground_truth` / `predicted` / `derived`. A record emitted by this segmenter is always
`predicted`; it never claims `ground_truth`.

```json
{
 "rally_id": "rally_0001_fb86412b69",
 "video_id": "KAPAL-API-Indonesia-Open-2025-Anders-Antonsen-DEN-3-vs.-Chou-Tien-Chen-TPE-6-F",
 "start_frame": 16195, "end_frame": 16828,
 "start_timestamp_ms": 539833.3, "end_timestamp_ms": 560933.3,
 "duration_ms": 21100.0,
 "stroke_count": 25,
 "players": ["Chou Tien Chen", "Anders Antonsen"],
 "winner": "Chou Tien Chen",
 "ending_shot": null,
 "boundary_source": "predicted",
 "winner_ground_truth": "Chou Tien Chen",
 "winner_predicted": null,
 "winner_derived": null,
 "validation_status": "NOT_VALIDATED"
}
```

(Annotated boundary for that rally: 16192–16830. Start error +3 frames, end error −2.)

---

## 8. Winner (Phase 15)

Only explicit source labels are used. Four separate fields, never merged:

| field | populated from |
|---|---|
| `winner_ground_truth` | the source's explicit winner (`caption last_shot.rally_winner`) |
| `winner_derived` | rows the corpus computed from a score delta (`winner_is_derived: true`) |
| `winner_predicted` | **always null** |
| `winner` | mirrors `winner_ground_truth` **only** |

`winner` deliberately does not fall back to `winner_derived`, so a consumer reading the short
field cannot pick up an inference. There is no code path that infers a winner from the last
player to touch the shuttle, from court position, or from the stroke classifier —
`test_winner_predicted_is_always_null` passes an outcome payload that *tries* to set
`winner_predicted` and asserts it is discarded.

Measured coverage on BFMD: 1,053 of 1,058 winners are explicit, 5 are derived.

---

## 9. The two bugs this work fixed

**Scanner blindness.** `src/eval/rally_corpus.scan_for_rally_labels` omitted `.jsonl`, so it
returned 12 candidates and missed the 6,209-interval corpus. With `.jsonl` added plus CSV
header-column matching it returns 1,392, including S2's `RallySeg.csv`
(`['end', 'score', 'start']`). Refusal semantics were left untouched — `label_usability`,
`build_split_or_refuse`, `FrozenAccessLedger` and `promotion_decision` are unchanged, so the
`AUTHORITY` blocker and the undeclared frozen tolerance still refuse promotion. Widening the
scan also newly exposed 23 pipeline-output artefacts carrying predicted rally ids; those are
now excluded by directory, because scoring a system against its own predictions is the most
circular failure available.

**The rally_id join.** BFMD strokes use `g1_r0` and rallies `game1_r0` (0 of 1,058
intersecting); S2 uses `set1.csv::1` against `1_01_00` (0 of 207). Frame containment replaces
the id match and binds **11,301 of 11,301** BFMD contacts with 0 unbound and 0 ambiguous. The
id rule is kept as a cross-check and agrees on all 978 contacts of the probe video with 0
disagreements. For S2 `normalise_rally_id` returns `None` rather than guessing.

---

## 10. What is still not established

1. **End-to-end rally detection from video is a different and much weaker number.** See the
   integration report. Everything above assumes correct contacts.
2. **BFMD only.** 12 videos, one broadcast style, 30 fps, singles. S2's 207 real boundaries
   are unusable here for lack of video; ShuttleSet22's 4,944 are derived.
3. **The frozen promotion gate is still shut, correctly.** `AUTHORITY` requires two
   independent human reviewers and this corpus was annotated once by its own authors;
   `matching_tolerance_seconds` for the frozen evaluation remains undeclared by an owner.
   Nothing here promotes the layer, and `RALLY_SEGMENTATION_DECISION_LOCK.json` is untouched.
4. **No negative control was re-run.** The football-clip control that embarrassed the old
   layer was not repeated against this one. The contact anchor should make it pass trivially —
   no contacts, no rallies — but *should* is not *measured*.
5. **Camera cuts are untested against ground truth.** The annotation corpus carries no
   shot-boundary track, so `end_on_camera_cut` was calibrated with `camera_cut` false on every
   frame. Its behaviour is exercised only by unit tests and by the live-perception path.
6. **`ending_shot` is always null.** The corpus does not populate it, and it is not inferred.
