"""
PHASE 5C QC: every candidate through the unchanged Phase 5B checks, then 5C's refinements,
de-duplication, outputs and reports. Called by `scripts/phase5c_serve_scale.py qc`.

WHAT 5C ADDS ON TOP OF phase5b_serve_seed.qc_one (none of it relaxes a 5B check)
    - finer rejection names: UPSIDE_DOWN_COURT, PLAYER_SELECTION_UNCERTAIN, COURT_GEOMETRY_INVALID,
      DUPLICATE_EVENT;
    - a court-geometry gate: the contact-local court's image quad must be convex, non-degenerate
      and ordered (far edge above near edge);
    - diagnostics for EVERY candidate, including rejected ones: the hitter-association status at
      the annotated frame, so player ambiguity is counted even where contact failed first;
    - de-duplication of events and videos, including the 9 FineBadminton-20K broadcasts that are
      frame-identical ShuttleSet matches.
"""
from __future__ import annotations

import collections
import csv
import gzip
import io
import json
import math
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402

LOW_DIR = os.path.join(C.OUT5C, "low_serve")
HIGH_DIR = os.path.join(C.OUT5C, "high_serve")
LOW_NPZ = os.path.join(C.OUT5C, "low_serve_features.npz")
HIGH_NPZ = os.path.join(C.OUT5C, "high_serve_features.npz")
VIDEO_IDENTITY = os.path.join(C.REP5C, "video_identity.json")
SUGGESTIONS = os.path.join(C.REP5C, "high_serve_suggestions.json")
LEAKAGE = S.R("reports", "serve_source_leakage.json")
DEDUP_FRAMES = S.PRE                  # two accepted events on one canonical video, same side,
                                      # within 15 frames, are the same serve

ACCEPTED = ("PASS",)


# ==================================================================== video identity
def video_identity(paths):
    """sha256 + measured geometry for every video, and every duplicate relation found."""
    doc = S.load(VIDEO_IDENTITY, {}) or {}
    vids = doc.get("videos", {})
    for p in sorted(set(paths)):
        if p in vids or not os.path.exists(S.R(p)):
            continue
        m = S.source_validation({"video_path": p})
        vids[p] = {"sha256": m.get("sha256"), "fps": m.get("fps"), "frames": m.get("frame_count"),
                   "duration_s": m.get("duration_s"), "resolution": m.get("resolution")}
    # every video of a known same-broadcast pair is hashed too, so twin detection never depends
    # on which candidates happen to use the ShuttleSet side
    for r in (S.load(LEAKAGE, {}) or {}).get("rows", []):
        if r.get("verdict") == "SAME_BROADCAST" and r.get("frame_count_equal"):
            for p in ("badminton_dataset/raw/finebadminton/videos/%s.mp4"
                      % r["finebadminton_video"], r.get("other_video")):
                if p and p not in vids and os.path.exists(S.R(p)):
                    m = S.source_validation({"video_path": p})
                    vids[p] = {"sha256": m.get("sha256"), "fps": m.get("fps"),
                               "frames": m.get("frame_count"),
                               "duration_s": m.get("duration_s"),
                               "resolution": m.get("resolution")}
    # canonical identity: a FineBadminton-20K video that is the SAME broadcast as a held
    # ShuttleSet video (identical frame count + frame hashes, 5A) takes the ShuttleSet sha.
    canon = {p: v["sha256"] for p, v in vids.items()}
    same = []
    for r in (S.load(LEAKAGE, {}) or {}).get("rows", []):
        if r.get("verdict") == "SAME_BROADCAST" and r.get("frame_count_equal"):
            fb = "badminton_dataset/raw/finebadminton/videos/%s.mp4" % r["finebadminton_video"]
            ss = r.get("other_video")
            same.append({"finebadminton": fb, "shuttleset": ss, "match": r["match"]})
            if ss in vids:
                canon[fb] = vids[ss]["sha256"]
            elif ss and os.path.exists(S.R(ss)):
                canon[fb] = S.sha256_of(S.R(ss))
    by_sha = collections.defaultdict(list)
    for p, v in vids.items():
        by_sha[v["sha256"]].append(p)
    geom = collections.defaultdict(list)
    for p, v in vids.items():
        geom[(v["frames"], v["fps"], tuple(v["resolution"] or []))].append(p)
    # identical geometry is a duplicate SIGNAL, not a verdict: frames decide (5A's test)
    import check_serve_source_leakage as LK
    known = {tuple(sorted((p["finebadminton"], p["shuttleset"]))) for p in same}
    checked = doc.get("geometry_checks", {})
    for g in geom.values():
        for i in range(len(g)):
            for j in range(i + 1, len(g)):
                key = "|".join(sorted((g[i], g[j])))
                if key in checked:
                    continue
                if tuple(sorted((g[i], g[j]))) in known:
                    checked[key] = {"verdict": "KNOWN_SAME_BROADCAST"}
                    continue
                same_f, dists = LK.frames_agree(S.R(g[i]), S.R(g[j]),
                                                vids[g[i]]["duration_s"] or 0.0)
                checked[key] = {"verdict": "SAME_BROADCAST_NEW" if same_f else
                                "DIFFERENT_VIDEO_SAME_GEOMETRY", "frame_hash_distances": dists}
    out = {"videos": vids, "canonical_sha": canon, "same_broadcast_pairs": same,
           "geometry_checks": checked,
           "new_duplicates": [k for k, v in checked.items()
                              if v["verdict"] == "SAME_BROADCAST_NEW"],
           "identical_sha_groups": [g for g in by_sha.values() if len(g) > 1],
           "identical_geometry_groups": [g for g in geom.values() if len(g) > 1]}
    S.dump(VIDEO_IDENTITY, out)
    return out


