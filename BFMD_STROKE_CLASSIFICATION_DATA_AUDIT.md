# BFMD Stroke-Classification Data Audit

Phase 23 · `audit_id: BFMD_STROKE_CLASSIFICATION_DATA_AUDIT/1`
**Verification and readiness audit only. No model trained, no label approved, no
production behaviour changed.**

---

## 0. The nine questions, answered up front

| # | Question | Answer |
|---|---|---|
| 1 | Which BFMD source labels exist locally? | **12**: `net_shot`, `lift`, `smash`, `block`, `drop`, `drive`, `serve`, `clear`, `push`, `press`, `net_kill`, `flick_serve` |
| 2 | How many annotations per label? | 11,301 total — see §3. Range 2,875 (`net_shot`) to 85 (`flick_serve`) |
| 3 | How many link to production contact events? | **4,158** matched (427 EXACT + 3,731 WITHIN_WINDOW) of 11,301 = 36.8% |
| 4 | How many linked events have complete 19-feature vectors? | **1,139 correspondences**, spanning **1,027 distinct events** |
| 5 | Which labels have insufficient evidence? | None on correspondence grounds; `flick_serve` is the weakest (3 matched of 85). No readiness threshold exists — see §7 |
| 6 | Which labels lack approved project mappings? | **All 12.** Six have a *proposed* mapping (unapproved); six have no proposed counterpart at all |
| 7 | Leakage / duplicate / provenance / isolation problems? | **Yes — one, and it is material**: 662 production events are matched by BFMD shots carrying *different* labels. See §6 |
| 8 | Is any label approved for training? | **No. Zero.** The active label set is locked to `SHOT_CANDIDATE` |
| 9 | What remains pending? | A registered badminton domain reviewer, seven definitions, per-label mapping approval, the `DEFENCE` boundary, and the two governance gates — see §8 |

---

## 1. Data located (Step 1)

All paths discovered from the repository, not assumed.

| Asset | Path | Provenance |
|---|---|---|
| BFMD root | `dataset/BFMD_data/` | acquired via the dataset's own `download_youtube.py` |
| Shot/hit annotations **(authoritative)** | `dataset/BFMD_data/annotations/hit_inferred/` | 12 files, one per match |
| Raw manual timeline | `dataset/BFMD_data/annotations/shot_type/` | 12 files, Label Studio `timelinelabels` |
| Match metadata | `dataset/BFMD_data/annotations/metadata/` | 13 files |
| Rally intervals | `shot_type` timeline, label `Rally` | 1,054 intervals |
| Player bboxes / pose / shuttle / court | `annotations/player_bbox|pose|shuttle|court|court_perframe/` | 12 files each |
| Doubles hits | `annotations/hits_doubles/` | 7 files — **no typed shot labels**, excluded |
| Video / match index | `dataset/BFMD_data/Badminton_video_list.csv`, `match_index.csv` | dataset-supplied |
| BFMD→project correspondence | `bfmd_dataset_service.contact_bridge()` | existing production matching output |
| Feature records | `bfmd_dataset_service.feature_records()` → `outputs/bfmd_analysis/*/*.jsonl` | existing production records |
| Dataset fingerprint | `bfmd_freeze_audit.dataset_fingerprint()` | `40e22e01…f497c` |

`hit_inferred` is the authoritative label source: the dataset's own README recommends it
for direct use, it carries a player and a rally on every record, and it agrees exactly
with the caption layer. That choice was made in an earlier phase and is reused, not
re-litigated.

---

## 2. Three concepts held apart

The audit keeps these separate everywhere, because collapsing any two is how an external
corpus silently becomes ground truth:

```
BFMD_SOURCE_LABEL      what the BFMD authors wrote, verbatim
PROJECT_TAXONOMY_LABEL a name declared in SHOT_LABEL_TAXONOMY.json
APPROVED_TRAINING_LABEL a label a reviewer approved for training
```

**There are zero `APPROVED_TRAINING_LABEL`s.** The active label set
(`shot_active_labels/1`) is **locked** and contains exactly one entry, `SHOT_CANDIDATE`,
which means "an event record satisfied the feature contract" — not that a shot occurred.

