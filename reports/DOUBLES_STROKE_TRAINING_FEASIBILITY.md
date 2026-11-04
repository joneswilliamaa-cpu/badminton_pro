# Four-player stroke classification: training feasibility

**Date:** 2026-10-12.

**Status:**

- **Training is NOT authorised and was NOT performed.**
- This is the plan the brief requires once no compatible pretrained model exists (`DOUBLES_STROKE_CLASSIFICATION.md` §2 and §15).
- Every step that needs a person or a decision is the owner's.

## 1. Why training would be needed

**No candidate audited** has all three of:

- a verifiable checkpoint with written terms;
- four-player input;
- stroke-type output.

| candidate | blocker |
|---|---|
| BST | two-player; no checkpoint checksum or terms; broadcast-trained |
| TemPose | two players hard-wired; no weights |
| BSDPose | single-person; no weights |
| Badminton-hit-detection | hit side only; no licence |
| badminton_double_analysis (Baek & Yun) | per-player *shot / not-shot* only (no stroke type); no licence; broadcast-trained |
| JVC (Hugging Face) | 9-way strokes, but no licence; trained on FineBadminton-20K (BWF broadcast, `LICENSE_BLOCKED` here); MediaPipe-33 pose; doubles not addressed |
| badminton_shot_type | 6 classes; the BST weight is absent from the repository; Keras LSTM; no root licence |

**A model trained here has two advantages over any of them:**

- **It could predict the project's own taxonomy.** That is `production_9_class_v1` (`config/stroke_taxonomy.production.json`): smash, drop, clear, drive, lift, net_shot, high_serve, low_serve, flick_serve. **No mapping would be needed**, and mapping is forbidden.
- **It would train on the project's own inputs:** ViTPose COCO-17, the RF-DETR shuttle and the shot court. That removes the domain shift every external candidate carries.

## 2. Required authorised, labelled data

| requirement | detail | exists today |
|---|---|---|
| footage | first-party singles **and** four-player doubles, with a rights declaration, participant consent and a `RIGHTS_CLEARED` decision per video (`footage_rights_review/2`) | **0 videos** |
| people | two blind annotators and a separate adjudicator, registered and granted (`stroke_permission_ledger`) | **0** |
| hit events | contact frames, protocol v2 (two blind passes, ±5 frames, adjudicated) | protocol exists; no labels |
| hitter identity | `contact_hitter_label/1`: the annotator **draws** the hitter's box, blind to tracker ids (protocol v3) | **schema exists; protocol v3 not adopted** |
| stroke type | the nine-class annotation contract `nine_class_annotation_contract/1`, two passes, adjudicated (`two_pass_labels.jsonl`) | **contract PROPOSED; 0 labels** |
| minimums | the proposed policy: 500 train / 60 dev / 150 held-out per class, ≥ 10 sessions. **For doubles they should also hold per court position (front and rear), so no position is unseen** | **PROPOSED, not approved** |

**Broadcast footage (BWF, BFMD, ShuttleSet, FineBadminton) stays excluded.** It is `LICENSE_BLOCKED` or undeclared.

## 3. Annotation format

**One adjudicated record per hit,** stored through the existing two-pass store and listed in the evaluation manifest `doubles_stroke_evaluation_manifest/1` (`src/stroke_doubles/evaluation_manifest.py`). The template is in `config/`.

| field | content |
|---|---|
| `frame`, `timestamp_s` | the adjudicated contact |
| `hitter` | `PERSON_BOX` / `UNSURE` / `NOT_VISIBLE`, the drawn box, and a pseudonymous `player_slot` P1–P4 |
| `stroke`, `stroke_status` | a nine-class label, or `UNSURE` / `NOT_A_STROKE` |
| `conditions` | occlusion, crossing, missing_pose, shuttle_gap, front_court, rear_court, track_id_change, invalid_geometry, overlapping_events |

**Per session:** permissions references, provenance, format, partition and group, three distinct annotators, label-file hashes, exclusions.

## 4. Architecture options

