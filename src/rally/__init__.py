"""
Rally detection and segmentation.

WHAT THIS PACKAGE IS FOR
    Turning a stream of contact events and per-frame perception evidence into rally
    intervals, and MEASURING those intervals against real annotated boundaries.

WHY IT IS SEPARATE FROM `src/components/rally_segmentation.py`
    That module is a declared finite state machine over shuttle/player/court availability.
    It works, it is bounded, and it is deliberately gated off. It is left untouched.

    This package differs in what it anchors on. The existing layer's own report records a
    football clip producing three rally candidates - the same count as real badminton -
    because shuttle visibility and court validity do not discriminate the sport. A CONTACT
    EVENT is a far stronger badminton prior, so this implementation is contact-anchored and
    treats shuttle visibility as supporting evidence rather than as the primary signal.

MODULES
    rally_corpus_loader  real rally boundaries with provenance preserved, and the
                         frame-containment join that binds contacts to rallies
    state_machine        the deterministic IDLE -> ACTIVE -> END_CANDIDATE -> COMPLETE
                         machine, with hysteresis and failure isolation
    segmenter            drives the machine over a video and emits Phase 13 rally records
    calibrate            fits the temporal thresholds against ground truth, on TRAIN only
    evaluate             boundary metrics: frame error, temporal IoU, precision/recall/F1
"""
from __future__ import annotations

PACKAGE_VERSION = "rally/1"

# Boundary provenance. Kept as three values, never collapsed: a boundary a human annotated,
# a boundary this system predicted, and a boundary computed from something else are
# different kinds of fact, and Phase 14 forbids treating them as equivalent.
BOUNDARY_GROUND_TRUTH = "ground_truth"
BOUNDARY_PREDICTED = "predicted"
BOUNDARY_DERIVED = "derived"
BOUNDARY_SOURCES = (BOUNDARY_GROUND_TRUTH, BOUNDARY_PREDICTED, BOUNDARY_DERIVED)
