# Player Identity V6: migration

**No migration is recommended. Production stays `player_identity.mode: legacy`.** V6 is
NOT_READY_FOR_PRODUCTION (`PLAYER_IDENTITY_V6_READINESS.md`). This document records:

- what V6 adds;
- what changed in shared files and the evidence that nothing earlier moved;
- what a future migration would require.

## 1. What a user can run today

| command | effect |
|---|---|
| `python scripts/analyse_video.py … --identity-mode v6` | V6 as shipped: **both sources off = V5.1 exactly**, with a `v6` block in the resolution (`evaluation_only: false`, jersey / embedding `available: false`) |
| `python scripts/resolve_player_identity.py … --identity-mode v6` | the same on a stored analysis |
| enabling `v6.jersey` / `v6.reid` in `config/player_identity.yaml` | **refused** by configuration validation unless the provider's registry entry is `APPROVED` with `approved_by` and `approved_at` |
| `v6.evaluation_only: true` | **refused** outside the benchmark scripts |

Nothing switches automatically, and `production` mode stays refused (the readiness record
says NOT_READY_FOR_PRODUCTION).

## 2. Files

**New**

- `src/identity/player_identity_v6.py`, `player_identity_v6_evidence.py`,
  `player_identity_v6_crops.py`
- `config/player_identity_reid.yaml`, `config/player_identity_jersey.yaml` (registries; nothing
  approved)
- `src/identity/person_reid.py` (the embedding providers; no ReID-trained checkpoint exists
  locally, so every provider is a general-purpose backbone and is labelled as one)
- `config/player_identity_reid.yaml`, `config/player_identity_jersey.yaml` (registries; nothing
  approved)
- `scripts/player_identity_v6_{common,reid_benchmark,jersey_benchmark,calibrate,benchmark,`
  `reproduce,amend,render_check,test_suite,readiness}.py`
- `scripts/annotation_app_sandbox.py` (live reliability verification only)
- `src/tests/test_player_identity_v6.py` (25 tests)

**Changed (shared)**

| file | change | earlier modes |
|---|---|---|
| `src/identity/player_identity.py` | `MODE_V6`; `DEFAULTS["v6"]` and `_check_v6`; `_merge_two_level` validates a third level; `fork()` carries keyframe crops; `Obs.facing` / `Obs.v6_reid` | reproduce exactly (`v6_reproduction.json`) |
| `src/identity/player_identity_io.py` | `add_identity_crops()` (v6 with a source only); the adaptive-crop request also for v6 | reproduce exactly |
| `config/player_identity.yaml` | documented `v6:` section; mode comment; default `legacy` | unchanged values |
| `src/components/player_identity.py` | `v6` in `IDENTITY_MODE_CHOICES` | — |
| `src/config_validation.py` | refuses `v6.evaluation_only`; refuses an enabled unapproved source | — |
| `scripts/analyse_video.py`, `scripts/resolve_player_identity.py` | `--identity-mode v6` accepted | — |
| `scripts/run_annotation_app_supervised.py` | `--sandbox DIR` (verification only) | the default invocation is unchanged |
| `scripts/player_identity_hardening_performance.py` | `--v6` modes | earlier records unchanged |

**Not modified**:

- `player_identity_v5.py`, `player_identity_v5_1.py`, `person_reid.py`;
- `unified_pipeline.yaml`, `contact_stroke_service.py`, `shot_event_service.py`;
- the frozen stroke model, its manifest and the frozen stroke dataset;
- the external-validation artefacts and the annotation service contract (`annotation.py`,
  `common.py`: hashes unchanged before and after the live check);
- the 31-frame contract and the 104-feature schema.

**Registrations**: the V3/V4/V5 registrations and the V5.1 protocol pin
`player_identity.py`, `player_identity_io.py`, the yaml and `components/player_identity.py`.
`scripts/player_identity_v6_amend.py` appends one documented amendment per moved file: old
hash, new hash, what changed, why, and the evidence. It refuses to run unless
`v6_reproduction.json` shows every earlier mode and every V5.1 arm reproducing its stored
resolutions exactly.

## 3. What a production migration would require

All 34 gates of `V6_READINESS.json` must PASS. Concretely:

1. **Human ground truth.** Two registered reviewers with the `player_identity_annotation`
   scope label the identity packets independently, resolve their disagreements, and freeze
   the result (`FROZEN_HUMAN_VERIFIED_V2.json`). Today the registry has one reviewer, without
   that scope.
2. **Provider approval by the owner.** For the jersey provider: `approval.status: APPROVED`,
   `approved_by`, `approved_at` in `config/player_identity_jersey.yaml`, after reading
   `PLAYER_IDENTITY_V6_JERSEY.md` (undisclosed training data; a thinking model run in
   direct-answer mode). The same applies to an embedding in `player_identity_reid.yaml`; no
   current candidate is worth approving (`PLAYER_IDENTITY_V6_REID.md`).
3. **An admissible ablation arm** (DG1–DG6) that uses only approved providers, frozen by
   `--stage freeze` (`V6_PREREGISTRATION.json`).
4. **The final test** (`v4_test_compilation_900`) scored exactly once on the human labels.
5. **A runtime dependency decision.** A jersey provider needs a local Ollama server (about
   6 GB VRAM while loaded; 1.8 s per read). That is a new service the deployment must run and
   monitor.

Only after that would a separate, explicit change set `identity_mode = production`.

## 4. Rollback

Nothing to roll back: production never left `legacy`. Removing V6 means deleting the new files
and the `v6` branches listed above; earlier modes reproduce without them.
