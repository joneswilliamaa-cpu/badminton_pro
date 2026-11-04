# Player identity V4 - migration

**Production stays `legacy`. Nothing in this document is to be executed until
`PRODUCTION_READINESS.json` says `PRODUCTION_READY` with all 22 gates PASS.** Today it says
`NOT_READY_FOR_PRODUCTION` (see PLAYER_IDENTITY_V4_READINESS.md).

## 1. Modes

| mode | what runs | who uses it |
|---|---|---|
| `legacy` (default) | BASELINE v1, byte-identical to before V3/V4 (`identity_version: v1`) | production, every dashboard, every published analysis |
| `candidate` | V4 (`identity_version: v4`) | opt-in only: `--identity-mode candidate`, a `player_identity: {mode: candidate}` config section, the benchmark |
| `v3_rejected` | V3 exactly as benchmarked (`identity_version: v3`) | reproduction of the V3 record only |
| `production` | refused unless the readiness record is PRODUCTION_READY with every gate PASS | nobody yet |

The shipped default is pinned by tests:

- test_h04 checks that the default is legacy;
- test_v01 checks that V4 is never auto-enabled;
- test_v03 checks that the `v4:` section cannot change a legacy resolution.

## 2. Running V4 explicitly

```
python scripts/resolve_player_identity.py <session> --identity-mode candidate   # re-resolve
python scripts/analyse_video.py --video <file> --identity-mode candidate ...    # new analysis
```

- Without the flag, `config/player_identity.yaml` decides (legacy).
- Every resolution says which version produced it (`identity_version`, also in
  `player_identity_summary`).
- A V4 failure is published as `player_identity_error` next to the per-track result. Legacy
  output is never substituted and labelled V4.

Note: `resolve_player_identity.py` rewrites `outputs/analysis/<session>.json`, which the
dashboards read. To try V4 without changing what users see, use the benchmark
(`scripts/player_identity_v4_benchmark.py`) or a copy of the session.

## 3. What changes for consumers when V4 is enabled

| consumer | change |
|---|---|
| `track_map` entries | three new fields: `tracker_state`, `intervals`, `tracklet_role` (absent in legacy documents) |
| `Resolution.canonical_state(track, frame)` | `IDENTITY_UNCERTAIN` inside a preserved-uncertain crossing interval (identity kept) |
| `Resolution.tracker_state(track, frame)` | new: `TRACKER_CONSISTENT` / `TRACKER_CONFLICT` |
| `Resolution.event_identity` | unchanged 4-key contract. Inside an interval the event keeps the preserved owner |
| `stats` | `identity_version`, `v4_crossings`, `v4_crossing_decisions`, `v4_uncertain_intervals` |
| participants / player count | unchanged rules |

**Consumers that care about certainty must read `canonical_state`, not `identity_state`.**
`identity_state` still says CONFIRMED for a preserved tracklet. On the consumed held-out test,
V4 marks 56% of player frames IDENTITY_UNCERTAIN (legacy: 32%).

## 4. Analytics change already in production (independent of V4)

Validated player records (`kinematic_validation` on, as in the published analyses) now compute
mean / median / p95 / peak court speed on ONE series: the two-step sustained speed over
player-dominated VALID steps.

- Single-step figures move to the `kinematic_validity` block.
- `court_steps_fit_dominated` and `court_speed_samples_sustained` are new cells.
- Published peaks went from 11.5-12.4 m/s (single-step) to 3.4-10.8 m/s.
- The three published analyses were re-resolved in legacy mode and the dashboards restarted.

## 5. The migration itself (only after READY)

1. Confirm the gates: `python scripts/player_identity_v4_readiness.py` -> PRODUCTION_READY.
2. Confirm V4 is still the registered V4: `V4_PREREGISTRATION.json` hashes match (gate G21).
3. Set `player_identity.mode: production` (refused unless step 1 holds). Production then runs
   the candidate configuration under the production guard.
4. Re-resolve every published analysis, keeping the `analysis_pre_identity/` backups.
5. Restart both dashboards and re-run the live checks (`v4_live_verification.json`).

## 6. Rollback

Set `mode: legacy` and re-resolve. Legacy reproduces BASELINE v1 exactly (test_h01), and the
pre-identity originals are kept in `outputs/analysis_pre_identity/`.

## 7. Reproducibility record

| item | value |
|---|---|
| V4 code | `src/identity/player_identity.py` cb7290453608, `player_identity_io.py` 4b0f53eb8144 |
| V4 config | `config/player_identity.yaml` 1e92af66813a (`v4:` section; mode legacy) |
| integration | `src/components/player_identity.py` 55154875423f |
| kinematics | `src/components/kinematic_validity.py` 9c726b7ebad3 |
| benchmark | `scripts/player_identity_v4_benchmark.py` 276b1c5175c8 (`v4-benchmark/1`) |
| thresholds | `v4_dev_selection.json` 1c5fcb86abd8 (strong 0.234 by the dev rule; rest declared or inherited) |
| arm selection | `v4_selection.json` c830a216ef6f (F_plus_lower_body = the configuration) |
| git HEAD | bb4363a1 (working tree uncommitted: the file hashes are the version) |
| ReID model | none |
| ground truth | development v1.1 and regression / consumed v1, all model-made. New-footage human ground truth: none yet |

All of this is in `outputs/player_identity_benchmark/V4_PREREGISTRATION.json`.
