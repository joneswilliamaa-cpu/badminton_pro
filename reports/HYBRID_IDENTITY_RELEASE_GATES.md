# Hybrid identity: release gates (23)

**NOT_READY_FOR_PRODUCTION: 15 PASS, 5 BLOCKED, 3 FAIL.** Every status is identical to the evaluation before this work.

- **Human validated:** NO.
- **Real users:** 0.
- **Independent final test:** none exists.

## How this was produced

`python scripts/hybrid_identity.py readiness` ran on 2026-10-09 with the current code (fingerprint `f22364dd…`). It wrote:

- `outputs/hybrid_identity/HYBRID_READINESS.json` (sha256 `62d1ea2b…`);
- `reports/HYBRID_IDENTITY_READINESS.md`.

The gate framework is the existing one: R01–R18 unchanged, R19–R23 from policy v4. Nothing was deleted, weakened, renamed or reinterpreted. The only code change to `readiness.py` adds a reported-only `DIMENSIONS` record per gate.

All gate evidence was regenerated with the current code:

| record | sha256 | regenerated | compared with the previous record |
|---|---|---|---|
| `test_results.json` | `9e24d323…` | 14:42 | 73/73 hybrid tests; 20 modules, 0 new failures |
| `hybrid_performance.json` | `5f1eb85c…` | 15:00 | within 0.1 s per session |
| `segment_regression.json` | `8fd080df…` | 15:06 | identical except runtimes and the config digest |
| `resolution/ablation.json` | `038e54b3…` | 15:15 | identical except runtimes and the config digest |
| `hybrid_benchmark.json` | `cd984a13…` | 15:23 | identical except runtimes, the config digest, the code fingerprint and one random statement id; shadow `decisions_sha256` identical on all 3 shadow clips |

The previous records are kept as `*_before_trial_stage.json`.

**The config digest changed because of the new keys only.** The configuration gained `instance: production` and a disabled `trial` section.

**`crossing_calibration.json` (R19) was not re-run.** It is label-free, pinned to the pre-registered code hashes, and its inputs are unchanged.

## The gates

**Abbreviations:**

- **Label source:** M = model-made; S = synthetic test data; H = human (none).
- **Users:** sim = simulated user; real = real user (none).
- **DEV:** the development and consumed-validation clips. Every clip is development footage (`HYBRID_IDENTITY_FINAL_SPLIT_AUDIT.md`).

| # | requirement | status | metric (n) | split | labels | users | action to change it | approver |
|---|---|---|---|---|---|---|---|---|
| R01 | automatic high-confidence identity works | **FAIL** | H1: AUTO precision 0.7632 on upload_85833c4c32 (the cross-cut split of one person into two identities counts as imprecision); H3 PASS | DEV | M | — | re-score on human GT; the cross-cut split is a real limitation of automatic identity, not a labelling artefact | owner |
| R02 | uncertain cases become NEEDS_CONFIRMATION | PASS | H2 + tests 02, 08 | DEV + synthetic | M + S | — | re-score on human GT | owner |
| R03 | no forced low-confidence assignments | PASS | H3 + tests 03, 04 | DEV + synthetic | M + S | — | re-score on human GT | owner |
| R04 | **same-team false-merge gate** | PASS | H4, H5: 0 same-team false merges on every labelled clip | DEV | **M** | — | re-score on human GT and on independent footage (R13); this PASS does not generalise | owner |
| R05 | camera-cut gate | PASS | H6 | DEV | M | — | re-score on human GT | owner |
| R06 | identity-segment transitions | PASS | test 10 | synthetic | S | — | — | — |
| R07 | **real-user confirmation tested** | **BLOCKED** | 0 real participants (`trial_analysis.json`) | trial items: development footage | none | **real: 0** | consent text approved, footage use confirmed, participants recruited, trial signed off (`HYBRID_IDENTITY_REAL_USER_TRIAL.md` §7) | owner |
| R08 | confirmation store immutable | PASS | test 19 | synthetic | S | — | — | — |
| R09 | user corrections work | PASS | tests 11, 12; benchmark correction final = clean run | synthetic + DEV | M + S | **sim** | real corrections in the trial | owner |
| R10 | gallery-poisoning protection | PASS | test 13; H10 | synthetic + DEV | M + S | sim | — | — |
| R11 | **blind human GT exists** | **BLOCKED** | GT readiness GROUND_TRUTH_NOT_READY; 0 sessions; registry has no identity scopes | none | **H required** | — | register 2 annotators + 1 adjudicator (+ admin) (`HYBRID_IDENTITY_HUMAN_GROUND_TRUTH.md` §6) | owner |
| R12 | final GT frozen and hashed | **BLOCKED** | 0 frozen sessions | none | H required | — | complete, adjudicate and freeze R11's sessions | adjudicator, owner |
| R13 | **final benchmark passes** | **BLOCKED** | not run | **no independent final test** (v4_test_compilation_900 shares source f274affa with dev) | H required | — | new source-independent doubles footage, labelled through R11/R12, scored once | owner |
| R14 | short-video performance | PASS | +1.31 s and +0.97 s on two 10 s videos (≤ 10 s) | one host | timing | — | approve the PROPOSED policy | owner |
| R15 | long-video performance | PASS | FPS drop 0.00358 on one 120 s video (≤ 0.01) | one host, one video | timing | — | approve the PROPOSED policy; measure on longer footage | owner |
| R16 | **rollback tested** | PASS | tests 21, 22; also executed at process level on 8502 (§ runtime below) | synthetic + live | S | — | — | — |
| R17 | shadow reproducible | PASS | H12; test 23; shadow `decisions_sha256` identical across regenerations | DEV + synthetic | M + S | — | — | — |
| R18 | full regression passes | PASS | 20 modules vs baseline: 0 new failures; hybrid 73/73 | existing suites | S | — | — | — |
| R19 | **calibration on held-out footage** | **BLOCKED** | 13 anchors in 221 doubles crossings; both folds: no threshold met the pre-registered rule | label-free, development groups | none (label-free) | — | ≥ 298 anchors, ≥ 30 teammate pairs (`HYBRID_IDENTITY_DOUBLES_CALIBRATION.md`) | owner (to enable) |
| R20 | **clean-clip automatic coverage ≥ 0.90 × policy v2** | **FAIL** | ratio 0.486 (compilation_560), **0.093 (ashith_1000)**, 1.0 (video5), **0.544 (acde)**, 0.618 (0e46) | DEV | M | — | calibrated evidence resolution (R19), or a policy change judged on independent footage; the v4 crossing guard trades automatic coverage for 0 merges | owner |
| R21 | **simulated confirmation recovers coverage (3 answers) with no merge, wrong identity or poisoning** | **FAIL** | ratio 1.128, 1.0, 1.0, **0.544 (acde)**, 1.0; 0 merges, 0 wrong, 0 poisoning | DEV | M | **sim** | fix the end-of-clip crossing (acde); then a REAL trial: a simulated user is the mechanism, never human performance | owner |
| R22 | rules off = policy v2 | PASS | identical on all 8 clips | DEV | equality | — | — | — |
| R23 | both known same-team merges stay handled | PASS | case 1 and case 2: UNRESOLVED (no identity covers both people) | DEV | M | — | re-check on human GT | owner |

