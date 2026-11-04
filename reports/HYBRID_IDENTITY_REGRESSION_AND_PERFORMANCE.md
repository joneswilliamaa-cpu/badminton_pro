# Hybrid identity: regression, correctness and performance

**Summary [MEASURED, 2026-10-09]:**

- **Hybrid tests:** 73 of 73 pass.
- **Existing tests:** 20 existing identity and dashboard modules show **0 new failures** against the baseline recorded before any hybrid change.
- **Isolation and rollback:** the selftest passes on 357 protected files.
- **Legacy output:** byte-identical.
- **Performance:** unchanged and within the PROPOSED policy, which still awaits approval.

None of this is human validation.

## 1. What changed in this work

| file | change | can it alter production identity? |
|---|---|---|
| `src/identity/hybrid/config.py` | `instance` (production/trial); `config_path()` honours `HYBRID_IDENTITY_CONFIG`; trial validation; `hybrid` on a production instance becomes shadow until READY; `store_root` refuses a trial instance resolving to the production store (closes the `HYBRID_IDENTITY_ROOT` hole) | no: it only refuses more |
| `src/identity/hybrid/shadow.py` | `after_identity` returns None on a trial instance | no: production behaviour unchanged |
| `src/identity/hybrid/trial.py` (new) | the trial store and service | no: trial namespace only |
| `src/identity/hybrid/readiness.py` | `DIMENSIONS` per gate (split, labels, users, action, approver), reported only | no: gate logic untouched |
| `streamlit_app/dashboard/views/hybrid_trial.py` (new), `hybrid_identity.py` (3-line branch), `streamlit_app/services/hybrid_identity_service.py` (`is_trial_instance`, `trial_service`) | the study screen | only on a trial instance |
| scripts (new) | `hybrid_trial_build.py`, `hybrid_trial.py`, `hybrid_trial_analyze.py`, `hybrid_trial_isolation_check.py`, `hybrid_trial_item_truth.py`, `hybrid_trial_gt_manifest.py`, `hybrid_identity_lineage.py` | read-only on production data |
| `config/hybrid_identity.trial.yaml`, `config/hybrid_identity_trial_consent_v1.md` (new) | the trial instance and draft consent | only when selected per process |

**Not touched:**

- the legacy resolver;
- `Resolution.event_identity` (the four-key contract);
- V5.1 and V6-P;
- `config/player_identity.yaml`, `config/unified_pipeline.yaml` and `config/hybrid_identity.yaml`;
- the resolver, policy, crossings and evidence modules.

## 2. Tests [MEASURED]

**The full suite.** `python scripts/hybrid_identity_tests.py` (2026-10-09T14:42, `outputs/hybrid_identity/test_results.json`, log `test_run_trial_stage.log`):

| module | result |
|---|---|
| `src/tests/test_hybrid_identity.py` | **73 passed, 0 failed** (65 before this work; tests 66–73 new) |
| 20 existing modules (identity V1–V6, persistent manager, appearance, identity GT ×4, dashboards ×4, cross-shot) | 0 new failures |
| pre-existing failures, identical in the baseline | `test_coach_dashboard::test_16_the_player_detail_screen_renders`, `test_dashboard_pillars::test_44_an_ambiguous_zone_split_shows_the_reason`, `test_interactive_dashboard::test_28_the_video_digest_comes_from_content_not_a_filename` |

**The identity GT suite.** `python scripts/identity_gt_tests.py`: GT modules 42 + 17 + 8 + 6 pass. Across 15 annotation modules there are 0 new failures; the one pre-existing failure is in `test_domain_review_ground_truth`.

**New tests:**

