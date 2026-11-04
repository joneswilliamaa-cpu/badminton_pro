# Four-player stroke classification: data readiness checklist

**Version:** 1 (2026-10-21). **Status: TRAINING_BLOCKED, 0 of 8 gates, 0 supervised examples** [V, `scripts/four_player_training_readiness.py --check`, exit 3, this round].

**This checklist states what must be true before training may begin. Nothing is approved here, and no stage is started.**

Evidence labels as in `FOUR_PLAYER_OWNER_DECISIONS.md`: **[V]** verified, **[H]** historical, **[R]** recommendation, **[D]** decision pending.

---

## 1. Minimum evidence before training (all required; none met)

| # | requirement | evidence that proves it | role | readiness gate | today |
|---|---|---|---|---|---|
| 1 | **rights-cleared doubles videos**, with documented participant consent | rights declaration per sha256; COMPLETE consent declaration per session; `RIGHTS_CLEARED` decision naming `training` (and `evaluation` for DEV / HELDOUT) | session owner (consent); `DATASET_RIGHTS_REVIEW` (decision) | `RIGHTS_CLEARED_DOUBLES_FOOTAGE` | **0 videos** [V] |
| 2 | **approved taxonomy and label-mapping rules** | `config/doubles_stroke_taxonomy.json` with `owner_approval_reference` and per-source `mappings`, passing `taxonomy_problems` | `PROJECT_OWNER` | `OWNER_TAXONOMY` | **absent** [V] |
| 3 | **contact timestamps linked to the correct video frames** | adjudicated contact frame per hit, keyed by (video sha256, frame) on the clip's own timebase (`video_timebase/1`), ±5 frames between passes | annotators + adjudicator | `CONTACT_TIMESTAMPS` | **0** [V] |
| 4 | **hitter identity linked to tracked players A/B/C/D** | an annotator-drawn hitter box per contact, blind to tracker ids (protocol v3), mapped to the match-local slot and to the track at that frame | annotators + adjudicator | `INDIVIDUAL_HITTER_IDENTITIES` | **0**. Protocol v3 is not adopted [H] |
| 5 | **human-reviewed stroke labels and disagreement records** | two passes, agreement measured, adjudication records; or the owner's chosen policy (owner decisions, C.2) | annotators + adjudicator | `STROKE_LABELS`, `ANNOTATIONS_VALID` | **0** [V] |
| 6 | **sufficient examples across all approved classes** | per-class counts per partition meet the approved minimums (§4) | `STROKE_REQUIREMENTS_APPROVE` | (part of the training gate) | minimums `PROPOSED_NOT_APPROVED` [V] |
| 7 | **match- and player-disjoint splits** | partition by group (§3); every group in exactly one partition; held-out includes doubles sessions | `STROKE_REQUIREMENTS_APPROVE` | `MATCH_DISJOINT_SPLIT` | **none** [V] |
| 8 | **duplicate and leakage checks** | sha256 duplicates; recorded near-duplicate check per video; same-broadcast twins; player overlap (§3) | engineer, reviewed by `STROKE_REQUIREMENTS_APPROVE` | (gate check `near_duplicate`, `prior_use`) | not run on any authorised data [V] |
| 9 | **reproducible manifests and dataset fingerprints** | `doubles_stroke_evaluation_manifest/1` (`config/doubles_stroke_evaluation_manifest.json`, absent): content sha256 per video; label-file hashes; the code commit; the config hash; the split assignment; a dataset approval by `STROKE_REQUIREMENTS_APPROVE` | `STROKE_REQUIREMENTS_APPROVE` | (manifest-driven) | **absent** [V] |
| 10 | **acceptance criteria set and frozen** | owner values recorded (`acceptance_criteria.record_owner_values`); held-out freeze recorded before any held-out label | `PROJECT_OWNER`; `STROKE_REQUIREMENTS_APPROVE` | `ACCEPTANCE_CRITERIA` | owner values unset; freeze log absent [V] |
| 11 | **explicit model-training authorisation** | a recorded `training_gate.evaluate` pass naming the manifest hash, code commit, config hash and seed, plus the owner's approval | `PROJECT_OWNER` | (final) | not authorised [V] |

