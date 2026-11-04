# Hybrid identity: production completion report

**For:** the project owner and reviewers.

**Decision: NOT READY FOR PRODUCTION. Production activation is not authorized.** Production stays on the legacy identity; the hybrid layer and every new cue are off. Gates: **15 PASS, 5 BLOCKED, 3 FAIL** (`HYBRID_IDENTITY_RELEASE_GATE_RESULTS.md`).

The release round (below) is the latest work. The multi-cue round that preceded it follows from §1 and is kept as the record of that work.

## Release round (2026-10-09, safe-release brief)

**The goal** was to make release verifiable without building a replacement:

- a human-ground-truth workflow and an evaluation protocol;
- a dependency register;
- reproduced gate failures;
- a release-gate report;
- verified isolation and rollback.

**What is NOT different:** no gate changed status, and nothing was evaluated on human data, because none exists. What changed is that the path from human labels to a gate result is now built and tested end to end, and every remaining blocker is a named dependency with the evidence that would close it.

### R0.1 Verified state [MEASURED, 2026-10-09 22:35–22:46]

| check | result |
|---|---|
| production settings | `player_identity.mode` legacy; hybrid `enabled: false`, `rollout: off`; `crossing_resolution` off; `multi_cue` all off |
| config hashes, `event_identity` contract, legacy output digests, release gates, models vs the pre-work baseline (`outputs/hybrid_identity/multicue/baseline.json`, 19:05:59) | all **identical** (recomputed with `scripts/hybrid_multicue_baseline.py --out <temp>`) |
| isolation selftest (`hybrid_trial_isolation_check.py selftest`) | **PASS**: 419 protected files unchanged, legacy output identical, determinism control identical, RB1–RB5 pass |
| production stores | `outputs/hybrid_identity/` holds no store database (never enabled); the identity GT store `artifacts/identity_ground_truth/store/identity_gt.sqlite3` was last written 2026-10-08 22:26 and holds 0 sessions, 0 assignments, 0 adjudications, 0 GT versions |
| trial store | 8 participants, **all test principals** (`is_test=1`, one per selftest run, excluded from analysis); 0 real participants; 0 withdrawals |
| process-level rollback | rehearsed on 8502; see `HYBRID_IDENTITY_OPERATIONS_AND_ROLLBACK.md` §3 |
| git | HEAD `bb4363a` unchanged; nothing committed or deployed |

### R0.2 What was built

| item | where | tests |
|---|---|---|
| evaluation dataset builder: only frozen, hash-verified, adjudicated sessions; model labels refused; record validation (duplicates, ranges, overlaps, gaps, vocabulary, video, provenance, completeness); three distinct people; text truth with explicit UNREADABLE / NOT_PRESENT / NOT_VISIBLE; splits; authorization recorded apart from correctness; fingerprint, written once | `src/identity_gt/eval_dataset.py` | GT workflow 1–4 |
| human-eval metrics with k / n and Wilson 95 % intervals: identity (coverage, abstention, precision, false merges, false splits), crossings, cut links, text by condition | `src/identity/hybrid/human_eval.py` | 5, 6 |
| evaluation protocol: frozen configuration, append-only final-test log, one configuration per final test, pinned sources; modes legacy / shadow / assisted / automatic reported separately | `scripts/hybrid_human_eval.py` | 7, 8 |
| OCR provider validation against human text truth; refuses unapproved providers; zero errors reported with an upper bound, never as "error-free" | `scripts/hybrid_ocr_provider_validation.py` | 9 |
| dependency register D1–D10 | `scripts/hybrid_dependency_register.py` → `outputs/hybrid_identity/release/dependency_register.json` | — |
| reproduced gate failures with video sha256, frames and segments | `scripts/hybrid_gate_failure_audit.py` → `outputs/hybrid_identity/gate_failures/gate_failures.json` | — |
| release-gate report, machine- and human-readable | `scripts/hybrid_release_report.py` → `RELEASE_GATE_RESULTS.json`, `HYBRID_IDENTITY_RELEASE_GATE_RESULTS.md` | — |
| fusion audit: `fusion_rules_version`; a user verdict that disagrees with a cue proposal wins and is recorded in `user_cue_conflicts` with status REVIEW; per-decision `evidence_crops` (sha256 + bbox, no images), `correlated_evidence_groups`, `review_required` | `cues/fusion.py`, `resolver.py`, `cues/diagnostics.py` | multi-cue 17 |
| diagnostics page shows read names and numbers only as tokens (`player_name#fd10b3`); user–cue conflict table | `streamlit_app/dashboard/views/identity_diagnostics.py` | multi-cue 18; live check below |
| test isolation fix: the serve-annotation tests swapped a fake ACTIVE reviewer into the **real** `config/reviewer_registry.json` and restored it afterwards; they now swap the path to a temporary file | `tests/test_serve_annotation_gate.py` | 20/20 before and after |

