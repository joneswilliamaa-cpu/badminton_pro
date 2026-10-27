"""
PHASE 5E QC and assembly. Called by scripts/phase5e_unified_rebuild.py.

Every BFMD event goes through scripts/phase5b_serve_seed.qc_one - the SAME function, frozen
thresholds and contact contract that produced the Low Serve reference - reading the unified
perception run of its source video. Nothing from the old BFMD feature cache enters the unified
corpus; the old windows are read only by the audit, as the BASELINE side of the
pipeline-source test.
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5c_qc as Q5C                                                # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402

# 5B's own cache lookup, captured before anything here repoints S.perc_path
S_PERC_PATH = S.perc_path

REBUILD_QC = os.path.join(E.OUT, "bfmd_rebuild_qc.jsonl")
REBUILD_NPZ = os.path.join(E.OUT, "bfmd_rebuild_features.npz")
IDENTITY = os.path.join(E.OUT, "video_identity.json")
U_NPZ = os.path.join(E.OUT, "unified_features.npz")
U_META = os.path.join(E.OUT, "unified_metadata.jsonl")
U_PROV = os.path.join(E.OUT, "unified_provenance.jsonl")
U_QC = os.path.join(E.OUT, "unified_qc.csv")
U_MANIFEST = os.path.join(E.OUT, "unified_manifest.json")
HASHES = os.path.join(E.OUT, "artifact_hashes.json")
REPRO = os.path.join(E.OUT, "hash_reproducibility.json")
LOW_ACC = os.path.join(C.OUT5C, "low_serve", "accepted.jsonl")
HIGH_ACC = os.path.join(C.OUT5C, "high_serve", "accepted.jsonl")
ACCEPT = ("PASS", "CONTROL_PASS")
PERCEPTION_SPAN = {"bfmd_rebuild": "merged rally span, contact +-55 kept (Phase 5E)",
                   "reference": "per-event span [contact-55, contact+55] (Phase 5B/5C cache)"}


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def jsonl(path):
    return E.jsonl(path) if os.path.exists(path) else []


# ==================================================================== candidates
def events():
    return E.jsonl(E.EVENTS)


def candidate(e):
    """A 5E event built by 5B's own bfmd_candidate - the shape every serve candidate had."""
    prod = e["role"] == "production"
    mapping = ({"result": e["class"],
                "basis": "BFMD label '%s' (%s)" % (e["original_annotation_label"],
                                                   e["original_annotation_status"])}
               if prod else {"result": "MANUAL_REVIEW", "basis": "GENERIC serve (control only)"})
    c = S.bfmd_candidate(e["event_id"], e["source_video_id"], e["original_contact_frame"],
                         e["side"], e["original_annotation_label"], mapping,
                         "bfmd_rebuild" if prod else "generic_serve_control", e.get("player_id"))
    assert c["video_path"].replace("\\", "/") == e["source_video_path"], e["event_id"]
    c["provenance"].update({k: e[k] for k in ("old_feature_artifact", "old_partition",
                                              "old_feature_row", "old_identity_proof",
                                              "span_id", "rally_id", "timestamp_ms")})
    c["match_id"] = e["match_id"]
    return c


def use_spans(evs):
    """5B's checks read a perception cache through S.perc_path: point it at the merged span."""
    idx = {e["event_id"]: e["span_id"] for e in evs}
    S.perc_path = lambda c: E.span_path(idx[c["event_id"]])


# ==================================================================== pipeline guard
def perception_unchanged():
    """
    Regenerate the fingerprint (it covers the QC code too) and refuse to run if anything the
    perception caches depend on differs from the fingerprint taken when perception started.
    """
    at = S.load(E.FINGERPRINT_AT_PERCEPTION)
    E.fingerprint()
    cur = S.load(E.FINGERPRINT)
    changed = [k for k in E.PERCEPTION_INPUTS
               if at["files_sha256"].get(k) != cur["files_sha256"].get(k)]
    if at.get("pose_model") != cur.get("pose_model"):
        changed.append("pose_model")
    if changed:
        raise SystemExit("PERCEPTION INPUTS CHANGED since perception ran: %s - the caches no "
                         "longer describe this pipeline" % changed)
    return cur


