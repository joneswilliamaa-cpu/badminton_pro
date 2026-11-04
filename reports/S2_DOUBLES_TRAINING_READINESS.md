# S² Doubles Dataset: training readiness (and BST fine-tuning)

**Date:** 2026-10-12.

**Verdict: `NOT_READY`. Training is BLOCKED.**

- **No training was started,** and none should be:
  - the data is not eligible for that use (§1);
  - even if it were, it could not feed BST (§2–§4).
- **What S² does support today:** local inspection, and using its schema as a design reference.

**Companion:** `S2_DOUBLES_DATASET_AUDIT.md`.

## 1. Eligibility (the first gate)

| check | S² | result |
|---|---|---|
| licence for the annotations | none declared at `c9168210` | **BLOCKED** |
| rights to the source video | BWF broadcasts on YouTube; `LICENSE_BLOCKED` category in this project; no rights-review decision | **BLOCKED** (`RIGHTS_REVIEW_REQUIRED`) |
| participant consent | none (professional broadcast) | **BLOCKED** |
| use allowed by the adapter | `inspect`, `local_prepare` only (`s2_dataset.require_use`) | training refused |

**Unblocking would need, in this order:**

1. a licence from the dataset authors;
2. a rights basis for each BWF video, recorded as a `RIGHTS_CLEARED` decision in `config/footage_rights_review_ledger.jsonl` permitting `training`;
3. the owner's training authorisation.

**None of these exists, and this work creates none.**

## 2. What BST needs, and what S² provides

**BST's input** (`src/stroke_bst/preprocessing.py`, an exact port of upstream):

- **per-frame** COCO-17 joints of **two** players (+ bones), from MMPose upstream / ViTPose here;
- **per-frame** court position of each player (ankle mean through the homography);
- **per-frame** shuttle position (TrackNet; `(0, 0)` when undetected);
- a clip cut around each hit (`between_2_hits_with_max_limits`, seq_len 100);
- the label `Top_/Bottom_<type>`.