### R0.3 Gate failures, investigated without gaming them

The full records are in `gate_failures.json`.

- **R01 (AUTO precision 0.7632 on upload_85833c4c32):**
  - **It is a false split, not a wrong-person merge.** False merges: 0.
  - **What happened:** one labelled person (BEARD) carries two automatic identities, P7 (frames 1450–2542) and P8 (3256–3599). The two halves sit on opposite sides of 7 camera cuts (2543 … 3230). Under one-to-one mapping, P8's observations count as false positives.
  - **Why the cues cannot help:** BEARD has no printed name, so the multi-cue layer has nothing to link the halves with.
  - **What a fix requires:** a validated cut-link rule on human-labelled, independent footage. Relaxing the threshold would not be a fix.
- **R20 (clean-clip coverage):**
  - **Text coverage:** in 104 of 107 crossings on the failing clips, text is readable on at most one side. Text never reaches all four sides.
  - **The labels:** most crossings are UNKNOWN even in the model-made labels.
  - **Coverage is withheld by design.** Forcing it would violate non-negotiable 11.
- **R21 (acde assisted recovery):**
  - **Timing:** the crossing ends 12 frames before the clip does.
  - **Simulated user:** it answers from labels that cannot tell the two people apart there (track 3 has no label on either side), so it says NOT_SURE.
  - **What could settle it:** only a real participant's answer (trial item i19).
- **Not independent:** `heldout_compilation_560` (frames 16800–22199) and `upload_85833c4c32` (frames 0–3599) are two ranges of one video file (sha256 `f274affa…`). Their failures are not two independent observations.

### R0.4 Dependency register (`dependency_register.json`; statuses computed from records, none granted here)

| id | dependency | status | blocks |
|---|---|---|---|
| D1 | four distinct authorized reviewers (2 annotators, 1 adjudicator, 1 admin) | PENDING (`team_formable: false`) | R11, R12, R13 |
| D2 | consent text approved by the owner (sha256 `1d7cf24f…`) | PENDING | R07 |
| D3 | rights and participants' consent for trial / GT footage | PENDING; video_1_kff_singapore and video_2_yonex_us_open REJECTED (LICENSE_BLOCKED) | R07, R11, R12 |
| D4 | independent, consented doubles footage | PENDING (intake NOT_STARTED; 0/30 teammate pairs); v4_test_compilation_900 REJECTED (not independent) | R13, R19 |
| D5 | frozen, adjudicated human identity GT | BLOCKED (on D1, D3) | R11–R13, and re-scoring R01, R20, R21 |
| D6 | real-user trial and sign-off | BLOCKED (on D2, D3) | R07, R21 |
| D7 | an approved OCR provider | PENDING (both LICENCE_VERIFIED_NOT_APPROVED) | activation of any text cue |
| D8 | verified match rosters | PENDING (none exist) | `fusion.require_roster` |
| D9 | owner decision on the performance policy | PENDING (R14 and R15 pass against a PROPOSED policy) | R14, R15 |
| D10 | production activation authorization | BLOCKED (readiness NOT_READY) | all |

`verified: []`: no dependency is verified.

### R0.5 Tests [MEASURED]

- `test_hybrid_identity.py` **75/75**, `test_hybrid_multi_cue.py` **18/18**, `test_hybrid_ground_truth_workflow.py` **9/9** (sandbox only).
- `scripts/hybrid_identity_tests.py`: 20 existing modules, **0 new failures**.
- `scripts/identity_gt_tests.py`: 15 modules, **0 new failures**, `test_identity_gt` 43/43.
- `tests/test_serve_annotation_gate.py` after the isolation fix: 20/20, the same as before.
- **Pre-existing failures** (identical in the baselines): `test_coach_dashboard::test_16`, `test_dashboard_pillars::test_44`, `test_interactive_dashboard::test_28`, `test_domain_review_ground_truth` status artefact, `test_project_annotation::test_01`, `test_49`.

### R0.6 Files changed in the release round

**New:**

- `src/identity_gt/eval_dataset.py`
- `src/identity/hybrid/human_eval.py`
- `src/tests/test_hybrid_ground_truth_workflow.py`
- `scripts/hybrid_gate_failure_audit.py`
- `scripts/hybrid_dependency_register.py`
- `scripts/hybrid_human_eval.py`
- `scripts/hybrid_ocr_provider_validation.py`
- `scripts/hybrid_release_report.py`
- `reports/HYBRID_IDENTITY_GROUND_TRUTH_WORKFLOW.md`
- `reports/HYBRID_IDENTITY_RELEASE_GATE_RESULTS.md` (generated)

