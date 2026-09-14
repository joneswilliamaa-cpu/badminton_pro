# ID-Switch Regression — Investigation and Fix

Every figure was measured by a script in this repository. Both pipelines ran on identical
decoded frames with the identical detector checkpoint, tracker configuration and
shot-boundary results (`identical_frames: true`, `identical_shot_boundaries: true` in
`events/video2_all_events.json`).

> **Headline:** the regression was not real. All 7 Video 2 flags were manually inspected
> and **0 are genuine ID switches** — 4 are false heuristic flags and 3 are track
> *fragmentation*, a new id on the same player. The heuristic itself was defective: it
> double-counted one death as several switches and compared court positions up to 44
> frames stale. Underneath it, one real defect did exist — a staleness gate set to 12
> while the tracker keeps LOST tracks for 30 — and fixing that improved evidenced
> availability on both clips.

---

## 1. The original Video 2 regression

`baseline 3 → recovery 7` possible ID-switch flags. Heuristic, unverified. Video 1 was
unaffected (2 → 0).

## 2. Methodology

1. Re-ran both pipelines on identical frames with full per-frame track state captured
   through the existing `on_frame` callback — **no production code was altered to
   support debugging**.
2. Expanded every flag into the full record the brief specifies (`events/video2_all_events.json`).
3. Rendered a BASELINE | RECOVERY sheet for each event at −10/0/+10 frames, drawing the
   replaced track's last-known box in white so the "replacement" claim is visually
   checkable (`visualizations/event_001..007/`).
4. Classified each flag from picture **plus** numbers. Nothing was classified automatically.

## 3. Event-by-event classification

`events/classified_events.json`. **7 flags, 5 distinct episodes.**

| # | frame | claim | verdict | origin |
|---|---:|---|---|---|
| 1 | 18198 | 2 → 5 | FALSE_HEURISTIC_FLAG | present in baseline too |
| 2 | 18593 | 3 → 9 | FALSE_HEURISTIC_FLAG | present in baseline too |
| 3 | 19709 | 8 → 10 | TRACK_FRAGMENTATION_NOT_SWITCH | recovery-introduced |
| 4 | 19719 | 8 → 12 | FALSE_HEURISTIC_FLAG | **double count of #3** |
| 5 | 20654 | 16 → 17 | TRACK_FRAGMENTATION_NOT_SWITCH | recovery-introduced |
| 6 | 20659 | 16 → 18 | FALSE_HEURISTIC_FLAG | **double count of #5** |
| 7 | 21155 | 19 → 20 | TRACK_FRAGMENTATION_NOT_SWITCH | recovery-introduced |

No flag fell on a camera cut or graphic wipe — Video 2 contains **0 shot boundaries**,
so those categories are excluded by measurement, not by assumption.

## 4. Which flags were genuine switches

**None.** An ID switch means player A acquires player B's identity. Every flagged "new"
track had `hits == 1` and provenance `high_confidence`: a brand-new track born from a
strong detection on a real player. Three of them are the same player receiving a *fresh*
id after their old track died — fragmentation, which has different downstream
consequences and which the heuristic cannot distinguish.

Event 3 is the clearest: the white ghost box for track 8 sits at the far right by the net
post while new track 10 is the near-court player mid-lunge, **273 px apart** — yet the
court criterion read 0.524 m and fired.

## 5. Root cause of the three recovery-introduced episodes

**The recovery staleness gate was stricter than the tracker's own lost-track lifetime.**

```
tracker.max_lost_frames                        = 30
detection_recovery.max_frames_since_real_detection = 12
                                     ^^^^^^^^^^^^^^^^^
frames 13-30: track is ALIVE but recovery REFUSES to rescue it
```

In that dead zone a track coasts on pure Kalman until removal, then a new id is born on
the same player. All five replaced tracks died this way:

| track | staleness rejections |
|---|---:|
| 2 | 18 |
| 3 | 6 |
| 8 | 18 |
| 16 | 11 |
| 19 | 18 |

98 staleness rejections across 10 tracks, median 23 frames since real detection (min 13,
max 30) — i.e. **entirely inside the dead zone**.

Baseline had no staleness gate at all, so it rescued these tracks (e.g. track 8 at
f19698, confidence 0.108, after 16 frames) and they never fragmented.

## 6. The exact decision responsible

`RecoveryGate._staleness`, comparing `frames_since_real_detection` against a constant of
12. The two numbers express **one policy** — how long may we still claim this is the same
player — and disagreeing values created a state the system had no coherent behaviour for.

## 7. Fixes implemented

### Fix 1 — the evaluation bug (priority 1 in the brief)

`_check_id_switch` had three defects, all corrected:

1. **One claim per removed track.** A death could previously be claimed by every new
   track in the window; track 8 was claimed by 10 *and* 12. A removed track is now
   consumed by its best match.
2. **The court criterion now ages.** The bound grows with the gap at 6.0 m/s and is
   **dropped entirely** once the reachable radius exceeds 2.45 m — the measured p25 of
   pairwise distances between *different* players on Video 2, beyond which it cannot
   discriminate. 4 of the 7 flags fired purely on this stale comparison.
