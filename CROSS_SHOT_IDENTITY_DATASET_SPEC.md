# CROSS-SHOT IDENTITY DATASET SPECIFICATION

**The question, and only this question:**

> Are these two track segments the same physical player?

This spec exists because the attempt to build the dataset from the existing corpus
produced **zero confirmed SAME_PLAYER episodes**, and the reason was not sample size.
It was a property of the footage. Everything below is written to avoid repeating that.

---

## 1. What went wrong the first time, stated precisely

89 cross-shot candidate pairs were mined from 46,050 frames across 5 videos under a
pre-declared window. 56 were sampled, 42 were labelled. The result:

| label | n |
|---|---|
| SAME_PLAYER | **0** |
| DIFFERENT_PLAYER | 25 |
| UNCERTAIN | 17 |

Three separate defects, each of which independently blocks promotion:

**D1 — the corpus is single-video.** All 89 candidates come from `video1`. `video2`
contains **no camera cuts at all** across three 2-minute segments, and `video3`, `video4`
and `video5` produce no cut-adjacent track pairs inside any plausible continuity window.
A video-level development / validation / frozen-test split is arithmetically impossible.

**D2 — the positive class is not humanly confirmable in this footage.** Every cross-shot
pair falls into exactly one of two groups:

- **cross-team or cross-role** — an India player against a Chinese Taipei player, or a
  player against an official, a courtside staff member or a spectator. Kit colour settles
  it instantly: `DIFFERENT_PLAYER`.
- **same-team** — two players in *identical* kit, separated by several seconds of
  close-up footage, whose shirt backs are not legible in the wide shot. A reviewer cannot
  confirm these either way: `UNCERTAIN`.

There is no third group. **The footage cannot produce a positive**, so no amount of
additional labelling of this corpus changes the outcome.

**D3 — the labelling pass was not blind.** The reviewer had seen the mined candidate
table, which carries `profile_court_distance_m`, before labelling. The packets themselves
are blind and `assert_blind()` passes on every one, but the *pass* was not. It was
mitigated — every verdict rests only on kit, role and build, and any same-kit pair is
`UNCERTAIN` rather than resolved on position — and the mitigation is recorded per row.
The consequence stands: **these labels describe what the corpus contains and must not be
used to select a court-distance threshold.**

A second independent review was also not performed. One reviewer cannot be independent of
themselves, so `passes_agreed` is null on every row rather than recorded as agreement
that never happened.

---

## 2. The footage requirement — the part that actually matters

Do not begin by specifying a target episode count. Begin by specifying **footage in which
a SAME_PLAYER cross-shot episode is confirmable by a human**, because that is the
constraint that failed. Source video must satisfy at least one of:

| C | requirement | why |
|---|---|---|
| **F1** | **singles matches** | two players, opposite kit, opposite ends. Every cross-shot pair is decidable. This is the single highest-yield change and it costs nothing but source selection. |
| **F2** | doubles where **the two players on a side wear visibly different kit** | some tours allow differing shorts, shoes, headbands, sleeve length, or a coloured knee strap. Record which discriminator was used, per player. |
| **F3** | doubles where **shirt backs are legible in the wide shot** | 1080p+ and a camera that does not sit so far back that a 60 px player fills the frame. Legible names are what made `xs_040` decidable (`SHETTY INDIA` against `YANG P H CHINESE TAIPEI`) and their absence is what made `xs_042` undecidable. |
| **F4** | a **second synchronised camera angle** available to the annotator only | lets the reviewer resolve a same-kit pair without using the court position the model is being judged on. Expensive; listed because it is the only way to keep doubles-with-identical-kit episodes. |

**Reject any source video with no detected shot boundaries.** `video2` contributed three
segments and zero candidates. Screen it with `ShotBoundaryDetector` *before* annotation
effort is committed:

```
python scripts/mine_cross_shot_candidates.py
```

and read `outputs/cross_shot/candidates/feasibility.json`. Any video contributing fewer
than 5 candidates is not worth annotating.

---

## 3. Volume and split