### Project taxonomy (Step 3) — `shot_taxonomy/1`, 18 labels

| Status | Count | Labels |
|---|---|---|
| `ACTIVE` | 1 | `SHOT_CANDIDATE` |
| `ACTIVE_INTERNAL` | 1 | `NO_SHOT_DECISION` |
| `INACTIVE` | 14 | `UNKNOWN_TRAJECTORY_CLASS`, `DEFENSIVE`, `OFFENSIVE`, `OVERHEAD`, `UNDERHAND`, `NET_AREA`, `CLEAR`, `DROP`, `SMASH`, `DRIVE`, `LIFT`, `NET_SHOT`, `SERVE`, `DEFENCE` |
| `BLOCKED` | 2 | `FOREHAND`, `BACKHAND` |

- **`INACTIVE` needs ground truth. `BLOCKED` needs ground truth *and* the removal of a
  standing prohibition** — supplying labelled data does not unblock it.
- Seven definitions are pending in `STROKE_DEFINITION_APPROVAL.json`: `SMASH`, `CLEAR`,
  `DROP`, `DRIVE`, `LIFT`, `NET_SHOT`, `DEFENCE`. All twelve domain questions `Q1`–`Q12`
  are **OPEN**, and no reviewer with role `BADMINTON_DOMAIN_REVIEWER` or
  `APPROVING_AUTHORITY` is registered.
- **Noted gap:** `SERVE` is a level-3 taxonomy label but is **not** among the seven
  pending definitions and has no proposed BFMD mapping — despite 833 `serve` annotations
  existing locally. It is reported, not resolved.

---

## 3. Source-label inventory (Step 2)

Verbatim BFMD spelling and casing. Nothing renamed into project taxonomy.

| source_label | raw_count | matches | rallies | videos | files | timeline (2nd source) | proposed mapping |
|---|---|---|---|---|---|---|---|
| `net_shot` | 2,875 | 12 | 850 | 12 | 12 | 3,079 (+204) | yes (unapproved) |
| `lift` | 2,098 | 12 | 824 | 12 | 12 | 2,124 (+26) | yes (unapproved) |
| `smash` | 1,354 | 12 | 716 | 12 | 12 | 1,403 (+49) | yes (unapproved) |
| `block` | 919 | 12 | 529 | 12 | 12 | 919 (0) | **no** |
| `drop` | 905 | 12 | 477 | 12 | 12 | 925 (+20) | yes (unapproved) |
| `drive` | 868 | 12 | 456 | 12 | 12 | 881 (+13) | yes (unapproved) |
| `serve` | 833 | 12 | 831 | 12 | 12 | 866 (+33) | **no** |
| `clear` | 606 | 12 | 328 | 12 | 12 | 607 (+1) | yes (unapproved) |
| `push` | 510 | 12 | 379 | 12 | 12 | 576 (+66) | **no** |
| `press` | 155 | 12 | 132 | 12 | 12 | 182 (+27) | **no** |
| `net_kill` | 93 | 12 | 92 | 12 | 12 | 102 (+9) | **no** |
| `flick_serve` | 85 | 12 | 85 | 12 | 12 | 85 (0) | **no** |
| **total** | **11,301** | 12 | | 12 | | **11,749 (+448)** | |

**Reconciliation:** 11,301 = 11,082 corpus shots + 219 shots inside the 12 failed
rallies. The 219 are present in the annotations and excluded from every measured figure.

### Labels named in the brief that are NOT typed strokes here

`hit` (11,301), `bounce` (973), `net_hit` (210) and `other` (3) exist **only as generic
markers in the `shot_type` timeline**, not as typed stroke labels in the authoritative
source. `hit` is a marker on every shot, not a stroke class. They are reported and not
counted as strokes.

`Rally` (1,054), `replay` (514), `hawk_eye_challenge` (38), `11-point interval` (24) and
`21-point interval` (14) are structural intervals, not strokes.

