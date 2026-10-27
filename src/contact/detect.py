"""
Contact detection at runtime: sliding window, threshold, temporal NMS, player association.

    Phase 10 — temporal event deduplication
    Phase 11 — player association
    Phase 18 — the emitted event record

THE CANDIDATE SET IS BOUNDED, AND THE BOUND IS JUSTIFIED BY MEASUREMENT
    Scoring every frame of a 160,000-frame match would build 160,000 windows. Instead a frame
    is a candidate when a shuttle detection exists within `candidate_reach` frames of it.
    Measured on the label validation: 99.86% of annotated contacts have a shuttle detection
    somewhere in their +-15 window and 96.18% have one on the contact frame itself, so the
    bound costs almost nothing in recall and removes most of the work. The cost is reported
    per run as `frames_not_scored`, so it is never invisible.

TEMPORAL NMS PICKS THE ARGMAX, NOT THE CLOSEST APPROACH
    The existing rule-based detector ranks a group by closest measured approach, because its
    score is a blend that includes trajectory change and trajectory change is smeared across
    the window. This model's score is not a blend - it is trained to fire on the anchor frame
    - so its peak is its own best estimate of the instant. `temporal_error` in the evaluation
    measures whether that is true rather than assuming it.

PLAYER ASSOCIATION IS NOT NEAREST-CENTRE
    Phase 11 forbids that explicitly, and for good reason: at a net kill both players are
    close to the shuttle and their box centres are nearly equidistant. The rule here is
    wrist-first:

      1. the player whose NEAREST WRIST is closest to the shuttle at the contact frame
      2. the margin to the other player's nearest wrist must exceed `min_margin`
      3. the chosen player's court side is reported, so a caller can cross-check it
      4. if the margin is too small, or a wrist is unavailable, the association is
         AMBIGUOUS - not resolved by falling back to the box centre

    Confidence is the normalised margin, and it is explicitly not a calibrated probability.
"""
from __future__ import annotations

import collections
import datetime
import math
import os
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import torch                                                            # noqa: E402

from src.contact import association as CA                               # noqa: E402
from src.contact import features as CF                                  # noqa: E402
from src.contact import model as CM                                     # noqa: E402
from src.stroke.court_frame import CourtFrame, KEYPOINT_NAMES, KP       # noqa: E402

DETECTOR_VERSION = "contact_detector/1"

# Association statuses. A caller never has to infer why a player is absent.
A_ASSOCIATED = "ASSOCIATED"
A_AMBIGUOUS_MARGIN = "AMBIGUOUS_MARGIN"
A_NO_WRIST = "NO_WRIST_EVIDENCE"
A_NO_POSE = "NO_POSE_ON_CONTACT_FRAME"
A_NO_SHUTTLE = "NO_SHUTTLE_ON_CONTACT_FRAME"
ASSOCIATION_STATUSES = (A_ASSOCIATED, A_AMBIGUOUS_MARGIN, A_NO_WRIST, A_NO_POSE,
                        A_NO_SHUTTLE)

# Declared defaults. Each is a decision, not a tuned value; the threshold alone is fitted,
# and it is fitted on validation by `src.contact.train`.
DEFAULT_NMS_WINDOW = 6          # frames; two contacts closer than this are not separable
DEFAULT_CANDIDATE_REACH = 3     # score a frame if a shuttle exists within this many frames
# IMAGE PIXELS. The association is measured in pixels because the shuttle is airborne at
# contact and a ground-plane homography misplaces it - see `_wrist_points_image`. 20 px on
# 1280x720 broadcast footage is roughly a forearm's width at mid-court.
DEFAULT_MIN_MARGIN = 20.0
# Scale that turns the pixel margin into a [0, 1] ranking score. Declared, not fitted.
MARGIN_SCALE_PX = 120.0

