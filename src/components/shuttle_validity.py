"""
SHUTTLE VALIDITY / CONFOUNDER GATE.

THE ONE QUESTION THIS ANSWERS
    "Is this shuttle detection an independent shuttle, or is it the detector firing on a
    racket head (or another known confounder)?"

WHY IT EXISTS — THE MEASURED FAILURE IT ADDRESSES
    The shuttle detector runs at measured precision 0.728. A racket head is small, bright
    and shuttle-coloured in this footage, so it is a natural place for a false positive to
    land. When that happens the shuttle box sits INSIDE the racket box, the
    shuttle-to-racket gap is zero, and PLAYER_RACKET_SHUTTLE_ASSOCIATION's evidence term
    saturates at exactly 1.0 — the same value a genuine contact produces.

    Measured on 6,491 frames: 169 of 2,384 shuttle detections (7.1%) have their centre
    inside a racket box; 135 (5.7%) are almost wholly inside one. That is the candidate
    population.

WHY A THRESHOLD CANNOT FIX IT DOWNSTREAM, AND WHY THIS LAYER IS UPSTREAM
    A true shuttle at a racket and a false positive on a racket produce IDENTICAL geometry.
    No acceptance threshold on that geometry separates them, because the geometry is the
    same. Separation has to come from evidence the association layer does not have, applied
    BEFORE association is attempted. That is the whole architectural argument for this
    component, and if the evidence turns out not to separate the classes then the honest
    output of this work is a measurement, not a gate.

WHAT THIS IS NOT
    Not hit detection. Not contact detection. Not a shuttle re-detector. It never edits a
    detection, never moves a box, and never invents a shuttle.

STRUCTURE
    Evidence extraction (`extract_evidence`) is deliberately SEPARATE from the decision
    policy (`ShuttleValidityPolicy`). Extraction is measurable on its own, every field can
    be ablated, and a signal that turns out not to discriminate can be dropped from the
    policy without touching the extractor that measured it.
"""
from __future__ import annotations

import collections
import dataclasses
import math
from typing import Dict, List, Optional, Sequence, Tuple

# --------------------------------------------------------------------------- statuses
VALID_SHUTTLE = "VALID_SHUTTLE"
REJECTED_RACKET_CONFOUNDER = "REJECTED_RACKET_CONFOUNDER"
REJECTED_OTHER_CONFOUNDER = "REJECTED_OTHER_CONFOUNDER"
AMBIGUOUS = "AMBIGUOUS"
NOT_EVALUATED = "NOT_EVALUATED"
VALIDITY_STATUSES = (VALID_SHUTTLE, REJECTED_RACKET_CONFOUNDER,
                     REJECTED_OTHER_CONFOUNDER, AMBIGUOUS, NOT_EVALUATED)

# Statuses that a downstream consumer may treat as a usable shuttle. AMBIGUOUS is NOT one
# of them, and it is not silently discarded either - it is published as itself so a
# consumer can decide, and so the rate is measurable.
USABLE_STATUSES = (VALID_SHUTTLE,)