### The two label sources disagree, and that is a property of the dataset

The manual timeline carries **11,749** typed intervals against `hit_inferred`'s
**11,301** — a difference of **448**. It is **not** concentrated in one label: `net_shot`
alone accounts for +204, followed by `push` (+66), `smash` (+49), `serve` (+33), `press`
(+27), `lift` (+26), `drop` (+20), `drive` (+13), `net_kill` (+9) and `clear` (+1). Only
`block` and `flick_serve` agree exactly.

Ten of twelve labels disagree, so this is a systematic property of how the inferred hit
list was derived from the manual timeline, not a handful of stray intervals. Neither
source is corrected against the other; the authoritative one is named and used, and both
counts are published. **A reviewer ruling on any label should know the two sources
disagree about how many of that label exist.**

---

## 4. The 19 production features (Step 4)

`stroke_feature_schema/1`, produced by feature layer `shot_features/1`. **Width is 19 and
was not modified.** The 74-feature diagnostic output is *not* the production schema —
`features_measured` is a per-event diagnostic and is never used to size or validate a
vector.

| # | feature | unit | metric unit | type |
|---|---|---|---|---|
| 1 | `motion.pre_contact_speed` | pixels_per_second | meters_per_second | float |
| 2 | `motion.pre_contact_direction` | degrees | — | float |
| 3 | `motion.pre_observation_count` | count | — | float |
| 4 | `motion.post_contact_speed` | pixels_per_second | meters_per_second | float |
| 5 | `motion.post_contact_direction` | degrees | — | float |
| 6 | `motion.post_observation_count` | count | — | float |
| 7 | `motion.direction_change` | degrees | — | float |
| 8 | `motion.curvature_pre` | degrees | — | float |
| 9 | `motion.curvature_post` | degrees | — | float |
| 10 | `court_geometry.shuttle_court_x` | meters | — | float |
| 11 | `court_geometry.shuttle_court_y` | meters | — | float |
| 12 | `court_geometry.player_court_x` | meters | — | float |
| 13 | `court_geometry.player_court_y` | meters | — | float |
| 14 | `court_geometry.distance_to_net` | meters | — | float |
| 15 | `player_geometry.pose_body_extent_x` | pixels | — | float |
| 16 | `player_geometry.pose_body_extent_y` | pixels | — | float |
| 17 | `player_geometry.pose_coverage` | ratio | — | float |
| 18 | `shuttle_geometry.approach_direction` | degrees | — | float |
| 19 | `shuttle_geometry.departure_direction` | degrees | — | float |

**Missing-value representation.** A feature that was not measured is **absent from the
vector** and carries its own state. It is never filled with `0`, and a row is never
admitted because a zero made the vector look complete. Declared value states are
`MEASURED`, `MISSING`, `UNAVAILABLE`, `AMBIGUOUS`, `NOT_VALIDATED` — five states, never
collapsed into a number.

**Validity requirements.** The five `court_geometry` features are produced **only** when
the event's peak frame has both `court_valid` and a homography; a court that did not
validate publishes no homography at all. This is why court geometry is the family most
often absent, and it is the same condition that terminated the 12 failed rallies
(`COURT_VALIDITY_INVARIANT_FAILURE`, Phase 22).

**Features derived from unavailable or invalid geometry: none.** The layer returns
`UNAVAILABLE` with a reason rather than projecting through geometry the model rejected.

**Schema changed since the corpus run: no.** Every feature record carries
`stroke_feature_schema/1`, the live schema reports the same version and width 19, the
dataset fingerprint is unchanged, and the freeze gate `PRODUCTION_SCHEMA_UNCHANGED`
passes.

### Availability in the existing records

```
feature records (production contact events)   8,476
  complete 19-feature vectors                 1,157
  partial                                     3,111
  unavailable                                 4,208
```

---

## 5. BFMD → production correspondence (Step 5)

Computed from existing correspondence records and production matching outputs only.
Matching window is the declared **15 frames**; nothing was re-matched or re-tuned.

