"""
PHASE 5C - serve corpus scale-up (Low Serve) + human contact annotation (High Serve).

    .venv313/Scripts/python.exe scripts/phase5c_serve_scale.py select
    .venv313/Scripts/python.exe scripts/phase5c_serve_scale.py download-fb       # High Serve video
    .venv313/Scripts/python.exe scripts/phase5c_serve_scale.py perceive low  --worker 0 --workers 2
    .venv313/Scripts/python.exe scripts/phase5c_serve_scale.py perceive high --worker 0 --workers 2
    .venv313/Scripts/python.exe scripts/phase5c_serve_scale.py qc

THE PHASE 5B CONTRACT IS REUSED, NOT RE-IMPLEMENTED
    Every candidate goes through scripts/phase5b_serve_seed.qc_one - the same window, cut, court,
    player, shuttle, feature and mask checks with the same frozen thresholds. This file adds
    only what 5C asks for on top: the full 1,120-event Low Serve batch, finer rejection names
    (UPSIDE_DOWN_COURT, PLAYER_SELECTION_UNCERTAIN, COURT_GEOMETRY_INVALID), a human-contact path
    for High Serve, and de-duplication of events and videos. No check is relaxed.

HIGH SERVE CONTACT IS HUMAN OR NOTHING
    A High Serve window is built only from a contact frame a registered reviewer marked in
    streamlit_app/high_serve_contact_app.py. The flight-onset estimator failed its validation;
    it appears in the queue as AUTOMATIC_SUGGESTION and can never become a contact on its own.

OUTPUT
    reports/phase5c/low_candidates.json, reports/phase5c/high_serve_queue.json
    outputs/phase5c/perception/<event>.json.gz
    outputs/phase5c/low_serve/{accepted,rejected}.jsonl, outputs/phase5c/low_serve_features.npz
    outputs/phase5c/high_serve/{accepted,rejected}.jsonl, outputs/phase5c/high_serve_features.npz
    reports/phase5c_serve_scale.json, reports/SERVE_CORPUS_QC.csv + three markdown reports
"""
from __future__ import annotations

import argparse
import collections
import datetime
import glob
import gzip
import hashlib
import io
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

R = S.R
REP5C = R("reports", "phase5c")
OUT5C = R("outputs", "phase5c")
PERC5C = os.path.join(OUT5C, "perception")
LOW_CANDS = os.path.join(REP5C, "low_candidates.json")
HIGH_QUEUE = os.path.join(REP5C, "high_serve_queue.json")
OUT_JSON = R("reports", "phase5c_serve_scale.json")
OUT_CSV = R("reports", "SERVE_CORPUS_QC.csv")
FB_TREE = os.path.join(S.FB_DIR, "hf_video_tree.json")
FB_URL = "https://huggingface.co/datasets/Moujuruo/Finebadminton-20K/resolve/main/videos/%s.mp4"
HIGH_SPAN_MARGIN = S.SPAN_MARGIN      # same warm-up margin as 5B, around the WHOLE interval

# The annotation store lives with the other human annotations, not in reports/: it is input.
ANNOT_STORE = os.environ.get("HIGH_SERVE_CONTACT_STORE") or R(
    "data", "annotations", "high_serve_contact", "annotations.jsonl")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


