# Hybrid identity resolution: implementation plan, changed files, compatibility risks

Design: `HYBRID_RESOLUTION_DESIGN.md`. Root cause: `HYBRID_RESOLUTION_AUDIT.md`.

## 1. Stages, as carried out

| stage | what | outcome |
|---|---|---|
| 0 | Record the baseline (git state, 50 file hashes, package backup, baseline metrics); re-run the segment regression on the unchanged code | reports reproduced exactly (`baseline_manifest.json`) |
| 1 | Audit evidence sources, reproduce the failure, locate the clean-clip regression | `HYBRID_RESOLUTION_AUDIT.md` |
| 2 | Two-sided crossing evidence + crossing events; **pre-register** the calibration and the release limits before any run | `PREREGISTRATION.json` (sha256 `60103212…`) |
| 3 | Label-free calibration with held-out folds by source video | **infeasible**: 13 anchors; evidence resolution stays disabled (pre-registered rule) |
| 4 | The smallest evidence-supported change: crossing events in the output; person verdicts that verify many crossings with one answer; review cards; question ranking by value; soft budget | policy v4 (`hybrid_resolver/3`) |
| 5 | Regression fixtures and failure-injection tests; ablation of every arm on identical data; benchmark, latency, readiness | `HYBRID_RESOLUTION_ABLATION.md`, `_PERFORMANCE.md`, `_RELEASE_GATES.md` |

## 2. Files created

| file | role |
|---|---|
| `src/identity/hybrid/crossing_evidence.py` | channels, window features, the crossing statistic, the size model, the antisymmetric model and its fit, the threshold rule, label-free anchors |
| `src/identity/hybrid/crossings.py` | crossing events (first-class records), `decide()`, the reference digest a verdict binds to |
| `src/identity/hybrid/telemetry.py` | structured JSON logs and counters, no personal data |
| `scripts/hybrid_crossing_calibration.py` | pre-registered calibration with held-out folds; refuses to run if the evidence code no longer matches the pre-registration |
| `scripts/hybrid_resolution_ablation.py` | the ablation (every arm, identical data and scoring, bootstrap intervals) |
| `scripts/hybrid_crossing_anchor_funnel.py`, `scripts/hybrid_crossing_evidence_signs.py` | the two audit analyses, reproducible |
| `outputs/hybrid_identity/resolution/` | `baseline_manifest.json`, `PREREGISTRATION.json`, `PREREGISTRATION_AMENDMENTS.json`, `MANIFEST.json` (frozen clips, groups, video and label hashes), `crossing_calibration.json`, `ablation.json`, logs |
| `artifacts/hybrid_identity_backups/policy_v3_ed655152/` | the pre-change package, byte for byte |
| `reports/HYBRID_RESOLUTION_*.md` | the nine reports |

## 3. Files changed (the hybrid layer, its scripts, its screen)

