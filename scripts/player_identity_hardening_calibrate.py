"""
DEVELOPMENT-ONLY calibration of the identity HARDENING (v3: kinematic split, teammate-swap
hypotheses, lower-body evidence, temporal history).

    python scripts/player_identity_hardening_calibrate.py

DEVELOPMENT DATA
    upload_85833c4c32  the original failure clip (doubles highlights, same-kit teammates, the
                       5 residual false merges of BASELINE v1). It is the clip the hardening
                       brief is about, so it is DEVELOPMENT here - its v3 numbers are not a
                       held-out result.
    video1/video2 frozen tracker-only segments + their SAME/DIFFERENT episodes (no pose, so
                       no lower-body crops: they constrain false merges only).
    Nothing held out (the two held-out benchmark clips, video4, the fresh clips) is read.

SELECTION RULES (declared before any number was looked at)
    min_sharpness       the 1st percentile of the dev lower-body patch sharpness, rounded
                        down: a quality gate that rejects only the extreme blur tail
    continue_threshold  max Delta over dev SWAP/SWITCH pairs + 0.05: no dev swap may pass as a
                        continue (a continue through a swap is a false merge)
    swap_threshold      min Delta over dev CONTINUE pairs - 0.05, and never above the
                        continue threshold: no dev continue may be declared a swap
    temporal.ambiguity_margin  max |Delta_recovery| over dev pairs the recovery would resolve
                        the WRONG way + 0.05: zero wrong recoveries on dev
    association.lower_body_weight  from {0, 0.25, 0.5, 1.0}: zero false merges on the dev clip
                        and zero dev DIFFERENT_PLAYER episode merges first, then the highest
                        dev-clip IDF1, ties to the smaller weight (the simplest)

Writes outputs/player_identity_benchmark/hardening_dev_selection.json.
"""
from __future__ import annotations

import collections
import importlib.util
import json
import math
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


BENCH = _load("player_identity_benchmark")
CAL = _load("player_identity_calibrate")
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
DEV_CLIP = "upload_85833c4c32"


def base_cfg():
    prod = BENCH.production_cfg()
    cfg = {k: v for k, v in prod.items() if k != "enabled"}
    cfg["mode"] = PI.MODE_V3          # V3 (was `candidate` until V4 took the name)
    return cfg


def person_of(tab, track, frames):
    c = collections.Counter(tab[(f, track)][0] for f in frames if (f, track) in tab
                            and tab[(f, track)][2] == "PERSON")
    if not c:
        return None
    p, n = c.most_common(1)[0]
    return p if n / sum(c.values()) >= 0.8 else None


def label_pairs(doc_m, tab, ctx_frames):
    """GT verdict per tested pair: CONTINUE / SWAP (both survived) / SWITCH (one survived and
    took over the other person) / None (unlabelled)."""
    m = doc_m
    out = {}
    for g in m.encounters:
        for key, r in (g.get("pairs_tested") or {}).items():
            i, j = (int(x) for x in key.split("-"))
            pb, pa = {}, {}
            for k in (i, j):
                b = g["before"].get(k)
                if b is not None:
                    pb[k] = person_of(tab, k, [o.frame for o in b.real_obs
                                               if g["f0"] - ctx_frames <= o.frame < g["f0"]])
                a = g["after"].get(k)
                if a is not None and k in g["survivors"]:
                    pa[k] = person_of(tab, k, [o.frame for o in a.real_obs
                                               if o.frame <= g["f1"] + ctx_frames])
            verdict = None
            if pb.get(i) and pb.get(j) and pb[i] != pb[j] and pa:
                if all(pa.get(k) == pb[k] for k in pa) and None not in pa.values():
                    verdict = "CONTINUE"
                elif all(pa.get(k) == pb[j if k == i else i] for k in pa) and \
                        None not in pa.values():
                    verdict = "SWAP" if len(pa) == 2 else "SWITCH"
            out[(g["id"], key)] = {"gt": verdict, "gt_source": "frozen_v1", "pair": key,
                                   "delta": r.get("delta"),
                                   "channels": r.get("channels"), "why": r.get("why"),
                                   "verdict": r.get("verdict"), "f0": g["f0"], "f1": g["f1"],
                                   "recovery": r.get("recovery"),
                                   "same_team": None}
    return out


REVIEW = os.path.join(BENCH.GT_DIR, "reviews", f"{DEV_CLIP}.review_v1_1.json")
GT_V11 = os.path.join(BENCH.GT_DIR, "reviews", f"{DEV_CLIP}.v1_1.json")


def apply_review(pairs):
    """Replace GT-derived encounter verdicts by the documented visual review where one
    exists (the frozen v1 labels missed teammate swaps - see the review record)."""
    if not os.path.exists(REVIEW):
        return 0
    rev = json.load(open(REVIEW, encoding="utf-8"))["encounters"]
    table = []
    for e in rev:
        a, b = (int(x) for x in e["tracks"].split("/"))
        lo, hi = (int(x) for x in e["overlap"].split("-"))
        v = e["verdict"]
        v = "SWAP" if v == "SWAP" else (None if v == "UNCLEAR" else "CONTINUE")
        table.append(({a, b}, lo, hi, v))
    n = 0
    for p in pairs.values():
        i, j = (int(x) for x in p["pair"].split("-")) if "pair" in p else (None, None)
        for tracks, lo, hi, v in table:
            if {i, j} == tracks and lo <= p["f0"] and p["f1"] <= hi:
                p["gt"], p["gt_source"] = v, "visual_review_v1_1"
                n += 1
                break
    return n


