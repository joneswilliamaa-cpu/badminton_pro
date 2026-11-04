# Player identity V5 - migration

**Production stays `legacy`. Nothing below is to be executed until
`PRODUCTION_READINESS.json` (written by `scripts/player_identity_v5_readiness.py`) says
PRODUCTION_READY with all 26 gates PASS.** It does not (PLAYER_IDENTITY_V5_READINESS.md).
The production default is never switched automatically.

## 1. Modes

| mode | identity_version | status | who uses it |
|---|---|---|---|
| `legacy` (default) | v1 | production baseline, byte-identical | production, dashboards, every published analysis |
| `candidate` | v4 | candidate, frozen (V4_PREREGISTRATION.json), NOT_READY | opt-in |
| `v5` | v5 | candidate, frozen (V5_PREREGISTRATION.json), NOT_READY | opt-in |
| `v3_rejected` | v3 | rejected, kept for reproduction | reproduction only |
| `production` | (refused) | refused unless the readiness record is READY with every gate PASS | nobody |

All five are pinned by tests:

- test_h04 / test_v01 / test_w01: the default is legacy, and V4 / V5 are never auto-enabled;
- test_h01: legacy is byte-identical to v1;
- v3_rejected and V4 reproduce their stored resolutions exactly after the V5 changes (the
  amendments in V3/V4_PREREGISTRATION.json);
- test_w02: legacy and V4 documents carry no V5 field.

## 2. Commands

```
# legacy (production default; same as omitting the flag)
python scripts/analyse_video.py --video <file> --identity-mode legacy
# V4
python scripts/analyse_video.py --video <file> --identity-mode candidate
# V5
python scripts/analyse_video.py --video <file> --identity-mode v5

# re-resolve an existing analysis (rewrites outputs/analysis/<session>.json, which the
# dashboards read - keep the outputs/analysis_pre_identity/ backup)
python scripts/resolve_player_identity.py <session> --identity-mode v5

# benchmark / ReID benchmark / readiness
python scripts/player_identity_v5_benchmark.py --stage {select,freeze,consumed,newfootage,final}
python scripts/player_identity_v5_reid_benchmark.py
python scripts/player_identity_v5_readiness.py
```

- `--identity-mode` accepts only `legacy`, `candidate` and `v5`.
- `mode: production` is refused by `config_validation.player_identity_production_allowed`
  unless the readiness record says PRODUCTION_READY with every gate PASS.
- A V5 failure is published as `player_identity_error`. It is never replaced by legacy output.

## 3. What changes for consumers when V5 is enabled

| consumer | change |
|---|---|
| resolution | `camera_cuts` (events), `v5` (decisions, per-batch records, galleries, timing), `stats.camera_cuts`, `stats.v5_decisions` |
| `track_map` | `cross_cut` per entry; V4's `tracker_state`, `intervals`, `tracklet_role` |
| `Resolution.canonical_state` | RECOVERY_PENDING inside a post-cut confirmation interval (identity kept), IDENTITY_UNCERTAIN for ambiguous chains (no id) |
| `Resolution.event_identity` | unchanged 4-key contract |
| player analytics | `identity.identity_certainty` per persistent player |
| AI Coach | states the uncertain share and the cuts in a player's span, and that identity is not human-validated |
| participants | the same rules (ANCHOR, >= 45 real obs, >= 2 s) |

Consumers that care about certainty must read `canonical_state`, not `identity_state`.

## 4. The migration itself (only after READY)

1. **Human ground truth.** Two distinct reviewers with the `player_identity_annotation` scope
   label the prepared packets independently; disagreements are resolved by a human; then write
   `FROZEN_HUMAN_VERIFIED_V2.json`.
2. **Final test.** `player_identity_v5_benchmark.py --stage final` (once).
3. **Readiness.** `player_identity_v5_readiness.py` must report PRODUCTION_READY.
4. **Proposal.** A production change is then PROPOSED, not applied. Production would set
   `mode: production`, which must then map to V5 (today `production` maps to V4's code path and
   is refused anyway). That mapping is a deliberate, reviewed change at that point.
5. **Rollout.** Re-resolve the published analyses, restart both dashboards, and repeat the live
   checks.

## 5. Rollback

Set `mode: legacy` and re-resolve. Legacy reproduces BASELINE v1 exactly. The pre-identity
originals are in `outputs/analysis_pre_identity/`.

## 6. Reproducibility record

| item | value |
|---|---|
| code | `player_identity.py`, `player_identity_v5.py`, `person_reid.py`, `player_identity_io.py`, `components/player_identity.py` - sha256 in V5_PREREGISTRATION.json |
| config | `config/player_identity.yaml` (mode legacy; `v5:` section) - sha256 in the registration |
| ReID model | none (registry `config/reid_models.json` empty; hash in the registration) |
| benchmark | `scripts/player_identity_v5_benchmark.py` (`v5-benchmark/1`) |
| thresholds | `v5_dev_selection.json` (ambiguity_margin 0.13 by the dev rule; the rest inherited / declared) |
| ground truth | none human-verified; development labels model-made (v1.1) |
| reviewer registry | sha256 in the registration (1 ACTIVE reviewer, no identity-annotation scope) |
