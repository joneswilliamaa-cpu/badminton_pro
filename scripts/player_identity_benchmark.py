"""
Persistent player identity benchmark: before/after, ablation A-D, frozen episodes.

    python scripts/player_identity_benchmark.py

TEST DATA ONLY HERE. Nothing in this script chooses a parameter: the configurations it
scores were fixed by scripts/player_identity_calibrate.py on the development videos, and the
production configuration is `config/player_identity.yaml`.

GROUND TRUTH
    outputs/player_identity_benchmark/ground_truth/*.json - tracklet-segment labels written
    blind (from tracker-only crop sheets) and frozen by hash in FROZEN.json BEFORE this layer
    ran on those videos. A file whose hash changed is refused, not scored.
    outputs/identity_ground_truth/labels/ground_truth_identity_continuity.json - the frozen
    56-episode SAME/DIFFERENT corpus; video4 is its held-out test video.

METRICS (computed over REAL detections inside labelled ranges only)
    IDF1 / IDP / IDR   Ristani et al.: one-to-one matching of predicted ids to GT players
                       maximising shared observations. GT objects = labelled PLAYER
                       observations; predicted objects = every labelled observation that
                       carries a predicted id (so a non-player given a player id is an IDFP).
    id_switches        consecutive labelled observations of one GT player whose non-null
                       predicted id changes
    fragmentation      sum over GT players of (distinct predicted ids - 1)
    false_merges       predicted ids holding >= 2 GT players, each with >= 15 observations and
                       >= 5% of the id (the unresolved same-person pair is excluded)
    cross_team_merges  predicted ids holding observations of both teams (PERSON or TEAM level)
    false_splits       GT players spread over >= 2 predicted ids
    false_player_identities  predicted participants whose labelled observations are mostly
                       NON_PLAYER
    player_count       predicted participants vs distinct GT players
    reassociation      tracklet pairs (majority-labelled, >= 80% pure): same predicted id vs
                       same GT person -> precision / recall
"""
from __future__ import annotations

import collections
import copy
import hashlib
import importlib.util
import itertools
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
GT_DIR = os.path.join(OUT, "ground_truth")
_spec = importlib.util.spec_from_file_location(
    "cal", os.path.join(ROOT, "scripts", "player_identity_calibrate.py"))
CAL = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CAL)

BENCH = {
    # v1 of the layer was scored once on this video and FAILED (benchmark_results_v1_FAILED
    # .json); the v2 crop was motivated by that failure, so v2 numbers here are a post-hoc
    # re-measurement, not a held-out result.
    "upload_85833c4c32": {"kind": "analysis", "format": "doubles", "role": "TEST_SEEN_ONCE",
                          "why": "the dashboard reproduction: doubles compilation, undetected "
                                 "dissolves, teammate swaps, spectator, graphics montage"},
    "video5_s0": {"kind": "segment", "format": "singles", "role": "TEST_SEEN_ONCE",
                  "why": "broadcast singles with camera cuts, detector dropout, officials"},
    # labelled and frozen after v1 failed and before v2 ran on them: the held-out v2 test
    "upload_acde4ff912": {"kind": "analysis", "format": "doubles", "role": "FRESH_TEST_V2",
                          "why": "junior doubles, static camera, identical team kits"},
    "upload_0e46ae10d1": {"kind": "analysis", "format": "singles", "role": "FRESH_TEST_V2",
                          "why": "broadcast singles, one line judge fragmented into six tracks"},
}


def production_cfg():
    import yaml
    from src.config_validation import resolve_player_identity_config
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                              encoding="utf-8"))
    return resolve_player_identity_config(cfg)


def ablation_cfgs(prod):
    """A-D at their DEV-selected points (dev_selection.json), plus production."""
    sel = json.load(open(os.path.join(OUT, "dev_selection.json")))
    out = {}
    for name, ab in CAL.ABLATIONS.items():
        p = sel[name]["selected"]["params"]
        out[name] = CAL.deep(ab, {
            "decision": {"min_identity_confidence": p["min_identity_confidence"],
                         "ambiguity_margin": p["ambiguity_margin"]},
            "stitching": {"max_gap_seconds": p["max_gap_seconds"]},
            "association": ({"history_weight": p["history_weight"],
                             "appearance_weight": p["appearance_weight"]}
                            if name != "A_motion" else {})})
    out["PRODUCTION"] = {k: v for k, v in prod.items() if k != "enabled"}
    return out