# ==================================================================== selection
def select():
    import serve_label_policy as POLICY
    reg = POLICY.load_registry()
    al = S.load(S.ALIGN, {})
    ok = {v["match_id"]: v for v in al.get("videos", []) if v["verdict"] == "FRAME_ALIGNMENT_PASS"}

    # ---- Workstream A: EVERY evidence-rule Low Serve in an alignment-PASS ShuttleSet match
    low = []
    for line in io.open(S.MANIFEST, encoding="utf-8"):
        if '"ShuttleSet"' not in line or "low_serve" not in line:
            continue
        r = json.loads(line)
        if r["dataset"] == "ShuttleSet" and r.get("stroke_class") == "low_serve" \
                and r["match_id"] in ok and r.get("contact_frame") is not None:
            low.append(S.shuttleset_low_candidate(r, ok[r["match_id"]], reg, POLICY))
    low.sort(key=lambda c: (c["match_id"], c["contact_annotation"]))
    for c in low:
        c["contact_annotation_semantics"] = (
            "ShuttleSet frame_num is the annotated HIT frame of the stroke. Neither its README nor "
            "Phase 4 establishes it as the racket-shuttle contact instant (placement verified to "
            "~1 s), so it starts as CONTACT_REQUIRES_VERIFICATION and goes through the Phase 5B "
            "corroboration.")
    S.dump(LOW_CANDS, {"generated_by": "scripts/phase5c_serve_scale.py select",
                       "generated_at": now(), "candidates": low,
                       "matches": len({c["match_id"] for c in low}),
                       "videos": len({c["video_id"] for c in low})})

    # ---- Workstream B: every explicit High Serve (FineBadminton-20K single-label + Fine-Badminton)
    xhigh = {}
    for c in S.load(S.CAND, {}).get("candidates", []):
        if c["event_id"].startswith("xhigh_"):
            m = re.match(r"FineBadminton (\d+) hit start (\d+);", c["provenance"]["source_row"])
            if m:
                xhigh[(m.group(1), int(m.group(2)))] = c
    tree = {x["path"].split("/")[-1][:4]: x for x in S.load(FB_TREE, [])}
    high = []
    for f in sorted(glob.glob(os.path.join(S.FB_DIR, "annotations", "*_updated.json"))):
        vid = os.path.basename(f)[:4]
        with io.open(f, encoding="utf-8") as fh:
            doc = json.load(fh)
        for r in doc:
            for h in r.get("hitting") or []:
                fa = h.get("Foundational Actions Level") or {}
                if fa.get("hit type") != "serve" or (fa.get("subtype") or []) != ["high serve"]:
                    continue
                m = POLICY.map_serve_label("FineBadminton-20K", fa["subtype"], registry=reg)
                x = xhigh.get((vid, h["start_frame"]))
                high.append({
                    "event_id": "fb20k_%s_%d" % (vid, h["start_frame"]),
                    "dataset": "FineBadminton-20K", "target": "high_serve", "video_id": vid,
                    "video_path": S.rel(os.path.join(S.FB_DIR, "videos", "%s.mp4" % vid)),
                    "video_lfs_sha256": ((tree.get(vid) or {}).get("lfs") or {}).get("oid"),
                    "source_label": "high serve", "proposed_class": m["result"],
                    "label_basis": m["basis"], "side": fa.get("hitter"),
                    "side_source": "FineBadminton 'hitter' field",
                    "interval": [h["start_frame"], h["end_frame"]],
                    "source_player": h.get("player"), "fps_annotation": r.get("fps"),
                    "regression_reference": None if x is None else {
                        "xhigh_event_id": x["event_id"], "shuttleset_video": x["video_path"],
                        "shuttleset_contact_frame": x["contact_annotation"],
                        "note": "the same serve, human-annotated by ShuttleSet on a frame-"
                                "identical broadcast. Hidden from the annotator until they save."},
                    "provenance": {"source_file": S.rel(f),
                                   "source_row": "rally %s-%s hit start %d" % (
                                       r["start_frame"], r["end_frame"], h["start_frame"]),
                                   "video_url": FB_URL % vid, "rights_status": "LICENSE_BLOCKED",
                                   "label_origin": "FineBadminton annotation (paper: human "
                                                   "annotators review and refine pipeline "
                                                   "output)"}})
    for f in sorted(glob.glob(os.path.join(S.ZEN_DIR, "annotations", "*_dataframe.csv"))):
        title = os.path.basename(f).rsplit("_dataframe.csv", 1)[0]
        import csv
        with io.open(f, encoding="utf-8") as fh:
            rows = list(csv.DictReader(fh))
        for r in rows:
            if r["label"] != "High Serve":
                continue
            s0, e0 = int(r["start"]), int(r["end"])
            m = POLICY.map_serve_label("Fine-Badminton", r["label"], registry=reg)
            high.append({
                "event_id": "fbzen_%s_%d" % (hashlib.sha1(title.encode()).hexdigest()[:8], s0),
                "dataset": "Fine-Badminton", "target": "high_serve", "video_id": title,
                "video_path": S.rel(os.path.join(S.ZEN_DIR, "videos", title + ".mp4")),
                "video_lfs_sha256": None,
                "source_label": "High Serve", "proposed_class": m["result"],
                "label_basis": m["basis"],
                "side": {"Upper Half": "top", "Lower Half": "bottom"}.get(r["location"]),
                "side_source": "Fine-Badminton 'location' (%s)" % r["location"],
                "interval": [s0, e0], "source_player": None, "fps_annotation": None,
                "regression_reference": None,
                "provenance": {"source_file": S.rel(f), "source_row": "start %d end %d" % (s0, e0),
                               "video_url": "inside https://zenodo.org/records/20292976/files/"
                                            "Fine-Badminton.zip (md5-verified)",
                               "rights_status": "LICENSE_BLOCKED",
                               "label_origin": "Fine-Badminton frame-level annotation"}})
    for c in high:
        c["search"] = list(c["interval"])            # the span perception must cover
        c["contact_annotation"] = None
    S.dump(HIGH_QUEUE, {"generated_by": "scripts/phase5c_serve_scale.py select",
                        "generated_at": now(), "candidates": high,
                        "regression_examples": sum(1 for c in high if c["regression_reference"]),
                        "by_dataset": dict(collections.Counter(c["dataset"] for c in high))})
    print("low candidates:", len(low), "| high queue:", len(high),
          dict(collections.Counter(c["dataset"] for c in high)),
          "| regression examples:", sum(1 for c in high if c["regression_reference"]))


