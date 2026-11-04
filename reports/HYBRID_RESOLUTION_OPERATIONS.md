# Hybrid identity resolution: configuration, rollout and rollback

## 1. Shipped state (do not change without the release gates)

`config/hybrid_identity.yaml` → `persistent_identity`:

| key | shipped | meaning |
|---|---|---|
| `enabled` | **false** | the whole layer is off; the analysis hook returns before reading anything |
| `rollout` | `"off"` | (quoted: a bare `off` is YAML false) |
| `policy.segment_boundaries.*` | on (v3 rules) | crossings V4 could not verify split identity segments; jump carries are withheld |
| `policy.crossing_resolution.enabled` | **false** | no calibrated crossing model exists (`HYBRID_RESOLUTION_AUDIT.md` §4) |
| `policy.crossing_resolution.channels` | `production` | the benchmark-only embedding can never be selected |
| `questions.verdict_questions` | true | continuity / crossing questions (only when the layer runs in `hybrid`) |
| `questions.max_per_video` | 3 | where the system stops *offering* questions |
| `questions.continue_after_budget` | true | a person who asks for more keeps getting the next most useful question |

Production identity is `config/player_identity.yaml` → `player_identity.mode: legacy`. It is
not changed by anything here.

## 2. Staged rollout

| stage | setting | who sees what | allowed when |
|---|---|---|---|
| 0 off | `enabled: false` | nothing | always (today) |
| 1 shadow | `enabled: true`, `rollout: "shadow"` | nobody. Each analysis also writes `outputs/hybrid_identity/shadow/<session>.json` (atomic) and logs one `resolution` line | for measurement on new footage; production output is never modified (test 23) |
| 2 hybrid, opt-in | `enabled: true`, `rollout: "hybrid"` on a **non-production** instance | signed-in users on `?section=whoami` get questions; identities stay inside the layer | a real-user trial (gate R07). Issue codes with `python scripts/hybrid_identity.py issue-user-token --user-id <id> --operator <name>` |
| 3 production | `rollout: "production"` | — | **refused** unless `HYBRID_READINESS.json` says READY_FOR_PRODUCTION; a refused production rollout runs as shadow and says why |

**Until stage 3 passes:**

- no identity from this layer feeds player statistics, rankings or personalized coaching;
- production stays legacy.

## 3. Enabling calibrated crossing resolution (future, owner decision)

Only when `scripts/hybrid_crossing_calibration.py` reports `evidence_resolution_enabled: true`
on footage with enough distinct teammate pairs (`PREREGISTRATION.json` conditions). Then:

```yaml
crossing_resolution:
  enabled: true
  model_file: outputs/hybrid_identity/resolution/crossing_model_ALL.json
  model_sha256: <the sha256 the calibration printed>
  channels: production
```

**What the configuration refuses** (`config.validate`):

- a missing file, or a sha256 mismatch;
- a benchmark-only model;
- a model without `meta.release_eligible: true`.

At resolve time an invalid model never fails identity: the resolver records status INVALID,
resolves every crossing as unresolved, and logs `crossing_model_invalid`.

## 4. Rollback (each tested)

| to undo | set | verified by |
|---|---|---|
| everything | `enabled: false` (one line; deletes nothing: statements, anchors and gallery stay in `outputs/hybrid_identity/store/`) | test 21, R16 |
| the v4 structure questions | `questions.verdict_questions: false` (the v3 question flow) | test 51 (decisions unchanged without verdicts) |
| evidence decisions | `policy.crossing_resolution.enabled: false` (shipped) | test 62 |
| the v3 / v4 crossing and jump rules | `policy.segment_boundaries.enabled: false` + `questions.ask_when_no_player_is_automatic: false` (policy v2, decision for decision on 8 clips) | R22 |
| the package itself | restore `artifacts/hybrid_identity_backups/policy_v3_ed655152/` (policy v3 byte for byte) | `baseline_manifest.json` hashes |
| production | nothing to do: production is legacy and was never switched | R16, test 22 |

## 5. Logs and metrics

**Logger:** `identity.hybrid`, one JSON object per line.

| event | fields |
|---|---|
| `resolution` | video, resolver version, state counts, crossing outcomes and sources, crossing-model status, verdicts applied / not applied, statements not applied |
| `question` | user (8-hex hash), video, kind, how many asked before, whether "more" was requested |
| `answer` | user hash, video, kind, GIVEN / NOT_SURE / NONE_OF_THESE, statements written |
| `correction` | user hash, video, IDENTITY or VERDICT, invalidated anchors / gallery entries |
| `crossing_model_invalid` | WARNING, with the reason |
| `shadow_failed` | ERROR, with the exception type (production unaffected) |

- **Counters:** `telemetry.snapshot()` gives per-event counts and `crossings.unresolved`.
- **Never logged:** names, tokens, emails, frames, crops or embeddings.

## 6. Commands

```
python scripts/hybrid_identity.py status
python scripts/hybrid_identity.py shadow --session <analysis session id>
python scripts/hybrid_crossing_calibration.py        # refuses if the evidence code changed since the pre-registration
python scripts/hybrid_resolution_ablation.py
python scripts/hybrid_identity_segment_regression.py # includes the policy v2 equivalence check
python scripts/hybrid_identity_benchmark.py
python scripts/hybrid_identity_performance.py
python scripts/hybrid_identity_tests.py
python scripts/hybrid_identity.py readiness
```