**Modified:**

- `src/identity/hybrid/cues/fusion.py`
- `src/identity/hybrid/resolver.py` (`_multi_cue_report` only)
- `src/identity/hybrid/cues/diagnostics.py`
- `streamlit_app/dashboard/views/identity_diagnostics.py`
- `src/tests/test_hybrid_multi_cue.py` (tests 17, 18)
- `scripts/hybrid_identity_tests.py` (runs the new module)
- `tests/test_serve_annotation_gate.py` (registry isolation)
- `reports/HYBRID_IDENTITY_MULTI_CUE_EVALUATION.md`
- `reports/HYBRID_IDENTITY_OPERATIONS_AND_ROLLBACK.md`
- this report

**Regenerated outputs:**

- `outputs/hybrid_identity/HYBRID_READINESS.json` (status unchanged) and `reports/HYBRID_IDENTITY_READINESS.md`;
- `outputs/hybrid_identity/release/`;
- `outputs/hybrid_identity/gate_failures/`;
- `outputs/hybrid_identity/ocr_validation/` (both providers NOT_EVALUATED: unapproved, no dataset);
- `outputs/hybrid_identity_trial/isolation_check.json`.

**Not changed:**

- any production configuration, `config/unified_pipeline.yaml`, the frozen stroke artifacts;
- the `event_identity` contract;
- the 23-gate framework;
- the owner-decisions file, which is still empty.

**Not run:** `hybrid_human_eval.py freeze-config` on real outputs. The evaluation configuration is frozen only when there is human data to evaluate.

### R0.7 Commands

```
python scripts/hybrid_gate_failure_audit.py
python scripts/hybrid_dependency_register.py
python scripts/hybrid_ocr_provider_validation.py run --provider qwen3_vl_8b_ollama    # NOT_EVALUATED
python scripts/hybrid_ocr_provider_validation.py run --provider easyocr_en            # NOT_EVALUATED
python src/tests/test_hybrid_ground_truth_workflow.py
python scripts/hybrid_identity_tests.py
python scripts/identity_gt_tests.py
python scripts/hybrid_identity.py readiness
python scripts/hybrid_trial_isolation_check.py selftest
python scripts/hybrid_release_report.py
python scripts/hybrid_multicue_baseline.py --out <temp>     # compared with the pre-work baseline
python tests/test_serve_annotation_gate.py
```

### R0.8 Next action

The owner, not engineering, holds every next step:

1. **D1:** register four distinct people in `config/reviewer_registry.json`.
2. **D2 and D3:**
   - approve the consent text;
   - declare rights per source;
   - collect consent from the depicted players;
   - confirm footage use.
3. **D4:** collect independent doubles footage.
4. **D9:** record the performance-policy decision.

Then the GT team labels the 154-segment queue, the admin builds the dataset, `freeze-config` runs, and the gates are re-scored.

Every step is in `HYBRID_IDENTITY_OWNER_ACTION_CHECKLIST.md` and in each dependency's `evidence_required_to_close`.

---

# Multi-cue round (earlier, 2026-10-09)

This section is kept as the record of that round. Counts and the 8502 code fingerprint in it are as of that round; the release round above supersedes them.

**What was built:**

- jersey-number, printed-name and shoe-colour evidence;
- a match roster;
- evidence fusion;
- per-decision diagnostics and an engineering diagnostics page.

All of it sits inside the existing hybrid layer and reuses V6's providers and keyframe pass. It is tested on synthetic data and evaluated on development clips against model-made labels.

**What the evaluation found:** on that footage the cues decided nothing and harmed nothing. Text was never readable on all four sides of any of 130 crossings, so the failing gates R01, R20 and R21 are unchanged.

## 1. Implemented and tested

All tests below run on synthetic data.

