"""
Can any available signal see an identity change INSIDE one raw tracker track?

    python scripts/player_identity_purity_probe.py
    python scripts/player_identity_purity_probe.py --clips heldout_compilation_560
    python scripts/player_identity_purity_probe.py --window 8 --tolerance 5

WHY THIS EXISTS
    F-V6-1: ByteTrack track 33 of `heldout_compilation_560` is NAVEEN for frames 20373-20768
    and VISHWANATHAN for 20770-20945. V4's purity pass did not split it, so cross-cut chain
    C15.P63 contained two men, and one correct jersey read named the whole chain. Two wrong
    same-team links followed.

    The production brief asks for a TrackPurityAnalyzer with change-point detection. Before
    writing one, this probe measures what a change-point detector could actually SEE at those
    boundaries, using only evidence that already exists on `Obs`. A detector designed without
    this measurement would be a guess, and a threshold fitted to one incident afterwards would
    fit the incident rather than the problem.

WHAT IT MEASURES
    The labels record a raw track as a sequence of (track, frame-range, person) segments, so a
    labelled identity change is an ADJACENT PAIR of segments of one track naming different
    people. Every change is bracketed by unlabelled frames - during the swap itself the
    annotator could not say who the box was - so a positive cannot be defined from
    consecutive labelled observations. It is defined from the segment boundary.

    POSITIVE  one per labelled change: the candidate boundary nearest that change's frame,
              required to be within `--tolerance` frames of it
    NEGATIVE  a candidate boundary at least `--margin` frames from EVERY labelled change,
              whose labelled window each side names one person, the same person
    EXCLUDED  everything else: a candidate in the grey zone between the two, or a window with
              no labelled observation. An unscorable candidate is never counted as a negative;
              that would inflate every separation figure in this file.

    Windows are formed from LABELLED real observations only, skipping unlabelled ones rather
    than failing on them - otherwise every window straddling a swap's unlabelled gap would be
    discarded and no positive would ever be scorable.

OUTPUT
    outputs/player_identity_benchmark/purity_probe.json
      per clip: the labelled change points found, and per signal the positive / negative
      distributions, rank AUC, and the best single threshold with its precision and recall.

    AUC here is descriptive, not a claim: the positives are few (a handful of real tracker
    swaps per clip) and the labels are model-made. A signal that separates these cases is
    worth building on; one that does not cannot be rescued by a threshold.
"""
from __future__ import annotations

import argparse
import importlib.util
import io
import json
import math
import os
import sys
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                       # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark", "purity_probe.json")


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B6 = _load("player_identity_v6_common")
B5, VB, BENCH = B6.B5, B6.VB, B6.BENCH
GT_DIR = B5.GT_DIR

# the two development clips carry the known swaps; the rest measure false positives
DEV = ["heldout_compilation_560", "upload_85833c4c32"]
REST = ["heldout_ashith_1000", "video5_s0", "upload_acde4ff912", "upload_0e46ae10d1"]

LOWER = PI.LOWER_CHANNELS
# A signal's DIRECTION: "low" = a small value means a change (similarities), "high" = a large
# value means a change (distances and jumps). Recorded so the AUC is computed consistently.
SIGNALS = {
    "app_cos": "low", "shorts_cos": "low", "shins_cos": "low", "shoes_cos": "low",
    "low_cos": "low", "pose_dist": "high", "h_ratio_dev": "high", "jump_h": "high",
    "court_jump_m": "high", "gap_frames": "high", "coverage_max": "high",
    "facing_flip": "high",
}


def _mean_unit(es):
    return PI._mean_unit(es) if es else None


def _cos(a, b) -> Optional[float]:
    return PI._cos01(a, b) if a is not None and b is not None else None