# ---------------------------------------------------------------------- reason codes
R_DISABLED = "SHUTTLE_VALIDITY_DISABLED"
R_NOT_MEASURED = "SHUTTLE_VALIDITY_POLICY_NOT_MEASURED"
R_COMPONENT_FAILED = "SHUTTLE_VALIDITY_COMPONENT_FAILED"
R_NO_SHUTTLE = "NO_SHUTTLE_DETECTED_THIS_FRAME"
R_SHUTTLE_GEOMETRY_INVALID = "SHUTTLE_GEOMETRY_INVALID"
R_NO_RACKET_EVIDENCE = "NO_RACKET_IN_FRAME_SO_NO_CONFOUNDER_EVIDENCE"
R_NO_OVERLAP = "NO_MEANINGFUL_RACKET_OVERLAP"
R_ATTACHED = "OVERLAPS_A_RACKET_AND_MOVES_WITH_IT"
R_OVERLAP_UNRESOLVED = "OVERLAPS_A_RACKET_AND_EVIDENCE_DOES_NOT_RESOLVE_IT"
R_INDEPENDENT = "OVERLAPS_A_RACKET_BUT_MOVES_INDEPENDENTLY"
# Used only by ablation arms that enable those terms. Neither is part of the shipped
# default policy: confidence was measured non-discriminative (AUC 0.655, 85% range
# overlap) and appearance was measured non-discriminative on the labelled crops.
R_LOW_CONFIDENCE = "DETECTOR_CONFIDENCE_BELOW_FLOOR"
R_APPEARANCE = "APPEARANCE_MATCHES_A_RACKET_HEAD"
VALIDITY_REASONS = (R_DISABLED, R_NOT_MEASURED, R_COMPONENT_FAILED, R_NO_SHUTTLE,
                    R_SHUTTLE_GEOMETRY_INVALID, R_NO_RACKET_EVIDENCE, R_NO_OVERLAP,
                    R_ATTACHED, R_OVERLAP_UNRESOLVED, R_INDEPENDENT,
                    R_LOW_CONFIDENCE, R_APPEARANCE)

# The policy version is published on every record. A consumer that cached a decision made
# under an older rule can tell; and `resolve_shuttle_validity_config` refuses a version it
# does not implement rather than silently applying a different policy under an old name.
POLICY_VERSION = "shuttle_validity/1"
SUPPORTED_POLICY_VERSIONS = (POLICY_VERSION,)


def _finite(*vals) -> bool:
    for v in vals:
        try:
            if not math.isfinite(float(v)):
                return False
        except (TypeError, ValueError):
            return False
    return True


def valid_box(b) -> bool:
    if b is None or len(b) < 4 or not _finite(*b[:4]):
        return False
    return float(b[2]) > float(b[0]) and float(b[3]) > float(b[1])


def centre(b) -> Tuple[float, float]:
    return ((float(b[0]) + float(b[2])) / 2.0, (float(b[1]) + float(b[3])) / 2.0)


def diag(b) -> float:
    return math.hypot(float(b[2]) - float(b[0]), float(b[3]) - float(b[1]))


