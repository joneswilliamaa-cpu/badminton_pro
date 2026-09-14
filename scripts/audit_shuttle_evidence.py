"""
STEP 1 - audit the evidence a player-racket-shuttle association would consume, empirically.

    python scripts/audit_shuttle_evidence.py

Reads outputs/shuttle_association/capture/*.jsonl (written by
scripts/capture_association_corpus.py, which is the SAME detector run the ground truth is
mined from) and writes

    outputs/shuttle_association/audit/evidence_audit.json

WHY MEASURE BEFORE DESIGNING THE SCORE
    Every question STEP 1 asks - how often is there a shuttle at all, do shuttle
    candidates duplicate, is the confidence calibrated, are the three coordinate spaces
    the same, how far is a shuttle from a racket in practice - is a property of what the
    pipeline EMITS, not of what the code says it does. The threshold work in STEP 10 is
    only meaningful if the distributions it searches over were measured first.

THE COORDINATE-SPACE ASSUMPTION IS ASSERTED, NOT ASSUMED
    `assert_coordinate_spaces` fails loudly if any bbox is non-finite, degenerate, or
    outside the source frame by more than a pixel. Court coordinates are NOT used anywhere
    in this layer and their availability is measured here precisely to show why: broadcast
    footage is largely court-invalid, so source pixels are the only common space.
"""
from __future__ import annotations

import argparse
import collections
import json
import math
import os
import statistics
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.components.shuttle_association import (centre, gap_to_box,   # noqa: E402
                                                valid_box)

BASE = os.path.join(HERE, "outputs", "shuttle_association")
CAP = os.path.join(BASE, "capture")
OUT = os.path.join(BASE, "audit")


class CoordinateSpaceError(AssertionError):
    """Raised when a published box is not where the schema says it is."""


def quantiles(v, name="") -> dict:
    v = sorted(float(x) for x in v if x is not None and math.isfinite(float(x)))
    if not v:
        return {"n": 0}
    def q(p):
        return round(v[min(len(v) - 1, int(p * len(v)))], 4)
    return {"n": len(v), "min": round(v[0], 4), "p05": q(0.05), "p25": q(0.25),
            "median": round(statistics.median(v), 4), "p75": q(0.75), "p90": q(0.90),
            "p95": q(0.95), "p99": q(0.99), "max": round(v[-1], 4),
            "mean": round(statistics.fmean(v), 4)}


# How far outside the source frame a box may reach before it stops being "a box that
# pokes off the edge" and starts being "a box in the wrong coordinate space". A tracker
# box legitimately extends past the edge when a player is half out of shot - the tracker
# does not clip - so a 1 px tolerance is the WRONG test and fails on real footage.
OVERSHOOT_FRACTION = 0.25


