# Player identity: production audit

Written before any production code change. Source for every number: the repository as it
stands, plus one new measurement (`scripts/player_identity_purity_probe.py` →
`outputs/player_identity_benchmark/purity_probe.json`).

All labels are **model-made**. No human-verified identity ground truth exists.

---

## 1. State at the start

| item | state |
|---|---|
| production | `legacy` (v1) — `config/player_identity.yaml: mode: legacy` |
| V4 / V5 / V5.1 / V6 | opt-in candidates, all NOT_READY; V6 = `NO_ADMISSIBLE_ARM` |
| reviewer registry | 1 active reviewer, 0 with `player_identity_annotation` |
| human identity ground truth | none |
| final test `v4_test_compilation_900` | perception only; no identity output of any version |
| best measured candidate (V6 arm D, compilation) | IDF1 0.571, precision 0.947, coverage 0.432, cross-team merges 0, cut recovery 21/68, **2 same-team wrong links** |

---

## 2. The identity contract already exists, and is mostly correct

The brief's section 3 asks for four strictly separated ids. Three of the four are already
real, and the separation is enforced rather than asserted.

| id | where it lives | status |
|---|---|---|
| `detection_id` | not materialised; a detector box has no id that survives its frame | by design |
| `track_id` | `players[].local_track_id` → `PlayerIdentityManager.tracks` key | **exists** |
| `track_segment_id` | `Tracklet(track_id, seg)`, public id `T{track_id}.{seg}`, emitted on every `track_map` row as `segment_id` | **exists upstream, absent from the downstream contract** |
| `player_id` | `Identity.player_id` → `P1`, `P2`, … | **exists** |