| | requirement | rationale |
|---|---|---|
| episodes | **150–200 validated**, of which **≥ 50 SAME_PLAYER** | 42 labelled with 0 positives cannot support any threshold. 50 positives gives a Wilson interval on recall roughly ±0.13 wide, which is the coarsest that is still worth quoting. |
| videos | **≥ 10 independent videos, each ≥ 5 cross-shot episodes** | the split below needs more than two usable folds; below this, cross-shot performance cannot be separated from one video's idiosyncrasies. |
| venues | ≥ 6 distinct | court colour, lighting and camera placement all shift. |
| split | **by VIDEO**: development / validation / frozen_test, disjoint | selecting a threshold on a video that also appears in the test set measures memorisation. |

The frozen test is locked before any evaluation and is never used to select
`max_gap_frames`, `court_distance_threshold_m`, the ambiguity margin, the candidate
window, or the model.

---

## 4. Required stratification

At least **8 SAME and 8 DIFFERENT per cell**; a cell that cannot reach that is reported
as under-powered rather than quietly pooled.

| dimension | strata | why it matters here |
|---|---|---|
| **boundary type** | hard cut / dissolve-or-wipe | the detector distinguishes exactly these two; the policy gates on them |
| **intervening scene** | match play / replay / close-up / crowd-or-bench / graphic / unrelated | **the gap in the current data: 40 of 42 gaps were CLOSE_UP, 2 were GRAPHIC, and not one was MATCH_PLAY.** A policy that must reject replays has never seen one labelled |
| **gap** | ≤ 60 / 61–150 / 151–300 frames | the shipping window must be derived from the SAME_PLAYER gap distribution |
| n boundaries in gap | 1 / 2 / 3+ | 38 of 89 candidates spanned two transitions; a cut to a close-up and back is the common case |
| **court evidence** | valid both ends / one end / neither | the policy abstains on the last two, and the abstention rate is a headline metric |
| profile size | thin (<3) / medium (3–9) / full (10+) reliable observations | `min_observations` is only defensible if thin profiles are represented |
| format | **singles / doubles** | see §2 — singles is where the positives will come from |
| kit | teammates distinguishable / identical | this is the axis that decided every UNCERTAIN in the pilot |
| court side | near / far | far-court boxes are half the height |
| cause | fragmentation / occlusion / left frame / camera zoom | keeps *why the track ended* separate from *whether it is the same person* |

---

## 5. Per-episode fields

```
episode_id, video_id, segment_id
old_track_id, new_track_id
old_track_end, new_track_start, gap_frames
boundary_type            HARD_CUT | DISSOLVE_OR_WIPE          (from the detector)
boundary_frame, last_boundary_frame, n_boundaries_in_gap
intervening_scene        MATCH_PLAY | REPLAY | CLOSE_UP | CROWD_OR_BENCH |
                         GRAPHIC | UNRELATED_SCENE | UNCLEAR  (ANNOTATED, never detected)
final_label              SAME_PLAYER | DIFFERENT_PLAYER | UNCERTAIN
reason                   [] free-text tags
kit_discriminator        NAME_ON_BACK | DIFFERENT_KIT | HEADBAND | SHOES |
                         NONE_AVAILABLE                        ← NEW, and load-bearing
review_pass_1, review_pass_2, passes_agreed
label_provenance         DIRECT_PACKET_REVIEW | TRACK_IDENTIFICATION
court_side_old/new       NEAR | FAR | UNKNOWN
```

`kit_discriminator` is new and is the field the pilot most needed: it records *what let
the reviewer decide*, so "we could not tell" becomes a measurable rate rather than an
absence.

`label_provenance` is also new. Once a track has been identified in one episode, the
verdict for another episode containing the same track follows without re-opening it. That
is legitimate, but it is **not an independent review**, and pooling the two without saying
so overstates the reviewing done. In the pilot: 23 direct, 19 derived.

---

## 6. Blind packets — what is shown and what is withheld

Packets are generated by `scripts/make_cross_shot_packets.py` and guarded by
`player_tracking.cross_shot_groundtruth.assert_blind()`, which substring-matches the
serialised packet at any depth.

**Shown:** raw frames; the two tracks drawn; every other tracked person in grey; frame
numbers; the old track at its **last court-valid frame** and the new track at its **first**
— which is the evidence production actually uses; three evenly spaced samples *inside the
gap* so the reviewer can answer the scene question; and the two crops side by side.

**Withheld:** court distance, boundary type, profile sizes, strata, and every model
quantity. Both `court_distance` and `boundary_type` are banned even though they are
measurements rather than predictions — the whole policy is a threshold on the first and a
gate on the second, so showing either shows the answer.

