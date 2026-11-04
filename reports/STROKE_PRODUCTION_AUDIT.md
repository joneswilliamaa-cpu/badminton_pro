# STROKE RECOGNITION — PRODUCTION AUDIT

**Audit date:** 2026-10-08 · **READ-ONLY** · no taxonomy, mapping, checkpoint or threshold changed.

---

## 1. The finding in one paragraph

The production stroke taxonomy is **declared** as exactly the nine required classes and its
own status field says **`DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT`**. No 9-class model
has ever been trained; `reports/stroke_test_metrics.json` is `NOT_ESTABLISHED` with every
per-class metric `null`. Meanwhile the dashboard **does** show users a column called
"Strokes" with named stroke labels and a "Mean conf." figure. Those come from
`outputs/stroke_models/BFMD_offline_tcn.pt` — a **12-class** checkpoint that
`production_model_manifest.json` marks **`production_status: REJECTED`** with
`rejection_reason: "checkpoint taxonomy incompatible with production 9-class taxonomy"`, and
whose own training report records **`test_partition_read: false`** — the test split has never
been evaluated against. Its only accuracy figure is a **validation** macro-F1 of **0.600**
on 2 videos. It can emit five labels the production contract forbids by name, cannot emit
two that the contract requires, and it is trained on a corpus the repository classifies
**`LICENSE_BLOCKED`** for commercial use. The manifest states the situation plainly:
*"This 12-class checkpoint is REJECTED for the 9-class contract and is still what the
dashboard serves."*

**Stroke recognition is NOT production-ready. Classification: F / D.**

---

## 2. The production taxonomy — declared correctly

`config/stroke_taxonomy.production.json`, `taxonomy_version: "stroke-9-class-v1"`,
`class_count: 9`:

| id | name | display |
|---|---|---|
| 0 | `smash` | Smash |
| 1 | `drop` | Drop |
| 2 | `clear` | Clear |
| 3 | `drive` | Drive |
| 4 | `lift` | Lift |
| 5 | `net_shot` | Net Shot |
| 6 | `high_serve` | High Serve |
| 7 | `flick_serve` | Flick Serve |
| 8 | `low_serve` | Low Serve |

**This matches the audit's required taxonomy exactly — 9 of 9, no extras, no omissions.**

The file also carries three protections that are correct and load-bearing:

```
"off_taxonomy_labels_that_must_never_be_mapped_in":
    ["block", "net_kill", "press", "push", "serve"]

"mapping_prohibition": "No label outside the nine names above may be renamed, merged or
    mapped into a production class. `serve` in particular may not become high_serve or
    low_serve: the distinction is not recorded in the corpus that carries it."

"derivation_prohibition": "high_serve and low_serve may not be derived from shuttle height,
    velocity, trajectory, court position, frame timing, confidence or any heuristic. Only an
    independently validated classifier trained on independent ground-truth labels may
    produce them."
```

And its own status:

```
"id_assignment.source": "DECLARED_BY_THIS_CONFIG"
"id_assignment.note":   "These ids are the production contract. They were NOT read from any
                         dataset: no available corpus carries all nine of these labels"
"status": "DECLARED_NOT_YET_SATISFIED_BY_ANY_CHECKPOINT"
```

---

## 3. Are unsupported actions silently mapped in? **NO — verified**

`config/stroke_taxonomy_mapping.json` is explicit, per source label, with a state machine
(`DIRECT` / `CANDIDATE` / `APPROVED` / `REJECTED` / `AMBIGUOUS`) and the rule *"Only DIRECT
and APPROVED mappings may produce training examples. CANDIDATE, AMBIGUOUS and REJECTED may
not, under any circumstance."*

