"""
Same-team merge regression for the hybrid identity segment fix (policy v3).

    python scripts/hybrid_identity_segment_regression.py

THE TWO KNOWN FAILURES (development clip upload_85833c4c32; every label MODEL-MADE)
    case 1  P2 on T12.0      teammates swap inside ONE tracker segment that V6-P calls pure;
                             V4 kept the tracker identity at the crossings without verifying it
    case 2  P8 on T35.2      the player of T35.0 carried across a kinematic jump (via the 4-frame
                             blip T35.1) onto the teammate the box jumped to

RUNS (identical frozen data, one process, paired)
    before         policy.segment_boundaries.enabled = false and
                   questions.ask_when_no_player_is_automatic = false   (= policy v2, decision
                   for decision; reports/HYBRID_IDENTITY_SEGMENT_FIX.md)
    jump_only      v3 with segment_boundaries.unverified_crossings = false (the jump rule alone)
    all_crossings  v3 with segment_boundaries.same_half_only = false (the FIRST v3 design:
                   every unverified crossing is a boundary)
    after          the shipped policy (v3)
"Affected segments" compare `after` with `before`.

PER CASE: every identity segment of the affected tracker segments with its frames, labelled
people, state / rule / reason / resolver version and boundary evidence; the V4 crossing records
behind the boundaries; the purity analyzer's own boundaries around the person change (why V6-P
missed it); and a verdict, after the fix:
    SEPARATED      no identity covers both people, and each person has an identity of its own
    UNRESOLVED     no identity covers both people, but at least one side is withheld (no
                   identity) - the boundary is not evidenced well enough to name both sides
    STILL_MERGED   some identity still covers both people (a same-team merge of the scorer)
PER CLIP: IDF1 / IDP / IDR, coverage, false merges (same-team / cross-team), false splits,
identity switches, fragmentation, resolver seconds, before and after.
EVERY AFFECTED SEGMENT on every benchmark clip (a v3 boundary or a jump carry): its evidence,
its decision before and after, and - on labelled clips - its labelled people, so that what each
change cost or bought is auditable.

Writes outputs/hybrid_identity/segment_regression.json. Never reads the final-test clip.
"""
from __future__ import annotations

import collections
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import track_purity as TP                            # noqa: E402
from src.identity.hybrid import config as HC                           # noqa: E402
from src.identity.hybrid import resolver as R                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "segment_regression.json")
V2_REFERENCE = os.path.join(ROOT, "outputs", "hybrid_identity",
                            "policy_v2_decisions_reference.json")
CLIP = "upload_85833c4c32"
CASES = [
    {"case": 1, "merged_player": "P2", "track_id": 12, "track_segments": ["T12.0"],
     "purity_units": ["T12.0"],
     "what": "teammates swap inside one tracker segment V6-P calls pure"},
    {"case": 2, "merged_player": "P8", "track_id": 35,
     "track_segments": ["T35.0", "T35.1", "T35.2"],
     "purity_units": ["T35.0", "T35.2"],         # chain C9.P19: what V6-P judged as one
     "what": "a player carried across a kinematic jump onto a teammate"},
]
CHANGE_WINDOW = 30           # frames either side of a labelled person change, for the purity view


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HBM = _load("hybrid_identity_benchmark")
PB, B5, B6, BENCH = HBM.PB, HBM.B5, HBM.B6, HBM.BENCH
FINAL_TEST = HBM.FINAL_TEST


def configs():
    """Four paired variants: v2; each v3 rule alone; the first v3 design; the shipped v3."""
    base = {"enabled": True, "rollout": "shadow"}

    def sb(**kw):
        return HC.load(override=dict(base, policy={"segment_boundaries": kw}))
    before = HC.load(override=dict(base, policy={"segment_boundaries": {"enabled": False}},
                                   questions={"ask_when_no_player_is_automatic": False}))
    return {"before": before,
            "jump_only": sb(unverified_crossings=False),
            "all_crossings": sb(same_half_only=False),
            "after": HC.load(override=base)}


METRICS = ("IDF1", "IDP", "IDR", "coverage", "false_merges", "same_team_merges",
           "cross_team_merges", "false_splits", "id_switches", "fragmentation",
           "resolver_seconds", "false_merge_detail")


