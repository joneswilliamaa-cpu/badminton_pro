# Stroke classification: evaluation plan and results (Phase G)

**For:** the project owner, and whoever runs the independent evaluation.

**Date:** 2026-10-11.

**Status: `BLOCKED`.**

- **What exists:** a reproducible nine-class harness, and a frozen protocol.
- **What does not exist:**
  - a candidate model (no nine-class checkpoint);
  - any nine-class ground truth that may be scored.
- **What that means:**
  - no baseline-versus-candidate comparison was possible, and none is claimed;
  - the independent run refuses to start.
- **Latest round (annotation authorisation):** the minimum requirements are now a proposed, machine-readable policy. The gate enforces it only once you approve it (§3.1); today it is not approved.

## 1. The harness (`stroke_evaluation_harness/1`)

**Files:**

- `src/stroke_temporal/evaluation.py`
- `scripts/stroke_evaluation_harness.py`, with commands `freeze`, `baseline` and `final`

**The frozen protocol:** `outputs/stroke_classification/evaluation_protocol.json`.

- `protocol_sha256 6a934c80c9408666…`, frozen 2026-10-11 09:39.
- A second `freeze` refuses any change.

| item | frozen definition |
|---|---|
| classes | the nine, in the authoritative order (`production_9_class_v1`; mapping sha `d1e90ea48ba8cc4b…`) |
| scored item | **one contact event**. Truth is one of the nine. Review states (`UNCERTAIN`, `NOT_A_STROKE`, `AMBIGUOUS`) and missing truth are excluded and counted |
| event association | `ONE_STROKE_PER_CONTACT_EVENT`, by contact-event id. When only times exist: one-to-one nearest within ±166.7 ms |
| abstention | `ABSTAINED`, `REJECTED_INPUT` and `ERROR` count as **ABSTAIN**: a miss for recall and accuracy, excluded from precision and from selective accuracy |
| baseline (served 12-class) | scored **by name only**. Seven names match (smash, drop, clear, drive, lift, net_shot, flick_serve); block, push, press, net_kill and serve are `OUTSIDE_TAXONOMY` predictions, always wrong. Nothing is remapped |
| primary metric | **macro-F1 over the classes with truth support**. All-nine macro-F1 is `NOT_MEASURABLE` while any class has no support: an absent class is never scored as 0 or 1 |
| also reported | per-class precision / recall / F1 / support; the 9 × (9 + ABSTAIN + OUTSIDE) confusion matrix; class imbalance; abstention rate; selective accuracy; overall accuracy (**supplementary only**); a low-support flag below 30 (a flag, never a gate) |
| strata | **verified vs provisional contacts, reported separately**; per group (match or source); per recording condition |
| intervals | whole-group cluster bootstrap, 10,000 resamples, seed 20261011, 95 %. With fewer than 2 groups, **no interval** is reported |
| calibration | only for probabilities asserted to be calibrated. Today it reports `NOT_EVALUATED` |
| comparison | paired by item id; the macro-F1 difference is cluster-bootstrapped |

**Tested:** `tests/test_stroke_classification_hardening.py` test 11 checks each definition above on constructed items, including:

- missing classes;
- abstention;
- outside-taxonomy predictions;
- excluded review states;
- a single group (no interval);
- strata and the paired difference.

## 2. Results

### 2.1 Independent evaluation: NOT RUN

`python -X utf8 scripts/stroke_evaluation_harness.py final` → exit 2, `BLOCKED`.

**The runner lists every missing requirement** (readiness round), not just the first:

| reason | what is missing |
|---|---|
| `NO_CANDIDATE_NINE_CLASS_CHECKPOINT` | `config/stroke_classification.json` names no checkpoint. A named one must also pass `verify_payload`, or it is `CANDIDATE_CHECKPOINT_REFUSED` |
| `NO_FROZEN_NINE_CLASS_EVALUATION_MANIFEST` | `outputs/stroke_classification/evaluation_manifest.json` |
| `NO_AUTHORISED_EVALUATION_DATA` | the manifest's videos must pass the per-video data gate for evaluation use, and all be HELDOUT |
| `NO_GROUND_TRUTH_LABELS` | the manifest must name an adjudicated label store (`ground_truth_store_sha256`) |
| `NO_APPROVED_ACCEPTANCE_CRITERIA`, `NO_HELDOUT_FREEZE:…` | **since 2026-10-12:** a held-out freeze approval (`config/stroke_heldout_freeze.approvals.jsonl`) binding the exact bytes of `config/stroke_acceptance_criteria.proposed.json` and the requirements policy |
| `HELDOUT_LABELLED_BEFORE_FREEZE` | any label of a held-out video recorded before that freeze |
| `NO_OWNER_AUTHORISATION_TO_CONSUME_THE_HELD_OUT_SET` | **since 2026-10-12:** a governed approval (`config/stroke_evaluation_authorisation.approvals.jsonl`, `authorise-evaluation`) of the exact evaluation-manifest bytes |