| test | what it pins |
|---|---|
| 66 | a trial runs only on its own instance and store; every refusal (store_dir, rollout, `trial.enabled` on production, the env override, a production root); production + hybrid becomes shadow; a trial never hooks analyses |
| 67 | consent and footage gates; one SHOWN per item despite re-renders; server-measured response time ≥ the real delay; duplicate, foreign and invalid answers refused; CHANGE keeps the previous answer; append-only triggers; chains verify |
| 68 | a changed picture is never shown (EVIDENCE_CHANGED); a tampered event is detected by the chain |
| 69 | session timeout; resume only an OPEN session; withdrawn participants refused |
| 70 | a participant's item carries no internal record: clip, category, model category, target or frames (sentinel values) |
| 71 | the study screen (Streamlit AppTest): plain labels, the non-production caption, no internals; an "I can't tell" click is one ANSWER |
| 72 | item truth only from adjudicated GT: swap, no-swap and undetermined rules, the video matched by sha256; the analysis refuses unsourced or model-made truth |
| 73 | an unapproved or failed provider can never decide a crossing |

**Defects found while building the trial, with the test that now pins each:**

1. **Response time (67).** The response clock was reset on every Streamlit re-render.
2. **Store-root override (66).** The `HYBRID_IDENTITY_ROOT` override bypassed the store validation.
3. **Subprocess hook (66).** Analyses launched by a trial process inherited the trial config and would have hooked it.
4. **Cross-drive paths (72).** `os.path.relpath` raised across drives in the analysis's BLOCKED message.
5. **Two test-design errors, corrected without weakening them:**
   - the leak test searched for the substring `SWAP"`, which matches the answer code NO_SWAP. It now uses sentinels;
   - a provider test had a try/except fallback that made one assertion vacuous. It was removed before running.

## 3. Isolation and rollback [MEASURED]

`python scripts/hybrid_trial_isolation_check.py selftest` gave **PASS** at 2026-10-09T14:59:44.

- **Protected files:** 357, now including the identity GT store `artifacts/identity_ground_truth/**`.
- **Changed by a full TEST-principal session on the real trial configuration:** 0.
- **Trial writes:** only `outputs/hybrid_identity_trial/{store,trial}/*.sqlite3`.
- **Legacy output:** identical on 3 stored analyses, and the determinism control passes.
- **Rollback checks:** RB1–RB5 pass.

The process-level rollback on port 8502 was also executed and observed (`HYBRID_IDENTITY_REAL_USER_TRIAL.md` §5).

## 4. Performance [MEASURED, one host]

`python scripts/hybrid_identity_performance.py` (re-run at 2026-10-09T15:00:28 with the current code; the previous record is kept as `hybrid_performance_before_trial_stage.json`). Each session runs in a fresh process.

| session | video | hybrid layer adds | FPS drop | one answer | crossing events | card + pictures | peak RSS | torch loaded | within policy |
|---|---|---|---|---|---|---|---|---|---|
| upload_85833c4c32 | 120 s | 9.57 s (was 9.53) | 0.00358 | 2.26 s | 22 in 0.024 s | 0.004 + 0.287 s | 229 MB | no | yes |
| upload_acde4ff912 | 10 s | 1.31 s (was 1.37) | 0.00985 | — | 1 in 0.001 s | 0.004 + 0.172 s | 168 MB | no | yes |
| upload_0e46ae10d1 | 10 s | 0.97 s (was 1.06) | 0.00678 | 0.114 s | 2 in 0.002 s | 0.004 + 0.096 s | 168 MB | no | yes |

**The policy is PROPOSED, not approved.** It was declared in `config/hybrid_identity.yaml` before measuring:

- a long video (≥ 60 s) may lose an FPS fraction ≤ 0.01;
- a short video may gain ≤ 10 s.

R14 and R15 pass against it, but the owner's approval of the policy itself is still required.

**Trial service** (`outputs/hybrid_identity_trial/trial_service_latency.json`, 57 calls):

- `next_item`: 10.0 ms median, 11.7 ms p95. This includes re-hashing every picture of the item.
- re-render: 8.1 ms median.
- `answer`: 4.1 ms median, 4.4 ms p95.

**Production:** legacy only. The hybrid hook returns at once (`rollout: off`), so production pays nothing.

## 5. Regenerated gate evidence

The benchmark, ablation and segment-regression records were regenerated with the current code (previous versions kept as `*_before_trial_stage.json`). See `HYBRID_IDENTITY_RELEASE_GATES.md` for the gate results they feed.