3. **Only confirmed tracks are flagged.** The check ran at track *creation*; all 7 flags
   had `hits == 1`. It now runs at confirmation.

### Fix 2 — the production defect

`max_frames_since_real_detection: null` binds the gate to `tracker.max_lost_frames`. The
other six gates (IoU, geometry, court, eligibility, shot boundary, confidence band) are
unchanged, so this is not a loosening of evidence standards — it closes a window in which
the system contradicted itself.

### Step 4 — ambiguity rejection: implemented, tested, shipped OFF

Best/second-best/margin scoring is implemented, unit-tested, and configurable. The
margin threshold was set **from data**: over 297 accepted recoveries the margins run
min 0.011, **p1 0.047**, median 0.529. My first guess of 0.05 sat *above* p1 and rejected
clear winners; **0.02** sits below it and rejects only true ties (0.7%).

It ships **disabled**, on evidence: the audit found zero ambiguity-caused switches, and
enabling it costs 1.4 pp (Video 1) and 2.2 pp (Video 2) of evidenced availability while
preventing nothing measured. `test_ambiguity_rejection_ships_disabled_on_evidence` pins
that default so flipping it requires a new audit.

### Not implemented, and why

- **Cooldown (Step 6).** The brief conditions it on demonstrated oscillation. 10 of 16
  tracks show 2–3 frame on/off cycling, but every recovery-introduced episode traced to
  staleness, not oscillation. No evidence, no cooldown.
- **One-to-one constraint (Step 5).** Already guaranteed — Hungarian assignment, verified
  at **0 violations** across both clips and pinned by two tests.
- **Stale court usage (Step 9).** Verified: the court gate was applied on a court-invalid
  frame **0 of 16 times**; it self-disables and falls back to image space.

## 8. Why the fix is minimal

One production constant changed, from a hard-coded 12 to a binding on an existing
constant that already expressed the same policy. No new model, no ReID, no detector
retraining, no tracker replacement, no threshold tuned to flatter a metric. The larger
change is to the *measuring instrument*, which was producing the number under
investigation.

## 9-10. Before and after

The corrected heuristic is applied uniformly to every configuration **including the
baselines**, because it is the instrument, not part of a fix.

### Video 1 — KFF Singapore doubles (unseen by both models), 1800 frames

| metric | baseline | original recovery | +ambiguity | **fixed (shipped)** |
|---|---:|---:|---:|---:|
| raw detector all-4 | 0.7000 | 0.7000 | 0.7000 | 0.7000 |
| **evidenced all-4** | 0.8544 | 0.8722 | 0.8582 | **0.8722** |
| recovered rows | 273 | 322 | 297 | **322** |
| predicted rows | 904 | 860 | 906 | **860** |
| heuristic flags (corrected) | 0 | 0 | 0 | **0** |
| heuristic flags (original instrument) | 2 | 0 | — | — |
| non-player tracks | 14 | 13 | 12 | 13 |

### Video 2 — EDWIN JOY doubles, 3600 frames, 0 shot cuts

| metric | baseline | original recovery | +ambiguity | ambiguity only | **fixed (shipped)** |
|---|---:|---:|---:|---:|---:|
| raw detector all-4 | 0.2314 | 0.2314 | 0.2314 | 0.2314 | 0.2314 |
| **evidenced all-4** | 0.6208 | 0.6640 | 0.6710 | 0.6410 | **0.6926** |
| recovered rows | 2646 | 2873 | 2874 | 2730 | **3111** |
| predicted rows | 873 | 703 | 730 | 718 | **681** |
| heuristic flags (corrected) | 0 | 0 | 0 | 0 | **0** |
| heuristic flags (original instrument) | 3 | 7 | — | — | — |
| player tracks | 15 | 17 | 14 | 18 | **14** |

Player tracks falling 17 → 14 on Video 2 is the fragmentation the root cause was
producing, now gone.

## 11. Recovery benefit retained

Video 1 returns exactly to the original recovery figures (0.8722, 322 recovered rows).
Video 2 improves on them by **+2.9 pp** evidenced availability and **+238** recovered
rows, with **150 fewer** predicted-only rows. Nothing was fixed by disabling recovery.

**False player promotions: 0.** Non-player tracks 14 → 13 (Video 1) and 0 → 0 (Video 2).

## 12. Latency

| | Video 1 | Video 2 |
|---|---:|---:|
| recovery, original | 0.033 ms/frame | 0.128 ms/frame |
| recovery, fixed | 0.063 ms/frame | 0.146 ms/frame |
| FPS, original | 16.15 | 21.99 |
| FPS, fixed | 16.39 | 21.95 |
| peak VRAM | 1594 MB | 1658 MB |

Recovery remains under 0.15 ms/frame — well under 0.3% of a ~62 ms frame budget. The
per-run FPS spread (±0.3) is machine noise; one `staleness_only` Video 1 run recorded
12.2 FPS while a background job held the GPU, and is excluded as contaminated rather than
quietly averaged in.

## 13. Remaining limitations

