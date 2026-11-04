# Player identity V5 - architecture

V5 is `player_identity.mode: v5`. It is opt-in only: the shipped default is still `legacy`;
V4 (`candidate`) and V3 (`v3_rejected`) stay selectable and reproduce their stored
resolutions exactly.

Code:

- `src/identity/player_identity_v5.py`: camera cuts, gallery, cross-cut resolver.
- `src/identity/person_reid.py`: pluggable ReID.
- `src/identity/player_identity.py`: mode, config, hooks.
- `src/identity/player_identity_io.py`: cut signal, ReID adapter.

Configuration: `config/player_identity.yaml`, section `v5:`.

## 1. Pipeline

```
Person detection -> ByteTrack -> tracklets (V4 purity: shot changes, dissolves, teleports,
                                           kinematic jumps, conflicting crossings)
   -> CAMERA_CUT events (perception shot detector + pixel cuts + dissolves)
   -> same-shot identity: V4 exactly (tracker-preserving crossings, stitching, short-tracklet
      attachment, gallery hygiene)                                   [stitch]
   -> cross-cut identity: V5                                         [resolve_cross_cut]
        within-shot CHAINS -> per-batch GLOBAL ASSIGNMENT to persistent players
        -> joint margin -> recovery window -> trusted gallery update
        -> temporal recovery (joint, on final galleries)
   -> persistent player_id + canonical_state + intervals            [track_map]
   -> kinematic validation -> stroke / rally ownership -> analytics -> AI Coach
```

## 2. Camera cuts as events

`camera_cut_events(m)` turns every scene boundary into an event:

```json
{"event": "CAMERA_CUT", "frame": 2543, "timestamp": 84.77, "confidence": 0.75,
 "confidence_status": "NOT_VALIDATED", "previous_shot_id": "shot_3", "new_shot_id": "shot_4",
 "reason": "SHOT_DETECTOR", "sources": ["SHOT_DETECTOR"], "pixel_signal": null}
```

**Sources.** Two independent detectors feed the events:

- the perception shot detector (`is_boundary`; it barely fires: 0-5 boundaries per clip);
- the pixel detector, an isolated spike in the 64x36 thumbnail change. It finds 8-13 per 180 s.
  Its change / local median / ratio / run length are now kept
  (`player_identity_io.scene_cut_signal`).

Dissolves come from the perception `is_dissolve` flag.

**Confidence** is a declared function of detector agreement and the pixel ratio. No labelled
cut ground truth exists, so it is NOT_VALIDATED:

| evidence | confidence |
|---|---|
| shot detector and pixels agree (within 2 frames) | 0.95 |
| shot detector only | 0.75 |
| pixels only | 0.60-0.95 by ratio |
| gradual transition (pixel run longer than 1 frame) | x 0.8 |
| dissolve | 0.50 |

**Every boundary separates scenes** (continuity is never assumed across a possible cut). Events
below `camera_cut.confidence_threshold` are only labelled `LOW_CONFIDENCE_BOUNDARY`.

## 3. Same shot vs across a cut

| | inside a shot | across a camera cut |
|---|---|---|
| who decides | V4 (unchanged code path, `_v4_logic`) | V5 cross-cut resolver |
| evidence | tracker continuity, court / motion geometry, crossing hypothesis tests | shirt, lower body, pose proportions, gallery consistency, court half, player history, ReID (UNAVAILABLE) |
| a weak / unmeasurable case | identity kept, IDENTITY_UNCERTAIN interval | IDENTITY_UNCERTAIN (no id), or RECOVERY_PENDING if too few frames |
| a new tracker id | nothing by itself | never a new player by itself |

**Chains.** Inside one scene, the tracklets V4 put under one identity form a chain; a tracklet V4
left unassigned is a chain of its own. V5 re-decides only the links between chains. It never
re-cuts a chain. Off-court people, encounter-overlap pieces, occluded edges and V4 conflicts are
not chains: they keep V4's decision.