| Source label | Count | Mapping status | Target |
|---|---|---|---|
| `smash`, `drop`, `clear`, `drive`, `lift`, `net_shot` | 1354 / 905 / 606 / 868 / 2098 / 2875 | **DIRECT** | identical names |
| `flick_serve` | 85 | **DIRECT** (training entry separately gated `REVIEW_REQUIRED`) | Flick Serve |
| **`serve`** | **833** | **AMBIGUOUS** | *"High Serve \| Low Serve \| Flick Serve"* — *"the corpus records that a serve happened, not how high it was flighted. Not resolvable from the annotation."* |
| **`block`** | **919** | **REJECTED** | `null` — *"919 training instances of its own, so it is a real class rather than a mislabel"* |
| **`net_kill`** | 93 | **REJECTED** | `null` |
| **`press`** | 155 | **REJECTED** | `null` |
| **`push`** | 510 | **REJECTED** | `null` |
| ShuttleSet22 Chinese labels (8 entries) | 794–9262 each | **CANDIDATE**, additionally `blocked_additionally_by: "no video or frames in this corpus"` | — |

Explicit prohibition list:

```
"prohibited_automatic_conversions": [
    "serve -> High Serve", "serve -> Low Serve",
    "發短球 (short serve) -> Low Serve", "發長球 (long serve) -> High Serve" ]
```

**Finding: there is no silent mapping anywhere in the governance layer.** Block, Push, Net
Kill, Press and generic Serve are each named and refused. Forehand/Backhand are not stroke
classes in this taxonomy at all (they live in `config/stroke_attribute_schema.json` as
attributes). Lob is absent entirely. ShuttleSet22's Chinese vocabulary is deliberately not
translated — `scripts/audit_stroke_dataset.py:17-19`: *"It does not translate, merge or map
any label … 發長球 is not silently recorded as high_serve."*

This is exemplary and should be preserved.

---

## 4. Is there a trained 9-class classifier? **NO**

`production_model_manifest.json` (generated 2026-09-22):

```
model_version:          null
checkpoint_path:        null
checkpoint_sha256:      null
test_metrics:           { status: "NOT_ESTABLISHED" }
unseen_match_metrics:   { status: "NOT_ESTABLISHED" }
production_status:      "BLOCKED"
production_status_reason: "serve_subtypes_not_present_in_ground_truth"
license_status:         "UNRESOLVED"
redistribution_status:  "NOT_PERMITTED_PENDING_DETERMINATION"
production_gate.status: "FAIL"
production_gate.hard_stop: "section 4 - serve subtypes"
```

Serve-subtype availability, the hard stop:

| Class | Instances | Trainable | Sources |
|---|---|---|---|
| `high_serve` | **0** | **false** | — |
| `flick_serve` | 170 | true | BFMD |
| `low_serve` | **0** | **false** | — |

`reports/stroke_test_metrics.json`:

```
status: "NOT_ESTABLISHED"
reason: "no_candidate_model_trained"
detail: "No 9-class model was trained. The release gate stopped at its hard requirement
         (serve subtypes): high_serve and low_serve have 0 instances in every corpus in
         this repository. Inventing these numbers, or reporting the 7 trainable classes as
         if they were the 9, would be the specific dishonesty this gate exists to prevent."
macro_f1: null   weighted_f1: null   confusion_matrix: null   total_samples: null
per_class: all nine -> { precision: null, recall: null, f1: null, support: null,
                         status: "NOT_ESTABLISHED" }
test_set_touched: false
note: "The test split EXISTS and is disjoint by match (see stroke_split_integrity.json) but
       has never been evaluated against, because there is no model to evaluate."
```

`models/stroke_classifier/` on disk contains **`README.md` and nothing else** at the top
level; the only `.pt` files are 18 files under `models/stroke_classifier/experimental/`.

---

## 5. What the dashboard actually serves

### The load path

```
streamlit_app/services/contact_stroke_service.py
  :65   STROKE_CHECKPOINT  = outputs/stroke_models/BFMD_offline_tcn.pt
  :64   CONTACT_CHECKPOINT = outputs/contact_models/contact_offline_h15_tcn_E_full.pt
  :204  if not os.path.exists(STROKE_CHECKPOINT): -> stroke_error
  :212  self.stroke = _stroke_inference.StrokeClassifier.load(
             STROKE_CHECKPOINT, expect_mode="offline", expect_dataset="BFMD",
             confidence_threshold=DEFAULT_STROKE_THRESHOLD)
```

Verified on disk: **EXISTS, 1.19 MB, SHA256
`cb4b12b225660c1cff0b21132426340717aaa1fbb189284d1db025317d5317d9`** — matches the manifest
exactly.

