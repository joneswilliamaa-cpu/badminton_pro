# Phase 5 — dataset readiness

**Status: `BLOCKED_FOR_9_CLASS_TRAINING`**  ·  **TRAINING_READY: NO**

No model was trained. **No train/val/test manifest was written** — the brief allows them only when every class has valid examples, and High Serve, Low Serve do not.

---

## 1–3. Event counts

| tier | events |
|---|---|
| raw (before dedup) | 122574 |
| T0 canonical records | 115672 |
| T1 classified into the nine | 76810 |
| T2 aligned (Phase 4 *technically ready*) | 29589 |
| **T3 feature-ready — VALID** | **8214** |
| rejected (T0 − T3) | 107458 |

### A correction to Phase 4

Phase 4 reported 29589 events *technically ready*, and this brief took that as the trainable pool. It is not, for two reasons the Phase 4 check did not test:

1. **No feature evidence.** `src/stroke/feature_builder.py` builds each window from per-frame pose, shuttle and a court frame. Those exist only as BFMD's own annotations. The ShuttleSet and BadmintonDB videos have aligned windows and nothing to compute features from until the perception stack runs on them.
2. **Contact instant unverified to the frame.** `src/stroke/labels.py` declares ShuttleSet22 `BLOCKED_NO_CONTACT_FRAME`: *"frame_num is the stroke's frame, which the source does not label as a contact instant."* Phase 4's alignment test separates offset 0 from ±30 frames — placement to about a second, not to the frame. Three strokes checked by eye showed contact within ±1 frame; that is not enough to overturn a declared project position for ~25,000 events.

Phase 4 described T2 accurately as *aligned windows*; calling it *technically ready* for training overstated it.

### Why records are rejected (a record can carry several reasons)

| reason | records |
|---|---|
| `MISSING_FEATURE_EVIDENCE` | 68019 |
| `CONTACT_INSTANT_UNVERIFIED` | 68019 |
| `ALIGNMENT_NOT_PASS` | 47177 |
| `INVALID_31_FRAME_WINDOW` | 37670 |
| `MISSING_VIDEO_SHA256` | 37621 |
| `NO_PRODUCTION_CLASS` | 33511 |
| `NOT_A_STROKE_EVENT` | 5351 |
| `DUPLICATE_EVENT` | 4 |

## 4. Class distribution (T3 feature-ready)

| class | events | % |
|---|---|---|
| Smash | 1267 | 15.4% |
| Drop | 866 | 10.5% |
| Clear | 584 | 7.1% |
| Drive | 786 | 9.6% |
| Lift | 1965 | 23.9% |
| Net Shot | 2688 | 32.7% |
| High Serve | 0 | 0.0% |
| Flick Serve | 58 | 0.7% |
| Low Serve | 0 | 0.0% |

Full per-class detail, including the T2 tier, in `PHASE_5_CLASS_DISTRIBUTION.md`.

Also in the cached pool but **not** training candidates: block 704, net_kill 81, press 147, push 472, serve 549. They keep their source label and no class.

## 5. Source contribution

| class | BFMD | ShuttleSet | ShuttleSet22 | BadmintonDB | TemPose | S² | hit-detection |
|---|---|---|---|---|---|---|---|
| Smash | 1267 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drop | 866 | 0 | 0 | 0 | 0 | 0 | 0 |
| Clear | 584 | 0 | 0 | 0 | 0 | 0 | 0 |
| Drive | 786 | 0 | 0 | 0 | 0 | 0 | 0 |
| Lift | 1965 | 0 | 0 | 0 | 0 | 0 | 0 |
| Net Shot | 2688 | 0 | 0 | 0 | 0 | 0 | 0 |
| High Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| Flick Serve | 58 | 0 | 0 | 0 | 0 | 0 | 0 |
| Low Serve | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

Feature-ready examples come **only from BFMD**. TemPose released no data; hit-detection shipped no source video; ShuttleSet22 and S² have no video; ShuttleSet and BadmintonDB have video but no per-frame evidence. Nothing is attributed to a source that did not produce it.

## 6–8. Video, match and player distribution

| partition | events | videos | matches | players |
|---|---|---|---|---|
| train | 5454 | 8 | 8 | 8 |
| val | 1438 | 2 | 2 | 3 |
| test | 438 | 1 | 1 | 2 |
| unseen_video_test | 884 | 1 | 1 | 2 |

Each BFMD video is one match, so videos = matches. **The test partition is ONE match**, and so is `unseen_video_test`. Every per-class test metric would rest on one match's players, lighting and camera.

## 9. Duplicate audit

Identity `video_sha256 + contact_frame + normalized_player_id` (+ event type): **26** keys recur, covering 54 records (ShuttleSet 54). **Every one is a `SOURCE_FRAME_DEFECT` group: yes** — the ShuttleSet rallies where several distinct strokes carry one frame number, which Phase 4 deliberately kept apart rather than merging. **Any of them technically ready: no.** The feature-ready pool contains no duplicate. Records without a verified player keep `IDENTITY_UNVERIFIED`; none was given an invented identity.