## 4. The cross-cut score (per chain x persistent player)

| component | how it is measured | state when absent |
|---|---|---|
| `reid` | gallery top-3 weighted cosine of the chain's ReID mean | UNAVAILABLE (no approved model) |
| `appearance` | shirt HSV: gallery top-3 weighted cosine, mapped (0.60-0.95 to 0-1). **Raw < 0.80: infeasible** (cross-team guard, = v1 `min_cross_scene_appearance`) | MISSING |
| `lower_body` | shorts / shins / shoes, the same per channel, averaged | MISSING |
| `pose` | scale-free limb-proportion vector: exp(-mean abs diff / 0.12) | MISSING |
| `body_shape` | no camera-independent stature estimate exists | UNAVAILABLE (weight 0) |
| `gallery` | all channels against the player's long-term weighted centroid | MISSING |
| `court_context` | the chain's half vs the player's last half: same 1.0; opposite within 30 s 0.0 (evidence, not a veto); opposite later 0.5 | MISSING |
| `history` | exp(-gap / 120 s) since the player's last confirmed chain | MISSING |

- **Infeasible pairs:**
  - the player is on screen at the same time (more than 8 frames of overlap: a hand-over is
    tolerated);
  - gap > 600 s;
  - no appearance-type channel measured;
  - shirt raw < 0.80.
- **Score** = weighted mean over MEASURED components only. Weights: ReID / appearance / lower
  body 1, pose 0.5, gallery 0.5, court 0.5, history 0.25, body shape 0.
- Unavailable evidence is never negative.

## 5. Global assignment

- **Batches.** Chains of one scene born within 30 frames of each other: the players re-appearing
  after a cut. A chain born later in a long scene is its own batch, matched against every player
  not on screen at that moment.
- **Solver.** Rows are the batch's chains. Columns are the persistent players, plus one "not an
  existing player" column per chain, valued at `new_player_max_score` (0.35).
- **Linear assignment** (`scipy.optimize.linear_sum_assignment`, the Hungarian method) maximises
  the total. One player can never take two chains of a batch.
- **Joint margin** of an accepted pair = best total - best total with that pair forbidden.
  - It is large only when no other whole-batch assignment explains the batch about as well.
  - Two same-kit teammates that could be swapped have a joint margin near 0. They stay uncertain
    even when each one's individual score is high.
- **Decision per chain:**

| condition | decision |
|---|---|
| fewer than 15 real frames, but it matched a player | RECOVERY_PENDING (no id) |
| matched, score >= 0.65 and joint margin >= 0.13 | CROSS_CUT_CONFIRMED |
| matched otherwise | CROSS_CUT_AMBIGUOUS: IDENTITY_UNCERTAIN, PROVISIONAL identity with the possible players |
| "not existing", but it resembles a player another chain took (score >= 0.35) | LOST_JOINT_ASSIGNMENT: uncertain |
| "not existing", a substantial player-class chain V4 did not doubt | NEW_PLAYER_NO_EXISTING_MATCH |
| the same, but V4 left the chain uncertain inside its shot | V4_UNCERTAIN_NOT_FOUNDED (stays uncertain; V5 never turns a within-shot doubt into a new participant) |
| short, nothing similar | UNMATCHED |

## 6. Recovery window and temporal recovery

- **Recovery window.** A confirmed chain is confirmed from the first window (30 real frames,
  doubling) whose evidence alone is already decisive.
  - The frames before that point get a `RECOVERY_PENDING` interval: identity assigned, certainty
    pending, exactly like V4's crossing intervals.
  - `Resolution.canonical_state` reports RECOVERY_PENDING there and CONFIRMED_PLAYER after.
- **Temporal recovery.** After the last scene, the chains still uncertain are assigned again,
  jointly per scene, against the final galleries, with the same thresholds.
  - Later evidence can decide what the first pass could not.
  - A teammate chain on screen at the same time still competes: an individual re-check let a
    teammate win by default on development data, so it is joint.
  - Recovered chains never feed a gallery.

