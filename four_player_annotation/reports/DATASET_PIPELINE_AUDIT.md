# Four-player stroke dataset pipeline: audit, readiness and what changed

**Date:** 2026-10-25. **Verdict:** a training-eligible dataset cannot be produced today, and an independent BFMD doubles test set cannot be formed even if rights were granted. Every number below comes from an actual run or stored record, stated as such. No real video was opened, decoded or hashed for this report: the per-match inventory ran with `probe_video=False` under the restricted-video guard (deny mode, 0 attempts).

## 1. Audit

### 1.1 Video and annotation inventory (BFMD doubles; source: annotation files only)

| match | match ref | rallies | hits | hits outside a rally | hitter labels | stroke labels | prior use (units) |
|---|---|---|---|---|---|---|---|
| bfmd_doubles_01 | bfmd_d_73e6e3e1aa | 110 | 891 | 4 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 3 DEVELOPMENT |
| bfmd_doubles_02 | bfmd_d_2de14d8310 | 109 | 618 | 14 | 0 | 0 | 9 DEVELOPMENT |
| bfmd_doubles_03 | bfmd_d_e340315ca0 | 70 | 615 | 103 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 4 DEVELOPMENT |
| bfmd_doubles_04 | bfmd_d_84e3dbe9e1 | 80 | 546 | 0 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 3 DEVELOPMENT |
| bfmd_doubles_05 | bfmd_d_728601ff10 | 102 | 943 | 8 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 5 DEVELOPMENT |
| bfmd_doubles_06 | bfmd_d_701ef9eb36 | 94 | 1,055 | 73 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 3 DEVELOPMENT |
| bfmd_doubles_07 | bfmd_d_278f22d2d1 | 69 | 782 | 9 | 0 | 0 | 5 CONSUMED_FINAL_TEST, 4 DEVELOPMENT |
| **total** | | **634** | **5,450** | 211 | **0** | **0** | 30 final-test, 31 development |

What these columns are:

- **Metadata discovered:** rally intervals and hit timestamps, read from the BFMD doubles annotation files.
- **Source labels:** hit timing only. BFMD doubles has **no hitter identity and no stroke class** for any hit. No missing label is reported as existing.
- **AI proposals:** none generated for real footage. The perception pipeline may not run on these videos (§1.4).
- **Human-verified ground truth:** **none**.
- **Duration, frame rate and dimensions:** not collected. Reading them requires opening the files, which the rights gate does not permit.

Other sources, from the stored readiness decision of 2026-10-12, `outputs/stroke_classification/four_player/training_readiness.json`:

| source | holds | why it cannot be used |
|---|---|---|
| S² | 3 matches, 207 rallies, 1,907 hits with hitter A–D and stroke labels (15 classes) | no video held; no licence declared at the pinned commit; its footage is BWF broadcast |
| FineBadminton-20K | 70 annotation files, 29 videos, 20,757 hits | singles only |
| Drone_BD, hit_detection | nothing held | no data |

### 1.2 Models and inference entry points (existing; none trained or loaded for this report)

- **Perception:** `player_tracking/perception_pipeline.py` and the unified `src/` pipeline. It covers player, racket and shuttle detection, pose, court geometry and tracking.
- **Contacts:** the served contact detector, through the contact service. The doubles layers (per-shot court, shuttle trajectory, four-player attribution) are flag-gated and off.
- **Strokes:**
  - the served two-player checkpoint, trained on BFMD (licence-blocked for production);
  - the four-player adapter around it, disabled, which refuses every event;
  - the research rule baseline `src/stroke_doubles/research_*.py`, disabled and NOT_EVALUATED;
  - BST, which has no verifiable weights.
- **Court-side attribution:** a frozen candidate rule. Its validation protocol is NOT_EVALUATED.

### 1.3 Annotation workflow and exports (existing)

The annotation app (`app.py`, port 8535) and the blind hitter-box page (`hitter_truth_app.py`) already provide everything the brief asks of the UI:

- loading through the rights gate;
- frame-by-frame navigation and playback around candidates;
- AI overlays (boxes, tracker ids, pose, racket, shuttle) that can be switched off for blind work;
- hitter selection among match-local slots A–D, plus UNKNOWN and UNRESOLVED. The brief's P1–P4 are these slots; the hitter-box page uses P1–P4 itself. A tracker id is shown only as context and is never treated as an identity.
- contact-frame and box correction;
- stroke labels from the draft taxonomy, with taxonomy-review flags (including `NOT_A_CANDIDATE_LABEL`) for actions outside it;
- separate hitter and stroke uncertainty, with reasons;
- drafts, resume and full revision history;
- the AI proposal kept separate from the human decision (`origin`, `source_refs`, `ai_suggestions_shown`);
- reviewer ids, review and adjudication;
- two blind passes with separate adjudication, with blindness enforced in the service.