def sharpness_sample(m, video, n_frames=300):
    """Laplacian variance of every lower-body patch on a sample of dev frames."""
    import cv2
    req = m.appearance_requests()
    frames = sorted(req)[:: max(1, len(req) // n_frames)]
    cap = cv2.VideoCapture(video)
    vals = []
    cfg = dict(m.cfg["lower_body_encoder"], min_sharpness=0.0)
    want = set(frames)
    cap.set(cv2.CAP_PROP_POS_FRAMES, frames[0])
    idx = frames[0]
    while idx <= frames[-1]:
        ok, img = cap.read()
        if not ok:
            break
        if idx in want:
            for it in req[idx]:
                for ch, ps in IO.lower_body_patches(img, it[1], it[3], cfg).items():
                    for p in ps:
                        g = cv2.cvtColor(p, cv2.COLOR_BGR2GRAY)
                        vals.append(float(cv2.Laplacian(g, cv2.CV_64F).var()))
        idx += 1
    cap.release()
    return np.array(vals)


def main():
    t_start = time.time()
    sel = {"rules": __doc__.split("SELECTION RULES")[1].split("Writes")[0].strip(),
           "development_data": [DEV_CLIP] + list(CAL.DEV_TAGS)}
    # ---- 1. sharpness gate (before anything that depends on the lower-body channels)
    a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{DEV_CLIP}.json"),
                       encoding="utf-8"))
    m0 = PI.PlayerIdentityManager({"appearance": True}, video_id=DEV_CLIP,
                                  fps=IO.cap_fps(a["video"]))
    for rec in IO.iter_jsonl(a["jsonl"]):
        m0.update(rec)
    sh = sharpness_sample(m0, a["video"])
    p1 = float(np.percentile(sh, 1))
    min_sharp = float(math.floor(p1))
    sel["min_sharpness"] = {"value": min_sharp, "dev_patches": int(sh.size),
                            "percentiles": {str(q): round(float(np.percentile(sh, q)), 2)
                                            for q in (1, 5, 25, 50)}}
    print("sharpness", sel["min_sharpness"])
    cfg = base_cfg()
    cfg["lower_body_encoder"] = dict(cfg["lower_body_encoder"], min_sharpness=min_sharp)
    m = m0
    m.cfg["lower_body_encoder"]["min_sharpness"] = min_sharp
    info = IO.add_appearance(m, a["video"])
    sel["dev_clip_video_pass"] = {k: info.get(k) for k in (
        "crops_embedded", "lower_body_crops", "lower_body_channels", "lower_body_seconds",
        "embed_seconds", "decode_seconds", "scene_cuts")}
    gt = json.load(open(os.path.join(BENCH.GT_DIR, f"{DEV_CLIP}.json"), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    ctx = int(round(cfg["swap"]["context_seconds"] * m.fps))

    # ---- 2. encounter Deltas (threshold-independent: windows of the tracks themselves)
    probe = PI.PlayerIdentityManager.fork(m, CAL.deep(cfg, {"temporal": {"enabled": False}}))
    probe.finalize()
    pairs = label_pairs(probe, tab, ctx)
    sel["encounter_labels_from_review"] = apply_review(pairs)
    unmeasurable = collections.Counter(p["gt"] for p in pairs.values()
                                       if p["delta"] is None and p["why"] != "COURT_SIDE")
    sel["unmeasurable_pairs_by_reviewed_truth"] = dict(unmeasurable)
    lab = [p for p in pairs.values() if p["gt"] and p["delta"] is not None
           and p["why"] != "COURT_SIDE"]
    cont = [p["delta"] for p in lab if p["gt"] == "CONTINUE"]
    swaps = [p["delta"] for p in lab if p["gt"] in ("SWAP", "SWITCH")]
    print("labelled pairs", len(lab), "continue", len(cont), "swap/switch", len(swaps), swaps)
    tau_c = round(max(swaps) + 0.05, 3) if swaps else None
    tau_s = round(min(cont) - 0.05, 3) if cont else None
    if tau_c is None:
        raise SystemExit("no labelled dev swap: the continue threshold cannot be selected")
    tau_s = min(tau_s, tau_c) if tau_s is not None else tau_c
    sel["encounters"] = {
        "groups": len(probe.encounters),
        "labelled_pairs": len(lab), "continue": len(cont), "swap_or_switch": len(swaps),
        "court_side_decided": sum(1 for p in pairs.values() if p["why"] == "COURT_SIDE"),
        "unlabelled_or_unmeasurable": len(pairs) - len(lab),
        "swap_deltas": sorted(round(x, 4) for x in swaps),
        "continue_delta_percentiles": {str(q): round(float(np.percentile(cont, q)), 4)
                                       for q in (0, 5, 10, 25, 50)} if cont else None,
        "continue_threshold": tau_c, "swap_threshold": tau_s,
        "dev_continues_below_continue_threshold": sum(1 for x in cont if x < tau_c),
        "pairs": [{"group": k[0], "pair": k[1], **{kk: v for kk, v in p.items()
                                                   if kk != "recovery"}}
                  for k, p in pairs.items()],
    }
    print("tau_c", tau_c, "tau_s", tau_s)
    cfg["swap"] = dict(cfg["swap"], continue_threshold=tau_c, swap_threshold=tau_s)

    # ---- 3. recovery margin: run with temporal history, read the recovery Deltas
    probe2 = PI.PlayerIdentityManager.fork(m, CAL.deep(cfg, {"temporal": {
        "enabled": True, "ambiguity_margin": 1e9}}))
    probe2.finalize()
    pairs2 = label_pairs(probe2, tab, ctx)
    apply_review(pairs2)
    rec =[(p["gt"], (p["recovery"] or {}).get("delta")) for p in pairs2.values()
           if p.get("recovery")]
    wrong = [abs(d) for g_, d in rec if d is not None and g_ and
             ((g_ == "CONTINUE" and d < 0) or (g_ in ("SWAP", "SWITCH") and d > 0))]
    right = [abs(d) for g_, d in rec if d is not None and g_ and
             ((g_ == "CONTINUE" and d > 0) or (g_ in ("SWAP", "SWITCH") and d < 0))]
    margin = round(max(wrong) + 0.05, 3) if wrong else 0.30
    sel["recovery"] = {"pending_pairs": len(rec), "labelled": sum(1 for g_, _ in rec if g_),
                       "wrong_sign_abs_deltas": sorted(round(x, 4) for x in wrong),
                       "right_sign_abs_deltas": sorted(round(x, 4) for x in right),
                       "ambiguity_margin": margin,
                       "dev_pairs_recovered_at_margin": sum(1 for x in right if x >= margin),
                       "rule_fallback_used": not wrong}
    print("recovery", sel["recovery"])
    cfg["temporal"] = dict(cfg["temporal"], ambiguity_margin=margin)

    # ---- 4. lower-body association weight (zero false merges first, then IDF1)
    seg_managers = {tag: CAL.load_manager(tag)[0] for tag in CAL.DEV_TAGS}
    eps = CAL.episodes(CAL.DEV_TAGS)
    gt11 = json.load(open(GT_V11, encoding="utf-8")) if os.path.exists(GT_V11) else gt
    tab11 = BENCH.gt_table(gt11, m)
    keys = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "cross_team_merges",
            "id_switches", "fragmentation", "predicted_participants")
    grid = []
    for w in (0.0, 0.25, 0.5, 1.0):
        c = CAL.deep(cfg, {"association": {"lower_body_weight": w}})
        doc = m.fork(c).finalize()
        pred, parts, tls = BENCH.predictions_from_doc(doc, m)
        r = BENCH.metrics(pred, tab11, gt11, parts, tls)
        r1 = BENCH.metrics(pred, tab, gt, parts, tls)
        docs = {tag: mm.fork(c).finalize() for tag, mm in seg_managers.items()}
        sc, _rows = CAL.episode_scores(docs, eps)
        row = {"lower_body_weight": w, "dev_clip": {k: r[k] for k in keys},
               "dev_clip_against_frozen_v1": {k: r1[k] for k in keys},
               "dev_episodes": sc, "stats": {k: doc["stats"].get(k) for k in (
                   "encounter_decisions", "reanchored_lineages", "canonical_states",
                   "uncertainty_rate")}}
        grid.append(row)
        print(row)
    ok = [g_ for g_ in grid if g_["dev_clip"]["false_merges"] == 0
          and g_["dev_episodes"]["false_merges"] == 0]
    if not ok:
        fm = min(g_["dev_clip"]["false_merges"] + g_["dev_episodes"]["false_merges"]
                 for g_ in grid)
        ok = [g_ for g_ in grid if g_["dev_clip"]["false_merges"] +
              g_["dev_episodes"]["false_merges"] == fm]
        sel["lower_body_note"] = f"no weight reached zero dev false merges; minimum {fm} used"
    best = max(ok, key=lambda g_: ((g_["dev_clip"]["IDF1"] or 0.0),
                                   -g_["lower_body_weight"]))
    sel["lower_body_weight"] = {"grid": grid, "selected": best["lower_body_weight"]}
    sel["selected_config_delta"] = {
        "lower_body_encoder": {"min_sharpness": min_sharp},
        "swap": {"continue_threshold": tau_c, "swap_threshold": tau_s},
        "temporal": {"ambiguity_margin": margin},
        "association": {"lower_body_weight": best["lower_body_weight"]}}
    sel["seconds"] = round(time.time() - t_start, 1)
    json.dump(sel, open(os.path.join(OUT, "hardening_dev_selection.json"), "w"), indent=1,
              default=str)
    print("SELECTED", sel["selected_config_delta"])


if __name__ == "__main__":
    main()