def check_frozen():
    fz = json.load(open(os.path.join(GT_DIR, "FROZEN.json")))
    for f, h in fz["files"].items():
        got = hashlib.sha256(open(os.path.join(GT_DIR, f), "rb").read()).hexdigest()
        if got != h:
            raise SystemExit(f"REFUSED: ground truth {f} changed after it was frozen")
    return fz


# ------------------------------------------------------------------ inputs
def load_video(name):
    meta = BENCH[name]
    t0 = time.perf_counter()
    if meta["kind"] == "analysis":
        a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                           encoding="utf-8"))
        first = next(IO.iter_jsonl(a["jsonl"]))
        fps = IO.cap_fps(a["video"])
        m = PI.PlayerIdentityManager({"appearance": True}, video_id=first["video_id"], fps=fps)
        stable = {}
        for rec in IO.iter_jsonl(a["jsonl"]):
            m.update(rec)
            for p in rec.get("players") or []:
                sid = (p.get("identity") or {}).get("stable_player_id")
                stable[(rec["frame_index"], p["local_track_id"])] = sid
        video = a["video"]
    else:
        m, smeta = IO.manager_from_segment(name, {"appearance": True})
        stable = None
        video = smeta["video"]
    t1 = time.perf_counter()
    info = IO.add_appearance(m, video)
    t2 = time.perf_counter()
    return m, stable, {"ingest_seconds": round(t1 - t0, 3),
                       "video_pass_seconds": round(t2 - t1, 3),
                       "frames": m.frames_ingested,
                       "scene_cuts_found_in_pixels": info.get("scene_cuts"),
                       "appearance_crops": info.get("crops_embedded")}


def gt_table(gt, m):
    """(frame, track) -> (person, team, level, role) for real observations in labelled ranges."""
    persons = gt["persons"]
    out = {}
    for s in gt["segments"]:
        for o in m.tracks.get(s["track_id"], []):
            if not o.real or not (s["start"] <= o.frame <= s["end"]):
                continue
            person = s.get("person")
            role = persons[person]["role"] if person else "PLAYER"
            team = persons[person]["team"] if person else s.get("team")
            out[(o.frame, s["track_id"])] = (person, team, s["level"], role)
    return out