Training readiness becomes `PREREQUISITES_MET_OWNER_APPROVAL_REQUIRED` only when all eight gates pass. **Even then, training needs the owner's explicit approval** [V, `training_readiness.py`].

---

## 2. Why S² and BFMD are not interchangeable (and neither is usable today)

| property | S² doubles | BFMD doubles | consequence |
|---|---|---|---|
| video | **none held**; BWF YouTube [V] | 7 videos held; BWF footage, research-only terms [V/H] | neither can be cleared for training under the refused-basis rules |
| licence | **no licence file** [V] | research only, no redistribution, no licence file [H] | — |
| hitter | letters A–D on every shot, **not linked to any track** [V] | **none** [V] | only S² has hitter labels, and they cannot be joined to project tracks without video |
| stroke labels | all 1,907 shots, 15 raw labels; **granularity differs between match 1 (15) and matches 2–3 (9)** [V] | **one match only** (D05, 926), 10 values, different vocabulary (block, push, net kill, press down; no clear) [V] | the vocabularies differ and need separate, owner-approved mappings; match-level class counts are not comparable |
| timing | `start_frame` = **shot start**, `time` = hh:mm:ss [V] | point events on hit frames [V] | S² frames are not contacts; BFMD's are, but on blocked footage |
| serve field | `server` = shot-type code (1 / 2 / 3), not a player; 9 opening serves coded 3 [V] | serve is a stroke choice | not the same concept |
| players | matches 1–2 share 5 player-name tokens [V] | 4 S² name tokens appear in 2 of 7 BFMD doubles file names [V] | **cross-dataset player overlap**: combining them without player grouping leaks |
| pose / tracks | feet positions per shot only, no pose [V] | no doubles perception run exists [V] | features would have to be produced from cleared video, which neither has |

**Conclusion [V]:** each source lacks something the other has, and both lack rights. Their labels are not exchangeable without separate mappings, and their players overlap. **Neither may be used to train or evaluate a production model.** Whether either may be used for any non-production analysis is an owner decision.

---

## 3. Split policy (proposed for approval)

1. **The unit is the group:** match + the four players' pseudonymous ids. A group lives in exactly one of TRAIN, DEV and HELDOUT.
2. **Player-disjointness across groups:** any two groups that share a player are merged before partitioning (union of shared players). From the audit [V]:
   - S² matches 1 and 2 share 5 name tokens, so they are one group;
   - matches 1–3 and 2–3 share 1 token each, which is ambiguous and needs a human check before deciding;
   - 4 S² tokens appear in 2 BFMD doubles file names, so any analysis that combines S² and BFMD groups by player across datasets.
