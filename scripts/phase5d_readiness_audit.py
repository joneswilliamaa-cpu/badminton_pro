"""
PHASE 5D - High Serve contact completion + final 9-class dataset readiness audit.

    .venv313/Scripts/python.exe scripts/phase5d_readiness_audit.py bfmd-replay   # identity of cached windows
    .venv313/Scripts/python.exe scripts/phase5d_readiness_audit.py bfmd-qc       # uniform QC, CPU
    .venv313/Scripts/python.exe scripts/phase5d_readiness_audit.py high          # human contacts -> 5C QC
    .venv313/Scripts/python.exe scripts/phase5d_readiness_audit.py audit         # the final audit

NOTHING HERE TRAINS, SPLITS, OR RELABELS
    No model, checkpoint, oversampling, augmentation or train/val/test manifest. The audit reads
    the accepted feature artifacts and measures them.

ONE STANDARD FOR ALL NINE CLASSES
    The Low/High Serve windows passed the Phase 5B/5C checks. The BFMD windows behind the other
    classes (and Flick Serve) were only ever required to BUILD. `bfmd-qc` applies the same
    checks to them - both cut detectors, timestamp continuity, contact-local court validity and
    orientation, player presence and continuity, post-contact shuttle, the mask contract,
    duplicates - without modifying a single cached window. The final counts are the windows
    that pass.

DECISION RULES (fixed before the audit is run)
    BLOCK   a class with 0 valid windows
    BLOCK   FEATURE-SOURCE CONFOUND: some classes' windows come (>= 95%) from one evidence
            pipeline and the rest (>= 95%) from another, AND the same events built both ways
            differ by a large effect (|d| >= 0.8) in at least one feature group. A split cannot
            remove that: a model can learn the pipeline instead of the stroke.
    LIMIT   a class with < 30 windows, < 3 independent matches, or < 3 players
    READY_FOR_SPLIT / READY_FOR_SPLIT_WITH_LIMITATIONS / NOT_READY_FOR_SPLIT follow.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import gzip
import hashlib
import io
import json
import math
import os
import re
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

R = S.R
OUT = R("outputs", "phase5d")
REP5D = R("reports", "phase5d")
BFMD_WIN_NPZ = os.path.join(OUT, "bfmd_windows.npz")
BFMD_WIN_JSON = os.path.join(OUT, "bfmd_windows.json")
BFMD_QC = os.path.join(OUT, "bfmd_qc.jsonl")
OUT_JSON = R("reports", "phase5d_final_readiness.json")
CACHE_NPZ = R("outputs", "stroke_windows", "BFMD_offline.npz")
LOW_NPZ = R("outputs", "phase5c", "low_serve_features.npz")
HIGH5C_NPZ = R("outputs", "phase5c", "high_serve_features.npz")
SEED_NPZ = S.OUT_NPZ
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot",
        "high_serve", "flick_serve", "low_serve"]
PARTS = ("train", "val", "test", "unseen_video_test")

CONFOUND_SHARE = 0.95
CONFOUND_EFFECT = 0.8
LIMIT_EVENTS, LIMIT_MATCHES, LIMIT_PLAYERS = 30, 3, 3
TRACKING_CFG = R("configs", "tracking.yaml")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def norm_name(n):
    return " ".join(sorted(str(n).casefold().replace("_", " ").split())) if n else None


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ==================================================================== 1. BFMD identity
def bfmd_replay():
    """
    Recover (video, contact, side, player, label) for EVERY cached BFMD window by running the
    unchanged build_dataset into a scratch cache under a read-only observer, then prove the
    replay reproduces the cached tensors bit-for-bit.
    """
    import numpy as np
    from src.stroke import feature_builder as FB
    from src.stroke import temporal_dataset as TD
    contacts = TD.load_contacts("BFMD")
    lookup = collections.defaultdict(list)
    for v, cs in contacts.items():
        for c in cs:
            if c.get("contact_frame") is not None:
                lookup[(v, int(c["contact_frame"]))].append(c)
    owner = TD.partition_of(TD.load_splits())
    schema = S.load(R("config", "stroke_attribute_schema.json"))["label_normalisation"]["BFMD"]
    state = {"video": None}
    built = []
    real_court, real_build = TD.load_court_frame, FB.WindowBuilder.build

    def court_spy(video_id):
        state["video"] = video_id
        return real_court(video_id)

    def build_spy(self, contact_frame, side, poses, shuttle, court_valid=None):
        out = real_build(self, contact_frame, side, poses, shuttle, court_valid)
        if out["features"] is not None and out["pose_frames"] > 0:
            built.append((state["video"], int(contact_frame), side, out["features"]))
        return out

    TD.load_court_frame, FB.WindowBuilder.build = court_spy, build_spy
    scratch = tempfile.mkdtemp(prefix="_p5d_replay_", dir=R("outputs"))
    try:
        TD.build_dataset("BFMD", mode=FB.MODE_OFFLINE, cache_dir=scratch, verbose=False)
    finally:
        TD.load_court_frame, FB.WindowBuilder.build = real_court, real_build
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)

    cache = np.load(CACHE_NPZ)
    rows, X = [], []
    verify = {}
    for part in PARTS:
        mine = [b for b in built if owner.get(("BFMD", b[0])) == part]
        A = np.stack([b[3] for b in mine]).astype(np.float32) if mine else np.zeros((0, 31, 104))
        verify[part] = {"replayed": len(mine), "cached": int(cache["X_" + part].shape[0]),
                        "bit_identical": bool(A.shape == cache["X_" + part].shape
                                              and np.array_equal(A, cache["X_" + part]))}
        for i, (v, cf, side, x) in enumerate(mine):
            cs = lookup.get((v, cf), [])
            c = cs[0] if cs else {}
            lab = c.get("stroke_label")
            entry = schema.get(lab, {})
            rows.append({"key": "%s|%d" % (v, cf), "partition": part, "cache_index": i,
                         "video_id": v, "contact_frame": cf, "side": side,
                         "player_id": c.get("player_id"), "rally_id": c.get("rally_id"),
                         "timestamp_ms": c.get("timestamp_ms"), "source_label": lab,
                         "stroke_class": entry.get("stroke") if entry.get("status")
                         == "CLASSIFIED" else None,
                         "contacts_at_frame": len(cs)})
            X.append(x)
    if not all(v["bit_identical"] for v in verify.values()):
        raise SystemExit("replay does not reproduce the cache: %s" % verify)
    os.makedirs(OUT, exist_ok=True)
    np.savez_compressed(BFMD_WIN_NPZ, keys=np.array([r["key"] for r in rows]),
                        X=np.stack(X).astype(np.float32))
    S.dump(BFMD_WIN_JSON, {"generated_at": now(), "verification": verify, "windows": rows,
                           "players_by_video": {v: sorted({c.get("player_id") for c in cs
                                                           if c.get("player_id")})
                                                for v, cs in contacts.items()}})
    print("replayed", len(rows), verify)


# ==================================================================== 2. uniform QC for BFMD
def shot_detector_cuts(video, ws, we, cfg):
    """The pipeline's own ShotBoundaryDetector over the window (fed from 10 frames earlier)."""
    import cv2
    from player_tracking.shot_boundary import ShotBoundaryDetector
    det = ShotBoundaryDetector(cfg)
    cap = cv2.VideoCapture(video)
    start = max(0, ws - 10)
    cap.set(cv2.CAP_PROP_POS_FRAMES, start)
    cuts = []
    for f in range(start, we + 1):
        ok, fr = cap.read()
        if not ok:
            break
        is_cut, dist = det.feed(fr, f)
        if is_cut and ws < f <= we:
            cuts.append({"frame": f, "distance": round(float(dist), 3)})
    cap.release()
    return cuts