## 10. 31-frame audit

Every feature-ready tensor has shape (31, 104) — 31 frames × 104 features. No padding, synthetic frame or interpolation: the cache records *"no window, sample or label was synthesised"*, and its 1134 rejected windows are each counted under a named reason (HITTER_NOT_ASSOCIATED_NO_CANDIDATE_ON_SIDE 569, HITTER_NOT_ASSOCIATED_NO_POSE 430, HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE 135).

## 11. Missing-evidence audit

| class | complete windows | with missing evidence |
|---|---|---|
| Smash | 1252 | 15 |
| Drop | 862 | 4 |
| Clear | 581 | 3 |
| Drive | 765 | 21 |
| Lift | 1915 | 50 |
| Net Shot | 2524 | 164 |
| High Serve | 0 | 0 |
| Flick Serve | 0 | 58 |
| Low Serve | 0 | 0 |

| class | shuttle present before contact | after contact |
|---|---|---|
| Smash | 100% | 100% |
| Drop | 100% | 100% |
| Clear | 100% | 100% |
| Drive | 99% | 100% |
| Lift | 99% | 100% |
| Net Shot | 98% | 100% |
| Flick Serve | 5% | 98% |

**Serve windows are incomplete by construction, not by defect.** Before a serve the shuttle is in the server's hand, not in flight, so no serve can have the shuttle on all 31 frames — Flick Serve's 0 complete windows is physics. Rally strokes have the shuttle throughout. A model must therefore learn serves from a window whose first half has no shuttle channel, which the presence flag tells it explicitly.

**0 NaN values across the pool, by construction.** `feature_builder._safe` writes an absent measurement as `0.0` and sets that channel's presence flag (`player.present`, `shuttle.present`, `opponent.present`) to 0, so absence is carried by the flag, never by a plausible-looking value the model could mistake for a measurement. That is what *masked, not imputed* means for these tensors. (The NaN path in `src/stroke_temporal/modalities.py` is the separate modality-ablation mask.)

## 12–13. Split and leakage

The split is **inherited** from `badminton_dataset/unified/splits`, which `src/stroke/temporal_dataset.py` treats as authoritative. **Phase 4's split was found to contradict it on 5 of 12 BFMD videos, and put the designated `unseen_video_test` video into TRAIN.** That was fixed in this phase: the builder now inherits every existing assignment and only assigns videos the split has never seen. A test pins zero conflicts.

| check | result |
|---|---|
| video in more than one partition | **none** |
| player overlap | train&val 2; train&test 1; train&unseen_video_test 2; val&test 2; val&unseen_video_test 1 |

**Player independence is not achieved.** Shi Yu Qi appears in 7 of the 12 BFMD matches. Any metric measures generalisation to new *matches*, not new *players*.

## 14. High Serve

**0 in every tier. `HIGH_SERVE_DATA_REQUIRED`.** Target and routes in `HIGH_SERVE_DATA_REQUIREMENT.md`.

## 15. Flick Serve

**58 feature-ready**, all BFMD, from 11 video(s); by partition {'train': 53, 'val': 1, 'test': 1, 'unseen_video_test': 3}. The raw count is reported before any balancing and none was applied. BadmintonDB's 45 Flick Serves are not feature-ready (no per-frame evidence; alignment REVIEW).

## Feature and model compatibility

| check | result |
|---|---|
| features per frame (`feature_builder.FEATURE_NAMES`) | 104 |
| window length | 31 |
| consumer | `src/stroke_temporal/classifier.py TemporalStrokeClassifier` |
| network | `src/stroke/model.py build_model (unchanged)` |
| real BFMD batch in | [16, 31, 104] |
| logits out | [16, 9] |
| classes | smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve |
| **compatible** | **YES** |

Random weights: this is a shape check, not a model. The brief's `src/stroke/dataset.py` and `src/stroke/classifier.py` do not exist; the 9-class consumers are `src/stroke_temporal/dataset.py` and `classifier.py`, over the unchanged `src/stroke/model.py`. Nothing in `src/stroke/` was modified.

## 16. Training readiness

**NO**, for four independent reasons — any one is sufficient:

1. **High Serve = 0** in every tier.
2. **Low Serve = 0 feature-ready.** All 1,120 aligned Low Serves are ShuttleSet, with no per-frame evidence.
3. **Evaluation is one match deep.** test = 1 video, unseen_video_test = 1 video.
4. **Rights.** Every feature-ready example is BFMD: non-commercial research only, footage owned by BWF TV. A model trained on it can be a research model, not a production one.

The fastest route to (1) and (2) together is subtyping BFMD's generic serves, which are already feature-ready. It does not touch (4). Only first-party footage with consent does.