def _window_profile(obs: List[Any]) -> Dict[str, Any]:
    """Per-channel aggregate of one window, exactly the channels `Obs` already carries."""
    out: Dict[str, Any] = {}
    es = [o.app for o in obs if o.app is not None]
    out["app"] = _mean_unit(es)
    out["n_app"] = len(es)
    for ch in LOWER:
        out[ch] = _mean_unit([o.low[ch] for o in obs if o.low and o.low.get(ch) is not None])
    vs = [o.pose_vec for o in obs if o.pose_vec is not None]
    out["pose"] = np.median(np.stack(vs), axis=0) if vs else None
    hs = [o.h for o in obs]
    out["h"] = float(np.median(hs)) if hs else None
    fac = Counter(o.facing for o in obs if o.facing)
    out["facing"] = fac.most_common(1)[0][0] if fac else None
    return out


def _features(left: List[Any], right: List[Any], a, b, coverage) -> Dict[str, Any]:
    """Discontinuity features for the boundary between `left` and `right`."""
    L, R = _window_profile(left), _window_profile(right)
    f: Dict[str, Any] = {}
    f["app_cos"] = _cos(L["app"], R["app"])
    f["n_app_min"] = min(L["n_app"], R["n_app"])
    sims = []
    for ch in LOWER:
        v = _cos(L[ch], R[ch])
        f[f"{ch}_cos"] = v
        if v is not None:
            sims.append(v)
    f["low_cos"] = float(np.mean(sims)) if sims else None
    f["pose_dist"] = (float(np.mean(np.abs(L["pose"] - R["pose"])))
                      if L["pose"] is not None and R["pose"] is not None else None)
    f["h_ratio_dev"] = (abs(math.log(max(1e-6, R["h"] / L["h"])))
                        if L["h"] and R["h"] else None)
    f["jump_h"] = (math.hypot(b.foot_img[0] - a.foot_img[0], b.foot_img[1] - a.foot_img[1])
                   / ((a.h + b.h) / 2.0))
    f["court_jump_m"] = (math.hypot(b.court[0] - a.court[0], b.court[1] - a.court[1])
                         if a.court is not None and b.court is not None else None)
    f["gap_frames"] = float(b.frame - a.frame)
    f["coverage_max"] = coverage
    f["facing_flip"] = (None if L["facing"] is None or R["facing"] is None
                        else float(L["facing"] != R["facing"]))
    f["n_app_left"], f["n_app_right"] = L["n_app"], R["n_app"]
    return f


def _auc(pos: List[float], neg: List[float], direction: str) -> Optional[float]:
    """Rank AUC of "this value indicates a change". Ties count a half."""
    if not pos or not neg:
        return None
    s = -1.0 if direction == "low" else 1.0
    p = [s * v for v in pos]
    n = [s * v for v in neg]
    wins = sum((1.0 if a > b else 0.5 if a == b else 0.0) for a in p for b in n)
    return round(wins / (len(p) * len(n)), 4)


VOTE_CHANNELS = ("app_cos", "shorts_cos", "shins_cos", "shoes_cos")


