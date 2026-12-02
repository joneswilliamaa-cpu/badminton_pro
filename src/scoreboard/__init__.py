"""
Scoreboard OCR (`scoreboard_ocr/1`): read a match's on-screen scoreboard, frame by frame, and turn
the readings into a score history, rally winners, set boundaries and ends.

    ocr          calibration, glyph extraction, digit templates, one frame's reading
    score_state  temporal voting, score events, badminton rules, ends and end changes
    store        a resumable, cached run over a video, persisted beside the analysis
    synthetic    generated scoreboard frames with known scores (tests and demos only)

Algorithms adapted from COURTSIDE's broadcast overlay reader (jayclim/BadmintonAI @5c356f05,
src/badminton/scoreboard.py, MIT, (c) 2026 J. Lim; its notice is LICENSE_COURTSIDE.txt in the
COURTSIDE visualization package): glyphs as
connected components, numbers split at gaps, digits by normalised correlation against templates,
a change accepted only when consecutive samples agree, a winner only for a single +1, a set
boundary when a completed-set cell appears or both scores reset. What is NOT taken: its fixed
BWF-graphic geometry and its digit templates, which were harvested from BWF broadcasts with
ShuttleSet labels (third-party footage and research-only labels). Here the scoreboard is
calibrated per video and the templates are built from fonts or from frames the owner labels.

UNCERTAIN READINGS ARE NEVER ACCEPTED SILENTLY. Every digit carries its correlation and its margin
over the next-best digit; a reading below either bound is UNCERTAIN and takes no part in the score
history, and every uncertain or unreadable sample is counted and kept for inspection.
"""
from streamlit_app.security import boundary as _boundary  # noqa: E402

_boundary.activate()      # the scoreboard store is keyed by analysis id: same access mode
