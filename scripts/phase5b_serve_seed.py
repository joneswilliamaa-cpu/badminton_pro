"""
PHASE 5B - serve seed: real High / Low Serve video -> validated (31, 104) candidate samples.

    .venv313/Scripts/python.exe scripts/phase5b_serve_seed.py select
    .venv313/Scripts/python.exe scripts/phase5b_serve_seed.py perceive      # GPU, cached
    .venv313/Scripts/python.exe scripts/phase5b_serve_seed.py qc            # CPU, re-runnable

WHAT THIS IS
    A SEED: 20-50 High Serve and 20-50 Low Serve candidates, plus a Flick Serve control, run
    through the project's UNCHANGED perception and feature path. Nothing in src/ is modified,
    nothing is trained, and no train/val/test manifest is written.

WHAT IS FIXED BEFORE ANY CANDIDATE IS SCORED
    Every threshold is a module constant below, chosen before the first perception run and not
    moved afterwards. The contact estimator is validated on BFMD's annotated serve contacts and
    may only confirm a candidate's contact if it passes that validation.

OUTPUT
    reports/phase5b/candidates.json            the frozen seed
    outputs/phase5b/perception/<event>.json.gz perception records per candidate window
    reports/phase5b_serve_seed.json            every QC record + the estimator validation
    reports/SERVE_FEATURE_QC.csv               the QC table (brief section 18)
    outputs/phase5b/serve_seed_features.npz    the (31, 104) tensors, keyed by event_id
"""
from __future__ import annotations

import argparse
import collections
import copy
import csv
import datetime
import glob
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

R = lambda *p: os.path.join(ROOT, *p)                                    # noqa: E731
CAND = R("reports", "phase5b", "candidates.json")
PERC_DIR = R("outputs", "phase5b", "perception")
OUT_JSON = R("reports", "phase5b_serve_seed.json")
OUT_CSV = R("reports", "SERVE_FEATURE_QC.csv")
OUT_NPZ = R("outputs", "phase5b", "serve_seed_features.npz")
MANIFEST = R("data", "manifests", "production_stroke_manifest.jsonl")
CONTACTS = R("badminton_dataset", "unified", "annotations", "contacts",
             "contact_annotations.jsonl")
BFMD_CSV = R("reports", "BFMD_SERVE_REVIEW_CANDIDATES.csv")
FB_DIR = R("badminton_dataset", "raw", "finebadminton")
ZEN_DIR = R("badminton_dataset", "raw", "fine_badminton_zenodo", "extract")
VB_DIR = R("badminton_dataset", "raw", "videobadminton", "extract", "VideoBadminton_Dataset")
BFMD_VIDEOS = R("dataset", "BFMD_data", "videos")
ALIGN = R("reports", "broadcast_alignment.json")
REGISTRY = R("config", "serve_source_registry.json")

# ==================================================================== frozen seed sizes
FB20K_VIDEOS = (("0068", 10), ("0025", 10), ("0069", 9))   # first N explicit high serves each
ZENODO_HIGH = "ALL"                                           # all 21 explicit High Serve
SHUTTLESET_LOW = 30                                           # first low serve of 30 matches
BFMD_GENERIC = 10                                             # first proposed-low per video
VB_SHORT = 10                                                 # first 10 clips by filename
FLICK_CONTROL = 20                                            # first 2 per BFMD video
XHIGH_MATCH_FRAMES = 30     # FineBadminton hit start <-> ShuttleSet serve frame (5A's rule)
LEAKAGE = R("reports", "serve_source_leakage.json")

# ==================================================================== frozen thresholds
PRE, POST = 15, 15
WINDOW = PRE + POST + 1
SPAN_MARGIN = 40            # perception frames either side of the contact search range
FB20K_SEARCH = (-3, 20)     # contact search relative to FineBadminton start_frame. 5A measured
                            # start_frame - ShuttleSet frame: median -8, p10 -11, p90 -4.
ANNOT_SEARCH = 15           # search +-15 around an annotated contact for corroboration
CONTACT_TOL = 3             # estimator and annotation agree within +-3 frames
EST_MIN_AGREE = 0.75        # estimator valid if >= 75% of its BFMD outputs agree ...
EST_MIN_COVER = 0.60        # ... and it returns an output for >= 60% of BFMD events
ONSET_NEXT = 4              # flight onset: shuttle seen at t and >= 3 of t+1..t+4
ONSET_MIN_SEEN = 3
ONSET_REACH_H = 0.6         # shuttle at t within 0.6 x hitter-box height of the hitter box
ONSET_MOVE_H = 0.15         # and moving away by >= 0.15 x box height over the next frames
ONSET_MOVE_MIN_PX = 6.0     # ... and at least 6 px
HIST_CUT_CORR = 0.5         # consecutive-frame histogram correlation below this = cut
TS_TOL = 0.5                # timestamp step must be within (1 +- 0.5) x frame period
MIN_PLAYER_FRAMES = 16      # hitter present in a majority of the 31 frames
MAX_PLAYER_JUMP = 0.10      # normalised court units per frame (~1.3 m); more = identity swap
MIN_POST_SHUTTLE = 5        # shuttle seen in >= 5 of the 15 post-contact frames

REJECTION_CATEGORIES = ("CAMERA_CUT", "INSUFFICIENT_PRECONTACT", "INSUFFICIENT_POSTCONTACT",
                        "MISSING_SHUTTLE", "MISSING_PLAYER", "MISSING_COURT", "INVALID_WINDOW",
                        "FEATURE_GENERATION_FAILURE", "CONTACT_UNCERTAIN",
                        "SOURCE_VIDEO_UNAVAILABLE")


# ==================================================================== helpers
def load(path, default=None):
    if not os.path.exists(path):
        return default
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def dump(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1, default=str)


def rel(path):
    return os.path.relpath(path, ROOT).replace("\\", "/")


_SHA = {}


def sha256_of(path):
    if path not in _SHA:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        _SHA[path] = h.hexdigest()
    return _SHA[path]