## 7. PlayerIdentityGallery

- **Contents.** Per persistent player: per CONFIRMED chain, one mean unit embedding per channel
  (shirt, shorts, shins, shoes, ReID) and one median pose vector, with time and confidence. Up
  to 16 chains.
- **Similarity.** Weighted mean of the top-3 sample similarities, with weight = confidence x
  exp(-decay x age in minutes). Decay is 0, as in v1.
- **Update only from a decided chain.** FOUNDING, NEW, or CONFIRMED with score >= 0.70.
  Additional conditions:
  - a player-class chain;
  - crops of at least 60 px;
  - V4 interval frames excluded;
  - not closer (by > 0.02) to another player's gallery (contamination, counted as
    CLOSER_TO_ANOTHER_PLAYER).
- **Never updated from** uncertain, ambiguous, pending, recovered or first-post-cut-crop-only
  evidence.

## 8. Constraints that are not hard-coded counts

- **Match format.** The expected count (singles 2 / doubles 4) stays a validation check:
  - more confirmed participants than expected is PLAYER_IDENTITY_ANOMALY;
  - fewer is PLAYER_COUNT_UNCERTAIN.
- **No cap on players.** Compilations legitimately contain more people (the development clip
  has 6).
- **Off-court evidence wins.** OFF_COURT_PERSON tracklets (line judges, spectators, officials)
  are never chains, and nothing in V5 can override them.

## 9. Document additions (V5 only)

| where | field |
|---|---|
| resolution | `camera_cuts` (events), `v5` (decisions, per-batch chain records with candidates, infeasible players with raw shirt similarity, joint margins, confirm frames, gallery summaries, timing) |
| `stats` | `camera_cuts`, `v5_decisions`, `v5_decision_observations` |
| `track_map` entries | `cross_cut` (chain, scene, decision, player, score, joint margin, confirm frame, candidates), plus V4's `tracker_state`, `intervals`, `tracklet_role` |
| player analytics | `identity.identity_certainty`: uncertain share of tracked time, camera cuts in span, cross-cut links, `identity_validated: false` |
| AI Coach | "PERSISTENT_PLAYER_IDENTITY_PARTLY_UNCERTAIN: ... for N% of its tracked time the identity is uncertain or still being confirmed (after a camera cut ...), so player-level statistics for those intervals are not reliable; the identity itself is NOT validated ..." |

Legacy and V4 documents carry none of these (test w02). `Resolution.event_identity` keeps its
4-key contract.

## 10. Configuration provenance

| value | origin |
|---|---|
| `recovery.ambiguity_margin` 0.13 | **selected on development data**: largest joint margin of a wrong dev decision (0.080) + 0.05, the V3 / V4 rule (`v5_dev_selection.json`) |
| `min_identity_score` 0.65 | inherited: v1 0.55 + v1 long-gap extra 0.10 |
| `new_player_max_score` 0.35 | inherited: v1 0.55 - v1 margin 0.20 (v1's "resembles somebody" boundary) |
| `min_cross_cut_appearance` 0.80, `update_confidence` 0.70, `contamination_margin` 0.02, `change_of_ends_min_seconds` 30 | inherited from v1 |
| `confirmation_frames` 15 | inherited from V3 / V4 |
| windows, batch 30, hand-over 8, history tau 120 s, horizon 600 s, `min_quality` 60 px, weights | declared before any V5 number was looked at |

## 11. What V5 cannot do

- **Separate same-kit teammates when only colour is available.** On the development clip, HSV
  shirt similarity between teammates (0.67-0.72) overlaps with the same player across a venue
  change (0.73). Such chains stay IDENTITY_UNCERTAIN.
- **Link a returning player whose shirt similarity fell below 0.80** (lighting, venue). Such a
  chain founds a new player: a false split, not a false merge.
- **Fix a within-shot impurity.** One raw track holding two people is V4's domain. V5 only
  refuses to promote it.
- **Use ReID.** None is approved.
