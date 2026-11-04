# Player identity: track purity

The component the brief's section 5 asks for, what it can and cannot see, and what it costs.

Sources:
`scripts/player_identity_purity_probe.py` → `purity_probe.json` (8-observation window),
`purity_probe_w45.json` (45-frame window) ·
`scripts/player_identity_purity_benchmark.py` → `purity_benchmark.json` ·
`scripts/player_identity_production_attribution.py` → `production_attribution.json` ·
code: `src/identity/track_purity.py`.

All labels are **model-made**.

---

## 1. The problem is not one incident

F-V6-1 looked like a single bad chain. It is not.

| clip | role | raw tracks | **identity changes inside a track** | same-team |
|---|---|---|---|---|
| `heldout_compilation_560` | development | 25 | **30** (in 14 tracks) | 29 |
| `upload_85833c4c32` | development | 24 | **14** (in 8 tracks) | 10 |
| `heldout_ashith_1000` | validation | 23 | 0 | 0 |
| `video5_s0` | regression | 9 | 0 | 0 |
| `upload_acde4ff912` | regression | 6 | 0 | 0 |
| `upload_0e46ae10d1` | regression | 8 | 0 | 0 |

44 changes, 39 of them between same-kit teammates, all concentrated in the cut-heavy same-kit
doubles footage — exactly where identity is hard — and entirely absent from the clips where
identity already works. Every stage above the tracker had been treating those units as one
person.

---

## 2. What a change-point detector can see

Windowed comparison across each candidate boundary, every channel the ingest already carries.
Rank AUC of "this value indicates an identity change":

| signal | compilation | `upload_85833c4c32` | split on today? |
|---|---|---|---|
| lower body (mean of shorts/shins/shoes) | **0.910** | **0.959** | no |
| shorts | 0.842 | 0.959 | no |
| shins | 0.899 | 0.906 | no |
| shoes | 0.846 | 0.885 | no |
| shirt | 0.860 | 0.935 | yes (threshold 0.60) |
| pose distance | 0.825 | 0.849 | no |
| box-height ratio | 0.771 | 0.745 | no |
| facing change | 0.674 | 0.692 | no |
| occlusion coverage | 0.556 | 0.654 | yes (edge trim) |
| frame gap | 0.508 | 0.493 | yes |
| court jump | 0.458 | 0.507 | yes |
| **foot-point jump** | **0.449** | 0.603 | **yes — the main split signal** |

Two findings.

**The signals V4 splits on are the ones that do not work.** Foot-point jump is at or below
chance. That is structural, not a threshold problem: a tracker hands one person's box to
another when the two are close together and moving slowly, which is precisely when the foot
point does not jump. The kinematic and teleport splits are right for a box teleporting across
the frame, and blind to a swap at a crossing.

**Appearance is a weak cross-cut identity signal but a strong local change-point signal.**
V5.1 measured teammate shirt AUC at 0.56 *across camera cuts*. Locally — two windows a few
frames apart, same lighting, same scale, same camera — the same channels reach 0.86–0.96. The
difference is the comparison, not the channel. That is why this component can work where the
cross-cut resolver cannot.

### 2.1 The window is a time span, not an observation count

Appearance is embedded every 0.2 s, so an 8-observation window holds a median of ~1 crop per
side and its "channel mean" is one crop. A 45-frame window holds 4.

| at threshold 0.80, 2 votes | 8-observation window | 45-frame window |
|---|---|---|
| compilation: splits / found / spurious | 339 / 21 of 30 / 318 | **70 / 14 of 30 / 56** |
| compilation precision | 0.062 | **0.200** |
| `upload_85833c4c32` precision | 0.072 | **0.174** |

Measured before the thresholds were set, because the two are not independent.

---

## 3. Why it does not split

The base rate defeats splitting: 30 positives against ~8,700 scorable negatives. Clustered
detector sweep at the better window (a maximal run of firing candidates = one split, which is
what a detector does):

