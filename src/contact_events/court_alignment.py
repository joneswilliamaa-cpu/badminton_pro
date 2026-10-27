"""
Court alignment: ONE validated, shot-scoped court representation for every consumer that needs a
court - contact detection, stroke classification, player evidence, doubles attribution and the
contact -> persistent-player bridge. DISABLED by default (`config/court_identity_alignment.json`).

WHY
    Without it, one analysis can use three courts: the perception pipeline's per-frame court
    (records' court_position / court_half), the per-shot plan (flagged contact path), and the
    legacy first-valid court (contact_identity_service). A contact found through one court and
    matched to a player through another can be attributed to the wrong person.
    reports/COURT_IDENTITY_ALIGNMENT_DESIGN.md traces every point where they differ.

THE REPRESENTATION (`ShotCourt`, `court_alignment/1`)
    per camera shot: the contiguous runs it covers, the decoded frame size, the image quad of the
    court corners in the order far-left, far-right, near-right, near-left (CourtFrame's TL, TR,
    BR, BL; unit court y = 0 at the FAR baseline, net at 0.5), the number of agreeing candidates,
    their dispersion in metres, flags, and a fingerprint. A consumer asks for the court AT A
    FRAME; a frame outside every run, or in a shot without an aligned court, gets an ABSTENTION
    with its reason - never another shot's court, never a default.

STRICTER THAN THE /1 PLAN (every rule declared, none tuned)
    - the /1 candidate rules: non-finite, malformed, degenerate, non-convex (incl. self-
      intersecting and every non-canonical corner order), too small, flipped, mirrored,
      perspective-inverted; then the median, then revalidation (court_policy.check_quad /
      revalidate)
    - frame size: the decoded size, validated; detections of THIS shot must fit it (a frame-size
      change mid-video is caught per shot, not only globally)
    - consensus: at least MIN_CANDIDATES agreeing candidates. A median of fewer than three cannot
      out-vote one bad candidate, so fewer is AMBIGUOUS and abstains
    - consistency: the candidates must agree with their median court to within
      CONSISTENCY_TOLERANCE_M = 0.5 m (median corner deviation) - the court layer's own
      documented fit-residual bound ("fit residual exceeds 50 cm" is its invalidity rule). A
      camera that pans or zooms inside a shot has no single court, so the shot abstains
    - a court extending past the frame edge (a clipped near baseline is normal in broadcast) is
      ACCEPTED and flagged, not rejected
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.contact_events import court_policy as CP

ALIGNMENT_VERSION = "court_alignment/1"
CONFIG_SCHEMA = "court_identity_alignment/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEFAULT_PATH = os.path.join(ROOT, "config", "court_identity_alignment.json")
ENV = "COURT_IDENTITY_ALIGNMENT"

ALIGNED = "COURT_ALIGNED"
ABSTAIN = "COURT_ABSTAINED"
A_NO_RUN = "NO_RUN_FOR_FRAME"
A_FRAME_SIZE = "FRAME_DIMENSIONS_UNAVAILABLE"
A_SHOT_FRAME = "SHOT_DETECTIONS_EXCEED_FRAME"
A_NO_VALID = CP.U_NO_VALID
A_ALL_REJECTED = CP.U_ALL_REJECTED
A_AMBIGUOUS = "INSUFFICIENT_CONSENSUS"
A_INCONSISTENT = "INCONSISTENT_WITHIN_SHOT"
A_REVALIDATION = CP.U_REVALIDATION
A_NO_SHOT = CP.U_NO_SHOT

MIN_CANDIDATES = 3
CONSISTENCY_TOLERANCE_M = 0.5
SAMPLE_EVERY = 3


# ==================================================================== config (default off)
class AlignmentConfig:
    __slots__ = ("enabled", "source", "status", "errors")

    def __init__(self, enabled: bool, source: str, status: str, errors=None):
        self.enabled, self.source, self.status = bool(enabled), source, status
        self.errors = list(errors or [])

    def describe(self) -> Dict[str, Any]:
        return {"schema": CONFIG_SCHEMA, "enabled": self.enabled, "status": self.status,
                "source": os.path.basename(self.source) if self.source else None,
                "errors": list(self.errors), "alignment_version": ALIGNMENT_VERSION}


def _validate(doc: Any) -> List[str]:
    if not isinstance(doc, dict):
        return ["the file is not a JSON object"]
    errors = []
    if doc.get("schema") != CONFIG_SCHEMA:
        errors.append(f"schema must be {CONFIG_SCHEMA!r}")
    extra = sorted(set(doc) - {"schema", "enabled", "comment"})
    if extra:
        errors.append(f"unknown keys {extra}")
    if "enabled" in doc and not isinstance(doc["enabled"], bool):
        errors.append("enabled must be a JSON boolean")
    return errors


def load_config(path: Optional[str] = None) -> AlignmentConfig:
    """Never raises; a missing file or ANY error means disabled."""
    chosen = path or os.environ.get(ENV) or DEFAULT_PATH
    if not os.path.exists(chosen):
        status = "CONFIG_ERROR_FAIL_SAFE" if (path or os.environ.get(ENV)) else "DEFAULT_NO_FILE"
        return AlignmentConfig(False, chosen, status)
    try:
        with open(chosen, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return AlignmentConfig(False, chosen, "CONFIG_ERROR_FAIL_SAFE", ["unreadable"])
    errors = _validate(doc)
    if errors:
        return AlignmentConfig(False, chosen, "CONFIG_ERROR_FAIL_SAFE", errors)
    return AlignmentConfig(doc.get("enabled", False) is True, chosen, "LOADED")


_LOCK = threading.Lock()
_FROZEN: Optional[AlignmentConfig] = None


def current() -> AlignmentConfig:
    global _FROZEN
    with _LOCK:
        if _FROZEN is None:
            _FROZEN = load_config()
        return _FROZEN


def override_for_tests(enabled: Optional[bool]) -> AlignmentConfig:
    global _FROZEN
    with _LOCK:
        _FROZEN = (load_config() if enabled is None
                   else AlignmentConfig(bool(enabled), "<test>", "LOADED"))
        return _FROZEN


# ==================================================================== geometry helpers
def _court_dims_m() -> Tuple[float, float]:
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    return float(COURT_WIDTH_M), float(COURT_LENGTH_M)


def _deviation_m(court, quad) -> float:
    """Median distance (metres) of a candidate's corners from the unit-court corners, measured
    through the shot's median court."""
    w_m, l_m = _court_dims_m()
    unit = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    dists = []
    for (x, y), (ux, uy) in zip(quad, unit):
        cx, cy = court.to_court(x, y)
        if not (math.isfinite(cx) and math.isfinite(cy)):
            return float("inf")
        dists.append(math.hypot((cx - ux) * w_m, (cy - uy) * l_m))
    dists.sort()
    return 0.5 * (dists[1] + dists[2])


