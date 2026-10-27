"""
Four-player (doubles) stroke events: hit -> hitter -> stroke, as an isolated, DISABLED layer.

    pipeline.py   DoublesStrokePipeline: orchestrates EXISTING components, re-implements none
    contract.py   the event record (doubles_stroke_event/1) and its status vocabulary
    metrics.py    offline evaluation metrics (singles and doubles reported separately)

Reused, never forked: contact events (src/stroke_temporal/contact_adapter), the per-shot court
plan, trajectory and timeline (src/contact_events/production_layers.Context), the four-player
evidence windows (src/contact_events/player_evidence) and hitter attribution
(src/contact_events/doubles_attribution). Stroke classification on doubles has NO validated
model: every doubles event is `unsupported` until one exists.

Nothing in the perception pipeline, the router or a dashboard imports this package.
config/doubles_stroke_classification.json ships `enabled: false`.
"""