| file | change | compatibility risk and mitigation |
|---|---|---|
| `src/identity/hybrid/resolver.py` | crossing events built once per base; verdict statements routed apart from identity statements and bound to their `ref_digest`; two-pass segmentation (continuity / jump verdicts on the first pass's pieces); a SAME resolution removes a boundary, a DIFFERENT one keeps it with the partner as candidate; whole-segment value per split segment; new `crossing_model`, `crossing_events`, `verdict_units`, `verdicts` blocks; `RESOLVER_VERSION` `hybrid_resolver/3` | **additive output**: every existing decision field is unchanged. With no verdicts and no model the decisions equal policy v3's (test 51), and with the v3 / v4 rules off they equal policy v2 decision for decision on 8 clips (R22). The version string changed on purpose: test 38's pin was updated (§5) |
| `src/identity/hybrid/config.py` | `policy.crossing_resolution` (off), `questions.verdict_questions`, `min_verdict_value_observations`, `continue_after_budget`; validation refuses an unpinned, benchmark-only or non-release-eligible model; `crossing_model()` never raises at resolve time | an old yaml without the keys loads the defaults; unknown keys are still refused |
| `src/identity/hybrid/questions.py` | CONTINUITY and CROSSING kinds; `verdict_candidates()` ranked by value; `next_question(..., more=False)`: who-is-the-user first, then value; past the budget only on request | **behaviour change for an opted-in user**: structure questions can come before "Is this you?" when they restore more. `verdict_questions: false` restores the v3 order exactly |
| `src/identity/hybrid/service.py` | statements carry `kind` and `ref_digest`; answered / skipped bound to the current references; verdict answers (no anchors); `correct_verdict()`; `review_card()`; `question(..., more=False)`; telemetry | the statements table schema is unchanged: verdicts reuse it with a target id and the digest in the hashed snapshot |
| `src/identity/hybrid/shadow.py` | the shadow record is written atomically (temp file + replace, retried on a Windows lock); telemetry after the content hash | the content hash is unchanged (test 23) |
| `src/identity/hybrid/readiness.py` | R19-R23 added; each gate carries artifact, limitations and approval; gates that cannot pass without missing people or footage say BLOCKED (with `blocked_on`) | R01-R18 definitions are unchanged; READY still requires every gate PASS |
| `config/hybrid_identity.yaml` | the new keys, documented, with the default values | loaded configuration identical to the defaults |
| `streamlit_app/dashboard/views/hybrid_identity.py`, `streamlit_app/services/hybrid_identity_service.py` | continuity / crossing cards, the drawn crossing sequence, "Keep helping", "Change my answer" | hidden section `whoami`, shown only with `rollout: hybrid` |
| `scripts/hybrid_identity_benchmark.py` | the simulated user answers CONTINUITY / CROSSING questions from the labels; the correction experiment's clean run handles "None of these" | harness only |
| `scripts/hybrid_identity_performance.py` | crossing events, question selection, review card, picture decoding, structure answer | harness only |
| `src/tests/test_hybrid_identity.py` | tests 51-65 added; test 38's version pin updated | §5 |

## 4. Not touched

- **The identity stack:** the detector, ByteTrack, the Kalman recovery; V4, V5, V5.1, V6, V6-P,
  persistent and legacy; `src/identity/player_identity.py` and `track_purity.py`.
- **Thresholds and production configuration:** every identity threshold;
  `config/player_identity.yaml` (production `mode: legacy`).
- **Contracts:** the 4-key `event_identity` contract; the identity ground-truth contracts and
  manifests.
- **Other components:** stroke, contact, rally and coaching code.
- **Readiness:** gates R01-R18 keep their definitions.

## 5. Test changes, disclosed

- **Test 38, one literal:** `"hybrid_resolver/2"` → `"hybrid_resolver/3"`. It is a version pin,
  and the resolver version changed deliberately because every resolution now carries crossing
  events and verdicts. Every other assertion of test 38 is unchanged and passes.
- **No other existing test was modified.** Tests 1-50 pass unchanged.
- **Tests 51-65 are new:**

| test | checks |
|---|---|
| 51 | crossing events are complete, auditable records; without a model the decisions equal v3 |
| 52 | only a calibrated, release-eligible, hash-pinned model can decide; the benchmark-only channel set is refused |
| 53 | SAME removes the boundary, DIFFERENT keeps it with the partner's earlier player as candidate, open keeps it, never an identity |
| 54 | one continuity answer restores a segment split at a benign crossing (both tracks), with provenance |
| 55 | "not the same" leads to a crossing question that localizes the swap; the card shows no internals; "swapped" makes the partner the candidate; no question about settled crossings |
| 56 | verdicts are never re-targeted (changed unit, unknown event) |
| 57 | "can't tell" is final until what was shown changes |
| 58 | the budget stops offering, not resolving (`more=True` continues) |
| 59 | a verdict can be corrected (appended), a repeat is refused, another answer follows, the hash chain stays valid |
| 60 | an interrupted answer (failure injected mid-transaction) leaves no partial record |
| 61 | malformed requests are refused (unknown choice, un-issued card, another user's card, a non-verdict target, an empty reason, an unknown unit) |
| 62 | a broken crossing model never breaks identity (INVALID status, no merge, telemetry event) |
| 63 | structure answers write no anchor and no gallery entry |
| 64 | telemetry carries no personal data |
| 65 | the screen renders a structure question with its buttons and without a tracker id, player id or score (Streamlit AppTest) |

## 6. Rollback

Each line restores an earlier behaviour on its own:

| setting | restores |
|---|---|
| `persistent_identity.enabled: false` (the shipped value) | everything off; production unaffected |
| `questions.verdict_questions: false` | the v3 question flow |
| `policy.segment_boundaries.enabled: false` + `questions.ask_when_no_player_is_automatic: false` | policy v2 decisions (R22) |
| `policy.crossing_resolution.enabled: false` (shipped) | no evidence decisions |

Full instructions are in `HYBRID_RESOLUTION_OPERATIONS.md`.