## Explicit reassessments

- **R01:** still FAIL. It is the cross-cut split on the development clip (AUTO precision 0.7632). Nothing in this work changed automatic identity, by design.
- **R20, fragmentation:**
  - Still FAIL. The crossing guard keeps the 0-merge property by withholding automatic identity after unverified crossings.
  - On heldout_ashith_1000 only 9 % of policy v2's coverage remains automatic. On the same clip, 8,611 automatic observations are withheld and 68 identity segments are created by unverified crossings (`segment_regression.json`, `affected`).
  - This is the fragmentation cost. Only calibrated evidence (R19) or answers (R21) recover it.
- **R21:** still FAIL, on one clip:
  - acde's crossing X3-5@273-287 lies at the clip end, so no answer can recover the 0.456 of coverage lost after it;
  - every other clip recovers with ≤ 3 simulated answers.

  The trial includes that crossing as item i19. Simulated answers are never evidence of human performance.
- **Same-team false merges (R04, R23):** 0 on every labelled clip, and both known merges stay handled. This is measured **on model-made labels and development footage only**. It needs human GT and an independent final test before it can support a release.
- **GT completeness (R11, R12):** 0 %. The system works and its tests pass. The people do not exist in the registry.
- **Trial (R07):** built, isolated, verified, 0 participants. The blockers are the owner's consent and footage decisions.
- **Final-test independence (R13):** **NOT_INDEPENDENT.** The declared test shares a source video with the development clips. New footage is required.
- **Calibration (R19):** disabled by its own pre-registered rule. About 5.5 h of new doubles footage is needed.
- **Provider approval:** none approved. All three are licence-verified, not approved, and never measured on human labels (`HYBRID_IDENTITY_PROVIDER_EVALUATION.md`).
- **Runtime and rollback (R14–R16):** PASS against a policy that is still PROPOSED. Rollback was executed and observed at process level, not only in tests.

## Re-run on 2026-10-09 (second round)

No new valid evidence exists: no human labels, real participants, consented footage or approvals. The gates were re-run only to keep the record consistent with the current test suites.

- **Statuses:** all 23 identical (15 PASS, 5 BLOCKED, 3 FAIL); `HYBRID_READINESS.json` sha256 `b71f0aab…`.
- **R18:** now records 75/75 hybrid tests and 0 new failures in 20 modules.

No gate was weakened, and no model-made label was used as human ground truth.

## Result

The readiness guard keeps refusing the production rollout. `config/hybrid_identity.yaml` remains `enabled: false`, `rollout: off`, and `config/player_identity.yaml` remains `mode: legacy`.