The manifest's own entry for it:

```
currently_served_checkpoint:
  path:               "outputs\\stroke_models\\BFMD_offline_tcn.pt"
  sha256:             "cb4b12b2...5317d9"
  class_count:        12
  classes:            [block, clear, drive, drop, flick_serve, lift,
                       net_kill, net_shot, press, push, serve, smash]
  production_status:  "REJECTED"
  rejection_reason:   "checkpoint taxonomy incompatible with production 9-class taxonomy"
  note:               "This 12-class checkpoint is REJECTED for the 9-class contract and is
                       still what the dashboard serves, because no validated replacement
                       exists. The dashboard reports CHECKPOINT_TAXONOMY_MISMATCH to the
                       reader rather than presenting it as compliant."

runtime_loads_from_manifest: false
runtime_note: "The runtime still loads a hard-coded path
               (contact_stroke_service.STROKE_CHECKPOINT)."
```

### The taxonomy mismatch, in both directions

`streamlit_app/services/stroke_display_taxonomy.py` computes it and names the verdict
`CHECKPOINT_TAXONOMY_MISMATCH` (`:243`):

| Direction | Count | Labels |
|---|---|---|
| Required but **unreachable** | **2 of 9** | **High Serve, Low Serve** |
| Emittable but **forbidden** | **5** | **Block, Net Kill, Press, Push, Serve (undifferentiated)** |

The module is explicit that renaming is not the fix:

> `block` is not a mislabelled `drive`, it is a class with its own training support that the
> approved list does not contain. Mapping it onto an approved name would **put a label on
> screen that the model never predicted**.

And `reports/PRODUCTION_BLOCKERS.md` BLOCKER 1 records the severity: `block` is **class index
0 with 919 training instances — more support than `clear` (606) — and is the most frequent
label on real footage.**

### The served model's real measured numbers

From `outputs/stroke_models/BFMD_offline_training_report.json` (the authoritative artefact):

| Fact | Value |
|---|---|
| source dataset | **BFMD** |
| classification mode | `source_specific`, reason **`MODE_A_ZERO_APPROVED_MAPPINGS`** (`approved_mappings: 0`) |
| `unified_taxonomy_used` | **false** |
| classes | **12** |
| total strokes | 11,301 |
| class imbalance ratio | **33.824** (net_shot 2875 vs flick_serve 85) |
| window | **31 frames** (pre 15 / post 15), **104 features/frame**, 3224 total dims |
| `uses_future_frames` | **true** · `causal_safe` | **false** |
| split unit | **video** — train 8 videos / val 2 / test 1 / unseen 1 = **12 videos total** |
| video leakage | `clean: true`, `overlaps: []` |
| selected architecture | **TCN** (303,117 params) |
| **validation macro F1** | **0.600166** |
| **validation accuracy** | **0.678612** |
| **`test_partition_read`** | **`false`** |
| racket features | **absent** — *"BFMD publishes no racket annotation family"*; **proxy: left/right wrist position and speed** |
| imbalance handling | class-weighted focal loss (γ=1.0) on TRAIN only; no oversampling, no synthetic samples |
| environment | Python 3.13.14, torch 2.13.0+cu126, Windows-11, RTX 3060 |

Architecture ranking (all on **validation**):

| arch | val macro F1 | val accuracy | params |
|---|---|---|---|
| **tcn (selected)** | **0.600166** | 0.678612 | 303,117 |
| gru | 0.588692 | 0.675768 | 511,629 |
| mlp | 0.535298 | **0.683732** | 860,044 |

Per-class **validation** F1 is weak on precisely the classes a coach cares about (GRU shown;
MLP similar, TCN per-class not surfaced in the ranking block):

| class | GRU val F1 | MLP val F1 | val support |
|---|---|---|---|
| `clear` | 0.432 | 0.479 | 79 |
| `drive` | 0.399 | 0.413 | 148 |
| `drop` | 0.484 | 0.388 | 124 |
| `press` | 0.317 | 0.248 | 24 |
| `net_kill` | 0.353 | 0.328 | 20 |
| `push` | 0.414 | 0.376 | 60 |
| `block` | 0.595 | 0.639 | 156 |
| `serve` | 0.685 | 0.748 | 60 |
| `smash` | 0.770 | 0.824 | 196 |
| `net_shot` | 0.777 | 0.800 | 573 |
| `lift` | 0.839 | 0.848 | 317 |
| **`flick_serve`** | **1.000** | 0.333 | **1** ← a single validation sample; the figure is meaningless |