# ==================================================================== 1. selection
def select():
    import serve_label_policy as POLICY
    reg = POLICY.load_registry()
    cands = []

    # ---- High: FineBadminton-20K, explicit single-label "high serve"
    for vid, n in FB20K_VIDEOS:
        path = os.path.join(FB_DIR, "videos", "%s.mp4" % vid)
        with io.open(os.path.join(FB_DIR, "annotations", "%s_updated.json" % vid),
                     encoding="utf-8") as fh:
            doc = json.load(fh)
        hits = []
        for r in doc:
            for h in r.get("hitting") or []:
                fa = h.get("Foundational Actions Level") or {}
                if fa.get("hit type") == "serve" and (fa.get("subtype") or []) == ["high serve"]:
                    hits.append((h["start_frame"], h, fa, r))
        for start, h, fa, r in sorted(hits, key=lambda x: x[0])[:n]:
            m = POLICY.map_serve_label("FineBadminton-20K", fa["subtype"], registry=reg)
            cands.append({
                "event_id": "fb20k_%s_%d" % (vid, start), "dataset": "FineBadminton-20K",
                "target": "high_serve", "video_id": vid, "video_path": rel(path),
                "source_label": "+".join(fa["subtype"]), "proposed_class": m["result"],
                "label_basis": m["basis"], "side": fa.get("hitter"),
                "side_source": "FineBadminton 'hitter' field",
                "contact_annotation": None, "interval": [start, h["end_frame"]],
                "search": [start + FB20K_SEARCH[0], min(h["end_frame"], start + FB20K_SEARCH[1])],
                "source_player": h.get("player"), "fps_annotation": r.get("fps"),
                "provenance": {"source_file": rel(os.path.join(FB_DIR, "annotations",
                                                               "%s_updated.json" % vid)),
                               "source_row": "rally %s-%s hit start %d" % (
                                   r["start_frame"], r["end_frame"], start),
                               "video_url": ("https://huggingface.co/datasets/Moujuruo/"
                                             "Finebadminton-20K/resolve/main/videos/%s.mp4" % vid),
                               "rights_status": "LICENSE_BLOCKED",
                               "label_origin": "FineBadminton annotation (paper: human "
                                               "annotators review and refine pipeline output)"}})

    # ---- High: Fine-Badminton (Zenodo), explicit "High Serve"
    for f in sorted(glob.glob(os.path.join(ZEN_DIR, "annotations", "*_dataframe.csv"))):
        title = os.path.basename(f).rsplit("_dataframe.csv", 1)[0]
        path = os.path.join(ZEN_DIR, "videos", title + ".mp4")
        with io.open(f, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for r in rows:
            if r["label"] != "High Serve":
                continue
            s, e = int(r["start"]), int(r["end"])
            m = POLICY.map_serve_label("Fine-Badminton", r["label"], registry=reg)
            side = {"Upper Half": "top", "Lower Half": "bottom"}.get(r["location"])
            cands.append({
                "event_id": "fbzen_%s_%d" % (hashlib.sha1(title.encode()).hexdigest()[:8], s),
                "dataset": "Fine-Badminton", "target": "high_serve", "video_id": title,
                "video_path": rel(path), "source_label": r["label"],
                "proposed_class": m["result"], "label_basis": m["basis"], "side": side,
                "side_source": "Fine-Badminton 'location' (%s)" % r["location"],
                "contact_annotation": None, "interval": [s, e], "search": [s, e],
                "source_player": None, "fps_annotation": None,
                "provenance": {"source_file": rel(f), "source_row": "start %d end %d" % (s, e),
                               "video_url": ("inside https://zenodo.org/records/20292976/files/"
                                             "Fine-Badminton.zip (md5-verified)"),
                               "rights_status": "LICENSE_BLOCKED",
                               "label_origin": "Fine-Badminton frame-level annotation"}})

    # ---- High, cross-annotated (added after the frozen seed was BLOCKED on contact evidence):
    # a FineBadminton-20K explicit "high serve" on a broadcast that is FRAME-IDENTICAL to a
    # ShuttleSet match takes its contact from ShuttleSet's human hit-frame annotation of the
    # same serve. Label from FineBadminton, contact from ShuttleSet, video = the held ShuttleSet
    # download (identical frame count, 5A leakage check).
    al = load(ALIGN, {})
    aligned = {v["match_id"]: v for v in al.get("videos", [])
               if v["verdict"] == "FRAME_ALIGNMENT_PASS"}
    same = {r["finebadminton_video"]: r for r in load(LEAKAGE, {}).get("rows", [])
            if r["verdict"] == "SAME_BROADCAST" and r.get("frame_count_equal")}
    ss_serves = collections.defaultdict(list)
    for line in io.open(MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line or '"SERVE"' not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == "ShuttleSet" and r.get("event_type") == "SERVE" \
                and r.get("contact_frame") is not None:
            ss_serves[r["match_id"]].append(r)
    for vid in sorted(same):
        match = same[vid]["match"]
        with io.open(os.path.join(FB_DIR, "annotations", "%s_updated.json" % vid),
                     encoding="utf-8") as fh:
            doc = json.load(fh)
        for r in doc:
            for h in r.get("hitting") or []:
                fa = h.get("Foundational Actions Level") or {}
                if fa.get("hit type") != "serve" or (fa.get("subtype") or []) != ["high serve"]:
                    continue
                best = min(ss_serves.get(match, []),
                           key=lambda e: abs(e["contact_frame"] - h["start_frame"]), default=None)
                if best is None or abs(best["contact_frame"] - h["start_frame"]) \
                        > XHIGH_MATCH_FRAMES:
                    continue
                m = POLICY.map_serve_label("FineBadminton-20K", fa["subtype"], registry=reg)
                pos = ((best.get("attributes") or {}).get("player_position") or {}).get("value")
                video = (best.get("provenance") or {}).get("video") or {}
                cands.append({
                    "event_id": "xhigh_%s" % best["event_id"],
                    "dataset": "FineBadminton-20K x ShuttleSet", "target": "high_serve",
                    "video_id": best["video_id"], "video_path": video.get("path"),
                    "source_label": "high serve (FineBadminton) / %s (ShuttleSet)"
                                    % best["source_label"],
                    "proposed_class": m["result"], "label_basis": m["basis"],
                    "label_consistency": ("ShuttleSet calls the same serve %s (long serve): "
                                          "consistent with High Serve"
                                          % best["source_label"]
                                          if best["source_label"] == "發長球"
                                          else "CONFLICT: ShuttleSet calls it %s"
                                          % best["source_label"]),
                    "side": None, "side_source": "ShuttleSet player_location %s through the "
                                                 "contact-local court" % (pos,),
                    "player_location": pos, "contact_annotation": best["contact_frame"],
                    "interval": None, "search": [best["contact_frame"] - ANNOT_SEARCH,
                                                 best["contact_frame"] + ANNOT_SEARCH],
                    "source_player": h.get("player"), "fps_annotation": None,
                    "seed_stage": "extension_after_block",
                    "provenance": {
                        "source_file": rel(os.path.join(FB_DIR, "annotations",
                                                        "%s_updated.json" % vid)),
                        "source_row": "FineBadminton %s hit start %d; ShuttleSet %s"
                                      % (vid, h["start_frame"],
                                         best["provenance"]["sources"][0]["source_row"]),
                        "contact_source_file": best["provenance"]["sources"][0]["source_file"],
                        "video_url": video.get("source_url"),
                        "video_equivalence": "FineBadminton %s == ShuttleSet %s: identical "
                                             "frame count and frame hashes (5A)" % (vid, match),
                        "alignment": video.get("alignment"),
                        "rights_status": "LICENSE_BLOCKED",
                        "label_origin": "FineBadminton subtype; contact = ShuttleSet human "
                                        "hit-frame annotation of the same serve"}})

    # ---- Low: ShuttleSet short serve + landing_height 2 (LOW_SERVE_BY_LANDING_HEIGHT)
    ok = aligned
    first = {}
    for line in io.open(MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line or "low_serve" not in line:
            continue
        r = json.loads(line)
        if r["dataset"] != "ShuttleSet" or r.get("stroke_class") != "low_serve" \
                or r["match_id"] not in ok or r.get("contact_frame") is None:
            continue
        cur = first.get(r["match_id"])
        if cur is None or r["contact_frame"] < cur["contact_frame"]:
            first[r["match_id"]] = r
    ss_low_pool = 0
    for line in io.open(MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' in line and "low_serve" in line:
            r = json.loads(line)
            if r["dataset"] == "ShuttleSet" and r.get("stroke_class") == "low_serve" \
                    and r["match_id"] in ok and r.get("contact_frame") is not None:
                ss_low_pool += 1
    for mid in sorted(first)[:SHUTTLESET_LOW]:
        cands.append(shuttleset_low_candidate(first[mid], ok[mid], reg, POLICY))

    # ---- Low (review only): BFMD generic serves the 5A rule proposed as low_serve
    with io.open(BFMD_CSV, encoding="utf-8") as fh:
        bf = [r for r in csv.DictReader(fh) if r["proposed_label"] == "low_serve"
              and r["confidence"] == "HEURISTIC_2_OF_2"]
    seen = set()
    for r in sorted(bf, key=lambda r: (r["video_id"], int(r["contact_frame"]))):
        if r["video_id"] in seen or len(seen) >= BFMD_GENERIC:
            continue
        seen.add(r["video_id"])
        m = POLICY.map_serve_label("BFMD", "serve", registry=reg)
        cands.append(bfmd_candidate(r["event_id"], r["video_id"], int(r["contact_frame"]),
                                    r["side"], "serve", m, "low_serve_review", r["player_id"]))

    # ---- Flick control: BFMD explicit flick serves, first 2 per video
    fl = collections.defaultdict(list)
    for line in io.open(CONTACTS, encoding="utf-8"):
        if '"flick_serve"' not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == "BFMD" and r["stroke_label"] == "flick_serve" \
                and r.get("contact_frame") is not None:
            fl[r["video_id"]].append(r)
    ctrl = []
    for v in sorted(fl):
        ctrl += sorted(fl[v], key=lambda r: r["contact_frame"])[:2]
    eid = {}
    for line in io.open(MANIFEST, encoding="utf-8"):
        if '"BFMD"' in line and '"flick_serve"' in line:
            r = json.loads(line)
            eid[(r["video_id"], r["contact_frame"])] = r["event_id"]
    for r in ctrl[:FLICK_CONTROL]:
        m = POLICY.map_serve_label("BFMD", "flick_serve", registry=reg)
        cands.append(bfmd_candidate(eid.get((r["video_id"], r["contact_frame"])), r["video_id"],
                                    r["contact_frame"], (r.get("notes") or "").replace("side=", ""),
                                    "flick_serve", m, "flick_control", r.get("player_id")))

    # ---- Low: VideoBadminton Short Serve (documented definition)
    for f in sorted(glob.glob(os.path.join(VB_DIR, "00_Short Serve", "*.mp4")))[:VB_SHORT]:
        m = POLICY.map_serve_label("VideoBadminton", "Short Serve", registry=reg)
        stem = os.path.splitext(os.path.basename(f))[0]
        cands.append({
            "event_id": "vb_%s" % stem, "dataset": "VideoBadminton", "target": "low_serve",
            "video_id": stem, "video_path": rel(f), "source_label": "Short Serve",
            "proposed_class": m["result"], "label_basis": m["basis"], "side": None,
            "side_source": "not needed - rejected on pre-contact evidence before association",
            "contact_annotation": None, "interval": [0, None], "search": None,
            "clip_starts_at_contact": True, "source_player": None, "fps_annotation": None,
            "provenance": {"source_file": "VideoBadminton_Dataset.zip / 00_Short Serve/%s.mp4"
                                          % stem,
                           "video_url": "https://drive.google.com/file/d/"
                                        "1KW5Q8Hd8-J75FdnehMjHw1WvdXDv1UxB/view",
                           "rights_status": "LICENSE_UNKNOWN",
                           "label_origin": "VideoBadminton class folder"}})

    audit = load(R("reports", "serve_dataset_audit.json"), {})
    zl = ((audit.get("fine_badminton_zenodo") or {}).get("labels") or {}).get(
        "serve_label_counts") or {}
    pools = {
        "high_interval_only": ((audit.get("finebadminton") or {}).get("serve_hits_by_subtype")
                               or {}).get("high serve", 0) + zl.get("High Serve", 0),
        "high_cross_annotated": sum(1 for c in cands if c["event_id"].startswith("xhigh_")),
        "low_shuttleset_in_pass_matches": ss_low_pool,
        "low_videobadminton_short": len(glob.glob(os.path.join(VB_DIR, "00_Short Serve",
                                                               "*.mp4"))),
        "bfmd_generic_serves": sum(1 for _ in io.open(BFMD_CSV, encoding="utf-8")) - 1,
    }
    doc = {"generated_by": "scripts/phase5b_serve_seed.py select",
           "pools": pools,
           "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "seed_sizes": {"fb20k": FB20K_VIDEOS, "zenodo_high": ZENODO_HIGH,
                          "shuttleset_low": SHUTTLESET_LOW, "bfmd_generic": BFMD_GENERIC,
                          "videobadminton_short": VB_SHORT, "flick_control": FLICK_CONTROL},
           "counts": dict(collections.Counter(c["dataset"] + ":" + c["target"] for c in cands)),
           "candidates": cands}
    dump(CAND, doc)
    print("candidates:", doc["counts"])


def shuttleset_low_candidate(r, aligned, reg, POLICY):
    """One ShuttleSet manifest record -> a Low Serve candidate. Shared by 5B and 5C."""
    lh = ((r.get("attributes") or {}).get("landing_height") or {}).get("value")
    m = POLICY.map_serve_label("ShuttleSet", r["source_label"], {"landing_height": lh}, reg)
    pos = ((r.get("attributes") or {}).get("player_position") or {}).get("value")
    video = (r.get("provenance") or {}).get("video") or {}
    return {
        "event_id": r["event_id"], "dataset": "ShuttleSet", "target": "low_serve",
        "video_id": r["video_id"], "video_path": video.get("path"),
        "source_label": r["source_label"], "proposed_class": m["result"],
        "label_basis": "%s (%s, landing_height=%s)" % (m["basis"], m.get("rule"), lh),
        "side": None, "side_source": "ShuttleSet player_location %s through the "
                                     "contact-local court" % (pos,),
        "player_location": pos, "contact_annotation": r["contact_frame"],
        "interval": None, "search": [r["contact_frame"] - ANNOT_SEARCH,
                                     r["contact_frame"] + ANNOT_SEARCH],
        "source_player": r.get("player_id"), "fps_annotation": aligned["measured_fps"],
        "match_id": r.get("match_id"), "players_in_match": r.get("players_in_match"),
        "provenance": {"source_file": r["provenance"]["sources"][0]["source_file"],
                       "source_row": r["provenance"]["sources"][0]["source_row"],
                       "video_url": video.get("source_url"),
                       "alignment": video.get("alignment"),
                       "rights_status": (r.get("rights_reference") or {}).get("rights_status"),
                       "label_origin": "ShuttleSet human annotation + landing_height rule"}}


def bfmd_candidate(event_id, video_id, frame, side, label, mapping, target, player):
    path = os.path.join(BFMD_VIDEOS, "%s.mp4" % video_id)
    return {"event_id": event_id, "dataset": "BFMD", "target": target, "video_id": video_id,
            "video_path": rel(path), "source_label": label,
            "proposed_class": mapping["result"], "label_basis": mapping["basis"],
            "side": side or None, "side_source": "BFMD contact annotation notes",
            "contact_annotation": frame, "interval": None,
            "search": [frame - ANNOT_SEARCH, frame + ANNOT_SEARCH],
            "source_player": player, "fps_annotation": None,
            "provenance": {"source_file": rel(CONTACTS), "source_row": "%s @ %d" % (video_id,
                                                                                  frame),
                           "video_url": "see dataset/BFMD_data/Badminton_video_list.csv",
                           "rights_status": "LICENSE_BLOCKED",
                           "label_origin": "BFMD contact annotation"}}


# ==================================================================== 2. perception
def span_of(c):
    s = c["search"]
    return max(0, s[0] - SPAN_MARGIN), s[1] + SPAN_MARGIN


def perc_path(c):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", c["event_id"])[:120]
    return os.path.join(PERC_DIR, safe + ".json.gz")


def perceive(limit=None):
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    import cv2
    doc = load(CAND)
    todo = [c for c in doc["candidates"] if c.get("search") is not None
            and not os.path.exists(perc_path(c))]
    if limit:
        todo = todo[:limit]
    print("perception windows to run:", len(todo), flush=True)
    if not todo:
        return
    cfg, base, _, _ = load_configs(R("config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    os.makedirs(PERC_DIR, exist_ok=True)
    for i, c in enumerate(todo):
        video = R(c["video_path"])
        if not os.path.exists(video):
            print("  %-40s SOURCE_VIDEO_UNAVAILABLE" % c["event_id"], flush=True)
            continue
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
        cap.release()
        lo, hi = span_of(c)
        pipe.cfg["video"]["start_sec"] = lo / fps
        pipe.cfg["video"]["seconds"] = (hi - lo + 1) / fps
        recs = []
        t0 = time.perf_counter()
        pipe.run(video, on_record=recs.append)
        secs = round(time.perf_counter() - t0, 1)
        from player_tracking.schemas import to_jsonable
        with gzip.open(perc_path(c), "wt", encoding="utf-8") as fh:
            json.dump({"event_id": c["event_id"], "video": c["video_path"], "span": [lo, hi],
                       "fps": fps, "seconds": secs, "records": to_jsonable(recs)}, fh)
        print("  [%d/%d] %-40s %d frames %.0fs" % (i + 1, len(todo), c["event_id"][:40],
                                                  len(recs), secs), flush=True)


# ==================================================================== 3. evidence + QC
def hitter_box(poses, f, side, court, reach=2):
    """The hitter's box at f (or the nearest frame within +-reach), by the project's own rule."""
    from src.stroke.court_frame import associate_hitter
    for d in [0] + [x for k in range(1, reach + 1) for x in (-k, k)]:
        a = associate_hitter(poses.get(f + d) or [], side, court)
        if a["hitter"] is not None:
            return a["hitter"]["bbox"]
    return None


def box_dist(pt, bb):
    x, y = pt
    dx = max(bb[0] - x, 0.0, x - bb[2])
    dy = max(bb[1] - y, 0.0, y - bb[3])
    return math.hypot(dx, dy)


def flight_onset(poses, shuttle, side, court, search):
    """
    The first frame at which the shuttle is seen AT the server and then moving AWAY from it.

    Evidence types 2+3 of the brief (racket/shuttle interaction, trajectory change), measured
    from the pipeline's own shuttle and pose output. Returns (frame, detail) or (None, reason).
    """
    lo, hi = search
    for t in range(lo, hi + 1):
        s = shuttle.get(t)
        if not s:
            continue
        nxt = [shuttle[u] for u in range(t + 1, t + ONSET_NEXT + 1) if u in shuttle]
        if len(nxt) < ONSET_MIN_SEEN:
            continue
        bb = hitter_box(poses, t, side, court)
        if bb is None:
            continue
        H = max(1.0, float(bb[3]) - float(bb[1]))
        p0 = (float(s["x"]), float(s["y"]))
        if box_dist(p0, bb) > ONSET_REACH_H * H:
            continue
        cx, cy = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
        d0 = math.hypot(p0[0] - cx, p0[1] - cy)
        last = nxt[-1]
        d1 = math.hypot(float(last["x"]) - cx, float(last["y"]) - cy)
        if d1 - d0 >= max(ONSET_MOVE_H * H, ONSET_MOVE_MIN_PX):
            return t, {"hitter_box_h": round(H, 1), "start_dist_to_box": round(
                box_dist(p0, bb), 1), "moved_px": round(d1 - d0, 1)}
    return None, "NO_FLIGHT_ONSET_AT_SERVER"


def _in_court(p, court):
    from src.stroke.court_frame import pose_feet_image
    ft = pose_feet_image(p)
    if ft is None:
        return False
    x, y = court.to_court(*ft)
    return -0.1 <= x <= 1.1 and -0.05 <= y <= 1.05


def swing_peak(poses, side, court, search, min_speed=0.04):
    """
    EXPLORATORY ONLY - designed AFTER the pre-registered flight-onset estimator failed its BFMD
    validation, on that same (now development) set. It never decides a contact. Evidence type 4
    of the brief: the server's wrist-speed peak, from the pipeline's own pose, with people whose
    feet fall outside the court ignored.
    """
    from src.stroke.court_frame import associate_hitter, pose_feet_image
    lo, hi = search
    frames = list(range(lo - 2, hi + 3))
    rows = {f: [p for p in (poses.get(f) or []) if _in_court(p, court)] for f in frames}
    seed = None
    for f in sorted(frames, key=lambda f: abs(f - (lo + hi) // 2)):
        a = associate_hitter(rows.get(f) or [], side, court)
        if a["hitter"] is not None:
            seed = (f, a["hitter_court_xy"])
            break
    if seed is None:
        return None, "NO_SERVER"
    trk = {}
    for step in (1, -1):
        last, f = seed[1], seed[0]
        while f in rows:
            best, bd, bxy = None, None, None
            for p in rows[f]:
                cx, cy = court.to_court(*pose_feet_image(p))
                d = math.hypot(cx - last[0], cy - last[1])
                if bd is None or d < bd:
                    best, bd, bxy = p, d, (cx, cy)
            if best is not None and bd <= MAX_PLAYER_JUMP:
                trk[f], last = best, bxy
            f += step
    sp = {}
    for f in range(lo, hi + 1):
        a, b, c = trk.get(f - 1), trk.get(f + 1), trk.get(f)
        if not (a and b and c) or not a.get("keypoints_pixels") or not b.get("keypoints_pixels"):
            continue
        H = max(1.0, c["bbox"][3] - c["bbox"][1])
        best = 0.0
        for w in (9, 10):
            if (a["visibility"][w] or 0) < 0.3 or (b["visibility"][w] or 0) < 0.3:
                continue
            (x0, y0), (x1, y1) = a["keypoints_pixels"][w], b["keypoints_pixels"][w]
            best = max(best, math.hypot(x1 - x0, y1 - y0) / 2.0 / H)
        sp[f] = best
    if not sp:
        return None, "NO_SERVER_POSE"
    f = max(sp, key=sp.get)
    return (f, round(sp[f], 3)) if sp[f] >= min_speed else (None, "NO_SWING")


def decode_window(video, start, n, fps):
    """Read n frames from `start`. Missing/corrupt frames, timestamp steps, histogram cuts."""
    import cv2
    import numpy as np
    cap = cv2.VideoCapture(video)
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    frames_ok, stamps, hists, dup = 0, [], [], 0
    corrupt, prev = [], None
    for i in range(n):
        ok, fr = cap.read()
        if not ok or fr is None or fr.size == 0:
            corrupt.append(start + i)
            stamps.append(None)
            hists.append(None)
            continue
        frames_ok += 1
        stamps.append(cap.get(cv2.CAP_PROP_POS_MSEC))
        g = cv2.cvtColor(cv2.resize(fr, (160, 90)), cv2.COLOR_BGR2GRAY)
        h = cv2.calcHist([g], [0], None, [64], [0, 256])
        cv2.normalize(h, h)
        hists.append(h)
        # an exact repeat of the previous decoded picture (full resolution), recorded only
        if prev is not None and prev.shape == fr.shape and not np.any(fr != prev):
            dup += 1
        prev = fr
    cap.release()
    # Is the seek frame-exact? Decode `start` directly and again by reading forward from a few
    # frames earlier; the two must be the same picture, or the checks above looked at the
    # wrong frames.
    seek_exact = None
    if start >= 8:
        a = cv2.VideoCapture(video)
        a.set(cv2.CAP_PROP_POS_FRAMES, start)
        ok1, direct = a.read()
        a.set(cv2.CAP_PROP_POS_FRAMES, start - 8)
        seq = None
        for _ in range(9):
            ok2, seq = a.read()
        a.release()
        if ok1 and ok2 and direct is not None and seq is not None:
            seek_exact = bool(np.abs(direct.astype(np.int16) - seq.astype(np.int16)).mean() < 1.0)
    period = 1000.0 / fps
    steps = [b - a for a, b in zip(stamps, stamps[1:]) if a is not None and b is not None]
    bad_steps = [round(s, 2) for s in steps if abs(s - period) > TS_TOL * period]
    cuts = []
    for i in range(1, len(hists)):
        if hists[i] is not None and hists[i - 1] is not None:
            corr = float(cv2.compareHist(hists[i - 1], hists[i], cv2.HISTCMP_CORREL))
            if corr < HIST_CUT_CORR:
                cuts.append({"between": [start + i - 1, start + i], "corr": round(corr, 3)})
    return {"frames_decoded": frames_ok, "corrupt_frames": corrupt,
            "timestamp_steps_ms": [round(min(steps), 2), round(max(steps), 2)] if steps else None,
            "timestamp_discontinuities": bad_steps, "histogram_cuts": cuts,
            "duplicate_consecutive_frames": dup, "seek_frame_exact": seek_exact}


def source_validation(c):
    import cv2
    path = R(c["video_path"]) if c.get("video_path") else None
    if not path or not os.path.exists(path):
        return {"exists": False}
    cap = cv2.VideoCapture(path)
    ok, _ = cap.read()
    fps, n = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
    out = {"exists": True, "decodes": bool(ok), "fps": round(fps, 3) if fps else None,
           "frame_count": n, "duration_s": round(n / fps, 2) if fps and n else None,
           "resolution": [int(cap.get(3)), int(cap.get(4))], "sha256": sha256_of(path)}
    cap.release()
    return out


KINEMATIC = ("vx", "vy", "speed", "ax", "ay", "accel", "dir_sin", "dir_cos")


def mask_violations(X, names):
    """
    Absent evidence must not be invented. Checked against the builder's ACTUAL contract:

      - position / geometry / pose columns of an absent group must be exactly 0.0;
      - kinematic columns (v, a, direction) may be non-zero at an absent frame ONLY when a real
        neighbouring observation produces them - `feature_builder._diff` takes a central
        difference across a missing frame when both neighbours exist, and acceleration differences
        the neighbouring velocity. A kinematic value with no present frame in reach is a violation.

    The first QC run checked every column as if it were a position and rejected 9 candidates for
    values the builder derives from real neighbours; the cached BFMD training windows carry the
    same pattern (37 shuttle, 18 player windows). Recorded in the report.
    """
    import numpy as np
    bad = {}
    for grp in ("player", "shuttle", "opponent"):
        fi = names.index(grp + ".present")
        present = X[:, fi] > 0.5
        cols = [i for i, n in enumerate(names) if n.startswith(grp + ".") and n != grp + ".present"]
        if grp == "player":
            cols += [i for i, n in enumerate(names) if n.startswith("pose.")]
        T = X.shape[0]
        count = 0
        for t in np.where(~present)[0]:
            for i in cols:
                if X[t, i] == 0:
                    continue
                field = names[i].split(".")[-1]
                if names[i].startswith(grp + ".") and field in KINEMATIC:
                    lo, hi = max(0, t - 2), min(T - 1, t + 1)
                    if field in ("vx", "vy", "speed", "dir_sin", "dir_cos"):
                        ok = t - 1 >= 0 and t + 1 < T and present[t - 1] and present[t + 1]
                    else:
                        ok = bool(present[lo:hi + 1].any())
                    if ok:
                        continue
                count += 1
        if count:
            bad[grp] = count
    return bad


def player_track(X, names, net_y):
    """Hitter continuity read back from the feature tensor: same half, no teleporting."""
    import numpy as np
    pi, xi, yi = (names.index("player.present"), names.index("player.court_x"),
                  names.index("player.court_y"))
    present = X[:, pi] > 0.5
    ys = X[:, yi]
    xs = X[:, xi]
    idx = np.where(present)[0]
    side = None if not present[PRE] else ("top" if ys[PRE] < net_y else "bottom")
    flips = int(sum(1 for i in idx if (ys[i] < net_y) != (ys[PRE] < net_y))) if side else None
    jumps = [float(math.hypot(xs[b] - xs[a], ys[b] - ys[a])) for a, b in zip(idx, idx[1:])
             if b == a + 1]
    return {"present_frames": int(present.sum()), "present_at_contact": bool(present[PRE]),
            "pre_contact_frames": int(present[:PRE].sum()),
            "post_contact_frames": int(present[PRE + 1:].sum()),
            "side_flips": flips, "max_step": round(max(jumps), 4) if jumps else None}


def qc_one(c, est_valid, FB, names, human=None):
    """
    One candidate through every check. `human` (Phase 5C) is a reviewer-confirmed contact record
    {"contact_frame": int, ...}: when given, THAT frame is the contact - the estimator is still
    run, but only as an AUTOMATIC_SUGGESTION that is recorded and never decides anything.
    """
    import numpy as np
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    rec = {k: c.get(k) for k in ("event_id", "dataset", "target", "video_id", "source_label",
                                 "proposed_class", "label_basis", "side_source",
                                 "source_player")}
    rec["provenance"] = dict(c.get("provenance") or {}, video_path=c.get("video_path"))
    rec["contact_annotation"] = c.get("contact_annotation")
    rec["interval"] = c.get("interval")
    src = source_validation(c)
    rec["source_video"] = src
    rec["video_sha256"] = src.get("sha256")
    rec["provenance"]["video_sha256"] = src.get("sha256")

    def reject(cat, detail, **kw):
        rec.update(kw)
        rec.update(qc_status="REJECTED", rejection_reason=cat, rejection_detail=detail)
        return rec

    if not src.get("exists") or not src.get("decodes"):
        return reject("SOURCE_VIDEO_UNAVAILABLE", "file missing or does not decode")
    if c.get("contact_annotation") is not None \
            and "alignment" in (c.get("provenance") or {}) \
            and c["provenance"]["alignment"] != "FRAME_ALIGNMENT_PASS":
        return reject("CONTACT_UNCERTAIN", "the contact annotation's video alignment is %s, "
                      "not FRAME_ALIGNMENT_PASS" % c["provenance"]["alignment"])
    if str(c.get("label_consistency", "")).startswith("CONFLICT"):
        return reject("CONTACT_UNCERTAIN", "LABEL_CONFLICT between sources: %s"
                      % c["label_consistency"])
    fps = src["fps"] or 30.0

    # ---- a clip that starts at the contact has no pre-contact frames: structural, no padding
    if c.get("clip_starts_at_contact"):
        return reject("INSUFFICIENT_PRECONTACT",
                      "INSUFFICIENT_PRECONTACT_EVIDENCE: hit-to-hit clip; the serve contact "
                      "is at or within a few frames of the clip start, so frames contact-15.. "
                      "contact-1 do not exist in the release, and no other clip of the session "
                      "covers them (recovery attempt: 0 of 881)",
                      contact_frame=None, contact_frame_source="none (no annotation)",
                      contact_frame_status="NOT_DETERMINED")

    pp = perc_path(c)
    if not os.path.exists(pp):
        return reject("FEATURE_GENERATION_FAILURE", "no perception run for this candidate")
    with gzip.open(pp, "rt", encoding="utf-8") as fh:
        perc = json.load(fh)
    records = perc["records"]
    by_f = {r["frame_index"]: r for r in records if isinstance(r.get("frame_index"), int)}
    poses, shuttle, valid = perception_to_evidence(records)
    shot = {f: (r.get("shot") or {}).get("shot_id") for f, r in by_f.items()}

    # ---- court for side resolution + contact search: the valid court nearest the search centre
    s0, s1 = c["search"]
    centre = (human or {}).get("contact_frame") or c.get("contact_annotation") \
        or (s0 + s1) // 2
    near = sorted(records, key=lambda r: abs(int(r.get("frame_index", 1 << 30)) - centre))
    court0 = court_frame_for(c["event_id"], near)
    side = c.get("side")
    if side is None and c.get("player_location") and court0 is not None:
        x, y = c["player_location"]
        side = court0.side_of(court0.to_court(float(x), float(y))[1])
        rec["side_resolved_from_player_location"] = side
    rec["side"] = side
    if court0 is None:
        return reject("MISSING_COURT", "no valid court anywhere in the perception span")
    if side not in ("top", "bottom"):
        return reject("MISSING_PLAYER", "serving side could not be established")

    # ---- CONTACT
    est, detail = flight_onset(poses, shuttle, side, court0, (s0, s1))
    rec["contact_estimate"] = est
    rec["contact_estimate_detail"] = detail
    ann = c.get("contact_annotation")
    if human is not None:
        hf = int(human["contact_frame"])
        rec["automatic_suggestion"] = {"frame": est, "label": "AUTOMATIC_SUGGESTION",
                                       "used": False}
        iv = c.get("interval")
        if iv and not (iv[0] <= hf <= iv[1]):
            return reject("CONTACT_UNCERTAIN", "CONTACT_OUTSIDE_SOURCE_INTERVAL: human frame %d "
                          "is outside the source interval %s" % (hf, iv), contact_frame=hf,
                          contact_frame_source="HUMAN", contact_frame_status="REJECTED_BY_QC")
        contact, source, status = hf, "HUMAN", "VALIDATED_BY_HUMAN"
        rec["contact_evidence"] = "reviewer %s marked frame %d" % (human.get("annotator_id"), hf)
    elif ann is not None:
        if est is not None and abs(est - ann) <= CONTACT_TOL:
            contact, source, status = ann, "source_annotation", "VALIDATED_BY_EVIDENCE"
            rec["contact_evidence"] = ("annotation %d; shuttle flight onset at the server %d "
                                       "(delta %+d, tolerance %d)" % (ann, est, est - ann,
                                                                     CONTACT_TOL))
        else:
            rec["contact_evidence"] = ("annotation %d; flight onset %s" % (ann, est))
            return reject("CONTACT_UNCERTAIN",
                          "annotation %d not corroborated (flight onset %s, tolerance %d); "
                          "the annotated frame is NOT moved" % (ann, est, CONTACT_TOL),
                          contact_frame=ann, contact_frame_source="source_annotation",
                          contact_frame_status="UNCORROBORATED")
    else:
        if not est_valid:
            return reject("CONTACT_UNCERTAIN", "no contact annotation, and the flight-onset "
                          "estimator failed its BFMD validation", contact_frame=est,
                          contact_frame_source="flight_onset_estimator",
                          contact_frame_status="ESTIMATOR_NOT_VALIDATED")
        if est is None:
            return reject("CONTACT_UNCERTAIN", "no flight onset at the server inside the "
                          "source interval %s" % ([s0, s1],), contact_frame=None,
                          contact_frame_source="none", contact_frame_status="NOT_DETERMINED")
        contact, source, status = (est, "flight_onset_estimator_within_source_interval",
                                   "VALIDATED_BY_MEASURED_ESTIMATOR")
        rec["contact_evidence"] = ("source interval %s; flight onset at the server %d (%+d from "
                                   "interval start); estimator validated on BFMD annotated "
                                   "serves" % (c["interval"], est, est - c["interval"][0]))
    rec.update(contact_frame=contact, contact_frame_source=source, contact_frame_status=status)

    # ---- WINDOW
    ws, we = contact - PRE, contact + POST
    rec.update(window_start=ws, window_end=we, window_frames=we - ws + 1)
    if we - ws + 1 != WINDOW:
        return reject("INVALID_WINDOW", "window is %d frames" % (we - ws + 1))
    if ws < 0:
        return reject("INSUFFICIENT_PRECONTACT", "window starts before frame 0")
    if we >= src["frame_count"]:
        return reject("INSUFFICIENT_POSTCONTACT", "window ends after the last frame")
    missing = [f for f in range(ws, we + 1) if f not in by_f]
    if missing:
        return reject("INVALID_WINDOW", "MISSING_FRAME: no perception record for %s" % missing)

    # ---- DISCONTINUITY + CAMERA CUT (two independent detectors; either rejects)
    dec = decode_window(R(c["video_path"]), ws, WINDOW, fps)
    rec["decode_check"] = dec
    shots_in = sorted({shot[f] for f in range(ws, we + 1)}, key=str)
    pipe_cut = len(shots_in) > 1
    hist_cut = bool(dec["histogram_cuts"])
    rec["camera_cut"] = bool(pipe_cut or hist_cut)
    rec["camera_cut_detail"] = {"pipeline_shot_ids": shots_in,
                                "histogram_cuts": dec["histogram_cuts"]}
    if dec["corrupt_frames"]:
        return reject("INVALID_WINDOW", "CORRUPTED_FRAME %s" % dec["corrupt_frames"])
    if dec["seek_frame_exact"] is False:
        return reject("INVALID_WINDOW", "SEEK_NOT_FRAME_EXACT: the decoded window may not be "
                      "the frames the pipeline saw")
    if dec["timestamp_discontinuities"]:
        return reject("INVALID_WINDOW", "TIMESTAMP_DISCONTINUITY steps %s"
                      % dec["timestamp_discontinuities"])
    if rec["camera_cut"]:
        return reject("CAMERA_CUT", "CAMERA_CUT_REJECTED: %s" % rec["camera_cut_detail"])

    # ---- CONTACT-LOCAL COURT: same shot, inside the window, nearest the contact
    same = [by_f[f] for f in range(ws, we + 1)]
    same.sort(key=lambda r: abs(r["frame_index"] - contact))
    court = court_frame_for(c["event_id"], same)
    csf = next((r["frame_index"] for r in same if (r.get("court") or {}).get("valid")
                and isinstance((r.get("court") or {}).get("homography_image_to_court"), list)),
               None)
    rec["court_source_frame"] = csf
    rec["court_frame_distance"] = None if csf is None else abs(csf - contact)
    if court is None:
        return reject("MISSING_COURT", "COURT_EVIDENCE_MISSING: no valid court inside the "
                      "window's shot")
    q = court.quad
    rec["court_orientation"] = ("FAR_END_AT_TOP" if (q[0][1] + q[1][1]) < (q[2][1] + q[3][1])
                                else "FLIPPED")
    if rec["court_orientation"] != "FAR_END_AT_TOP":
        return reject("MISSING_COURT", "COURT_ORIENTATION_FLIPPED: the homography puts the near "
                      "baseline at court y=0, which mirrors every court-space feature")

    # ---- FEATURES (unchanged builder)
    wb = FB.WindowBuilder(court, fps=fps, mode=FB.MODE_OFFLINE)
    out = wb.build(contact, side, poses, shuttle, valid)
    if out.get("features") is None:
        reason = out.get("reject_reason") or "BUILD_FAILED"
        cat = "MISSING_PLAYER" if reason.startswith("HITTER_NOT_ASSOCIATED") else \
            "FEATURE_GENERATION_FAILURE"
        return reject(cat, reason)
    X = np.asarray(out["features"], dtype=np.float32)
    frames = wb.frames_for(contact)
    rec["feature_shape"] = list(X.shape)
    rec["contact_index"] = frames.index(contact)
    rec["temporal_order_ok"] = frames == list(range(ws, we + 1))
    rec["nan_count"] = int(np.isnan(X).sum())
    rec["inf_count"] = int(np.isinf(X).sum())
    rec["mask_violations"] = mask_violations(X, names)
    trk = player_track(X, names, court.net_y)
    rec["player_track"] = trk
    rec["player_id"] = ((out.get("association") or {}) if isinstance(out.get("association"),
                                                                       dict) else {}) \
        .get("local_track_id")
    si = names.index("shuttle.present")
    post_sh = int((X[PRE + 1:, si] > .5).sum())
    rec["shuttle_track"] = {"frames": int((X[:, si] > .5).sum()), "post_contact": post_sh,
                            "pre_contact": int((X[:PRE, si] > .5).sum())}
    rec["player_present"] = trk["present_at_contact"] and trk["present_frames"] >= MIN_PLAYER_FRAMES
    rec["shuttle_present"] = post_sh >= MIN_POST_SHUTTLE
    rec["player_track_quality"] = ("CONSISTENT" if trk["side_flips"] == 0 and (
        trk["max_step"] is None or trk["max_step"] <= MAX_PLAYER_JUMP) else "INCONSISTENT")
    rec["_X"] = X

    if rec["feature_shape"] != [WINDOW, len(names)] or rec["contact_index"] != PRE \
            or not rec["temporal_order_ok"]:
        return reject("FEATURE_GENERATION_FAILURE", "shape/contact index/order check failed")
    if rec["nan_count"] or rec["inf_count"] or rec["mask_violations"]:
        return reject("FEATURE_GENERATION_FAILURE", "NaN/inf or masked-but-nonzero values %s"
                      % rec["mask_violations"])
    if not rec["player_present"]:
        return reject("MISSING_PLAYER", "hitter present %d/31 frames, at contact %s (need "
                      ">= %d and at contact)" % (trk["present_frames"], trk["present_at_contact"],
                                                 MIN_PLAYER_FRAMES))
    if rec["player_track_quality"] != "CONSISTENT":
        return reject("MISSING_PLAYER", "PLAYER_TRACK_INCONSISTENT: side flips %s, max step %s "
                      "(limit %.2f)" % (trk["side_flips"], trk["max_step"], MAX_PLAYER_JUMP))
    if not rec["shuttle_present"]:
        return reject("MISSING_SHUTTLE", "shuttle seen in %d of 15 post-contact frames (need "
                      ">= %d)" % (post_sh, MIN_POST_SHUTTLE))

    rec["feature_complete"] = True
    rec["rejection_reason"] = None
    # ---- LABEL: only where the source supports it; generic serves wait for a person
    if c["target"] == "low_serve_review":
        rec["stroke_class"] = None
        rec["qc_status"] = "BFMD_SERVE_REVIEW_REQUIRED"
    elif c["target"] == "flick_control":
        rec["stroke_class"] = "flick_serve"
        rec["qc_status"] = "CONTROL_PASS"
    elif c["target"] == "generic_serve_control":
        # Phase 5E: a BFMD generic serve rebuilt only as a dataset-source control. No subtype
        # is ever assigned to it.
        rec["stroke_class"] = None
        rec["qc_status"] = "CONTROL_PASS"
    elif c["proposed_class"] in ("smash", "drop", "clear", "drive", "lift", "net_shot",
                                 "high_serve", "flick_serve", "low_serve"):
        # the source label already maps to one of the frozen nine (5B's serves; 5E's BFMD
        # rebuild of the six non-serve classes and Flick Serve)
        rec["stroke_class"] = c["proposed_class"]
        rec["qc_status"] = "PASS"
    else:
        rec["stroke_class"] = None
        rec["qc_status"] = "LABEL_REVIEW_REQUIRED"
    return rec


def estimator_validation(cands):
    """The flight-onset estimator against BFMD's human-annotated serve contacts."""
    from src.stroke.stroke_inference import perception_to_evidence
    from streamlit_app.services.contact_stroke_service import court_frame_for
    rows = []
    for c in cands:
        if c["dataset"] != "BFMD" or not os.path.exists(perc_path(c)):
            continue
        with gzip.open(perc_path(c), "rt", encoding="utf-8") as fh:
            recs = json.load(fh)["records"]
        poses, shuttle, _ = perception_to_evidence(recs)
        ann = c["contact_annotation"]
        near = sorted(recs, key=lambda r: abs(int(r.get("frame_index", 1 << 30)) - ann))
        court = court_frame_for(c["event_id"], near)
        est = None if court is None else flight_onset(poses, shuttle, c["side"], court,
                                                      tuple(c["search"]))[0]
        v2 = None if court is None else swing_peak(poses, c["side"], court,
                                                   tuple(c["search"]))[0]
        rows.append({"event_id": c["event_id"], "label": c["source_label"], "annotation": ann,
                     "estimate": est, "delta": None if est is None else est - ann,
                     "exploratory_swing_peak": v2,
                     "exploratory_swing_delta": None if v2 is None else v2 - ann})
    got = [r for r in rows if r["delta"] is not None]
    agree = [r for r in got if abs(r["delta"]) <= CONTACT_TOL]
    cover = len(got) / len(rows) if rows else 0.0
    rate = len(agree) / len(got) if got else 0.0
    deltas = sorted(r["delta"] for r in got)
    return {"events": len(rows), "estimates": len(got), "coverage": round(cover, 3),
            "within_tolerance": len(agree), "agreement": round(rate, 3),
            "tolerance_frames": CONTACT_TOL, "required_agreement": EST_MIN_AGREE,
            "required_coverage": EST_MIN_COVER,
            "delta_distribution": {"min": deltas[0], "median": deltas[len(deltas) // 2],
                                   "max": deltas[-1]} if deltas else None,
            "by_label": {lab: {"events": sum(1 for r in rows if r["label"] == lab),
                               "estimates": sum(1 for r in got if r["label"] == lab),
                               "within": sum(1 for r in agree if r["label"] == lab)}
                         for lab in sorted({r["label"] for r in rows})},
            "valid": cover >= EST_MIN_COVER and rate >= EST_MIN_AGREE,
            "exploratory_not_used": exploratory(rows),
            "rows": rows}


def exploratory(rows):
    """Post-hoc alternatives, scored on the SAME (development) set. Reported, never used."""
    def score(pairs):
        got = [(e, a) for e, a in pairs if e is not None]
        return {"coverage": "%d/%d" % (len(got), len(pairs)),
                "within_tolerance": "%d/%d" % (sum(1 for e, a in got
                                                   if abs(e - a) <= CONTACT_TOL), len(got))}
    return {
        "note": ("designed after the pre-registered estimator failed, on the same 30 events; a "
                 "pass here would still need a held-out set. None passes, so none is used."),
        "swing_peak": score([(r["exploratory_swing_peak"], r["annotation"]) for r in rows]),
        "either_onset_first": score([(r["estimate"] if r["estimate"] is not None
                                      else r["exploratory_swing_peak"], r["annotation"])
                                     for r in rows]),
        "both_agree": score([(round((r["estimate"] + r["exploratory_swing_peak"]) / 2)
                              if r["estimate"] is not None
                              and r["exploratory_swing_peak"] is not None
                              and abs(r["estimate"] - r["exploratory_swing_peak"]) <= CONTACT_TOL
                              else None, r["annotation"]) for r in rows]),
    }


def qc():
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    doc = load(CAND)
    cands = doc["candidates"]
    val = estimator_validation(cands)
    print("estimator validation:", {k: val[k] for k in ("events", "estimates", "coverage",
                                                         "agreement", "valid")}, flush=True)
    recs = [qc_one(c, val["valid"], FB, names) for c in cands]
    tensors = {r["event_id"]: r.pop("_X") for r in recs if "_X" in r}
    keep = {k: v for k, v in tensors.items()
            if next(r for r in recs if r["event_id"] == k)["qc_status"]
            in ("PASS", "CONTROL_PASS", "BFMD_SERVE_REVIEW_REQUIRED")}
    os.makedirs(os.path.dirname(OUT_NPZ), exist_ok=True)
    keys = sorted(keep)
    np.savez_compressed(OUT_NPZ, keys=np.array(keys),
                        X=np.stack([keep[k] for k in keys]) if keys
                        else np.zeros((0, WINDOW, len(names)), np.float32))
    out = {"generated_by": "scripts/phase5b_serve_seed.py qc",
           "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
           "training_performed": False, "splits_written": False, "padding_used": False,
           "src_modified": False,
           "thresholds": {k: v for k, v in globals().items()
                          if k.isupper() and isinstance(v, (int, float, tuple))},
           "pools": doc.get("pools"),
           "estimator_validation": val, "records": recs, "features_npz": rel(OUT_NPZ),
           "features_saved": len(keys)}
    out["flick_control_reference"] = flick_control_reference(names)
    out["comparison"] = comparison(recs, keep, names)
    out["status"] = status(out)
    dump(OUT_JSON, out)
    write_csv(recs)
    import phase5b_report as REP
    REP.write(out)
    print("PHASE_5B_STATUS")
    for k, v in out["status"].items():
        print("%s: %s" % (k, v))


def flick_control_reference(names):
    """The 58 cached BFMD flick windows: the presence levels the existing class carries."""
    import numpy as np
    cache = R("outputs", "stroke_windows", "BFMD_offline.npz")
    man = load(R("outputs", "stroke_windows", "BFMD_offline_manifest.json"), {})
    z = np.load(cache)
    idx = {c["class_index"]: c["source_label"] for c in (man.get("taxonomy") or {})
           .get("classes", [])}
    classes = [idx[i] for i in sorted(idx)]
    X, y = [], []
    for part in ("train", "val", "test", "unseen_video_test"):
        if "X_" + part in z:
            X.append(z["X_" + part])
            y.append(z["y_" + part])
    X, y = np.concatenate(X), np.concatenate(y)
    if "flick_serve" not in classes:
        return {"status": "flick_serve not in cache classes %s" % classes}
    F = X[y == classes.index("flick_serve")]
    pi, si = names.index("player.present"), names.index("shuttle.present")
    pres = (F[:, :, pi] > .5).sum(1)
    post = (F[:, PRE + 1:, si] > .5).sum(1)
    return {"windows": int(F.shape[0]),
            "player_present_frames": {"min": int(pres.min()), "median": float(np.median(pres)),
                                      "max": int(pres.max())},
            "post_contact_shuttle_frames": {"min": int(post.min()),
                                            "median": float(np.median(post))},
            "would_pass_player_rule": int(((F[:, PRE, pi] > .5) & (pres >= MIN_PLAYER_FRAMES))
                                          .sum()),
            "would_pass_shuttle_rule": int((post >= MIN_POST_SHUTTLE).sum()),
            "feature_source": "BFMD annotation-derived pose/shuttle (not perception)"}


def comparison(recs, keep, names):
    """Accepted serve tensors vs the perception-built flick controls: presence and motion."""
    import numpy as np
    by = collections.defaultdict(list)
    for r in recs:
        if r["event_id"] in keep:
            by[r.get("stroke_class") or r["qc_status"]].append(keep[r["event_id"]])
    pi, si, sy = (names.index("player.present"), names.index("shuttle.present"),
                  names.index("shuttle.court_y"))
    out = {}
    for k, xs in by.items():
        A = np.stack(xs)
        out[k] = {"n": len(xs),
                  "player_present_mean": round(float((A[:, :, pi] > .5).sum(1).mean()), 2),
                  "shuttle_post_mean": round(float((A[:, PRE + 1:, si] > .5).sum(1).mean()), 2),
                  "shuttle_pre_mean": round(float((A[:, :PRE, si] > .5).sum(1).mean()), 2)}
    return out


QC_COLUMNS = ["dataset", "video_id", "video_sha256", "event_id", "source_label", "stroke_class",
              "contact_frame", "window_start", "window_end", "window_frames", "camera_cut",
              "court_source_frame", "player_present", "shuttle_present", "feature_shape",
              "feature_complete", "qc_status", "rejection_reason", "provenance"]


def write_csv(recs):
    with io.open(OUT_CSV, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=QC_COLUMNS)
        w.writeheader()
        for r in recs:
            row = {k: r.get(k) for k in QC_COLUMNS}
            row["provenance"] = json.dumps(r.get("provenance"), ensure_ascii=False)
            row["feature_shape"] = json.dumps(r.get("feature_shape"))
            if row["feature_complete"] is None:
                row["feature_complete"] = False
            w.writerow(row)


def status(out):
    recs = out["records"]
    hi = [r for r in recs if r["target"] == "high_serve"]
    lo = [r for r in recs if r["target"] in ("low_serve", "low_serve_review")]
    rej = collections.Counter(r["rejection_reason"] for r in recs if r["qc_status"] == "REJECTED")
    hv = sum(1 for r in hi if r["qc_status"] == "PASS")
    lv = sum(1 for r in lo if r["qc_status"] == "PASS")
    ctrl = [r for r in recs if r["target"] == "flick_control"]
    accepted = [r for r in recs if r["qc_status"] in ("PASS", "CONTROL_PASS",
                                                      "BFMD_SERVE_REVIEW_REQUIRED")]
    checks = {
        "high_serve_samples_exist": hv > 0,
        "low_serve_samples_exist": lv > 0,
        "contact_frames_validated": all(r.get("contact_frame_status", "").startswith("VALIDATED")
                                        for r in accepted),
        "windows_exact_31": all(r.get("window_frames") == WINDOW for r in accepted),
        "camera_cuts_rejected": all(not r.get("camera_cut") for r in accepted),
        "court_contact_local": all(r.get("court_frame_distance") is not None
                                   and r["court_frame_distance"] <= PRE for r in accepted),
        "player_evidence_exists": all(r.get("player_present") for r in accepted),
        "shuttle_evidence_exists": all(r.get("shuttle_present") for r in accepted),
        "features_31x104": all(r.get("feature_shape") == [WINDOW, 104] for r in accepted),
        "no_padding": not out["padding_used"],
        "provenance_preserved": all(r.get("video_sha256") and r.get("provenance")
                                    for r in recs if r["qc_status"] != "REJECTED"
                                    or r["rejection_reason"] != "SOURCE_VIDEO_UNAVAILABLE"),
        "labels_supported": all(r.get("stroke_class") in (None, "high_serve", "low_serve",
                                                          "flick_serve") for r in recs)
        and all(r.get("stroke_class") is None for r in recs
                if r["target"] == "low_serve_review"),
    }
    ok = all(checks.values())
    return {
        "HIGH_SERVE_CANDIDATES": len(hi),
        "HIGH_SERVE_CANDIDATES_BREAKDOWN": "%d frozen seed + %d cross-annotated extension" % (
            sum(1 for r in hi if r["dataset"] != "FineBadminton-20K x ShuttleSet"),
            sum(1 for r in hi if r["dataset"] == "FineBadminton-20K x ShuttleSet")),
        "HIGH_SERVE_VALID": hv,
        "LOW_SERVE_CANDIDATES": len(lo), "LOW_SERVE_VALID": lv,
        "BFMD_SERVE_REVIEW_REQUIRED": sum(1 for r in lo
                                          if r["qc_status"] == "BFMD_SERVE_REVIEW_REQUIRED"),
        "FLICK_SERVE_CONTROL": "%d perception-built (%d passed QC) + %s cached BFMD windows"
                               % (len(ctrl), sum(1 for r in ctrl
                                                 if r["qc_status"] == "CONTROL_PASS"),
                                  out["flick_control_reference"].get("windows")),
        "CAMERA_CUT_REJECTED": rej.get("CAMERA_CUT", 0),
        "INSUFFICIENT_PRECONTACT": rej.get("INSUFFICIENT_PRECONTACT", 0),
        "INSUFFICIENT_POSTCONTACT": rej.get("INSUFFICIENT_POSTCONTACT", 0),
        "MISSING_SHUTTLE": rej.get("MISSING_SHUTTLE", 0),
        "MISSING_PLAYER": rej.get("MISSING_PLAYER", 0),
        "MISSING_COURT": rej.get("MISSING_COURT", 0),
        "CONTACT_UNCERTAIN": rej.get("CONTACT_UNCERTAIN", 0),
        "FEATURE_FAILURE": rej.get("FEATURE_GENERATION_FAILURE", 0),
        "INVALID_WINDOW": rej.get("INVALID_WINDOW", 0),
        "SOURCE_VIDEO_UNAVAILABLE": rej.get("SOURCE_VIDEO_UNAVAILABLE", 0),
        "FEATURE_SHAPE": "[31,104]",
        "SUCCESS_CRITERIA": checks,
        "TRAINING": "NOT_PERFORMED",
        "FINAL_STATUS": "SEED_VALIDATION_PASS" if ok else "SEED_VALIDATION_BLOCKED",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["select", "perceive", "qc"])
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    {"select": select, "perceive": lambda: perceive(a.limit), "qc": qc}[a.stage]()


if __name__ == "__main__":
    main()
