# Rally Segmentation Dataset Audit

**Audit version:** `rally_corpus_audit/1`
**Question:** does rally ground truth exist that this segmenter could be measured against?

**Answer: no. `RALLY_BOUNDARY_ACCURACY: NOT_MEASURED`.**

---

## 1. What was searched

0 file(s) carry a rally, point or scoreboard annotation **key**.
13 self-reference file(s) were excluded.

Keys searched: `rally_id`, `rally_start`, `rally_end`, `rally_boundary`, `rally_index`, `rally_number`, `point_start`, `point_end`, `point_boundary`, `point_winner`, `scoreboard`, `score_state`, `serve_frame`, `rally_timestamps`

> **Keys, not prose.** The word "rally" appears throughout this repository in comments
> explaining why frames within one rally are correlated — in the pose metrics, the identity
> work, the footage audit. None of those is an annotation. A substring scan would return
> every one of them and bury a real corpus underneath, so the scan matches quoted JSON keys
> only.

Sources checked and found to contain no rally annotation: existing detector benchmarks,
contact and attribution ground-truth artefacts, pose datasets, the identity corpora, the
848-clip published drill corpus, and all pipeline output.

## 2. Why the absence is structural, not an oversight

The 848-clip published corpus registered for the attribution lineage is **single-shot drill
footage** — one stroke per clip, roughly 2.6 seconds. It has no rallies to annotate. The
seven broadcast/tournament clips are real match play and would contain rallies, but nobody
has annotated them and no broadcast metadata with rally timestamps accompanies them.

## 3. Label usability

- **NO_LABELS** — no rally, point or scoreboard annotation exists in this repository
- **AUTHORITY** — annotation authority is NONE with 0 independent human reviewer(s); at least 2 are required before agreement can be measured
- **GRANULARITY** — annotations are at none granularity but rally evaluation needs rally_interval intervals with start and end

## 4. Transitive parameter provenance

This is the finding that matters most, and it is not the one a first-node audit would give.

**This layer selected nothing against footage.** All five calibrated parameters ship null;
the harness declares values for measurement and says so. A provenance audit that stopped at
this layer's own configuration would therefore report **zero** contaminating clips.

Resolved transitively, the picture is different:

| Parameter | Chain depth | Contaminating clips |
|---|---|---|
| `camera_shot_boundary_detector` | 1 | 2 |
| `end_gap_seconds` | 2 | 5 |
| `end_on_camera_cut` | 2 | 2 |
| `minimum_evidence_frames` | 2 | 5 |
| `shuttle_threshold_0_55` | 1 | 5 |
| `start_threshold` | 2 | 5 |

**5 of 7 existing pipeline clips are contaminated**
for this lineage: `['video1_kff', 'video2_edwin', 'video3_usopen', 'video4_allindia', 'video5_lindan']`.

The chain runs through the evidence, not the values. `end_gap_seconds` measures a gap in
*shuttle detections*, so every clip that tuned the shuttle detector to 0.55 shapes what a
gap looks like; `end_on_camera_cut` rests on the shot-boundary detector, tuned on two more.
A parameter inherited from another layer remains contaminated by every clip used to select
that ancestor.

## 5. Split feasibility

| Metric | Value |
|---|---|
| Clips | 7 |
| Sessions | 7 |
| Contaminated | 5 |
| Clean | 2 |
| Feasible | **False** |

- **TOO_FEW_CLEAN_SESSIONS** — only 2 session(s) are free of selection history; 3 disjoint splits are required

## 6. Outcome

`REFUSED_INSUFFICIENT_GROUND_TRUTH` with 4 blockers. **No split manifest was
written**, and no matching tolerance was invented.

The frozen open was attempted and refused on an incomplete lock, so the budget is still
**0 of 1** — a failed precondition costs
nothing.