| compilation | splits | real changes found | recall | spurious | precision |
|---|---|---|---|---|---|
| thr 0.70, 2 votes | 13 | 5 / 30 | 0.167 | 8 | **0.385** |
| thr 0.75, 2 votes | 35 | 11 / 30 | 0.367 | 24 | 0.314 |
| thr 0.80, 2 votes | 70 | 14 / 30 | 0.467 | 56 | 0.200 |
| thr 0.85, 2 votes | 180 | 22 / 30 | 0.733 | **158** | 0.122 |

The best precision anywhere is 0.385 — 8 spurious cuts to catch 5 of 30 — and reaching recall
0.73 costs 158 spurious cuts on a clip with 25 raw tracks. Section 8 forbids exactly that.

Recall can never be completed either. Of the two swaps on the chain that caused F-V6-1, one
(frame 20373) has **every appearance channel `None`** in both windows — the crops were too
small, too occluded or skipped by the sampling stride. Only pose distance was measurable.

**So the component scores and withholds privileges. `split: false` ships, and is kept as an
ablation arm (P3), which measured identical to P2 on every clip.**

---

## 4. States, thresholds and the analyzer's own numbers

States: `TRACK_PURE`, `TRACK_SUSPECT`, `TRACK_IMPURE`, `TRACK_SEGMENTED`, `TRACK_UNCERTAIN`.

`TRACK_UNCERTAIN` is not a rounding of `TRACK_PURE`. Treating unmeasurable purity as purity is
what produced F-V6-1: that chain was never shown to be pure, it was merely never shown to be
impure.

| parameter | value | from |
|---|---|---|
| `window_frames` | 45 | §2.1 |
| `min_samples_per_side` | 2 | one crop per side is not a mean |
| `stride` | 3 | a real discontinuity fires a run |
| `suspect_similarity` | 0.80 | best-recall point with acceptable marking cost |
| `impure_similarity` | 0.70 | best-precision point on **both** development clips |
| `min_votes` | 2 | 1 vote roughly triples the spurious count |
| `min_measured_channels` | 2 | below: `TRACK_UNCERTAIN` |
| `persistence` | 2 | never act on one boundary |
| `split` | false | §3 |

Voting channels are the four appearance cosines only — same scale, same semantics, so one
threshold means the same thing for each. Pose distance, height ratio, facing and the kinematic
signals are recorded in the evidence and **do not vote**: they live on different scales (a pose
distance of 0.105 is a *positive*), and mixing scales under one threshold makes a vote count
meaningless.

### The analyzer's own precision and recall

Stricter than the sweep above (stride 3 and two adjacent firing candidates required):

| clip | states over raw tracks | labelled changes | spans | recall | precision | missed |
|---|---|---|---|---|---|---|
| compilation | 16 SUSPECT, 5 IMPURE, 4 PURE | 30 | 57 | 0.500 | 0.263 | 15 |
| `upload_85833c4c32` | 8 UNCERTAIN, 4 IMPURE, 9 PURE, 3 SUSPECT | 14 | 26 | 0.357 | 0.192 | 9 |
| `heldout_ashith_1000` | 7 PURE, 4 SUSPECT, 4 IMPURE, 8 UNCERTAIN | 0 | 25 | — | **0.000** | 0 |
| `video5_s0` | 9 UNCERTAIN | 0 | 0 | — | — | 0 |
| `upload_acde4ff912` | 4 PURE, 2 UNCERTAIN | 0 | 0 | — | — | 0 |
| `upload_0e46ae10d1` | 3 PURE, 5 UNCERTAIN | 0 | 0 | — | — | 0 |

Reported plainly: on the validation clip, which has **no** labelled within-track change, the
analyzer still fires 25 spans — precision 0.0. On `video5_s0` **every one of 505 boundaries is
unmeasurable** and all 9 tracks come back `TRACK_UNCERTAIN`.

Latency: 0.22–0.30 s per 1,000 frames.

---

## 5. The privilege matrix, and the one thing the measurement changed

