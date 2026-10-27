"""
Label-free calibration of crossing evidence, and its held-out check (policy v4).

    python scripts/hybrid_crossing_calibration.py

Pre-registered in outputs/hybrid_identity/resolution/PREREGISTRATION.json (written before this
ever ran); this script refuses to run if the evidence code no longer matches it.

For every benchmark clip (never the final test clip):
  1. the base resolution (the persistent stack) and a per-shot perspective size model;
  2. label-free CONTINUE anchors (crossing_evidence.label_free_anchors): teammates on the same
     half, inside one tracker segment each, far from any encounter / jump / cut / boundary;
  3. every real unverified crossing event (crossings.build_events).
Then, per fold (fit on some source videos, evaluate on the others):
  - the antisymmetric logistic weights and the threshold (pre-registered rule) on the FIT groups;
  - on the HELD-OUT groups: the mirrored false-SAME rate with its 95 % Clopper-Pearson bound,
    the SAME rate on true continuations, and the decisions on the real crossing events, scored
    against the MODEL-MADE labels where they exist (development evidence only).
Labels are read only for checks, never to fit.

Writes outputs/hybrid_identity/resolution/crossing_calibration.json and one model file per fold
(crossing_model_<fold>[_arm9].json); the shipped artifact is crossing_model_ALL.json.
"""
from __future__ import annotations

import collections
import hashlib
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                          # noqa: E402
from src.identity.hybrid import config as HC                            # noqa: E402
from src.identity.hybrid import crossing_evidence as CE                 # noqa: E402
from src.identity.hybrid import crossings as CX                         # noqa: E402
from src.identity.hybrid import resolver as R                           # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity", "resolution")
PREREG = os.path.join(OUT_DIR, "PREREGISTRATION.json")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HBM = _load("hybrid_identity_benchmark")
PB, B5, B6, BENCH = HBM.PB, HBM.B5, HBM.B6, HBM.BENCH


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest()


def top_person(tab, tid, frames):
    c = collections.Counter(tab[(fr, tid)][0] for fr in frames
                            if (fr, tid) in tab and tab[(fr, tid)][0])
    if not c:
        return None
    p, n = c.most_common(1)[0]
    return p if n / sum(c.values()) >= HBM.PURE else "MIXED"


def event_truth(tab, ev):
    a, b = ev["tracks"]
    w = ev["windows"]
    Ab, Aa = top_person(tab, a, w[str(a)]["before_frames"]), top_person(tab, a, w[str(a)]["after_frames"])
    Bb, Ba = top_person(tab, b, w[str(b)]["before_frames"]), top_person(tab, b, w[str(b)]["after_frames"])
    if None in (Ab, Aa, Bb, Ba) or "MIXED" in (Ab, Aa, Bb, Ba) or Ab == Bb:
        return "UNKNOWN", [Ab, Aa, Bb, Ba]
    if Ab == Aa and Bb == Ba:
        return "CONTINUE", [Ab, Aa, Bb, Ba]
    if Ab == Ba and Bb == Aa:
        return "SWAP", [Ab, Aa, Bb, Ba]
    return "OTHER", [Ab, Aa, Bb, Ba]


def clip_data(name, pre):
    m, _info = B6.load(name)
    hcfg = HBM.hybrid_cfg()
    res = R.HybridIdentityResolver(hcfg, PB.HB.raw_section())
    doc, f = res.finalize(m, [])
    size = CE.SizeModel(f.tracks)
    side_min = float(res.base_cfg["swap"]["court_side_min_distance_m"])
    anchors = CE.label_free_anchors(f, doc, size, PI.NET_Y, side_min)
    unv = hcfg["policy"]["segment_boundaries"]["unverified_reasons"]
    events = CX.build_events(doc, f, size, video_id=name, unverified=unv, net_y=PI.NET_Y,
                             side_min=side_min)
    rec = {"anchors": anchors, "events": events,
           "size_model_shots": len(size.fit), "frames": m.frames_ingested}
    meta = B5.CLIPS[name]
    if meta.get("gt") and meta["gt"] != "None" and name in PB.LABELLED:
        gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
        tab = BENCH.gt_table(gt, m)
        W, g = CE.PARAMS["window_frames"], CE.PARAMS["gap_frames"]
        checked = changed = 0
        for an in anchors:
            t = an["t"]
            for X in an["tracks"]:
                b = top_person(tab, X, range(t - g - W, t - g))
                a = top_person(tab, X, range(t + g + 1, t + g + W + 1))
                if b and a and "MIXED" not in (a, b):
                    checked += 1
                    changed += int(a != b)
                an.setdefault("labels", {})[str(X)] = [b, a]
        rec["anchor_truth"] = {"tracks_checked": checked, "person_changed": changed}
        for ev in events:
            ev["truth_model_made"], ev["truth_people"] = event_truth(tab, ev)
    return rec


