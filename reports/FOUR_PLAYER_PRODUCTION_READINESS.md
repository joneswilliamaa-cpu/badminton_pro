# Four-player stroke classification: safe integration readiness

**Date:** 2026-10-26.

**Outcome:** an additive, versioned event contract (`doubles_stroke_event/4`, PROPOSED) with synthetic contract tests. It extends the existing `doubles_stroke_event/3` and does not replace it. Nothing emits v4. **Production classification is not enabled.** TRAINING_BLOCKED, INTEGRATED_DISABLED and LEGACY_ALL_OFF stand.

## 1. Initial state

| item | state |
|---|---|
| branch, HEAD | `main`, `bb4363a`; the working tree has the project's existing uncommitted changes (unrelated to this round) |
| model decisions | BST **NO-GO** (`reports/BST_PRODUCTION_COMPATIBILITY_AUDIT.md`); JVC **INCOMPATIBLE_OR_UNRESOLVED** (`reports/JVC_MODEL_COMPATIBILITY_AUDIT.md`); existing classifier: baseline candidate only (rights and evaluation data unresolved) |
| regression record | `s2audit22_RUN_20261026T095250` (VALID_PASS, 73 modules, 3,261 passed, 4 pre-existing failures), verified equal to the live `test_results.json` |
| flags | `config/doubles_stroke_classification.json`, `config/four_player_stroke_adapter.json` and `config/bst_stroke_classifier.json` all `enabled: false`; rollout LEGACY_ALL_OFF |
| conflicts with the brief | none found |

## 2. Architecture and integration points (existing)

```text
perception records -> contact detection (anchors) -> doubles attribution (frozen;
track + court half, UNCALIBRATED_RULE_SCORE) -> identity stage (stable match-local players)
-> stroke classification (backend; none permitted today) -> doubles_stroke_event/3
(src/stroke_doubles/contract.event, emitted by src/stroke_doubles/pipeline.py, frozen)
```

- **The v3 event already separates** hit detection, hitter attribution, classification and validation. Its `track_id` is documented as a tracker number, never a person. Confidence exists only from a real classifier output, typed `uncalibrated`. `validated_stroke_event` is always false, and `production_taxonomy_label` is always null.
- **A future compatible classifier** would plug in as a pipeline backend, receive one attributed hitter's validated feature window, and return status, label or abstention, scores and model provenance.
- **The identity stage**, not the classifier, would supply P1–P4.

## 3. Contract decision: reuse v3, add a proposed additive v4

A separate `stroke_event/2` would duplicate the existing contract. Against the brief, v3 lacked five things:

1. a stable player identity from the identity stage;
2. explicit score semantics with a declared class order;
3. a taxonomy status;
4. unresolved-label handling;
5. training eligibility and validation status.

These were added as **`doubles_stroke_event/4`** in the same module (`src/stroke_doubles/contract.py`):

- `extend_to_v4(v3, …)` builds a v4 record **from a valid v3 record**, copying every v3 field unchanged.
- `validate_v4` checks every rule below.
- `to_v3` returns exactly the original v3 record, for backward compatibility.
- `event()` and the frozen pipeline are **unchanged**. They still emit v3, and nothing emits v4.

## 4. Fields and rules (v4 adds to v3)

