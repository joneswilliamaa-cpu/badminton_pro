# CONTACT CANDIDATE DATASET SPECIFICATION

**Component:** `MULTI_FRAME_CONTACT_CANDIDATE_DETECTION`
**Status:** infrastructure built, **66 blind packets generated, 0 labels present**
**Consequence:** `CONTACT_CLASSIFICATION = NOT_MEASURED`

---

## 1. The audit that comes first: there is no existing contact ground truth

Searched the repository for hit/contact annotations — `hit_frame`, `contact_frame`, `is_hit`,
`HIT`, `CONTACT`, `stroke` — and read every label set under `outputs/**/labels/`.

| Existing label set | What it actually labels | Usable as contact ground truth? |
|---|---|---|
| `outputs/shuttle_association/labels/` (111 episodes) | whether a shuttle is correctly *associated* with a player–racket pair | **No.** Association is a per-frame hypothesis; the report that produced it states in terms that it is "NOT a claim that the racket touched the shuttle" |
| `outputs/shuttle_validity/labels/` (35 labelled) | `REAL_SHUTTLE` / `RACKET_CONFOUNDER` / `OTHER` / `UNCERTAIN` | **No.** Labels what the *object* is, not whether it was struck |
| `outputs/identity*/`, `outputs/cross_shot/` | player identity continuity | No |
| `outputs/pose_accuracy/`, `outputs/pose_quality/` | keypoint positions and pose quality | No |
| `dataset/`, `dataset_clean/`, `rfdetr_data/` | person / racket / shuttle bounding boxes | No |

