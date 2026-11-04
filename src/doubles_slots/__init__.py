"""
Four canonical doubles player slots (`doubles_slots/1`): near / near2 and far / far2.

    assign   per-frame detections -> at most two slots per court half, with every rejection kept
    roles    front / back and formation per side, from geometry, debounced
    validate coverage, per-slot recall, teleports, handovers, tracking confidence
    records  movement, speed, coverage and duration per SLOT, by the project's own analytics
    run      the whole layer over a stored analysis's frame records (cached, persisted)

WHY. The persistent identity layer (src/components/player_identity) may split one tracker id into
several identities (purity splits at appearance or camera changes) and then report more
participants than a doubles match has (PLAYER_IDENTITY_ANOMALY). A doubles match has exactly four
players, two per half, and nobody crosses the net during a rally: this layer assigns detections to
four slots under those constraints, so a split, a dropped id or a false positive cannot become a
fifth player. It runs on the stored per-frame records (the RF-DETR detections and ByteTrack ids
the pipeline wrote) and never re-runs a model.

Adapted from COURTSIDE (jayclim/BadmintonAI @5c356f05, src/badminton/doubles/track.py, roles.py,
validate.py, MIT, (c) 2026 J. Lim; its notice is LICENSE_COURTSIDE.txt in the COURTSIDE
visualization package): persistence by tracker id, velocity-predicted recovery with a gap-scaled
radius, an exact optimal assignment of recovery and cold fill together, sticky court halves, the
two largest detections per half, hysteresis roles and the teleport check. Changed for this
project: its YOLO pose input is replaced by the stored records; its court frame (origin near-left)
by this project's (origin FAR-left, y toward the near baseline, net at y = 6.7 m).

SLOT NAMES ARE PERSISTENCE TAGS, NOT PEOPLE. A slot keeps one physical player for as long as the
evidence allows; where a slot changes hands without a geometric recovery (a cold fill after a long
gap or a camera change) the frames after it are flagged IDENTITY_UNCERTAIN, never claimed.
"""