def bfmd_qc():
    import numpy as np
    import yaml
    from src.stroke import feature_builder as FB
    from src.stroke import temporal_dataset as TD
    import phase5c_qc as Q
    names = list(FB.FEATURE_NAMES)
    with io.open(TRACKING_CFG, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    meta = S.load(BFMD_WIN_JSON)
    z = np.load(BFMD_WIN_NPZ)
    X = z["X"]
    done = set()
    if os.path.exists(BFMD_QC):
        with io.open(BFMD_QC, encoding="utf-8") as fh:
            done = {json.loads(l)["key"] for l in fh if l.strip()}
    courts, validity, vmeta = {}, {}, {}
    seen = collections.defaultdict(list)
    out = io.open(BFMD_QC, "a", encoding="utf-8")
    todo = [(i, r) for i, r in enumerate(meta["windows"]) if r["stroke_class"] in NINE]
    for n, (i, r) in enumerate(todo):
        if r["key"] in done:
            continue
        v = r["video_id"]
        path = os.path.join(S.BFMD_VIDEOS, "%s.mp4" % v)
        if v not in courts:
            courts[v] = TD.load_court_frame(v)
            validity[v] = TD.load_perframe_validity(v)
            vmeta[v] = S.source_validation({"video_path": S.rel(path)})
        rec = dict(r, dataset="BFMD", feature_source="BFMD_ANNOTATION",
                   video_path=S.rel(path), video_sha256=vmeta[v].get("sha256"))
        cf = r["contact_frame"]
        ws, we = cf - S.PRE, cf + S.POST
        rec.update(window_start=ws, window_end=we, window_frames=we - ws + 1,
                   contact_frame_source="source_annotation (BFMD human contact annotation)",
                   contact_frame_status="VALIDATED_BY_SOURCE_ANNOTATION")
        fails = []
        if ws < 0 or we >= (vmeta[v].get("frame_count") or 0):
            fails.append("INVALID_WINDOW")
        dec = S.decode_window(path, ws, S.WINDOW, vmeta[v]["fps"] or 30.0)
        sb = shot_detector_cuts(path, ws, we, cfg)
        rec["decode_check"] = dec
        rec["camera_cut"] = bool(dec["histogram_cuts"] or sb)
        rec["camera_cut_detail"] = {"histogram_cuts": dec["histogram_cuts"],
                                    "shot_detector_cuts": sb}
        if dec["corrupt_frames"] or dec["timestamp_discontinuities"] \
                or dec["seek_frame_exact"] is False:
            fails.append("INVALID_WINDOW")
        if rec["camera_cut"]:
            fails.append("CAMERA_CUT")
        court = courts[v]
        q = court.quad
        rec["court_orientation_status"] = ("FAR_END_AT_TOP" if (q[0][1] + q[1][1])
                                           < (q[2][1] + q[3][1]) else "FLIPPED")
        keys = sorted(validity[v])
        k = max([s for s in keys if s <= cf], default=None)
        rec["court_source_frame"] = k
        rec["court_frame_distance"] = None if k is None else cf - k
        rec["court_source"] = ("BFMD per-video court annotation; per-frame validity sampled at "
                               "1 Hz, nearest-preceding sample")
        valid_at_contact = bool(validity[v][k]["valid"]) if k is not None else not keys
        if rec["court_orientation_status"] != "FAR_END_AT_TOP":
            fails.append("UPSIDE_DOWN_COURT")
        if Q.quad_problems(q):
            fails.append("COURT_GEOMETRY_INVALID")
        if not valid_at_contact:
            fails.append("MISSING_COURT")
        x = X[i]
        trk = S.player_track(x, names, court.net_y)
        rec["player_track"] = trk
        rec["player_present"] = trk["present_at_contact"] and trk["present_frames"] \
            >= S.MIN_PLAYER_FRAMES
        rec["player_track_quality"] = ("CONSISTENT" if trk["side_flips"] == 0 and (
            trk["max_step"] is None or trk["max_step"] <= S.MAX_PLAYER_JUMP) else "INCONSISTENT")
        if not trk["present_at_contact"] or trk["present_frames"] < S.MIN_PLAYER_FRAMES:
            fails.append("MISSING_PLAYER")
        elif rec["player_track_quality"] != "CONSISTENT":
            fails.append("PLAYER_SELECTION_UNCERTAIN")
        si = names.index("shuttle.present")
        post = int((x[S.PRE + 1:, si] > .5).sum())
        rec["shuttle_track"] = {"frames": int((x[:, si] > .5).sum()), "post_contact": post,
                                "pre_contact": int((x[:S.PRE, si] > .5).sum())}
        rec["shuttle_present"] = post >= S.MIN_POST_SHUTTLE
        if not rec["shuttle_present"]:
            fails.append("MISSING_SHUTTLE")
        mv = S.mask_violations(x, names)
        rec["mask_violations"] = mv
        if mv or not np.isfinite(x).all() or x.shape != (31, 104):
            fails.append("FEATURE_GENERATION_FAILURE")
        rec["feature_shape"] = list(x.shape)
        rec["contact_index"] = S.PRE
        for prev in seen[(v, r["side"])]:
            if abs(prev - cf) <= S.PRE:
                fails.append("DUPLICATE_EVENT")
                break
        seen[(v, r["side"])].append(cf)
        rec["all_failures"] = sorted(set(fails))
        order = ("INVALID_WINDOW", "CAMERA_CUT", "MISSING_COURT", "UPSIDE_DOWN_COURT",
                 "COURT_GEOMETRY_INVALID", "MISSING_PLAYER", "PLAYER_SELECTION_UNCERTAIN",
                 "MISSING_SHUTTLE", "FEATURE_GENERATION_FAILURE", "DUPLICATE_EVENT")
        rec["rejection_reason"] = next((o for o in order if o in fails), None)
        rec["qc_status"] = "PASS" if not fails else "REJECTED"
        rec["provenance"] = {"source_file": S.rel(S.CONTACTS),
                             "source_row": "%s @ %d" % (v, cf),
                             "video_url": "dataset/BFMD_data/Badminton_video_list.csv",
                             "feature_artifact": S.rel(CACHE_NPZ),
                             "cache_partition": r["partition"], "cache_index": r["cache_index"],
                             "rights_status": "LICENSE_BLOCKED",
                             "label_origin": "BFMD contact annotation"}
        out.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        out.flush()
        if (n + 1) % 250 == 0:
            print("  bfmd qc %d/%d" % (n + 1, len(todo)), flush=True)
    out.close()


# ==================================================================== 3. High Serve
def high():
    """Human-confirmed contacts through the unchanged 5C path; then the blind check."""
    import phase5c_qc as Q
    Q.qc(high_only=True)
    blind()


def blind(store=None, out=None):
    from streamlit_app.services import high_serve_contact_annotation_service as SVC
    import phase5c_serve_scale as C
    queue = S.load(C.HIGH_QUEUE)["candidates"]
    latest = SVC.latest(store or C.ANNOT_STORE)
    rows = []
    for c in queue:
        ref = c.get("regression_reference")
        if not ref:
            continue
        a = latest.get(c["event_id"])
        hf = a.get("contact_frame") if a else None
        st = (a or {}).get("contact_annotation_status")
        rows.append({"event_id": c["event_id"], "reference_frame": ref["shuttleset_contact_frame"],
                     "human_frame": hf, "status": st or "NOT_YET_ANNOTATED",
                     "abs_difference": None if hf is None else abs(hf - ref[
                         "shuttleset_contact_frame"])})
    bins = collections.Counter()
    for r in rows:
        d = r["abs_difference"]
        bins["not yet annotated" if r["status"] == "NOT_YET_ANNOTATED" else
             "uncertain" if d is None else "exact" if d == 0 else "+-1" if d == 1 else
             "+-2" if d == 2 else "+-3" if d == 3 else "+-4 or more"] += 1
    doc = {"generated_at": now(), "rows": rows, "distribution": dict(bins),
           "cumulative": {k: sum(1 for r in rows if r["abs_difference"] is not None
                                 and r["abs_difference"] <= t)
                          for k, t in (("exact", 0), ("within_1", 1), ("within_3", 3),
                                       ("within_5", 5))},
           "greater_than_5": sum(1 for r in rows if r["abs_difference"] is not None
                                 and r["abs_difference"] > 5),
           "note": "validation only: a human frame is never changed to match the reference"}
    S.dump(out or os.path.join(REP5D, "high_serve_blind_check.json"), doc)
    return doc


def stale_reports(report_paths, artifact_paths):
    """Reports older than the newest feature artifact they describe. Non-empty = FAIL."""
    newest = max(os.path.getmtime(p) for p in artifact_paths)
    return [p for p in report_paths if not os.path.exists(p) or os.path.getmtime(p) < newest]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["bfmd-replay", "bfmd-qc", "high", "audit"])
    a = ap.parse_args()
    if a.stage == "bfmd-replay":
        bfmd_replay()
    elif a.stage == "bfmd-qc":
        bfmd_qc()
    elif a.stage == "high":
        high()
    else:
        import phase5d_audit
        phase5d_audit.audit()


if __name__ == "__main__":
    main()
