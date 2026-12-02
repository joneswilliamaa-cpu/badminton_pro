# Shuttle trajectory and contact evaluation

For engineers and the project owner. Date: 2026-11-12.

**Result labels:**

- shuttle detection and trajectory accuracy: **NOT_EVALUATED_NO_ELIGIBLE_DATA**;
- contact detection and hitter side: **SYNTHETIC_ONLY**.

## 1. The perception sequence as implemented

| Step | Implementation | Evaluated |
| --- | --- | --- |
| Shuttle detection | RF-DETR Medium on 256 px tiles, threshold 0.55 (`rt.shuttle-detector`) | not on real data: no eligible labelled frames (`racket_detection` / `shuttle_detection` records list every candidate collection and its status) |
| Temporal association / trajectory | per-frame best detection (`keep_best_only`). The shuttle temporal filter is **OFF** in the production configuration; there is no trajectory reconstruction or occlusion interpolation on the production path | stage contract only |
| Contact candidates (pipeline) | rule-based multi-frame layer, experimental | stage contract only |
| Contact events (shown to users) | `rt.contact-detector`: offline TCN over 31-frame windows of pose + shuttle evidence (`src/contact/detect.py`), event threshold 0.8, NMS 6 frames | generated rallies |
| Player attribution | (1) geometric: nearest wrist to the shuttle in image pixels, 20 px margin; (2) **alternation**: within a rally, consecutive contacts alternate sides and the geometric cue only chooses the phase. Attribution is to a **court half**, never to a person | generated rallies |

Contact events are therefore inferred from **combined evidence** (pose and shuttle through a
temporal model), not from racket proximity. The racket feeds only the experimental pipeline layer.

## 2. Contact results on generated rallies

**Setup:**

- 30 rallies from `src/contact_events/synthetic_rally.py`: 143 contacts, singles and doubles, some
  with a 7-frame shuttle gap.
- The generator places every contact frame and hitter, so ground truth is exact and independent
  of any prediction.
- The models are loaded and called exactly as the dashboard does (`ModelBundle().load()`,
  `contact_stroke_service.analyse`).

Record: `evaluation/results/history/contact_detection-20261112T040008Z-ad08e9.json`.

| Metric | Value |
| --- | --- |
| Precision (±3 frames) | **0.989** (86 of 87) |
| Recall | **0.601** (86 of 143) |
| F1 | 0.748 |
| Mean absolute timing error | 0.98 frames (+0.72 signed: events fire slightly late) |
| Recall singles / doubles | 0.52 / 0.79 |
| Recall with a shuttle gap (singles / doubles) | 0.50 / 0.80 |
| First contact of a rally missed | 28 of 30 rallies |
| Hitter side, final | **0.756** |
| Hitter side, geometric cue alone | 0.872 |
| Hitter side after a **detected** previous contact | 0.946 |
| Hitter side after a **missed** previous contact | **0.612** |

## 3. Findings

**1. The alternation prior makes side attribution worse whenever a contact is missed.**

- It was measured at 0.9982 alternation on annotated, complete contact sequences.
- Applied to the detector's own output, where contacts are missed, it forces two same-side
  contacts onto opposite sides.
- 19 of the 21 side errors follow a missed contact.
- Real-data recall of the served detector was 0.56 in an earlier round. That condition is the
  deployed one, and the 0.998 figure does not describe it.
- **Fix:** needs a gap-aware decoder, for example flight time between detected contacts, validated
  on real contacts. Recorded as a data requirement; the decoder was not changed.

**2. Contacts in the first ~15 frames of an analysed range are structurally undetectable.** The
offline window needs context on both sides, so the serve of the first rally of every clip, or of a
trimmed range, is lost.

**3. Recall is lower in singles (0.52) than in doubles (0.79)** on these rallies. With no real
data, the cause cannot be separated from the generator's geometry.

**4. Trajectory reconstruction is not on the production path.** With the temporal filter off,
missed shuttle frames are simply absent. No layer interpolates them, and the records keep observed
detections distinct from anything predicted.

## 4. Not evaluated, and what is needed

| Item | What is needed |
| --- | --- |
| Shuttle detection precision, recall, F1, mAP; per-frame recall; miss duration; blur, occlusion, size, speed and background strata | at least 5,000 cleared frames from at least 10 sessions with per-frame shuttle centres |
| Trajectory point error, continuity, false trajectories | the same data plus annotated flights |
| Real contact timing and attribution | at least 500 two-annotator contacts on cleared footage |