def iou(a, b) -> float:
    x1, y1 = max(a[0], b[0]), max(a[1], b[1])
    x2, y2 = min(a[2], b[2]), min(a[3], b[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    inter = w * h
    ua = ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter)
    return inter / ua if ua > 0 else 0.0


def containment(inner, outer) -> float:
    """Fraction of `inner`'s area inside `outer`. For a shuttle box against a racket box
    this is far more informative than IoU: the boxes differ in area by roughly 10x
    (measured medians 161 px^2 vs 1,688 px^2), so a shuttle can be WHOLLY inside a racket
    and still have IoU below 0.1."""
    x1, y1 = max(inner[0], outer[0]), max(inner[1], outer[1])
    x2, y2 = min(inner[2], outer[2]), min(inner[3], outer[3])
    w, h = max(0.0, x2 - x1), max(0.0, y2 - y1)
    area = (float(inner[2]) - float(inner[0])) * (float(inner[3]) - float(inner[1]))
    return 0.0 if area <= 0 else min(1.0, (w * h) / area)


def gap_to_box(point, box) -> float:
    px, py = point
    dx = max(float(box[0]) - px, 0.0, px - float(box[2]))
    dy = max(float(box[1]) - py, 0.0, py - float(box[3]))
    return math.hypot(dx, dy)


# ===================================================================== the evidence
@dataclasses.dataclass
class ShuttleValidityEvidence:
    """
    Everything measurable about one shuttle detection's relationship to the rackets in the
    same frame, and to the recent past.

    EVERY FIELD IS OPTIONAL AND NONE MEANS ABSENT, NEVER ZERO. "No temporal history" and
    "the relative motion was zero" are opposite facts about a confounder, and a schema that
    collapsed them would destroy the only signal this component is built on.

    `evidence_complete` says whether the fields the ENABLED policy terms need are all
    present. It is not "all fields are populated" - a policy that uses only geometry is
    complete without motion.
    """
    # ---- the detection itself
    shuttle_confidence: Optional[float] = None
    shuttle_bbox: Optional[List[float]] = None
    shuttle_area_px: Optional[float] = None

    # ---- static racket relationship
    racket_count: int = 0
    overlapping_racket_count: int = 0
    max_racket_iou: Optional[float] = None
    shuttle_inside_racket: Optional[float] = None          # containment in [0, 1]
    shuttle_centre_inside_racket: Optional[bool] = None
    nearest_racket_index: Optional[int] = None
    nearest_racket_distance_px: Optional[float] = None
    nearest_racket_distance_normalised: Optional[float] = None   # by racket diagonal
    area_ratio_shuttle_over_racket: Optional[float] = None

    # ---- temporal
    temporal_history_available: bool = False
    temporal_frame_count: int = 0

    # ---- relative motion (STEP 4). NOT global shuttle displacement.
    relative_motion_available: bool = False
    shuttle_motion_px: Optional[float] = None
    racket_motion_px: Optional[float] = None
    shuttle_racket_relative_motion_px: Optional[float] = None
    relative_motion_normalised: Optional[float] = None      # by racket diagonal
    attached_to_racket_score: Optional[float] = None        # 1 = perfectly attached

    # ---- appearance (STEP 5), optional and off unless measured
    appearance_available: bool = False
    appearance_score: Optional[float] = None

    # ---- how much the two detectors disagree about what this pixel region is
    detector_conflict_score: Optional[float] = None

    evidence_complete: bool = False

    def to_dict(self) -> dict:
        def r(v, n=4):
            return None if v is None else round(float(v), n)
        return {
            "shuttle_confidence": r(self.shuttle_confidence),
            "shuttle_area_px": r(self.shuttle_area_px, 2),
            "racket_count": int(self.racket_count),
            "overlapping_racket_count": int(self.overlapping_racket_count),
            "max_racket_iou": r(self.max_racket_iou),
            "shuttle_inside_racket": r(self.shuttle_inside_racket),
            "shuttle_centre_inside_racket": (None
                                             if self.shuttle_centre_inside_racket is None
                                             else bool(self.shuttle_centre_inside_racket)),
            "nearest_racket_index": (None if self.nearest_racket_index is None
                                     else int(self.nearest_racket_index)),
            "nearest_racket_distance_px": r(self.nearest_racket_distance_px, 2),
            "nearest_racket_distance_normalised": r(
                self.nearest_racket_distance_normalised),
            "area_ratio_shuttle_over_racket": r(self.area_ratio_shuttle_over_racket),
            "temporal_history_available": bool(self.temporal_history_available),
            "temporal_frame_count": int(self.temporal_frame_count),
            "relative_motion_available": bool(self.relative_motion_available),
            "shuttle_motion_px": r(self.shuttle_motion_px, 2),
            "racket_motion_px": r(self.racket_motion_px, 2),
            "shuttle_racket_relative_motion_px": r(
                self.shuttle_racket_relative_motion_px, 2),
            "relative_motion_normalised": r(self.relative_motion_normalised),
            "attached_to_racket_score": r(self.attached_to_racket_score),
            "appearance_available": bool(self.appearance_available),
            "appearance_score": r(self.appearance_score),
            "detector_conflict_score": r(self.detector_conflict_score),
            "evidence_complete": bool(self.evidence_complete),
        }


def match_racket(prev_boxes: Sequence, box) -> Optional[int]:
    """
    Which racket in the PREVIOUS frame is the same physical racket as `box`?

    Racket detections are NOT tracked - there is no racket id - so relative motion needs a
    frame-to-frame correspondence and this is it: highest IoU, and only if there is any
    overlap at all. A racket that moved further than its own width between frames yields no
    match and therefore NO relative-motion evidence, which is reported as absent rather
    than guessed. That is the conservative direction: a missed match costs a measurement, a
    wrong match would fabricate one.
    """
    best_i, best_v = None, 0.0
    for i, b in enumerate(prev_boxes or []):
        if not valid_box(b):
            continue
        v = iou(box, b)
        if v > best_v:
            best_i, best_v = i, v
    return best_i


def extract_evidence(shuttle: Optional[dict], rackets: Sequence[dict],
                     history: Optional[Sequence[dict]] = None,
                     overlap_min: float = 0.0,
                     appearance=None) -> Optional[ShuttleValidityEvidence]:
    """
    Measure one shuttle detection against this frame's rackets and the recent past.

    `history` is a bounded list of `{"frame_index", "shuttle_bbox", "racket_bboxes"}` for
    preceding frames, most recent LAST. Returns None only when there is no usable shuttle
    box at all; every other absence is a null FIELD, so that "we could not measure it" and
    "we measured it and it was zero" stay distinguishable.
    """
    if not isinstance(shuttle, dict) or not valid_box(shuttle.get("bbox")):
        return None
    sb = [float(v) for v in shuttle["bbox"]]
    ev = ShuttleValidityEvidence(
        shuttle_confidence=(float(shuttle["confidence"])
                            if _finite(shuttle.get("confidence")) else None),
        shuttle_bbox=[round(v, 2) for v in sb],
        shuttle_area_px=(sb[2] - sb[0]) * (sb[3] - sb[1]))

    boxes = [d.get("bbox") for d in (rackets or []) if isinstance(d, dict)]
    boxes = [b for b in boxes if valid_box(b)]
    ev.racket_count = len(boxes)
    if not boxes:
        # No racket in frame: there is no racket-confounder evidence to have. That is an
        # ABSENCE, not a clean bill of health, and the policy treats it as such.
        ev.evidence_complete = False
        return ev

    sc = centre(sb)
    ious = [iou(sb, b) for b in boxes]
    conts = [containment(sb, b) for b in boxes]
    gaps = [gap_to_box(sc, b) for b in boxes]
    j = min(range(len(boxes)), key=lambda k: (gaps[k], -conts[k]))
    ev.max_racket_iou = max(ious)
    ev.shuttle_inside_racket = max(conts)
    ev.shuttle_centre_inside_racket = gaps[j] == 0.0
    ev.overlapping_racket_count = sum(1 for c in conts if c > overlap_min)
    ev.nearest_racket_index = j
    ev.nearest_racket_distance_px = gaps[j]
    rdiag = diag(boxes[j])
    ev.nearest_racket_distance_normalised = (gaps[j] / rdiag) if rdiag > 0 else None
    rarea = (boxes[j][2] - boxes[j][0]) * (boxes[j][3] - boxes[j][1])
    ev.area_ratio_shuttle_over_racket = (ev.shuttle_area_px / rarea) if rarea > 0 else None
    # How strongly the two detectors disagree about this region: high when a small bright
    # object is claimed by BOTH a shuttle box and a racket box.
    ev.detector_conflict_score = min(1.0, max(0.0, float(ev.shuttle_inside_racket)))

    # ---- STEP 4: RELATIVE motion. Deliberately NOT global shuttle displacement, which was
    # measured non-discriminative in an earlier task (TRUE p50 10.81 px/frame vs FALSE
    # 10.87). The quantity here is how much the shuttle moved RELATIVE TO THE SAME RACKET.
    hist = [h for h in (history or []) if isinstance(h, dict)]
    ev.temporal_frame_count = len(hist)
    ev.temporal_history_available = bool(hist)
    if hist:
        prev = hist[-1]
        pb = prev.get("shuttle_bbox")
        prev_rackets = prev.get("racket_bboxes") or []
        k = match_racket(prev_rackets, boxes[j])
        if valid_box(pb) and k is not None and valid_box(prev_rackets[k]):
            pc = centre(pb)
            prc = centre(prev_rackets[k])
            rc = centre(boxes[j])
            ev.shuttle_motion_px = math.hypot(sc[0] - pc[0], sc[1] - pc[1])
            ev.racket_motion_px = math.hypot(rc[0] - prc[0], rc[1] - prc[1])
            # offset of the shuttle from the racket centre, now vs then
            dx = (sc[0] - rc[0]) - (pc[0] - prc[0])
            dy = (sc[1] - rc[1]) - (pc[1] - prc[1])
            rel = math.hypot(dx, dy)
            if _finite(rel):
                ev.relative_motion_available = True
                ev.shuttle_racket_relative_motion_px = rel
                ev.relative_motion_normalised = (rel / rdiag) if rdiag > 0 else None
                if ev.relative_motion_normalised is not None:
                    # 1.0 = the shuttle held exactly its position on the racket.
                    ev.attached_to_racket_score = math.exp(
                        -max(ev.relative_motion_normalised, 0.0))

    if appearance is not None and _finite(appearance):
        ev.appearance_available = True
        ev.appearance_score = float(appearance)

    ev.evidence_complete = True
    return ev


# ======================================================================== the policy
class ShuttleValidityPolicy:
    """
    Three states, and no fallback threshold anywhere.

        DISABLED      nothing is evaluated; the schema key is absent.
        NOT_MEASURED  enabled with a required threshold null -> every frame resolves to
                      NOT_EVALUATED, loudly, rather than a default deciding what is a
                      shuttle.
        CONFIGURED    enabled and fully specified.

    FAIL CLOSED means something specific here. This gate can only ever REMOVE shuttle
    detections from the downstream path, so a broken configuration must not be able to
    remove any: an unusable policy evaluates nothing and passes everything through
    untouched, and the ConfigError fires at load time so it cannot be missed.
    """

    REQUIRED = ("overlap_threshold", "attached_threshold", "ambiguity_margin")

    def __init__(self, cfg: Optional[dict] = None):
        c = dict(cfg or {})
        self.enabled = bool(c.get("enabled", False))
        self.mode = str(c.get("mode", "experimental"))
        self.action = str(c.get("action", "observe"))
        self.policy_version = str(c.get("policy_version", POLICY_VERSION))
        # containment above which a detection is even CONSIDERED a possible confounder
        self.overlap_threshold = c.get("overlap_threshold")
        # attachment above which an overlapping detection is called a racket confounder
        self.attached_threshold = c.get("attached_threshold")
        # band around `attached_threshold` inside which the answer is AMBIGUOUS
        self.ambiguity_margin = c.get("ambiguity_margin")
        self.use_relative_motion = bool(c.get("use_relative_motion", True))
        self.use_appearance = bool(c.get("use_appearance", False))
        self.appearance_threshold = c.get("appearance_threshold")
        # ---- ABLATION SWITCHES (STEP 6). These exist so the ablation runs the REAL
        # decision path with terms turned off, rather than a parallel reimplementation of
        # it. This project has already been burned once by a sweep that reimplemented the
        # rule and by an ablation that silently received no input; both are structural
        # errors, and sharing this class with the harness is the structural fix.
        #
        # The shipped production defaults are geometry ON, motion ON, confidence OFF,
        # appearance OFF, which reproduces the original decision path exactly.
        self.use_geometry = bool(c.get("use_geometry", True))
        self.use_confidence = bool(c.get("use_confidence", False))
        self.confidence_threshold = c.get("confidence_threshold")
        # What to do with an overlapping detection that has NO motion evidence. Default is
        # AMBIGUOUS: with no way to tell, saying "valid" would be the confounder's answer
        # and saying "confounder" would be the shuttle's.
        self.no_evidence_status = str(c.get("no_evidence_status", AMBIGUOUS))
        self.history_frames = int(c.get("history_frames", 4))
        self.missing = [k for k in self.REQUIRED if c.get(k) is None]
        # A term that is switched on but has no threshold cannot decide anything. Recorded
        # rather than raised here, because this class is also constructed by the harness
        # for ablations that deliberately probe incomplete configurations; the production
        # path raises in `resolve_shuttle_validity_config` at config-load time instead.
        if self.use_confidence and self.confidence_threshold is None:
            self.missing = self.missing + ["confidence_threshold"]
        if self.use_appearance and self.appearance_threshold is None:
            self.missing = self.missing + ["appearance_threshold"]
        if self.use_geometry and self.overlap_threshold is None \
                and "overlap_threshold" not in self.missing:
            self.missing = self.missing + ["overlap_threshold"]

    @property
    def state(self) -> str:
        if not self.enabled:
            return "DISABLED"
        return "NOT_MEASURED" if self.missing else "CONFIGURED"

    @property
    def usable(self) -> bool:
        return self.state == "CONFIGURED"

    def decide(self, ev: Optional[ShuttleValidityEvidence]) -> Tuple[str, str,
                                                                     Optional[float]]:
        """(status, reason, score) - the production entry point. See `decide_verbose`."""
        status, reason, score, _terms = self.decide_verbose(ev)
        return status, reason, score

    def decide_verbose(self, ev: Optional[ShuttleValidityEvidence]
                       ) -> Tuple[str, str, Optional[float], Dict[str, object]]:
        """
        (status, reason, score, terms_reached). ONE rule, in ONE place, shared by production
        and by the ablation harness.

        The score is the ATTACHMENT evidence, in [0, 1], and it is NOT a calibrated
        probability of anything - it is `exp(-relative motion / racket diagonal)` and
        nothing more. A REJECTION may carry a score; that number is the evidence FOR the
        rejection.

        `terms_reached` names every term that was ENABLED and actually consumed a value, and
        is what makes STEP 6's "the ablated feature really reached the scoring path" a
        checkable fact rather than an assumption. A term that is enabled but finds its
        evidence absent appears with value None, so "switched off", "switched on but
        starved" and "switched on and used" are three distinguishable states.
        """
        terms: Dict[str, object] = {}
        if self.use_confidence:
            terms["confidence"] = None
        if self.use_geometry:
            terms["geometry"] = None
        if self.use_relative_motion:
            terms["relative_motion"] = None
        if self.use_appearance:
            terms["appearance"] = None

        if ev is None:
            return NOT_EVALUATED, R_SHUTTLE_GEOMETRY_INVALID, None, terms

        # ---- CONFIDENCE TERM. Deliberately first and deliberately able to reject on its
        # own, because ablation A is "detector confidence only" and it has to be a real
        # decision path for the ablation to mean anything. Measured AUC 0.655 with 85%
        # range overlap - this is expected to fail, and the ablation is how that is shown.
        if self.use_confidence:
            conf = ev.shuttle_confidence
            if conf is not None:
                terms["confidence"] = float(conf)
                if float(conf) < float(self.confidence_threshold):
                    return (REJECTED_OTHER_CONFOUNDER, R_LOW_CONFIDENCE, float(conf),
                            terms)

        if ev.racket_count == 0:
            # Nothing to be confounded WITH. This is not a positive verdict on the
            # detection - an OTHER_CONFOUNDER (crowd, LED screen, floor marking) is still
            # possible and this layer has no evidence about it.
            return VALID_SHUTTLE, R_NO_RACKET_EVIDENCE, None, terms

        # ---- GEOMETRY TERM. Decides only whether the confounder question is LIVE. It can
        # never reject on its own, and that is the whole point: a real shuttle at a racket
        # and a false positive on a racket produce identical containment, which is measured
        # here (a REAL_SHUTTLE at containment 1.0 and all 8 RACKET_CONFOUNDERs at
        # containment 1.0). Ablation B therefore cannot separate the classes by
        # construction, and reports that rather than a number that looks like skill.
        cont = ev.shuttle_inside_racket or 0.0
        if self.use_geometry:
            terms["geometry"] = float(cont)
            if cont < float(self.overlap_threshold):
                return VALID_SHUTTLE, R_NO_OVERLAP, None, terms

        # ---- RELATIVE MOTION TERM. The primary hypothesis, and therefore evaluated FIRST
        # among the resolving terms. Ordering matters and is deliberate: if appearance were
        # allowed to reject first it would short-circuit motion entirely, and an ablation
        # arm combining the two would silently never evaluate motion at all. That is the
        # precise failure the brief warns about, and it was actually observed in this
        # component's first ablation run before the order was fixed.
        score = ev.attached_to_racket_score if self.use_relative_motion else None
        if self.use_relative_motion and ev.relative_motion_available and score is not None:
            terms["relative_motion"] = float(score)
            thr = float(self.attached_threshold)
            margin = float(self.ambiguity_margin)
            if score >= thr + margin:
                return REJECTED_RACKET_CONFOUNDER, R_ATTACHED, score, terms
            if score <= thr - margin:
                return VALID_SHUTTLE, R_INDEPENDENT, score, terms
            return AMBIGUOUS, R_OVERLAP_UNRESOLVED, score, terms

        # ---- APPEARANCE TERM. A FALLBACK, reached only when motion could not resolve the
        # candidate. That is where it would have to earn its place: 3 of the 8 labelled
        # confounders carry no motion evidence at all, so the no-motion branch is exactly
        # the gap a second signal would need to fill.
        if self.use_appearance and ev.appearance_available \
                and ev.appearance_score is not None:
            av = float(ev.appearance_score)
            terms["appearance"] = av
            if av >= float(self.appearance_threshold):
                return REJECTED_RACKET_CONFOUNDER, R_APPEARANCE, av, terms
            return VALID_SHUTTLE, R_INDEPENDENT, av, terms

        # No resolving evidence. NEVER promoted to VALID: with no way to tell, "valid" is
        # the confounder's answer and "confounder" is the shuttle's.
        return self.no_evidence_status, R_OVERLAP_UNRESOLVED, None, terms

    def to_dict(self) -> dict:
        return {"enabled": self.enabled, "state": self.state, "mode": self.mode,
                "action": self.action,
                "policy_version": self.policy_version,
                "overlap_threshold": self.overlap_threshold,
                "attached_threshold": self.attached_threshold,
                "ambiguity_margin": self.ambiguity_margin,
                "use_geometry": self.use_geometry,
                "use_confidence": self.use_confidence,
                "confidence_threshold": self.confidence_threshold,
                "use_relative_motion": self.use_relative_motion,
                "use_appearance": self.use_appearance,
                "appearance_threshold": self.appearance_threshold,
                "no_evidence_status": self.no_evidence_status,
                "history_frames": self.history_frames,
                "unmeasured_parameters": list(self.missing)}


def empty_record(status: str = NOT_EVALUATED, reason: str = R_DISABLED,
                 version: str = POLICY_VERSION) -> dict:
    return {"shuttle_validity_status": status, "shuttle_validity_score": None,
            "shuttle_validity_evidence": None, "decision_reason": reason,
            "policy_version": version}


# ==================================================================== the gate
class ShuttleValidityGate:
    """
    One instance per video. Frame-synchronous, streaming, CPU-only.

    BOUNDED: the history is a `deque(maxlen=history_frames)` of small dicts, so its size is
    a function of the configured window and not of video length. The identity layer once
    claimed bounded memory from a 630-frame run and was wrong by 10.4 MB over 54,000
    frames; this one is bounded by construction and checked by a soak.

    It NEVER edits a detection. `evaluate` returns a verdict; whether anything downstream
    acts on it is the caller's decision and is itself configurable.
    """

    def __init__(self, cfg: Optional[dict] = None):
        self.policy = ShuttleValidityPolicy(cfg)
        self._history = collections.deque(maxlen=max(1, self.policy.history_frames))
        self._shot_id: Optional[int] = None
        self.frame_index = -1
        self.counts = collections.Counter()
        self.reasons = collections.Counter()
        self.frames_seen = 0
        self.frames_with_shuttle = 0
        self.evaluated = 0
        # STEP 3 / STEP 6 instrumentation. `terms_enabled` counts how often each term was
        # switched on and asked for a value; `terms_reached` counts how often it actually
        # got one. A term whose reached count is 0 while its enabled count is high is a
        # starved ablation arm, and this is what makes that visible instead of letting it
        # be reported as a result.
        self.terms_enabled = collections.Counter()
        self.terms_reached = collections.Counter()
        self.evidence_available = collections.Counter()

    def evaluate(self, shuttle: Optional[dict], rackets: Sequence[dict],
                 frame_index: int, shot_id: Optional[int] = None,
                 is_shot_boundary: bool = False, appearance=None) -> dict:
        """One frame, one verdict. Never raises on data."""
        self.frame_index = int(frame_index)
        self.frames_seen += 1
        # Across a cut the camera changed, so a racket correspondence from before it is a
        # statement about different footage.
        if is_shot_boundary or (self._shot_id is not None and shot_id != self._shot_id):
            self._history.clear()
        self._shot_id = shot_id

        if not self.policy.enabled:
            return self._finish(empty_record(NOT_EVALUATED, R_DISABLED))
        if not self.policy.usable:
            return self._finish(empty_record(NOT_EVALUATED, R_NOT_MEASURED))

        boxes = [d.get("bbox") for d in (rackets or []) if isinstance(d, dict)]
        boxes = [b for b in boxes if valid_box(b)]

        if shuttle is None:
            rec = self._finish(empty_record(NOT_EVALUATED, R_NO_SHUTTLE,
                                            self.policy.policy_version))
            self._push(None, boxes)
            return rec

        self.frames_with_shuttle += 1
        ev = extract_evidence(shuttle, rackets, list(self._history),
                              appearance=appearance)
        status, reason, score, terms = self.policy.decide_verbose(ev)
        for name, value in terms.items():
            self.terms_enabled[name] += 1
            if value is not None:
                self.terms_reached[name] += 1
        if ev is not None:
            for name, present in (
                    ("racket_in_frame", ev.racket_count > 0),
                    ("temporal_history", ev.temporal_history_available),
                    ("relative_motion", ev.relative_motion_available),
                    ("appearance", ev.appearance_available)):
                if present:
                    self.evidence_available[name] += 1
        self.evaluated += 1
        rec = {"shuttle_validity_status": status,
               "shuttle_validity_score": (None if score is None
                                          else round(float(score), 4)),
               "shuttle_validity_evidence": (None if ev is None else ev.to_dict()),
               "decision_reason": reason,
               "policy_version": self.policy.policy_version}
        out = self._finish(rec)
        self._push(shuttle.get("bbox") if isinstance(shuttle, dict) else None, boxes)
        return out

    def _push(self, shuttle_bbox, racket_boxes):
        self._history.append({"frame_index": self.frame_index,
                              "shuttle_bbox": (list(shuttle_bbox)
                                               if valid_box(shuttle_bbox) else None),
                              "racket_bboxes": [list(b) for b in racket_boxes]})

    def _finish(self, rec: dict) -> dict:
        self.counts[rec["shuttle_validity_status"]] += 1
        self.reasons[rec["decision_reason"]] += 1
        return rec

    def stats(self) -> dict:
        return {**self.policy.to_dict(),
                "frames_seen": int(self.frames_seen),
                "frames_with_shuttle": int(self.frames_with_shuttle),
                "evaluated": int(self.evaluated),
                "status_counts": {k: int(v) for k, v in sorted(self.counts.items())},
                "reason_counts": {k: int(v) for k, v in sorted(self.reasons.items())},
                # STEP 3 / STEP 6: what was asked for vs what was actually obtained.
                "terms_enabled": {k: int(v) for k, v in sorted(self.terms_enabled.items())},
                "terms_reached": {k: int(v) for k, v in sorted(self.terms_reached.items())},
                "starved_terms": sorted(k for k in self.terms_enabled
                                        if self.terms_reached[k] == 0),
                "evidence_available": {k: int(v) for k, v
                                       in sorted(self.evidence_available.items())},
                "history_held": len(self._history),
                "history_capacity": self._history.maxlen}