def detector_sweep(rows: List[dict], changes: List[dict], tol: int,
                   thresholds=(0.60, 0.70, 0.75, 0.80, 0.85),
                   votes=(1, 2, 3)) -> List[dict]:
    """What a real change-point detector would do to this clip.

    A per-boundary precision figure is misleading: adjacent candidates share most of their
    windows, so one genuine discontinuity fires a RUN of neighbouring candidates. A detector
    cuts a track once per run, not once per candidate. This counts the operational quantities
    section 8 of the brief asks for - splits made, real changes found, spurious splits - by
    collapsing each maximal run of firing candidates in one track into a single split.

    A channel with no sample does NOT vote (it is missing evidence, not a vote against a
    change), and a candidate with fewer than `min_channels` measured channels cannot fire at
    all: an unreadable pair of windows must not become a split.
    """
    by_track: Dict[int, List[dict]] = defaultdict(list)
    for r in rows:
        by_track[r["track_id"]].append(r)
    for v in by_track.values():
        v.sort(key=lambda r: r["frame"])
    out = []
    for thr in thresholds:
        for need in votes:
            splits = []                      # (track, first_frame, last_frame)
            for tid, rs in by_track.items():
                run: List[dict] = []
                for r in rs:
                    measured = [r[c] for c in VOTE_CHANNELS if r.get(c) is not None]
                    nvote = sum(1 for c in VOTE_CHANNELS
                                if r.get(c) is not None and r[c] <= thr)
                    fires = len(measured) >= 2 and nvote >= need
                    if fires:
                        run.append(r)
                    elif run:
                        splits.append((tid, run[0]["frame"], run[-1]["frame"]))
                        run = []
                if run:
                    splits.append((tid, run[0]["frame"], run[-1]["frame"]))
            found, matched = [], set()
            for c in changes:
                hit = next((s for s in splits if s[0] == c["track_id"]
                            and s[1] - tol <= c["frame"] <= s[2] + tol), None)
                if hit is not None:
                    found.append(c)
                    matched.add(hit)
            spurious = [s for s in splits if s not in matched]
            out.append({
                "channel_threshold": thr, "votes_required": need,
                "splits_made": len(splits),
                "real_changes": len(changes),
                "real_changes_found": len(found),
                "recall": round(len(found) / len(changes), 4) if changes else None,
                "spurious_splits": len(spurious),
                "precision": round(len(matched) / len(splits), 4) if splits else None,
                "missed_same_team": sum(1 for c in changes if c not in found
                                        and c.get("same_team")),
            })
    return out


def _best_threshold(pos: List[float], neg: List[float], direction: str) -> Optional[dict]:
    """The single threshold with the best F1, reported with its precision and recall."""
    if not pos or not neg:
        return None
    best = None
    for thr in sorted(set(pos) | set(neg)):
        if direction == "low":
            tp = sum(v <= thr for v in pos)
            fp = sum(v <= thr for v in neg)
        else:
            tp = sum(v >= thr for v in pos)
            fp = sum(v >= thr for v in neg)
        if not tp:
            continue
        prec, rec = tp / (tp + fp), tp / len(pos)
        f1 = 2 * prec * rec / (prec + rec)
        if best is None or f1 > best["f1"]:
            best = {"threshold": round(float(thr), 4), "precision": round(prec, 4),
                    "recall": round(rec, 4), "f1": round(f1, 4),
                    "true_positives": int(tp), "false_positives": int(fp),
                    "positives": len(pos), "negatives": len(neg)}
    return best