| item | where | tests |
|---|---|---|
| match roster: stable ids, names, numbers (missing or duplicated), source, VERIFIED needing a verifier, sha256 version, append-only history | `src/identity/hybrid/cues/roster.py` | multi-cue 1 |
| jersey-number and printed-name evidence: provenance per read, independent-view consensus, conflicts, crossing guard, overlap guard, back-facing names, valid range, roster verification, never filled from the roster | `cues/text.py` | 2, 3, 4, 5 |
| shoe colour and appearance: left/right ankle regions, frame grey-world, floor removal, chroma distribution and dominant colours, quality reasons, supporting-only | `cues/shoes.py` | 6, 8 |
| keyframe pass: V6 selection, time-spread and crossing-aware read plan, one provider call per crop, budget, error and timeout as UNAVAILABLE, out-of-frame recorded, no raw crops | `cues/extract.py` | 10, 16 |
| provider gating: registry approval per purpose, local only, health check | `cues/extract.provider_for` | 13 |
| fusion: crossing proposals (CONTINUE/SWAP) only from text on all four sides; shared text refused; shoes support or contradict; roster requirement; cut-link proposals; possible-false-merge checks; gated application | `cues/fusion.py`, `resolver.py` (`cues=` argument, `_multi_cue`, `_resolutions`) | 7, 8, 9, 11 |
| user verdicts win over cue proposals; stale cue index refused | `resolver.py` | 11 |
| per-decision diagnostic record (the fields in brief section 9) without raw crops; telemetry free of read names | `cues/diagnostics.py` | 12 |
| engineering diagnostics page (read-only, hidden) | `streamlit_app/dashboard/views/identity_diagnostics.py`, `?section=identity_diagnostics` | 15; also observed live on 8502 |
| configuration: `multi_cue` section, every flag off; strict validation (≥ 2 views, roster required and calibration required outside benchmark runs) | `src/identity/hybrid/config.py` | 14 |
| production isolation: hook stays off; no cues → no change; production rules → identical decisions | — | 14, 11; evaluation `production_rules_change_nothing` on 6/6 clips; isolation selftest |

**Test results** (2026-10-09):

- `src/tests/test_hybrid_multi_cue.py`: **16/16**.
- `src/tests/test_hybrid_identity.py`: **75/75**.
- `scripts/hybrid_identity_tests.py`: 20 existing modules compared with the pre-change baseline, **0 new failures**.
- `scripts/identity_gt_tests.py`: 15 modules, **0 new failures**.

**Pre-existing failures**, identical in the baselines:

- `test_coach_dashboard::test_16`;
- `test_dashboard_pillars::test_44`;
- `test_interactive_dashboard::test_28`;
- `test_domain_review_ground_truth::test_the_status_artefact…`;
- `test_project_annotation::test_01`, `test_49`.

**One regression was caused and fixed during this work:**

- **What happened:** the first version of the diagnostics page used `st.json`, which `test_coach_dashboard::test_22_no_screen_dumps_raw_json` forbids.
- **The fix:** the page now renders the record as tables and text. The test was not touched.

**Defects found and fixed by tests:**

- **View grouping:** reads chained into one endless view. Views are now fixed windows.
- **A per-cue state bug:** a name-only read marked the number MEASURED.
- **Out-of-frame keyframes:** they were dropped silently and are now recorded NOT_VISIBLE.
- **White balance:** grey-world over the player's box, which a saturated shirt dominates, was replaced by grey-world over the whole frame.

## 2. Implemented, not evaluated on valid human ground truth

**Everything above.** The only evaluation is `HYBRID_IDENTITY_MULTI_CUE_EVALUATION.md`, which has these limits:

- model-made labels and development clips only;
- unapproved providers run for benchmarking;
- a simulated user.

**Its findings:**

- **Crossings:** 0 of 130 had text on all four sides, so no proposal was ever made.
- **Identity:** identity metrics are identical to tracking only in every arm, with 0 false merges.
- **Name reads:** Qwen3-VL read correctly 265 times and misread 152 times, with 0 false recognitions; EasyOCR managed 88 correct against 290 misreads.
- **Camera cuts:** 7 cut-link proposals (compilation clip), all consistent with the labels, and none already made by the resolver. This is a diagnostic signal, not applied.
- **Cost:** about 1.9 s per uncached Qwen read; about 1.2 ms per shoe keyframe.

## 3. Blocked by external resources or approvals

| needed | why | owner action |
|---|---|---|
| human-labelled identity data (GT team, 154-segment queue ready) | precision, recall, false-merge rate, calibration | `HYBRID_IDENTITY_OWNER_ACTION_CHECKLIST.md` O2–O4 |
| an approved text provider | text cues may run for identity only with registry approval | O8 (optional) |
| verified match rosters | text is identity evidence only through a verified roster (`require_roster`) | write `config/rosters/<match_id>.json` with VERIFIED entries |
| a fusion calibration on human labels | `apply_to_crossings` is refused without it | after the above |
| consented, independent doubles footage | final evaluation, and calibration of crossings | O6 |
| a real-user trial | user burden and correction rate | O1, O2, O5 |

## 4. Failed release gates

