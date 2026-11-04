# High Serve contact annotation (Phase 5C, workstream B)

The automatic contact estimator failed its validation (coverage 0.43, agreement 0.69 within +-3 frames), so a High Serve window is built only from a contact a registered reviewer marks by hand. Generated 2026-09-29T08:11:06.041015+00:00.

| Measure | Value |
|---|---|
| total candidates | 249 |
| reviewable (video present, hash verified, interval decodes) | 249 |
| annotated | 0 |
| contact confirmed | 0 |
| contact uncertain (reviewer) | 0 |
| pending human annotation | 249 |
| camera-cut rejected | 0 |
| court rejected | 0 |
| player rejected | 0 |
| shuttle rejected | 0 |
| feature failures | 0 |
| duplicates of already-counted serves | 0 |
| accepted | 0 |
| acceptance rate (of annotated) | n/a - nothing annotated yet |

## How to annotate

```
.venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py --server.port 8531
```

Then rerun `scripts/phase5c_serve_scale.py qc`; every CONFIRMED contact goes through the same 31-frame, cut, court, player, shuttle and feature checks.

- the reviewer picks their identity from `config/reviewer_registry.json` (ACTIVE only); no identity is invented. Accepted scopes: serve_contact_annotation or serve_subtype_annotation - the registry has no contact-specific scope today.
- the frame must lie inside the source interval; the tool steps +-1/+-5 frames, plays +-15 frames, shows a +-15-frame strip and the pipeline's player/shuttle boxes.
- the estimator's frame is shown as AUTOMATIC_SUGGESTION and is never saved as a contact; each record notes whether the reviewer's frame equals it.
- 13 regression examples (the same serve human-annotated by ShuttleSet on a frame-identical broadcast) keep the reference hidden until the reviewer saves.
- records are append-only in `data/annotations/high_serve_contact/annotations.jsonl`.