def group_of(pre, name):
    return next(g for g, cl in pre["groups"].items() if name in cl)


def fit_fold(anchors, channels, pre):
    rows = [a["S"] for a in anchors]
    w, scales = CE.fit_weights(rows, channels, l2=pre["fit"]["l2"])
    model = CE.CrossingModel(w, scales, 0.0)
    zs = [model.z(r)[0] for r in rows if any(r.get(c) is not None for c in w)]
    thr = CE.choose_threshold(zs, pre["threshold_rule"]["alpha"],
                              pre["threshold_rule"]["alpha_upper_95"])
    return w, scales, thr, len(zs)


def evaluate(model, anchors, events, channels):
    zs = []
    for a in anchors:
        S = {c: v for c, v in a["S"].items() if c in channels}
        d = model.decide(S)
        if d["contributions"]:
            zs.append(d["z"])
    n = len(zs)
    t = model.threshold
    k = sum(1 for z in zs if z <= -t)              # mirror decided SAME: false merges
    same = sum(1 for z in zs if z >= t)            # true continuations resolved
    wrong_swap = sum(1 for z in zs if z <= -t)     # true continuations called a swap
    ev_out = collections.Counter()
    by_truth = collections.defaultdict(collections.Counter)
    for ev in events:
        d = CX.decide(ev, model, channels)
        ev_out[d["outcome"]] += 1
        by_truth[ev.get("truth_model_made", "UNLABELLED")][d["outcome"]] += 1
    return {"anchors_evaluable": n, "anchors_total": len(anchors),
            "mirrored_false_same": k, "false_same_rate": round(k / n, 6) if n else None,
            "false_same_upper_95": round(CE.clopper_pearson_upper(k, n), 6) if n else None,
            "continuations_resolved_same": same,
            "same_rate": round(same / n, 4) if n else None,
            "continuations_called_swap": wrong_swap,
            "events": dict(ev_out), "events_by_model_made_truth":
                {k2: dict(v) for k2, v in by_truth.items()}}


def channel_diagnostics(anchors, channels):
    out = {}
    for c in channels:
        v = [a["S"][c] for a in anchors if a["S"].get(c) is not None]
        out[c] = {"measured": len(v), "of": len(anchors),
                  "share_favouring_continue": round(sum(1 for x in v if x > 0) / len(v), 4)
                  if v else None}
    return out