# ==================================================================== equivalence
EQUIV_REF = os.path.join(E.OUT, "equivalence_reference")
EQUIV_SAMPLE = os.path.join(E.OUT, "equivalence_sample.json")
EQUIV_REPORT = S.R("reports", "PHASE_5E_RALLY_EVENT_EQUIVALENCE.md")
# what the feature builder consumes from a frame record (perception_to_evidence +
# court_frame_for): every player's bbox and keypoints, the shuttle bbox, court validity and
# geometry. Tracker bookkeeping is reported separately - the builder does not read it.
MEASURED = ("player_detections", "player_selection", "pose", "shuttle", "court")
BOOKKEEPING = ("tracker_bookkeeping", "shot_boundary")
EQUIV_TOLERANCE = 0      # byte-for-byte: the project defines no numerical tolerance for
                         # perception outputs (and forbids invented epsilons)
SAMPLE_RULE = ("fixed before any mid-rally result: in every equivalence span holding >= 2 "
               "events, the event whose contact is nearest the span's middle, never the span's "
               "first event (the first event's reference span starts where the merged span "
               "does, so it cannot test a longer warm-up)")
VERDICT_RULE = ("fixed before any mid-rally result: PASS iff every compared event has the same "
                "QC outcome (status, reason, contact estimate, window, court frame, cut), a "
                "byte-identical tensor wherever one was built, and byte-identical "
                "player detections, player selection, pose, shuttle and court on all 31 "
                "window frames. Tolerance %d." % EQUIV_TOLERANCE)


def equivalence_sample():
    """The pre-registered mid-rally sample; written once, never re-drawn."""
    if os.path.exists(EQUIV_SAMPLE):
        return S.load(EQUIV_SAMPLE)
    plan = S.load(E.PLAN)
    evs = {e["event_id"]: e for e in events()}
    spans = {s["span_id"]: s for s in plan["spans"]}
    out = []
    for sid in sorted(plan["equivalence_spans"]):
        sp = spans[sid]
        es = sorted((evs[i] for i in sp["events"]), key=lambda e: e["original_contact_frame"])
        if len(es) < 2:
            continue
        mid = (sp["start"] + sp["end"]) / 2.0
        e = min(es[1:], key=lambda e: (abs(e["original_contact_frame"] - mid),
                                       e["original_contact_frame"]))
        c = candidate(e)
        c["span_id"] = sid
        out.append(c)
    doc = {"generated_at": now(), "rule": SAMPLE_RULE, "verdict_rule": VERDICT_RULE,
           "candidates": out}
    S.dump(EQUIV_SAMPLE, doc)
    return doc


def perceive_reference():
    """
    Per-event reference runs for the mid-rally sample, by 5B's OWN perceive() - the code that
    produced the per-event caches - pointed at the sample and a separate cache folder.
    """
    equivalence_sample()
    old = (S.CAND, S.PERC_DIR, S.perc_path)
    try:
        S.CAND, S.PERC_DIR, S.perc_path = EQUIV_SAMPLE, EQUIV_REF, S_PERC_PATH
        S.perceive()
    finally:
        S.CAND, S.PERC_DIR, S.perc_path = old


def ref_cache(c):
    """Where 5B's perc_path puts this candidate's cache when PERC_DIR is EQUIV_REF."""
    return os.path.join(EQUIV_REF, os.path.basename(S_PERC_PATH(c)))


def _records(path):
    import gzip
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    return d["span"], {r["frame_index"]: r for r in d["records"]
                       if isinstance(r.get("frame_index"), int)}


