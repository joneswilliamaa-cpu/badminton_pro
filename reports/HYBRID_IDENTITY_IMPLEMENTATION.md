# Hybrid persistent player identity: implementation

Design: `HYBRID_IDENTITY_ARCHITECTURE.md`. Results: `HYBRID_IDENTITY_BENCHMARK.md` (policy v2)
and `HYBRID_IDENTITY_SEGMENT_REGRESSION.md` (policy v3). Status: `HYBRID_IDENTITY_READINESS.md`
(**NOT_READY_FOR_PRODUCTION**).

**Policy v4 (2026-10-09), evidence-based resolution and structure questions:** crossing events, continuity / crossing verdicts, review cards, label-free calibration (disabled: infeasible on this footage). Files, risks and tests: `HYBRID_RESOLUTION_IMPLEMENTATION_PLAN.md`; decision: `HYBRID_RESOLUTION_READINESS_DECISION.md`.

**Policy v3 (2026-10-09), the same-team merge fix:** identity-segment boundaries at crossings V4
left unverified and no automatic identity carried across a tracker jump; user statements bound
to their frames. Design and rules: `HYBRID_IDENTITY_SEGMENT_FIX.md`.

## 1. Files created

| path | role |
|---|---|
| `config/hybrid_identity.yaml` | the feature flag and every policy value (`enabled: false`) |
| `src/identity/hybrid/config.py` | load, validate (unknown keys and unsafe values refused), rollout, production guard, digests, code fingerprint |
| `src/identity/hybrid/evidence.py` | the ten-component evidence vector with explicit statuses |
| `src/identity/hybrid/policy.py` | the three-state decision rules (U1, R1-R7), the v2 SUSPECT override, the v3 split-part and jump-carry rules |
| `src/identity/hybrid/resolver.py` | HybridIdentityResolver: base identity, identity segments, statements to anchors, decisions, cross-video |
| `src/identity/hybrid/questions.py` | which question to ask, priority, grouping, budget, user-facing filter |
| `src/identity/hybrid/store.py` | the append-only SQLite store (11 tables, triggers, hash chain) |
| `src/identity/hybrid/gallery.py` | PlayerProfile, gallery trust levels, admission checks, profile features |
| `src/identity/hybrid/service.py` | HybridIdentityService: tokens, questions, answers, corrections, views, budget, scoped cache |
| `src/identity/hybrid/shadow.py` | shadow mode, the comparison with production, the runtime hook |
| `src/identity/hybrid/readiness.py` | the 18 production gates |
| `streamlit_app/services/hybrid_identity_service.py` | dashboard glue (one service per process) |
| `streamlit_app/dashboard/views/hybrid_identity.py` | "Help us identify you" (hidden section `whoami`) |
| `scripts/hybrid_identity.py` | operator CLI: status, issue-user-token, shadow, readiness |
| `scripts/hybrid_identity_benchmark.py` | arms A-F, cross-video, correction, poisoning, shadow reproducibility |
| `scripts/hybrid_identity_performance.py` | fresh-process timing, memory, torch / CUDA check, policy verdicts |
| `scripts/hybrid_identity_tests.py` | the hybrid tests plus 20 existing modules, compared with the pre-change baseline |
| `scripts/hybrid_identity_segment_regression.py` | policy v3: the two known merges and every clip, four paired variants, every affected segment with its evidence |
| `outputs/hybrid_identity/policy_v2_decisions_reference.json` | policy v2's decisions on all 8 clips, for the fix-off equivalence check |
| `src/tests/test_hybrid_identity.py` | 65 tests (38-50: the v3 regression fixtures; 51-65: policy v4) |
| `reports/HYBRID_IDENTITY_*.md` | the seven reports |

## 2. Files modified (three; all additive)

| path | change |
|---|---|
| `scripts/analyse_video.py` | after the production identity post-pass: `shadow.after_identity(result)` in a try/except. Returns at once when the layer is off. Never modifies `result`. |
| `streamlit_app/dashboard/components/navigation.py` | one hidden section, `whoami` (`production: False`, as `identity` is) |
| `streamlit_app/dashboard/app.py` | the view import and `"whoami": V_HYBRID.render` |

## 3. Intentionally untouched

The detector, ByteTrack, the Kalman recovery, pose, racket, shuttle, contact, stroke and rally
are untouched, as are the AI Coach, every identity mode and module (legacy, V3, V4, V5, V5.1, V6,
V6-P, persistent), `PlayerIdentityManager`, track ids and track segment ids, and every identity
threshold.

No identity configuration file changed (`config/player_identity.yaml` still says
`mode: legacy`), so no preregistration needed an amendment. The same goes for the identity
benchmark records and reports, the identity ground-truth infrastructure, and the 4-key
`event_identity` contract.