# ==================================================================== refinements
def quad_problems(q):
    """The court quad in image space must be a real, convex, correctly ordered quadrilateral."""
    pts = [(float(x), float(y)) for x, y in q]
    area = 0.0
    for i in range(4):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % 4]
        area += x0 * y1 - x1 * y0
    area = abs(area) / 2.0
    signs = set()
    for i in range(4):
        (ax, ay), (bx, by), (cx, cy) = pts[i], pts[(i + 1) % 4], pts[(i + 2) % 4]
        cross = (bx - ax) * (cy - by) - (by - ay) * (cx - bx)
        signs.add(cross > 0)
    probs = []
    if not all(math.isfinite(v) for p in pts for v in p):
        probs.append("non-finite corner")
    if area < 1000.0:
        probs.append("degenerate area %.0f px2" % area)
    if len(signs) != 1:
        probs.append("not convex")
    return probs


def refine(rec, c, court_quad=None):
    """5B category -> 5C category, from the exact detail 5B recorded. Never un-rejects."""
    if rec["qc_status"] != "REJECTED":
        if court_quad is not None:
            probs = quad_problems(court_quad)
            if probs:
                rec.update(qc_status="REJECTED", rejection_reason="COURT_GEOMETRY_INVALID",
                           rejection_detail="contact-local court quad: %s" % probs)
        return rec
    d = rec.get("rejection_detail") or ""
    if rec["rejection_reason"] == "MISSING_COURT" and "COURT_ORIENTATION_FLIPPED" in d:
        rec["rejection_reason"] = "UPSIDE_DOWN_COURT"
    elif rec["rejection_reason"] == "MISSING_PLAYER" and (
            "AMBIGUOUS" in d or "PLAYER_TRACK_INCONSISTENT" in d):
        rec["rejection_reason"] = "PLAYER_SELECTION_UNCERTAIN"
    return rec


def diagnostics(c, rec):
    """Hitter association at the annotated/marked frame, for every candidate."""
    from src.stroke.stroke_inference import perception_to_evidence
    from src.stroke.court_frame import associate_hitter
    from streamlit_app.services.contact_stroke_service import court_frame_for
    p = S.perc_path(c)
    if not os.path.exists(p):
        return {}
    with gzip.open(p, "rt", encoding="utf-8") as fh:
        recs = json.load(fh)["records"]
    f0 = rec.get("contact_frame") or c.get("contact_annotation") or c["search"][0]
    court = court_frame_for(c["event_id"], sorted(recs, key=lambda r: abs(
        int(r.get("frame_index", 1 << 30)) - f0)))
    side = rec.get("side") or c.get("side")
    if court is None or side not in ("top", "bottom"):
        return {"association_at_frame": "NO_COURT_OR_SIDE"}
    poses, _, _ = perception_to_evidence(recs)
    return {"association_at_frame": associate_hitter(poses.get(f0) or [], side, court)["status"],
            "diagnostic_frame": f0}


def contact_local_quad(c, rec):
    """Recompute the court the 5B check used (same inputs, same order) to test its geometry."""
    from streamlit_app.services.contact_stroke_service import court_frame_for
    with gzip.open(S.perc_path(c), "rt", encoding="utf-8") as fh:
        recs = json.load(fh)["records"]
    by_f = {r["frame_index"]: r for r in recs if isinstance(r.get("frame_index"), int)}
    same = [by_f[f] for f in range(rec["window_start"], rec["window_end"] + 1)]
    same.sort(key=lambda r: abs(r["frame_index"] - rec["contact_frame"]))
    court = court_frame_for(c["event_id"], same)
    return None if court is None else court.quad