| option | input | output | for | against |
|---|---|---|---|---|
| **A. Hitter-centric sequence classifier** (recommended first) | the attributed hitter's own ViTPose sequence (joints + bones), the observed-shuttle trajectory with its mask, the hitter's court position; ~1 s around the contact | nine-class stroke | singles and doubles share one model; small (BST-scale, ~1–2 M parameters); reuses `prepare_player_sequence`; trains on ground-truth hitter boxes | depends on attribution at inference, so errors compound. Evaluate end to end, and conditionally on the right hitter |
| **B. Four-slot set model** | all four players' sequences + shuttle, slots ordered by court half then position | (hitter slot, stroke) jointly | could learn attribution and stroke together | needs much more data; slot ordering in doubles is unstable (no reliable left / right) |
| **C. The existing temporal classifier, retrained** | the `src/stroke_temporal` / `src/stroke` TCN on hitter-centric windows | nine-class | **already behind the project's training gate, held-out freeze and acceptance criteria** | its earlier feature set had empty racket columns; check the features |

**Recommendation:** option **A, built through option C's governed path.**

## 5. Training, validation and test splits

**Splits:**

- Partition by **match group**; a group never appears in two partitions (`GROUP_IN_SEVERAL_PARTITIONS` is refused).
- The HELDOUT set must include both singles **and four-player doubles** sessions (`HELDOUT_HAS_NO_DOUBLES_SESSION` is refused).

**Order of operations:**

1. **Freeze** the acceptance criteria and minimums **before** any held-out label exists (`heldout_freeze.py`).
2. Score the held-out set **once**, under a recorded owner authorisation.

**Avoid the legacy split method** `ORDERED_MODULO_5_OVER_SORTED_PARTITION_KEYS`. It reshuffles sessions whenever one is added (`STROKE_DATA_AND_TRAINING_READINESS.md` §C.2). Assign partitions by a stable hash of the group.

## 6. Compute and dependencies

| item | estimate |
|---|---|
| model | BST-scale: 1.8–1.9 M parameters, 7 MB fp32 (measured for BST in `BST_STROKE_CLASSIFIER_INTEGRATION.md` §8) |
| training hardware | the RTX 3060 (12 GB) is sufficient for this size |
| dependencies | **none new.** Torch, numpy, ViTPose and RF-DETR are already present; nothing is installed into `.venv313` |
| inference | about 3–6 ms per event on CPU at batch 1, and 0.2–0.5 ms per event on GPU at batch 16 (BST measurement); plus about 3–9 ms per event for the doubles evidence and attribution layer (`DOUBLES_STROKE_CLASSIFICATION.md` §11) |

## 7. Baselines and metrics

**Baselines, on the same held-out events:**

- the majority class per format;
- **nearest wrist** for attribution (`doubles_stroke_offline_evaluation.nearest_wrist_baseline`);
- the frozen production contact detector for hit timing.

**Metrics:** `src/stroke_doubles/metrics.py`, separately for singles and doubles:

- hit precision / recall / missed / duplicate rates;
- timing error;
- hitter accuracy over four players (two forms) with coverage;
- stroke accuracy given the right hitter;
- the end-to-end rate;
- per-class P / R / F1, macro-F1 and confusion;
- abstention;
- strata by condition, track, side and class.

**Thresholds:** set by the owner **before** results:

- `stroke_acceptance_criteria/2` still needs `per_class_recall.floor` and `abstention_rate.ceiling`;
- an attribution threshold does not exist yet.

## 8. Checkpoint provenance and release criteria

**A checkpoint is releasable only with:**

- a recorded training-gate pass (`training_gate.evaluate`) naming:
  - the dataset manifest hash;
  - the code commit;
  - the config hash;
  - the seed;
- a weights-only `state_dict` with its sha256 and size;
- a model card stating data, taxonomy, label order and known limits;
- a single held-out evaluation meeting the frozen criteria for **both** formats;
- the owner's recorded approval.

It is then registered the way the BST adapter expects: path, sha256, size, source, licence evidence and approval reference, all verified before load.

## 9. What blocks training today

| blocker | who clears it |
|---|---|
| 0 rights-cleared, consented videos | owner and footage provider |
| 0 registered annotators, adjudicators, approvers or rights reviewers | owner |
| protocol v3 (hitter boxes) not adopted | owner |
| annotation contract and data minimums PROPOSED | owner (approval records) |
| acceptance values missing | owner (`set-acceptance-values`) |
| legacy dataset freeze stale | owner decision (`STROKE_PRODUCTION_READINESS_IMPLEMENTATION.md` §13) |
| training not authorised | owner, through the existing process |

**No model was trained, fine-tuned or calibrated for this report.**