**Clear, Drop and Drive — three of the nine required classes — sit at validation F1
0.39–0.48.** These are the classes a user would most expect a badminton coach to get right.

`contact_stroke_service.py`'s docstring cites *"measured end to end at 0.688 accuracy on
live perception"*. That figure is **not** a held-out test metric for the 9-class contract; it
is an end-to-end accuracy on the 12-class model. The 9-class test metrics remain
`NOT_ESTABLISHED`.

---

## 6. Is the served classifier the validated winner? **The question does not apply**

`STROKE_CLASSIFICATION_STATUS.json`:

```
STROKE_CLASSIFIER_TRAINING_APPROVED: false
TRAINING_ELIGIBLE: 0        FIT_CALLS: 0        TEST_PARTITION_READS: 0
LEAKAGE_CHECKS_PASSED: false
training_status:   "BLOCKED - refused at the gate; no estimator constructed"
evaluation_status: "BLOCKED - every metric null"
governance_status: "BLOCKED - 0 registered domain reviewers"
gates_passed: 0  of  gates_total: 10
registered_domain_reviewers: 0   approved_labels: 0   approved_label_mappings: 0
taxonomy_approved: false
```

All ten approval gates are `false`, including `taxonomy_approved`,
`approved_label_mappings_gt_0`, `training_dataset_is_valid`, `split_is_approved`,
`leakage_policy_is_satisfied`, `training_completed_successfully`,
`evaluation_completed_successfully`, `governance_review_completed`.

### Leakage — measured and unresolved

```
player_disjoint_possible:                  false
connected_components:                      1
distinct_players:                          9
players_spanning_partitions_current:       6
players_spanning_partitions_best_achievable: 2
corpus_contradictory_ownership_events:     662
corrected_from_phase_29: "Phase 29 reported 3 of 18 players spanning; the annotations give
                          6 of 9. Derived from filenames then, from hit.player_name now."
```

**6 of 9 players span train/val/test partitions**, player-disjoint splitting is **impossible**
(one connected component), and there are **662 contradictory ownership events** in the
corpus. The BFMD video-level split is clean (`video_leakage.clean: true`) but
**player-level leakage is live and unfixable with this corpus.**

Note the self-correction: an earlier phase reported 3 of 18 from filenames; re-deriving from
`hit.player_name` gave 6 of 9. That correction is recorded rather than quietly replaced —
good practice.

### Unresolved blockers, verbatim from the status file

```
"no registered BADMINTON_DOMAIN_REVIEWER or APPROVING_AUTHORITY (root blocker)"
"taxonomy unapproved (6 classes proposed, 0 approved)"
"0 of 12 label mappings approved"
"DEFENCE = NOT_ESTABLISHED"
"SERVE requires taxonomy expansion"
"split unapproved; player-disjoint impossible (1 connected component)"
"player leakage unresolved: 6 of 9 players span partitions"
"corpus contradictory ownership: 662 events"
"dataset configuration unapproved (1 of 9 components)"
"evaluation protocol unapproved"   "training configuration unapproved"
"ENG-001 UNRESOLVED"  "ENG-002 remediation UNRESOLVED"  "ENG-003 EXPERIMENTAL_ONLY"
```

Also recorded, and worth quoting because it is the right instinct:

```
"fabricated": { reviewers: 0, approvals: 0, labels: 0, metrics: 0,
                training_rows: 0, splits_adopted: 0 }
```

---

## 7. The in-pipeline `shot_classification` layer — cannot name a stroke

Distinct from the served checkpoint. `src/components/shot_classification.py`, configured in
`config/unified_pipeline.yaml`:

| Key | Shipped value |
|---|---|
| `enabled` | `false` (unreachable from the yaml: `enabled: true` requires `research_harness: true`) |
| `mode` | `experimental` — `production` raises `ConfigError` |
| `action` | `observe` — `emit` requires `mode: production` |
| `model_version`, `label_set_version`, `decision_policy_version`, `required_feature_policy`, `provenance_digest` | **all `null`** = NOT LOCKED |
| `confidence_thresholds` | `null` |
| `inference_contract` | `CONTACT_ANCHORED` — *"the safe default must be the one that refuses, not the one that runs"* |
| `tie_epsilon` | `1.0e-6` — ties produce AMBIGUOUS, never an alphabetical winner |

> The active label set contains exactly **ONE** label, **`SHOT_CANDIDATE`**, whose truth
> condition is a statement about the RECORD ("the contract was satisfied") and not about the
> world ("a smash happened"). Every badminton shot name lives in `SHOT_LABEL_TAXONOMY.json`
> with status **INACTIVE or BLOCKED**, and a schema check refuses a record containing one as
> a value.

`SHOT_CLASSIFICATION_MODEL.json` records `training_status: NOT_TRAINED`, accuracy
`NOT_MEASURED`.

**In production this layer IS enabled** (forced by `build_production_config`'s
`DECLARED_PARAMETERS`) but it still **cannot emit a stroke name** — it emits
`SHOT_CANDIDATE` or a refusal. The upstream `shot_feature_extraction` layer's schema
independently **refuses** any record containing `CLEAR`, `DROP`, `SMASH`, `DRIVE`, `LIFT`,
`NET_SHOT`, `FOREHAND`, `BACKHAND` or `SERVE`.

So there are **two separate stroke paths**, and only the unvalidated display-time one
produces names:

| Path | Produces a stroke name? | Status |
|---|---|---|
| In-pipeline `shot_classification` (written to the `.jsonl`) | **NO** — `SHOT_CANDIDATE` only | D, honest |
| Display-time `contact_stroke_service` (shown in the UI) | **YES — 12 class names** | **F / D** |

---

## 8. The 104-feature / 31-frame representation

`src/stroke/feature_builder.py`, `schema_version: "stroke_temporal_features/1"`:

| Property | Value |
|---|---|
| window | **31 frames** = `pre 15` + contact + `post 15` (offline); online = `online_pre` + contact |
| features per frame | **104** |
| total dimensions | 3,224 |
| coordinate space | normalised court unit rectangle; pose is **bbox-relative** |
| **missing evidence** | **masked with a `*_present` flag; never imputed or interpolated** |
| normalisation | per-feature standardisation in module buffers, **fitted on TRAIN only** |
| `uses_future_frames` | **true** (offline) → `causal_safe: false` |

Feature groups:

| Group | Count | Notes |
|---|---|---|
| `pose_shape` | 34 | 17 keypoints × (x_rel, y_rel) |
| `pose_visibility` | 17 | per-keypoint visibility |
| `player` | 12 | `present`, court_x/y, bbox w/h/aspect, vx/vy/speed, ax/ay/accel |
| `joints` | 16 | wrists/elbows/shoulders court_x/y + wrist speed/accel |
| `shuttle` | 11 | `present`, court_x/y, vx/vy/speed, ax/ay/accel, dir_sin/cos |
| `interaction` | 7 | shuttle↔wrist/feet/torso, signed net distances, shuttle-above-head |
| `opponent` | 4 | `present`, court_x/y, distance |
| `context` | 3 | `court_valid`, `is_contact_frame`, `relative_position` |

### Three structural problems in the representation

1. **No racket features.** `racket_features_present: false`, reason: *"BFMD publishes no
   racket annotation family… Detector output would be an unvalidated pseudo-label at
   training time and a real measurement at inference time, which is a **train/inference
   distribution mismatch**."* The substitute is `proxy_used: "left_wrist / right_wrist
   position and speed"` — and wrists are the **weakest** pose joint (PCK@0.10 0.736/0.783,
   p90 71.2 px) and `wrist_trajectory` is **permanently restricted by the pose quality gate
   at every level**. The model's primary discriminative channel for a racket stroke is a
   measurement the pipeline's own gate forbids relying on.
2. **`causal_safe: false`.** The offline window uses 15 future frames. Correct for post-hoc
   analysis, structurally unusable for live/streaming, and it means the online checkpoint
   (`BFMD_online_tcn.pt`, also on disk) is a different model with its own unestablished
   metrics.
