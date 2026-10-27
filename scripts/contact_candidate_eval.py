"""
Contact candidate evaluation: plan -> perceive -> freeze -> dev -> final (once).

    python scripts/contact_candidate_eval.py plan       # sampling + splits + leakage, written ONCE
    python scripts/contact_candidate_eval.py perceive   # live perception for the doubles rallies
    python scripts/contact_candidate_eval.py freeze     # protocol frozen ONCE (tolerance, rules,
                                                        #   checkpoint and plan hashes)
    python scripts/contact_candidate_eval.py dev        # DEV split: harness debugging, any number
    python scripts/contact_candidate_eval.py final      # FINAL_TEST: once, with the frozen protocol

Outputs in outputs/contact_stroke/eval/. Nothing here writes to a source store, to a model or to
a production configuration, and nothing is tuned: the detector, its threshold and the candidate
layer's evidence rules are all fixed before `freeze`.

DATA, AND WHAT IT IS
    HIGH_SERVE   188 human serve-contact marks (one reviewer) on FineBadminton-20K / Fine-
                 Badminton broadcasts, with live perception cached by Phase 5B/5C. Positives
                 only, plus the contact-free frames before each serve.
    DOUBLES      human hit / bounce / net-hit marks (one annotator, BFMD doubles), on a seeded
                 sample of rally intervals, perceived here. Exhaustive within each rally.
    Both are RESEARCH_ONLY_EVALUATION: rights-blocked broadcast footage, single-annotator
    labels. A result here is engineering evidence, never production validation.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import hashlib
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import candidates as C                         # noqa: E402
from src.contact_events import evaluation as E                         # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "eval")
PLAN = os.path.join(OUT, "plan.json")
PROTOCOL = os.path.join(OUT, "protocol.json")
PERC = os.path.join(OUT, "perception")
RUNS = os.path.join(OUT, "final_runs.jsonl")
CHECKPOINT = os.path.join(ROOT, "outputs", "contact_models", "contact_offline_h15_tcn_E_full.pt")
SIDECAR = os.path.splitext(CHECKPOINT)[0] + "_event_threshold.json"
HS_PERC_DIRS = (os.path.join(ROOT, "outputs", "phase5c", "perception"),
                os.path.join(ROOT, "outputs", "phase5b", "perception"))
DOUBLES_VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos_doubles")

# ---- declared 2026-10-10, before any perception or detector output for these sets
SEED = "contact-stroke-eval-2026-10-10"
DOUBLES_PER_MATCH = 5
DOUBLES_DEV_MATCHES = 1
HS_DEV_VIDEOS = 3
SPAN_MARGIN = 30            # perception frames either side of a rally interval (>= half window)
MAX_RALLY_FRAMES = 600
BOUNDARY_GUARD = 60         # no labelled hit within this many frames OUTSIDE the interval
MIN_HITS = 2
STRUCTURAL_EXCLUDE = ("replay", "hawk_eye_challenge", "11-point interval",
                      "21-point interval", "court_cleaning")


def now():
    return time.strftime("%Y-%m-%dT%H:%M:%S")


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 22), b""):
            h.update(chunk)
    return h.hexdigest()


def order_key(*parts):
    return hashlib.sha256("|".join([SEED] + [str(p) for p in parts]).encode()).hexdigest()


def rel(p):
    """Relative to the repo when possible; an absolute path on another drive otherwise."""
    try:
        return os.path.relpath(p, ROOT)
    except ValueError:
        return p


def write_once(path, doc):
    if os.path.exists(path):
        raise SystemExit(f"refused: {rel(path)} exists and is written once")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    with open(path + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(sha_file(path) + "\n")
    print("written", rel(path))


def load_verified(path):
    with open(path + ".sha256", encoding="utf-8") as fh:
        want = fh.read().strip()
    if sha_file(path) != want:
        raise SystemExit(f"refused: {rel(path)} changed since it was frozen")
    return json.load(open(path, encoding="utf-8"))


def hs_perception_path(event_id):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", event_id)[:120] + ".json.gz"
    for d in HS_PERC_DIRS:
        p = os.path.join(d, safe)
        if os.path.exists(p):
            return p
    return None


# ==================================================================== leakage helpers
def _tokens(name):
    return {t for t in re.split(r"[^A-Za-z]+", name.upper()) if len(t) > 2}


def bfmd_singles_players():
    """Player-name token sets per BFMD singles match (the detector's training corpus)."""
    out = {}
    for path in sorted(os.listdir(os.path.join(A.BFMD, "annotations", "hit_inferred"))):
        d = json.load(open(os.path.join(A.BFMD, "annotations", "hit_inferred", path),
                           encoding="utf-8"))
        players = sorted({h.get("player") for h in d.get("hits") or [] if h.get("player")})
        out[os.path.splitext(path)[0]] = [_tokens(p) for p in players]
    return out


def fb_players(source_file):
    """Player names in a FineBadminton annotation file, or the title of a Fine-Badminton csv."""
    p = os.path.join(ROOT, source_file)
    if p.endswith("_updated"):
        p += ".json"
    if os.path.exists(p) and p.endswith(".json"):
        d = json.load(open(p, encoding="utf-8"))
        names = set()
        for rally in d if isinstance(d, list) else []:
            for h in rally.get("hitting") or []:
                if h.get("player"):
                    names.add(h["player"])
        return [_tokens(n) for n in sorted(names)], "annotation player field"
    title = os.path.basename(source_file)
    parts = re.split(r"\bvs\.?\b", title, flags=re.I)
    return [_tokens(x) for x in parts[:2]], "file title"


def _overlap(players_a, players_b):
    shared = sum(1 for a in players_a if any(len(a & b) >= 2 or (a and a == b)
                                             for b in players_b))
    return shared


# ==================================================================== plan
def cmd_plan():
    hs_recs, hs_meta = A.high_serve()
    d_recs, d_meta = A.bfmd_doubles()
    rallies = A.bfmd_doubles_rallies()
    hits = collections.defaultdict(list)
    for r in d_recs:
        if r["event_type"] == "CONTACT":
            hits[r["video_key"]].append(r["frame"])
    doubles = {"rule": {
        "eligible": (f">= {MIN_HITS} labelled hits inside the Rally interval; no labelled hit "
                     f"within {BOUNDARY_GUARD} frames outside it; no overlap with "
                     f"{list(STRUCTURAL_EXCLUDE)}; length <= {MAX_RALLY_FRAMES} frames"),
        "sample": f"first {DOUBLES_PER_MATCH} eligible rallies per match in seeded hash order",
        "split": f"the first {DOUBLES_DEV_MATCHES} match(es) in seeded hash order are DEV, "
                 "the rest FINAL_TEST", "seed": SEED, "span_margin_frames": SPAN_MARGIN},
        "matches": {}, "units": []}
    morder = sorted(rallies, key=lambda m: order_key("match", m))
    dev_matches = set(morder[:DOUBLES_DEV_MATCHES])
    for m in morder:
        iv = rallies[m]
        hs = sorted(hits[m])
        structural = [x for k in STRUCTURAL_EXCLUDE for x in iv.get(k) or []]
        elig = []
        for a, b in iv.get("Rally") or []:
            inside = [h for h in hs if a <= h <= b]
            near_out = [h for h in hs if (a - BOUNDARY_GUARD <= h < a) or (b < h <= b + BOUNDARY_GUARD)]
            if len(inside) < MIN_HITS or near_out or (b - a) > MAX_RALLY_FRAMES:
                continue
            if any(not (b + SPAN_MARGIN < c or d < a - SPAN_MARGIN) for c, d in structural):
                continue
            elig.append((a, b))
        chosen = sorted(elig, key=lambda r: order_key("rally", m, r[0]))[:DOUBLES_PER_MATCH]
        split = "DEV" if m in dev_matches else "FINAL_TEST"
        doubles["matches"][m] = {"rallies": len(iv.get("Rally") or []), "eligible": len(elig),
                                 "chosen": len(chosen), "split": split}
        for a, b in sorted(chosen):
            uid = "dbl_%s_%d" % (order_key("unit", m)[:8], a)
            doubles["units"].append({"unit_id": uid, "match": m, "split": split,
                                     "interval": [a, b],
                                     "span": [a - SPAN_MARGIN, b + SPAN_MARGIN]})
    # ---- high serve
    by_video = collections.defaultdict(list)
    for r in hs_recs:
        by_video[r["video_sha256"]].append(r)
    vorder = sorted(by_video, key=lambda s: order_key("video", s))
    dev_videos = set(vorder[:HS_DEV_VIDEOS])
    hs_units, missing = [], []
    for s in vorder:
        for r in sorted(by_video[s], key=lambda x: x["frame"] or 0):
            eid = r["source_ref"]["event_id"]
            p = hs_perception_path(eid)
            if p is None:
                missing.append(eid)
                continue
            g = json.load(gzip.open(p, "rt", encoding="utf-8"))
            hs_units.append({"unit_id": "hs_" + eid, "event_id": eid, "video_sha256": s,
                             "split": "DEV" if s in dev_videos else "FINAL_TEST",
                             "perception": os.path.relpath(p, ROOT).replace("\\", "/"),
                             "span": g["span"], "fps": g["fps"], "truth_frame": r["frame"],
                             "observability": r["observability"],
                             "record_id": r["record_id"]})
    # ---- leakage
    singles = bfmd_singles_players()
    leak = {"unit_disjoint": {}, "high_serve_vs_detector_training": [],
            "doubles_vs_detector_training": []}
    for name, units, key in (("doubles", doubles["units"], "match"),
                             ("high_serve", hs_units, "video_sha256")):
        splits = collections.defaultdict(set)
        for u in units:
            splits[u[key]].add(u["split"])
        leak["unit_disjoint"][name] = {"units_in_two_splits": sorted(
            k for k, v in splits.items() if len(v) > 1)}
    seen_src = {}
    hs_rows = {json.loads(l)["event_id"]: json.loads(l) for l in open(
        A.HIGH_SERVE_STORE, encoding="utf-8") if l.strip()}
    for u in hs_units:
        src = (hs_rows[u["event_id"]].get("provenance") or {}).get("source_file", "")
        if src in seen_src:
            continue
        players, how = fb_players(src)
        seen_src[src] = True
        for match, sp in singles.items():
            shared = _overlap(players, sp)
            if shared:
                leak["high_serve_vs_detector_training"].append(
                    {"source": src, "bfmd_match": match, "shared_players": shared,
                     "how": how, "verdict": "SAME_MATCH_RISK" if shared >= 2 else
                     "PLAYER_OVERLAP_ONLY"})
    for m in rallies:
        dp = [_tokens(x) for x in re.split(r"-vs\.?-", m)]
        for match, sp in singles.items():
            if _overlap(dp, sp):
                leak["doubles_vs_detector_training"].append({"doubles": m, "bfmd": match})
    leak["same_match_risks"] = sum(1 for x in leak["high_serve_vs_detector_training"]
                                   if x["verdict"] == "SAME_MATCH_RISK")
    doc = {"created_at": now(), "seed": SEED, "doubles": doubles,
           "high_serve": {"units": hs_units, "missing_perception": missing,
                          "split_rule": f"the first {HS_DEV_VIDEOS} videos in seeded hash "
                                        "order are DEV, the rest FINAL_TEST",
                          "dev_videos": sorted(dev_videos)},
           "leakage": leak,
           "label_sources": {"HIGH_SERVE": {k: v for k, v in hs_meta.items() if k != "rights"},
                             "DOUBLES": {k: v for k, v in d_meta.items() if k != "rights"}}}
    write_once(PLAN, doc)
    print(json.dumps({"doubles_units": collections.Counter(u["split"] for u in doubles["units"]),
                      "high_serve_units": collections.Counter(u["split"] for u in hs_units),
                      "missing_perception": len(missing),
                      "same_match_risks": leak["same_match_risks"],
                      "player_overlaps": len(leak["high_serve_vs_detector_training"]),
                      "doubles_vs_training": len(leak["doubles_vs_detector_training"])},
                     default=dict, indent=1))
    return 0


# ==================================================================== perception
def doubles_perception_path(unit_id):
    return os.path.join(PERC, unit_id + ".json.gz")


def cmd_perceive(limit=None):
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from player_tracking.schemas import to_jsonable
    import cv2
    plan = load_verified(PLAN)
    todo = [u for u in plan["doubles"]["units"]
            if not os.path.exists(doubles_perception_path(u["unit_id"]))]
    # DEV first, so the harness can be debugged while FINAL_TEST perception runs.
    todo.sort(key=lambda u: (u["split"] != "DEV", u["unit_id"]))
    if limit:
        todo = todo[:limit]
    print("units to perceive:", len(todo), flush=True)
    if not todo:
        return 0
    cfg, base, _, _ = load_configs(os.path.join(ROOT, "config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    os.makedirs(PERC, exist_ok=True)
    meta_path = os.path.join(OUT, "perception_model_metadata.json")
    if not os.path.exists(meta_path):
        with open(meta_path, "w", encoding="utf-8") as fh:
            json.dump({"at": now(), "meta": pipe.model_metadata()}, fh, indent=1,
                      default=str)
    for i, u in enumerate(todo):
        video = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        cap = cv2.VideoCapture(video)
        fps = cap.get(cv2.CAP_PROP_FPS) or 0.0
        cap.release()
        if abs(fps - A.BFMD_FPS) > 0.05:
            print(f"  {u['unit_id']}: video fps {fps} is not the annotation's 30: SKIPPED",
                  flush=True)
            continue
        s0, s1 = u["span"]
        pipe.cfg["video"]["start_sec"] = s0 / fps
        pipe.cfg["video"]["seconds"] = (s1 - s0 + 1) / fps
        recs = []
        t0 = time.perf_counter()
        pipe.run(video, on_record=recs.append)
        out = doubles_perception_path(u["unit_id"])
        with gzip.open(out + ".part", "wt", encoding="utf-8") as fh:
            json.dump({"unit_id": u["unit_id"], "video": os.path.relpath(video, ROOT),
                       "span": [s0, s1], "fps": fps,
                       "seconds": round(time.perf_counter() - t0, 1),
                       "records": to_jsonable(recs)}, fh)
        os.replace(out + ".part", out)
        print("  [%d/%d] %s %s %d frames %.0fs" % (i + 1, len(todo), u["split"], u["unit_id"],
                                                  len(recs), time.perf_counter() - t0),
              flush=True)
    return 0


# ==================================================================== clock check
CLOCK = os.path.join(OUT, "clock_check.json")


def _thumb(img):
    import cv2
    return hashlib.sha256(cv2.resize(img, (64, 36)).tobytes()).hexdigest()[:12]


def _pipeline_frames(path, span0, upto, extra=6):
    """Images the perception run labelled span0..upto+extra, decoded the way VideoReader does."""
    import cv2
    cap = cv2.VideoCapture(path)
    fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    off = int((span0 / fps) * fps)                  # VideoReader: int(start_sec * fps)
    if off:
        cap.set(cv2.CAP_PROP_POS_FRAMES, off)
    out = {}
    for i in range(upto + extra - off + 1):
        ok, img = cap.read()
        if not ok:
            break
        out[off + i] = _thumb(img)
    cap.release()
    return out


def cmd_clock():
    """
    Do the human mark and the perception record name the SAME image for each labelled frame?
    The annotation app decodes a mark by direct seek; perception decoded the span by
    seek-then-read. Declared before the protocol is frozen: a High Serve event whose two clocks
    disagree is CLOCK_MISMATCH and is excluded from the headline (reported separately).
    """
    import cv2
    plan = load_verified(PLAN)
    hs_rows = {json.loads(l)["event_id"]: json.loads(l) for l in open(
        A.HIGH_SERVE_STORE, encoding="utf-8") if l.strip()}
    rows = []
    for u in plan["high_serve"]["units"]:
        f = u["truth_frame"]
        path = os.path.join(ROOT, (hs_rows[u["event_id"]].get("provenance") or {})
                            .get("video_path", ""))
        if not isinstance(f, int) or not os.path.exists(path):
            rows.append({"unit_id": u["unit_id"], "status": "NOT_CHECKED"})
            continue
        cap = cv2.VideoCapture(path)
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(f))
        ok, img = cap.read()
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        cap.release()
        app = _thumb(img) if ok else None
        pipe = _pipeline_frames(path, u["span"][0], f)
        match = sorted(k for k, v in pipe.items() if v == app)
        nearest = min(match, key=lambda k: abs(k - f)) if match else None
        rows.append({"unit_id": u["unit_id"], "split": u["split"], "fps": fps,
                     "labelled_frame": f, "pipeline_frame_showing_the_marked_image": nearest,
                     "offset_frames": None if nearest is None else nearest - f,
                     "status": "CONSISTENT" if nearest == f else "CLOCK_MISMATCH"})
        print(rows[-1], flush=True)
    doubles = []
    picks = sorted(plan["doubles"]["units"], key=lambda u: u["interval"][0])[:2]
    for u in picks:
        path = os.path.join(DOUBLES_VIDEOS, u["match"] + ".mp4")
        f = u["interval"][0]
        cap = cv2.VideoCapture(path)
        seq = None
        for i in range(f + 1):
            ok, img = cap.read()
            if not ok:
                break
            seq = img
        cap.release()
        pipe = _pipeline_frames(path, u["span"][0], f, extra=0)
        doubles.append({"unit_id": u["unit_id"], "frame": f,
                        "pipeline_equals_sequential_decode":
                            seq is not None and pipe.get(f) == _thumb(seq)})
        print(doubles[-1], flush=True)
    write_once(CLOCK, {"created_at": now(), "high_serve": rows, "doubles_sequential": doubles,
                       "rule": ("a High Serve event whose labelled frame is not the image the "
                                "perception run labelled with the same index is CLOCK_MISMATCH "
                                "and excluded from the headline; reported separately")})
    c = collections.Counter(r["status"] for r in rows)
    print(dict(c))
    return 0


# ==================================================================== protocol
def cmd_freeze():
    plan = load_verified(PLAN)
    missing = [u["unit_id"] for u in plan["doubles"]["units"]
               if not os.path.exists(doubles_perception_path(u["unit_id"]))]
    if missing:
        raise SystemExit(f"refused: {len(missing)} doubles unit(s) not perceived yet")
    if not os.path.exists(CLOCK):
        raise SystemExit("refused: run `clock` first (frame-clock consistency of the labels)")
    doc = {"frozen_at": now(), "evaluator_version": E.EVALUATOR_VERSION,
           "tolerance_ms": E.TOLERANCE_MS, "bands_ms": list(E.BANDS_MS),
           "candidate_config": C.DEFAULT_CONFIG,
           "candidate_config_sha256": C.config_sha256(C.DEFAULT_CONFIG),
           "checkpoint": os.path.relpath(CHECKPOINT, ROOT).replace("\\", "/"),
           "checkpoint_sha256": sha_file(CHECKPOINT),
           "event_threshold_sidecar_sha256": sha_file(SIDECAR),
           "plan_sha256": sha_file(PLAN),
           "clock_check_sha256": sha_file(CLOCK),
           "court": "streamlit_app.services.contact_stroke_service.court_frame_for "
                    "(production's own court path), per unit",
           "arms": {"PRODUCTION": "every peak at or above the detector threshold",
                    "CONFIRMED": "candidate-layer CONFIRMED only"},
           "scoring": {"doubles": "EXHAUSTIVE unit = the rally interval",
                       "high_serve": ("PRE_SERVE unit = [span0 + half, contact - tol - 1]; "
                                      "POSITIVES unit = [contact - tol, span1 - half]; "
                                      "UNOBSERVABLE contacts excluded with their "
                                      "neighbourhood; CLOCK_MISMATCH events (clock_check."
                                      "json) excluded from the headline"),
                       "edges": "half a detector window is excluded at each cached-span edge"},
           "nothing_tuned": ("the detector, its validation-calibrated threshold and the "
                             "candidate evidence rules were all fixed before this file")}
    write_once(PROTOCOL, doc)
    return 0


# ==================================================================== evaluation
def _load_detector():
    from src.contact import detect as CDET
    return CDET.ContactDetector.load(CHECKPOINT, expect_mode="offline")


def _units_for(plan, split):
    d_recs, _ = A.bfmd_doubles()
    by_match = collections.defaultdict(list)
    for r in d_recs:
        by_match[r["video_key"]].append(r)
    units = []
    for u in plan["doubles"]["units"]:
        if u["split"] != split:
            continue
        a, b = u["interval"]
        recs = by_match[u["match"]]
        units.append({"source": "DOUBLES", "unit_id": u["unit_id"],
                      "perception": doubles_perception_path(u["unit_id"]),
                      "scoring": [{"unit_id": u["unit_id"], "kind": "EXHAUSTIVE",
                                   "region": [a, b],
                                   "truth": [r["frame"] for r in recs
                                             if r["event_type"] == "CONTACT"
                                             and a <= r["frame"] <= b],
                                   "roles": {r["frame"]: r["contact_role"] for r in recs
                                             if r["event_type"] == "CONTACT"},
                                   "other_events": {r["frame"]: r["event_type"] for r in recs
                                                    if r["event_type"] != "CONTACT"
                                                    and a <= r["frame"] <= b}}]})
    for u in plan["high_serve"]["units"]:
        if u["split"] != split:
            continue
        units.append({"source": "HIGH_SERVE", "unit_id": u["unit_id"],
                      "perception": os.path.join(ROOT, u["perception"]), "hs": u})
    return units


def evaluate(split, protocol=None):
    from streamlit_app.services.contact_stroke_service import court_frame_for
    plan = load_verified(PLAN)
    det = _load_detector()
    cfg = (protocol or {}).get("candidate_config") or C.DEFAULT_CONFIG
    half = int(det.half)
    scored = {"DOUBLES": {"PRODUCTION": [], "CONFIRMED": []},
              "HIGH_SERVE": {"PRODUCTION": [], "CONFIRMED": []}}
    meta = {"DOUBLES": {}, "HIGH_SERVE": {}}
    per_unit, timing_rows = [], []
    clock = ({r["unit_id"]: r["status"] for r in json.load(open(CLOCK, encoding="utf-8"))
              ["high_serve"]} if os.path.exists(CLOCK) else {})
    status_counts = collections.Counter()
    reason_counts = collections.Counter()
    try:
        import torch
        if torch.cuda.is_available():
            torch.cuda.reset_peak_memory_stats()
    except Exception:                                                     # noqa: BLE001
        torch = None
    for u in _units_for(plan, split):
        g = json.load(gzip.open(u["perception"], "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        s0, s1 = g["span"]
        court = court_frame_for(u["unit_id"], recs)
        tol = E.tolerance_frames(fps)
        if u["source"] == "HIGH_SERVE":
            hs = u["hs"]
            t = hs["truth_frame"]
            if hs["observability"] != "OBSERVED" or not isinstance(t, int):
                per_unit.append({"unit_id": u["unit_id"], "source": u["source"],
                                 "status": "EXCLUDED_UNOBSERVABLE"})
                continue
            if clock.get(u["unit_id"]) == "CLOCK_MISMATCH":
                per_unit.append({"unit_id": u["unit_id"], "source": u["source"],
                                 "status": "EXCLUDED_CLOCK_MISMATCH"})
                continue
            su = [{"unit_id": u["unit_id"] + ":pre", "kind": "PRE_SERVE",
                   "region": [s0 + half, t - tol - 1], "truth": []},
                  {"unit_id": u["unit_id"], "kind": "POSITIVES",
                   "region": [t - tol, s1 - half], "truth": [t]}]
            roles = {t: "SERVE"}
        else:
            su = u["scoring"]
            roles = su[0]["roles"]
            su[0]["region"] = [max(su[0]["region"][0], s0 + half),
                               min(su[0]["region"][1], s1 - half)]
        if court is None:
            preds = {"PRODUCTION": [], "CONFIRMED": []}
            res = None
            unit_status = "NO_COURT"
        else:
            t0 = time.perf_counter()
            res = C.build(det, recs, fps, u["unit_id"], court, cfg)
            timing_rows.append({"frames": len(recs), "seconds": time.perf_counter() - t0})
            preds = {"PRODUCTION": C.production_events(res),
                     "CONFIRMED": C.confirmed_events(res)}
            unit_status = "SCORED"
            for c in res["candidates"]:
                status_counts[c["status"]] += 1
                for r in c["reasons"]:
                    reason_counts[r] += 1
        by_frame = C.index_records(recs)
        from src.contact import detect as CDET
        poses, _sh, cv = CDET.perception_to_evidence(recs)
        for s in su:
            for f in s["truth"]:
                ev = C.assess(f, by_frame, poses, cv, fps, half, cfg)
                meta[u["source"]][(s["unit_id"], f)] = {
                    "role": roles.get(f, "UNKNOWN"),
                    "strata": dict(E.truth_strata(ev, C.frames_for_seconds(
                        cfg["evidence_half_window_s"], fps)), court_solved=(
                        "yes" if court is not None else "no"))}
            for arm in ("PRODUCTION", "CONFIRMED"):
                scored[u["source"]][arm].append(E.score_unit(s, preds[arm], fps))
        per_unit.append({"unit_id": u["unit_id"], "source": u["source"], "status": unit_status,
                         "fps": fps, "frames": len(recs),
                         "candidates": ([{k: c[k] for k in ("frame", "status", "reasons",
                                                           "detector_probability")}
                                         for c in res["candidates"]] if res else [])})
    report = {"split": split, "measured_at": now(), "results": {}, "units": per_unit,
              "excluded_units": dict(collections.Counter(
                  x["status"] for x in per_unit if x["status"].startswith("EXCLUDED"))),
              "candidate_status_counts": dict(status_counts),
              "abstention_reason_counts": dict(reason_counts)}
    for src in scored:
        report["results"][src] = {}
        for arm in ("PRODUCTION", "CONFIRMED"):
            report["results"][src][arm] = E.aggregate(scored[src][arm], meta[src])
        p = report["results"][src]["PRODUCTION"]
        c = report["results"][src]["CONFIRMED"]
        npred = sum(len(x["predicted"]) for x in scored[src]["PRODUCTION"])
        ncon = sum(len(x["predicted"]) for x in scored[src]["CONFIRMED"])
        report["results"][src]["coverage"] = E.rate(ncon, npred)
        report["results"][src]["units_no_court"] = sum(
            1 for x in per_unit if x.get("source") == src and x["status"] == "NO_COURT")
        report["results"][src]["recall_delta_confirmed_minus_production"] = (
            None if p["recall"]["value"] is None or c["recall"]["value"] is None
            else round(c["recall"]["value"] - p["recall"]["value"], 4))
    frames = sum(r["frames"] for r in timing_rows)
    secs = sum(r["seconds"] for r in timing_rows)
    report["latency"] = {"units_timed": len(timing_rows), "frames": frames,
                         "seconds": round(secs, 3),
                         "ms_per_frame": round(1000.0 * secs / frames, 4) if frames else None,
                         "note": ("detector + candidate layer over stored perception; "
                                  "perception itself is not included")}
    try:
        import psutil
        report["memory"] = {"process_rss_mb": round(
            psutil.Process().memory_info().rss / 2 ** 20, 1)}
    except Exception:                                                     # noqa: BLE001
        report["memory"] = {}
    if torch is not None and torch.cuda.is_available():
        report["memory"]["gpu_peak_allocated_mb"] = round(
            torch.cuda.max_memory_allocated() / 2 ** 20, 1)
    return report


def cmd_dev():
    rep = evaluate("DEV")
    path = os.path.join(OUT, "dev_results.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(rep, fh, indent=1, default=str)
    print(json.dumps({s: {a: {k: rep["results"][s][a][k] for k in ("recall", "precision",
                                                                   "false_contacts")}
                          for a in ("PRODUCTION", "CONFIRMED")}
                      for s in rep["results"]}, indent=1, default=str))
    print("written", rel(path))
    return 0


def cmd_final():
    protocol = load_verified(PROTOCOL)
    if protocol["candidate_config_sha256"] != C.config_sha256(C.DEFAULT_CONFIG):
        raise SystemExit("refused: the candidate config differs from the frozen protocol")
    if sha_file(CHECKPOINT) != protocol["checkpoint_sha256"]:
        raise SystemExit("refused: the checkpoint changed since the protocol was frozen")
    if sha_file(PLAN) != protocol["plan_sha256"]:
        raise SystemExit("refused: the plan changed since the protocol was frozen")
    if os.path.exists(RUNS) and any(l.strip() for l in open(RUNS, encoding="utf-8")):
        raise SystemExit("refused: FINAL_TEST has already been read once "
                         f"({os.path.relpath(RUNS, ROOT)})")
    with open(RUNS, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"started_at": now(), "protocol_sha256": sha_file(PROTOCOL)})
                 + "\n")
    rep = evaluate("FINAL_TEST", protocol)
    rep["protocol_sha256"] = sha_file(PROTOCOL)
    path = os.path.join(OUT, "final_results.json")
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(rep, fh, indent=1, default=str)
    with open(RUNS, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({"finished_at": now(), "results_sha256": sha_file(path)}) + "\n")
    print("written", rel(path))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for c in ("plan", "clock", "freeze", "dev", "final"):
        sub.add_parser(c)
    p = sub.add_parser("perceive")
    p.add_argument("--limit", type=int)
    a = ap.parse_args(argv)
    return {"plan": cmd_plan, "clock": cmd_clock, "freeze": cmd_freeze, "dev": cmd_dev, "final": cmd_final,
            "perceive": lambda: cmd_perceive(a.limit)}[a.cmd]()


if __name__ == "__main__":
    raise SystemExit(main())