| field | allowed values and nullability | rules |
|---|---|---|
| `player_identity` | `{player_id: P1–P4 or null, source: "IDENTITY_STAGE" or null, status: RESOLVED / UNRESOLVED / NOT_RUN}` | A `player_id` needs: source = identity stage, status RESOLVED, and a candidate hitter (`hitter_attribution_status` = `candidate`). It is never copied from `track_id`. RESOLVED without a `player_id` is invalid. |
| `score_semantics` | `{kind: softmax_uncalibrated / logits / similarity / none, class_order: list or null}` | Logits are never a confidence. Similarity or none means no confidence. Confidence must lie in [0, 1]. Any score or confidence requires a class order. Every score key must be in the order. `kind: none` means no scores. |
| `stroke_label` (v3) | a label or null | must be in the class order; never a known-unresolved label (`return_of_serve`, `push`, `rush`, `block`, `net_kill`); null exactly when not `classified` |
| `unresolved_label` | a source label or null | kept verbatim for abstentions; never together with a `stroke_label` |
| `taxonomy_status` | `DRAFT_NOT_APPROVED` / `APPROVED` / null | the seven draft labels stay draft; `production_taxonomy_label` stays null |
| `training_eligibility` | `{eligible: false, reasons: ["MODEL_OUTPUT_IS_NEVER_A_TRAINING_LABEL"]}` | a model event is **never** training data; eligibility only ever comes from human-reviewed annotation exports and the existing gates |
| `provenance` | `{checkpoint_status: VERIFIED_AGAINST_TRUSTED_SHA256 / NOT_LOADED / NOT_APPLICABLE, validation_status: "UNVALIDATED"}` | `classified` requires a verified checkpoint; verified requires a 64-hex `checkpoint_sha256`; a malformed sha is invalid; validation status is always UNVALIDATED |

**Compatibility.** A v3 consumer reading a v4 record through `to_v3` sees the identical record. v4 is additive under a new schema name, and no existing consumer or output path changed.

## 5. Synthetic contract tests

In `tests/test_doubles_stroke_classification.py`, which is already registered with the isolation scans; no test was weakened. They start from a real v3 event built by the existing pipeline on its synthetic fixtures.

| test | covers |
|---|---|
| 36 | valid extension; JSON round-trip; `to_v3` identical to v3 (backward compatibility); schema-version checks both ways; malformed records rejected (fail closed) |
| 37 | identity only from the identity stage: invalid ids, wrong source, unresolved status, unknown hitter, id copied from the track, RESOLVED without id, bad status. A classifier rewriting the identity is caught. The extension never changes hitter, track, side or stroke. |
| 38 | valid prediction with a verified checkpoint; refused without one; malformed or absent sha; label outside the class order; unresolved label as a stroke; unresolved label alongside a stroke; invalid taxonomy status; label and status disagreeing; an explicit abstention keeping the unresolved source label |
| 39 | score semantics: logits as confidence; similarity as confidence; out-of-range confidence; unknown kind; scores without an order; a score outside the order; logits allowed as scores only |
| 40 | model events never training-eligible (all tamper forms); validation status enforced; every v4 field required; **no production code emits or reads v4**; the doubles and BST classifier configs disabled (the four-player adapter's switch is asserted off by that adapter's own suite; see §8); rollout LEGACY_ALL_OFF; the pipeline still emits v3 |

| check | result |
|---|---|
| doubles suite | **40/40** (35 existing + 5 new) |
| four-player adapter, BST, event adapter, research, S², training-readiness suites (rerun after the §8 fix, under the guard) | 18, 36, 17, 18, 18, 15 passed |
| v4 mutants (in memory, against tests 36–40) | **13/13 killed** |
| restricted-video guard | **0** attempts |

These tests show the **software contract** is enforced. They are not evidence of any model's accuracy.

## 6. Rights and data readiness

| prerequisite | status |
|---|---|
| written permission for the intended model or checkpoint use | **missing**: existing checkpoint licence `UNRESOLVED`; BST and JVC weights have no terms |
| rights decision for models trained on BWF broadcast footage | **missing** (`reports/BFMD_CHECKPOINT_RESEARCH_USE_REVIEW.md`) |
| approved stroke taxonomy and label mapping | **missing**: draft only. `return_of_serve`, push, rush, block and net_kill are unresolved. |
| eligible four-player labelled events | **0**: no real annotation store; S² 0 eligible (`reports/S2_DOUBLES_AUDIT_AND_ELIGIBILITY_20261026.md`) |
| independent match-level evaluation groups | **insufficient** (S² has 2; BFMD doubles consumed and rights-blocked) |
| training eligibility and split-integrity checks | in place (training readiness gate, S² eligibility manifest, export partitions); all report blocked |

