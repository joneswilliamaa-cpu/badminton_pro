# Player identity V5 - failure analysis

**Label caveats.**

- Every label is model-made.
- The consumed clips were scored once, after the V5 freeze. **Nothing here was used to change
  V5.** Changes derived from consumed clips would be the tuning the brief forbids.
- The new footage has no labels: its behaviour is described label-free.

## 1. What V5 fixed

| problem (V4 baseline) | V5 | evidence |
|---|---|---|
| 85-93% of new-footage observations unconfirmed | 84% (development segment) / 57% (validation segment) unconfirmed; any-id coverage 0.10 -> 0.37 and 0.15 -> 0.80 | v5_results_newfootage.json |
| a returning player founds a new identity after every cut (8 participants for 4 on the compilation clip) | 4 participants for 4 (PLAYER_COUNT_CONSISTENT) on the consumed compilation clip; 6 -> 4 on the new development segment | v5_results_consumed.json, v5_results_newfootage.json |
| cross-cut links on a clean broadcast clip | consumed Ashith test: 6/6 returning events re-identified (V4 3/6); IDF1 0.810 -> 0.997, coverage 0.680 -> 0.993, 0 merges | v5_results_consumed.json |
| singles after cuts | video5: re-identified 4/6 (V4 3/6), cross-cut identity accuracy 0.50 -> 0.79, IDF1 0.805 -> 0.862 | v5_selection.json |
| fragmentation inside long scenes | development: IDF1 0.357 -> 0.407, switches 9 -> 8, fragmentation 7 -> 6, false merges unchanged (4) | v5_selection.json |

Cross-team merges stay at 0 on every clip. Background people are never promoted.

## 2. What V5 got wrong

### F-V5-1: same-kit teammates are swapped after cuts when only pose and history differ (critical)

**What happened.** On the consumed compilation clip (NAVY pair, LIGHTBLUE pair), V5 made 35
labelled cross-cut confirmations:

| verdict | confirmations | observations |
|---|---|---|
| right | 27 | 5,824 |
| **wrong** | **8** | **2,604** |
| unverifiable | 3 | - |

- The 8 wrong ones come in **four swapped pairs**: two teammates assigned jointly, each to the
  other's identity.
- Result: P1 = VISHWANATHAN 1,536 + NAVEEN 1,000; P2 = NAVEEN 1,794 + VISHWANATHAN 688.
- 11 cross-cut false merge events; same-team false merges 1 -> 4; switches 5 -> 14.

**Mechanism** (component medians of the right vs wrong confirmations):

| component | right | wrong |
|---|---|---|
| appearance (shirt) | 1.00 | 1.00 |
| lower body | 0.97 | 1.00 |
| gallery | 1.00 | 1.00 |
| court context | 1.00 | 1.00 |
| pose | 0.62 | 0.57 |
| history | 0.95 | 0.94 |

- For same-kit teammates, shirt, lower body (navy shorts) and gallery similarity saturate at 1.0
  against BOTH candidates. They carry no information.
- The joint margin is then produced by pose proportions and recency of appearance: the two
  weakest signals.
- Wrong joint margins were 0.16-0.60, above the dev-selected 0.13. One pair reached 0.60 from
  pose alone (0.22 vs 0.87).
- V3 and V4 already found that pose geometry alone decides swaps the wrong way. V5 required an
  appearance-type channel to be MEASURED, not to DISCRIMINATE.

**Why development data did not catch it.** The development clip's same-kit returning chains had
joint margins of 0.08 or less (they stayed ambiguous). No development case had a large
pose-driven margin. One development clip cannot show every failure mode, which is why the
held-out discipline exists.

**The V5.1 change this points to (not applied).** A cross-cut confirmation must keep its margin
when only appearance-type components (shirt, lower body, ReID) are counted. That is the V4
two-channel independence rule applied to the joint assignment. Pose and history may break ties
but never create a margin.

This must be implemented, re-frozen and evaluated on NEW labelled footage. The consumed clip
has now been seen.

