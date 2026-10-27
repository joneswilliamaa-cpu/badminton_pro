"""
Court selection for contact inference - an ISOLATED experimental policy, beside production's.

WHAT PRODUCTION DOES (streamlit_app/services/contact_stroke_service.court_frame_for)
    Takes the homography of the FIRST record flagged `court.valid` in the whole analysis and
    uses it, unvalidated, for every frame of the video. Measured this round
    (reports/CONTACT_MODEL_COMPATIBILITY_ANALYSIS.md): on held-out BFMD singles windows the live
    court's y-axis correlates NEGATIVELY with the annotated court's on 11-34 % of windows per
    video, and on a development doubles rally the first valid court came from a replay shot
    before a camera cut - a degenerate quad - which removed 3 of 4 detected contacts.

THE EXPERIMENTAL POLICY (`shot_consensus`)
    1. candidate quads: every court-valid frame's homography, inverted to the image quad of the
       court corners (the same arithmetic production uses), in the order
       far-left, far-right, near-right, near-left (CourtFrame's TL, TR, BR, BL)
    2. only frames of the camera shot(s) being scored (records marked `trial_role: SCORED`, or
       all records when unmarked): a court from another camera shot is another view
    3. reject a quad that is non-finite, non-convex, smaller than `min_area_share` of the frame,
       FLIPPED (far baseline not above the near baseline), MIRRORED (left not left of right),
       or perspective-inverted (far baseline wider than the near one by more than 5 %)
    4. the coordinate-wise MEDIAN of the surviving quads of the dominant shot
    No court survives -> None: the caller declines, exactly as production does with no court.

REACHABILITY
    `select` / `court_fn` serve the trial path and the diagnostics. The per-shot plan below
    (`shot_plan`, `court_frames`, `dominant_court`) is used by flagged_analysis.py under the flag
    `court_policy: shot_consensus` (default off). That entry point is NOT wired into the
    dashboard: see reports/DOUBLES_CONTACT_PRODUCTION_READINESS.md.
"""
from __future__ import annotations

import collections
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

POLICY_VERSION = "court_policy/1"
PRODUCTION = "production_first_valid"
SHOT_CONSENSUS = "shot_consensus"


def quad_from_homography(matrix) -> Optional[List[List[float]]]:
    """Image quad of the court corners (TL far-left, TR, BR, BL), as production computes it."""
    import numpy as np
    from src.components.player_performance import COURT_LENGTH_M, COURT_WIDTH_M
    try:
        H = np.asarray(matrix, dtype=np.float64)
        if H.shape != (3, 3) or not np.all(np.isfinite(H)):
            return None
        inv = np.linalg.inv(H)
    except Exception:                                                     # noqa: BLE001
        return None
    quad = []
    for x, y in ((0.0, 0.0), (COURT_WIDTH_M, 0.0), (COURT_WIDTH_M, COURT_LENGTH_M),
                 (0.0, COURT_LENGTH_M)):
        v = inv @ np.array([x, y, 1.0])
        if not np.isfinite(v[2]) or abs(v[2]) < 1e-12:
            return None
        quad.append([float(v[0] / v[2]), float(v[1] / v[2])])
    return quad


def _area(q):
    return 0.5 * abs(sum(q[i][0] * q[(i + 1) % 4][1] - q[(i + 1) % 4][0] * q[i][1]
                         for i in range(4)))


def _convex(q):
    signs = []
    for i in range(4):
        a, b, c = q[i], q[(i + 1) % 4], q[(i + 2) % 4]
        cross = (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])
        signs.append(cross > 0)
    return all(signs) or not any(signs)


def _well_formed(q) -> bool:
    try:
        return (len(q) == 4 and all(len(p) == 2 for p in q)
                and all(isinstance(v, (int, float)) and not isinstance(v, bool)
                        for p in q for v in p))
    except TypeError:
        return False