No permission, rights, consent, approval, label or freeze record was created. Local videos were not counted as eligible.

## 7. Protected files and production flags

| item | changed? |
|---|---|
| frozen files (15) and `verify_freeze` | no |
| fingerprinted files and external-validation manifest | no |
| production flags and rollout | no (all off) |
| attribution and evaluation logic | no |
| `contract.event()` and the v3 output | no (v4 code appended only) |

## 8. Regression

Two guarded full runs (deny mode, every process under the restricted-video guard). Neither earlier ID is used as proof.

| run | result | guard | status |
|---|---|---|---|
| `contract23_RUN_20261026T205535` | exit 1; record check VALID_FAIL: 73/73 modules, 3,265 passed, 5 failed (4 pre-existing + 1 new) | 114 processes, 0 attempts | **INVALID**, not current |
| `contract24_RUN_20261026T222209` | exit 0; record check **VALID_PASS**: 73/73 modules, 0 incomplete, **3,266 passed, 4 failed**, 0 new failures vs baseline, 0 contact-suite failures; release gate `regression_tests` PASS, release state INTEGRATED_DISABLED; known-invalid control FAILS as it must | 114 processes, **0 attempts** | **CURRENT_RUN** |

**Why contract23 failed.** The new test 40 listed the four-player adapter's config file by path. That path contains the adapter's module name, and the adapter's isolation test (its test 14) counts every file naming the adapter as a user, so it flagged the doubles test file. The fix removed that config from test 40's list; the adapter's own suite already asserts its switch is off. No exception list was added and no test was weakened. The failing run overwrote the live `test_results.json`, which was restored from the `s2audit22` copy before the rerun.

The 4 failures in `contract24` are the same pre-existing baseline failures as `s2audit22_RUN_20261026T095250` (verified equal). `contract24` adds exactly the 5 new tests (3,261 → 3,266). The live `test_results.json` equals the run's preserved copy (sha256 `4059be61…`).

## 9. Remaining blockers and owner decisions

1. Rights for any checkpoint's intended use, and the BWF-trained-model question.
2. An approved taxonomy and mapping rules, including `return_of_serve`, push, rush, block and net_kill.
3. Rights-cleared four-player footage with human-adjudicated labels.
4. At least 3 independent match groups.
5. **Review of `doubles_stroke_event/4`** before any component emits it.

## 10. Changes and rollback

Backups are in `outputs/stroke_classification/rollback/event_contract_v4_20261026/before/`.

| file | sha256 before → after |
|---|---|
| `src/stroke_doubles/contract.py` | `c982c41d…` → `628cf3ca…` (v4 section appended; LF kept) |
| `tests/test_doubles_stroke_classification.py` | `7927ccd3…` → `af3d59e1…` (tests 36–40 added, test 40 fixed after contract23; LF kept) |
| `reports/FOUR_PLAYER_PRODUCTION_READINESS.md` | new |

**Rollback:**

1. Copy both backups over their files.
2. Delete this report.
3. Write `s2audit22_RUN_20261026T095250` to `outputs/contact_stroke/regression_history/CURRENT_RUN`, and copy that run's `test_results.json` to `outputs/contact_stroke/test_results.json`.

`SNAPSHOT.json` and `ROLLBACK.md` in the rollback folder list the same steps and hashes.

## 11. Status

| item | status |
|---|---|
| audit | complete |
| contract | `doubles_stroke_event/4` **PROPOSED** (additive; not emitted) |
| synthetic tests | 40/40 doubles suite; mutants 13/13 (rerun after the fix) |
| rights | **unresolved** |
| evaluation | **blocked** |
| training | **TRAINING_BLOCKED** |
| production integration | **INTEGRATED_DISABLED**, LEGACY_ALL_OFF |
| files changed | `contract.py` (additive), the doubles test file, this report |
| restricted-data access | none (guard: 0 attempts) |
| regression | `contract24_RUN_20261026T222209` **VALID_PASS** (CURRENT_RUN); `contract23_RUN_20261026T205535` INVALID (§8) |
| rollback | §10 |