| purity state | counted in analytics | gallery write | NAME a player | ANCHOR an exclusion |
|---|---|---|---|---|
| `TRACK_PURE` | yes | yes | yes | yes |
| `TRACK_SEGMENTED` | yes | yes | yes | yes |
| `TRACK_SUSPECT` | yes, certainty lowered | no | **no** | **no** |
| `TRACK_IMPURE` | yes, as uncertain | no | **no** | **no** |
| `TRACK_UNCERTAIN` | yes | yes | **no** | **no** |

The asymmetry on the last row was **corrected after measurement**. The first draft gave
`TRACK_UNCERTAIN` the same consequences as `TRACK_IMPURE` everywhere. `video5_s0` — 505 of 505
boundaries unmeasurable, yet IDF1 0.862 today — showed what that costs: starving its gallery
would be a regression caused by *missing* evidence, the same mistake as scoring an absent OCR
read as a mismatch.

The rule that replaced it: **granting** a privilege that propagates and cannot be undone
requires purity **positively established**; **removing** an already-guarded incremental one
requires **adverse** evidence.

### 5.1 Which gate does what — measured, not assumed

`production_attribution.json`, each gate switched off in turn, three labelled clips:

| arm | compilation IDF1 | parts | wrong same-team | team merges | cut false merges |
|---|---|---|---|---|---|
| V5.1 | 0.121 | 4 | 0 | 0 | 0 |
| all three gates on | 0.2415 | 4 | **10** | **2** | **2** |
| no gallery gate | 0.121 | 4 | 0 | 0 | 0 |
| no naming gate | 0.2415 | 4 | 10 | 2 | 2 |
| no exclusion gate | 0.2415 | 4 | 10 | 2 | 2 |
| no gates at all | 0.121 | 4 | 0 | 0 | 0 |

`no_gallery` came out **byte-identical to V5.1**; `no_naming` and `no_exclusion` came out
**byte-identical to all-gates-on**. The same pattern held on `upload_85833c4c32` (an extra
participant, IDF1 0.4089 → 0.3968) and on the **validation** clip (an extra participant,
4 → 5).

So:

- **The gallery gate was the sole source of every regression.** Withholding writes changes
  *which* samples reach a gallery, which made the resolver less conservative: V5.1's 0 links
  became 14 (3 right, 10 wrong, 1 unverifiable).
- **The naming and exclusion gates had no measured effect on any metric** — and together they
  are what contains F-V6-1.

`purity_gates_gallery` therefore ships **false**. That is a mechanism decision backed by an
attribution experiment, not a threshold fitted to a gate; `may_write_gallery` stays implemented
and switchable, because the rule is sound in principle and this purity signal is simply not yet
good enough to drive it.

---

## 6. F-V6-1, before and after

Chain `C15.P63` of `heldout_compilation_560` (raw track 33: NAVEEN f20373–20768,
VISHWANATHAN f20770–20945):

| arm | purity | decision | player | confirmed to a player? |
|---|---|---|---|---|
| V5.1 | — | `SAME_KIT_CONFLICT_UNRESOLVED` | — | no |
| V6 shipped | — | `SAME_KIT_CONFLICT_UNRESOLVED` | — | no |
| **V6_D** (both sources on) | — | `CROSS_CUT_CONFIRMED` | **P1** | **yes — the wrong man** |
| **P0 / P1 / P2 / P3** | `TRACK_SUSPECT` 0.822 | `CROSS_CUT_AMBIGUOUS` | none | **no** |

The chain's purity is not established, so it may not name a player and may not anchor an
exclusion; `may_write_gallery`, `may_name_player` and `may_anchor_exclusion` are all false on
it, and a `PURITY_TRACK_SUSPECT` interval marks the frames the evidence objects to. Gate PG1
passes on every arm.

---

## 7. What this component does not claim

- It does not find every impure track: recall 0.50 and 0.36 on the development clips, and one
  of F-V6-1's two swaps is invisible to appearance entirely.
- Its precision against labelled changes is low (0.26 / 0.19), and on a clip with no labelled
  changes it still fires. That is affordable **only** because the consequence of a false
  positive is withheld naming rights, not a cut track — and it is exactly why `split` is off.
- It has never been checked against a human. Every number here is against model-made labels.
