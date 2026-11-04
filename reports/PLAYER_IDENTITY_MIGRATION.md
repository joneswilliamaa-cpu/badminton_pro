# Persistent player identity manager: migration

**No migration is recommended. Production stays `player_identity.mode: legacy`.** The new mode
`persistent` is opt-in, and its readiness verdict is in `PLAYER_IDENTITY_BENCHMARK.md` and
`outputs/player_identity_benchmark/PERSISTENT_READINESS.json`. This document records:

- what exists;
- how to try it without touching production;
- what changed in shared files;
- the rollback;
- what a production switch would require.

## 1. What a user can do today

| action | effect | production touched? |
|---|---|---|
| `python scripts/analyse_video.py … --identity-mode persistent` | the analysis is resolved with the persistent manager (provenance, confidence categories, review queue) | only that run's output |
| `python scripts/resolve_player_identity.py <session> --identity-mode persistent` | re-resolves a stored analysis (no perception re-run) | rewrites `outputs/analysis/<session>.json`; the pre-identity original is kept once in `outputs/analysis_pre_identity/` |
| coach dashboard → `?section=identity` | **assisted identity on a working copy** (`outputs/identity_review/<session>.json`): run, review uncertain segments with representative frames, answer "Player N / New player / Not a player", see the answer applied | **no**: the production analysis is not modified; answers go to the append-only store `outputs/identity_confirmations/<video_id>.jsonl` |
| enable `persistent.jersey_ocr` / `persistent.reid` | **refused** by config validation unless the model's registry entry is APPROVED (with `approved_by` and `approved_at`) | — |

The `identity` section is not in the sidebar or the mobile bar. It is reachable by deep link
while `persistent` is not the production mode.

## 2. The brief's configuration, mapped

The brief sketches `identity: {mode, automatic_assignment, user_confirmation, reid,
jersey_ocr, camera_cut_recovery, tracklet_stitching, same_kit_protection,
false_merge_protection}`. In this repository the identity mode has always been
`player_identity.mode`, so the switches live in `player_identity.persistent` in
`config/player_identity.yaml`:

| brief | here | shipped |
|---|---|---|
| `identity.mode` | `player_identity.mode` | `legacy` |
| `automatic_assignment` | `persistent.automatic_assignment` (false: automatic cross-cut decisions become suggestions in the review queue) | true (within mode persistent) |
| `user_confirmation` | `persistent.user_confirmation` | true |
| `reid.enabled` | `persistent.reid.enabled` + `provider` (authoritative over `v6.reid`) | false |
| `jersey_ocr.enabled` | `persistent.jersey_ocr.enabled` + `provider` (authoritative over `v6.jersey`) | false |
| `camera_cut_recovery.enabled` | `persistent.camera_cut_recovery.enabled` (false: cross-cut associations become suggestions) | true |
| `tracklet_stitching.enabled` | `persistent.tracklet_stitching.enabled` (false: no gap is bridged within a shot) | true |
| `same_kit_protection.enabled` | `persistent.same_kit_protection.enabled` (KILL switch for V5.1's same-kit keys) | true |
| `false_merge_protection.enabled` | `persistent.false_merge_protection.enabled` (KILL switch for V5.1 inertia / confirmation and V6-P purity) | true |

**Per-feature metadata** (enabled, version, model, thresholds, licence status, approval status)
is reported in every resolution under `persistent.features`.

- Licence and approval are read from `config/player_identity_jersey.yaml` /
  `player_identity_reid.yaml`, never from this file. A second, editable copy of an approval
  would be a way to forge one.
- With the brief's example (mode `legacy`), every persistent switch is inert: legacy ignores
  the section.

## 3. Files

**Added**

- `src/identity/persistent_identity_manager.py`: the API facade
  (`PersistentIdentityManager`), the anchor resolver (`CrossCutResolverPersistent`, a
  subclass of V6-P), provenance, confidence categories, the review queue, representative
  frames and overlay labels.
- `src/identity/identity_confirmations.py`: answers, the append-only store, user constraints,
  and the cross-video registry (`video_identity_id`; `persistent_user_player_id` only on a
  person's confirmation; proposals are never links).
- `src/identity/reid_provider.py`: the pluggable ReID interface (OFF; registry-governed).
- `streamlit_app/services/identity_review_service.py`,
  `streamlit_app/dashboard/views/identity_review.py`: the assisted-identity screen.
- Scripts: `scripts/persistent_identity_{benchmark,readiness,reproduce,amend,e2e_check}.py`.
- Tests: `src/tests/test_persistent_identity_manager.py`.
- Reports: `PLAYER_IDENTITY_IMPLEMENTATION_BASELINE.md` and this set.
  `PLAYER_IDENTITY_V6P_{BENCHMARK,FAILURE_ANALYSIS,PERFORMANCE}.md` are the V6-P reports that
  previously held these file names, archived byte-for-byte.

**Changed (additively; every earlier mode reproduces exactly)**

| file | change |
|---|---|
| `src/identity/player_identity.py` | `MODE_PERSISTENT`; `DEFAULTS["persistent"]`, `_check_persistent`, `_derive_persistent`; dispatch in `finalize()`; for mode persistent only: the `persistent` block, `provenance` per `track_map` row, `fork()` carrying answers, `_participants()` honouring a person's confirmation |
| `config/player_identity.yaml` | the `persistent:` section; mode comment; default `legacy` |
| `src/components/player_identity.py`, `scripts/analyse_video.py`, `scripts/resolve_player_identity.py` | `persistent` accepted as an identity mode |
| `src/identity/player_identity_overlay.py` | persistent rows drawn as `PLAYER_N / ID: … / SRC: …`; other modes unchanged |
| `streamlit_app/dashboard/components/navigation.py`, `streamlit_app/dashboard/app.py` | the hidden `identity` section |
| `scripts/player_identity_hardening_performance.py` | `--persistent` modes |
| `scripts/player_identity_production_attribution.py` | docstring points to the archived V6-P failure analysis |

**Untouched**:

- the detector, ByteTrack, Kalman / recovery and the in-pipeline `StableIdentityManager`;
- pose, racket, shuttle, contact, stroke and rally;
- the AI Coach;
- the annotation contract, the frozen stroke artefacts, and every existing schema (all
  additions are new keys of mode `persistent` only);
- `player_identity_v5.py`, `_v5_1.py`, `_v6.py`, `_production.py`, `track_purity.py`.

**Registrations**: the V3 / V4 / V5 registrations and the V5.1 protocol pin
`player_identity.py`, the yaml and `components/player_identity.py`.
`scripts/persistent_identity_amend.py` appends one documented amendment per moved file. It
refuses unless `persistent_reproduction.json` shows every earlier mode identical **on exactly
the file hashes being amended to**.

## 4. Rollback

One line:

```yaml
player_identity:
  mode: legacy      # (it already is)
```

- Identity is a post-pass over stored frame records, so rolling back re-resolves without
  re-running perception.
- Raw `local_track_id` stays in the `.jsonl`, `track_players` keeps the per-track records,
  and every `track_map` row keeps `track_id` and `segment_id`.
- A person's answers are kept in the store; they are simply not read by any other mode.

## 5. What a production switch would require

Every gate in `PERSISTENT_READINESS.json` must pass, and the status must be
`READY_FOR_PRODUCTION`. That cannot happen while:

1. **The labels are model-made.** Two reviewers with the `player_identity_annotation` scope must
   label segment → semantic player blindly and independently, and the result must be frozen.
   The current annotation tool cannot provide independent second review (F-ANN-1: a shared
   store, everyone's labels shown as "yours"); that needs a contract change, outside this
   brief.
2. **The benchmark gates pass**, in particular G3 (same-kit false merges zero on the frozen
   safety set). The legacy, V4 and V5.1 within-shot merges on `upload_85833c4c32` are not
   removed by anything in this work (see the failure analysis).
3. **A product decision**: is asking the user part of the production workflow? The anchors
   are what make coverage grow without false merges, and they need a person.

Only a separate, explicit change may then set `player_identity.mode: persistent`.
