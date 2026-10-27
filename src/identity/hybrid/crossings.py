"""
Crossing events: one first-class record per ambiguous crossing (policy v4).

An event is a crossing V4 kept WITHOUT verification (an IDENTITY_UNCERTAIN interval whose own pair
verdict is unverified) between two tracks, clustered over every such V4 group of the same pair
whose frames overlap. It carries:

    the video and frame / time range; the two tracks, their tracker segments and (later) the
    identity segments around it; the evidence windows before and after on both tracks;
    the two hypotheses (CONTINUE: nobody changed; SWAP: the two people exchanged tracks) with
    every channel's statistic, measured or missing; court sides; the model's decision, its
    reason, whether a person can resolve it, and (later) the user's verdict and its provenance.

Decisions:
    SAME_IDENTITY          evidence decisive for CONTINUE (z >= t*): no identity boundary
    DIFFERENT_IDENTITIES   evidence decisive for SWAP (z <= -t*): a boundary, and the pieces after
                           it are candidates of the partner's identity (never assigned silently)
    UNRESOLVED             not evaluable, or not decisive: a boundary (policy v3 behaviour)
    NEEDS_USER_CONFIRMATION  UNRESOLVED and askable: both tracks continue and every window has
                           frames a person can look at

The event id is a pure function of the video, the pair and the clustered crossing frames, so a
user's verdict stays bound to exactly the frames it was given about (crossing_ref()).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from src.identity.hybrid import crossing_evidence as CE

SAME, DIFFERENT, UNRESOLVED, NEEDS_USER = ("SAME_IDENTITY", "DIFFERENT_IDENTITIES",
                                           "UNRESOLVED", "NEEDS_USER_CONFIRMATION")
OUTCOMES = (SAME, DIFFERENT, UNRESOLVED, NEEDS_USER)
VERDICT_SAME, VERDICT_CHANGED = "SAME", "CHANGED"


def _sha(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def crossing_ref(ev: Dict[str, Any]) -> Dict[str, Any]:
    """The immutable reference a verdict is bound to: the pair, the crossing frames and the
    exact evidence windows shown."""
    return {"event_id": ev["event_id"], "tracks": ev["tracks"], "frames": ev["frames"],
            "windows": ev["windows"]}


def ref_digest(ev: Dict[str, Any]) -> str:
    return _sha(crossing_ref(ev))[:16]


def build_events(doc: Dict[str, Any], f, size: CE.SizeModel, *, video_id: str,
                 unverified: Sequence[str], net_y: float, side_min: float,
                 params: Dict[str, Any] = CE.PARAMS) -> List[Dict[str, Any]]:
    """Every unverified crossing pair of the base resolution, clustered, with its evidence."""
    unverified = set(unverified)
    W, g, ctx = int(params["window_frames"]), int(params["gap_frames"]), int(params["window_frames"])
    groups = {x["id"]: x for x in list(doc.get("encounters") or []) +
              list(doc.get("v4_crossings") or []) if x.get("id")}
    rows_by_track: Dict[int, List[dict]] = {}
    for e in doc["track_map"]:
        rows_by_track.setdefault(e["track_id"], []).append(e)
    for v in rows_by_track.values():
        v.sort(key=lambda e: e["start_frame"])

    def row_at(tid, fr):
        return next((e for e in rows_by_track.get(tid, ())
                     if e["start_frame"] <= fr <= e["end_frame"]), None)

    def why_of(gr, a, b):
        pv = gr.get("v4_pairs") or {}
        return ((pv.get(f"{a}-{b}") or pv.get(f"{b}-{a}")) or {}).get("why")

    # unverified (pair, group) occurrences, from the rows' own intervals
    occ: Dict[Tuple[int, int], List[dict]] = {}
    for e in doc["track_map"]:
        if e.get("canonical_state") == "OFF_COURT_PERSON":
            continue
        me = e["track_id"]
        for iv in e.get("intervals") or []:
            if iv.get("state") != "IDENTITY_UNCERTAIN":
                continue
            if not set(str(iv.get("reason") or "").split("|")) & unverified:
                continue
            gr = groups.get(iv.get("group")) or {}
            for pr in gr.get("pairs") or []:
                if me not in pr:
                    continue
                p = pr[0] if pr[1] == me else pr[1]
                w = why_of(gr, me, p)
                if w is not None and w not in unverified:
                    continue
                key = (min(me, p), max(me, p))
                occ.setdefault(key, []).append(gr)
    # every unverified crossing frame range of a track, for window bounds
    busy: Dict[int, List[Tuple[int, int]]] = {}
    for (a, b), grs in occ.items():
        for gr in grs:
            for tid in (a, b):
                busy.setdefault(tid, []).append((int(gr["f0"]), int(gr["f1"])))
    jumps: Dict[int, List[int]] = {}
    for j in doc.get("kinematic_jumps") or []:
        jumps.setdefault(j["track_id"], []).append(int(j["frame"]))
    tracks = {tid: [o for o in obs if o.real] for tid, obs in f.tracks.items()}
    fps = float(f.fps or 30.0)

    events: List[Dict[str, Any]] = []
    for (a, b), grs in sorted(occ.items()):
        uniq = sorted({gr["id"]: gr for gr in grs}.values(), key=lambda gr: (gr["f0"], gr["f1"]))
        clusters: List[List[dict]] = []
        for gr in uniq:
            if clusters and int(gr["f0"]) <= max(int(x["f1"]) for x in clusters[-1]) + 2 * g:
                clusters[-1].append(gr)
            else:
                clusters.append([gr])
        for cl in clusters:
            f0 = min(int(x["f0"]) for x in cl)
            f1 = max(int(x["f1"]) for x in cl)
            ids = [x["id"] for x in cl]
            ev: Dict[str, Any] = {
                "event_id": f"X{a}-{b}@{f0}-{f1}", "video_id": video_id,
                "evidence_version": CE.EVIDENCE_VERSION, "tracks": [a, b], "groups": ids,
                "frames": [f0, f1], "time_s": [round(f0 / fps, 3), round(f1 / fps, 3)],
                "v4": {x["id"]: {k: v for k, v in ((x.get("v4_pairs") or {}).get(f"{a}-{b}") or
                                                   (x.get("v4_pairs") or {}).get(f"{b}-{a}") or
                                                   {}).items()
                                 if k in ("verdict", "why", "uncertain", "delta", "channels",
                                          "evidence_frames")} for x in cl},
            }
            segs, wins, feats, ok = {}, {}, {}, True
            for X in (a, b):
                rb, ra = row_at(X, f0 - 1) or row_at(X, f0), row_at(X, f1 + 1) or row_at(X, f1)
                segs[str(X)] = {"before": rb and rb["segment_id"], "after": ra and ra["segment_id"]}
                if rb is None or ra is None or rb["segment_id"] != ra["segment_id"]:
                    ok = False                       # the track does not continue through it
                lo_seg = rb["start_frame"] if rb else f0
                hi_seg = ra["end_frame"] if ra else f1
                prev = max([e1 for s0, e1 in busy.get(X, ()) if e1 < f0] +
                           [j - 1 for j in jumps.get(X, ()) if j <= f0] + [lo_seg - 1])
                nxt = min([s0 for s0, e1 in busy.get(X, ()) if s0 > f1] +
                          [j for j in jumps.get(X, ()) if j > f1] + [hi_seg + 1])
                shot = f._shot_of(f0)
                b_lo, b_hi = max(prev + 1, f0 - g - W), f0 - g - 1
                a_lo, a_hi = f1 + g + 1, min(nxt - 1, f1 + g + W)
                ob = [o for o in tracks.get(X, ()) if b_lo <= o.frame <= b_hi and
                      f._shot_of(o.frame) == shot]
                oa = [o for o in tracks.get(X, ()) if a_lo <= o.frame <= a_hi and
                      f._shot_of(o.frame) == shot]
                wins[str(X)] = {"before": [b_lo, b_hi], "after": [a_lo, a_hi],
                                "before_frames": [o.frame for o in ob],
                                "after_frames": [o.frame for o in oa]}
                feats[(X, "b")] = CE.window_features(ob, size, "before", params)
                feats[(X, "a")] = CE.window_features(oa, size, "after", params)
            ev["track_segments"] = segs
            ev["windows"] = wins
            ev["both_continue"] = ok
            ev["sides"] = {str(X): _side(tracks.get(X, ()), f0, f1, ctx, net_y, side_min)
                           for X in (a, b)}
            ev["same_half"] = (None if None in ev["sides"].values() else
                               ev["sides"][str(a)] == ev["sides"][str(b)])
            S = (CE.crossing_statistic(feats[(a, "b")], feats[(a, "a")], feats[(b, "b")],
                                       feats[(b, "a")], params) if ok else
                 {c: None for c in CE.CHANNELS})
            ev["statistic"] = S
            ev["samples"] = {c: min(feats[(X, s)].get(c + "_n", 0) for X in (a, b)
                                    for s in ("b", "a"))
                             for c in ("appearance", "shorts", "shins", "shoes", "pose", "size",
                                       "torso", "reid_benchmark")}
            ev["evidence"] = {c: ("MEASURED" if S.get(c) is not None else "MISSING")
                              for c in CE.CHANNELS}
            ev["hypotheses"] = {
                "CONTINUE": {"meaning": "nobody changed: each track kept its person"},
                "SWAP": {"meaning": "the two people exchanged tracks at the crossing"}}
            events.append(ev)
    return events


def _side(obs, f0, f1, ctx, net_y, side_min) -> Optional[str]:
    for lo, hi in ((f0, f1), (f0 - ctx, f1 + ctx)):
        ys = [o.court[1] for o in obs if lo <= o.frame <= hi and o.court is not None]
        if len(ys) >= 3:
            y = float(np.median(ys))
            return None if abs(y - net_y) < side_min else ("near" if y >= net_y else "far")
    return None


def decide(ev: Dict[str, Any], model: Optional[CE.CrossingModel],
           channels: Sequence[str]) -> Dict[str, Any]:
    """The evidence decision of one event (no user verdict here). An unresolved event is
    NEEDS_USER_CONFIRMATION when a person can judge it: both tracks continue and every
    window has frames to show."""
    askable = bool(ev.get("both_continue")) and all(
        ev["windows"][str(X)][k] for X in ev["tracks"] for k in ("before_frames", "after_frames"))
    if not ev.get("both_continue"):
        out = {"outcome": UNRESOLVED, "reason": "A_TRACK_DOES_NOT_CONTINUE", "z": None}
    elif model is None:
        out = {"outcome": UNRESOLVED, "reason": "NO_CALIBRATED_MODEL", "z": None}
    else:
        S = {c: v for c, v in ev["statistic"].items() if c in channels}
        d = model.decide(S)
        if d["outcome"] == "UNRESOLVED":
            reason = "NOT_EVALUABLE" if not d["contributions"] else "EVIDENCE_NOT_DECISIVE"
        else:
            reason = "EVIDENCE_DECISIVE"
        out = dict(d, reason=reason)
    out["askable"] = askable
    if out["outcome"] == UNRESOLVED and askable:
        out["outcome"] = NEEDS_USER
    return out