These are unchanged: `HYBRID_READINESS.json`, 15 PASS / 5 BLOCKED / 3 FAIL, re-run 2026-10-09T21:02.

| gate | state | investigated in this work |
|---|---|---|
| R01: automatic identity (AUTO precision 0.7632 on the development clip, a cross-cut split) | FAIL | 0 cut links on that clip (no name read on both sides of its cuts). On the compilation clip the cue proposes 7 correct cross-cut links, unapplied. A human-validated rule is needed before links act. |
| R20: clean-clip automatic coverage ≥ 0.90 × policy v2 | FAIL | Text never reaches all four sides of a crossing, even with crossing-aware reads, so cues recover no coverage. |
| R21: assisted recovery on acde (end-of-clip crossing) | FAIL | acde: 0 of 8 segments with a measured name, text on 0 sides; no change. |

The R01/R20/R21 clips are regression cases in the evaluation. With production rules, their decisions are byte-identical to before (`decisions_sha256`).

No gate was weakened, renamed or reinterpreted.

## 5. Production configuration changes

**None.** These files are byte-identical to the baseline taken before this work (`outputs/hybrid_identity/multicue/baseline.json`):

- `config/player_identity.yaml`, `config/hybrid_identity.yaml`, `config/hybrid_identity.trial.yaml`, `config/unified_pipeline.yaml`;
- the ReID and jersey registries, the reviewer registry and owner decisions;
- the rights and consent records.

The new `multi_cue` section exists only as code defaults, and every flag is off. The legacy identity output digests are identical. Nothing was committed or deployed.

## 6. Files

**New:**

- `src/identity/hybrid/cues/` (`__init__.py`, `common.py`, `roster.py`, `text.py`, `shoes.py`, `extract.py`, `fusion.py`, `diagnostics.py`);
- `src/tests/test_hybrid_multi_cue.py`;
- `scripts/hybrid_multicue_baseline.py`, `scripts/hybrid_multicue_eval.py`, `scripts/hybrid_multicue_diagnose.py`;
- `streamlit_app/dashboard/views/identity_diagnostics.py`;
- `reports/HYBRID_IDENTITY_MULTI_CUE_DESIGN.md`, `reports/HYBRID_IDENTITY_MULTI_CUE_EVALUATION.md`, this report.

**Modified:**

- `src/identity/hybrid/config.py`: the `multi_cue` defaults, `validate_multi_cue`, `multi_cue_config`.
- `src/identity/hybrid/resolver.py`: the optional `cues` argument, `_multi_cue`, `_multi_cue_report`, and an `mc` parameter on `_resolutions`. Without cues the behaviour is unchanged (75 tests).
- `streamlit_app/dashboard/app.py`, `streamlit_app/dashboard/components/navigation.py`: one hidden section.
- `scripts/hybrid_identity_tests.py`: runs the new test module.
- `reports/HYBRID_IDENTITY_OPERATIONS_AND_ROLLBACK.md`: §6 on multi-cue operations, monitoring and rollback.

**Artifacts** (in `outputs/hybrid_identity/multicue/`):

- `baseline.json`;
- `index/` and `index_v1_segment_plan/` (cue indexes; no images);
- `evaluation_{qwen,easyocr}.json` and `*_v1_segment_plan.json`;
- `diagnostics/*.json`, `diagnostics_page.png`;
- the logs.

## 7. Commands executed

```
python scripts/hybrid_multicue_baseline.py
python src/tests/test_hybrid_multi_cue.py
python scripts/hybrid_multicue_eval.py extract  --provider easyocr | qwen    # twice: v1 and the crossing-aware v2
python scripts/hybrid_multicue_eval.py evaluate --provider easyocr | qwen
python scripts/hybrid_multicue_diagnose.py --clip heldout_compilation_560 --provider qwen
python scripts/hybrid_multicue_diagnose.py --clip upload_85833c4c32 --provider qwen
python scripts/hybrid_identity_tests.py
python scripts/identity_gt_tests.py
python scripts/hybrid_trial_isolation_check.py selftest      # PASS, 410 protected files, legacy identical
python scripts/hybrid_identity.py readiness                  # NOT_READY_FOR_PRODUCTION, 15/5/3
```

**Port 8502:** restarted on the trial configuration, so the running code matches disk. The study caption shows code `11953735`, which equals the fingerprint on disk, and `?section=identity_diagnostics` renders.

## 8. Remaining blockers before any rollout

All 23 gates must pass on valid evidence, which needs the owner actions in §3. Then the owner's explicit approval is required.

Activating any cue for identity additionally needs:

- an approved provider;
- verified rosters;
- a fusion rule calibrated and validated on human-labelled, independent footage.