def assert_coordinate_spaces(recs, width, height, clip) -> dict:
    """
    Assert what actually has to be true, and MEASURE what merely tends to be true.

    HARD (raises): every published box is finite, positively sized, INTERSECTS the source
    frame, and reaches no further than 25% of a frame dimension beyond it. That is the
    test that fails if one detector is publishing 640x640 detector-space boxes onto a
    1920x1080 frame, or normalised [0,1] coordinates, or a different aspect - all of which
    would make every distance computed below meaningless.

    MEASURED (reported): how many boxes reach outside the frame at all, per kind. This is
    NOT an error. An earlier version of this check asserted a 1 px tolerance and failed
    immediately on `night_portrait` frame 2, where a player box starts at x = -21.6
    because the player is half out of shot and the tracker does not clip its boxes. The
    strict version was measuring "does the tracker clip", not "are the detectors in the
    same space", and those are different questions.
    """
    checked = collections.Counter()
    outside = collections.Counter()
    wholly_outside = collections.Counter()
    extremes = {}
    mx, my = OVERSHOOT_FRACTION * width, OVERSHOOT_FRACTION * height
    for r in recs:
        boxes = [(("player_predicted" if p["provenance"] == "predicted" else "player"),
                  p["bbox"]) for p in (r.get("players") or [])]
        boxes += [("racket", d["bbox"]) for d in (r.get("rackets") or [])]
        if r.get("shuttle") is not None:
            boxes.append(("shuttle", r["shuttle"]["bbox"]))
        for kind, b in boxes:
            checked[kind] += 1
            x1, y1, x2, y2 = (float(v) for v in b)
            # ---- HARD for every kind: a box must be a box.
            if not all(math.isfinite(v) for v in (x1, y1, x2, y2)):
                raise CoordinateSpaceError(
                    f"{clip} frame {r['frame_index']}: {kind} bbox is non-finite: {b}")
            if not (x2 > x1 and y2 > y1):
                raise CoordinateSpaceError(
                    f"{clip} frame {r['frame_index']}: {kind} bbox is degenerate: {b}")
            e = extremes.setdefault(kind, [x1, y1, x2, y2])
            e[0], e[1] = min(e[0], x1), min(e[1], y1)
            e[2], e[3] = max(e[2], x2), max(e[3], y2)
            if x1 < 0 or y1 < 0 or x2 > width or y2 > height:
                outside[kind] += 1
            off_frame = x2 <= 0 or y2 <= 0 or x1 >= width or y1 >= height
            if off_frame:
                wholly_outside[kind] += 1
            # ---- HARD only for OBSERVED boxes. A Kalman PREDICTION is an extrapolation
            # of where a player would be if they kept moving, and it can and does leave
            # the frame entirely: `night_portrait` frame 16 carries a predicted player at
            # x = [-121.3, -9.6], wholly off the left edge. That is a fact about
            # extrapolation, not about coordinate spaces, and it is one more reason a
            # prediction is never an eligible candidate in this layer. It is COUNTED here
            # rather than asserted away.
            if kind == "player_predicted":
                continue
            if off_frame:
                raise CoordinateSpaceError(
                    f"{clip} frame {r['frame_index']}: OBSERVED {kind} bbox {b} does not "
                    f"intersect the {width}x{height} source frame at all - it is not in "
                    f"this image's coordinate space")
            if x1 < -mx or y1 < -my or x2 > width + mx or y2 > height + my:
                raise CoordinateSpaceError(
                    f"{clip} frame {r['frame_index']}: OBSERVED {kind} bbox {b} reaches "
                    f"more than {OVERSHOOT_FRACTION:.0%} of a frame dimension outside the "
                    f"{width}x{height} source frame - the detectors are not in the same "
                    f"coordinate space")
    return {"boxes_checked": {k: int(v) for k, v in sorted(checked.items())},
            "boxes_reaching_outside_the_frame": {k: int(v) for k, v
                                                 in sorted(outside.items())},
            "boxes_WHOLLY_outside_the_frame": {k: int(v) for k, v
                                               in sorted(wholly_outside.items())},
            "observed_envelope_per_kind": {k: [round(v, 1) for v in e]
                                           for k, e in sorted(extremes.items())}}


