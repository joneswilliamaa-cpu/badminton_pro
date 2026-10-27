"""
F-V5-1 FAILURE TRACE: replays the FROZEN V5 resolver (mode v5, unchanged) on one clip and
records everything the cross-cut decisions were made from.

    python scripts/player_identity_v5_1_failure_trace.py --clip heldout_compilation_560

Nothing in V5 is modified: a subclass of CrossCutResolver records, at the moment of each joint
assignment (before that batch commits anything to a gallery):
    - the camera cut that opened the scene, the batch's chains and their labelled persons
    - every persistent player, the labelled persons behind the chains it already holds, and
      the chains that wrote its gallery
    - the FULL candidate matrix: every chain x every player, score, every component, and the
      infeasibility reason where there is one
    - the joint assignment, its total, and for each pair the best total with that pair forbidden
    - per-window evidence: the chain's score against each feasible player over consecutive
      30-frame windows of its own real frames (what a multi-frame confirmation would see)
and, after the run, every gallery write in order and the RIGHT / WRONG verdict of every
cross-cut confirmation (the judge of player_identity_v5_calibrate.py).

The resolution produced here must equal the stored V5 benchmark resolution (checked).
Labels are model-made. This is a diagnosis, not a tuning run: no threshold is fitted here.
Writes outputs/player_identity_benchmark/v5_1_failure_trace_<clip>.json
"""
from __future__ import annotations

import argparse
import collections
import importlib.util
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v5 as V5                 # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B5 = _load("player_identity_v5_benchmark")
CALV5 = _load("player_identity_v5_calibrate")
VB, HB, BENCH = B5.VB, B5.HB, B5.BENCH
WINDOW = 30


def profile_range(r, chain, lo, hi):
    """V5's profile() over the chain's real frames with index lo..hi-1 (same gates)."""
    sub = chain.real[lo:hi]
    if not sub:
        return None
    frames = {o.frame for o in sub}
    need = int(r.m.cfg["swap"]["min_samples"])
    minq = float(r.gc["min_quality"])
    allowed = set()
    for t in chain.tracklets:
        allowed |= {o.frame for o in r.m._gallery_obs(t) if o.real}
    obs = [o for o in sub if o.frame in allowed and o.h >= minq]
    out = {"frames": len(frames)}
    es = [o.app for o in obs if o.app is not None] if r.m.cfg["appearance"] else []
    if len(es) >= need:
        out["appearance"] = PI._mean_unit(es)
    if r.m.cfg["lower_body"]:
        for ch in PI.LOWER_CHANNELS:
            es = [o.low[ch] for o in obs if o.low and o.low.get(ch) is not None]
            if len(es) >= need:
                out[ch] = PI._mean_unit(es)
    if r.m.cfg["pose"]:
        vs = [o.pose_vec for o in obs if o.pose_vec is not None]
        if len(vs) >= r.m.cfg["pose_evidence"]["min_frames"]:
            out["pose"] = np.median(np.stack(vs), axis=0)
    ys = [o.court[1] for o in obs if o.court is not None]
    out["half"] = None if not ys else ("NEAR" if float(np.median(ys)) >= PI.NET_Y else "FAR")
    xs = [o.court[0] for o in obs if o.court is not None]
    out["court_xy_median"] = ([round(float(np.median(xs)), 2), round(float(np.median(ys)), 2)]
                              if xs else None)
    return out


class Trace(V5.CrossCutResolver):
    LOG: list = []
    COMMITS: list = []

    def assign_scene(self, rows, profs):
        P = list(self.players)
        phase = "temporal_recovery" if any(c.decision is not None for c in rows) else "batch"
        bounds = V5._scene_bounds(self.m)
        sc = rows[0].scene
        snap = {
            "phase": phase, "scene": sc,
            "cut_frame": bounds[sc - 1] if sc > 0 else None,
            "players": [{"pid": p.pid, "chains": [c.id for c in p.chains],
                         "gallery_chains": list(getattr(p, "_gal_chains", [])),
                         "last_t": p.last_t, "last_frame": p.last_frame,
                         "last_half": p.last_half,
                         "gallery_samples": {k: len(v) for k, v in p.gallery.samples.items()},
                         "pose_samples": len(p.gallery.pose)} for p in P],
            "rows": [{"chain": c.id, "start": c.start, "end": c.end, "real": len(c.real),
                      "t0": c.t0, "v4_identity": c.legacy_pid, "cls": c.cls,
                      "v4_uncertain": c.v4_uncertain,
                      "tracklets": [[t.track_id, t.start, t.end] for t in c.tracklets],
                      "half": profs[c.id].get("half"),
                      "channels": [k for k in ("appearance",) + PI.LOWER_CHANNELS +
                                   ("pose", "reid") if profs[c.id].get(k) is not None]}
                     for c in rows],
            "matrix": [[self._score(c, profs[c.id], p) for p in P] for c in rows],
            # per-channel raw similarity (gallery top-3 and gallery centroid), every pair:
            # what the lower-body MEAN hides
            "channels": [[{ch: {"top3": (None if profs[c.id].get(ch) is None
                                         or not p.gallery.has(ch) else
                                         p.gallery.similarity(ch, profs[c.id][ch], c.t0)),
                                "centroid": (None if profs[c.id].get(ch) is None
                                             or p.gallery.centroid(ch, c.t0) is None else
                                             PI._cos01(profs[c.id][ch],
                                                       p.gallery.centroid(ch, c.t0)))}
                           for ch in ("appearance",) + PI.LOWER_CHANNELS}
                          for p in P] for c in rows],
            # how far apart the players' own galleries are, per channel (centroid cosine)
            "player_separation": {f"{a.pid}|{b.pid}": {
                ch: (None if a.gallery.centroid(ch, rows[0].t0) is None
                     or b.gallery.centroid(ch, rows[0].t0) is None else
                     PI._cos01(a.gallery.centroid(ch, rows[0].t0),
                               b.gallery.centroid(ch, rows[0].t0)))
                for ch in ("appearance",) + PI.LOWER_CHANNELS}
                for i, a in enumerate(P) for b in P[i + 1:]},
        }
        # per-window evidence against each player (gallery state of THIS moment)
        win = []
        for c in rows:
            per = []
            for lo in range(0, len(c.real), WINDOW):
                pr = profile_range(self, c, lo, lo + WINDOW)
                if pr is None or pr["frames"] < 10:
                    continue
                row = {"frames": [c.real[lo].frame, c.real[min(lo + WINDOW, len(c.real)) - 1]
                                  .frame], "court_xy": pr.get("court_xy_median"), "scores": {}}
                for p in P:
                    s = self._score(c, pr, p)
                    row["scores"][p.pid] = (None if not s["feasible"] else {
                        "score": s.get("score"),
                        "appearance_type": {k: s["components"][k]["value"]
                                            for k in V5.APPEARANCE_TYPE
                                            if s["components"][k]["state"] == V5.MEASURED},
                        "pose": s["components"]["pose"]["value"]})
                per.append(row)
            win.append(per)
        snap["windows"] = win
        out = super().assign_scene(rows, profs)
        snap["result"] = out
        Trace.LOG.append(snap)
        return out

    def _commit(self, c, p, prof, conf, confirm_at):
        super()._commit(c, p, prof, conf, confirm_at)
        Trace.COMMITS.append({"chain": c.id, "player": p.pid, "conf": conf,
                              "decision": c.decision, "t0": c.t0, "start": c.start,
                              "end": c.end,
                              "tracklets": [[t.track_id, t.start, t.end] for t in c.tracklets],
                              "gallery_updated": c.record.get("gallery_updated")})
        if c.record.get("gallery_updated"):
            p._gal_chains = getattr(p, "_gal_chains", []) + [c.id]