def _views(by, frames, side, court):
    """Per-frame components, ordered by box so track-id numbering cannot hide or fake a match."""
    from src.stroke.court_frame import associate_hitter
    from src.stroke.stroke_inference import perception_to_evidence
    poses, _, _ = perception_to_evidence([by[f] for f in frames if f in by])
    out = {}
    for f in frames:
        r = by.get(f)
        if r is None:
            out[f] = None
            continue
        pl = sorted(r.get("players") or [], key=lambda p: json.dumps(p.get("bbox")))
        hit = associate_hitter(poses.get(f) or [], side, court)["hitter"] if court else None
        out[f] = {
            "player_detections": [[p.get("bbox"), p.get("confidence"), p.get("provenance"),
                                   p.get("is_player"), p.get("court_half")] for p in pl],
            "player_selection": None if hit is None else hit.get("bbox"),
            "pose": [(p.get("pose") or {}).get("keypoints") for p in pl],
            "shuttle": (None if not r.get("shuttle") else
                        [r["shuttle"].get("bbox"), r["shuttle"].get("confidence")]),
            "court": [(r.get("court") or {}).get(k) for k in (
                "valid", "homography_image_to_court", "keypoints_image", "confidence")],
            "tracker_bookkeeping": [[p.get("local_track_id"), p.get("track_age_frames"),
                                     p.get("frames_since_seen"), p.get("confirmed"),
                                     (p.get("identity") or {}).get("stable_player_id")]
                                    for p in pl],
            "shot_boundary": (r.get("shot") or {}).get("is_boundary")}
    return out


def _court(event_id, by, frames, contact):
    from streamlit_app.services.contact_stroke_service import court_frame_for
    recs = sorted((by[f] for f in frames if f in by),
                  key=lambda r: abs(r["frame_index"] - contact))
    return court_frame_for(event_id, recs)


def _differing(va, vb, frames, k):
    return [f for f in frames if json.dumps(None if va.get(f) is None else va[f][k])
            != json.dumps(None if vb.get(f) is None else vb[f][k])]