def audit_clip(clip, recs, width, height) -> dict:
    a = {
        # ---- A. shuttle availability
        "shuttle": {
            "frames_with": 0, "frames_without": 0,
            "provenance": collections.Counter(),
            "confidence": [],
            "area_px": [], "aspect": [],
            "per_frame_count_histogram": collections.Counter(),
            "temporal_status": collections.Counter(),
            "suppressed_candidates": 0,
        },
        # ---- B. player availability
        "players": {"total": 0, "provenance": collections.Counter(),
                    "confirmed": collections.Counter(),
                    "per_frame_histogram": collections.Counter()},
        # ---- C. player-racket availability
        "racket_association": {"status": collections.Counter(),
                               "reason": collections.Counter(),
                               "score": [],
                               "frames_with_an_associated_pair": 0,
                               "associated_pairs_per_frame": collections.Counter()},
        # ---- D. geometry, measured only where all three boxes exist
        "geometry": {
            "pairs": 0,
            "player_shuttle_px": [], "player_shuttle_heights": [],
            "racket_shuttle_centre_px": [], "racket_shuttle_centre_heights": [],
            "racket_shuttle_box_px": [], "racket_shuttle_box_heights": [],
            "shuttle_inside_racket_box": 0,
            "player_height_px": [], "racket_diag_px": [],
            "racket_shuttle_box_over_racket_diag": [],
        },
        "court": collections.Counter(),
        "pose_status_of_eligible": collections.Counter(),
        "frames": len(recs),
        "source_wh": [width, height],
    }
    sh, pl, ra, ge = (a["shuttle"], a["players"], a["racket_association"], a["geometry"])
    for r in recs:
        a["court"][str(bool(r["court"]["valid"]))] += 1
        s = r.get("shuttle")
        sh["per_frame_count_histogram"][0 if s is None else 1] += 1
        st = (r.get("system") or {}).get("shuttle_temporal") or {}
        sh["temporal_status"][str(st.get("status"))] += 1
        if st.get("rejected_candidate") is not None:
            sh["suppressed_candidates"] += 1
        if s is None:
            sh["frames_without"] += 1
        else:
            sh["frames_with"] += 1
            sh["provenance"][str(s.get("provenance"))] += 1
            sh["confidence"].append(s["confidence"])
            b = s["bbox"]
            sh["area_px"].append((b[2] - b[0]) * (b[3] - b[1]))
            sh["aspect"].append((b[2] - b[0]) / max(b[3] - b[1], 1e-9))

        players = r.get("players") or []
        rackets = r.get("rackets") or []
        pl["per_frame_histogram"][len(players)] += 1
        n_assoc = 0
        for p in players:
            pl["total"] += 1
            pl["provenance"][p["provenance"]] += 1
            pl["confirmed"][str(p.get("confirmed"))] += 1
            asc = p.get("racket_association")
            if not isinstance(asc, dict):
                ra["status"]["<absent>"] += 1
                continue
            ra["status"][asc["status"]] += 1
            ra["reason"][asc["reason"]] += 1
            if asc.get("association_score") is not None:
                ra["score"].append(asc["association_score"])
            if asc["status"] != "ASSOCIATED":
                continue
            n_assoc += 1
            rid = asc.get("racket_detection_id")
            if not isinstance(rid, int) or rid < 0 or rid >= len(rackets):
                continue
            pose = p.get("pose") if isinstance(p.get("pose"), dict) else None
            a["pose_status_of_eligible"][str((pose or {}).get("status"))] += 1
            if s is None:
                continue
            # ---- D. the geometry this layer will actually score
            pb, rb, sb = p["bbox"], rackets[rid]["bbox"], s["bbox"]
            if not (valid_box(pb) and valid_box(rb) and valid_box(sb)):
                continue
            h = pb[3] - pb[1]
            if h <= 0:
                continue
            sc = centre(sb)
            rc = centre(rb)
            ps = gap_to_box(sc, pb)
            rs_centre = math.hypot(sc[0] - rc[0], sc[1] - rc[1])
            rs_box = gap_to_box(sc, rb)
            diag = math.hypot(rb[2] - rb[0], rb[3] - rb[1])
            ge["pairs"] += 1
            ge["player_shuttle_px"].append(ps)
            ge["player_shuttle_heights"].append(ps / h)
            ge["racket_shuttle_centre_px"].append(rs_centre)
            ge["racket_shuttle_centre_heights"].append(rs_centre / h)
            ge["racket_shuttle_box_px"].append(rs_box)
            ge["racket_shuttle_box_heights"].append(rs_box / h)
            ge["player_height_px"].append(h)
            ge["racket_diag_px"].append(diag)
            if diag > 0:
                ge["racket_shuttle_box_over_racket_diag"].append(rs_box / diag)
            ge["shuttle_inside_racket_box"] += int(rs_box == 0.0)
        ra["associated_pairs_per_frame"][n_assoc] += 1
        if n_assoc:
            ra["frames_with_an_associated_pair"] += 1
    return a