| source_label | annotations | exact | window | matched | ambiguous | no event in window | nearest not a candidate | no coverage | complete-19 | partial |
|---|---|---|---|---|---|---|---|---|---|---|
| `net_shot` | 2,875 | 164 | 1,255 | 1,419 | 575 | 617 | 209 | 55 | 365 | 1,054 |
| `lift` | 2,098 | 48 | 621 | 669 | 402 | 856 | 128 | 43 | 169 | 500 |
| `smash` | 1,354 | 42 | 360 | 402 | 289 | 480 | 157 | 26 | 133 | 269 |
| `block` | 919 | 57 | 422 | 479 | 174 | 196 | 56 | 14 | 143 | 336 |
| `drop` | 905 | 27 | 226 | 253 | 204 | 339 | 87 | 22 | 83 | 170 |
| `drive` | 868 | 36 | 288 | 324 | 182 | 265 | 74 | 23 | 82 | 242 |
| `serve` | 833 | 17 | 116 | 133 | 275 | 286 | 128 | 11 | 20 | 113 |
| `clear` | 606 | 11 | 169 | 180 | 57 | 321 | 38 | 10 | 65 | 115 |
| `push` | 510 | 16 | 182 | 198 | 112 | 149 | 39 | 12 | 59 | 139 |
| `press` | 155 | 4 | 58 | 62 | 40 | 34 | 18 | 1 | 14 | 48 |
| `net_kill` | 93 | 5 | 31 | 36 | 23 | 23 | 10 | 1 | 5 | 31 |
| `flick_serve` | 85 | 0 | 3 | 3 | 22 | 48 | 11 | 1 | 1 | 2 |
| **total** | **11,301** | **427** | **3,731** | **4,158** | **2,355** | **3,614** | **955** | **219** | **1,139** | **3,019** |

Every column reconciles: 4,158 + 2,355 + 3,614 + 955 + 219 = 11,301.

**`matched_unavailable` is 0 for every label.** Every one of the 4,158 matched
correspondences produced either a complete or a partial vector — none produced an empty
one. The 4,208 unavailable feature records belong to events that no BFMD shot matched.

**The 219 shots inside the 12 failed rallies** appear as `no coverage`: their frames are
in no `PROCESSED` rally window, so the bridge reports `PROJECT_EVENT_UNAVAILABLE` and no
correspondence row exists. They were not rerun, and **their yield is not estimated**. The
overall 36.8% match rate is **not** applied to them or to any other unmatched sample.

---

## 6. Event eligibility and violations (Steps 6, 7, 9)

The candidate report `BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl` holds one row per
BFMD-shot↔production-event correspondence: **7,468 rows** (4,158 matched + 2,355
ambiguous + 955 whose nearest event was rejected). Shots with no event at all have no
correspondence and therefore no row.

### Audit statuses — these are audit statuses only, not training approval

| status | rows |
|---|---|
| `INELIGIBLE_AMBIGUOUS` | 2,682 |
| `INELIGIBLE_PARTIAL_FEATURES` | 2,438 |
| `INELIGIBLE_DUPLICATE` | 1,433 |
| **`ELIGIBLE_FOR_REVIEW`** | **759** |
| `INELIGIBLE_UNAPPROVED_MAPPING` | 156 |
| `INELIGIBLE_UNAVAILABLE_FEATURES` | 0 |
| `INELIGIBLE_PROVENANCE` | 0 |

`ELIGIBLE_FOR_REVIEW` means: complete 19-feature vector, unambiguous matched event with
`CONTACT_EVENT_CANDIDATE` status, valid provenance, not part of a collision, and a source
label that has a proposed project counterpart. **It means a human reviewer can look at
it. It is not training approval and no row carries an approved project label.**

Reconciliation of the 1,139 complete-feature correspondences:
`759 eligible + 156 unapproved mapping + 224 duplicate = 1,139`.

### The material finding: 662 conflicting event collisions

> **711 production events are each matched by more than one BFMD shot. In 662 of them the
> shots carry *different* labels.**