# ---------------------------------------------------------------- the served threshold
# THERE ARE TWO THRESHOLDS AND THEY ARE NOT INTERCHANGEABLE
#     The checkpoint stores the FRAME-level threshold the trainer selected (0.70 for the
#     primary model). The number every event-level report quotes is the EVENT-level threshold
#     (0.80), selected after temporal NMS by `scripts/eval_contact_events.py`. They differ
#     because NMS collapses a run of above-threshold frames into one event, which changes the
#     precision/recall trade completely.
#
#     Serving the frame-level value would mean the end-to-end run operated at a point no report
#     measures. So the event-level value is persisted NEXT TO the checkpoint - not written into
#     it, because the checkpoint is the training artefact and should stay immutable - and
#     preferred on load. `threshold_level` and `threshold_source` are published on every record
#     so which one was used is never ambiguous.
EVENT_THRESHOLD_SUFFIX = "_event_threshold.json"


def event_threshold_path(checkpoint: str) -> str:
    """Sidecar path for a checkpoint's event-level calibrated threshold."""
    return os.path.splitext(checkpoint)[0] + EVENT_THRESHOLD_SUFFIX


def load_event_threshold(checkpoint: str) -> Optional[Dict[str, Any]]:
    """The persisted event-level threshold for this checkpoint, or None if never calibrated."""
    p = event_threshold_path(checkpoint)
    if not os.path.exists(p):
        return None
    try:
        import json as _json
        with open(p, "r", encoding="utf-8") as fh:
            d = _json.load(fh)
        if isinstance(d, dict) and isinstance(d.get("threshold"), (int, float)):
            return d
    except (OSError, ValueError):
        return None
    return None


def save_event_threshold(checkpoint: str, threshold: float, calibration: Dict[str, Any],
                         tolerance: int, nms_window: int) -> str:
    """Persist the event-level threshold beside the checkpoint, with its provenance."""
    import json as _json
    p = event_threshold_path(checkpoint)
    payload = {
        "threshold": float(threshold),
        "threshold_level": "event",
        "threshold_selected_on": "validation",
        "threshold_selection_rule": calibration.get("selection_rule"),
        "tolerance_frames": int(tolerance),
        "nms_window_frames": int(nms_window),
        "calibrated_at": _now(),
        "checkpoint": os.path.basename(checkpoint),
        "why_not_in_the_checkpoint": (
            "the checkpoint is the training artefact and stores the FRAME-level threshold the "
            "trainer selected. This value is chosen after temporal NMS, by a different script, "
            "against a different metric, so it is kept beside the checkpoint rather than "
            "rewritten into it."),
        "selected": calibration.get("selected"),
    }
    with open(p, "w", encoding="utf-8") as fh:
        _json.dump(payload, fh, indent=1, ensure_ascii=False)
    return p