3. **`context.is_contact_frame` is a feature.** Contact detection is itself
   `CONTACT_ACCURACY = NOT_MEASURED` with no ground truth anywhere in the repository, so the
   stroke classifier's input includes an unvalidated upstream decision. At training time
   that flag came from BFMD annotation; at inference it comes from the contact detector.
   **This is a second train/inference distribution mismatch**, and it is not recorded as one.

The masking discipline (`*_present` flags, never imputed) is correct and worth preserving.

---

## 9. Does the UI present this as fact?

**Mixed. The dedicated stroke pages are honest; the summary page is not.**

### Honest

| Location | Statement |
|---|---|
| `dashboard/views/contact_stroke.py:639-641` | *"Every event on this page is a **PREDICTION**. This video carries no human annotation, so its own accuracy is not measurable and is not shown."* |
| `contact_stroke.py:342-345` | names the detector threshold and what it was calibrated on |
| `views/shots.py:1470-1471` | *"The current analysis does not have active validated stroke classification for these shot categories."* |
| `views/strokes.py:178` | prints `summary["not_validated"]` |
| `views/shots.py:147-158` | distinguishes three states — `UNAVAILABLE`, `MISSING`, and a measured `0` (*"The detector ran and found none. That is a measurement."*) |
| `views/stroke_analyst.py:249` | *"Attacking / defensive counts are not shown."* |
| `services/evidence_service.py:33-37` | badge table: `NOT_VALIDATED` = *"emitted by a running component, never compared to a label"*; `UNAVAILABLE` = *"the evidence needed is absent. **This is not zero**"* |
| `stroke_display_taxonomy.coverage()` | publishes the named verdict `CHECKPOINT_TAXONOMY_MISMATCH` + `mismatch_detail` in both directions |

### Not honest enough

| Location | Problem |
|---|---|
| `dashboard/views/performance.py` `_match_summary` | `_card(row[1], "Strokes", summary["strokes_named"], "🏸", caption="classified; %s unknown")` — rendered through the **same unbadged metric-card chrome** as "Frames analysed", which genuinely is measured. The only qualifier is *"These are this video's own counts. They are not the model's published validation figures…"* — which **does not say the counts are unvalidated predictions from a rejected checkpoint** |
| `performance.py` `_player_performance` | per-player "Strokes" cards + a "Stroke distribution" dataframe, same chrome |
| `performance.py` `_stroke_analysis` | a **"Mean conf."** column showing raw classifier confidence with **no statement that it is uncalibrated**, on a page where stroke classification is `NOT_VALIDATED`. `confidence_thresholds` is `null` repo-wide and no calibration (temperature/Platt/isotonic) is applied in the served path |
| `performance.py` `_rally_performance` | "Mean strokes / rally" — a derived statistic built on unvalidated labels, in a measured-looking card |

**No case was found of a forbidden label being renamed to an approved one for display.** The
mismatch is disclosed. The defect is one of *visual framing and confidence presentation*, not
of fabricated labels.

### Doubles

`contact_stroke_service.py` is explicit that on doubles:

- contact detection and side assignment are largely unaffected (shuttle trajectory and net
  crossing do not depend on player count);
- **PLAYER attribution is NOT VALID** — `PLAYER_01` means "the far half" and two people share
  it;
- **stroke classification is UNMEASURED on doubles** — *"the window is built around one player
  on each side, so the wrong player of a pair produces a real label from the wrong body."*

`DOUBLES_WARNING` and `UNKNOWN_FORMAT_WARNING` are surfaced, and the format thresholds are
deliberately asymmetric (`DOUBLES_FRAME_SHARE 0.25` vs `SINGLES_FRAME_SHARE 0.50`) because
*"Calling doubles 'singles' presents the combined activity of two people as one person's."*
That asymmetry is correct reasoning.

---

## 10. Licence — a commercial blocker, not a technical one

`reports/bfmd_rights_assessment.md`:

```
Final status for our intended use:  LICENSE_BLOCKED
The dataset's own terms:            RESTRICTED_TO_RESEARCH
Separate open question:             NEEDS_HUMAN_RIGHTS_REVIEW (14.9 GB of BWF broadcast video)
```