def resolve(m, name, cfg):
    res = R.HybridIdentityResolver(cfg, PB.HB.raw_section())
    t0 = time.perf_counter()
    base0 = res.finalize(m, [])
    doc = res.resolve(m, video_id=name, base0=base0)
    return doc, base0, time.perf_counter() - t0


def labelled(name):
    meta = B5.CLIPS.get(name)
    return meta is not None and name in PB.LABELLED


def score(name, m, doc, dt):
    meta = B5.CLIPS[name]
    gt = json.load(open(os.path.join(B5.GT_DIR, meta["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    r, _rows = PB.score_doc(name, doc, m, gt, tab, B5.cut_events(m), meta, dt)
    return {k: r.get(k) for k in METRICS}, tab


def people(tab, f, d):
    return dict(HBM.people(tab, f, d)) if tab is not None else None


def mixed_units(doc, f, tab):
    """Identity segments that could be NAMED or ASKED about (every part except a transition)
    whose labelled observations are not one person (top share < the benchmark's 0.9): a
    "Yes, this is me" on one of them would confirm two people at once."""
    by_state = collections.Counter()
    obs = collections.Counter()
    detail = []
    for d in doc["hybrid"]["decisions"]:
        if d["part"] == "TRANSITION":
            continue
        c = HBM.people(tab, f, d)
        if not c or max(c.values()) / sum(c.values()) >= HBM.PURE:
            continue
        by_state[d["state"]] += 1
        obs[d["state"]] += d["observations"]
        detail.append({"identity_segment_id": d["identity_segment_id"], "state": d["state"],
                       "part": d["part"], "labelled_people": dict(c)})
    return {"segments": sum(by_state.values()), "by_state": dict(by_state),
            "observations_by_state": dict(obs), "detail": detail}


def person_changes(tab, track_id):
    """Frames where the labelled person on one track changes: (last frame of A, first of B)."""
    fr = sorted((k[0], v[0]) for k, v in tab.items() if k[1] == track_id and v[0])
    return [(a[0], b[0], a[1], b[1]) for a, b in zip(fr, fr[1:]) if a[1] != b[1]]


def purity_view(base_cfg, f, segs, changes):
    """V6-P's own boundaries around each labelled person change: what it measured there."""
    pcfg = dict(base_cfg["v6_production"]["purity"])
    pcfg.pop("enabled", None)
    an = TP.TrackPurityAnalyzer(pcfg, fps=f.fps)
    obs = [o for t in f.tracklets if t.id in segs for o in t.real_obs]
    obs.sort(key=lambda o: o.frame)
    pts = an.detect_change_points(obs)
    out = []
    for last_a, first_b, pa, pb in changes:
        near = [p.record() for p in pts
                if last_a - CHANGE_WINDOW <= p.frame <= first_b + CHANGE_WINDOW]
        meas = [p for p in near if p["agreement"] is not None]
        out.append({
            "labelled_change": {"last_frame_of": [pa, last_a], "first_frame_of": [pb, first_b]},
            "units": segs, "boundaries_examined": len(near),
            "boundaries_measurable": len(meas),
            "min_agreement": min((p["agreement"] for p in meas), default=None),
            "max_votes": max((p["votes"] for p in near), default=0),
            "fired": [p["frame"] for p in near if p["fires"]],
            "thresholds": {k: pcfg.get(k, TP.DEFAULTS[k]) for k in (
                "suspect_similarity", "impure_similarity", "min_votes",
                "min_measured_channels", "persistence", "window_frames")},
            "voting_channels": list(TP.VOTE_CHANNELS),
            "boundary_nearest_change": min(near, key=lambda p: abs(p["frame"] - first_b),
                                           default=None),
        })
    return out


def crossing_records(doc, track_id, segs):
    groups = {g["id"]: g for g in list(doc.get("encounters") or []) +
              list(doc.get("v4_crossings") or []) if g.get("id")}
    out = []
    for e in doc["track_map"]:
        if e["segment_id"] not in segs:
            continue
        for iv in e.get("intervals") or []:
            g = groups.get(iv.get("group")) or {}
            out.append({"track_segment_id": e["segment_id"], "interval": iv,
                        "crossing_frames": [g.get("f0"), g.get("f1")],
                        "pairs": g.get("pairs"), "v4_decision": g.get("v4_decision"),
                        "v4_pairs": {k: v for k, v in (g.get("v4_pairs") or {}).items()
                                     if str(track_id) in k.split("-")}})
    return out


def case_decisions(doc, f, tab, segs):
    keep = ("identity_segment_id", "part", "frame_start", "frame_end", "observations", "state",
            "rule", "reason", "player_id", "candidate_player_id", "decision_version",
            "boundary_evidence", "carried_across_jump", "change_run")
    out = []
    for d in doc["hybrid"]["decisions"]:
        if d["track_segment_id"] in segs:
            x = {k: d.get(k) for k in keep if d.get(k) is not None or k == "player_id"}
            x["track_segment_id"] = d["track_segment_id"]
            x["base"] = d["base"]
            x["labelled_people"] = people(tab, f, d)
            out.append(x)
    return out


def verdict(case, decs, merges):
    """SEPARATED / UNRESOLVED / STILL_MERGED for one case, from the labelled people."""
    involved = {d["player_id"] for d in decs if d["player_id"]}
    pair = set(case["people"])
    still = [x for x in merges if x["predicted_id"] in involved and
             pair <= set(x["gt_players"])]
    if still:
        return "STILL_MERGED", still
    named = collections.defaultdict(set)              # person -> players naming their frames
    for d in decs:
        for p in (d["labelled_people"] or {}):
            if p in pair and d["player_id"]:
                named[p].add(d["player_id"])
    if all(named.get(p) for p in pair) and not (named[case["people"][0]] &
                                                 named[case["people"][1]]):
        return "SEPARATED", []
    return "UNRESOLVED", []


def affected(doc, f, tab, before_doc):
    """Every identity segment a v3 boundary or a jump carry produced, with its evidence."""
    prev = collections.defaultdict(list)
    for d in before_doc["hybrid"]["decisions"]:
        prev[d["track_segment_id"]].append(d)
    out = []
    for d in doc["hybrid"]["decisions"]:
        kinds = {s["kind"] for s in d.get("boundary_evidence") or []}
        if "UNVERIFIED_CROSSING" not in kinds and not d.get("carried_across_jump"):
            continue
        b = [x for x in prev[d["track_segment_id"]]
             if x["frame_start"] <= d["frame_end"] and d["frame_start"] <= x["frame_end"]]
        out.append({
            "identity_segment_id": d["identity_segment_id"], "part": d["part"],
            "frames": [d["frame_start"], d["frame_end"]], "observations": d["observations"],
            "after": {k: d[k] for k in ("state", "rule", "reason", "player_id",
                                        "candidate_player_id", "decision_version")},
            "before": [{k: x[k] for k in ("identity_segment_id", "part", "state", "rule",
                                          "reason", "player_id", "decision_version")}
                       for x in b],
            "boundary_evidence": d.get("boundary_evidence"),
            "carried_across_jump": d.get("carried_across_jump"),
            "labelled_people": people(tab, f, d),
        })
    return out


UNVERIFIED = ("NO_MEASURABLE_EVIDENCE", "CONTRADICTION_NOT_STRONG")
ANATOMY_WINDOW = 60          # frames of labels either side of an interval, for "person changes"


def crossing_anatomy(doc, f, tab, base_cfg):
    """Every unverified crossing pair on CONFIRMED rows (the resolver's own per-pair rule),
    classified by court relation (the identity layer's side rule) and by whether the top
    labelled person on the track changes across the interval. Counted per track and partner,
    so a crossing between two confirmed tracks appears once from each side."""
    from src.identity import player_identity as PI
    side_min = float(base_cfg["swap"]["court_side_min_distance_m"])
    ctx = int(base_cfg["v4"]["context_frames"])
    by_track = collections.defaultdict(list)
    for t in f.tracklets:
        by_track[t.track_id].extend(t.real_obs)

    def side_in(tid, lo, hi):
        ys = [o.court[1] for o in by_track[tid] if lo <= o.frame <= hi and o.court is not None]
        if len(ys) < 3:
            return None
        y = sorted(ys)[len(ys) // 2] if len(ys) % 2 else sum(sorted(ys)[len(ys) // 2 - 1:
                                                                   len(ys) // 2 + 1]) / 2
        return None if abs(y - PI.NET_Y) < side_min else ("near" if y >= PI.NET_Y else "far")

    def top(tid, lo, hi):
        c = collections.Counter(v[0] for (fr, t), v in tab.items()
                                if t == tid and lo <= fr <= hi and v[0])
        return c.most_common(1)[0][0] if c else None
    groups = {g["id"]: g for g in list(doc.get("encounters") or []) +
              list(doc.get("v4_crossings") or []) if g.get("id")}
    counts = collections.Counter()
    changes = []
    for e in doc["track_map"]:
        if e.get("canonical_state") != PI.CONFIRMED_PLAYER:
            continue
        me = e["track_id"]
        for iv in e.get("intervals") or []:
            if iv.get("state") != PI.IDENTITY_UNCERTAIN or \
                    not set(str(iv.get("reason")).split("|")) & set(UNVERIFIED):
                continue
            g = groups.get(iv.get("group")) or {}
            pv = g.get("v4_pairs") or {}
            c0 = g.get("f0") if g.get("f0") is not None else iv["start_frame"]
            c1 = g.get("f1") if g.get("f1") is not None else iv["end_frame"]
            for p in sorted({x for pr in g.get("pairs") or [] for x in pr if me in pr and x != me}):
                why = (pv.get(f"{me}-{p}") or pv.get(f"{p}-{me}") or {}).get("why")
                if why is not None and why not in UNVERIFIED:
                    continue                                   # V4 verified this pair
                sm = side_in(me, c0, c1) or side_in(me, c0 - ctx, c1 + ctx)
                sp = side_in(p, c0, c1) or side_in(p, c0 - ctx, c1 + ctx)
                rel = "side_unknown" if not (sm and sp) else (
                    "same_half" if sm == sp else "opposite_halves")
                a = top(me, iv["start_frame"] - ANATOMY_WINDOW, iv["start_frame"] - 1)
                b = top(me, iv["end_frame"] + 1, iv["end_frame"] + ANATOMY_WINDOW)
                lab = "unlabelled" if not (a and b) else (
                    "person_changes" if a != b else "same_person")
                counts[f"{rel}/{lab}"] += 1
                if lab == "person_changes":
                    changes.append({"track_segment_id": e["segment_id"], "group": iv["group"],
                                    "partner": p, "relation": rel, "before": a, "after": b,
                                    "interval": [iv["start_frame"], iv["end_frame"]]})
    return {"counts": dict(counts), "person_changes": changes,
            "definition": "per track and partner; label windows of %d frames" % ANATOMY_WINDOW}


def effect(rows):
    """What the boundaries did to labelled observations previously named automatically."""
    c = collections.Counter()
    for a in rows:
        was = {x["player_id"] for x in a["before"] if x["state"] == "AUTO_CONFIRMED"}
        if not was or a["after"]["player_id"]:
            continue
        ppl = a["labelled_people"] or {}
        n = a["observations"]
        c["auto_observations_withheld"] += n
        if ppl:
            top, k = max(ppl.items(), key=lambda kv: kv[1])
            c["segments_withheld_one_person"] += int(k / sum(ppl.values()) >= HBM.PURE)
            c["segments_withheld_mixed"] += int(k / sum(ppl.values()) < HBM.PURE)
    return dict(c)


def main() -> int:
    PB.HB.check_gt_frozen()
    clips = list(PB.LABELLED) + list(PB.LABEL_FREE)
    assert FINAL_TEST not in clips, "the final test is never read"
    cfgs = configs()
    v2ref = (json.load(open(V2_REFERENCE, encoding="utf-8"))
             if os.path.exists(V2_REFERENCE) else None)
    out = {"schema": "hybrid_identity_segment_regression/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "development_clip": CLIP, "final_test_read": False,
           "resolver_version": R.RESOLVER_VERSION, "code_fingerprint": HC.code_fingerprint(),
           "config_digest": {k: HC.digest(v) for k, v in cfgs.items()},
           "segment_boundaries": {k: v["policy"]["segment_boundaries"] for k, v in cfgs.items()},
           "command": "python scripts/hybrid_identity_segment_regression.py",
           "policy_v2_reference": v2ref and {k: v2ref[k] for k in (
               "code_fingerprint", "produced")},
           "cases": [], "clips": {}}
    for name in clips:
        print(name, flush=True)
        m, _info = B6.load(name)
        runs = {k: resolve(m, name, cfg) for k, cfg in cfgs.items()}
        rec = {"labelled": labelled(name), "frames": m.frames_ingested}
        if v2ref is not None and name in v2ref["clips"]:
            keys = v2ref["fields"]
            mine = [{k: d.get(k) for k in keys} for d in runs["before"][0]["hybrid"]["decisions"]]
            ref = v2ref["clips"][name]
            rec["before_equals_policy_v2"] = {
                "identical": mine == ref, "decisions": [len(mine), len(ref)],
                "differing": sum(1 for a, b in zip(mine, ref) if a != b) + abs(len(mine) -
                                                                             len(ref))}
            print("  before == policy v2 reference:", rec["before_equals_policy_v2"], flush=True)
        tab = None
        for k, (doc, base0, dt) in runs.items():
            rec[k] = {"state_counts": doc["hybrid"]["state_counts"],
                      "state_observations": doc["hybrid"]["state_observations"],
                      "identity_segments": len(doc["hybrid"]["decisions"]),
                      "seconds": round(dt, 3)}
            if rec["labelled"]:
                rec[k]["metrics"], tab = score(name, m, doc, dt)
                rec[k]["mixed_units"] = mixed_units(doc, base0[1], tab)
        if rec["labelled"]:
            rec["crossing_anatomy"] = crossing_anatomy(
                runs["before"][1][0], runs["before"][1][1], tab,
                R.HybridIdentityResolver(cfgs["before"], PB.HB.raw_section()).base_cfg)
            print("  anatomy", rec["crossing_anatomy"]["counts"], flush=True)
        f_after = runs["after"][1][1]
        rows = affected(runs["after"][0], f_after, tab, runs["before"][0])
        rec["affected_segments"] = rows
        rec["affected_summary"] = dict(
            identity_segments=len(rows),
            track_segments=len({r["identity_segment_id"].split("/")[0] for r in rows}),
            unverified_crossing=sum(1 for r in rows if any(
                s["kind"] == "UNVERIFIED_CROSSING" for s in r["boundary_evidence"] or [])),
            jump_carry=sum(1 for r in rows if r["carried_across_jump"]), **effect(rows))
        if name == CLIP:
            doc0 = runs["before"][1][0]
            f = runs["before"][1][1]
            for case in CASES:
                segs = case["track_segments"]
                ch = person_changes(tab, case["track_id"])
                ch = [c for c in ch if any(
                    e["segment_id"] in segs and e["start_frame"] <= c[1] <= e["end_frame"] + 30
                    for e in doc0["track_map"])]
                merged = next(x for x in rec["before"]["metrics"]["false_merge_detail"]
                              if x["predicted_id"] == case["merged_player"])
                c = dict(case, people=sorted(merged["gt_players"],
                                             key=lambda p: -merged["gt_players"][p])[:2])
                c["merge_before"] = merged
                c["person_changes"] = [{"last_frame_of": [pa, a], "first_frame_of": [pb, b]}
                                       for a, b, pa, pb in ch]
                c["v4_crossings"] = crossing_records(doc0, case["track_id"], segs)
                c["kinematic_jumps"] = [j for j in doc0.get("kinematic_jumps") or []
                                        if j["track_id"] == case["track_id"]]
                base_cfg = R.HybridIdentityResolver(cfgs["after"], PB.HB.raw_section()).base_cfg
                c["purity"] = purity_view(base_cfg, f, case["purity_units"], ch)
                for k, (doc, base0, dt) in runs.items():
                    decs = case_decisions(doc, base0[1], tab, segs)
                    v, still = verdict(c, decs, rec[k]["metrics"]["false_merge_detail"])
                    c[k] = {"decisions": decs, "verdict": v, "still_merged": still}
                out["cases"].append(c)
                print("  case", case["case"], {k: c[k]["verdict"] for k in cfgs}, flush=True)
        out["clips"][name] = rec
        for k in cfgs:
            mt = rec[k].get("metrics") or {}
            print(f"  {k:13s} IDF1 {mt.get('IDF1')} IDP {mt.get('IDP')} cov {mt.get('coverage')}"
                  f" merges {mt.get('false_merges')} same-team {mt.get('same_team_merges')}"
                  f" splits {mt.get('false_splits')} switches {mt.get('id_switches')}"
                  f" mixed {(rec[k].get('mixed_units') or {}).get('by_state')}"
                  f" {rec[k]['seconds']} s", flush=True)
        print("  affected", rec["affected_summary"], flush=True)
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8") as fh:
            json.dump(dict(out, status="PARTIAL"), fh, indent=1, default=str)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(dict(out, status="COMPLETE"), fh, indent=1, default=str)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
