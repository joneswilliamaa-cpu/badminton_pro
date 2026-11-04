# Stroke recognition: evaluation

**For:** engineers and the project owner.

**Status: BLOCKED. No stroke classifier was trained, and no stroke model was evaluated in this work.**

- **The rule:** the brief allows stroke work only after contact-event quality is established.
- **The finding:** it is not established (`CONTACT_GROUND_TRUTH_READINESS.md`, `CONTACT_DETECTION_EVALUATION.md`).
- **Who decided:** the gate is computed by `python scripts/stroke_recognition_gate.py` (→ `outputs/contact_stroke/stroke_gate.json`) from the contact evidence and the project's own written acceptance bar (`CONTACT_GROUND_TRUTH_FINAL.json`). It was not decided by hand.

## 1. Why the gate is closed

| blocker | evidence |
|---|---|
| contact labels are not independently reviewed | every contact source is SINGLE_ANNOTATOR; the acceptance bar requires ≥ 2 independent reviewers with complete adjudication |
| contact labels are research-only | BFMD and FineBadminton footage are rights-restricted (`RESEARCH_ONLY_EVALUATION`) |
| the contact frozen-test result does not clear the bar | doubles FINAL_TEST: precision lower bound **0.669** (required 0.80), recall lower bound **0.500** (required 0.70), 14.8 false contacts per minute (allowed 2). High Serve recall 0.077. See `CONTACT_DETECTION_EVALUATION.md` |

**Why this is not just procedure.** A stroke model is scored at contacts. Scoring one on contacts whose quality is unknown would mix two error sources: a misclassified stroke and a contact that was never there. Reporting a macro-F1 now would give one number for two problems.

## 2. Taxonomy integrity (checked, `tests/test_contact_stroke_increment.py` 21–23)

| | |
|---|---|
| frozen 9-class (`config/stroke_taxonomy.production.json`, `stroke-9-class-v1`) | smash, drop, clear, drive, lift, net_shot, high_serve, flick_serve, low_serve; ids 0–8. Unchanged, and verified on every run |
| frozen 7-class annotation contract (`STROKE_LABEL_SPECIFICATION.json`, `stroke_annotation_service.py`) | not modified |
| proposed 6-class experiment | smash, drop, clear, drive, net_kill, serve, with serve subtypes kept where a source marks them |
| prohibited mappings | lift → clear and net_shot → net_kill raise `TaxonomyError`. In the 6-class experiment, lift and net_shot samples are **excluded with a reason**, never relabelled. block, push and press are excluded likewise |
| split isolation | `stroke_gate.split_isolation` reports player, match and video values present in more than one split. BFMD's 12 singles matches form one connected player component, so a player-disjoint split is impossible there |

## 3. What a stroke study could draw on today (counts only; nothing was trained)

These are samples with a human contact frame. All are research-only footage.

| class | 9-class available | 6-class available |
|---|---|---|
| smash | 1,354 | 1,354 |
| drop | 905 | 905 |
| clear | 606 | 606 |
| drive | 868 | 868 |
| lift | 2,098 | excluded |
| net_shot | 2,875 | excluded |
| high_serve | 185 (human marks) | → serve |
| flick_serve | 85 | → serve |
| low_serve | **0** | → serve |
| net_kill | not a 9-class class | 93 |
| serve (undifferentiated BFMD) | not usable for subtypes | 833 → serve |

**Why Low Serve is 0.** ShuttleSet's human "short serve" stroke labels exist. Their contact frames on this project's copies, however, come from flight-onset corroboration, which is a refused contact source.

**The 6-class experiment would be BFMD-dominated.** Its `serve` class would mix 833 undifferentiated BFMD serves with 185 FineBadminton High Serves, so a source confound is built in. This is the same confound `reports/phase5d` measured.

## 4. Existing baselines (cited, not re-run)

- **Served checkpoint** `outputs/stroke_models/BFMD_offline_tcn.pt`:
  - 12 BFMD classes, 7 of the requested ones emittable;
  - **0.688 end-to-end accuracy on 16 gradeable contacts**, with a wide interval (`reports/end_to_end_stroke_report.md`).
- **Experimental bake-off** (`reports/STROKE_MODEL_BASELINE_REPORT.md`):
  - best unseen macro-F1 0.896 (MLP), on **one** video;
  - High Serve not evaluated (0 validation or test windows).
- **Pre-existing test failures** in the stroke modules are recorded by `scripts/contact_stroke_tests.py baseline`. They are listed in `CONTACT_STROKE_INTEGRATION_REPORT.md` and kept separate from this work.

## 5. What opens the gate

The contact items in `CONTACT_GROUND_TRUTH_READINESS.md` §7 must be met:

- two independent annotators plus an adjudicator;
- rights-cleared footage;
- a frozen contact test whose interval lower bounds clear precision ≥ 0.80 and recall ≥ 0.70.

Then the stroke study can run on the frozen 9-class taxonomy, with the 6-class experiment benchmarked separately, using:

- the existing `feature_builder` (104 features, 31-frame windows, validity masks preserved);
- `src/stroke/model.py`;
- a match-disjoint split, checked by `split_isolation`.