# ------------------------------------------------------------------ metrics
def metrics(pred, gt_tab, gt, participants=None, tracklets=None):
    """`pred[(frame, track)] -> predicted id or None` over the same observations."""
    unresolved = {frozenset(p) for p in gt.get("unresolved_same_person") or []}
    players = {k: v for k, v in gt_tab.items() if v[2] == "PERSON" and v[3] == "PLAYER"}
    nonplayers = {k: v for k, v in gt_tab.items() if v[3] == "NON_PLAYER"}
    # ---- IDF1 over PERSON-level players (+ non-players carrying an id as IDFP)
    co = collections.Counter()
    gt_n = collections.Counter()
    pr_n = collections.Counter()
    for k, (person, _team, _lvl, _role) in players.items():
        gt_n[person] += 1
        pid = pred.get(k)
        if pid is not None:
            pr_n[pid] += 1
            co[(person, pid)] += 1
    for k in nonplayers:
        pid = pred.get(k)
        if pid is not None:
            pr_n[pid] += 1
    g_ids, p_ids = sorted(gt_n), sorted(pr_n)
    idtp = 0
    if g_ids and p_ids:
        from scipy.optimize import linear_sum_assignment
        W = np.zeros((len(g_ids), len(p_ids)))
        for (g, p), c in co.items():
            W[g_ids.index(g), p_ids.index(p)] = c
        r, c = linear_sum_assignment(-W)
        idtp = int(W[r, c].sum())
    gt_total = sum(gt_n.values())
    pr_total = sum(pr_n.values())
    idfn, idfp = gt_total - idtp, pr_total - idtp
    idp = idtp / (idtp + idfp) if idtp + idfp else None
    idr = idtp / (idtp + idfn) if idtp + idfn else None
    idf1 = 2 * idtp / (2 * idtp + idfp + idfn) if (2 * idtp + idfp + idfn) else None
    # ---- switches / fragmentation / coverage per GT player
    switches, frag, splits, covered = 0, 0, 0, 0
    per_player = {}
    for person in g_ids:
        seq = sorted((k[0], pred.get(k)) for k, v in players.items() if v[0] == person)
        ids = [p for _, p in seq if p is not None]
        covered += len(ids)
        last = None
        sw = 0
        for p in ids:
            if last is not None and p != last:
                sw += 1
            last = p
        distinct = sorted(set(ids))
        switches += sw
        frag += max(0, len(distinct) - 1)
        splits += len(distinct) > 1
        per_player[person] = {"observations": len(seq), "with_id": len(ids),
                              "predicted_ids": distinct, "switches": sw}
    # ---- merges
    by_pid = collections.defaultdict(collections.Counter)
    team_by_pid = collections.defaultdict(set)
    for k, (person, team, level, role) in gt_tab.items():
        pid = pred.get(k)
        if pid is None:
            continue
        if level == "PERSON" and role == "PLAYER":
            by_pid[pid][person] += 1
        if role == "PLAYER" and team:
            team_by_pid[pid].add(team)
    false_merges = []
    for pid, cnt in by_pid.items():
        total = sum(cnt.values())
        heavy = [p for p, c in cnt.items() if c >= 15 and c >= 0.05 * total]
        pairs = [frozenset(x) for x in itertools.combinations(heavy, 2)
                 if frozenset(x) not in unresolved]
        if pairs:
            false_merges.append({"predicted_id": pid, "gt_players": dict(cnt)})
    cross_team = [pid for pid, teams in team_by_pid.items() if len(teams) > 1]
    # ---- false player identities among participants
    fpi, unverifiable = [], []
    for pid in (participants or []):
        roles = collections.Counter()
        for k, v in gt_tab.items():
            if pred.get(k) == pid:
                roles[v[3]] += 1
        if not roles:
            unverifiable.append(pid)
        elif roles["NON_PLAYER"] > roles["PLAYER"]:
            fpi.append(pid)
    # ---- reassociation over predicted tracklets
    reassoc = None
    if tracklets:
        lab = []
        for t in tracklets:
            cnt = collections.Counter(players[(o, t["track_id"])][0] for o in t["frames"]
                                      if (o, t["track_id"]) in players)
            n = sum(cnt.values())
            if n < 5:
                continue
            person, c = cnt.most_common(1)[0]
            if c / n >= 0.8:
                lab.append((person, t["player_id"]))
        tp = fp = fn = 0
        for (pa, ia), (pb, ib) in itertools.combinations(lab, 2):
            if frozenset((pa, pb)) in unresolved:
                continue
            same_gt, same_pr = pa == pb, (ia is not None and ia == ib)
            tp += same_gt and same_pr
            fp += (not same_gt) and same_pr
            fn += same_gt and not same_pr
        reassoc = {"labelled_tracklets": len(lab), "tp": tp, "fp": fp, "fn": fn,
                   "precision": tp / (tp + fp) if tp + fp else None,
                   "recall": tp / (tp + fn) if tp + fn else None}
    gt_players = sorted(gt_n)
    resolved_players = len(gt_players) - sum(1 for p in unresolved for _ in [0]) \
        if unresolved else len(gt_players)
    return {
        "gt_player_observations": gt_total, "nonplayer_observations": len(nonplayers),
        "IDF1": _r(idf1), "IDP": _r(idp), "IDR": _r(idr), "IDTP": idtp, "IDFP": idfp,
        "IDFN": idfn,
        "coverage": _r(covered / gt_total if gt_total else None),
        "id_switches": switches, "fragmentation": frag,
        "false_merges": len(false_merges), "false_merge_detail": false_merges,
        "cross_team_merges": len(cross_team),
        "false_splits": splits,
        "false_player_identities": len(fpi), "false_player_identity_ids": fpi,
        "participants_without_labelled_evidence": unverifiable,
        "predicted_participants": len(participants) if participants is not None else None,
        "gt_players": len(gt_players),
        "gt_players_if_unresolved_pair_is_one_person": resolved_players,
        "reassociation": reassoc,
        "per_player": per_player,
        "nonplayers_given_an_id": sum(1 for k in nonplayers if pred.get(k) is not None),
    }


def _r(x):
    return None if x is None else round(float(x), 4)