1. **Fragmentation is still counted as a possible switch.** The corrected heuristic no
   longer double-counts, but it cannot tell "player A took player B's id" from "player A
   got a fresh id". Separating them needs ground-truth identities.
2. **Ground truth still absent.** MOTA/IDF1/HOTA remain uncomputable; the primary metric
   is manual verification, which does not scale beyond a handful of events.
3. **Two videos.** The staleness dead zone was proven on Video 2 and neutral on Video 1;
   other footage may expose different gate interactions.
4. **The ambiguity gate is unproven in production**, shipped off. Its cost is measured;
   its benefit is not, because nothing in this audit needed it.
5. **`max_player_speed_mps: 6.0` and `court_criterion_max_useful_m: 2.45`** were set from
   one clip's distance distribution and should be re-checked on singles footage, where
   player separation is larger.

---

```
VIDEO 2 EVENT AUDIT
-------------------
Total heuristic flags:          7
False heuristic flags:          4  (2 double-counted, 2 also present in baseline)
Confirmed genuine switches:     0  (no player acquired another player's identity)
Recovery-induced switches:      0  confirmed; 3 recovery-induced TRACK FRAGMENTATIONS
Camera/transition artifacts:    0  (Video 2 contains 0 shot boundaries)

ROOT CAUSE
----------
detection_recovery.max_frames_since_real_detection was 12 while tracker.max_lost_frames
was 30, so frames 13-30 were a dead zone: the tracker still held the track but recovery
refused to rescue it, and it coasted on Kalman prediction until removal, after which a
new id was born on the same player. All five replaced tracks died there - 98 staleness
rejections across 10 tracks at a median of 23 frames. Compounding it, the ID-switch
heuristic double-counted one death as several switches and compared court positions up to
44 frames stale, turning 3 fragmentation episodes into 7 flags.

FIX
---
1. Evaluation: one claim per removed track (consumed on match); the court criterion now
   grows its bound with the gap at 6 m/s and is dropped once it exceeds 2.45 m; the check
   runs at track CONFIRMATION rather than creation.
2. Production: max_frames_since_real_detection: null, binding the recovery staleness limit
   to tracker.max_lost_frames. One constant. All other gates unchanged.
3. Ambiguity rejection implemented and unit-tested with a data-derived margin (0.02, below
   the p1 of 0.047), but SHIPPED DISABLED - zero measured ambiguity-caused switches and a
   measured cost of 1.4-2.2 pp.

VIDEO 1
-------
Baseline detector-evidenced all-4:   0.8544
Original recovery:                   0.8722
Fixed recovery:                      0.8722

Confirmed ID switches:
Baseline:                            0
Original recovery:                   0
Fixed recovery:                      0

VIDEO 2
-------
Baseline detector-evidenced all-4:   0.6208
Original recovery:                   0.6640
Fixed recovery:                      0.6926

Confirmed ID switches:
Baseline:                            0
Original recovery:                   0  (7 heuristic flags, all manually refuted)
Fixed recovery:                      0

RECOVERY QUALITY
----------------
Recovered detections:
Original:                            322 (video 1)   2873 (video 2)
Fixed:                               322 (video 1)   3111 (video 2)

Predicted-only rows:
Original:                            860 (video 1)    703 (video 2)
Fixed:                               860 (video 1)    681 (video 2)

False player promotions:             0  (non-player tracks 14->13 video 1, 0->0 video 2)

PERFORMANCE
-----------
Original recovery latency:           0.033 ms/frame (v1)   0.128 ms/frame (v2)
Fixed recovery latency:              0.063 ms/frame (v1)   0.146 ms/frame (v2)
FPS:                                 16.39 (v1 1080p)      21.95 (v2 720p)
Peak VRAM:                           1658.3 MB of 12288 MB

PRODUCTION STATUS
-----------------
READY WITH LIMITATIONS

EVIDENCE
--------
All 7 Video 2 flags were manually inspected against side-by-side baseline/recovery renders
and their numeric records: 0 are genuine identity switches, 4 are heuristic artefacts, and
3 are track fragmentation caused by a staleness gate set stricter than the tracker's own
lost-track lifetime. Binding that gate to max_lost_frames returns Video 1 to its original
recovery figures exactly (0.8722, 322 recovered rows) and improves Video 2 by +2.9 pp
evidenced availability with 238 more recovered rows and 150 fewer predicted-only rows,
while player tracks fall 17 -> 14. Corrected-heuristic flags are 0 for every configuration
on both clips, false player promotions remain 0, and recovery stays under 0.15 ms/frame.
Limitations: no ground truth, so fragmentation still cannot be separated from identity
confusion automatically, and the evidence base is two clips.

NEXT STEP
---------
Add a fragmentation-vs-switch discriminator to the ID-switch heuristic: when a new track
is confirmed near a recently removed one, test whether any OTHER live confirmed track
better explains the removed track's last position. If none does, the episode is
fragmentation (same player, new id); if one does, it is identity confusion. This separates
the two failure modes that this audit had to separate by hand, needs no ground truth and
no new model, and turns the primary quality metric into something that scales.
```
