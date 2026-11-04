# PHASE 5F - Dataset acquisition

Generated 2026-10-01T05:12:42.462234+00:00.

Searched before anything was perceived: the Phase 4 manifest (`data/manifests/production_stroke_manifest.jsonl`), the serve source registry (`config/serve_source_registry.json`), the label contract (`config/stroke_attribute_schema.json`), the serve review store and the High Serve queue. No label was inferred: generic serves stay generic, long serve stays REVIEW_REQUIRED, block / push / kill stay out of the nine.

| Source | Video | Contact | 31-frame feasible | Classes it can add | Blocker |
|---|---|---|---|---|---|
| ShuttleSet (44 matches; 36 alignment PASS) | local, full matches | annotated hit frame, corroborated +-3 by flight onset | yes | Smash, Drop, Clear, Drive, Lift, Net Shot (CLASSIFIED); Low Serve (evidence rule) | none - sampled 350/class and perceived |
| BFMD (12 matches) | local | explicit | yes | Flick Serve (+27 never perceived before); Low Serve only via human review | 918 serves await serve-subtype review |
| FineBadminton-20K (70 matches; 29 local) | local / downloadable | hit START only (median 8 frames early) | yes with a human contact | High Serve (228 explicit) | human contact marks (0 of 249) |
| Fine-Badminton (Zenodo, 10 matches) | local | interval only | yes with a human contact | High Serve (21) | human contact; < 30 alone |
| BadmintonDB (9 matches, one player pair) | local | none (StrokeBegin/End s) | unproven | non-serve + Flick Serve (45) | alignment REVIEW 9/9 + no contact frame |
| VideoBadminton | clips only | none | NO - no pre-contact frames | - | - |
| ShuttleSet22 / S2 | none published | - | NO | - | no video |

ShuttleSet sample: {'generated_at': '2026-10-01T04:03:32.365664+00:00', 'per_class_budget': 350, 'seed': 20261001, 'aligned_matches': 36, 'pool': {'smash': 2094, 'drop': 2853, 'clear': 2500, 'drive': 1406, 'lift': 4593, 'net_shot': 6232}, 'sampled': {'smash': 350, 'drop': 350, 'clear': 350, 'drive': 350, 'lift': 350, 'net_shot': 350}, 'matches_sampled': {'smash': 36, 'drop': 36, 'clear': 36, 'drive': 36, 'lift': 36, 'net_shot': 36}, 'frames': 233100, 'rule': "per class: matches sorted, each match's events in a seeded random order, round-robin one event per match until 350; fixed before perception"}

ShuttleSet QC by class: {'smash': {'PENDING_PERCEPTION': 350}, 'drop': {'PENDING_PERCEPTION': 350}, 'clear': {'PENDING_PERCEPTION': 350}, 'drive': {'PENDING_PERCEPTION': 350}, 'lift': {'PENDING_PERCEPTION': 350}, 'net_shot': {'PENDING_PERCEPTION': 350}}; rejection reasons: {}

BFMD extra flick serves (outside the Phase 5E universe): {'events': 27, 'qc': {'PENDING_PERCEPTION': 27}}

## Human work that only a person can do

- **Low Serve in BFMD footage**: `.venv313/Scripts/streamlit run streamlit_app/serve_review_app.py --server.port 8532` (918 pending).
- **High Serve**: `.venv313/Scripts/streamlit run streamlit_app/high_serve_contact_app.py --server.port 8531` (249 deferred, 0 confirmed). Suggestions stay AUTOMATIC_SUGGESTION; nothing is confirmed automatically.

Every source remains LICENSE_BLOCKED; licence metadata unchanged; provenance is recorded per window before it enters the corpus.