3. **Assignment** is by a stable hash of the group. The legacy `ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS` is not used, because it reshuffles when sessions are added [H].
4. **Held-out composition:**
   - doubles sessions with players and venues absent from TRAIN and DEV;
   - at least 10 independent sessions (existing proposal [V]);
   - footage marked `CONSUMED_FINAL_TEST` may not enter HELDOUT (the gate's `prior_use` check [V]).
5. **Leakage checks before freezing:**
   - identical sha256 across partitions;
   - the recorded near-duplicate check per video;
   - same-broadcast twins under different encodes (rally-timing alignment test [H]);
   - ShuttleSet / ShuttleSet22 duplicate matches, if ever relevant [H];
   - one player in two partitions under different spellings (normalised names, checked by a person).

## 4. Class minimums (existing proposal; doubles additions are suggestions)

| item | value | status |
|---|---|---|
| per class, per partition | TRAIN 500 / DEV 60 / HELDOUT 150 | the nine-class proposal, `PROPOSED_NOT_APPROVED` [V, `config/stroke_training_requirements.proposed.json`] |
| independent held-out sessions | ≥ 10 | same [V] |
| pass agreement (two blind passes) | raw agreement ≥ 0.80 on DEV | same [V] |
| **[R] doubles addition** | the per-class minimums also hold **per court position** (front, rear), so no position is unseen | suggestion [H, `DOUBLES_STROKE_TRAINING_FEASIBILITY.md` §2] |
| **[R] volume estimate** | 6 classes × 710 ≈ **4,260**; 7 × 710 ≈ **4,970** adjudicated hits (before the position split) | arithmetic on the proposal |
| **[R] rarity warning** | clear is 1.0% and drop 3.9% of S² doubles shots [V]. Natural match play will not reach 710 clears without targeted drill sessions | suggestion |

## 5. Manifests and fingerprints (what a dataset record must contain)

- **Per video:** content sha256 (`sha256_of_file_bytes/1`); rights declaration hash; consent session id; rights decision entry; group; partition.
- **Per label file:** sha256, and the annotation contract version and taxonomy id + version in force when the label was made.
- **Per dataset:** manifest sha256, code commit, config hash, split-assignment rule, leakage-check results, a dataset approval (`STROKE_REQUIREMENTS_APPROVE`).
- **Exports from the annotation app** already carry file hashes, record schema, taxonomy status and a per-record eligibility list [V, `four_player_annotation/export.py`]. A record exported under the draft taxonomy stays ineligible.

## 6. Pretrained weights stay excluded

- **BST** (`Va6lue/BST-Badminton-Stroke-type-Transformer`). Excluded until provenance, integrity and usage rights are **independently verified**:
  - a published checksum;
  - written terms for the weights;
  - an owner rights decision on weights derived from BWF broadcasts.

  Today the weights are Google Drive folders with no checksum and no terms. Upstream code has changed only by one README line since the vendored commit. BST is a two-player, singles model [V, audit §5].
- **RichardPinter/badminton_shot_type:**
  - its BST copy has no weights;
  - its LSTM weights carry no licence: `BLOCKED_PERMISSION` [V/H, round 10].
- **The served BFMD TCN:** its licence is `UNRESOLVED`, and the four-player adapter stays disabled [V].
- The MIT code licence covers code only. It conveys nothing about weights or the footage behind them.

## 7. Model development sequence (proposal; not executed)

| step | what | enters when | exits when (owner-approved criteria) |
|---|---|---|---|
| 1 | **validate contact detection** on first-party doubles | decisions A–C made; a frozen contact test set on cleared footage | the contact criteria in `FOUR_PLAYER_ACCEPTANCE_CRITERIA.md` §1 met (or a recorded doubles-specific change) |
| 2 | **validate hitter attribution** | reference contacts with drawn hitter boxes | attribution criteria §2 met; partner-swap rate reported |
| 3 | **produce a reviewed, authorised event dataset** | steps 1–2 measured (training uses human contacts; the detector's acceptance gates deployment, not labelling) | §1 items 1–10 met; dataset approved; held-out frozen |
| 4 | **benchmark a lightweight pose TCN against an ST-GCN baseline** | step 3, plus training authorisation (§1 item 11) | dev results recorded against majority-class and nearest-wrist baselines; no held-out look |
| 5 | **evaluate an alternative temporal Transformer** (e.g. the BST architecture) | only if its checkpoint (if any), input contract and licence are verified; trained from scratch otherwise | same dev comparison |
| 6 | **evaluate on held-out match and player groups** | the chosen model frozen | single scoring; criteria met for doubles (and singles, if in scope) |
| 7 | **integrate behind disabled flags** | formal acceptance recorded by the owner | flags stay off until the owner enables them; rollback recorded |

**Inputs for steps 4–5:** the attributed hitter's ViTPose COCO-17 sequence (joints + bones), the shuttle trajectory with its mask, and the hitter's court position. These are cached project features. The detectors are not retrained end to end [R, audit §6].