| collision | count |
|---|---|
| events matched by >1 BFMD shot | 711 |
| …all shots share one label | 49 |
| …**shots carry different labels** | **662** |
| candidate rows involved | 1,433 |
| collision size: 2 shots / 3 shots | 700 / 11 |

Top conflicting pairs:

| labels | events |
|---|---|
| `block` + `smash` | 249 |
| `drive` + `smash` | 69 |
| `net_shot` + `serve` | 33 |
| `block` + `drive` | 32 |
| `drive` + `press` | 26 |
| `drive` + `drop` | 23 |
| `drive` + `push` | 19 |
| `drop` + `net_shot` | 18 |

**What it means.** The project's contact detector produced **one** event where BFMD
annotated **two** shots inside the 15-frame window. The commonest pair — smash + block at
249 — is the physically expected case: a smash and the block returning it occur within a
few frames of each other and collapse onto a single detected contact.

**Why it matters.** A single feature vector cannot carry two different stroke labels.
Anyone joining BFMD labels to project events naively would produce 662 events with
contradictory labels, and `block`+`smash` is the largest block of them — which is
directly relevant to the `DEFENCE` question, since `block` is the label most often
proposed for it.

**Not repaired here.** Every involved row is marked `INELIGIBLE_DUPLICATE` and excluded
from `ELIGIBLE_FOR_REVIEW`. None is silently resolved, dropped, or assigned a label. No
tie-break was applied: deciding which annotation owns a detected contact is a
matching-behaviour decision, and this phase is forbidden from changing matching or
tie-break behaviour.

### Leakage and isolation checks (Step 9)

| check | result | value |
|---|---|---|
| no source video in multiple partitions | PASS | 0 |
| no rally in multiple splits | PASS | split unit is the match |
| no source annotation matched to a different video | PASS | 0 |
| **no feature record reused across conflicting labels** | **BLOCKED** | **662 events** |
| no duplicate candidate IDs | PASS | 0 |
| no output collision | PASS | 0 |
| no duplicate event frames | PASS | 0 |
| no project corpus leakage | PASS | 0 leaked sessions |
| project corpus file count at baseline | PASS | unchanged |
| dataset fingerprint unchanged | PASS | `40e22e01…f497c` |
| immutable purge count is 491 | PASS | 491 |
| no missing provenance on a candidate | PASS | 0 |

**Eleven of twelve pass. One is blocked, and it is not waived.**

---

## 7. Label readiness (Step 8)

```
READINESS_THRESHOLD = NOT_DEFINED
```

No per-class minimum sample threshold exists anywhere in this repository. The nearest
values found are `min_samples_leaf` (a RandomForest hyperparameter), `min_samples_for_speed`
(a comparability rule) and `MIN_SAMPLES = 5` (a narration court-position summary). None is
a stroke-class readiness threshold. **No label is therefore called ready or unready on
sample count alone**, and no threshold was invented to fill the gap.

| source_label | matched | complete-19 | eligible for review | mapping proposed | mapping approved | human review required | readiness state |
|---|---|---|---|---|---|---|---|
| `net_shot` | 1,419 | 365 | 349 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `lift` | 669 | 169 | 161 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `drop` | 253 | 83 | 73 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `smash` | 402 | 133 | 68 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `clear` | 180 | 65 | 63 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `drive` | 324 | 82 | 45 | yes | **no** | yes | `READY_FOR_HUMAN_REVIEW` |
| `block` | 479 | 143 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |
| `push` | 198 | 59 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |
| `serve` | 133 | 20 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |
| `press` | 62 | 14 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |
| `net_kill` | 36 | 5 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |
| `flick_serve` | 3 | 1 | 0 | **no** | **no** | yes | `MAPPING_NOT_APPROVED` |

The `complete-19` column counts **correspondence rows**. Where a collision makes two
shots share one event, the distinct-event count is lower: `net_shot` 365 rows / 363
events, `drive` 82 / 78. Across all labels, 1,139 rows span 1,027 distinct events.