def _magnitude(ra, mb, window):
    """
    How large the window differences are (description only - the verdict is byte-for-byte):
    frames whose player count differs, and per matched player (nearest box) the largest box
    coordinate and keypoint displacement in pixels.
    """
    import math
    box, kp, count = [], [], 0
    for f in window:
        A = (ra.get(f) or {}).get("players") or []
        B = (mb.get(f) or {}).get("players") or []
        if len(A) != len(B):
            count += 1
        for p in A:
            if not B or not p.get("bbox"):
                continue
            q = min(B, key=lambda q: sum(abs(a - b) for a, b in zip(p["bbox"], q["bbox"])))
            box.append(max(abs(a - b) for a, b in zip(p["bbox"], q["bbox"])))
            ka, kb = (p.get("pose") or {}).get("keypoints"), (q.get("pose") or {}).get("keypoints")
            if ka and kb:
                kp.append(max(math.hypot(x["x"] - y["x"], x["y"] - y["y"]) for x, y in zip(ka, kb)))
    med = lambda v: round(sorted(v)[len(v) // 2], 3) if v else None               # noqa: E731
    return {"frames_player_count_differs": count,
            "box_max_px_median": med(box), "box_max_px_max": round(max(box), 3) if box else None,
            "keypoint_max_px_median": med(kp),
            "keypoint_max_px_max": round(max(kp), 3) if kp else None}


def warmup_by_class():
    """
    Context before each contact in its merged span, per class. warm-up == 55 is exactly the
    per-event reference context (the event opens its span); anything longer is the MID_RALLY
    case the equivalence test measures.
    """
    import statistics
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    t = collections.defaultdict(list)
    for e in events():
        t[e["class"] or "generic_serve_control"].append(
            e["original_contact_frame"] - spans[e["span_id"]]["start"])
    return {k: {"events": len(v), "reference_context": sum(1 for w in v if w <= E.MARGIN),
                "share_reference_context": round(sum(1 for w in v if w <= E.MARGIN) / len(v), 4),
                "median_warmup_frames": statistics.median(v)} for k, v in sorted(t.items())}


def compare_event(c, ref_path, merged_path, kind):
    """One event, both caches: every component per frame, then qc_one on each cache."""
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    cf = c["contact_annotation"]
    rspan, ra = _records(ref_path)
    mspan, mb = _records(merged_path)
    lo, hi = max(rspan[0], mspan[0]), min(rspan[1], mspan[1])
    window = list(range(cf - S.PRE, cf + S.POST + 1))
    overlap = list(range(lo, hi + 1))
    side = c.get("side")
    va = _views(ra, overlap, side, _court(c["event_id"], ra, window, cf))
    vb = _views(mb, overlap, side, _court(c["event_id"], mb, window, cf))
    comp = {}
    for k in MEASURED + BOOKKEEPING:
        dw, do = _differing(va, vb, window, k), _differing(va, vb, overlap, k)
        comp[k] = {"window_frames_differing": len(dw), "overlap_frames_differing": len(do),
                   "first_differing_frames": do[:5]}
    missing = [f for f in window if va.get(f) is None or vb.get(f) is None]
    magnitude = _magnitude(ra, mb, window)
    try:
        S.perc_path = lambda _c: ref_path
        a = S.qc_one(dict(c), False, FB, names)
        S.perc_path = lambda _c: merged_path
        b = S.qc_one(dict(c), False, FB, names)
    finally:
        S.perc_path = S_PERC_PATH
    xa, xb = a.pop("_X", None), b.pop("_X", None)
    both = xa is not None and xb is not None
    keys = ("qc_status", "rejection_reason", "contact_estimate", "contact_frame",
            "window_start", "window_end", "court_source_frame", "camera_cut", "player_present",
            "shuttle_present", "player_track_quality")
    pres = [names.index(n) for n in ("player.present", "shuttle.present", "opponent.present",
                                     "context.court_valid")]
    sha = lambda x: None if x is None else hashlib.sha256(                     # noqa: E731
        np.ascontiguousarray(x, np.float32).tobytes()).hexdigest()
    row = {"event_id": c["event_id"], "kind": kind, "class": c.get("proposed_class"),
           "reference_span": rspan, "merged_span": mspan,
           "warmup_frames": {"reference": cf - rspan[0], "merged": cf - mspan[0]},
           "overlap": [lo, hi], "window_frames_missing": missing, "components": comp,
           "magnitude_in_window": magnitude,
           "tensors": ("both" if both else "neither" if xa is None and xb is None
                       else "only_reference" if xa is not None else "only_merged"),
           "tensor_identical": bool(both and np.array_equal(xa, xb)),
           "tensor_sha256": [sha(xa), sha(xb)],
           "max_abs_diff": float(np.abs(xa - xb).max()) if both else None,
           "features_differing": int((xa != xb).any(0).sum()) if both else None,
           "mask_identical": (bool(np.array_equal(xa[:, pres], xb[:, pres])
                                   and np.array_equal(xa == 0, xb == 0)) if both else None),
           "qc_identical": all(a.get(k) == b.get(k) for k in keys),
           "reference": {k: a.get(k) for k in keys}, "merged": {k: b.get(k) for k in keys}}
    row["measured_identical_in_window"] = all(comp[k]["window_frames_differing"] == 0
                                              for k in MEASURED) and not missing
    row["equivalent"] = bool(row["qc_identical"] and row["measured_identical_in_window"]
                             and (row["tensors"] == "neither" or row["tensor_identical"]))
    return row


def equivalence():
    """
    Rally-level vs event-level processing, two ways:
      FIRST_EVENT - the Phase 5B BFMD events inside the 5E universe, against their 5B per-event
                    caches (same start frame: tests only a longer span END);
      MID_RALLY   - the pre-registered sample, against fresh per-event runs by 5B's perceive
                    (the merged span starts EARLIER: tests the longer warm-up).
    """
    ev = {(e["source_video_id"], e["original_contact_frame"]): e for e in events()}
    rows = []
    for c in S.load(S.CAND)["candidates"]:
        if c["dataset"] != "BFMD":
            continue
        e = ev.get((c["video_id"], c["contact_annotation"]))
        if e is None:
            rows.append({"event_id": c["event_id"], "kind": "FIRST_EVENT",
                         "status": "NOT_IN_5E_UNIVERSE",
                         "why": "this 5B BFMD event was never one of the 10,167 cached BFMD "
                                "windows, so it has no 5E event or span"})
            continue
        if not os.path.exists(E.span_path(e["span_id"])):
            rows.append({"event_id": c["event_id"], "kind": "FIRST_EVENT",
                         "status": "SPAN_NOT_READY"})
            continue
        r = compare_event(c, S_PERC_PATH(c), E.span_path(e["span_id"]), "FIRST_EVENT")
        rows.append(dict(r, status="COMPARED", unified_event_id=e["event_id"],
                         target_5b=c["target"]))
    sample = equivalence_sample()
    for c in sample["candidates"]:
        if not os.path.exists(ref_cache(c)):
            rows.append({"event_id": c["event_id"], "kind": "MID_RALLY",
                         "status": "REFERENCE_NOT_RUN"})
            continue
        r = compare_event(c, ref_cache(c), E.span_path(c["span_id"]), "MID_RALLY")
        rows.append(dict(r, status="COMPARED", unified_event_id=c["event_id"]))
    done = [r for r in rows if r["status"] == "COMPARED"]
    by_kind = {}
    for k in ("FIRST_EVENT", "MID_RALLY"):
        d = [r for r in done if r["kind"] == k]
        by_kind[k] = {"events": sum(1 for r in rows if r["kind"] == k), "compared": len(d),
                      "not_in_5e_universe": sum(1 for r in rows if r["kind"] == k and
                                                r["status"] == "NOT_IN_5E_UNIVERSE"),
                      "equivalent": sum(1 for r in d if r["equivalent"]),
                      "qc_identical": sum(1 for r in d if r["qc_identical"]),
                      "with_both_tensors": sum(1 for r in d if r["tensors"] == "both"),
                      "tensor_identical": sum(1 for r in d if r["tensor_identical"]),
                      "measured_identical_in_window": sum(
                          1 for r in d if r["measured_identical_in_window"])}
    pending = [r for r in rows if r["status"] in ("SPAN_NOT_READY", "REFERENCE_NOT_RUN")]
    verdict = ("INCOMPLETE" if pending or not by_kind["MID_RALLY"]["compared"] else
               "PASS" if all(r["equivalent"] for r in done) else "FAIL")
    doc = {"generated_at": now(), "verdict": verdict, "verdict_rule": VERDICT_RULE,
           "tolerance": EQUIV_TOLERANCE, "sample_rule": SAMPLE_RULE,
           "measured_components": MEASURED, "bookkeeping_components": BOOKKEEPING,
           "by_kind": by_kind, "warmup_by_class": warmup_by_class(),
           "events": len(rows), "compared": len(done),
           "with_both_tensors": sum(1 for r in done if r["tensors"] == "both"),
           "tensor_identical": sum(1 for r in done if r["tensor_identical"]),
           "outcome_identical": sum(1 for r in done if r["qc_identical"]),
           "equivalent": sum(1 for r in done if r["equivalent"]),
           "rows": rows}
    S.dump(E.EQUIV, doc)
    import phase5e_report as REP
    REP.write_equivalence(doc, EQUIV_REPORT)
    print(verdict, by_kind)
    return doc


# ==================================================================== video identity
def _years(s):
    return set(re.findall(r"(?<!\d)((?:19|20)\d\d)(?!\d)", s or ""))


def serve_records():
    """The accepted serve windows of the reference path, exactly as 5B/5C wrote them."""
    out = []
    for r in jsonl(LOW_ACC):
        out.append(("phase5c_low_serve", r))
    for r in S.load(S.OUT_JSON)["records"]:
        if r["qc_status"] == "PASS" and r["target"] == "high_serve":
            out.append(("phase5b_high_serve", r))
    for r in jsonl(HIGH_ACC):
        out.append(("phase5c_high_serve_human", r))
    return out


def identity(bfmd_paths):
    """
    5E's video identity: every BFMD video hashed, the 5C canonical map for the serve videos
    (read, never rewritten), and three twin tests between the BFMD and serve videos:
    identical sha, identical geometry decided by frame hashes, and same broadcast by name
    (same year and both players).
    """
    import check_serve_source_leakage as LK
    import phase5d_readiness_audit as D
    base = S.load(os.path.join(C.REP5C, "video_identity.json"))
    vids = {}
    for p in sorted(set(bfmd_paths)):
        m = S.source_validation({"video_path": p})
        vids[p] = {"sha256": m.get("sha256"), "fps": m.get("fps"), "frames": m.get("frame_count"),
                   "duration_s": m.get("duration_s"), "resolution": m.get("resolution"),
                   "exists": m.get("exists")}
    canon = dict(base["canonical_sha"])
    canon.update({p: v["sha256"] for p, v in vids.items()})
    serve = serve_records()
    serve_paths = sorted({r["provenance"]["video_path"] for _, r in serve})
    sv = {p: base["videos"].get(p) or {} for p in serve_paths}
    sha_twins = [[b, s] for b, bv in vids.items() for s, v in sv.items()
                 if bv["sha256"] and bv["sha256"] == v.get("sha256")]
    geom = []
    for b, bv in vids.items():
        for s, v in sv.items():
            if (bv["frames"], bv["fps"], tuple(bv["resolution"] or [])) == \
                    (v.get("frames"), v.get("fps"), tuple(v.get("resolution") or [])):
                same, dists = LK.frames_agree(S.R(b), S.R(s), bv["duration_s"] or 0.0)
                geom.append({"bfmd": b, "serve": s, "same_broadcast": bool(same),
                             "frame_hash_distances": dists})
    players_b = S.load(E.BFMD_WIN_JSON)["players_by_video"]
    name_rows = []
    serve_matches = {}
    for _, r in serve:
        m = r.get("match_id") or r.get("video_id")
        serve_matches[m] = {D.norm_name(p) for p in (r.get("players_in_match") or [])}
    for vid, ps in sorted(players_b.items()):
        pb = {D.norm_name(p) for p in ps}
        for m, pm in sorted(serve_matches.items()):
            if _years(vid) & _years(m) and len(pb & pm) >= 2:
                name_rows.append({"bfmd_video": vid, "serve_match": m,
                                  "shared_year": sorted(_years(vid) & _years(m)),
                                  "shared_players": sorted(pb & pm)})
    doc = {"generated_at": now(), "bfmd_videos": vids, "canonical_sha": canon,
           "serve_videos": len(serve_paths),
           "serve_canonical_source": S.rel(os.path.join(C.REP5C, "video_identity.json")),
           "twins": {"identical_sha": sha_twins,
                     "identical_geometry_checked": geom,
                     "same_broadcast_by_frames": [g for g in geom if g["same_broadcast"]],
                     "same_match_by_name": name_rows},
           "bfmd_years": sorted({y for v in players_b for y in _years(v)}),
           "serve_years": sorted({y for m in serve_matches for y in _years(m)})}
    S.dump(IDENTITY, doc)
    return doc


# ==================================================================== rebuild QC
def dedup(recs, canon, prior):
    """
    The project's identity policy (5C): canonical video sha + hitter side + contact frame within
    +-15 is one physical event. Production events first, then the generic-serve controls, each
    against everything already kept - including the reference serve windows (`prior`).
    """
    kept = list(prior)
    for role in ("production", "generic_serve_control"):
        for r in recs:
            if r.get("role") != role or r["qc_status"] not in ACCEPT:
                continue
            key = (canon.get(r["provenance"]["video_path"], r["video_sha256"]), r.get("side"))
            hit = next((k for k in kept if (k["canonical_sha"], k["side"]) == key
                        and abs(k["contact_frame"] - r["contact_frame"]) <= Q5C.DEDUP_FRAMES),
                       None)
            if hit is not None:
                r.update(qc_status="REJECTED", rejection_reason="DUPLICATE_EVENT",
                         rejection_detail="same physical event as %s (%s)"
                                          % (hit["event_id"], hit["origin"]),
                         duplicate_of=hit["event_id"])
                continue
            kept.append({"event_id": r["event_id"], "canonical_sha": key[0], "side": key[1],
                         "contact_frame": r["contact_frame"], "origin": "phase5e " + role})
    return kept


def qc():
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    perception_unchanged()
    fp_sha = E.sha(E.FINGERPRINT)
    evs = events()
    ident = identity([e["source_video_path"] for e in evs])
    canon = ident["canonical_sha"]
    use_spans(evs)
    recs, tensors = [], {}
    for i, e in enumerate(evs):
        c = candidate(e)
        if not os.path.exists(E.span_path(e["span_id"])):
            recs.append({"event_id": e["event_id"], "role": e["role"], "stroke_class": None,
                         "class_source": e["class"], "qc_status": "PENDING_PERCEPTION",
                         "rejection_reason": None, "provenance": c["provenance"],
                         "source_event": e})
            continue
        rec = S.qc_one(c, False, FB, names)
        X = rec.pop("_X", None)
        quad = Q5C.contact_local_quad(c, rec) if rec["qc_status"] != "REJECTED" else None
        rec = Q5C.refine(rec, c, quad)
        rec["court_orientation_status"] = rec.get("court_orientation")
        rec["diagnostics"] = Q5C.diagnostics(c, rec)
        rec.update(role=e["role"], match_id=e["match_id"], class_source=e["class"],
                   span_id=e["span_id"], perception_span=PERCEPTION_SPAN["bfmd_rebuild"],
                   pipeline_fingerprint_sha256=fp_sha, source_event=e)
        if rec["qc_status"] in ACCEPT and X is not None:
            tensors[e["event_id"]] = X
        recs.append(rec)
        if (i + 1) % 250 == 0:
            print("  rebuild qc %d/%d" % (i + 1, len(evs)), flush=True)
    prior = []
    for origin, r in serve_records():
        vp = r["provenance"]["video_path"]
        prior.append({"event_id": r["event_id"], "canonical_sha": canon.get(vp, r["video_sha256"]),
                      "side": r.get("side"), "contact_frame": r["contact_frame"],
                      "origin": origin})
    dedup(recs, canon, prior)
    os.makedirs(E.OUT, exist_ok=True)
    with io.open(REBUILD_QC + ".part", "w", encoding="utf-8") as fh:
        for r in recs:
            fh.write(json.dumps(r, ensure_ascii=False, default=str) + "\n")
    keys = sorted(r["event_id"] for r in recs if r["qc_status"] in ACCEPT)
    np.savez_compressed(REBUILD_NPZ + ".part.npz", keys=np.array(keys),
                        X=np.stack([tensors[k] for k in keys]) if keys
                        else np.zeros((0, S.WINDOW, len(names)), np.float32))
    os.replace(REBUILD_QC + ".part", REBUILD_QC)
    os.replace(REBUILD_NPZ + ".part.npz", REBUILD_NPZ)
    print(collections.Counter((r.get("role"), r["qc_status"], r.get("rejection_reason"))
                              for r in recs).most_common())


# ==================================================================== assembly
def load_npz(path):
    import numpy as np
    z = np.load(path)
    X = z["X"]
    return {str(k): X[i] for i, k in enumerate(z["keys"])}


def corpus_rows():
    """(origin, record, tensor) for every window of the unified corpus - unified path only."""
    rows = []
    rbx = load_npz(REBUILD_NPZ)
    for r in jsonl(REBUILD_QC):
        if r.get("role") == "production" and r["qc_status"] == "PASS":
            rows.append(("phase5e_bfmd_rebuild", r, rbx[r["event_id"]]))
    tx = {"phase5c_low_serve": load_npz(Q5C.LOW_NPZ), "phase5b_high_serve": load_npz(S.OUT_NPZ),
          "phase5c_high_serve_human": load_npz(Q5C.HIGH_NPZ)}
    for origin, r in serve_records():
        rows.append((origin, r, tx[origin][r["event_id"]]))
    return rows


def controls():
    rbx = load_npz(REBUILD_NPZ)
    return [(r, rbx[r["event_id"]]) for r in jsonl(REBUILD_QC)
            if r.get("role") == "generic_serve_control" and r["qc_status"] == "CONTROL_PASS"]


def reproducibility():
    """
    Feature-hash reproducibility: recompute every reference serve tensor from its perception
    cache with TODAY's qc_one, and a stratified sample of rebuilt BFMD tensors a second time.
    Identical bytes = the stored artifacts are exactly what this code produces.
    """
    import hashlib
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    out = {"generated_at": now()}
    h = lambda x: hashlib.sha256(np.ascontiguousarray(x, np.float32).tobytes()).hexdigest()  # noqa: E731
    saved = S.perc_path
    try:
        lowx = load_npz(Q5C.LOW_NPZ)
        low_c = {c["event_id"]: c for c in S.load(C.LOW_CANDS)["candidates"]}
        S.perc_path = C.perc_path
        rows = []
        for eid in sorted(lowx):
            r = S.qc_one(low_c[eid], False, FB, names)
            x = r.pop("_X", None)
            rows.append({"event_id": eid, "stored": h(lowx[eid]),
                         "recomputed": None if x is None else h(x)})
        out["low_serve"] = {"recomputed": len(rows),
                            "identical": sum(1 for r in rows if r["stored"] == r["recomputed"]),
                            "rows": rows}
        seedx = load_npz(S.OUT_NPZ)
        seed_c = {c["event_id"]: c for c in S.load(S.CAND)["candidates"]}
        S.perc_path = S_PERC_PATH
        rows = []
        for origin, r in serve_records():
            if origin != "phase5b_high_serve":
                continue
            q = S.qc_one(seed_c[r["event_id"]], False, FB, names)
            x = q.pop("_X", None)
            rows.append({"event_id": r["event_id"], "stored": h(seedx[r["event_id"]]),
                         "recomputed": None if x is None else h(x)})
        out["high_serve_seed"] = {"recomputed": len(rows), "identical": sum(
            1 for r in rows if r["stored"] == r["recomputed"]), "rows": rows}
        rbx = load_npz(REBUILD_NPZ)
        evs = {e["event_id"]: e for e in events()}
        use_spans(list(evs.values()))
        by_cls = collections.defaultdict(list)
        for r in jsonl(REBUILD_QC):
            if r["qc_status"] in ACCEPT:
                by_cls[r.get("stroke_class") or "generic_serve_control"].append(r)
        rows = []
        for cls in sorted(by_cls):
            for r in by_cls[cls][:10]:
                q = S.qc_one(candidate(evs[r["event_id"]]), False, FB, names)
                x = q.pop("_X", None)
                rows.append({"event_id": r["event_id"], "class": cls,
                             "stored": h(rbx[r["event_id"]]),
                             "recomputed": None if x is None else h(x)})
        out["bfmd_rebuild_sample"] = {"recomputed": len(rows), "identical": sum(
            1 for r in rows if r["stored"] == r["recomputed"]), "rows": rows}
    finally:
        S.perc_path = saved
    S.dump(REPRO, out)
    return out


def audit():
    import phase5e_audit
    return phase5e_audit.audit()


def report():
    import phase5e_audit
    return phase5e_audit.report_only()