Verbatim from the official dataset page (fetched live 2026-09-23):

> "The dataset is provided **solely for non-commercial academic research and must not be
> redistributed**."
> "The authors **do not own the rights** to the videos used in this dataset. **All video
> content belongs to BWF TV**."
> "This dataset is intended for **academic research purposes only**."

Evidence: `E4` — filesystem search of `dataset/BFMD_data/**` for `*licen*`, `*copyright*`,
`*terms*` → **zero matches**. `E5` — 19/19 rows of `Badminton_video_list.csv` carry a
`youtube.com` URL with `channel = BWF TV`. `E6` — 19 real files, `islink()` false on all,
**14.94 GB**, `yt-dlp.exe` present in `.venv313/Scripts/`.

**The served stroke classifier AND the served contact detector are both fitted on BFMD.**
`production_model_manifest.json`: `license_status: "UNRESOLVED"`,
`redistribution_status: "NOT_PERMITTED_PENDING_DETERMINATION"`.

Separately, all four Roboflow datasets are CC BY 4.0 and
`reports/production_data_provenance.md` states: *"**Attribution is required for all four
Roboflow datasets and is not currently emitted anywhere in the product.**"*

---

## 11. Security

| Issue | Location | Severity |
|---|---|---|
| **`torch.load(..., weights_only=False)`** on the **served stroke checkpoint** | `src/stroke/stroke_inference.py:268` | **P1 — arbitrary code execution on load** |
| **`torch.load(..., weights_only=False)`** on the **served contact checkpoint** | `src/contact/detect.py:381` | **P1 — same** |
| `torch.load(..., weights_only=False)` | `src/stroke/evaluate.py:84` | P2 (offline) |
| Hard-coded checkpoint path, not manifest-driven | `contact_stroke_service.py:65`; manifest `runtime_loads_from_manifest: false` | P2 |
| No SHA256 verification at load | `StrokeClassifier.load` checks `expect_mode` / `expect_dataset` but **not the digest**, although the manifest records it | **P1** |

Most other loaders in the repository correctly use `weights_only=True`
(`src/stroke_temporal/classifier.py:130` — with the comment *"correct outcome rather than
unpickling arbitrary code to be helpful"*, `src/stroke_multimodal/inference.py:87`,
`export.py:63`, `training.py:285`, `src/stroke_alternatives/prototype.py:230`,
`scripts/validate_stroke_checkpoint.py:58`). **The two exceptions are exactly the two
checkpoints that production serves to users.**

---

## 12. Classification

| Component | Class | Rationale |
|---|---|---|
| 9-class production taxonomy (declaration) | **A** | exactly the nine required names, with explicit mapping and derivation prohibitions |
| Taxonomy mapping governance | **A** | every off-taxonomy label named and REJECTED; `serve` AMBIGUOUS; no silent mapping |
| 104-feature / 31-frame builder | **B** | masking discipline correct; no racket features, wrist proxy is the weakest joint, `is_contact_frame` is an unvalidated input |
| 9-class production model | **absent** | `checkpoint_path: null`, `production_status: BLOCKED` |
| **Served 12-class checkpoint** | **F** | `production_status: REJECTED`; 2 required classes unreachable; 5 forbidden classes emittable; `test_partition_read: false`; val macro F1 0.600; `LICENSE_BLOCKED` corpus |
| In-pipeline `shot_classification` | **D** | one label `SHOT_CANDIDATE`, cannot name a stroke — honest |
| `shot_feature_extraction` | **D** | geometry MEASURED, semantics NOT_VALIDATED; schema refuses stroke names |
| Stroke decision engine (`src/stroke_decision/`) | **E** | rule-based, experimental |
| Temporal / multimodal / alternative arms | **E** | `src/stroke_multimodal/export.py:201` self-labels *"Not for production use"*; *"High Serve has 3 training windows"* |
| Stroke ground truth | **F** | `GROUND_TRUTH_NOT_READY` — 0 annotations, 0 reviewers, 0 approvals |
| Dashboard stroke presentation | **D** | mismatch disclosed on dedicated pages; summary cards and "Mean conf." are not qualified |
| **Overall stroke recognition** | **NOT PRODUCTION READY** | — |

