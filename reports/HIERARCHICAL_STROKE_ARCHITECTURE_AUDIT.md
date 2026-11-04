# Phase 1 — current system audit

Nothing was deleted or replaced. This records what the hierarchy can reuse as-is.

## Reusable without modification

| Component | Location | Reuse |
| --- | --- | --- |
| Player RF-DETR | `runs/person_medium_768/` | direct |
| Racket RF-DETR | `runs/racket_medium_1152/` | direct |
| Shuttle RF-DETR | `runs/shuttle_medium_1024/` | direct |
| Court model | `outputs/court_full/production_all_clips/model/best.pt` | direct |
| Tracking | algorithm + thresholds, `configs/tracking.yaml` | direct |
| Pose | `usyd-community/vitpose-base-simple` @ `a93ac0c6…` | direct |
| Contact detector | `outputs/contact_models/contact_offline_h15_tcn_E_full.pt` | direct — the hierarchy starts *after* contact detection |
| 31-frame window builder | `src/stroke/feature_builder.py` | direct — 104 features × 31 frames is kept as the production interface |
| Serve annotation system | `streamlit_app/services/serve_annotation_service.py`, `serve_review_app.py` | direct — it feeds the serve subtype model |
| Reviewer registry + gate | `config/reviewer_registry.json`, `scripts/run_serve_annotation_gate.py` | direct |
| Split builder | `scripts/create_stroke_splits.py` | direct — MATCH unit already enforced |
| Media validator | `scripts/validate_stroke_media.py` | direct |

**The perception stack needs no change.** The redesign is entirely downstream of the
contact frame, which is why it is cheap.

## Replaced, not deleted

| What | Status |
| --- | --- |
| Flat 12-class checkpoint `BFMD_offline_tcn.pt` | **REJECTED**, preserved, still served by the dashboard |
| `stroke_display_taxonomy` mismatch reporting | retained — still correct while the legacy checkpoint is live |

## Incompatible interfaces

1. **The legacy checkpoint emits 12 classes; the canonical layer accepts 9.** Handled by
   keeping the legacy model behind its existing mismatch reporting rather than adapting it.
2. **ShuttleSet22 coordinates are the authors' court space**, not this pipeline's
   104-feature domain. Using them would mean a second unvalidated feature path, so the
   adapter carries them as provenance only.
3. **`frame_num` in ShuttleSet22 indexes the authors' own video copy** — no fps, no
   duration anchor, no checksum ships with it. Any future media acquisition must
   re-establish alignment per match.

## Duplicated functionality found

- `data/shuttleset22` and `badminton_dataset/raw/shuttleset/shuttleset22` are
  **byte-identical** (142 CSVs each). One corpus, two paths. The adapter reads one.

## Current dependencies

| Model | Depends on |
| --- | --- |
| Stroke family | contact detector, feature builder, BFMD family labels |
| Serve subtype | the above **plus** approved human serve annotations (0 today) |
| Non-serve stroke | contact detector, feature builder, BFMD six-class labels |

## Production blockers, in the order they bind

1. **BFMD licence RESTRICTED** — blocks all three models for production training.
2. **0 approved serve-subtype annotations** — blocks the serve model specifically.
3. **Uncertainty threshold undeclared** — `PROJECT_POLICY_REQUIRED`.
4. **Player overlap** — 9 players across 12 matches; player-independent generalization
   cannot be claimed.
