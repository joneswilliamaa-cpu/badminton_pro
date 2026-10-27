"""
Reproduce the three failing release gates (R01, R20, R21) with immutable references.

    python scripts/hybrid_gate_failure_audit.py

Writes outputs/hybrid_identity/gate_failures/gate_failures.json. Read-only: it re-runs the
resolver exactly as the gate evidence was produced (policy v4, `cfg_of("H_v4")` of the ablation,
no cue proposal applied) and adds, per failure, the frames, track segments, video sha256, the
MODEL-MADE label persons involved and the multi-cue evidence that existed (Qwen benchmark
index). Nothing here changes a gate: the gate definitions and statuses come from
src/identity/hybrid/readiness.py and the stored evidence; this explains them.

R01  H1: "AUTO precision >= 0.95 on every labelled clip with automatic observations"
R20  "clean-clip automatic coverage >= 0.90 x policy v2 (RL4)"
R21  "simulated confirmation recovers clean-clip coverage (>= 0.90 x policy v2 within the
     shipped budget) with no merge, wrong identity or poisoning"
All three are measured against MODEL-MADE labels on DEVELOPMENT clips; none is human-validated.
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

from src.identity.hybrid import resolver as R                           # noqa: E402

OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "gate_failures", "gate_failures.json")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


EV = _load("hybrid_multicue_eval")
ABL, HBM, PB, B5, B6, BENCH, TB = EV.ABL, EV.HBM, EV.PB, EV.B5, EV.B6, EV.BENCH, EV.TB
_SHA = {}


def video_sha(path):
    if path not in _SHA:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 22), b""):
                h.update(chunk)
        _SHA[path] = h.hexdigest()
    return _SHA[path]


def load_clip(name):
    meta = B5.CLIPS[name]
    m, _ = B6.load(name)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    res = R.HybridIdentityResolver(ABL.cfg_of("H_v4"), PB.HB.raw_section())
    base0 = res.finalize(m, [])
    doc = res.resolve(m, video_id=name, base0=base0)
    video = PB.B51.video_of(name)
    return {"m": m, "tab": tab, "doc": doc, "video": video, "video_sha256": video_sha(video),
            "fps": float(base0[1].fps or 30.0)}


def persons_in(tab, tid, a, b):
    c = collections.Counter(tab[(f, tid)][0] for f in range(a, b + 1)
                            if (f, tid) in tab and tab[(f, tid)][0])
    return dict(c.most_common(3))


def cue_sides(name, ev_id):
    p = EV.index_path(name, "qwen")
    if not os.path.exists(p):
        return None
    from src.identity.hybrid import config as HC
    from src.identity.hybrid.cues import fusion as F
    idx = json.load(open(p, encoding="utf-8"))
    return idx, F, HC


def r01():
    name = "upload_85833c4c32"
    bench = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity",
                                        "hybrid_benchmark.json"), encoding="utf-8"))
    d = bench["clips"][name]["results"]["D_hybrid_auto"]
    c = load_clip(name)
    split_person = [p for p, v in d["per_player"].items() if len(v["predicted_ids"]) > 1]
    segs = collections.defaultdict(list)
    for dec in c["doc"]["hybrid"]["decisions"]:
        if dec.get("player_id") and dec.get("state") == "AUTO_CONFIRMED":
            segs[dec["player_id"]].append({
                "identity_segment_id": dec["identity_segment_id"],
                "track_segment_id": dec["track_segment_id"],
                "frames": [dec["frame_start"], dec["frame_end"]],
                "label_persons": persons_in(c["tab"], dec["track_id"], dec["frame_start"],
                                            dec["frame_end"]),
                "rule": dec.get("rule")})
    cuts = sorted(int(x["frame"]) for x in c["doc"].get("camera_cuts") or [])
    ids = {pid for p in split_person for pid in d["per_player"][p]["predicted_ids"]}
    involved = {pid: segs.get(pid, []) for pid in sorted(ids)}
    spans = {pid: [min(s["frames"][0] for s in v), max(s["frames"][1] for s in v)]
             for pid, v in involved.items() if v}
    between = [f for f in cuts if spans and min(sp[1] for sp in spans.values()) <= f <=
               max(sp[0] for sp in spans.values())]
    return {"gate": "R01 (H1)", "clip": name, "video_sha256": c["video_sha256"],
            "metric": {"precision": d["scenarios"]["all"]["precision"],
                       "IDTP": d["IDTP"], "IDFP": d["IDFP"], "IDFN": d["IDFN"],
                       "false_merges": d["false_merges"], "false_splits": d["false_splits"],
                       "id_switches": d["id_switches"],
                       "cross_cut_false_splits": d["cross_cut_false_splits"]},
            "threshold": ">= 0.95",
            "mechanism": "a FALSE SPLIT, not a wrong-person merge: the labelled person "
                         f"{split_person} carries automatic identities {sorted(ids)}; under the "
                         "one-to-one identity mapping the second identity's observations count "
                         "as false positives (IDFP), so precision = IDTP / (IDTP + IDFP)",
            "split_person_label": split_person, "automatic_identities": involved,
            "camera_cuts_between": between,
            "printed_name_in_labels": {p: EV.printed_names(json.load(open(os.path.join(
                B5.GT_DIR, B5.CLIPS[name]["gt"]), encoding="utf-8"))).get(p)
                for p in split_person},
            "human_ground_truth": "NONE - labels are MODEL-MADE; whether the split is real is "
                                  "NOT EVALUATED on independent human ground truth"}


def crossing_audit(name):
    c = load_clip(name)
    hyb = c["doc"]["hybrid"]
    events = hyb.get("crossing_events") or []
    out = []
    idxp = EV.index_path(name, "qwen")
    sides = {}
    if os.path.exists(idxp):
        from src.identity.hybrid import config as HC
        from src.identity.hybrid.cues import fusion as F
        idx = json.load(open(idxp, encoding="utf-8"))
        cfg = HC.multi_cue_config({"enabled": True, "jersey_number": {"enabled": True},
                                   "player_name": {"enabled": True},
                                   "shoes": {"enabled": True}}, "benchmark")
        E = F.Evidence(idx, events, cfg)
        for ev in events:
            dd = F.event_decision(ev, E)
            sides[ev["event_id"]] = {"text_keys": dd["keys"], "status": dd["status"],
                                     "reasons": dd["reasons"]}
    for ev in events:
        f0, f1 = ev["frames"]
        lab = TB.label_category_event(c["tab"], ev)
        out.append({"event_id": ev["event_id"], "frames": [f0, f1],
                    "time_s": ev.get("time_s"), "tracks": ev["tracks"],
                    "track_segments": ev["track_segments"], "outcome": ev.get("outcome"),
                    "outcome_source": ev.get("outcome_source"), "same_half": ev.get("same_half"),
                    "both_continue": ev.get("both_continue"),
                    "model_made_label_category": lab,
                    "text_on_sides": sum(1 for k in (sides.get(ev["event_id"]) or {}).get(
                        "text_keys", {}).values() if k),
                    "cue_decision": sides.get(ev["event_id"])})
    return c, out


def r20():
    abl = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity", "resolution",
                                      "ablation.json"), encoding="utf-8"))
    seg = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity",
                                      "segment_regression.json"), encoding="utf-8"))
    clips = {}
    for name, rec in abl["clips"].items():
        arms = rec["arms"]
        v2 = (arms.get("H_v2") or {}).get("coverage")
        v4 = (arms.get("H_v4_evidence") or {}).get("coverage")
        if v2 is None or (arms.get("H_v2") or {}).get("false_merges") != 0:
            continue
        ratio = round(v4 / v2, 4) if v2 else None
        row = {"v2_coverage": v2, "v4_automatic_coverage": v4, "ratio": ratio,
               "passes_0_90": ratio is not None and ratio >= 0.9,
               "crossing_outcomes": arms["H_v4_evidence"].get("crossing_outcomes"),
               "affected_by_unverified_crossings": (seg["clips"].get(name) or {}).get(
                   "affected")}
        if ratio is not None and ratio < 0.9:
            c, evs = crossing_audit(name)
            row["video_sha256"] = c["video_sha256"]
            row["crossings"] = len(evs)
            row["crossings_by_text_sides"] = dict(collections.Counter(
                e["text_on_sides"] for e in evs))
            row["crossings_by_label_category"] = dict(collections.Counter(
                e["model_made_label_category"] for e in evs))
            row["crossing_examples"] = evs[:5]
        clips[name] = row
    return {"gate": "R20", "threshold": "ratio >= 0.90 on every clean clip", "clips": clips,
            "mechanism": "policy v4 withholds automatic identity after every unverified "
                         "crossing; no calibrated crossing model exists (R19 BLOCKED), so every "
                         "crossing is UNRESOLVED / NEEDS_USER_CONFIRMATION and the pieces after "
                         "it lose their automatic identity",
            "human_ground_truth": "NONE - coverage measured against MODEL-MADE labels"}


def r21():
    name = "upload_acde4ff912"
    abl = json.load(open(os.path.join(ROOT, "outputs", "hybrid_identity", "resolution",
                                      "ablation.json"), encoding="utf-8"))
    arms = abl["clips"][name]["arms"]
    c, evs = crossing_audit(name)
    n_frames = max(o.frame for obs in c["m"].tracks.values() for o in obs) + 1
    ev = evs[0] if evs else None
    ex = {}
    if ev:
        f0, f1 = ev["frames"]
        for X in ev["tracks"]:
            ex[str(X)] = {"before": persons_in(c["tab"], int(X), max(0, f0 - 45), f0 - 1),
                          "after": persons_in(c["tab"], int(X), f1 + 1, n_frames - 1)}
    idx = json.load(open(EV.index_path(name, "qwen"), encoding="utf-8")) \
        if os.path.exists(EV.index_path(name, "qwen")) else {"reads": []}
    names = [r for r in idx["reads"] if r["cue"] == "player_name" and r["state"] == "MEASURED"]
    nums = [r for r in idx["reads"] if r["cue"] == "jersey_number" and r["state"] == "MEASURED"]
    return {"gate": "R21", "clip": name, "video_sha256": c["video_sha256"],
            "clip_frames": n_frames, "fps": c["fps"],
            "v2_coverage": arms["H_v2"]["coverage"],
            "assisted_3_coverage": arms["H_v4_assisted_3"]["coverage"],
            "ratio": round(arms["H_v4_assisted_3"]["coverage"] / arms["H_v2"]["coverage"], 4),
            "questions_asked": (arms["H_v4_assisted_3"].get("questions") or {}),
            "event": ev, "frames_after_crossing": (n_frames - 1 - ev["frames"][1]) if ev else None,
            "model_made_label_persons": ex,
            "permitted_evidence": {"measured_name_reads": len(names),
                                   "measured_number_reads": len(nums),
                                   "name_read_frames": sorted({r["frame"] for r in names}),
                                   "roster": "none exists",
                                   "trial_item": "i19 (outputs/hybrid_identity_trial/"
                                                 "trial_manifest.json)"},
            "mechanism": "the crossing ends 12 frames before the clip does; the simulated user "
                         "answers from the model-made labels, which cannot tell the two people "
                         "apart around it (label category UNKNOWN), so it answers NOT_SURE and "
                         "the coverage after the crossing stays withheld",
            "human_ground_truth": "NONE - the simulated user is not a person; a real answer "
                                  "(trial item i19) or human GT is required"}


def main() -> int:
    res = {"measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "footage": "DEVELOPMENT", "R01": r01(), "R20": r20(), "R21": r21()}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    print(json.dumps({"R01": {k: res["R01"][k] for k in ("metric", "split_person_label",
                                                           "camera_cuts_between")},
                      "R20": {n: {k: v.get(k) for k in ("ratio", "crossings",
                                                         "crossings_by_text_sides")}
                              for n, v in res["R20"]["clips"].items()},
                      "R21": {k: res["R21"][k] for k in ("ratio", "frames_after_crossing",
                                                          "model_made_label_persons",
                                                          "permitted_evidence")}},
                     indent=1, default=str)[:4000])
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