**Until 2026-10-12** these last two accepted any JSON file carrying `approved_by` and `approved_at`, which anyone could write. Such files now count for nothing (readiness test 14).

**Every refusal and every future result carries this provenance** (today's values):

| hash | value |
|---|---|
| evaluation method (frozen protocol) | `6a934c80c9408666…`, **unchanged** (a second `freeze` confirms it) |
| feature contract | `stroke_temporal_features/1`, feature-name list sha256 `78eca6a9cb694cba…`, 31 × 104 |
| class mapping | `d1e90ea48ba8cc4b…` |
| checkpoint / evaluation manifest / criteria / authorisation | none exist (`null`) |

**Tested:** `tests/test_stroke_readiness_gates.py` test 14 checks each reason and the provenance. Recording approved criteria removes only that reason; the checkpoint refusal remains.

**Consumed footage can never be the held-out set.** The per-video gate FAILs any video whose bytes appear in the content-hash index with a consumed-final-test use, and any HELDOUT video with any prior use.

### 2.2 Candidate model: none

- **No nine-class checkpoint exists,** so the candidate path returns `ABSTAINED` / `MODEL_UNTRAINED_NO_NINE_CLASS_CHECKPOINT` for every contact. That was verified on stored analyses and on a fresh upload.
- **No candidate metric can exist.** An untrained head is never run to produce scores.

### 2.3 Baseline: what the served model recorded about itself (development only)

`python -X utf8 scripts/stroke_evaluation_harness.py baseline` → `outputs/stroke_classification/baseline_recorded.json`.

- **What it reads:** the served checkpoint's own stored validation figures, loaded with `weights_only=True`. Nothing is re-run.
- **What the figures cover:** BFMD's validation split, in the 12-class space, labelled by a single research annotator. **Not independent, not nine-class, and never a release metric.**
- **Overall:** accuracy 0.679 and macro-F1 0.600 (12-class, 1,758 windows); `test_read_during_training: false`.

| class (shared name) | support | precision | recall | F1 |
|---|---|---|---|---|
| smash | 196 | 0.773 | 0.765 | 0.769 |
| drop | 124 | 0.425 | 0.524 | 0.469 |
| clear | 79 | 0.619 | 0.329 | 0.430 |
| drive | 148 | 0.419 | 0.331 | 0.370 |
| lift | 317 | 0.882 | 0.798 | 0.838 |
| net_shot | 573 | 0.848 | 0.740 | 0.790 |
| flick_serve | **1** | 1.000 | 1.000 | 1.000, **meaningless with 1 example** |
| high_serve / low_serve | — | — | — | **cannot be emitted** |

**What this shows:**

- Even in its own domain, the baseline is weak on drop, clear and drive (F1 0.37–0.47).
- It can produce at most 7 of the 9 classes.
- Its training domain (BFMD annotations) differs from live perception: the Phase 5D finding.

## 3. Proposed acceptance criteria (PROPOSED, not authorised)

**No stroke acceptance criteria exist in the project.** The brief does not set any.

**What is needed:** your choice, recorded before any held-out run.

**A starting point, for your decision only:**

| criterion | proposal | reason |
|---|---|---|
| coverage | all nine classes with at least 30 held-out examples each, from at least 10 sessions | otherwise all-nine macro-F1 is `NOT_MEASURABLE` |
| primary | lower 95 % bound of macro-F1 above the baseline's on the same items (paired) | a candidate must beat what is served |
| per class | no class with recall lower bound below a floor you set | stops a model that ignores serves from passing on the six frequent classes |
| abstention | a ceiling you set, reported with selective accuracy | so a model cannot pass by refusing |
| strata | verified and provisional contacts reported separately; singles and doubles each documented | contact detection is not validated |
| calibration | no probability is shown as calibrated without a calibration evaluation | — |

### 3.1 Proposed minimum requirements (PROPOSED, for your approval; enforced only once approved)

**The proposal is now a machine-readable policy:** `config/stroke_training_requirements.proposed.json`.

- policy version `nine_class_training_requirements/1`, sha256 **`d77fc42b…`** (was `902471df…` before the agreement calculation and the freeze were written into it on 2026-10-12);
- status `PROPOSED_NOT_APPROVED`.

**How it becomes binding:**

1. A person holding `STROKE_REQUIREMENTS_APPROVE` reviews it, then runs `python -X utf8 scripts/stroke_annotation_governance.py approve-requirements --approver ID --reference REF --confirm`.
   - That appends an approval of **this policy version and these exact bytes** to `config/stroke_training_requirements.approvals.jsonl`.
   - Who can hold the permission: `STROKE_ANNOTATION_GOVERNANCE.md`.
2. **From then on the pre-training gate enforces it** and records its sha256 in the gate's provenance and in every dataset manifest.

**The rules around it:**

- **An edit after approval** makes the approval `STALE`, and the whole policy stops counting until it is re-approved.
- **So does revoking the approver.**
- **A manifest built under an older policy** is refused as `MANIFEST_STALE`.
- **Unapproved means `BLOCKED`.** Without an approved policy, `label_quality` and `class_coverage` report `NO_APPROVED_REQUIREMENTS`. No default minimum is ever substituted, and none was activated silently.

**What the gate enforces, clause by clause** (governance test 16):

| clause | proposal | enforced as |
|---|---|---|
| `class_minimums` TRAIN / DEV / HELDOUT, all nine | 500 / 60 / 150 | resolved labels per class per partition (counts only, no prediction read) → `class_coverage` FAIL `CLASSES_BELOW_APPROVED_MINIMUM` |
| `minimum_independent_sessions` HELDOUT | 10 | distinct `session_id` among HELDOUT videos → `TOO_FEW_INDEPENDENT_SESSIONS` |
| `agreement.minimum_pass_agreement`, on `agreement.partition` | 0.80 on **DEV** | pass-1 = pass-2 rate on the DEV events only → `label_quality` FAIL. The new `partition` key makes "measured on DEV" machine-checkable |
| adjudication: every disagreement; 0 pending; the adjudicator differs from both annotators | — | the annotation store's rules, plus the gate's `labels` check (unresolved → BLOCKED) |
| partitioning: groups disjoint; no prior HELDOUT use; no consumed final-test footage | — | `partitions`, `duplicates_and_leakage`, the per-video `prior_use` (FAIL) |
| `serve_rule`: serves never relaxed | the same minimums | the proposal's own numbers (governance test 18 asserts the serve minimums equal the others) |
| "acceptance criteria and minimums frozen **before any HELDOUT labelling**" (owner decision, 2026-10-12) | an approval record | **procedural, so it rests on an explicit approval record:** `freeze-heldout` (`heldout_freeze.py`) binds both documents' bytes. The store refuses held-out labels before it (when told which videos are HELDOUT). The manifest builder, the training gate (`heldout_freeze`) and the evaluation runner FAIL any held-out label timestamped before it, and a later edit of either document makes it `STALE`. **It cannot be verified from label counts,** and the timestamps come from local clocks, so the record itself is the primary evidence |

**Not inspected:** no final-test or held-out performance. None exists, and none was read to choose any number. The numbers come from the reasoning below.

**Proposals, with their reasoning:**

| quantity | proposal | reasoning |
|---|---|---|
| training: per class, in TRAIN | **≥ 500** resolved labels | the served 12-class model learned from 606–2,875 per shared class. Below a few hundred, per-class F1 on BFMD was already weak (clear 0.43 at 606) |
| development: per class, in DEV | ≥ 60 | enough to choose an abstention threshold without spending the held-out set |
| held-out evaluation: per class | **≥ 150**, from ≥ 10 independent sessions | a per-class recall interval narrower than about ±0.1 under match clustering. Fewer sessions widens it more than fewer examples |
| serve classes | the same minimums | at most one serve per rally, so serves need the most footage. They are never relaxed, because relaxing them is how a seven-class model passes as nine |
| annotation agreement | pass 1 = pass 2 on **≥ 80 %** of events, measured on DEV before HELDOUT labelling | below that, the definitions (not the annotators) need revision |

**These are proposals only.** None was fitted to any data; there is no data to fit them to.

**Settled by the owner (2026-10-12): 150 held-out labels per class, from at least 10 sessions.**

- 500 training and 60 development labels per class.
- At least 80 % agreement, measured on DEV.
- The 30 in §3's coverage row is only the floor below which macro-F1 is `NOT_MEASURABLE`. The proposed criteria file uses 150.

**These stay proposals until approved:** nothing was activated silently, and the gate reports `NO_APPROVED_REQUIREMENTS` until the approval record exists.

### 3.2 How agreement is calculated (recorded in the policy, enforced as recorded)

| item | rule |
|---|---|
| method id | `pass_token_equality/1`. The gate FAILs an approved policy naming any method it does not implement |
| statistic | observed (raw) percent agreement; no chance correction |
| unit of comparison | one contact event = (video content sha256, contact frame). The latest non-superseded pass-1 record against the latest non-superseded pass-2 record; adjudication never enters the comparison |
| match rule | same class, or same canonical review state. For `UNCERTAIN`, the `between` sets must be equal as sets. Input terms (UNKNOWN, AMBIGUOUS, UNLABELABLE, REVIEW_REQUIRED) are compared after mapping |
| uncertain labels | stay in the rate: `UNCERTAIN` against a class, or with a different `between` set, is a disagreement; both `INSUFFICIENT_EVIDENCE`, or both `NOT_A_STROKE`, is an agreement. The rate over events where both passes named a class is reported alongside, **for information only** |
| denominator | DEV events (contacts listed by DEV candidates) with both passes. An event missing a pass is outside the rate, and separately blocks training |
| formula | agreement = DEV events whose two passes agree / DEV events with both passes |
| minimum | 0.80 |

**Tested:** governance tests 16 and 24, with each rule exercised on a synthetic store.

### 3.3 The proposed acceptance criteria (`stroke_acceptance_criteria/2`, strictly validated)

**`config/stroke_acceptance_criteria.proposed.json`** (`49422434...`, version `nine_class_acceptance_criteria/2`; `fcc01c52...` before 2026-10-12). It defines everything an evaluation needs:

| section | defines | hard gate |
|---|---|---|
| `evaluation_set` | HELDOUT only; frozen before any held-out label; never used for training, tuning, thresholds or model selection; consumed once under an authorisation of the exact manifest; groups disjoint; no previously consumed footage. **150 per class and 10 independent sessions**; every class must reach it, or the evaluation is NOT_MEASURABLE and FAILS. DEV results are never reported as generalisation | yes |
| `uncertain_and_unlabelable` | held-out events whose **final** label is a review state (including mapped UNKNOWN / AMBIGUOUS / UNLABELABLE / REVIEW_REQUIRED) are excluded from recall and from the abstention denominator, and reported separately; never relabelled | - |
| `per_class_recall` | per class: correct predictions of c / events labelled c. **An abstention counts as not correct.** Statistic: lower bound of a 95 % match-clustered bootstrap. **`floor`: the owner's decision** | **yes** |
| `abstention_rate` | abstentions / class-labelled held-out events, reported with reasons and selective accuracy. **`ceiling`: the owner's decision** | **yes** |
| `primary` | paired macro-F1 lower bound above the served model's, on the same items | yes |
| `strata`, `calibration` | reported, not gated | no |
| `failure_conditions` | each of the above, plus labels before the freeze, a missing / stale / invalid manifest, freeze or authorisation, and **any criterion changed after held-out results were seen**, which requires a new evaluation set and protocol | - |

**Strict validation** (`src/stroke_temporal/acceptance_criteria.py`, production-readiness tests 03-06) rejects:

- a missing section or definition;
- an owner value that is unset, non-numeric, NaN, boolean or out of range (floor in (0, 1), ceiling in [0, 1));
- a recall or abstention gate that is not a hard gate;
- a hard gate naming an undefined section;
- held-out coverage that **contradicts the data-minimums policy**.

**Today the only problems are the two owner decisions:**

- `OWNER_DECISION_MISSING:per_class_recall.floor`;
- `OWNER_DECISION_MISSING:abstention_rate.ceiling`.

`freeze-heldout` refuses, and the evaluation runner reports `ACCEPTANCE_CRITERIA_INVALID:...`.

**States are never inferred from one another:**

| state | means |
|---|---|
| PROPOSED | problems remain |
| VALID | no problems; still not approved |
| FROZEN | a freeze record binds these bytes |

A document that says `status: APPROVED` and names an approver is still only `VALID` (production-readiness test 05).

**How you record your two values** (an owner act; the agent never runs it):

```text
python -X utf8 scripts/stroke_annotation_governance.py set-acceptance-values --recall-floor F \
    --abstention-ceiling C --criteria-version V --authorised-by PROJECT_OWNER --reference REF --confirm
python -X utf8 scripts/stroke_annotation_governance.py criteria-check        # VALID?
python -X utf8 scripts/stroke_annotation_governance.py freeze-heldout --approver ID --reference REF --confirm
```

The first command:

- refuses anyone but `PROJECT_OWNER`;
- refuses a missing reference;
- refuses values that do not validate;
- refuses criteria already frozen.

It records the reference and the previous file hash. **Recording is not approval:** the freeze approves.

## 4. Sequence to an independent result

1. **The data plan** (`STROKE_DATA_AND_TRAINING_READINESS.md` §4).
2. **A nine-class evaluation manifest:** sessions, groups, hashes, labels and their adjudication, frozen at `outputs/stroke_classification/evaluation_manifest.json`.
3. **Your authorisation, all as governed approval records:**
   - approve the minimums (`approve-requirements`);
   - set the two open criteria, then **freeze** criteria and minimums together (`freeze-heldout`) **before any held-out label exists**;
   - approve consuming the held-out set once (`authorise-evaluation`).
4. **Train and choose thresholds on TRAIN / DEV only.**
5. **Run `final` once.** Report the baseline and candidate on the same items, split by contact verification.