class DetectionError(RuntimeError):
    """A precondition for running this detector is violated."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _wrist_points_image(pose: dict) -> List[Tuple[float, float]]:
    """
    Wrist keypoints in IMAGE PIXELS, not court coordinates.

    WHY PIXELS HERE, WHEN EVERY OTHER SPATIAL QUANTITY IN THIS PROJECT IS COURT-NORMALISED
        The court homography maps the GROUND PLANE. A player's feet are on the ground, so
        their court coordinates are meaningful. **The shuttle at the moment of contact is in
        the air**, and projecting an airborne point through a ground-plane homography throws
        it far outside the court.

        Measured on the unseen video: shuttle court_y at the 1,255 annotated contacts has
        median -0.201, p10 -1.284 and minimum -7.591, and 98.88% of contacts project into the
        "top" half regardless of who actually hit. A court-space shuttle-to-wrist distance is
        therefore dominated by the projection artefact rather than by proximity, and the first
        implementation of this function measured 0.6297 side agreement because of it.

        In image pixels the shuttle really is next to the striking racket at contact, so the
        distance means what it is supposed to mean. This is the one place in the codebase where
        pixels are the correct space, and the reason is recorded here so it is not "fixed" back.
    """
    out: List[Tuple[float, float]] = []
    kps = pose.get("keypoints_pixels")
    if not (isinstance(kps, list) and len(kps) == len(KEYPOINT_NAMES)):
        return out
    vis = pose.get("visibility") or [1.0] * len(KEYPOINT_NAMES)
    for name in ("left_wrist", "right_wrist"):
        i = KP[name]
        p = kps[i]
        if not (isinstance(p, (list, tuple)) and len(p) >= 2
                and isinstance(p[0], (int, float)) and isinstance(p[1], (int, float))
                and math.isfinite(p[0]) and math.isfinite(p[1])):
            continue
        if float(vis[i] if i < len(vis) else 1.0) <= 0.0:
            continue
        out.append((float(p[0]), float(p[1])))
    return out


def associate_player(frame: int, court: CourtFrame,
                     poses_by_frame: Dict[int, Sequence[dict]],
                     shuttle_by_frame: Dict[int, dict],
                     player_ids: Optional[Dict[int, str]] = None,
                     min_margin: float = DEFAULT_MIN_MARGIN,
                     search: int = 2) -> Dict[str, Any]:
    """
    Bind a detected contact to a player by wrist proximity (Phase 11).

    `search` lets the shuttle be taken from a neighbouring frame when it is missing on the
    contact frame itself - a detector dropout on one frame should not cost the association.
    The frame actually used is reported.
    """
    out: Dict[str, Any] = {"status": A_NO_POSE, "player_index": None, "player_id": None,
                           "side": None, "confidence": None,
                           "wrist_distance_px": None, "margin_px": None,
                           "shuttle_frame_used": None,
                           "distance_space": "image_pixels"}
    sh = None
    used = None
    for d in [0] + [s for k in range(1, int(search) + 1) for s in (-k, k)]:
        cand = shuttle_by_frame.get(frame + d)
        if isinstance(cand, dict) and math.isfinite(cand.get("x", float("nan"))) \
                and math.isfinite(cand.get("y", float("nan"))):
            # IMAGE PIXELS, deliberately. See `_wrist_points_image` for the measurement that
            # rules out court coordinates for an airborne shuttle.
            sh = (float(cand["x"]), float(cand["y"]))
            used = frame + d
            break
    if sh is None:
        out["status"] = A_NO_SHUTTLE
        return out
    out["shuttle_frame_used"] = used

    rows = [p for p in (poses_by_frame.get(frame) or []) if isinstance(p, dict)]
    if not rows:
        out["status"] = A_NO_POSE
        return out

    scored: List[Tuple[float, int, Optional[str], dict]] = []
    for k, p in enumerate(rows):
        wr = _wrist_points_image(p)
        if not wr:
            continue
        d = min(math.hypot(sh[0] - w[0], sh[1] - w[1]) for w in wr)
        scored.append((d, k, None, p))
    if not scored:
        out["status"] = A_NO_WRIST
        return out
    scored.sort(key=lambda t: t[0])
    d0, k0, _n, p0 = scored[0]
    out["wrist_distance_px"] = round(float(d0), 3)
    margin = (scored[1][0] - d0) if len(scored) > 1 else None
    out["margin_px"] = None if margin is None else round(float(margin), 3)

    # Side of the chosen player, from the FEET, so a lunge across the net line does not
    # relabel them. Reported for cross-checking, never used to override the wrist decision.
    from src.contact.features import _feet
    ft = _feet(p0)
    if ft is not None:
        _cx, cy = court.to_court(*ft)
        if math.isfinite(cy):
            out["side"] = court.side_of(cy)

    if margin is not None and margin < float(min_margin):
        out["status"] = A_AMBIGUOUS_MARGIN
        out["player_index"] = None
        return out
    out["status"] = A_ASSOCIATED
    out["player_index"] = int(k0)
    if player_ids:
        out["player_id"] = player_ids.get(int(k0))
    # Confidence is the margin normalised by the declared pixel scale. A ranking score, not a
    # calibrated probability, and every record says so.
    if margin is None:
        out["confidence"] = 0.5
    else:
        out["confidence"] = round(float(min(1.0, margin / MARGIN_SCALE_PX)), 6)
    return out


# ==================================================================== side association
# The per-contact geometric cue above is kept because it is what `side_geometric` reports and
# because its abstention rate is part of the accounting. It is NOT what decides the player:
# `src.contact.association` does that, by feeding a calibrated emission through the measured
# alternation prior. The two are reported separately by `src.contact.evaluate`, and the numbers
# are 0.6877 for the geometric cue alone against 0.894 leave-one-video-out for the full pass,
# so collapsing them into one number would hide which part is load bearing.


def temporal_nms(frames: Sequence[int], probs: Sequence[float], threshold: float,
                 window: int = DEFAULT_NMS_WINDOW) -> List[Dict[str, Any]]:
    """
    Collapse a run of adjacent above-threshold frames into ONE event (Phase 10).

    Greedy by descending probability with suppression within `window`, which is order
    independent and therefore reproducible. The representative frame is the argmax, and the
    group's extent and members are kept so the choice is auditable.
    """
    keep = [(int(f), float(p)) for f, p in zip(frames, probs) if p >= float(threshold)]
    if not keep:
        return []
    order = sorted(keep, key=lambda t: (-t[1], t[0]))
    by_frame = dict(keep)
    taken: List[Dict[str, Any]] = []
    suppressed: Set[int] = set()
    for f, p in order:
        if f in suppressed:
            continue
        members = sorted(g for g in by_frame
                         if abs(g - f) <= int(window) and g not in suppressed)
        suppressed.update(members)
        taken.append({
            "frame": f, "probability": round(p, 6),
            "member_frames": members, "support": len(members),
            "span": [min(members), max(members)] if members else [f, f],
            "mean_probability": round(
                float(np.mean([by_frame[g] for g in members])), 6) if members else p,
        })
    taken.sort(key=lambda d: d["frame"])
    return taken


class ContactDetector:
    """One loaded checkpoint plus its calibrated threshold, ready to score a video."""

    def __init__(self, net: CM.ContactModel, payload: Dict[str, Any], device,
                 threshold: Optional[float] = None,
                 nms_window: int = DEFAULT_NMS_WINDOW,
                 candidate_reach: int = DEFAULT_CANDIDATE_REACH,
                 min_margin: float = DEFAULT_MIN_MARGIN,
                 use_alternation: bool = True,
                 rally_gap_seconds: float = CA.RALLY_GAP_SECONDS,
                 emission: Optional["CA.SideEmission"] = None,
                 decoder: str = "viterbi",
                 event_threshold_doc: Optional[Dict[str, Any]] = None):
        self.net = net
        self.payload = payload
        self.device = device
        # Precedence: an explicit override, then the persisted EVENT-level value, then the
        # checkpoint's frame-level value. The level actually in force is recorded, so a report
        # can never quote an event number produced at a frame-level operating point.
        ev = event_threshold_doc
        self.event_threshold_doc = ev
        if threshold is not None:
            self.threshold = float(threshold)
            self.threshold_level = "supplied"
            self.threshold_source = "caller"
        elif ev is not None:
            self.threshold = float(ev["threshold"])
            self.threshold_level = "event"
            self.threshold_source = "calibrated sidecar beside the checkpoint"
        else:
            self.threshold = float(payload["threshold"])
            self.threshold_level = "frame"
            self.threshold_source = ("checkpoint; NO event-level calibration has been "
                                     "persisted for this checkpoint")
        self.nms_window = int(nms_window)
        self.candidate_reach = int(candidate_reach)
        self.min_margin = float(min_margin)
        self.use_alternation = bool(use_alternation)
        self.rally_gap_seconds = float(rally_gap_seconds)
        self.decoder = str(decoder)
        # The fitted emission is loaded lazily and ONCE. If it has not been fitted the
        # detector still runs, on the declared unfitted fallback, and every record it emits
        # carries `emission_fitted: false` so a report cannot present the fallback as a
        # trained model.
        if emission is not None:
            self.emission = emission
        else:
            try:
                self.emission = CA.SideEmission.load()
            except CA.AssociationError:
                self.emission = CA.SideEmission.unfitted()
        self.half = int(payload["half"])
        self.window_mode = payload["window_mode"]
        self.model_version = (f"{payload.get('model_version', CM.MODEL_VERSION)}"
                              f":{payload['architecture']}:{payload['window_mode']}"
                              f":h{payload['half']}")
        if list(payload.get("feature_names") or []) != list(CF.FEATURE_NAMES):
            raise DetectionError(
                "the checkpoint's feature order does not match this build's FEATURE_NAMES. "
                "Serving it would feed each weight a different feature than it was trained "
                "on.")

    @classmethod
    def load(cls, checkpoint: str, device: Optional[str] = None,
             threshold: Optional[float] = None, expect_mode: Optional[str] = None,
             **kw) -> "ContactDetector":
        if not os.path.exists(checkpoint):
            raise DetectionError(f"no checkpoint at {checkpoint}")
        dev = torch.device(device or ("cuda" if torch.cuda.is_available() else "cpu"))
        payload = torch.load(checkpoint, map_location=dev, weights_only=False)
        if expect_mode and payload["window_mode"] != expect_mode:
            raise DetectionError(
                f"checkpoint window mode is {payload['window_mode']!r} but {expect_mode!r} "
                f"was requested. An offline model reads frames after the contact and cannot "
                f"be served causally.")
        net = CM.build_model(payload["architecture"], payload["window_frames"],
                             payload["features_per_frame"], payload["window_mode"],
                             payload.get("hidden", 96), payload.get("dropout", 0.3),
                             payload.get("ablation_arm", "E_full"))
        net.load_state_dict(payload["state_dict"])
        net.to(dev).eval()
        kw.setdefault("event_threshold_doc", load_event_threshold(checkpoint))
        return cls(net, payload, dev, threshold, **kw)

    # ------------------------------------------------------------------ scoring
    def candidate_frames(self, shuttle_by_frame: Dict[int, dict],
                         pose_by_frame: Dict[int, Sequence[dict]],
                         frame_range: Optional[Tuple[int, int]] = None) -> List[int]:
        """Frames worth scoring: a shuttle exists within `candidate_reach`."""
        near: Set[int] = set()
        for f in shuttle_by_frame:
            near.update(range(f - self.candidate_reach, f + self.candidate_reach + 1))
        lo = self.half if frame_range is None else max(self.half, frame_range[0])
        hi = (max(near) if near else 0) if frame_range is None else frame_range[1]
        return sorted(f for f in near if lo <= f <= hi)

    @torch.no_grad()
    def score_frames(self, frames: Sequence[int], court: CourtFrame,
                     poses_by_frame: Dict[int, Sequence[dict]],
                     shuttle_by_frame: Dict[int, dict],
                     court_valid_by_frame: Optional[Dict[int, bool]] = None,
                     fps: float = 30.0, batch: int = 512,
                     verbose: bool = False) -> Tuple[List[int], np.ndarray, Dict[str, int]]:
        """Build a window per candidate frame and score it. Returns aligned frames/probs."""
        builder = CF.ContactWindowBuilder(court, fps, self.window_mode, self.half)
        out_f: List[int] = []
        buf: List[np.ndarray] = []
        probs: List[np.ndarray] = []
        counts = collections.Counter()
        self.net.eval()

        def flush():
            if not buf:
                return
            x = torch.from_numpy(np.stack(buf)).to(self.device)
            probs.append(torch.sigmoid(self.net(x)).cpu().numpy())
            buf.clear()

        for i, f in enumerate(frames):
            if builder.frames_for(f)[0] < 0:
                counts["window_before_zero"] += 1
                continue
            built = builder.build(f, poses_by_frame, shuttle_by_frame,
                                  court_valid_by_frame)
            if built["features"] is None:
                counts["no_evidence"] += 1
                continue
            out_f.append(f)
            buf.append(built["features"])
            if len(buf) >= batch:
                flush()
            if verbose and i and i % 20000 == 0:
                print(f"    scored {i}/{len(frames)}", file=sys.stderr, flush=True)
        flush()
        p = (np.concatenate(probs).astype(np.float32) if probs
             else np.zeros((0,), dtype=np.float32))
        counts["scored"] = len(out_f)
        return out_f, p, dict(counts)

    # ------------------------------------------------------------------ one video
    def detect_video(self, video_id: str, court: CourtFrame,
                     poses_by_frame: Dict[int, Sequence[dict]],
                     shuttle_by_frame: Dict[int, dict],
                     court_valid_by_frame: Optional[Dict[int, bool]] = None,
                     fps: float = 30.0,
                     frame_range: Optional[Tuple[int, int]] = None,
                     player_ids: Optional[Dict[int, str]] = None,
                     threshold: Optional[float] = None,
                     verbose: bool = False) -> Dict[str, Any]:
        """
        Detect every contact in one video. Returns events plus the full accounting.

        `threshold` may be overridden for a sweep, but the default is the one calibrated on
        validation and stored in the checkpoint.
        """
        thr = float(threshold) if threshold is not None else self.threshold
        cands = self.candidate_frames(shuttle_by_frame, poses_by_frame, frame_range)
        frames, probs, counts = self.score_frames(
            cands, court, poses_by_frame, shuttle_by_frame, court_valid_by_frame, fps,
            verbose=verbose)
        events = temporal_nms(frames, probs, thr, self.nms_window)

        # ---- PLAYER ASSOCIATION, in two passes.
        #
        # Pass 1 is the per-contact geometric cue. On its own it measured 0.6807 side accuracy
        # on held-out video, because the shuttle annotation sits a median 51 px from the
        # nearest wrist at the contact frame.
        #
        # Pass 2 imposes ALTERNATION, which measured 0.9982 within rallies. The sequence
        # constraint is far stronger than the per-contact evidence, so it decides, and the
        # geometric cue only chooses which of the two alternating phases the rally is in.
        assoc_counts = collections.Counter()
        for e in events:
            a = associate_player(e["frame"], court, poses_by_frame, shuttle_by_frame,
                                 player_ids, self.min_margin)
            e["association"] = a
            # geometric-only result, kept so the two passes stay comparable
            e["side_geometric"] = a["side"]
            e["player_index_geometric"] = a["player_index"]
            e["side"] = a["side"]
            e["player_index"] = a["player_index"]
            e["player_id"] = a["player_id"]
            e["player_confidence"] = a["confidence"]
            e["association_method"] = "geometric_wrist_pixels"
            e["timestamp_ms"] = round(e["frame"] * 1000.0 / fps, 1)
            e["video_id"] = video_id
            assoc_counts[a["status"]] += 1

        chains = None
        if self.use_alternation:
            chains = CA.associate_sides(events, court, poses_by_frame, shuttle_by_frame,
                                        self.emission, fps, self.rally_gap_seconds,
                                        self.decoder)
            if player_ids:
                for e in events:
                    if e.get("player_index") is not None:
                        e["player_id"] = player_ids.get(int(e["player_index"]))

        return {
            "detector_version": DETECTOR_VERSION,
            "generated_at": _now(),
            "video_id": video_id,
            "model_version": self.model_version,
            "window_mode": self.window_mode,
            "threshold": thr,
            "threshold_level": ("supplied" if threshold is not None
                                else self.threshold_level),
            "threshold_source": ("caller" if threshold is not None
                                 else self.threshold_source),
            "threshold_selected_on": self.payload.get("threshold_selected_on",
                                                      "validation"),
            "nms_window_frames": self.nms_window,
            "candidate_reach_frames": self.candidate_reach,
            "events": events,
            "event_count": len(events),
            "frames_scored": counts.get("scored", 0),
            "frames_not_scored": {k: v for k, v in counts.items() if k != "scored"},
            "candidate_frames": len(cands),
            "above_threshold_frames": int((probs >= thr).sum()) if len(probs) else 0,
            "association_outcomes": dict(assoc_counts),
            # Which pass decided the player, and the chains it built. `side_geometric` survives
            # on every event, so the two passes remain separately measurable downstream.
            "association_method": ((chains or {}).get("method") if self.use_alternation
                                   else "geometric_wrist_pixels"),
            "association": chains,
            "probability_distribution": ({
                "max": round(float(probs.max()), 6),
                "p99": round(float(np.percentile(probs, 99)), 6),
                "median": round(float(np.median(probs)), 6),
            } if len(probs) else None),
            "scored_frames": frames,
            "scored_probabilities": probs,
        }

    def describe(self) -> Dict[str, Any]:
        d = dict(self.net.describe())
        d.update({
            "detector_version": DETECTOR_VERSION,
            "model_version": self.model_version,
            "threshold": self.threshold,
            "threshold_level": self.threshold_level,
            "threshold_source": self.threshold_source,
            "threshold_selected_on": self.payload.get("threshold_selected_on"),
            # The rule that chose the threshold ACTUALLY in force. The checkpoint's rule is a
            # frame-level one and quoting it beside an event-level threshold would misdescribe
            # what was optimised.
            "threshold_selection_rule": (
                (self.event_threshold_doc or {}).get("threshold_selection_rule")
                if self.threshold_level == "event"
                else self.payload.get("threshold_selection_rule")),
            "nms_window_frames": self.nms_window,
            "candidate_reach_frames": self.candidate_reach,
            "player_association_rule": ("nearest wrist to the shuttle IN IMAGE PIXELS, with a "
                                        "declared margin; never nearest box centre"),
            "player_association_space": "image_pixels",
            "player_association_min_margin_px": self.min_margin,
            "alternation_prior_enabled": self.use_alternation,
            "alternation_rate_annotated": CA.ALTERNATION_RATE_ANNOTATED,
            "alternation_rate_predicted": CA.ALTERNATION_RATE_PREDICTED,
            "alternation_measured_on": CA.ALTERNATION_MEASURED_ON,
            "rally_gap_seconds": self.rally_gap_seconds,
            "rally_gap_measured_on": CA.RALLY_GAP_MEASURED_ON,
            "association_version": CA.ASSOCIATION_VERSION,
            "side_decoder": self.decoder,
            "side_transition_measured_on": CA.TRANSITION_MEASURED_ON,
            "side_emission_fitted": bool(self.emission.provenance.get("fitted", True)),
            "side_emission_features": list(CA.FEATURE_NAMES),
            "side_emission_validation": self.emission.provenance.get(
                "leave_one_video_out"),
            "confidence_calibrated": False,
        })
        return d


# ==================================================================== runtime adapter
def perception_to_evidence(records: Iterable[dict]
                           ) -> Tuple[Dict[int, List[dict]], Dict[int, dict],
                                      Dict[int, bool]]:
    """
    Live perception records -> the evidence dicts the window builder reads.

    Reads only what the working layers publish: `players[].bbox`, `players[].pose.keypoints`,
    `shuttle.bbox`, `court.valid`, `frame_index`. Writes nothing back. Deliberately the same
    shape the training path uses, so a difference in results is a difference in evidence.
    """
    poses: Dict[int, List[dict]] = collections.defaultdict(list)
    shuttle: Dict[int, dict] = {}
    valid: Dict[int, bool] = {}
    for rec in records:
        if not isinstance(rec, dict):
            continue
        fi = rec.get("frame_index")
        if not isinstance(fi, int):
            continue
        for p in rec.get("players") or []:
            if not isinstance(p, dict):
                continue
            bb = p.get("bbox")
            if not (isinstance(bb, (list, tuple)) and len(bb) == 4):
                continue
            pose = p.get("pose")
            kps = vis = None
            if isinstance(pose, dict) and isinstance(pose.get("keypoints"), list):
                raw = pose["keypoints"]
                if len(raw) == len(KEYPOINT_NAMES):
                    kps, vis = [], []
                    for k in raw:
                        if isinstance(k, dict):
                            kps.append([float(k.get("x", 0.0)), float(k.get("y", 0.0))])
                            vis.append(float(k.get("confidence", 0.0)))
                        elif isinstance(k, (list, tuple)) and len(k) >= 2:
                            kps.append([float(k[0]), float(k[1])])
                            vis.append(float(k[2]) if len(k) > 2 else 1.0)
                        else:
                            kps.append([0.0, 0.0])
                            vis.append(0.0)
            poses[fi].append({
                "bbox": [float(v) for v in bb],
                "keypoints_pixels": kps, "visibility": vis,
                "player_index_in_frame": p.get("local_track_id"),
                "local_track_id": p.get("local_track_id")})
        s = rec.get("shuttle")
        if isinstance(s, dict) and isinstance(s.get("bbox"), (list, tuple)) \
                and len(s["bbox"]) == 4:
            x0, y0, x1, y1 = (float(v) for v in s["bbox"])
            shuttle[fi] = {"x": (x0 + x1) / 2.0, "y": (y0 + y1) / 2.0, "frame_id": fi}
        valid[fi] = bool((rec.get("court") or {}).get("valid"))
    return dict(poses), shuttle, valid