---

## 13. Stroke blockers

| # | Blocker | Rank |
|---|---|---|
| S-1 | **A `REJECTED`, taxonomy-incompatible checkpoint is served to users.** 5 forbidden labels emittable (`block` with 919 instances is the most frequent real output), 2 required labels unreachable | **P0** |
| S-2 | **No held-out test metric exists for any stroke model.** `test_partition_read: false`; `reports/stroke_test_metrics.json` = `NOT_ESTABLISHED`, every per-class value `null` | **P0** |
| S-3 | **`LICENSE_BLOCKED`.** Both served checkpoints are fitted on BFMD, which is *"solely for non-commercial academic research"* and whose video belongs to BWF TV | **P0** |
| S-4 | **No stroke ground truth.** 0 annotations completed, 0 double-annotated, 0 eligible domain reviewers, `INTER_RATER_POLICY_NOT_APPROVED` with all 7 fields missing | **P0** |
| S-5 | **High Serve and Low Serve have 0 instances in every corpus.** The 9-class contract is unsatisfiable with the data on hand — a data decision, not an engineering one | **P0** |
| S-6 | **Player leakage: 6 of 9 players span partitions**, player-disjoint split impossible (1 connected component), **662 contradictory ownership events** | **P1** |
| S-7 | **`torch.load(weights_only=False)` on both served checkpoints** → arbitrary code execution | **P1** |
| S-8 | **No digest verification at load**, despite the manifest recording the SHA256 | **P1** |
| S-9 | **Uncalibrated "Mean conf." shown as a column**; `confidence_thresholds: null` repo-wide, no calibration applied | **P1** |
| S-10 | **Clear / Drop / Drive validation F1 0.39–0.48** — three of the nine required classes | **P1** |
| S-11 | **Stroke classification UNMEASURED on doubles** (window built around one player per side), yet stroke counts are displayed on doubles footage | **P1** |
| S-12 | **Validation corpus is 2 videos; test 1 video; 12 videos total.** `flick_serve` has **1** validation sample (reported F1 1.000, meaningless) | **P1** |
| S-13 | **Hard-coded checkpoint path**, not manifest-driven (`runtime_loads_from_manifest: false`) | **P2** |
| S-14 | **`is_contact_frame` is an input feature** sourced from BFMD annotation at training and from an unvalidated detector at inference — an unrecorded train/inference mismatch | **P2** |
| S-15 | **No racket features**; wrist proxy is the weakest pose joint and `wrist_trajectory` is permanently gate-restricted | **P2** |
| S-16 | `config/stroke_taxonomy.production.json` and the whole `src/stroke*` tree are **untracked in git** | **P0** (counted under the git blocker) |

---

## 14. What the stroke work gets right

- **The nine-class taxonomy is declared exactly, and its own status says no checkpoint
  satisfies it.** The gap is published, not papered over.
- **Every off-taxonomy label is named and REJECTED** with its instance count. `block` is
  documented as *"a real class rather than a mislabel"* — which is the honest reading.
- **`serve → high/low` is prohibited by name**, and so is deriving serve subtype from shuttle
  height, velocity, trajectory, court position, frame timing or confidence.
- **ShuttleSet22's Chinese labels are not translated.** A gloss is called a gloss.
- **`fabricated: {reviewers: 0, approvals: 0, labels: 0, metrics: 0, training_rows: 0}`** —
  an explicit, auditable zero.
- **`test_partition_read: false` is recorded rather than hidden**, and the test split is
  genuinely untouched — so a future evaluation will be valid.
- **The leakage count was self-corrected upward** (3 of 18 → 6 of 9) when the derivation
  improved.
- **Missing evidence is masked with presence flags, never imputed.**
- **The dashboard names `CHECKPOINT_TAXONOMY_MISMATCH` in both directions** and explains why
  renaming is not the fix.
- **The in-pipeline classifier cannot name a stroke**, and the feature schema actively refuses
  records containing stroke names.

The governance around stroke recognition is the best-documented part of this repository. The
problem is that **the product ships a model that governance has already rejected**, because
no validated replacement exists and the UI needed something to show.

---

*End of stroke audit.*