def check_quad(q: Optional[Sequence[Sequence[float]]], frame_wh: Tuple[float, float],
               min_area_share: float = 0.05) -> List[str]:
    """
    Reasons to reject a quad (empty list = accepted).

    MALFORMED (not four numeric points) and DEGENERATE (coincident corners or zero area) were
    added for the per-shot plan. Neither accepts a quad /1 rejected: a malformed quad was
    NON_FINITE before, and a degenerate one TOO_SMALL - except when no frame size is known, where
    /1 had no area test at all.
    """
    if q is None:
        return ["NON_FINITE"]
    if not _well_formed(q):
        return ["MALFORMED"]
    if not all(math.isfinite(v) for p in q for v in p):
        return ["NON_FINITE"]
    reasons = []
    w, h = frame_wh
    tl, tr, br, bl = q
    sides = [math.hypot(q[(i + 1) % 4][0] - q[i][0], q[(i + 1) % 4][1] - q[i][1])
             for i in range(4)]
    # every corner triple collinear (the shoelace area of a bow-tie cancels, so it is not used)
    tri = [0.5 * abs((q[b][0] - q[a][0]) * (q[c][1] - q[a][1])
                     - (q[c][0] - q[a][0]) * (q[b][1] - q[a][1]))
           for a, b, c in ((0, 1, 2), (0, 1, 3), (0, 2, 3), (1, 2, 3))]
    if min(sides) < 1.0 or max(tri) < 1.0:
        return ["DEGENERATE"]                 # under one pixel: no geometry to test
    if not _convex(q):
        reasons.append("NON_CONVEX")          # also catches a self-intersecting (bow-tie) quad
    if w and h and _area(q) < min_area_share * w * h:
        reasons.append("TOO_SMALL")
    if (tl[1] + tr[1]) / 2.0 >= (bl[1] + br[1]) / 2.0:
        reasons.append("FLIPPED")             # the far baseline must sit higher in the image
    if tl[0] >= tr[0] or bl[0] >= br[0]:
        reasons.append("MIRRORED")
    far = math.hypot(tr[0] - tl[0], tr[1] - tl[1])
    near = math.hypot(br[0] - bl[0], br[1] - bl[1])
    if near > 0 and far > 1.05 * near:
        reasons.append("PERSPECTIVE_INVERTED")
    return reasons


def frame_size(records: Sequence[dict]) -> Tuple[float, float]:
    """Frame size from the records' player boxes is not reliable; use declared sizes if any."""
    for r in records:
        s = (r.get("system") or {}).get("frame_wh") or r.get("frame_wh")
        if isinstance(s, (list, tuple)) and len(s) == 2:
            return float(s[0]), float(s[1])
    return 1280.0, 720.0


