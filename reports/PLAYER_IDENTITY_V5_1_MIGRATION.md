# Player identity V5.1 - migration

## 1. Status: no migration

- **Production stays `identity_mode = legacy`.** `config/player_identity.yaml: mode: legacy`.
- `mode: production` stays refused by `config_validation.player_identity_production_allowed`.
  PRODUCTION_READINESS.json now holds the V5.1 record, NOT_READY_FOR_PRODUCTION.
- **V5.1 is not frozen.** No ablation arm passed the pre-declared development / validation gates
  (PLAYER_IDENTITY_V5_1_BENCHMARK.md section 2), so there is no V5_1_PREREGISTRATION.json and no
  migration proposal.
- V4 and V5 remain frozen opt-in candidates, NOT_READY.

## 2. How to run each mode (all opt-in except legacy)

```
python scripts/analyse_video.py --identity-mode legacy      # production (also the default)
python scripts/analyse_video.py --identity-mode candidate   # V4
python scripts/analyse_video.py --identity-mode v5          # V5
python scripts/analyse_video.py --identity-mode v5_1        # V5.1 (same-kit protection on)
python scripts/resolve_player_identity.py <session> --identity-mode v5_1   # backfill one run
```

**Benchmark and governance:**

```
python scripts/player_identity_v5_1_failure_trace.py --clip heldout_compilation_560
python scripts/player_identity_v5_1_calibrate.py            # development only
python scripts/player_identity_v5_1_benchmark.py --stage select
python scripts/player_identity_v5_1_benchmark.py --stage freeze   # refuses: nothing admissible
python scripts/player_identity_v5_1_benchmark.py --stage final    # refuses: not frozen, no human GT
python scripts/player_identity_v5_1_reproduce.py            # earlier modes still reproduce
python scripts/player_identity_v5_1_readiness.py
python scripts/run_annotation_app_supervised.py --port 8533
```

## 3. What changed for each consumer

| consumer | change |
|---|---|
| resolution document | `identity_version: "v5_1"`. The cross-cut summary stays under `doc["v5"]`, plus `doc["v5"]["v5_1"]` (mechanisms, checks, decisions, refused gallery writes). Camera-cut events gain `detection_status` |
| track map | `cross_cut.decision` may be one of 6 new V5.1 decisions. IDENTITY_SWITCH_REJECTED sets canonical state IDENTITY_CONFLICT. The others map onto existing states (IDENTITY_UNCERTAIN, RECOVERY_PENDING, CONFIRMED_PLAYER) |
| chain records | `v51` block: current identity and source, switch check, windows, teammate margins, resolution, anchor, body-part availability |
| event contract (`Resolution.event_identity`) | unchanged: 4 keys (test t21) |
| stroke / rally ownership | unchanged: `player_id`; an uncertain post-cut chain owns nothing (t21) |
| dashboard / AI Coach | unchanged code. IDENTITY_CONFLICT already counts as uncertain in `identity_certainty`; checked live (`v5_1_render_verification.json`) |
| legacy / V3 / V4 / V5 | byte-identical behaviour: 23/23 stored resolutions reproduce (`v5_1_reproduction.json`) |
| annotation app | same contract (`annotation.record` / `withdraw`, schema, LOCK, reviewer scope). It now has a decoder lock and recovery, a write-ahead journal, checkpoint and resume, a store repair, and a supervisor |

## 4. Registrations amended (frozen-artifact safety)

The shared identity files were changed (additively) for V5.1. Each change is recorded in the V3,
V4 and V5 registrations with the old and new sha256, the change, the reason and the reproduction
evidence (`scripts/player_identity_v5_1_amend.py`):

| file | registrations amended |
|---|---|
| `src/identity/player_identity.py` | V3, V4, V5 |
| `src/identity/player_identity_io.py` | V3, V4, V5 |
| `config/player_identity.yaml` | V3, V4, V5 |
| `src/components/player_identity.py` | V4, V5 |

**Unchanged:**

- `player_identity_v5.py` and `person_reid.py`;
- the V5 benchmark and calibration;
- `config/unified_pipeline.yaml`, `contact_stroke_service.py` and `shot_event_service.py`;
- the frozen stroke model, its manifest and dataset;
- the external-validation artefacts and the annotation contract (`annotation.py`, `common.py`);
- the 31-frame contract and the 104-feature schema.

## 5. If V5.1 (or V5.2) ever qualifies

1. Two scoped human reviewers label the packets.
2. Disagreements are resolved, and FROZEN_HUMAN_VERIFIED_V2.json is written.
3. An admissible arm is frozen (`--stage freeze`), and the final test is scored once
   (`--stage final`).
4. All 30 readiness gates are PASS.
5. Only then is a migration proposal written. The default is never switched automatically.