## 4. Configuration

`config/hybrid_identity.yaml`, section `persistent_identity`:

- `enabled: false`, `mode: hybrid_confirmation`, `rollout: "off"`. Quoted, because YAML reads a
  bare `off` as false; the loader now says so instead of failing silently.
- `base_identity_mode: persistent`.
- `policy`: `auto_min_category` HIGH, `min_measured_evidence` 2, `split_identity_on_purity`,
  `transition_half_window_frames` 6, `min_question_observations` 15, and `suspect_override`
  (v2: enabled, margin 0.5, 5 components), and `segment_boundaries` (v3: unverified
  crossings, same half only, every person row, the jump carry; `enabled: false` restores v2).
- `questions`: `max_per_video` 3, `group_max_segments` 5, `cut_priority_factor` 1.5,
  `ask_when_no_player_is_automatic` (v3).
- `gallery`: LOW-trust admission rules.
- `cross_video`: `min_independent_evidence` 2 (below 2 is refused), proposal thresholds 0.90
  and 0.05.
- `performance`: the PROPOSED short- and long-video policy, declared before measurement.

## 5. API (Python)

`HybridIdentityService` (`src/identity/hybrid/service.py`):

| call | who | does |
|---|---|---|
| `issue_user_token(user_id, operator)` | host operator (CLI) | creates the user; the sign-in code is shown once, sha256 stored |
| `register_video(video_id, loader, path)` | the dashboard / CLI | a video whose tracker output can be identified (loaded once per process) |
| `question(token, video_id)` | the user | the one question worth asking now, or None |
| `frames(token, video_id, identity_segment_id)` | the user | frame numbers and boxes to draw, nothing else |
| `answer(token, video_id, question_id, choice)` | the user | only for a question issued to this user for this video |
| `correct(token, video_id, identity_segment_id, me, reason)` | the user | "this isn't me" / "that was me"; returns invalidations and changed / dependent decisions |
| `identity(token, video_id)` | the user | their segments by plain label |
| `decisions(token, video_id)`, `resolution(...)` | the user (own data) | the full auditable decisions |
| `profile(token)`, `budget(token)` | the user | the PlayerProfile; the confirmation counters |

Other entry points:

- `HybridIdentityResolver(cfg, base_cfg).resolve(m, video_id, statements, profile_features)`
  returns a `player_identity/1` document with one row per identity segment plus the `hybrid`
  block.
- `shadow.after_identity(analysis)` is the pipeline hook; `shadow.run_shadow(...)` is the
  comparison itself.

## 6. UI

`http://127.0.0.1:8502/?section=whoami` (the coach dashboard, hidden section):

- off: "Player identification help is off."
- shadow: nothing is asked.
- hybrid:
  - sign-in code;
  - one question with pictures and plain buttons (Yes, this is me / Not me / I'm not sure; or
    Player A-D / I'm not sure);
  - afterwards "Thanks - we know which player you are", with a "This isn't me" button per
    segment.

No score, model, candidate or tracker id is ever shown.

## 7. Tests

| suite | tests | result |
|---|---|---|
| `src/tests/test_hybrid_identity.py` | 50: the brief's 25 plus configuration, evidence statuses, user-facing payloads, budget, forged questions, the 4-key contract, row partition, the v2 SUSPECT override, the second which-player attempt, "none of these", the re-ask guard, lower-body evidence, 38-50 the policy v3 regression fixtures, 51-65 policy v4 | **65 / 65** |
| 20 existing identity and dashboard modules | re-run and compared test by test with a baseline recorded before any existing file changed | 773 / 776; the 3 failures are the baseline's own (coach_dashboard test_16, dashboard_pillars test_44, interactive_dashboard test_28); **0 new** |

## 8. Commands

```
python scripts/hybrid_identity.py status
python scripts/hybrid_identity.py issue-user-token --user-id <id> --operator <name>
python scripts/hybrid_identity.py shadow --session <analysis session id>
python scripts/hybrid_identity_benchmark.py
python scripts/hybrid_identity_segment_regression.py
python scripts/hybrid_identity_performance.py
python scripts/hybrid_identity_tests.py
python scripts/hybrid_identity.py readiness
```

## 9. Rollback

- Set `enabled: false` in `config/hybrid_identity.yaml`. That is the shipped state.
- Production identity is `player_identity.mode: legacy` and was never changed.
- Disabling deletes nothing: anchors, answers and gallery stay in
  `outputs/hybrid_identity/store/`, and raw track ids and track segment ids remain in every
  resolution.
- To remove the layer entirely:
  1. revert the three modified files (the hook, the hidden section, the view registration);
  2. delete the files listed in §1.