### F-V5-2: the colour features cannot separate same-kit teammates

- HSV shirt similarity between teammates (0.67-0.72 raw on the development clip) overlaps with
  the same player across a venue change (0.73).
- Where only colour is available, V5 correctly leaves teammates ambiguous: development, 7 of 10
  returning events end uncertain; new development segment, 10,260 observations CROSS_CUT_AMBIGUOUS.
- A trained person-ReID model is the missing signal. None is approved (PLAYER_IDENTITY_V5_REID.md).

### F-V5-3: confirmed coverage is lower than any-id coverage, by design

- The recovery window keeps every post-cut chain RECOVERY_PENDING until its evidence alone is
  decisive: at least 30 real frames.
- On clips where V4 already linked the players without checking (video5, Tokyo), V5's
  *confirmed* coverage is lower than V4's (0.646 vs 0.807; 0.639 vs 0.726) while its identities
  are the same or better.
- The window was declared before V5 ran and was not shortened to raise the number.

### F-V5-4: a returning player whose shirt changed in appearance founds a new player

- Below 0.80 raw shirt similarity (lighting, venue, a different match in a compilation), the
  cross-team guard makes the true player infeasible.
- A V4-confident chain then founds a NEW player: a false split, never a merge.
- Examples on the development clip: NAVEEN 0.726 and BEARD 0.62-0.70 against their own earlier
  galleries.

### F-V5-5: within-shot errors are inherited

- V5 never re-cuts a chain. A raw track that V4 left impure inside a shot stays impure: on
  development, T10.4 holds two people.
- V5 refuses to FOUND a player from a chain V4 left uncertain (`V4_UNCERTAIN_NOT_FOUNDED`). That
  rule removed a development false merge. V5 may still CONFIRM such a chain into an existing
  player on cross-cut evidence.

### F-V5-6: the player count is still wrong where the footage has more people

- The development clip (6 people: two matches) and video5 (3) stay PLAYER_IDENTITY_ANOMALY.
- That is honest reporting: the compilation really holds more than one match, and V5 has no cap
  on players.

## 3. Defects found and fixed during V5 development (development data only)

| defect | found on | fix |
|---|---|---|
| one assignment per whole scene: every chain of an 83-s scene founded its own player | dev | assignment BATCHES (chains born within 30 frames); later chains matched against every off-screen player |
| a 3-frame tracker hand-over overlap made the true player "on screen elsewhere" | dev | `handover_overlap_frames` 8 |
| "opposite half within 30 s" as a veto made the true player infeasible | dev | evidence 0.0, not a veto |
| confirmation bar 0.55 let a 0.59 single-candidate link through (wrong) | dev | 0.65 = v1's own long-gap bar (inherited) |
| V5 founded a participant from a chain V4 left uncertain (an impure tracklet) | dev | `V4_UNCERTAIN_NOT_FOUNDED` |
| temporal recovery re-checked chains one by one; a teammate won by default (2 wrong) | dev | recovery is the same JOINT assignment per scene |
| the cross-cut metric compared against the global majority id, and judged 3-frame transition scenes | dev / Tokyo | last known id before the cut; scenes with fewer than 15 labelled observations not judged |
| `v4_identity` never written to chain records (a failed shell patch) | test w14 | applied; tests tightened |
| a coach answer said "identity scope LOCAL_TRACK" | V4 phase | (already fixed; V5 adds the uncertain-share wording) |
| `video_analysis_service._movement` crash without frame index | V4 phase | (already fixed) |

## 4. What would move V5 toward production

1. **Human ground truth.** Two reviewers with the `player_identity_annotation` scope, the
   prepared packets, adjudication, `FROZEN_HUMAN_VERIFIED_V2.json`. Without it no accuracy gate
   can pass.
2. **V5.1.** The appearance-type margin rule from F-V5-1. Develop it on the NEW development
   segment once labelled; never on the consumed clips. Then re-freeze.
3. **An approved person-ReID model** (licence- and provenance-checked). The only signal that
   could separate same-kit teammates.