Three existing documents independently state that contact detection is out of scope and
unimplemented (`UNIFIED_PIPELINE_ARCHITECTURE.md`, `SYSTEM_STATUS_AUDIT.md`, and
`src/components/shuttle_association.py`, which says contact detection "is a separate component
that does not exist yet, and nothing here should be treated as a down payment on it").

**Therefore no accuracy claim about contact is made anywhere in this task.** Not precision, not
recall, not F1, not AP, not false-event rate, not event timing error. The schema actively
rejects the field names that would imply one (`hit`, `contact`, `is_contact`, `probability`,
`confidence`, `contact_probability`, `calibrated_probability`).

---

## 2. What was built instead

`scripts/make_contact_packets.py` produces a **blind, temporal, two-stratum review corpus**:

```
outputs/contact_detection/review_packets/cp_0001..cp_0066/packet.json   the blind packets
outputs/contact_detection/review_packets/index.json                    the corpus record
outputs/contact_detection/review_sheets/cp_XXXX.jpg                    blind contact sheets
outputs/contact_detection/keys/packet_key.json                         the join key, SEPARATE
```

### 2.1 Composition as generated

| | packets |
|---|---|
| `MODEL_POSITIVE` — a window the policy flagged | **34** |
| `MODEL_NEGATIVE_NEAR_RACKET` — the shuttle was at a racket and the policy said nothing | **32** |
| **total** | **66** |

Per clip, with the split each belongs to:

| clip | split | resolution | flagged windows | near-miss windows | sampled |
|---|---|---|---|---|---|
| `video2_edwin` | development | 1280×720 | 36 | 92 | 8 + 8 |
| `video1_kff` | development | 1920×1080 | 28 | 34 | 8 + 8 |
| `video4_allindia` | validation | 1280×720 | 44 | 67 | 8 + 8 |
| `video3_usopen` | validation | 1920×1080 | 1 | 0 | 1 + 0 |
| `video5_lindan` | frozen test | 1280×720 | 26 | 110 | 8 + 8 |
| `video21_amateur` | frozen test | 1920×1080 | 0 | 0 | 0 + 0 |
| `night_portrait` | frozen test | 720×1280 | 1 | 0 | 1 + 0 |

### 2.2 Why negatives are sampled, and why they are *near-miss* negatives

A packet set built only from model positives can measure **precision** and can never measure
**recall**: a contact the policy missed is not in the set to be found. So near-racket windows the
policy did *not* flag are sampled too.

They are restricted to windows where **proximity was satisfied** — the shuttle really was within
the measured trigger distance of a racket — because a window with no racket near the shuttle is
not a plausible missed contact and would only pad the corpus with easy negatives that inflate
any accuracy number later computed from it.

---

## 3. Blinding — what a packet cannot contain

| Hidden | Why |
|---|---|
| `status` | a reviewer shown `HIGH_EVIDENCE` is no longer an independent reviewer |
| `score` | the same leak with a number on it |
| every feature value: direction change, speed change, gap, containment, relative motion | these *are* the model's reasoning |
| thresholds / the operating point | absent from the packet entirely |
| `reasons` | they name the rule that fired |
| `event_id`, `event_key` | derived from the event frame; would let packets be joined to the model output *before* labelling |
| **sampling stratum** | the single largest available leak — it lives in a separate key file the packets do not reference |
| **ordering** | packet ids are assigned *after* a deterministic shuffle (seed `20260826`), so position in the set encodes no rank, score or stratum |

The brief requires that the visualisation not be coloured by hidden ground-truth labels. This
goes further and hides the **model's own verdict** as well, because there are no ground-truth
labels to leak — so the model's output is the only thing that *could* bias a review.
`scripts/visualise_contact_candidates.py --mode blind` obeys the same rule and additionally
names its files `blind_0001.jpg…` rather than by event id.

### 3.1 What a packet does contain

Geometry and time only, in **source video pixels**:

```json
{
  "packet_id": "cp_0001",
  "clip": "video4_allindia", "width": 1280, "height": 720, "fps": 30.0,
  "coordinate_space": "SOURCE_VIDEO_PIXELS",
  "centre_frame_index": 87, "centre_timestamp_s": 2.8999,
  "context_frames_each_side": 12,
  "frames": [
    { "frame_index": 87, "offset_from_centre": 0, "shuttle_detected": true,
      "shuttle_state": "DETECTED", "shuttle_bbox": [234.88, 593.3, 249.88, 609.33],
      "racket_bboxes": [[236.12, 480.38, 284.75, 549.84], [627.5, 287.16, 652.0, 312.19]] }
  ],
  "question": "...does a RACKET CONTACT occur at the centre frame (offset 0), plus or minus one frame?",
  "labels_allowed": ["CONTACT", "NO_CONTACT", "AMBIGUOUS", "UNCERTAIN"],
  "label": null, "reviewer": null, "pass_number": null,
  "reviewer_confidence": null, "reviewer_notes": null,
  "adjudication_status": "NOT_REVIEWED", "adjudicated_label": null, "adjudicator": null
}
```

`shuttle_state` is included deliberately. A reviewer must be able to tell *"the shuttle was not
detected on this frame"* from *"the shuttle was here"*, or the motion is unreadable — and that is
a **detector** fact, not a model verdict.

### 3.2 Temporal context is wider than the decision window

Each packet spans **±12 processed frames** around the frame in question — 25 frames, roughly
0.8 s at 30 fps — against a decision window of 3 + 1 + 3. A reviewer judging whether the flight
changed needs to see the flight *before and after* the window the policy used, not only the
window itself. Asserted by
`test_packets_are_temporal_clips_not_single_frames`.

---

## 4. Why no label is filled in

Deliberate, and it is the honest state rather than an omission:

1. **The reviewer would not be independent.** The same automated process that designed the
   policy, selected its thresholds and generated these candidates would be scoring them. That
   does not measure agreement, it manufactures it.
2. **The task is genuinely hard perceptually.** Deciding whether a racket touched a shuttle from
   a 25-frame strip, at 8–16 px shuttle size, with the shuttle undetected on a third of frames,
   is not a task where a confident label can be produced by inspection.
3. **This repository has already been burned by exactly this.** `small_shuttle_visibility_labels.py`
   carries an explicit disclosure that its "evaluator" was the automated agent working from a
   rendered contact sheet and "is NOT an independent human annotator". Repeating that pattern and
   then computing precision from it would produce a number with no evidentiary value.

So `label`, `reviewer`, `pass_number`, `reviewer_confidence`, `adjudication_status` and
`adjudicated_label` ship **empty**, `index.json` records `labels_present: 0`, and
`test_packet_labels_are_unfilled_and_that_is_declared` fails if any of that changes silently.

---

## 5. The labelling protocol these packets are built for

### 5.1 Reviewers and passes

| Field | Meaning |
|---|---|
| `reviewer` | an identifier for the person labelling. Must not be the process that built the model |
| `pass_number` | 1 for the first independent pass, 2 for a second independent reviewer |
| `reviewer_confidence` | the reviewer's own confidence, recorded separately from the label |
| `reviewer_notes` | free text |
| `adjudication_status` | `NOT_REVIEWED` → `AGREED` / `DISAGREED` → `ADJUDICATED` |
| `adjudicated_label` | only set when passes 1 and 2 disagreed and a third party resolved it |
| `adjudicator` | who resolved it |

Two independent passes are required before any accuracy number is computed, and inter-reviewer
agreement is reported **alongside** it. A single-pass corpus cannot distinguish a hard example
from a wrong model.

### 5.2 Label definitions given to the reviewer

- **`CONTACT`** — the shuttle's flight changes at the centre frame (±1) and a racket caused it.
- **`NO_CONTACT`** — no contact at the centre frame. Explicitly includes two cases the reviewer
  is told about: a shuttle passing close to a racket without its flight changing, and a shuttle
  box that sits inside a racket box and moves *with* the racket for several frames, which is the
  known racket-head detector artefact.
- **`AMBIGUOUS`** — a contact may have occurred; the evidence does not settle it.
- **`UNCERTAIN`** — cannot be judged at all, e.g. the shuttle is undetected on the frames that
  matter.

`AMBIGUOUS` and `UNCERTAIN` are kept distinct on purpose. The first is a statement about the
event, the second about the *evidence*, and collapsing them would hide how much of the corpus is
unlabelable — which is itself a finding about the detector.

### 5.3 Minimum corpus for promotion

Predeclared, so it cannot be relaxed later to fit whatever gets collected:

| Requirement | Target | Present today |
|---|---|---|
| Clips with labels | ≥ 4, clip-disjoint across dev / validation / frozen | **0** |
| `CONTACT` labels | ≥ 60, spread over ≥ 4 clips | **0** |
| `NO_CONTACT` labels drawn from the near-miss stratum | ≥ 60 | **0** |
| Independent passes | 2, with agreement reported | **0** |
| Adjudication of disagreements | complete | n/a |
| Positives per clip | no single clip contributing > 50% of `CONTACT` labels | n/a |

The last row exists because the shuttle-validity work failed promotion for precisely that
reason: 8 confounder labels, all from one clip and mostly one incident.

---

## 6. How to evaluate once labels exist, and the trap to avoid

1. **Audit leakage**, then **group by source clip**, then split development / validation /
   frozen test. Clip-disjoint, never frame-disjoint.
2. Select any policy change on **development + validation only**. Write a new decision lock
   before opening the frozen test.
3. Open the frozen test **once**. `scripts/eval_contact_detection.py --frozen` enforces this in
   code: it writes `outputs/contact_detection/frozen_test_access_log.json` and refuses a second
   run unless `--i-am-reopening-the-frozen-test` is passed, which is recorded as a reopen.
4. Measure: contact precision, contact recall, F1, false event rate per minute, duplicate event
   rate, event timing error, candidate recall *before* the policy, and clip-level confidence
   intervals.

**The trap, stated explicitly because it is easy to fall into here.** Neighbouring frames of one
contact are *not* independent samples. Bootstrapping over packets would report an interval
several times too narrow, because one physical incident contributes many correlated frames. The
packet set is therefore thinned to ≥ 12 frames between sampled centres, and **confidence
intervals must be computed over clips, not over packets.**

---

## 7. What is measurable today, without any labels

Recorded so the honest state is precise rather than a blanket "unmeasured":

| Property | State | Where |
|---|---|---|
| Candidate **generation** | **MEASURED** | `outputs/contact_detection/measurement/step4_distributions.json` |
| Candidate rate, all 7 clips | **MEASURED** — 57 events over 6,491 frames, 18.35/min | `evaluation/step11_population.json` |
| Frozen-test generation behaviour | **MEASURED**, one pass | `evaluation/step11_frozen_test.json` |
| Determinism, de-duplication, latency bound | **MEASURED** | `evaluation/step11_frozen_test.json` |
| Disabled-path byte identity | **MEASURED — PASS** | `evaluation/step9_disabled_byte_identity.json` |
| Bounded memory over 54,000 frames | **MEASURED — PASS** | `evaluation/step3_soak.json` |
| Cost at 720p and 1080p | **MEASURED** | `benchmark/contact_detection_benchmark.json` |
| Contact **precision** | **NOT_MEASURED** | no labels exist |
| Contact **recall** | **NOT_MEASURED** | no labels exist |
| Contact **F1** | **NOT_MEASURED** | no labels exist |
| **False event rate** | **NOT_MEASURED** — the *event* rate is measured; whether an event is false is not | — |
| **Event timing error** | **NOT_MEASURED** — needs a labelled contact frame to measure against | — |

---

## 8. Reproducing the corpus

```bash
python scripts/make_contact_packets.py --render
```

Deterministic: fixed shuffle seed, deterministic stratum sampling (even spacing through the
negative pool rather than the first N, which would sample only the start of each clip), and a
fixed minimum spacing between centres. Re-running reproduces the same 66 packets with the same
ids.