The exporter writes versioned, hash-checked JSONL and CSV with a manifest. It computes training eligibility per record and refuses a training-ready export unless every record is eligible. It never asserts eligibility.

### 1.4 Rights and processing eligibility

Every BFMD video, doubles included, is **LICENSE_BLOCKED**: BWF broadcast footage (`reports/bfmd_rights_assessment.md` and `config/stroke_video_rights_registry.json`). The app's rights gate refuses all real videos. Processing, annotation, training and evaluation are therefore all refused for every match. The missing records are:

- a verified rights decision permitting the use;
- participant consent;
- registered reviewers.

None was created. Fabricating them is exactly what the gates exist to prevent.

### 1.5 Tests, frozen files and rollback

- **Frozen:** 15 contact and attribution files, including `doubles_attribution.py`, `research_court_side_attribution.py` and `src/stroke_doubles/pipeline.py`. None was changed.
- **Protected:** the rollout state, three flags, the served checkpoint and the rights and consent records.
- **App tests:** 52 tests; test 15 fails on one frozen evaluator line until the owner-approved Tier 1 re-freeze, see `reports/TIER1_REFREEZE_PREPARATION.md`. The hitter page has 20 tests.

## 2. What was implemented (and why only this)

The UI, blind protocol, adjudication, schema and eligibility enforcement already exist and are tested, and nothing in the brief required rebuilding them. One requested capability was missing.

**Separate export outputs** (`four_player_annotation/export.py`). Every record now falls in exactly one partition, written to its own file:

- unreviewed AI proposals;
- awaiting review;
- adjudicated;
- excluded or unresolved.

`training_eligible.jsonl` is written only for records that pass every check, which none can today. `export.load` re-derives every partition from `records.jsonl` and reports tampering. `records.jsonl` and `records.csv` are unchanged.

**Not implemented, deliberately:**

- **AI stroke proposals in the annotation UI.** The only four-player stroke proposer is the research rule baseline, which is NOT_EVALUATED. Showing its labels to annotators would anchor them and weaken the blind passes. That is the owner's decision (§4).
- **Running perception on BFMD doubles to create candidates.** It is refused by the rights gate.
- **Any training or evaluation.** There are no eligible data.

## 3. Readiness (actual counts)

| measure | value |
|---|---|
| eligible matches / events | **0 / 0** (rights) |
| verified contact labels | 0 |
| verified four-player hitter labels | 0 |
| verified stroke labels, any class | 0 |
| inter-annotator agreement / adjudication rate | not measurable (0 human passes on real footage) |
| match-level split possible | no: 0 eligible matches. Even with rights, 6 of 7 matches carry consumed final-test units, leaving at most one match for an independent test. |
| taxonomy | `config/doubles_stroke_taxonomy.draft.json`, `DRAFT_NOT_APPROVED`, 7 labels (smash, clear, drop, drive, net_shot, lift, serve) |
| release states | TRAINING_BLOCKED, INTEGRATED_DISABLED, LEGACY_ALL_OFF (unchanged) |

## 4. Decisions only the owner can make

1. **Rights:** a verified rights decision, with participant consent, for footage that may be processed and annotated, and separately for training. BFMD cannot be cleared by the project. Realistically this means new first-party doubles recordings.
2. **Taxonomy:** approve, or amend, the seven-label draft. Decide serve versus rally strokes, and push/rush.
3. **Independent test matches:** BFMD doubles has at most one match without consumed final-test units, so new matches are required.
4. **People:** at least two annotators and one adjudicator, registered with their permissions.
5. **AI stroke suggestions in the UI:** whether to show an unevaluated proposer at all, and only outside blind passes.
6. **Labelling policy:** an approved doubles labelling policy (`NO_APPROVED_DOUBLES_LABELLING_POLICY` blocks every record today).

## 5. Test and mutation results (actual)

| check | result |
|---|---|
| app suite | 52 passed, 1 failed (test 15: the one frozen reference) |
| hitter page suite | 20/20 |
| export partition mutants (in memory, against tests 05 and 52) | 7/7 killed |

## 6. Files changed and rollback

Backups are in `outputs/stroke_classification/rollback/four_player_dataset_pipeline_20261025/before/`.

| file | change |
|---|---|
| `four_player_annotation/export.py` | partitions, partition files, manifest counts, loader checks |
| `four_player_annotation/tests/test_four_player_annotation.py` | test 05 expects the partition counts; new test 52 |
| `four_player_annotation/README.md` | export section |
| `four_player_annotation/reports/DATASET_PIPELINE_AUDIT.md` | this report (new) |

To roll back, copy the three backups over the files and delete this report. No store, record, ledger or configuration was changed.