def probe_clip(name: str, window: int, tol: int, margin: int, wframes: int = 0) -> dict:
    t0 = time.perf_counter()
    meta = B5.CLIPS[name]
    m, info = VB.load_clip(name)
    tab: Dict[tuple, tuple] = {}
    teams: Dict[str, Any] = {}
    if meta.get("gt"):
        with io.open(os.path.join(GT_DIR, meta["gt"]), encoding="utf-8") as fh:
            gt = json.load(fh)
        tab = BENCH.gt_table(gt, m)
        teams = {p: v.get("team") for p, v in gt["persons"].items()}

    # (frame, track) -> largest coverage by any other box, as build_tracklets computes it
    by_frame: Dict[int, List[tuple]] = defaultdict(list)
    for tid, obs in m.tracks.items():
        for o in obs:
            by_frame[o.frame].append((tid, o.bbox))
    cov: Dict[tuple, float] = {}
    for f, items in by_frame.items():
        for i, (ta, ba) in enumerate(items):
            cov[(f, ta)] = max([PI._coverage(ba, bb) for j, (_, bb) in enumerate(items)
                                if j != i] or [0.0])

    # ---- the labelled identity changes: adjacent segments of one track naming two people
    changes: List[dict] = []
    segs: Dict[int, List[dict]] = defaultdict(list)
    for s in (gt["segments"] if tab else []):
        segs[s["track_id"]].append(s)
    for tid, ss in segs.items():
        ss.sort(key=lambda s: s["start"])
        for a, b in zip(ss, ss[1:]):
            if a.get("person") and b.get("person") and a["person"] != b["person"]:
                changes.append({
                    "track_id": tid, "frame": b["start"],
                    "unlabelled_gap_frames": b["start"] - a["end"] - 1,
                    "from": a["person"], "to": b["person"],
                    "same_team": (teams.get(a["person"]) == teams.get(b["person"])
                                  if teams.get(a["person"]) and teams.get(b["person"])
                                  else None)})
    change_frames: Dict[int, List[int]] = defaultdict(list)
    for c in changes:
        change_frames[c["track_id"]].append(c["frame"])

    # Features for EVERY interior candidate boundary. The scorable ones carry a verdict and
    # drive the per-signal separation; all of them drive the detector sweep, because a real
    # detector sees every boundary and not only the ones the labels can grade.
    all_rows: List[dict] = []
    for tid in sorted(m.tracks):
        real = [o for o in m.tracks[tid] if o.real]
        if len(real) < 2:
            continue
        who = [(tab.get((o.frame, tid)) or (None,))[0] for o in real]
        cfs = sorted(change_frames.get(tid, []))

        def labelled_window(i: int, back: bool):
            """The LABELLED real observations of one side of boundary i.

            Two window forms, because they are not equivalent. `--window` counts
            OBSERVATIONS: with appearance sampled every `stride_seconds` (0.2 s = ~6 frames)
            an 8-observation window holds only 1-2 shirt crops, so its channel mean is
            essentially a single crop and the comparison is noisy. `--window-frames` counts a
            TIME SPAN, which is what a window should be, and holds proportionally more crops.
            """
            idx = range(i - 1, -1, -1) if back else range(i, len(real))
            if wframes:
                edge = real[i - 1].frame if back else real[i].frame
                got = [j for j in idx if who[j] is not None
                       and abs(real[j].frame - edge) < wframes]
            else:
                got = [j for j in idx if who[j] is not None][:window]
            return [real[j] for j in sorted(got)], {who[j] for j in got}

        nearest: Dict[int, tuple] = {}       # change frame -> (distance, candidate index)
        for i in range(1, len(real)):
            if not cfs:
                continue
            cf = min(cfs, key=lambda c: abs(real[i].frame - c))
            d = abs(real[i].frame - cf)
            if d <= tol and (cf not in nearest or d < nearest[cf][0]):
                nearest[cf] = (d, i)
        positive_idx = {i for _d, i in nearest.values()}

        for i in range(1, len(real)):
            fr = real[i].frame
            near = min((abs(fr - c) for c in cfs), default=None)
            left, lw = labelled_window(i, True)
            right, rw = labelled_window(i, False)
            f = _features(left or [real[i - 1]], right or [real[i]],
                          real[i - 1], real[i], cov.get((fr, tid), 0.0))
            verdict = "EXCLUDED"
            pl = pr = None
            if left and right and len(lw) == 1 and len(rw) == 1:
                pl, pr = next(iter(lw)), next(iter(rw))
                if i in positive_idx and pl != pr:
                    verdict = "POSITIVE"
                elif near is not None and near > margin and pl == pr:
                    verdict = "NEGATIVE"
                elif near is None and pl == pr:
                    verdict = "NEGATIVE"
            f.update(clip=name, track_id=tid, frame=fr, verdict=verdict,
                     person_left=pl, person_right=pr,
                     same_team=(teams.get(pl) == teams.get(pr))
                     if verdict == "POSITIVE" else None)
            all_rows.append(f)

    rows = [r for r in all_rows if r["verdict"] != "EXCLUDED"]
    pos = [r for r in rows if r["verdict"] == "POSITIVE"]
    neg = [r for r in rows if r["verdict"] == "NEGATIVE"]
    per_signal = {}
    for sig, direction in SIGNALS.items():
        p = [r[sig] for r in pos if r.get(sig) is not None]
        n = [r[sig] for r in neg if r.get(sig) is not None]
        per_signal[sig] = {
            "direction": direction,
            "positives_measured": len(p), "negatives_measured": len(n),
            "positive_median": round(float(np.median(p)), 4) if p else None,
            "negative_median": round(float(np.median(n)), 4) if n else None,
            "auc": _auc(p, n, direction),
            "best_single_threshold": _best_threshold(p, n, direction),
        }
    return {
        "clip": name, "role": meta.get("role"), "format": meta.get("format"),
        "labelled": bool(meta.get("gt")),
        "window_real_observations": None if wframes else window,
        "window_frames": wframes or None,
        "tolerance_frames": tol, "negative_margin_frames": margin,
        "appearance_samples_per_side_median": round(float(np.median(
            [r["n_app_min"] for r in all_rows])), 2) if all_rows else None,
        "raw_tracks": len(m.tracks),
        "tracks_present_in_labels": len(segs), "frames": m.frames_ingested,
        "labelled_identity_changes_inside_a_track": changes,
        "same_team_changes": sum(1 for c in changes if c["same_team"]),
        "tracks_with_a_labelled_change": len({c["track_id"] for c in changes}),
        "changes_scorable": len(pos),
        "candidates": {"positive": len(pos), "negative": len(neg),
                       "excluded": len(all_rows) - len(rows), "all": len(all_rows)},
        "signals": per_signal,
        "detector_sweep": detector_sweep(all_rows, changes, tol),
        "positive_rows": pos,
        "seconds": round(time.perf_counter() - t0, 1),
        "load": {k: v for k, v in (info or {}).items() if k != "perception_meta"},
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--window", type=int, default=8,
                    help="real observations each side of a candidate boundary")
    ap.add_argument("--window-frames", type=int, default=0,
                    help="use a frame span each side instead of an observation count")
    ap.add_argument("--tolerance", type=int, default=20,
                    help="a candidate this close to a labelled change can be its positive; "
                         "the labels leave an unlabelled gap of up to ~135 frames at a swap")
    ap.add_argument("--margin", type=int, default=150,
                    help="a negative must be at least this far from EVERY labelled change")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, ValueError):
        pass
    clips = a.clips or (DEV + REST)
    results = []
    for name in clips:
        print(f"-- {name}", flush=True)
        try:
            r = probe_clip(name, a.window, a.tolerance, a.margin, a.window_frames)
        except (SystemExit, OSError, KeyError, ValueError) as exc:
            r = {"clip": name, "error": f"{type(exc).__name__}: {exc}"}
        results.append(r)
        if "error" in r:
            print(f"   ERROR {r['error']}", flush=True)
            continue
        print(f"   {r['raw_tracks']} tracks, "
              f"{len(r['labelled_identity_changes_inside_a_track'])} labelled change(s) "
              f"({r['same_team_changes']} same-team) in "
              f"{r['tracks_with_a_labelled_change']} track(s); candidates "
              f"+{r['candidates']['positive']} / -{r['candidates']['negative']}", flush=True)
        for sig, s in sorted(r["signals"].items(), key=lambda kv: -(kv[1]["auc"] or 0)):
            if s["auc"] is not None:
                print(f"     {sig:<14} AUC {s['auc']:.3f}  pos~{s['positive_median']} "
                      f"neg~{s['negative_median']}", flush=True)
        for s in r.get("detector_sweep") or []:
            if s["real_changes"]:
                print(f"     thr {s['channel_threshold']} votes {s['votes_required']}: "
                      f"{s['splits_made']} split(s), found "
                      f"{s['real_changes_found']}/{s['real_changes']} "
                      f"(R {s['recall']}), {s['spurious_splits']} spurious "
                      f"(P {s['precision']})", flush=True)
    doc = {"schema": "player_identity_purity_probe/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "window_real_observations": None if a.window_frames else a.window,
           "window_frames": a.window_frames or None, "tolerance_frames": a.tolerance,
           "labels": "MODEL_MADE",
           "note": ("an unscorable candidate is EXCLUDED, never counted as a negative; "
                    "positives are few and the labels are model-made, so AUC here is "
                    "descriptive and not an accuracy claim"),
           "clips": results}
    os.makedirs(os.path.dirname(a.out), exist_ok=True)
    with io.open(a.out, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, default=float)
    print("\nwritten " + os.path.relpath(a.out, ROOT).replace("\\", "/"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