def select(records: Sequence[dict], frame_wh: Optional[Tuple[float, float]] = None,
           sample_every: int = 3) -> Dict[str, Any]:
    """The shot-consensus court for these records, with its provenance."""
    wh = frame_wh or frame_size(records)
    scored = [r for r in records if r.get("trial_role") == "SCORED"] or list(records)
    shots = collections.Counter((r.get("shot") or {}).get("shot_id") for r in scored)
    rejected = collections.Counter()
    kept: Dict[Any, List[List[List[float]]]] = collections.defaultdict(list)
    for i, r in enumerate(records):
        if i % max(1, int(sample_every)):
            continue
        sid = (r.get("shot") or {}).get("shot_id")
        if sid not in shots:
            continue
        court = r.get("court") or {}
        if not court.get("valid") or court.get("homography_image_to_court") is None:
            continue
        q = quad_from_homography(court["homography_image_to_court"])
        why = check_quad(q, wh)
        if why:
            for reason in why:
                rejected[reason] += 1
            continue
        kept[sid].append(q)
    best = None
    for sid, _n in shots.most_common():
        if kept.get(sid):
            best = sid
            break
    out = {"policy": SHOT_CONSENSUS, "policy_version": POLICY_VERSION,
           "scored_shots": dict(shots), "accepted_by_shot": {str(k): len(v)
                                                            for k, v in kept.items()},
           "rejected": dict(rejected), "shot_used": best, "quad": None}
    if best is None:
        return out
    qs = kept[best]
    med = [[sorted(q[c][k] for q in qs)[len(qs) // 2] for k in (0, 1)] for c in range(4)]
    out["quad"] = med
    out["quads_in_consensus"] = len(qs)
    return out


# ============================================================== the per-shot plan (/2)
# Used by the production flag `court_policy: shot_consensus` (production_flags.py). The /1
# `select` above picks ONE court for the scored records; the plan below gives EVERY camera shot
# its own court, or a typed COURT_UNAVAILABLE, and never lends one shot's court to another.
PLAN_VERSION = "court_shot_plan/1"
COURT_AVAILABLE = "COURT_AVAILABLE"
COURT_UNAVAILABLE = "COURT_UNAVAILABLE"
U_NO_VALID = "NO_VALID_COURT_IN_SHOT"           # the court layer flagged no frame valid
U_ALL_REJECTED = "ALL_CANDIDATES_REJECTED"       # every candidate failed check_quad
U_REVALIDATION = "AGGREGATE_FAILED_REVALIDATION"  # the median quad itself failed
U_NO_SHOT = "NO_CAMERA_SHOT_ID"                   # records carry no shot block at all
U_NO_FRAME_SIZE = "FRAME_DIMENSIONS_UNAVAILABLE"  # no valid, consistent frame size: no area test
ROUND_TRIP_TOL = 1e-3                             # unit-court units; arithmetic, not a tuning

# ---------------------------------------------------------------- frame geometry
# The TOO_SMALL rule is a share of the FRAME, so the frame size must be the real one. There is
# NO default: a stored production analysis declares no size, and the 1280x720 that /2 assumed is
# wrong for every portrait upload (720x1280) and every 1080p broadcast. The size comes from the
# decoded video (contact_analysis_router.decoded_frame_geometry) or from a declaration, is
# validated, and is cross-checked against the coordinates the records actually use. Without a
# valid size, the plan gives every shot COURT_UNAVAILABLE (FRAME_DIMENSIONS_UNAVAILABLE). Quads
# are never rescaled: the size is used for the area share only, in the records' own pixels.
GEOMETRY_VERSION = "frame_geometry/1"
GEOM_VALID = "VALID"
GEOM_UNAVAILABLE = "UNAVAILABLE"
GEOM_INVALID = "INVALID"
GEOM_INCONSISTENT = "INCONSISTENT_WITH_RECORDS"
FRAME_SIDE_MIN, FRAME_SIDE_MAX = 16, 16384
# A DETECTION past the declared frame by more than 10 % of its side means the records were measured
# in another coordinate frame (e.g. scaled twice). Why 10 %: RF-DETR person boxes are NOT clipped
# to the frame - measured 2026-10-10 on a development broadcast rally, a close-up box reached
# x = 1303.9 on a 1280-px frame (1.9 % over) - while two common resolutions differ by at least
# 1.33x (1080 -> 1440; 720 -> 1080 is 1.5x). 10 % sits between the two. (A first value of
# 1 % + 2 px assumed clipped boxes and wrongly refused that rally.)
EXTENT_TOLERANCE = (0.10, 0.0)


def validate_frame_size(w: Any, h: Any) -> Tuple[Optional[Tuple[float, float]], List[str]]:
    """(size, reasons). Reasons non-empty = not usable."""
    reasons = []
    for name, v in (("width", w), ("height", h)):
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            reasons.append(f"{name.upper()}_NOT_A_NUMBER")
        elif not math.isfinite(v):
            reasons.append(f"{name.upper()}_NON_FINITE")
        elif not (FRAME_SIDE_MIN <= v <= FRAME_SIDE_MAX):
            reasons.append(f"{name.upper()}_OUT_OF_RANGE")
        elif float(v) != int(v):
            reasons.append(f"{name.upper()}_NOT_WHOLE_PIXELS")
    return (None, reasons) if reasons else ((float(w), float(h)), [])


def records_extent(records: Sequence[dict]) -> Optional[Tuple[float, float]]:
    """The largest x and y any DETECTION reaches. Kalman-predicted boxes are excluded: they are
    extrapolations and do drift off-frame."""
    mx = my = None

    def take(bb):
        nonlocal mx, my
        if isinstance(bb, (list, tuple)) and len(bb) == 4 and all(
                isinstance(v, (int, float)) and math.isfinite(v) for v in bb):
            mx = bb[2] if mx is None else max(mx, bb[2])
            my = bb[3] if my is None else max(my, bb[3])
    for r in records:
        for p in r.get("players") or []:
            if isinstance(p, dict) and p.get("provenance", "detected") == "detected":
                take(p.get("bbox"))
        for k in r.get("rackets") or []:
            if isinstance(k, dict):
                take(k.get("bbox"))
        if isinstance(r.get("shuttle"), dict):
            take(r["shuttle"].get("bbox"))
    return None if mx is None else (float(mx), float(my))


def resolve_frame_size(records: Sequence[dict], analysis: Optional[dict] = None,
                       geometry: Optional[dict] = None) -> Dict[str, Any]:
    """
    The frame size for the area test, where it came from, and whether it can be used.

    Order: a supplied geometry (the decoded video's frame) -> the analysis's declared width and
    height -> a record's declared `frame_wh`. Never a default.
    """
    w = h = None
    source = None
    if isinstance(geometry, dict) and geometry.get("status", GEOM_VALID) == GEOM_VALID and \
            "width" in geometry:
        w, h, source = geometry.get("width"), geometry.get("height"), \
            geometry.get("source") or "SUPPLIED"
    elif isinstance(geometry, dict) and geometry.get("status") not in (None, GEOM_VALID):
        return {"geometry_version": GEOMETRY_VERSION, "frame_wh": None,
                "status": geometry["status"], "source": geometry.get("source"),
                "reasons": list(geometry.get("reasons") or [geometry["status"]]),
                "records_extent": None}
    elif isinstance(analysis, dict) and ("width" in analysis or "height" in analysis):
        w, h, source = analysis.get("width"), analysis.get("height"), "DECLARED_BY_ANALYSIS"
    else:
        for r in records:
            s = (r.get("system") or {}).get("frame_wh") or r.get("frame_wh")
            if isinstance(s, (list, tuple)) and len(s) == 2:
                w, h, source = s[0], s[1], "DECLARED_BY_RECORD"
                break
    out = {"geometry_version": GEOMETRY_VERSION, "frame_wh": None, "source": source,
           "reasons": [], "records_extent": None}
    if source is None:
        return {**out, "status": GEOM_UNAVAILABLE, "reasons": ["NO_FRAME_SIZE_SUPPLIED"]}
    wh, why = validate_frame_size(w, h)
    if why:
        return {**out, "status": GEOM_INVALID, "reasons": why}
    ext = records_extent(records)
    out["records_extent"] = None if ext is None else [round(ext[0], 1), round(ext[1], 1)]
    if ext is not None:
        share, px = EXTENT_TOLERANCE
        if ext[0] > wh[0] * (1 + share) + px or ext[1] > wh[1] * (1 + share) + px:
            return {**out, "status": GEOM_INCONSISTENT,
                    "reasons": ["DETECTIONS_EXCEED_DECLARED_FRAME"]}
    return {**out, "status": GEOM_VALID, "frame_wh": [wh[0], wh[1]]}


def revalidate(quad, frame_wh: Tuple[float, float], video_id: str = "v") -> List[str]:
    """
    The aggregated court, checked again before use: the same quad rules, then CourtFrame must
    accept it and map its own corners back to the unit court's corners. A coordinate-wise median
    of individually valid quads is not guaranteed valid, so this is not a formality.
    """
    why = check_quad(quad, frame_wh)
    if why:
        return why
    try:
        from src.stroke.court_frame import CourtFrame
        cf = CourtFrame(video_id, quad, net=None, source=PLAN_VERSION)
        unit = ((0.0, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
        for (x, y), (ux, uy) in zip(quad, unit):
            cx, cy = cf.to_court(x, y)
            if not (math.isfinite(cx) and math.isfinite(cy)) or \
                    abs(cx - ux) > ROUND_TRIP_TOL or abs(cy - uy) > ROUND_TRIP_TOL:
                return ["ROUND_TRIP_FAILED"]
    except Exception as exc:                                              # noqa: BLE001
        return ["COURT_FRAME_REJECTED:%s" % type(exc).__name__]
    return []


def _shot_key(rec: dict) -> Any:
    shot = rec.get("shot")
    return shot.get("shot_id") if isinstance(shot, dict) else None


def shot_runs(records: Sequence[dict]) -> List[Dict[str, Any]]:
    """
    Contiguous runs of records, split at every camera-shot change AND at every frame-index gap.

    A run is the unit the detector may see in one pass: nothing it computes may span a cut or
    missing frames. Duplicate frame indices keep the first record and are counted.
    """
    seen, ordered, dups = set(), [], 0
    for r in records:
        f = r.get("frame_index")
        if not isinstance(f, int) or isinstance(f, bool):
            continue
        if f in seen:
            dups += 1
            continue
        seen.add(f)
        ordered.append(r)
    ordered.sort(key=lambda r: r["frame_index"])
    runs: List[Dict[str, Any]] = []
    for r in ordered:
        f, sid = r["frame_index"], _shot_key(r)
        last = runs[-1] if runs else None
        if last is not None and last["shot_id"] == sid and f == last["last_frame"] + 1:
            last["last_frame"] = f
            last["records"].append(r)
            continue
        why = ("START" if last is None else
               "CAMERA_CUT" if last["shot_id"] != sid else "FRAME_GAP")
        runs.append({"shot_id": sid, "first_frame": f, "last_frame": f, "records": [r],
                     "starts_because": why,
                     "starts_at_boundary": bool((r.get("shot") or {}).get("is_boundary"))})
    if runs:
        runs[0]["duplicate_frames_dropped"] = dups
    return runs


def shot_court(records: Sequence[dict], frame_wh: Tuple[float, float],
               sample_every: int = 3) -> Dict[str, Any]:
    """One camera shot's court: the /1 candidate rules, the median, then revalidation."""
    rejected = collections.Counter()
    kept: List[List[List[float]]] = []
    examined = valid_flagged = 0
    for i, r in enumerate(sorted(records, key=lambda x: x.get("frame_index", 0))):
        if i % max(1, int(sample_every)):
            continue
        examined += 1
        court = r.get("court") or {}
        if not court.get("valid") or court.get("homography_image_to_court") is None:
            continue
        valid_flagged += 1
        q = quad_from_homography(court["homography_image_to_court"])
        why = check_quad(q, frame_wh)
        if why:
            for reason in why:
                rejected[reason] += 1
            continue
        kept.append(q)
    out = {"status": COURT_UNAVAILABLE, "quad": None, "reasons": [],
           "frames_examined": examined, "valid_flagged": valid_flagged,
           "accepted": len(kept), "rejected": dict(sorted(rejected.items())),
           "support_share": (round(len(kept) / float(valid_flagged), 4)
                             if valid_flagged else None),
           "quality_flags": []}
    if not valid_flagged:
        out["reasons"] = [U_NO_VALID]
        return out
    if not kept:
        out["reasons"] = [U_ALL_REJECTED]
        return out
    med = [[sorted(q[c][k] for q in kept)[len(kept) // 2] for k in (0, 1)] for c in range(4)]
    again = revalidate(med, frame_wh)
    if again:
        out["reasons"] = [U_REVALIDATION] + again
        return out
    out.update({"status": COURT_AVAILABLE, "quad": [[round(v, 3) for v in p] for p in med]})
    if out["support_share"] is not None and out["support_share"] < 0.5:
        # reported, not acted on: no support threshold was ever measured for this
        out["quality_flags"].append("MINORITY_OF_VALID_FRAMES_ACCEPTED")
    return out


def shot_plan(records: Sequence[dict], frame_wh: Optional[Tuple[float, float]] = None,
              frame_wh_source: Optional[str] = None, sample_every: int = 3,
              geometry: Optional[dict] = None,
              analysis: Optional[dict] = None) -> Dict[str, Any]:
    """
    The per-shot court plan for one analysis: a court (or COURT_UNAVAILABLE) per camera shot,
    and the contiguous runs the detector may be given. Pure and deterministic.

    The frame size is `frame_wh` when given (validated like any other), else resolved by
    `resolve_frame_size(records, analysis, geometry)`. An unusable size makes EVERY shot
    COURT_UNAVAILABLE (FRAME_DIMENSIONS_UNAVAILABLE): the size is checked before any geometry.
    """
    if frame_wh is not None:
        resolved = resolve_frame_size(records, geometry={
            "width": frame_wh[0], "height": frame_wh[1],
            "source": frame_wh_source or "SUPPLIED"})
    else:
        resolved = resolve_frame_size(records, analysis, geometry)
    usable = resolved["status"] == GEOM_VALID
    wh = tuple(resolved["frame_wh"]) if usable else None
    runs = shot_runs(records)
    by_shot: Dict[Any, List[dict]] = collections.OrderedDict()
    for run in runs:
        by_shot.setdefault(run["shot_id"], []).extend(run["records"])
    shots = []
    for sid, recs in by_shot.items():
        if usable:
            sc = shot_court(recs, wh, sample_every)
        else:
            sc = {"status": COURT_UNAVAILABLE, "quad": None,
                  "reasons": [U_NO_FRAME_SIZE] + list(resolved["reasons"]),
                  "frames_examined": 0, "valid_flagged": None, "accepted": 0, "rejected": {},
                  "support_share": None, "quality_flags": []}
        if sid is None:
            sc = {**sc, "status": COURT_UNAVAILABLE, "quad": None,
                  "reasons": [U_NO_SHOT] + list(sc["reasons"])}
        shots.append({"shot_id": sid, "frames": len(recs),
                      "first_frame": min(r["frame_index"] for r in recs),
                      "last_frame": max(r["frame_index"] for r in recs), **sc})
    status_of = {s["shot_id"]: s["status"] for s in shots}
    return {
        "plan_version": PLAN_VERSION, "policy": SHOT_CONSENSUS,
        "quad_rules": POLICY_VERSION, "frame_wh": list(wh) if wh else None,
        "frame_wh_source": resolved["source"], "frame_geometry": resolved,
        "sample_every": int(sample_every),
        "shots": shots,
        "runs": [{"shot_id": r["shot_id"], "first_frame": r["first_frame"],
                  "last_frame": r["last_frame"], "frames": len(r["records"]),
                  "starts_because": r["starts_because"],
                  "court_status": status_of.get(r["shot_id"], COURT_UNAVAILABLE)}
                 for r in runs],
        "duplicate_frames_dropped": runs[0].get("duplicate_frames_dropped", 0) if runs else 0,
        "shots_with_court": sum(1 for s in shots if s["status"] == COURT_AVAILABLE),
        "shots_without_court": sum(1 for s in shots if s["status"] != COURT_AVAILABLE),
    }


def court_frames(video_id: str, plan: Dict[str, Any]) -> Dict[Any, Any]:
    """{shot_id: CourtFrame} for every shot the plan gives a court. Never a borrowed court."""
    from src.stroke.court_frame import CourtFrame
    out = {}
    for s in plan["shots"]:
        if s["status"] == COURT_AVAILABLE and s["quad"] is not None:
            out[s["shot_id"]] = CourtFrame(video_id, s["quad"], net=None, source=PLAN_VERSION)
    return out


def dominant_court(video_id: str, records: Sequence[dict], geometry: Optional[dict] = None):
    """
    ONE court for callers that cannot take a plan: the court of the shot with the most frames
    among those that have one. Exact for a single-shot video; for a multi-shot video it is the
    main camera's court. Nothing on the live path calls it.
    """
    plan = shot_plan(records, geometry=geometry)
    courts = court_frames(video_id, plan)
    for s in sorted(plan["shots"], key=lambda s: (-s["frames"], str(s["shot_id"]))):
        if s["shot_id"] in courts:
            return courts[s["shot_id"]]
    return None


def court_fn(policy: str = SHOT_CONSENSUS):
    """A `court_fn(video_id, records)` for trial_inference.run_trial / the diagnostics."""
    if policy == PRODUCTION:
        from streamlit_app.services.contact_stroke_service import court_frame_for
        return court_frame_for
    if policy != SHOT_CONSENSUS:
        raise ValueError(f"unknown court policy {policy!r}")

    def fn(video_id, records):
        from src.stroke.court_frame import CourtFrame
        sel = select(records)
        if sel["quad"] is None:
            return None
        cf = CourtFrame(video_id, sel["quad"], net=None, source=POLICY_VERSION)
        return cf
    return fn
