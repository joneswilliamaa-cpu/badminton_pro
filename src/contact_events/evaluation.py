"""
Event-level contact evaluation against `contact_ground_truth/1`, with declared tolerance,
denominators and intervals.

THE TOLERANCE IS DECLARED IN TIME, NOT FRAMES
    `TOLERANCE_MS` = 5/30 s, the project's existing 5-frame contact tolerance at 30 fps
    (src/contact/evaluate.EVENT_TOLERANCE, justified there by the stroke classifier's jitter
    study). Converted per clip: 5 frames at 30 fps, 4 at 25 fps. Frame tolerance applied
    blindly to 25 fps footage would quietly loosen the test.

WHAT IS SCORED WHERE
    A scoring unit is a frame interval in which the truth is known to be complete:
      EXHAUSTIVE   every contact inside is labelled (a BFMD rally interval). An unmatched
                   detection here is a false contact, typed by what it landed on (a labelled
                   bounce, a net hit, or nothing).
      PRE_SERVE    the frames before a serve contact (a serve opens the rally), so no contact
                   exists there; used for the false-contact rate of positives-only serve data.
    Detections outside every unit are counted as UNSCORED and never enter a rate.

TWO ARMS ON THE SAME RUN
    PRODUCTION  every peak at or above the detector's threshold - what the dashboard shows
    CONFIRMED   the candidate layer's CONFIRMED events only (abstention applied)
    Coverage is CONFIRMED / PRODUCTION events; the abstention rate is its complement.

RATES WITHOUT A DENOMINATOR ARE NONE, NEVER 0
"""
from __future__ import annotations

import math
import statistics
from typing import Any, Dict, List, Optional, Sequence, Tuple

TOLERANCE_MS = 5 * 1000.0 / 30.0
BANDS_MS = (1000.0 / 30.0, 2000.0 / 30.0, 3000.0 / 30.0, TOLERANCE_MS)
EVALUATOR_VERSION = "contact_candidate_evaluator/1"


def tolerance_frames(fps: float, ms: float = TOLERANCE_MS) -> int:
    if not (isinstance(fps, (int, float)) and fps > 0):
        raise ValueError(f"invalid fps {fps!r}")
    return int(math.floor(ms * float(fps) / 1000.0 + 1e-9))


def wilson(k: int, n: int, z: float = 1.959964) -> Optional[List[float]]:
    if not n:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def rate(k: int, n: int) -> Dict[str, Any]:
    return {"value": round(k / n, 4) if n else None, "k": k, "n": n, "ci95": wilson(k, n)}


def poisson_rate(k: int, exposure: float) -> Dict[str, Any]:
    """Events per unit exposure with an exact (Garwood) 95 % interval."""
    if not exposure:
        return {"value": None, "k": k, "exposure": exposure, "ci95": None}
    try:
        from scipy.stats import chi2
        lo = 0.0 if k == 0 else chi2.ppf(0.025, 2 * k) / 2.0
        hi = chi2.ppf(0.975, 2 * (k + 1)) / 2.0
        ci = [round(lo / exposure, 4), round(hi / exposure, 4)]
    except Exception:                                                     # noqa: BLE001
        ci = None
    return {"value": round(k / exposure, 4), "k": k, "exposure": round(exposure, 4),
            "ci95": ci}


def match(truth: Sequence[int], predicted: Sequence[int], tol: int) -> Dict[str, Any]:
    """The project's existing one-to-one matcher (src/contact/evaluate.match_events)."""
    from src.contact.evaluate import match_events
    return match_events(list(truth), list(predicted), tol)


def timing(errors_frames: Sequence[int], fps_of: Sequence[float]) -> Dict[str, Any]:
    if not errors_frames:
        return {"n": 0}
    ms = [e * 1000.0 / f for e, f in zip(errors_frames, fps_of)]
    a = [abs(x) for x in ms]
    af = [abs(e) for e in errors_frames]
    srt = sorted(a)
    return {"n": len(ms),
            "signed_median_frames": statistics.median(errors_frames),
            "abs_mean_frames": round(statistics.mean(af), 3),
            "abs_median_frames": statistics.median(af),
            "signed_median_ms": round(statistics.median(ms), 2),
            "abs_mean_ms": round(statistics.mean(a), 2),
            "abs_p90_ms": round(srt[min(len(srt) - 1, int(math.ceil(0.9 * len(srt))) - 1)], 2),
            "within_ms": {f"{b:.1f}": rate(sum(1 for x in a if x <= b + 1e-6), len(a))
                          for b in BANDS_MS}}


