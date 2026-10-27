"""
Learned temporal contact detection.

WHY A NEW PACKAGE RATHER THAN A CHANGE TO `src/components/contact_detection.py`
    That component is a rule-based geometric gate chain and it is a WORKING, shipped,
    governed layer. It is left untouched and is re-measured under its own calibrated config
    as the baseline to beat (`reports/contact_detection_failure_audit.md` §2).

    This package answers the same question with different evidence. The audit established
    that the rule-based detector fails because it makes contact a function of RACKET
    DETECTION - a missed racket box at the instant of contact erases the contact - and
    because the pose quality policy forbids it from reading the one signal that would
    localise a contact independently.

WHAT THIS DETECTOR DELIBERATELY DOES NOT USE
    RACKET. BFMD publishes no racket annotation family, so a supervised detector trained on
    BFMD cannot use racket features at all. That is the point: the resulting model cannot
    inherit the racket dependency that breaks the existing one. The wrist is used as the
    racket-bearing hand's position, which is what the racket box was standing in for.

MODULES
    labels            contact label loading and validation against available evidence
    features          per-frame feature extraction and the temporal window
    dataset           positives, hard negatives, video-level splits
    model             MLP / GRU / TCN over the window, plus the rule-based baseline wrapper
    train             training with the recall-first objective
    detect            sliding-window inference, threshold, temporal NMS, player association
    evaluate          P/R/F1, temporal error, per-stroke-type recall, ablation
"""
from __future__ import annotations

PACKAGE_VERSION = "contact/1"

# The two window modes, kept apart for the same reason as in the stroke package: a model
# that reads frames after the contact cannot be served in a live pipeline.
MODE_OFFLINE = "offline"
MODE_ONLINE = "online"
WINDOW_MODES = (MODE_OFFLINE, MODE_ONLINE)