`src/identity/player_identity.py:10-15` states the rule in the module header: *"`track_id ==
player_id` is never assumed. A player is a set of tracklet SEGMENTS, and the mapping is
`(track_id, start_frame, end_frame) -> player_id` … so this layer SPLITS before it JOINS."*
One `track_map` row per `Tracklet`, never per track.

Ownership honours it too. `player_identity_service.owner_key` returns `P3` under a
resolution and **excludes** an event whose tracklet is not a confirmed participant, counting
it under `NOT_A_CONFIRMED_PARTICIPANT` rather than crediting a raw track
(`player_shot_counts`).

### Three defects in the contract, all in presentation rather than logic

1. **`track_segment_id` never reaches a consumer.** `Resolution.event_identity` is a frozen
   four-key contract — `track_id`, `player_id`, `player_identity_confidence`,
   `identity_state` — and its own docstring says downstream depends on that shape. The
   segment id is in hand at that point (`self.entry()` returns the row containing
   `segment_id`) but is dropped. Only the dev-only `debug_rows` table shows it.
2. **`track_id` is overloaded with a player id on two surfaces.**
   `player_performance_service.display_name` returns `{"track_id": "P5", "player_id": "P5"}`
   in its persistent branch, and `player_shot_counts` emits rows as `{"track_id": owner}`
   where `owner` is `"P3"`. The values are right and the contract is not violated, but a
   field named `track_id` holding a player id is how the next confusion gets introduced.
3. **`identity_state` is three different vocabularies under one name.**
   `perception_schema.IDENTITY_STATES` is the frame-level tracker vocabulary
   (`NEW`/`ACTIVE`/`LOST`/…); `player_identity.IDENTITY_STATES` is the association
   vocabulary (`CONFIRMED`/`IDENTITY_UNCERTAIN`/…); `CANONICAL_STATES` is the production
   vocabulary. `annotate_frames` writes the second under the name
   `player_identity_state`. Nothing is wrong today; nothing stops it going wrong.

**Assessment: GATE 1 is substantially met in logic. The production build must close the
segment-id gap and stop overloading the field names, not rebuild the contract.**

---

## 3. Track purity already exists — and is blind to the failure that matters

`build_tracklets` is the only place in the entire stack that creates a segment boundary.
`stitch`, V5 chains, V5.1 checks and V6 jersey all treat a tracklet as atomic and express
doubt through `state` / `intervals` / `possible_players` instead of cutting. That separation
is clean and worth keeping.

It splits on seven signals:

| boundary | evidence | threshold |
|---|---|---|
| `SHOT_CHANGE` | shot index differs | — |
| `DISSOLVE` | flagged dissolve in the gap | — |
| `TELEPORT` | ≤2-frame gap, image jump > 1.0 box heights **and** court jump absent or > 3.0 m | `teleport_box_heights` |
| `KINEMATIC_JUMP` | ≤2-frame gap, image jump > 0.9 box heights | `kinematic_jump_box_heights` |
| `ENCOUNTER` / `ENCOUNTER_OVERLAP` | a V4 crossing group that was reassociated or conflicted | `v4.tracker_consistency` |
| `APPEARANCE_CHANGE` | recursive global-minimum change point on windowed mean shirt embeddings, min cosine < 0.60, both sides ≥ 1.0 s, ≥ 2·m samples | `appearance_split_similarity` |
| `OCCLUDED_HEAD` / `OCCLUDED_TAIL` | head/tail frames with coverage > 0.50 | `occlusion_iou` |

**What it does not produce: a purity score, a purity state, a purity confidence, or a purity
evidence record.** The only purity output anywhere is `split_reason` on the segment that
follows a cut, plus the aggregate `stats.tracks_split_for_purity`. So no later stage can ask
"is this unit trustworthy?" — and none does.

### 3.1 How often a raw track actually holds two people

New measurement. The labels record a raw track as `(track, frame-range, person)` segments, so
a labelled identity change is an adjacent pair naming two different people.

| clip | role | raw tracks | tracks in labels | **identity changes inside a track** | of which same-team |
|---|---|---|---|---|---|
| `heldout_compilation_560` | development | 25 | 18 | **30** (in 14 tracks) | 29 |
| `upload_85833c4c32` | development | 24 | — | **14** (in 8 tracks) | 10 |
| `heldout_ashith_1000` | validation | 23 | — | 0 | 0 |
| `video5_s0` | regression | 9 | — | 0 | 0 |
| `upload_acde4ff912` | regression | 6 | — | 0 | 0 |
| `upload_0e46ae10d1` | regression | 8 | — | 0 | 0 |

**F-V6-1 was not an incident. It is one of 44, and 39 of the 44 are between same-kit
teammates.** Impurity is concentrated entirely in the cut-heavy same-kit doubles footage —
exactly where identity is hard — and is absent from the clips where identity already works.

This is the strongest argument in this audit for making purity first-class: the cross-cut
layer has been assigning identities to units that, on the development clips, are two people
in 44 places, with no mechanism anywhere that knows it.

### 3.2 What a change-point detector can see

For every interior boundary of every labelled track, a window of 8 real observations before
against 8 after, on every channel the ingest already carries. Scorable candidates only: a
boundary whose windows cannot be graded is EXCLUDED, never counted as a negative.

Rank AUC of "this value indicates an identity change":

| signal | compilation | `upload_85833c4c32` | used by `build_tracklets` today |
|---|---|---|---|
| `low_cos` (mean of shorts/shins/shoes) | **0.910** | **0.959** | no |
| `shorts_cos` | 0.842 | 0.959 | no |
| `shins_cos` | 0.899 | 0.906 | no |
| `shoes_cos` | 0.846 | 0.885 | no |
| `app_cos` (shirt) | 0.860 | 0.935 | yes (threshold 0.60) |
| `pose_dist` | 0.825 | 0.849 | no |
| `h_ratio_dev` | 0.771 | 0.745 | no |
| `facing_flip` | 0.674 | 0.692 | no |
| `coverage_max` | 0.556 | 0.654 | yes (edge trim) |
| `gap_frames` | 0.508 | 0.493 | yes |
| `court_jump_m` | 0.458 | 0.507 | yes |
| `jump_h` | **0.449** | 0.603 | **yes — the main split signal** |

Two results matter.

**First: the signals V4 splits on are the ones that do not work.** `jump_h` is at or below
chance (0.449 on the compilation). That is not a tuning problem — it is structural. A tracker
hands one person's box to another when the two are close together and moving slowly, which is
precisely when the foot point does not jump. The kinematic and teleport splits are built for
a box teleporting across the frame, and they are correct for that; they cannot see a swap at a
crossing.

**Second: appearance is a weak cross-cut identity signal but a strong local change-point
signal.** V5.1's same-kit analysis measured teammate shirt AUC at 0.56 across camera cuts.
Locally — two windows a few frames apart, same lighting, same scale, same camera — the same
channels reach 0.86–0.96. The difference is the comparison, not the channel. A purity
analyzer can therefore work where the cross-cut resolver cannot.

### 3.3 Why splitting on it is nevertheless not viable

The base rate defeats it. 30 positives against 8,845 scorable negatives on the compilation,
and ~14,000 candidate boundaries in total.

Operating points of a clustered detector (a maximal run of firing candidates = one split,
which is what a detector actually does; a channel with no sample does not vote):

| compilation | splits made | real changes found | recall | spurious splits | precision |
|---|---|---|---|---|---|
| thr 0.60, 2 votes | 4 | 2 / 30 | 0.067 | 2 | **0.50** |
| thr 0.70, 1 vote | 279 | 15 / 30 | 0.50 | 264 | 0.054 |
| thr 0.75, 1 vote | 494 | 21 / 30 | 0.70 | 473 | 0.043 |
| thr 0.80, 2 votes | 339 | 21 / 30 | 0.70 | **318** | 0.062 |
| thr 0.85, 1 vote | 825 | 26 / 30 | 0.867 | 799 | 0.032 |

Best precision anywhere in the sweep at useful recall: **0.07**. To find 21 of 30 real changes
costs 318 spurious splits on a clip with 25 raw tracks. Section 8 of the brief forbids exactly
this: *"track-purity improvements must not create unacceptable fragmentation."*

And recall can never be completed. Track 33's **first** change (frame 20373, VISHWANATHAN →
NAVEEN) has **every appearance channel `None`** — no shirt, no shorts, no shins, no shoes
embedding in either window, because the crops were too small, too occluded or skipped by the
sampling stride. Only `pose_dist` (0.182) was measurable. Its second change (frame 20770,
NAVEEN → VISHWANATHAN) is clearly visible: `app_cos` 0.573 against a negative median of 0.963.

So on the one chain that caused F-V6-1, one of the two swaps is detectable and the other is
invisible to appearance entirely.

**Conclusion carried into the design: a production TrackPurityAnalyzer must not earn its place
by splitting. It must earn it by scoring, and by withholding privileges from a unit it cannot
vouch for.** `UNVERIFIABLE` has to be a first-class purity state, because treating
unmeasurable purity as purity is precisely what produced F-V6-1.

---

## 4. Why F-V6-1 happened: three independent causes

Chain C15.P63 contained NAVEEN (f20373–20768) and VISHWANATHAN (f20770–20945).

1. **Purity.** `build_tracklets` had no signal for a same-kit swap at a crossing (§3.2), so
   track 33 was never split. V4's `_appearance_split` nominally could have — the boundary's
   `app_cos` of 0.573 is below its 0.60 threshold — but its guards prevent it: it needs ≥ 2·m
   appearance samples, both sides ≥ 1.0 s, and it cuts only at the **global** minimum of the
   segment, one cut per recursion level.
2. **Chain construction.** `chains()` keys by `(V4 player_id, scene)`, so a chain inherits
   whatever V4 concluded. Even a split track can be re-joined into one chain by `stitch`.
   Nothing re-checks a chain's internal consistency.
3. **Evidence pooling with no purity gate.** `jersey_of(chain)` takes keyframes from the whole
   chain, ordered BACK-facing first, and memoises one consensus per `chain.id`. The
   back-facing frames came from the VISHWANATHAN half; the read was *correct for the frames it
   read*, and was then applied to the whole chain. V5.1's exclusion rule then handed the
   remaining identity to the batch's other same-kit chain. Both the naming and the exclusion
   assume a pure chain, and neither checks.

Each cause is sufficient on its own. Fixing only the first is what the probe shows is not
affordable; fixing the third is cheap, safe, and addresses the cascade as well.

---

## 5. Downstream contract today

Required by section 45 on every downstream record: `track_id`, `track_segment_id`,
`player_id`, `player_identity_confidence`, `identity_state`.

| consumer | track_id | track_segment_id | player_id | confidence | identity_state |
|---|---|---|---|---|---|
| `Resolution.event_identity` | ✓ | **✗** | ✓ | ✓ | ✓ |
| `track_map` row | ✓ | ✓ (`segment_id`) | ✓ | ✓ (`association_confidence`) | ✓ |
| frame players (`annotate_frames`) | ✓ | **✗** | ✓ | ✓ | ✓ (renamed `player_identity_state`) |
| contact / rally rows (`contact_identity_service`) | ✓ | **✗** | ✓ | ✓ | ✓ |
| stroke rows (`stroke_service`) | owner key only | **✗** | **✗** | **✗** | **✗** |
| aggregate player records (`persistent_player_records`) | `track_ids` (list) | **✗** | ✓ | **✗** | **✗** |
| AI Coach context | ✓ | **✗** | **forbidden** | **✗** | prose only |

Two constraints the production build must respect rather than break:

- `event_identity`'s four-key shape is depended upon. A fifth key is additive and safe; a
  rename is not.
- `coach_context.FORBIDDEN_KEYS` blocks `player_id` from ever entering the coach context, and
  the block is enforced by a serialised-blob scan and asserted by
  `test_player_identity_hardening.py`. The coach gets labels and prose, never ids. Section 47
  is already satisfied through `_identity_status`, which emits three distinct texts and
  appends *"the identity itself is NOT validated against human-verified ground truth"*.

---

## 6. OCR cost structure today

Measured (V6, `v6_performance.json`): on `upload_85833c4c32` jersey OCR is **234.1 s of a
253 s identity pass — 92.4%** — for 125 reads over 23 chains, with **`resolved_by_jersey: 0`**.
On the singles clip it makes 0 reads.

So the demand-driven *principle* is already implemented and works: OCR runs only where a
same-kit conflict asks for it (`assign` → `_same_kit_batch` gate). What is missing is
everything that limits the cost **once** it is asked for:

| section | requirement | today |
|---|---|---|
| 18 | run only if OCR could change the assignment | partly: gated on a same-kit batch existing, not on whether a read could move the decision |
| 19 | 3–4 reads per unresolved segment | `max_reads_per_chain: 4`, but `founding_max_reads: 12` for founding/new chains — raised to break a bootstrap deadlock |
| 20 | early stop on agreement; `OCR_CONFLICT` on disagreement | early stop exists (unanimous consensus + `min_reads`). **No early stop on persistent disagreement** — a chain whose reads keep conflicting burns its whole budget |
| 21 | cache by video / frame / segment / crop hash / model hash | a `jersey_ocr_cache` directory exists; keyed per crop. Not keyed by segment, and the budget is memoised per `chain.id` only within one run |

The single largest available saving is section 20's conflict stop: F-V6-2 records that one
founding chain stays AMBIGUOUS at 12 and even 16 reads. Those reads are pure waste and are
knowable after three.

---

## 7. Observability, failure safety, performance, determinism

**Observability (section 28).** Richer than the brief assumes. Every tracklet carries
`components`, `candidates`, `possible_players`, `split_reason`, `association_reason`,
`intervals`, `encounter`, `recovery`, `kinematic_epoch`, `gallery_trusted`; every chain record
carries the full per-component evidence with `MEASURED`/`MISSING`/`UNAVAILABLE` states, the
assignment score, the joint margin, the infeasible players with reasons, and the V5.1/V6
decision detail. Missing against section 28: `track_segment_id` in the event contract, a
purity record, and a gallery version.

**Failure safety (section 30).** Already the design. Providers are made through
`make_jersey` / `make_reid_v6` and degrade to `DisabledJersey` / `DisabledReIDV6` with a
`reason`; an unavailable channel is `UNAVAILABLE` and carries no weight; a component that
cannot be measured is `MISSING`, never zero. `court` is `None` unless the court validated that
frame. The weighted score renormalises over MEASURED components only. Nothing here needs
rebuilding — it needs an explicit crash test per section 48.

**Performance (section 31).** The fast/slow split exists physically: the expensive pass is one
sequential video decode (`player_identity_io.embed_video`) and OCR is lazy inside the
resolver. Per-stage timing is already collected (`timing.purity_s`, `ingest_s`,
`associate_s`, `gallery_scoring_s`, `assignment_s`, `recovery_window_s`, `window_checks_s`,
`jersey_s`). Missing: a purity-stage latency line, and a named budget check.

**Determinism (section 33).** `scripts/player_identity_v6_reproduce.py` already shows legacy,
V3-rejected, V4, V5 and all six V5.1 arms reproducing their stored results exactly, and
`player_identity_v6_amend.py` refuses to record an amendment unless that holds. Code, config,
model, benchmark and calibration hashes are recorded; the ground-truth hash is `null` because
no human ground truth exists.

---

## 8. What the production build must add

In the order the evidence supports:

1. **`TrackPurityAnalyzer`** (section 5) with `analyze` / `detect_change_points` / `segment` /
   `confidence` / `evidence`, emitting the five purity states plus an explicit unverifiable
   case. Scores by default; splits only at a high-precision operating point that the benchmark
   must justify.
2. **Purity as an evidence gate** (sections 6, 23, 24): an impure or unverifiable unit may not
   write a gallery, may not name a player, and may not anchor an exclusion. This is the
   F-V6-1 fix the probe says is affordable.
3. **`track_segment_id` through the contract** (sections 3, 45) as an additive fifth key, plus
   the segment id on the debug overlay (section 29).
4. **OCR conflict stop and a read budget justified by benchmark** (sections 19, 20), and a
   cache key that includes segment and model hash (section 21).
5. **An explicit `v6_production` configuration version** (section 34), leaving `legacy`, `v4`,
   `v5`, `v5_1` and `v6` byte-identical.
6. **Purity benchmark metrics** (section 8) and the full metric set (section 38).
7. **Failure-safety and determinism tests** (sections 30, 33, 48).

What it must **not** do: tune a splitting threshold until F-V6-1 disappears. The probe above is
the reason — at the recall needed to catch it, the same setting makes 318 spurious splits on
the same clip.

---

## 9. Blockers that no code in this repository can clear

- **Human ground truth** (gates 21, 22): 1 active reviewer, 0 scoped. Worse, F-ANN-1 records
  that the external-validation annotation store keeps the latest record per event across
  reviewers and shows everyone's labels as "Your labels so far" — so the existing tool
  *cannot* provide independent second review, and `annotation.py` / `common.py` are the frozen
  contract. Section 36's blindness requirement needs a store change that is out of scope here.
- **Model approval** (gates 23, 24): both providers are `LICENCE_VERIFIED_NOT_APPROVED`,
  `approved_by: null`. Licences are verified (Apache-2.0 each); approval is the owner's.
- **Final test** (gates 32, 33): `v4_test_compilation_900` must stay untouched until candidate,
  code, config, model and ground truth are all frozen and the gates pass.

Production therefore remains `legacy` whatever this build measures.