`READY_FOR_HUMAN_REVIEW` is a statement about **engineering evidence**, not about
correctness: it means a reviewer has complete, unambiguous, provenance-clean feature
vectors to look at. It is not `READY_FOR_TRAINING`, and that state is deliberately not
used anywhere in this audit.

**`smash` deserves a note.** It has 133 complete vectors but only 68 eligible — the
largest proportional loss of any label, caused almost entirely by the `block`+`smash`
collisions in §6.

### The project label `DEFENCE`

```
DEFENCE = NOT_ESTABLISHED
```

`DEFENCE` is a **project taxonomy** label, not a BFMD source label. It has no approved
definition and no approved source. `block`, `push`, `press` and `net_kill` are each
explicitly refused as `DEFENCE` sources, and **none is mapped to it here**. The 919
`block` annotations are not evidence for `DEFENCE`; they are evidence that BFMD annotated
blocks.

---

## 8. Governance status (Step 10) — unchanged

```
LABEL_MAPPING_APPROVED      = BLOCKED
GOVERNANCE_PERMITS_TRAINING = BLOCKED
TRAINING_ELIGIBLE           = 0
FIT_CALLS                   = 0
TEST_PARTITION_READS        = 0
DEFENCE                     = NOT_ESTABLISHED
```

All five human-ground-truth gates remain **BLOCKED**: `HUMAN_ANNOTATED`,
`DEFINITIONS_APPROVED`, `DOMAIN_QUESTIONS_RESOLVED`, `GROUND_TRUTH_APPROVED`,
`EVALUATION_POLICY_APPROVED`.

This audit states, as required:

- **BFMD annotations are external source annotations.**
- **They are not automatically project ground truth.**
- **A registered badminton domain reviewer is still required.**
- **Per-label mapping approval is still required.**
- **`DEFENCE` must not be inferred from `BLOCK`, `PUSH`, `PRESS`, `NET_KILL` or any
  related label.**

### What remains pending before classifier training

1. Register a qualified badminton domain reviewer — currently **zero** registered.
2. Approve the seven pending stroke definitions.
3. Resolve domain questions `Q1`–`Q12`, all currently OPEN.
4. Rule per label whether each proposed BFMD mapping is valid (six labels).
5. Decide the `DEFENCE` boundary, and whether `serve`/`flick_serve` gain a counterpart.
6. Decide how the 662 conflicting event collisions are to be handled — this is an
   engineering/matching decision, not a domain one, and it is currently unowned.
7. Approve the inter-rater policy and the twenty unset evaluation thresholds.
8. Obtain explicit `LABEL_MAPPING_APPROVED` and `GOVERNANCE_PERMITS_TRAINING`.

Items 1–5 and 7–8 are covered in `BFMD_GOVERNANCE_NEXT_ACTIONS.md`. Item 6 is new in this
phase.

---

## 9. Deliverables

| # | File | Contents |
|---|---|---|
| 1 | `BFMD_STROKE_CLASSIFICATION_DATA_AUDIT.md` | This report |
| 2 | `BFMD_STROKE_LABEL_COUNTS.json` | Source-label inventory + per-label readiness |
| 3 | `BFMD_STROKE_LABEL_COUNTS.csv` | The same per-label table |
| 4 | `BFMD_STROKE_CLASSIFICATION_CANDIDATES.jsonl` | 7,468 correspondence rows with audit statuses |
| 5 | `BFMD_STROKE_CLASSIFICATION_READINESS.json` | Readiness states, governance, leakage checks |
| 6 | `PHASE_23_MANIFEST.json` | Phase manifest |

All six are new. **No closing-audit artefact was overwritten.** All audit code was
read-only and ran from a temporary scratchpad outside the repository.

---

## 10. Conclusion

```
STROKE_CLASSIFICATION_DATA_VERIFIED = true
STROKE_CLASSIFIER_TRAINING_APPROVED = false
TRAINING_ELIGIBLE = 0
FIT_CALLS = 0
GOVERNANCE_REVIEW_REQUIRED = true
```

The data was verified. It is not approved for training, no label mapping was approved, and
no production behaviour was changed.