def score_unit(unit: Dict[str, Any], predicted: Sequence[int], fps: float) -> Dict[str, Any]:
    """
    One scoring unit. `unit`: {unit_id, kind EXHAUSTIVE|PRE_SERVE|POSITIVES, region [a, b],
    truth [frames], other_events {frame: type}, exclude [frames of UNOBSERVABLE truth]}.
    """
    tol = tolerance_frames(fps)
    a, b = unit["region"]
    if b < a:                       # an empty region (e.g. a span that starts at the serve)
        b = a - 1                   # contributes no frames, no truth and no exposure
    truth = sorted(f for f in unit.get("truth") or [] if a <= f <= b)
    excl = sorted(unit.get("exclude") or [])
    pred_in = sorted(p for p in predicted if a <= p <= b
                     and not any(abs(p - x) <= tol for x in excl))
    m = match(truth, pred_in, tol)
    matched_p = {x["predicted_frame"] for x in m["matches"]}
    fps_list = [fps] * len(m["matches"])
    fp_types = {}
    if unit["kind"] in ("EXHAUSTIVE", "PRE_SERVE"):
        for p in pred_in:
            if p in matched_p:
                continue
            near = [t for f, t in (unit.get("other_events") or {}).items()
                    if abs(int(f) - p) <= tol]
            fp_types[p] = ("AT_" + near[0]) if near else "OTHER"
    return {"unit_id": unit["unit_id"], "kind": unit["kind"], "fps": fps, "tolerance": tol,
            "region": [a, b], "seconds": round(max(0, b - a + 1) / float(fps), 4),
            "truth": truth, "predicted": pred_in, "matched": m["matches"],
            "missed": sorted(set(truth) - {x["truth_frame"] for x in m["matches"]}),
            "false_contacts": fp_types if unit["kind"] in ("EXHAUSTIVE", "PRE_SERVE") else {},
            "unscored_predictions": (sorted(p for p in pred_in if p not in matched_p)
                                     if unit["kind"] == "POSITIVES" else []),
            "signed_errors": [x["signed_error"] for x in m["matches"]], "fps_list": fps_list}


def aggregate(units: Sequence[Dict[str, Any]], truth_meta: Dict[Tuple[str, int], dict]
              ) -> Dict[str, Any]:
    """Pool scored units. `truth_meta[(unit_id, frame)]` carries role/strata per truth."""
    tp = sum(len(u["matched"]) for u in units)
    n_truth = sum(len(u["truth"]) for u in units)
    ex = [u for u in units if u["kind"] in ("EXHAUSTIVE", "PRE_SERVE")]
    fp = sum(len(u["false_contacts"]) for u in ex)
    tp_ex = sum(len(u["matched"]) for u in ex)
    minutes = sum(u["seconds"] for u in ex) / 60.0
    errs, fpss = [], []
    for u in units:
        errs += u["signed_errors"]
        fpss += u["fps_list"]
    prec = rate(tp_ex, tp_ex + fp)
    rec = rate(tp, n_truth)
    f1 = None
    if prec["value"] is not None and rec["value"] is not None and \
            (prec["value"] + rec["value"]) > 0:
        f1 = round(2 * prec["value"] * rec["value"] / (prec["value"] + rec["value"]), 4)
    fp_by = {}
    for u in ex:
        for t in u["false_contacts"].values():
            fp_by[t] = fp_by.get(t, 0) + 1
    by_role, by_stratum = {}, {}
    for u in units:
        hit = {x["truth_frame"] for x in u["matched"]}
        for f in u["truth"]:
            meta = truth_meta.get((u["unit_id"], f)) or {}
            role = meta.get("role", "UNKNOWN")
            r = by_role.setdefault(role, [0, 0])
            r[0] += int(f in hit)
            r[1] += 1
            for k, v in (meta.get("strata") or {}).items():
                s = by_stratum.setdefault(k, {}).setdefault(str(v), [0, 0])
                s[0] += int(f in hit)
                s[1] += 1
    return {
        "units": len(units), "truth_contacts": n_truth, "matched": tp,
        "precision": prec,
        "precision_scope": ("detections inside EXHAUSTIVE and PRE_SERVE units only; "
                            "positives-only regions cannot show a false contact"),
        "recall": rec, "f1": f1,
        "false_contacts": fp, "false_contacts_by_type": fp_by,
        "false_contacts_per_minute": poisson_rate(fp, minutes),
        "scored_minutes_for_false_contacts": round(minutes, 3),
        "unscored_predictions": sum(len(u["unscored_predictions"]) for u in units),
        "timing": timing(errs, fpss),
        "recall_by_role": {k: rate(*v) for k, v in sorted(by_role.items())},
        "missed_by_role": {k: v[1] - v[0] for k, v in sorted(by_role.items())},
        "recall_by_stratum": {k: {s: rate(*c) for s, c in sorted(v.items())}
                              for k, v in sorted(by_stratum.items())},
    }


def bin_count(n: int, edges: Sequence[int]) -> str:
    lo = 0
    for e in edges:
        if n < e:
            return f"{lo}-{e - 1}"
        lo = e
    return f">={lo}"


def truth_strata(evidence: Dict[str, Any], half_window_frames: int) -> Dict[str, str]:
    """
    Strata for one truth contact, from the perception evidence at the TRUTH frame (so a miss
    is stratified by what the footage offered, not by what the detector did).
    """
    n = len(evidence.get("shuttle_detector_frames") or [])
    total = 2 * half_window_frames + 1
    q = n / float(total) if total else 0.0
    return {
        "shuttle_detections_near_contact": bin_count(n, (4, 9)),
        "shuttle_detection_quality": ("low (<25 %)" if q < 0.25 else
                                      "medium (25-60 %)" if q < 0.6 else "high (>=60 %)"),
        "wrist_visible_near_contact": "yes" if evidence.get("wrist_visible_frames") else "no",
        "court_valid_at_contact": "yes" if evidence.get("court_valid_on_peak") else "no",
        # camera-angle proxy: did this camera view ever fit the court (main wide view) or
        # not (close-up / replay / unusual angle)
        "camera_view_court_fit": "yes" if evidence.get("court_fit_in_camera_shot") else "no",
        "camera_cut_in_window": "yes" if evidence.get("camera_cut_frames") else "no",
        "players_in_frame": bin_count(int(evidence.get("players_on_peak_frame") or 0),
                                      (2, 3, 5)),
    }
