"""
Multi-cue identity evidence for the hybrid identity layer (reports/HYBRID_IDENTITY_MULTI_CUE_DESIGN.md).

    roster.py       the match roster: stable roster player ids, display / printed names, jersey
                    numbers (missing or duplicated allowed), source and verification status,
                    version (sha256) and an append-only audit history
    text.py         jersey-number and printed-name evidence: per-read provenance, correlation-
                    aware multi-frame consensus (independent VIEWS, never adjacent frames),
                    contradiction detection, roster verification, crop-association guards
    shoes.py        shoe colour / appearance: pose-anchored left/right shoe regions, grey-world
                    white balance, chroma distribution + dominant colours, quality; SUPPORTING
                    evidence only
    extract.py      the keyframe pass (V6 keyframe selection and providers): reads, features,
                    budgets, timeouts; never raises into identity
    fusion.py       one place where cues meet: per identity piece, per crossing event, per
                    camera cut and per existing identity - availability, agreement,
                    contradiction, roster consistency, a reasoned outcome or an abstention
    diagnostics.py  the structured diagnostic record of every identity decision

Nothing here assigns a persistent player id by itself. Cue decisions may change a crossing's
outcome only when `multi_cue.fusion.apply_to_crossings` is on, which validation allows only with
an owner-approved provider and a calibration record (none exists) - or inside a benchmark run.
"""