**Not drawn, deliberately:** the Kalman forward prediction that the same-shot packets
carry. Across a cut the camera transform changed, so a confident white box in the wrong
place would actively mislead.

Two implementation notes worth keeping:

- The guard bans `matched` / `match_score` / `best_match`, **not** bare `match`. A bare
  ban rejects the packet for containing the word "match" inside the legitimate
  `MATCH_PLAY` scene option — the guard caught exactly that on its first run. The fix is
  to ban the model-decision senses, never to weaken the guard to key-level matching.
- The first packet design showed the old track's **last** frame. For a long track that was
  still alive when the camera cut to a close-up, that frame is a drifted box on a
  background person, and it invites `DIFFERENT_PLAYER` for a reason the model cannot see.
  Show the last **court-valid** frame instead.

---

## 7. Review protocol

1. **Pass 1** — blind, from `sheet.jpg` only. The reviewer must not have seen the mined
   candidate table, which carries the court distance. This is the specific failure of the
   pilot (D3) and is the easiest to avoid: generate packets, then hand over only the
   packet directory.
2. **Pass 2** — a *different* reviewer, independently, on **≥ 30%** of episodes and on
   **100% of UNCERTAIN**. Record both passes. Publish the disagreement rate; the same-shot
   corpus ran 16.7% (3 of 18) and that is the honest measure of difficulty.
3. Disagreement resolves to `UNCERTAIN`, never to whatever the model said.
4. **UNCERTAIN is a real answer.** It is excluded from precision and recall and reported
   separately. 17 of 42 pilot episodes are UNCERTAIN and forcing them into a class would
   have manufactured a positive rate out of nothing.

---

## 8. Sampling rules

- **Deterministic and seeded.** The pilot used
  `player_tracking.continuity_groundtruth.sample_balanced` with seed `20260824` over the
  strata in §4 — the same sampler the same-shot corpus used, which keeps the two datasets
  comparable.
- **Never sample by model score, predicted class, or court-distance rank.** Selecting
  episodes the model finds interesting produces a set the model is already good at.
- **Exclude nothing after seeing a label.** The mining window is declared in
  `MINING_RULE` before any label exists.
- **The mining window is a dataset parameter, not a policy threshold.** It is deliberately
  wider than anything shippable — old track ends ≤ 45 frames before the first boundary,
  new track starts ≤ 120 frames after the last, total gap ≤ 300 — so it cannot truncate
  the positive distribution it exists to measure. The shipping `max_gap_frames` must be
  derived *from the labelled SAME_PLAYER gaps* and must be narrower than 300.

---

## 9. What this dataset still will not give you

**MOT metrics.** IDF1, ID precision, ID recall, ID switches, fragmentation, HOTA and MOTA
are **frame-level** identity metrics and cannot be derived from continuation episodes: an
episode says two tracks are the same person, not who is in every box on every frame. They
remain `NOT_MEASURED` until the separate frame-level dataset in
`IDENTITY_DATA_COLLECTION_SPEC.md` §"Dataset B" exists. Do not estimate them from 150
episodes.

**Global identity.** Cross-shot identity *within* a video is not persistent identity
*across* videos. Global identity needs a validated enrolment/profile system and its own
dataset, and `global_player_id` stays null regardless of what this dataset shows.

---

## 10. Acceptance checklist

- [ ] ≥ 10 videos, each contributing ≥ 5 cross-shot episodes
- [ ] ≥ 150 validated episodes, of which ≥ 50 `SAME_PLAYER`
- [ ] every episode has a non-`NONE_AVAILABLE` `kit_discriminator`, **or** is `UNCERTAIN`
- [ ] ≥ 8 SAME and ≥ 8 DIFFERENT in every §4 cell, or the cell is reported under-powered
- [ ] ≥ 1 `MATCH_PLAY`, ≥ 8 `REPLAY` and ≥ 8 `GRAPHIC` intervening scenes
- [ ] development / validation / frozen_test are **video-disjoint**
- [ ] pass 1 reviewer never saw the candidate table; `blind: true` is truthfully recorded
- [ ] pass 2 by a different reviewer on ≥ 30% and on 100% of UNCERTAIN
- [ ] disagreement rate published
- [ ] `assert_blind()` passes on every packet, and the guard's own tests pass