# ==================================================================== running QC
def run(cands, FB, names, human=None):
    S.perc_path = C.perc_path              # 5B's checks read the 5C/5B shared cache
    out, tensors = [], {}
    for i, c in enumerate(cands):
        h = (human or {}).get(c["event_id"])
        rec = S.qc_one(c, False, FB, names, human=h)
        X = rec.pop("_X", None)
        quad = contact_local_quad(c, rec) if rec["qc_status"] != "REJECTED" else None
        rec = refine(rec, c, quad)
        rec["court_orientation_status"] = rec.get("court_orientation")
        rec["diagnostics"] = diagnostics(c, rec)
        rec["match_id"] = c.get("match_id")
        rec["players_in_match"] = c.get("players_in_match")
        rec["contact_annotation_semantics"] = c.get("contact_annotation_semantics")
        if h is not None:
            rec["human_annotation"] = {k: h.get(k) for k in (
                "annotator_id", "annotation_timestamp", "confidence", "contact_frame",
                "contact_annotation_status", "matches_automatic_suggestion", "regression")}
        if rec["qc_status"] in ("PASS", "CONTROL_PASS", "BFMD_SERVE_REVIEW_REQUIRED") \
                and X is not None:
            tensors[c["event_id"]] = X
        out.append(rec)
        if (i + 1) % 100 == 0:
            print("  qc %d/%d" % (i + 1, len(cands)), flush=True)
    return out, tensors


def dedup(recs, tensors, identity, prior):
    """
    One serve counted once. Key: canonical video sha + server side + contact frame within
    +-DEDUP_FRAMES. `prior` are events already counted in an earlier phase; a new event that
    matches one is a DUPLICATE_EVENT and is not added.
    """
    canon = identity["canonical_sha"]
    kept = list(prior)
    for r in recs:
        if r["qc_status"] != "PASS":
            continue
        key = (canon.get(r["provenance"]["video_path"], r["video_sha256"]), r.get("side"))
        hit = next((k for k in kept if (k["canonical_sha"], k["side"]) == key
                    and abs(k["contact_frame"] - r["contact_frame"]) <= DEDUP_FRAMES), None)
        if hit is not None:
            r.update(qc_status="REJECTED", rejection_reason="DUPLICATE_EVENT",
                     rejection_detail="same serve as %s (%s)" % (hit["event_id"], hit["origin"]))
            tensors.pop(r["event_id"], None)
            continue
        kept.append({"event_id": r["event_id"], "canonical_sha": key[0], "side": key[1],
                     "contact_frame": r["contact_frame"], "origin": "phase5c"})
    return kept


def prior_events(identity):
    """Serves already feature-ready before 5C: the 5B High Serve samples (5B's own video)."""
    doc = S.load(S.OUT_JSON, {}) or {}
    canon = identity["canonical_sha"]
    out = []
    for r in doc.get("records", []):
        if r.get("qc_status") == "PASS" and r.get("target") == "high_serve":
            vp = r["provenance"]["video_path"]
            out.append({"event_id": r["event_id"], "canonical_sha": canon.get(vp, r["video_sha256"]),
                        "side": r.get("side"), "contact_frame": r["contact_frame"],
                        "origin": "phase5b cross-annotated"})
    return out


def write_split(recs, tensors, folder, npz):
    import numpy as np
    os.makedirs(folder, exist_ok=True)
    acc = [r for r in recs if r["qc_status"] == "PASS"]
    rej = [r for r in recs if r["qc_status"] != "PASS"]
    for name, rows in (("accepted.jsonl", acc), ("rejected.jsonl", rej)):
        with io.open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
            for r in rows:
                fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    keys = sorted(r["event_id"] for r in acc)
    np.savez_compressed(npz, keys=np.array(keys),
                        X=np.stack([tensors[k] for k in keys]) if keys
                        else np.zeros((0, S.WINDOW, 104), np.float32))
    return len(acc), len(rej)


