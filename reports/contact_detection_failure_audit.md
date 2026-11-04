# Contact Detection Failure Audit

Phase 1 deliverable. Read-only investigation: no detector, config or perception component
was modified while producing this document.

Evidence: direct reads of `src/components/contact_detection.py`,
`src/components/contact_event_segmentation.py`, `src/config_validation.py`,
`CONTACT_DETECTION_MODEL.json`, `EXPERIMENTAL_FULL_STACK_CONFIG.yaml`, and the repository's
own prior measurements in `CONTACT_RECALL_ROOT_CAUSE_RESULTS.md`,
`CONTACT_RECALL_HYPOTHESIS_RESULTS.md`, `CONTACT_DETECTOR_TEMPORAL_AUDIT.md`,
`BFMD_CONTACT_RECALL_AUDIT.md`.

---

## 1. Verdict

**There is no learned contact detector. The existing detector is a rule-based geometric
gate chain, and its decisive gate requires the shuttle centre to fall within 0.08 racket
bounding-box diagonals of a *detected* racket box on a single frame. That gate is
unsatisfiable at most real contacts.**

The repository had already measured this and written it down:

> At a missed contact the shuttle is detected and a racket is detected — but the shuttle
> never comes within the proximity criterion of any detected racket. Median minimum
> shuttle-to-racket gap at a missed contact: **0.4969 racket diagonals**. At a matched
> contact: **0.0**. Only **17.2%** of missed contacts meet the 0.08 threshold, against
> **90.4%** of matched.
> — `CONTACT_RECALL_ROOT_CAUSE_RESULTS.md`

And critically: **0 of 300** missed contacts had *any* detector observation, of any score,
within ±15 frames. The contacts are not scored and rejected. They are never scored.

Model capacity is not the problem. There is no model.

---

## 2. A finding that changes the 27% figure

The 27% recall I measured in the previous end-to-end run was produced with
**uncalibrated thresholds**, and the repository's own calibrated values are very different.

The values I ran came from `EXPERIMENTAL_FULL_STACK_CONFIG.yaml`, which says of itself:

> Every value marked DECLARED was chosen to make execution possible. **NONE is calibrated:**
> no measurement in this repository selected any of them.

The calibrated selections live in `CONTACT_DETECTION_MODEL.json` under `selected_config`:

| parameter | I ran (experimental) | repo's calibrated value | ratio |
|---|---:|---:|---|
| `proximity.threshold` | **0.08** | **0.586** | **7.3× tighter** |
| `direction_change_threshold` | 35.0 | 140.1 | 4.0× looser |
| `speed_change_threshold` | 0.45 | 0.989 | 2.2× looser |
| `max_gap_frames` | 2 | 3 | tighter |
| `dedup.window_frames` | 5 | 6 | — |
| `confounder containment_min` | 0.6 | 1.0 | fires far more often |
| `confounder max_relative_motion_norm` | 0.35 | 0.025 | **14× wider rejector** |

Two of these matter enormously and pull in opposite directions:

* **Proximity 0.08 vs 0.586** — I used a gate 7× tighter than the one the repo measured. On
  its own this suppresses recall hard.
* **Confounder guard 0.6/0.35 vs 1.0/0.025** — I used a rejector roughly 14× wider than the
  measured selection. `CONTACT_DETECTION_MODEL.json` derived `containment_min = 1.0` as the
  p75 of the containment>0 population and `max_relative_motion_norm = 0.025` as the p10 of
  relative motion at high containment — "the most glued tenth". At 0.6/0.35 the guard covers
  roughly the whole p0–p90 band instead, and a genuine contact *does* momentarily put the
  shuttle inside the racket box. So the guard I ran is structurally able to reject true
  contacts.

**Therefore part of the 27% is a configuration artefact, not a detector limit.** Task #3
re-measures the baseline with the calibrated values so the two causes are separated. This is
reported before any improvement work because otherwise any gain I show would be partly the
repair of my own misconfiguration.

**What it does not rescue.** The repo's own threshold sweep says loosening proximity is not
sufficient:

| proximity threshold | missed contacts recovered | matched retained |
|---:|---:|---:|
| 0.08 (as I ran) | 43 / 250 | 226 / 250 |
| 0.3 | 89 | 232 |
| 1.0 | 139 | 235 |
| 2.0 | 171 | 245 |

At 2.0 — 25× looser, and no longer meaningfully a proximity test — only 68% of missed
contacts would be recovered. The ceiling is structural.

---

## 3. The gate chain, in execution order

`ContactPolicy.decide_verbose`. The first gate that fails returns; nothing after it runs.