def _outside_frame(quad, wh) -> bool:
    w, h = wh
    return any(not (0.0 <= x <= w and 0.0 <= y <= h) for x, y in quad)


def _keypoints_problem(kp: Any) -> Optional[str]:
    """None when the court layer published no keypoints (the production norm) or published
    well-formed ones; a reason when what it published is malformed."""
    if kp is None:
        return None
    if not isinstance(kp, (list, tuple)) or not kp:
        return "MALFORMED_KEYPOINTS"
    for pt in kp:
        if isinstance(pt, dict):
            xy = (pt.get("x"), pt.get("y"))
        elif isinstance(pt, (list, tuple)) and len(pt) >= 2:
            xy = (pt[0], pt[1])
        else:
            return "MALFORMED_KEYPOINTS"
        if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                   for v in xy):
            return "MALFORMED_KEYPOINTS"
    return None


def _fingerprint(obj: Dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()[:16]


# ==================================================================== the provider
class CourtProvider:
    """Shot-scoped courts for one analysis. Pure: built from the call's records only."""

    def __init__(self, video_id: str, shots: List[Dict[str, Any]], runs: List[Dict[str, Any]],
                 geometry: Dict[str, Any]):
        self.video_id = video_id
        self.shots = shots
        self.runs = runs
        self.geometry = geometry
        self._courts: Dict[Any, Any] = {}
        from src.stroke.court_frame import CourtFrame
        for s in shots:
            if s["status"] == ALIGNED:
                self._courts[s["shot_id"]] = CourtFrame(video_id, s["quad"], net=None,
                                                        source=ALIGNMENT_VERSION)

    def court_at(self, frame: Any) -> Tuple[Any, Dict[str, Any]]:
        """(CourtFrame or None, {"status", "shot_id", "reason", "fingerprint"})."""
        if isinstance(frame, int) and not isinstance(frame, bool):
            for r in self.runs:
                if r["first_frame"] <= frame <= r["last_frame"]:
                    shot = next(s for s in self.shots if s["shot_id"] == r["shot_id"])
                    court = self._courts.get(r["shot_id"])
                    return court, {"status": shot["status"], "shot_id": r["shot_id"],
                                   "reasons": list(shot["reasons"]),
                                   "fingerprint": shot.get("fingerprint")}
        return None, {"status": ABSTAIN, "shot_id": None, "reasons": [A_NO_RUN],
                      "fingerprint": None}

    def court_frames(self) -> Dict[Any, Any]:
        return dict(self._courts)

    def as_plan(self) -> Dict[str, Any]:
        """The same structure as court_policy.shot_plan, so every plan consumer (per-run contact
        detection, strokes, player evidence, attribution) receives exactly these courts."""
        shots = [{**{k: v for k, v in s.items() if k != "candidates"},
                  "status": CP.COURT_AVAILABLE if s["status"] == ALIGNED else
                  CP.COURT_UNAVAILABLE} for s in self.shots]
        status_of = {s["shot_id"]: s["status"] for s in shots}
        return {
            "plan_version": ALIGNMENT_VERSION, "policy": CP.SHOT_CONSENSUS,
            "quad_rules": CP.POLICY_VERSION, "aligned_by": ALIGNMENT_VERSION,
            "frame_wh": self.geometry.get("frame_wh"),
            "frame_wh_source": self.geometry.get("source"), "frame_geometry": self.geometry,
            "sample_every": SAMPLE_EVERY, "shots": shots,
            "runs": [{"shot_id": r["shot_id"], "first_frame": r["first_frame"],
                      "last_frame": r["last_frame"], "frames": r["frames"],
                      "starts_because": r["starts_because"],
                      "court_status": status_of.get(r["shot_id"], CP.COURT_UNAVAILABLE)}
                     for r in self.runs],
            "duplicate_frames_dropped": 0,
            "shots_with_court": sum(1 for s in shots if s["status"] == CP.COURT_AVAILABLE),
            "shots_without_court": sum(1 for s in shots if s["status"] != CP.COURT_AVAILABLE),
        }

    def describe(self) -> Dict[str, Any]:
        return {"alignment_version": ALIGNMENT_VERSION, "frame_geometry": self.geometry,
                "shots": [{k: s.get(k) for k in ("shot_id", "status", "reasons", "frames",
                                                 "accepted", "quad", "dispersion_m", "flags",
                                                 "fingerprint", "valid_from_s", "valid_to_s",
                                                 "source", "geometry_confidence", "rejected")}
                          for s in self.shots],
                "aligned_shots": sum(1 for s in self.shots if s["status"] == ALIGNED)}


def _shot_court(recs: Sequence[dict], wh: Tuple[float, float], video_id: str
                ) -> Dict[str, Any]:
    rejected: Dict[str, int] = {}
    kept, valid_flagged, examined = [], 0, 0
    for i, r in enumerate(sorted(recs, key=lambda x: x.get("frame_index", 0))):
        if i % SAMPLE_EVERY:
            continue
        examined += 1
        court = r.get("court") or {}
        if not court.get("valid") or court.get("homography_image_to_court") is None:
            continue
        valid_flagged += 1
        bad_kp = _keypoints_problem(court.get("keypoints_image"))
        if bad_kp:
            rejected[bad_kp] = rejected.get(bad_kp, 0) + 1
            continue
        q = CP.quad_from_homography(court["homography_image_to_court"])
        why = CP.check_quad(q, wh)
        if why:
            for reason in why:
                rejected[reason] = rejected.get(reason, 0) + 1
            continue
        kept.append(q)
    out = {"status": ABSTAIN, "quad": None, "reasons": [], "frames_examined": examined,
           "valid_flagged": valid_flagged, "accepted": len(kept),
           "rejected": dict(sorted(rejected.items())), "dispersion_m": None, "flags": []}
    if not valid_flagged:
        return {**out, "reasons": [A_NO_VALID]}
    if not kept:
        return {**out, "reasons": [A_ALL_REJECTED]}
    if len(kept) < MIN_CANDIDATES:
        return {**out, "reasons": [A_AMBIGUOUS]}
    med = [[sorted(q[c][k] for q in kept)[len(kept) // 2] for k in (0, 1)] for c in range(4)]
    again = CP.revalidate(med, wh, video_id)
    if again:
        return {**out, "reasons": [A_REVALIDATION] + again}
    from src.stroke.court_frame import CourtFrame
    cf = CourtFrame(video_id, med, net=None)
    devs = sorted(_deviation_m(cf, q) for q in kept)
    disp = devs[len(devs) // 2]
    out["dispersion_m"] = {"median": round(disp, 3), "max": round(devs[-1], 3)}
    if not math.isfinite(disp) or disp > CONSISTENCY_TOLERANCE_M:
        return {**out, "reasons": [A_INCONSISTENT]}
    flags = ["COURT_EXTENDS_BEYOND_FRAME"] if _outside_frame(med, wh) else []
    return {**out, "status": ALIGNED, "quad": [[round(v, 3) for v in p] for p in med],
            "flags": flags}


def _confidence(shot: Dict[str, Any]) -> Dict[str, Any]:
    """The evidence behind a court, NOT a probability: how many candidates agreed, out of how
    many the court layer flagged valid, and how tightly."""
    vf = shot.get("valid_flagged")
    return {"accepted_candidates": shot.get("accepted", 0),
            "support_share": (round(shot.get("accepted", 0) / float(vf), 4) if vf else None),
            "dispersion_m": shot.get("dispersion_m"), "calibrated": False}


def build(records: Sequence[dict], frame_geometry: Optional[dict] = None,
          analysis: Optional[dict] = None, video_id: str = "video",
          times: Optional[Dict[int, Optional[float]]] = None) -> CourtProvider:
    """The provider for one analysis. Deterministic for the same records and geometry.
    `times` (the analysis timeline) gives each shot court its validity interval in seconds."""
    records = [r for r in records if isinstance(r, dict)]
    # the SIZE is validated here; the detections are checked against it PER SHOT below, so a
    # resolution change mid-video costs only the shots it affects
    geometry = CP.resolve_frame_size([], analysis, frame_geometry)
    if geometry["status"] == CP.GEOM_UNAVAILABLE and frame_geometry is None:
        geometry = CP.resolve_frame_size(records, analysis, None)
    runs_full = CP.shot_runs(records)
    runs = [{"shot_id": r["shot_id"], "first_frame": r["first_frame"],
             "last_frame": r["last_frame"], "frames": len(r["records"]),
             "starts_because": r["starts_because"]} for r in runs_full]
    by_shot: Dict[Any, List[dict]] = {}
    for r in runs_full:
        by_shot.setdefault(r["shot_id"], []).extend(r["records"])
    shots = []
    for sid, recs in by_shot.items():
        base = {"shot_id": sid, "frames": len(recs),
                "first_frame": min(x["frame_index"] for x in recs),
                "last_frame": max(x["frame_index"] for x in recs)}
        if geometry["status"] != CP.GEOM_VALID:
            sc = {"status": ABSTAIN, "quad": None, "reasons": [A_FRAME_SIZE]
                  + list(geometry["reasons"]), "accepted": 0, "dispersion_m": None,
                  "flags": [], "rejected": {}}
        elif sid is None:
            sc = {"status": ABSTAIN, "quad": None, "reasons": [A_NO_SHOT], "accepted": 0,
                  "dispersion_m": None, "flags": [], "rejected": {}}
        else:
            wh = tuple(geometry["frame_wh"])
            shot_geom = CP.resolve_frame_size(recs, geometry={"width": wh[0], "height": wh[1],
                                                              "source": geometry["source"]})
            if shot_geom["status"] != CP.GEOM_VALID:
                sc = {"status": ABSTAIN, "quad": None, "reasons": [A_SHOT_FRAME],
                      "accepted": 0, "dispersion_m": None, "flags": [], "rejected": {},
                      "records_extent": shot_geom.get("records_extent")}
            else:
                sc = _shot_court(recs, wh, video_id)
        shot = {**base, **sc}
        tt = times if times is not None else {x["frame_index"]: x.get("timestamp_seconds")
                                              for x in recs}
        shot["valid_from_s"] = tt.get(base["first_frame"])
        shot["valid_to_s"] = tt.get(base["last_frame"])
        shot["source"] = ALIGNMENT_VERSION
        shot["geometry_confidence"] = _confidence(shot)
        shot["fingerprint"] = _fingerprint({"v": ALIGNMENT_VERSION, "shot": sid,
                                            "first": base["first_frame"],
                                            "last": base["last_frame"],
                                            "quad": shot.get("quad"),
                                            "wh": geometry.get("frame_wh")})
        shots.append(shot)
    return CourtProvider(video_id, shots, runs, geometry)