def suggestions(queue):
    """The failed estimator's output per High Serve, stored ONLY as AUTOMATIC_SUGGESTION."""
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    out = {}
    for c in queue:
        p = C.perc_path(c)
        if not os.path.exists(p) or c.get("side") not in ("top", "bottom"):
            continue
        with gzip.open(p, "rt", encoding="utf-8") as fh:
            recs = json.load(fh)["records"]
        poses, shuttle, _ = perception_to_evidence(recs)
        mid = sum(c["interval"]) // 2
        court = court_frame_for(c["event_id"], sorted(recs, key=lambda r: abs(
            int(r.get("frame_index", 1 << 30)) - mid)))
        if court is None:
            continue
        f, _ = S.flight_onset(poses, shuttle, c["side"], court, tuple(c["interval"]))
        out[c["event_id"]] = {"frame": f, "label": "AUTOMATIC_SUGGESTION",
                              "method": "shuttle flight onset at the server (FAILED its BFMD "
                                        "validation: coverage 0.43, agreement 0.69)"}
    S.dump(SUGGESTIONS, {"note": "context for the reviewer only; never a contact",
                         "suggestions": out})
    return out


def read_split(folder, npz):
    """Records + tensors of a finished workstream, exactly as written."""
    import numpy as np
    recs = []
    for name in ("accepted.jsonl", "rejected.jsonl"):
        with io.open(os.path.join(folder, name), encoding="utf-8") as fh:
            recs += [json.loads(l) for l in fh if l.strip()]
    z = np.load(npz)
    XR = z["X"]
    return recs, {k: XR[i] for i, k in enumerate(z["keys"])}


def qc(high_only=False):
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    low = S.load(C.LOW_CANDS)["candidates"]
    queue = S.load(C.HIGH_QUEUE)["candidates"]
    identity = video_identity([c["video_path"] for c in low + queue]
                              + [r["provenance"]["video_path"]
                                 for r in (S.load(S.OUT_JSON, {}) or {}).get("records", [])
                                 if r.get("qc_status") == "PASS"])
    suggestions(queue)

    # ---- Workstream A (high_only: the finished Low Serve results are read back, untouched)
    if high_only:
        low_recs, low_t = read_split(LOW_DIR, LOW_NPZ)
    else:
        print("low serve QC over %d candidates" % len(low), flush=True)
        low_recs, low_t = run(low, FB, names)
        dedup(low_recs, low_t, identity, [])
        low_acc, low_rej = write_split(low_recs, low_t, LOW_DIR, LOW_NPZ)

    # ---- Workstream B: only human-confirmed contacts become windows
    from streamlit_app.services import high_serve_contact_annotation_service as SVC
    confirmed = SVC.confirmed_contacts(C.ANNOT_STORE)
    latest = SVC.latest(C.ANNOT_STORE)
    to_build = [c for c in queue if c["event_id"] in confirmed]
    high_recs, high_t = run(to_build, FB, names, human=confirmed)
    dedup(high_recs, high_t, identity, prior_events(identity))
    for c in queue:
        if c["event_id"] in confirmed:
            continue
        a = latest.get(c["event_id"])
        high_recs.append({
            "event_id": c["event_id"], "dataset": c["dataset"], "target": "high_serve",
            "video_id": c["video_id"], "source_label": c["source_label"],
            "proposed_class": c["proposed_class"], "stroke_class": None,
            "interval": c["interval"], "side": c.get("side"),
            "provenance": dict(c.get("provenance") or {}, video_path=c["video_path"]),
            "video_sha256": (identity["videos"].get(c["video_path"]) or {}).get("sha256"),
            "contact_frame": None, "contact_frame_source": "HUMAN" if a else None,
            "contact_frame_status": (a.get("contact_annotation_status") if a
                                     else "PENDING_HUMAN_ANNOTATION"),
            "qc_status": "REJECTED" if a else "PENDING_HUMAN_ANNOTATION",
            "rejection_reason": ("CONTACT_UNCERTAIN" if a and a.get(
                "contact_annotation_status") == "CONTACT_UNCERTAIN" else
                "REJECTED_BY_REVIEWER" if a else None),
            "rejection_detail": ("reviewer rejected: %s" % a.get("rejection_reason")) if a
            else "awaiting a registered reviewer's contact mark"})
    high_acc, high_rej = write_split(high_recs, high_t, HIGH_DIR, HIGH_NPZ)

    import phase5c_report as REP
    doc = REP.build(low_recs, high_recs, queue, identity, confirmed, latest)
    S.dump(C.OUT_JSON, doc)
    REP.write_all(doc, low_recs, high_recs)
    print("PHASE_5C_STATUS")
    for k, v in doc["status"].items():
        if k != "SUCCESS_CRITERIA":
            print("%s: %s" % (k, v))
    return doc