| # | gate | failure means |
|---|---|---|
| G0 | layer enabled | `DISABLED` |
| G1 | all 7 required params non-null | `POLICY_NOT_MEASURED` |
| G2 | 7 consecutive observations since last reset (`pre 3 + 1 + post 3`) | `WINDOW_INCOMPLETE` |
| G3 | **shuttle detected on the event frame itself** | `NO_SHUTTLE_AT_EVENT_FRAME` |
| G4 | ≥1 racket box anywhere in the 7-frame window | `NO_RACKET_IN_WINDOW` |
| G5 | **a shuttle and a racket detected on the *same* frame within ±1 of the event** | `NO_RACKET_IN_WINDOW` |
| G6 | **gap/racket_diagonal ≤ 0.08** | `NOT_NEAR_ANY_RACKET` ← **decisive** |
| G7 | confounder guard does not fire | `REJECTED` |
| G8 | trajectory measurable on **both** sides | `AMBIGUOUS` |
| G9 | direction ≥ 35° **or** speed change ≥ 0.45 | `NO_TRAJECTORY_CHANGE` |

A contact must pass **all nine**. Then segmentation must also promote it (§5).

### G6, the decisive gate

```python
gn = f.gap_over_racket_diagonal          # gap_to_box(shuttle_centre, racket_box) / diag(racket_box)
if gn > float(self.proximity_threshold):
    return NONE, [R_NOT_NEAR_ANY_RACKET], None, terms
```

Normalised by the **racket box diagonal in pixels** — not player height, not frame diagonal,
not court length. For a ~60 px racket diagonal, 0.08 is ~5 px. The shuttle centre must land
within about five pixels of the racket box, on a frame where both were detected.

---

## 4. Why that gate is the wrong shape for the problem

**It makes contact detection a function of racket detection.** G4/G5/G6 all require a racket
box. A missed racket detection at the instant of contact silently erases the contact — no
candidate, no score, nothing to threshold. Worse, the gap is minimised over the *best* racket
in the ±1 window, so when the hitting racket is undetected the gap is measured to the *other
player's* racket, which is guaranteed to fail.

The repo flags the remaining ambiguity honestly: whether the hitting racket is undetected or
the shuttle is mislocalised at contact is **NOT DISTINGUISHED** and "requires visual review".

**The stroke skew confirms the mechanism.** `CONTACT_DETECTOR_TEMPORAL_AUDIT.md` measured
miss rate by stroke over 8,476 events vs 11,301 annotations:

| stroke | miss rate |
|---|---:|
| smash | **76%** |
| clear | **77%** |
| serve | **76%** |
| block | 22% |
| net_kill | **7%** |

Fast strokes are missed; slow net strokes are not. A smash moves the shuttle far between
frames at 30 fps, so the single frame on which it sits within 0.08 racket diagonals of a
racket box frequently **does not exist in the sampled stream**. The audit explicitly rejected
sampling rate as the cause ("displacement equal at missed and detected") and left the
mechanism open; combined with the proximity finding it is now explicable — it is not that the
shuttle moves too far per frame, it is that the *instant of closest approach falls between
sampled frames*, and the detector has no mechanism to interpolate or to infer contact from
anything other than that instant.

**Two of seven declared evidence inputs are permanently off**, on 100% of observations in
both the matched and missed groups:

* `pose_support = NOT_PERMITTED` — the pose quality policy lists `shuttle_contact_determination`
  and `wrist_trajectory` in `ALWAYS_RESTRICTED` at every quality level including HIGH.
* `association_support = LAYER_DISABLED`.

So the detector decides on proximity and trajectory alone. **The single most informative
signal available for contact — wrist and racket-arm kinematics from pose — is structurally
forbidden to it.** BFMD ships 623,611 pose rows. None of them reaches this layer.

---

## 5. A second, independent loss: event segmentation demotes real contacts

Frame-level candidates become events in `ContactEventSegmenter`. `USABLE_STATUSES` is
`(CONTACT_EVENT_CANDIDATE,)` — everything else is invisible downstream. Three rules demote:

```python
if n_pos > 0 and n_rej > 0:
    return CONTACT_EVENT_AMBIGUOUS, [R_CONTRADICTORY_EVIDENCE]
...
if len(observations) < int(self.min_support_count):      # 2
    return CONTACT_EVENT_AMBIGUOUS, [R_INSUFFICIENT_SUPPORT]
```

* **`min_support_count = 2`** demotes a true **single-frame** contact to AMBIGUOUS. The count
  is over *all* member observations, not just positive ones.
* **The contradiction rule** — one REJECTED member alongside a positive forces AMBIGUOUS.
  Since the confounder guard I ran was 14× wider than calibrated, it manufactures exactly
  those REJECTED members.
* **`max_gap_frames = 3` here is tighter than the upstream dedup window of 5**, so the two
  layers can disagree about what constitutes one incident.

Corpus-wide this bucket is larger than the no-event bucket:

| outcome for the 11,301 annotations | count |
|---|---:|
| MATCHED | 4,158 |
| NO_EVENT (never observable) | 3,614 |
| **AMBIGUOUS (event created, then demoted)** | **2,355** |
| **NOT_CANDIDATE (demoted)** | **955** |
| NO_COVERAGE | 219 |

**3,310 annotations had an event created and then thrown away by status aggregation.** That
is a recoverable loss requiring no better detection at all.

---

## 6. The eighteen candidate causes, adjudicated

| # | candidate | verdict | evidence |
|---|---|---|---|
| 1 | temporal window alignment | **not a cause** | signed median offset −1 frame, `NO_SYSTEMATIC_OFFSET_DETECTED` |
| 2 | contact-frame indexing | **not a cause** | 11,301/11,301 contacts fall inside their annotated rally interval (measured in prior phase) |
| 3 | FPS assumptions | **contributing** | all BFMD is 30 fps so no mixing here, but every threshold is in *frames*; the corpus that calibrated them mixed 30 and 60 fps |
| 4 | timestamp conversion | **not a cause** | `frame/30.0` verified against `timestamp_ms` in label validation (Phase 3) |
| 5 | player association | **not a cause of recall** | events are created *before* attribution; H7 REJECTED. It is a cause of *usability*: measured **0 events attributed to a player** across four clips |
| 6 | **racket association** | **PRIMARY** | G4/G5/G6 make contact a function of racket detection; median missed gap 0.4969 vs 0.08 |
| 7 | shuttle association | **contributing** | G3 requires shuttle on the event frame; `_side_steps` requires ≥3 usable detections with the event-adjacent step mandatory |
| 8 | pose association | **PRIMARY (by absence)** | `pose_support = NOT_PERMITTED` on 100% of observations; the best contact signal is forbidden |
| 9 | missing shuttle detections | **partly** | shuttle present at 92% of missed contacts — so not the main cause |
| 10 | missing racket detections | **PRIMARY, undistinguished** | shuttle+racket both present at only 89.6% of missed vs 100% of matched; whether the *hitting* racket is the missing one is unresolved |
| 11 | feature normalization | **contributing** | normalising the gap by *racket diagonal* makes the threshold depend on racket apparent size, which varies with court depth |
| 12 | **threshold** | **contributing, and misconfigured** | 0.08 run vs 0.586 calibrated (§2); sweep shows even 2.0 recovers only 68% |
| 13 | positive/negative sampling | **n/a** | no training exists; H1 REJECTED |
| 14 | class imbalance | **n/a** | no training exists |
| 15 | contact annotation quality | **not a cause** | validated in Phase 3 |
| 16 | frame synchronization | **not a cause** | widening the scan to ±15 frames still leaves median gap at 3× threshold |
| 17 | inference preprocessing | **not a cause** | one shared `decide_verbose` for production and ablation |
| 18 | train/inference feature mismatch | **n/a** | no training exists |

Also measured and **rejected** as causes: cooldown suppression (0, no such mechanism),
smoothing suppression (0), rejection by temporal context (0 — `temporal_support` is PRESENT on
100% of observations in both groups), segmentation boundary effects (H5 REJECTED), emission
timing (H6 REJECTED), court geometry (H9 REJECTED).

---

## 7. Root cause statement

> Contact detection recall is low because the detector infers contact from a single
> geometric coincidence — shuttle centre within 0.08 racket-box diagonals of a detected
> racket box, on one frame — and at most real contacts that coincidence is either absent
> from the sampled stream or unmeasurable because the hitting racket was not detected. The
> detector is rule-based; nothing is learned. The one signal that would localise a contact
> independently of racket detection, pose wrist kinematics, is forbidden to this layer by the
> pose quality policy on every frame. A second, independent loss then discards 3,310 of the
> 11,301 annotations that *did* produce an event, via `min_support_count = 2` and a
> contradiction rule fed by a confounder guard I had configured 14× wider than its calibrated
> selection.

---

## 8. What this implies for the fix

Three conclusions follow directly, and they shape the remaining work:

1. **Do not chase the threshold.** The repo already proved a sweep cannot recover recall.
2. **Break the racket dependency.** BFMD publishes **no racket annotation family at all**, so
   a supervised contact detector trained on BFMD *cannot* use racket features — which is
   exactly the property that makes it independent of the fragile link. This is a benefit, not
   a limitation.
3. **Use pose.** 623,611 pose rows exist, wrist kinematics is the strongest available contact
   cue, and the existing layer is forbidden from reading it. A new learned layer reading pose
   is not a modification of the working pose component — it is a new consumer of it.

Accordingly the plan is a **learned temporal contact detector** over shuttle trajectory,
player kinematics and pose, trained on the 11,301 BFMD contact frames with hard negatives
mined at ±2/4/6/8 frames — with the rule-based detector left **completely untouched** and
re-measured under its calibrated config as the baseline to beat.