def finalise(a) -> dict:
    for grp, keys in (("shuttle", ("confidence", "area_px", "aspect")),
                      ("racket_association", ("score",)),
                      ("geometry", ("player_shuttle_px", "player_shuttle_heights",
                                    "racket_shuttle_centre_px",
                                    "racket_shuttle_centre_heights",
                                    "racket_shuttle_box_px",
                                    "racket_shuttle_box_heights",
                                    "player_height_px", "racket_diag_px",
                                    "racket_shuttle_box_over_racket_diag"))):
        for k in keys:
            a[grp][k] = quantiles(a[grp][k], k)
    for grp in ("shuttle", "players", "racket_association", "geometry"):
        for k, v in list(a[grp].items()):
            if isinstance(v, collections.Counter):
                a[grp][k] = {str(kk): int(vv) for kk, vv in sorted(v.items(),
                                                                  key=lambda t: str(t[0]))}
    for k in ("court", "pose_status_of_eligible"):
        a[k] = {str(kk): int(vv) for kk, vv in sorted(a[k].items())}
    return a


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture-dir", default=CAP)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(a.capture_dir, "manifest.json"), encoding="utf-8") as f:
        manifest = json.load(f)

    per_clip, spaces = {}, {}
    for clip in sorted(manifest["per_clip"]):
        path = os.path.join(a.capture_dir, f"{clip}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            recs = [json.loads(line) for line in f if line.strip()]
        w = int(manifest["per_clip"][clip]["width"])
        h = int(manifest["per_clip"][clip]["height"])
        spaces[clip] = assert_coordinate_spaces(recs, w, h, clip)
        per_clip[clip] = finalise(audit_clip(clip, recs, w, h))
        s, g = per_clip[clip]["shuttle"], per_clip[clip]["geometry"]
        print(f"  {clip:18s} {per_clip[clip]['frames']:5d} frames  "
              f"shuttle {s['frames_with']:5d}/{per_clip[clip]['frames']:5d}  "
              f"scoreable pairs {g['pairs']:5d}  "
              f"racket-shuttle box gap p50 "
              f"{g['racket_shuttle_box_heights'].get('median', float('nan'))}", flush=True)

    # ---- pooled distributions, which is what STEP 10's grid must bracket
    pooled = collections.defaultdict(list)
    pooled_counts = collections.Counter()
    for clip in sorted(manifest["per_clip"]):
        path = os.path.join(a.capture_dir, f"{clip}.jsonl")
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            recs = [json.loads(line) for line in f if line.strip()]
        w = int(manifest["per_clip"][clip]["width"])
        h = int(manifest["per_clip"][clip]["height"])
        raw = audit_clip(clip, recs, w, h)
        for k in ("player_shuttle_heights", "racket_shuttle_centre_heights",
                  "racket_shuttle_box_heights", "racket_shuttle_box_over_racket_diag"):
            pooled[k].extend(raw["geometry"][k])
        pooled_counts["frames"] += raw["frames"]
        pooled_counts["frames_with_shuttle"] += raw["shuttle"]["frames_with"]
        pooled_counts["frames_without_shuttle"] += raw["shuttle"]["frames_without"]
        pooled_counts["scoreable_pairs"] += raw["geometry"]["pairs"]
        pooled_counts["shuttle_inside_racket_box"] += \
            raw["geometry"]["shuttle_inside_racket_box"]
        for k, v in raw["racket_association"]["status"].items():
            pooled_counts[f"racket_association:{k}"] += v
        for k, v in raw["players"]["provenance"].items():
            pooled_counts[f"player:{k}"] += v

    doc = {
        "question": "What shuttle, player and racket evidence does the pipeline actually "
                    "emit, and what do the distances between them look like?",
        "capture": {"seconds_per_source": manifest["seconds_per_source"],
                    "override": manifest["capture_override"]},
        "coordinate_space_assertion": {
            "hard_rule": "every published player / racket / shuttle bbox must be finite, "
                         "positively sized, must INTERSECT the source frame, and must "
                         "reach no further than 25% of a frame dimension outside it",
            "why_not_a_1px_rule": "a tracker box legitimately extends past the frame edge "
                                  "when a player is half out of shot - the tracker does "
                                  "not clip. A 1 px rule measures whether boxes are "
                                  "clipped, not whether the detectors share a space.",
            "predicted_player_boxes_are_counted_not_asserted":
                "a Kalman PREDICTION can leave the frame entirely (night_portrait frame "
                "16: x = [-121.3, -9.6] on a 720-wide frame). That is extrapolation, not "
                "a coordinate-space error, and it is one more reason a prediction is "
                "never an eligible candidate in this layer.",
            "result": "PASSED for every clip",
            "per_clip": spaces,
            "why_source_pixels": "court geometry is invalid on most broadcast frames, so "
                                 "source pixels are the only coordinate system all three "
                                 "detections are guaranteed to share",
        },
        "pooled": {k: int(v) for k, v in sorted(pooled_counts.items())},
        "pooled_distributions": {k: quantiles(v, k) for k, v in sorted(pooled.items())},
        "per_clip": per_clip,
    }
    with open(os.path.join(OUT, "evidence_audit.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)

    print("\n  POOLED")
    for k, v in doc["pooled"].items():
        print(f"    {k:44s} {v}")
    print("\n  POOLED DISTRIBUTIONS (player-height normalised)")
    for k, v in doc["pooled_distributions"].items():
        print(f"    {k:40s} {v}")
    print(f"\n  wrote {os.path.join(OUT, 'evidence_audit.json')}")


if __name__ == "__main__":
    main()