def main() -> int:
    pre = json.load(open(PREREG, encoding="utf-8"))
    for p, h in pre["code"].items():
        assert sha(os.path.join(ROOT, p)) == h, f"{p} changed since the preregistration"
    assert pre["params"] == json.loads(json.dumps(CE.PARAMS)), "PARAMS changed since the preregistration"
    clips = [c for g in pre["groups"].values() for c in g]
    assert not set(clips) & set(pre["never_read"])
    data = {}
    for name in clips:
        t0 = time.perf_counter()
        print(name, flush=True)
        data[name] = clip_data(name, pre)
        d = data[name]
        print(f"  anchors {len(d['anchors'])}  events {len(d['events'])}  "
              f"truth-check {d.get('anchor_truth')}  {time.perf_counter() - t0:.1f}s", flush=True)
    out = {"schema": "hybrid_crossing_calibration/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "preregistration_sha256": sha(PREREG), "code_fingerprint": HC.code_fingerprint(),
           "evidence_version": CE.EVIDENCE_VERSION, "labels": "MODEL_MADE (checks only)",
           "clips": {}, "folds": {}}
    for name, d in data.items():
        out["clips"][name] = {
            "group": group_of(pre, name), "anchors": len(d["anchors"]),
            "events": len(d["events"]), "size_model_shots": d["size_model_shots"],
            "anchor_truth": d.get("anchor_truth"),
            "channels": channel_diagnostics(d["anchors"], CE.CHANNELS),
            "event_truth": dict(collections.Counter(e.get("truth_model_made", "UNLABELLED")
                                                    for e in d["events"]))}
    # the anchor truth check (pre-registered)
    chk = [d["anchor_truth"] for d in data.values() if d.get("anchor_truth")]
    n_chk = sum(c["tracks_checked"] for c in chk)
    n_chg = sum(c["person_changed"] for c in chk)
    out["anchor_truth_check"] = {"tracks_checked": n_chk, "person_changed": n_chg,
                                 "rate": round(n_chg / n_chk, 4) if n_chk else None,
                                 "pass": bool(n_chk) and n_chg / n_chk <= 0.02}
    arms = {"production": list(pre["channels"]["production"]),
            "arm9": list(pre["channels"]["arm9_benchmark_only"])}
    for fold, spec in pre["folds"].items():
        fit_clips = [c for g in spec["fit"] for c in pre["groups"][g]]
        ev_clips = [c for g in spec["evaluate"] for c in pre["groups"][g]]
        anchors = [a for c in fit_clips for a in data[c]["anchors"]]
        for arm, chans in arms.items():
            w, scales, thr, n = fit_fold(anchors, chans, pre)
            key = fold if arm == "production" else f"{fold}_arm9"
            rec = {"fit_groups": spec["fit"], "evaluate_groups": spec["evaluate"],
                   "channels": chans, "fit_anchors": len(anchors), "fit_evaluable": n,
                   "weights": w, "scales": scales, "threshold": thr}
            if thr.get("threshold") is not None:
                model = CE.CrossingModel(w, scales, thr["threshold"], {
                    "fold": key, "fit_groups": spec["fit"], "channels": chans,
                    "preregistration_sha256": sha(PREREG),
                    "evidence_version": CE.EVIDENCE_VERSION,
                    "benchmark_only": arm == "arm9"})
                rec["held_out"] = evaluate(model, [a for c in ev_clips for a in data[c]["anchors"]],
                                           [e for c in ev_clips for e in data[c]["events"]], chans)
                rec["held_out_per_clip"] = {c: evaluate(model, data[c]["anchors"],
                                                        data[c]["events"], chans)
                                            for c in ev_clips}
                path = os.path.join(OUT_DIR, f"crossing_model_{key}.json")
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump(model.to_dict(), fh, indent=1)
                rec["model_file"] = os.path.relpath(path, ROOT)
                rec["model_sha256"] = sha(path)
            out["folds"][key] = rec
            print(key, "weights", {k: round(v, 3) for k, v in w.items()}, "thr", thr,
                  "held-out", {k: v for k, v in (rec.get("held_out") or {}).items()
                               if k != "events_by_model_made_truth"}, flush=True)
    # the pre-registered enable conditions
    cond = {}
    for key in ("fold_COMP_heldout", "fold_ASHITH_ACDE_heldout"):
        h = out["folds"][key].get("held_out")
        if not h:
            cond[key] = {"pass": False, "why": "no threshold met the rule on the fit groups"}
            continue
        swaps_same = sum(v.get("SAME_IDENTITY", 0) for t, v in
                         h["events_by_model_made_truth"].items() if t == "SWAP")
        ok = (h["false_same_rate"] is not None and h["false_same_rate"] <= 0.01 and
              h["false_same_upper_95"] <= 0.03 and swaps_same == 0)
        cond[key] = {"pass": ok, "false_same_rate": h["false_same_rate"],
                     "false_same_upper_95": h["false_same_upper_95"],
                     "model_labelled_swaps_decided_same": swaps_same}
    cond["anchor_truth_check"] = out["anchor_truth_check"]["pass"]
    out["enable_conditions"] = cond
    out["evidence_resolution_enabled"] = all(
        (v["pass"] if isinstance(v, dict) else v) for v in cond.values())
    path = os.path.join(OUT_DIR, "crossing_calibration.json")
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(out, fh, indent=1, default=str)
    print("enable conditions", json.dumps(cond), "->", out["evidence_resolution_enabled"])
    print("written", path)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