| BST input | S² | gap |
|---|---|---|
| per-frame poses | **none.** Poses must be extracted from the video | **no video**, and its rights block fetching it |
| per-frame player positions | feet of all four players **at each shot start only** (not per frame) | per-frame positions need tracking on the video |
| per-frame shuttle | TrackNet `(x, y)` per detected frame, offsets from the rally start (median ~56 % of rally frames detected; missing frames absent, i.e. BST's `(0, 0)`) | usable as is; the frame alignment is verified (§3) |
| hit frames for clip windows | `start_frame` per shot ("shot start"; consistent with `time` to < 1 s) | usable as the hit anchor; **not verified as the contact frame** |
| hitter side (Top / Bottom) | derived per shot from the rally's up-court team; consistent with the labelled feet on **1,907 / 1,907** shots | usable |
| court geometry | homography to a 312 × 684 px doubles-court image, convertible to metres (adapter `to_court_m`) | usable, for the court image's frame |
| **two players per frame** | **four** (doubles) | **architectural**: BST's frame rule zeroes any frame without exactly two in-court players, and BST_CG_AP fuses two player streams (`p1` / `p2`) |
| a pretrained BST checkpoint to fine-tune | — | **none verified** (`BST_STROKE_CLASSIFIER_INTEGRATION.md` §3). Without one, "fine-tuning" would be training from scratch |

## 3. Label compatibility with BST

**Exact presence of each S² label in BST's label spaces** (`s2_dataset.bst_label_compatibility`). BST's 17 → 12 merge rule is **not published in its code**, so no merge is applied.

| S² label | shots | in BST ShuttleSet-35 (17 types) | in BST merged-25 (12 types) |
|---|---|---|---|
| 網前小球 (net shot, S² term) | 390 | **no** | **no** |
| 平球 | 363 | yes | yes |
| 挑球 | 261 | yes | yes |
| 殺球 | 244 | yes | yes |
| 推撲球 (push + rush merged in S²) | 223 | **no** (BST has 推球 and 撲球 separately) | **no** |
| 發短球 | 173 | yes | yes |
| 切球 | 74 | yes | yes |
| 防守回抽 | 38 | yes | no |
| 發長球 | 34 | yes | yes |
| 放小球 | 27 | yes | yes |
| 擋小球 | 22 | yes | yes |
| 小平球 | 19 | **no** | **no** |
| 長球 | 19 | yes | yes |
| 防守回挑 | 12 | yes | no |
| 後場抽平球 | 8 | yes | no |

**Coverage:**

- **632 of 1,907 shots (33 %)** carry a label with no verbatim counterpart in BST's 17 types.
- **690 (36 %)** have none among the 12 merged types.

**S² uses both 網前小球 (390) and 放小球 (27),** so they are distinct categories there, and neither can be assumed equal to a BST class. Any mapping would be a new label policy, which is the owner's decision.

**Nothing is mapped into the production nine-class taxonomy.** Its contract forbids mapping outside labels in, and S² has no high / low / flick serve split (only 發短球 / 發長球).

## 4. Required preprocessing, if S² ever became eligible

1. **Video:** obtain each match's exact source video under recorded rights. Confirm 30 fps and the frame offset against RallySeg (the README's stated fps), using the `time` ↔ `start_frame` agreement as a check.
2. **Perception:** run the project pipeline: RF-DETR → ByteTrack → ViTPose → court → shuttle.
3. **Identity:** `map_slots_to_tracks` (verified mapping only; conflicts excluded). Report the mapping rate per rally.
4. **Clips:** cut BST windows around `start_frame`. Validate that the anchor frame is a contact (S²'s "shot start" is unverified).
5. **Labels:** an approved label policy for the 632–690 shots without a counterpart; otherwise exclude them, and report it.
6. **Model:** a **four-player** or **hitter-centric** variant. BST's two-player design does not accept doubles frames, so this is new training, not fine-tuning.

## 5. Splits and size

**Leakage-safe split:** by match and shared player (`split_by_match`). M1 and M2 share players, so the only valid split is **TRAIN {M1, M2} (1,349 shots) / HELDOUT {M3} (558)**. **No player-disjoint DEV set exists.**

**Size:**

- 3 matches, 1,907 shots, 15 classes;
- 4 classes under 20 shots (小平球 19, 長球 19, 防守回挑 12, 後場抽平球 8);
- far below the project's proposed minimums (500 / 60 / 150 per class, ≥ 10 sessions).

**S² alone could not train or validate a classifier** even with every right in place.

## 6. What S² is good for now

- **A label-design reference** for the project's own doubles annotation:
  - per-shot hitter among four (A–D);
  - the team on each court half per rally;
  - all four players' feet at each shot;
  - rally-end rows;
  - stroke type;
  - S²'s schema shows these can be labelled consistently (0 timestamp or side inconsistencies in 1,907 shots).
- **A test bed for the adapter, validation and identity-mapping code,** without footage.

## 7. Blockers

| # | blocker | owner of the decision |
|---|---|---|
| 1 | no licence for the annotations | dataset authors / owner |
| 2 | BWF broadcast video: rights review required; no decision | owner (rights) |
| 3 | no video in the repository; poses and per-frame positions cannot be computed | follows from 2 |
| 4 | BST is two-player, and no verified BST checkpoint exists | architecture / owner |
| 5 | 33–36 % of shots have no counterpart in BST's labels; no mapping policy exists | owner (label policy) |
| 6 | 3 matches, 1,907 shots, two player groups: too small; no player-disjoint DEV | data |

## 8. Commands and results

```
.venv313/Scripts/python.exe -X utf8 scripts/s2_doubles_inspect.py --write
.venv313/Scripts/python.exe -X utf8 tests/test_s2_doubles_dataset.py
```

**Outcomes:**

- inspection exit 0 (pinned source verified; totals 3 matches / 207 rallies / 1,907 shots; 0 timestamp problems);
- `tests/test_s2_doubles_dataset.py` 12 / 12.

**The combined comparison with BFMD and FineBadminton-20K:** `DOUBLES_DATASET_COMPARISON.md`.