def predictions_from_doc(doc, m, participants_only=True):
    res = PI.Resolution(doc)
    pred = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real:
                pred[(o.frame, tid)] = res.player_id(tid, o.frame, participants_only)
    parts = [p["player_id"] for p in res.participants()]
    tls = [{"track_id": t["track_id"], "player_id": t["player_id"],
            "frames": [o.frame for o in m.tracks[t["track_id"]]
                       if t["start_frame"] <= o.frame <= t["end_frame"] and o.real]}
           for t in doc["track_map"]]
    return pred, parts, tls


def baseline_raw(m):
    """BEFORE: every raw track is a 'player' - exactly what the dashboard showed."""
    pred, tls = {}, []
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real:
                pred[(o.frame, tid)] = f"T{tid}"
        tls.append({"track_id": tid, "player_id": f"T{tid}",
                    "frames": [o.frame for o in obs if o.real]})
    return pred, sorted({f"T{t}" for t in m.tracks}), tls


def baseline_stable(m, stable):
    pred = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            if o.real:
                pred[(o.frame, tid)] = stable.get((o.frame, tid))
    ids = sorted({v for v in pred.values() if v})
    return pred, ids, None


def run_episodes(cfgs):
    gt = json.load(open(CAL.GT, encoding="utf-8"))["episodes"]
    tags = sorted({e["segment_id"] for e in gt})
    out = {}
    managers = {}
    for tag in tags:
        m, meta = IO.manager_from_segment(tag, {"appearance": True})
        IO.add_appearance(m, meta.get("video"))
        managers[tag] = m
    for name, cfg in cfgs.items():
        docs = {tag: m.fork(cfg).finalize() for tag, m in managers.items()}
        res = {}
        for split, vids in (("dev", ("video1", "video2")), ("test", ("video4",))):
            eps = [e for e in gt if e["video_id"] in vids]
            sc, rows = CAL.episode_scores(docs, eps)
            res[split] = sc
            if split == "test":
                res["test_rows"] = rows
        out[name] = res
    return out


def main():
    fz = check_frozen()
    prod = production_cfg()
    cfgs = ablation_cfgs(prod)
    os.makedirs(OUT, exist_ok=True)
    results = {"frozen_ground_truth": fz, "configs": cfgs, "videos": {}}
    for name, meta in BENCH.items():
        gt = json.load(open(os.path.join(GT_DIR, f"{name}.json"), encoding="utf-8"))
        m, stable, info = load_video(name)
        tab = gt_table(gt, m)
        v = {"meta": meta, "load": info, "results": {}}
        pred, parts, tls = baseline_raw(m)
        v["results"]["BEFORE_raw_track_ids"] = metrics(pred, tab, gt, parts, tls)
        if stable is not None:
            pred, parts, _ = baseline_stable(m, stable)
            v["results"]["BEFORE_existing_stable_player_id"] = metrics(pred, tab, gt, parts)
        for cname, cfg in cfgs.items():
            t0 = time.perf_counter()
            doc = m.fork(cfg).finalize()
            dt = time.perf_counter() - t0
            pred, parts, tls = predictions_from_doc(doc, m)
            r = metrics(pred, tab, gt, parts, tls)
            pred_all, _p, _t = predictions_from_doc(doc, m, participants_only=False)
            r_all = metrics(pred_all, tab, gt, None, None)
            r["all_identities_view"] = {k: r_all[k] for k in (
                "IDF1", "IDP", "IDR", "false_merges", "cross_team_merges", "fragmentation",
                "coverage")}
            r["resolver_seconds"] = round(dt, 3)
            r["stats"] = doc["stats"]
            r["player_count_status"] = doc["player_count"]
            r["match_mode"] = doc["match_mode"]
            v["results"][cname] = r
            if cname == "PRODUCTION":
                json.dump(doc, open(os.path.join(OUT, f"{name}_production_resolution.json"),
                                    "w"), indent=1, default=str)
        results["videos"][name] = v
        print(name, "done")
    results["frozen_episodes"] = run_episodes(cfgs)
    json.dump(results, open(os.path.join(OUT, "benchmark_results.json"), "w"), indent=1,
              default=str)
    print("written", os.path.join(OUT, "benchmark_results.json"))


if __name__ == "__main__":
    main()