# ==================================================================== FineBadminton video
def download_fb():
    """Fetch every FineBadminton-20K video that holds a queued High Serve; verify its LFS sha."""
    import subprocess
    queue = S.load(HIGH_QUEUE)
    vids = sorted({c["video_id"] for c in queue["candidates"] if c["dataset"] == "FineBadminton-20K"})
    tree = {x["path"].split("/")[-1][:4]: x for x in S.load(FB_TREE, [])}
    log = []
    for v in vids:
        path = os.path.join(S.FB_DIR, "videos", "%s.mp4" % v)
        want = ((tree.get(v) or {}).get("lfs") or {}).get("oid")
        if os.path.exists(path) and S.sha256_of(path) == want:
            log.append({"video": v, "status": "PRESENT_VERIFIED"})
            continue
        subprocess.run(["curl", "-sSL", "-o", path, FB_URL % v], check=False)
        got = S.sha256_of(path) if os.path.exists(path) else None
        S._SHA.pop(path, None)
        got = S.sha256_of(path) if os.path.exists(path) else None
        log.append({"video": v, "status": "DOWNLOADED_VERIFIED" if got == want else
                    "DOWNLOAD_FAILED_OR_HASH_MISMATCH", "sha256": got, "publisher_sha256": want})
        print(v, log[-1]["status"], flush=True)
    S.dump(os.path.join(REP5C, "fb_download_log.json"), {"generated_at": now(), "videos": log})


# ==================================================================== perception
def perc_path(c):
    """5B's cache first (the seed windows are reused, never re-run), then 5C's."""
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", c["event_id"])[:120] + ".json.gz"
    old = os.path.join(S.PERC_DIR, safe)
    if os.path.exists(old):
        with gzip.open(old, "rt", encoding="utf-8") as fh:
            span = json.load(fh).get("span")
        lo, hi = span_of(c)
        if span and span[0] <= lo and span[1] >= hi:
            return old
    return os.path.join(PERC5C, safe)


def span_of(c):
    s0, s1 = c["search"]
    return max(0, s0 - HIGH_SPAN_MARGIN), s1 + HIGH_SPAN_MARGIN


def perceive(kind, worker=0, workers=1):
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from player_tracking.schemas import to_jsonable
    import cv2
    doc = S.load(LOW_CANDS if kind == "low" else HIGH_QUEUE)
    todo = [c for i, c in enumerate(doc["candidates"]) if i % workers == worker
            and not os.path.exists(perc_path(c))]
    print("worker %d/%d: %d windows" % (worker, workers, len(todo)), flush=True)
    if not todo:
        return
    cfg, base, _, _ = load_configs(R("config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    os.makedirs(PERC5C, exist_ok=True)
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
        out = perc_path(c)
        tmp = out + ".part"
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump({"event_id": c["event_id"], "video": c["video_path"], "span": [lo, hi],
                       "fps": fps, "seconds": round(time.perf_counter() - t0, 1),
                       "records": to_jsonable(recs)}, fh)
        os.replace(tmp, out)                     # a killed run never leaves a half-written cache
        print("  [%d/%d] %-40s %d frames %.0fs" % (i + 1, len(todo), c["event_id"][:40],
                                                  len(recs), time.perf_counter() - t0),
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["select", "download-fb", "perceive", "qc"])
    ap.add_argument("kind", nargs="?", choices=["low", "high"])
    ap.add_argument("--worker", type=int, default=0)
    ap.add_argument("--workers", type=int, default=1)
    a = ap.parse_args()
    if a.stage == "select":
        select()
    elif a.stage == "download-fb":
        download_fb()
    elif a.stage == "perceive":
        perceive(a.kind, a.worker, a.workers)
    else:
        import phase5c_qc
        phase5c_qc.qc()


if __name__ == "__main__":
    main()