def chain_persons(m, tab, rows_tracklets):
    cnt = collections.Counter()
    for tid, s, e in rows_tracklets:
        for o in m.tracks.get(tid, []):
            if o.real and s <= o.frame <= e:
                v = tab.get((o.frame, tid))
                if v and v[2] == "PERSON":
                    cnt[v[0]] += 1
    return cnt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clip", default="heldout_compilation_560")
    a = ap.parse_args()
    meta = B5.CLIPS[a.clip]
    m, load = VB.load_clip(a.clip)
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    team = {p: v.get("team") for p, v in gt["persons"].items()}
    cfg = B5.configs()["V5"]
    V5.CrossCutResolver, orig = Trace, V5.CrossCutResolver
    try:
        doc = m.fork(cfg).finalize()
    finally:
        V5.CrossCutResolver = orig
    # ---- the replay must be the benchmark's resolution
    stored = json.load(open(os.path.join(B5.OUT, f"{a.clip}_V5BENCH_V5_resolution.json"),
                            encoding="utf-8"))
    key = lambda d: [(e["track_id"], e["start_frame"], e["end_frame"], e["player_id"])
                     for e in d["track_map"]]
    same = key(doc) == key(stored)
    verdicts = CALV5.judge(doc, m, tab)
    vmap = {v["chain"]: v for v in verdicts}
    # ---- persons behind chains and players
    persons = {}
    for s in Trace.LOG:
        for r in s["rows"]:
            persons[r["chain"]] = chain_persons(m, tab, r["tracklets"])
    for c in Trace.COMMITS:                   # founding chains are never in a joint assignment
        persons.setdefault(c["chain"], chain_persons(m, tab, c["tracklets"]))
    for c in Trace.COMMITS:
        pc = persons.get(c["chain"]) or {}
        c["persons"] = dict(pc)
        c["person"] = max(pc, key=pc.get) if pc else None
    for s in Trace.LOG:
        for r in s["rows"]:
            pc = persons[r["chain"]]
            r["persons"] = dict(pc)
            r["person"] = pc.most_common(1)[0][0] if pc else None
            r["team"] = team.get(r["person"])
            r["verdict"] = (vmap.get(r["chain"]) or {}).get("verdict")
        for p in s["players"]:
            cnt = collections.Counter()
            for cid in p["chains"]:
                cnt.update(persons.get(cid) or {})
            p["persons"] = dict(cnt)
            p["person"] = cnt.most_common(1)[0][0] if cnt else None
            p["team"] = team.get(p["person"])
            gcnt = collections.Counter()
            for cid in p["gallery_chains"]:
                gcnt.update(persons.get(cid) or {})
            p["gallery_persons"] = dict(gcnt)
    out = {"clip": a.clip, "labels": meta["gt"], "labels_status": "MODEL_MADE",
           "replay_equals_stored_v5_resolution": same,
           "camera_cuts": doc.get("camera_cuts"),
           "verdicts": verdicts, "assignments": Trace.LOG, "commits": Trace.COMMITS,
           "teams": team}
    path = os.path.join(B5.OUT, f"v5_1_failure_trace_{a.clip}.json")
    json.dump(out, open(path, "w", encoding="utf-8"), indent=1, default=str)
    print("replay == stored V5 resolution:", same)
    print("verdicts:", collections.Counter(v["verdict"] for v in verdicts))
    print("written", path)


if __name__ == "__main__":
    main()
