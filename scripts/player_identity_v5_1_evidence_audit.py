"""
F-V5-1 EVIDENCE AUDIT: which cross-cut signals point at the right persistent player?

    python scripts/player_identity_v5_1_evidence_audit.py

Reads the frozen-V5 traces written by player_identity_v5_1_failure_trace.py (development data:
upload_85833c4c32 and heldout_compilation_560, the clip on which F-V5-1 was found). For every
FIRST-PASS chain of a batch whose labelled person is held by exactly one existing persistent
player (the "true player" = the player whose earlier chains are mostly that person), it asks
what each signal would have chosen:

    joint        V5's assignment (Hungarian + joint margin), as made
    individual   the chain's own best feasible candidate (all components)
    appearance   the chain's own best feasible candidate on appearance-type components only
    tracker      the player the SAME raw track id carried just before the cut
    court        the player whose last known court position is nearest the chain's first one
    windows      share of 30-frame windows whose best candidate is the true player

and records, for the true player: feasible? why not? and the teammate's score.
Labels are model-made. Nothing is fitted here.
Writes outputs/player_identity_benchmark/v5_1_evidence_audit.json
"""
from __future__ import annotations

import collections
import json
import math
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "outputs", "player_identity_benchmark")
CLIPS = ("upload_85833c4c32", "heldout_compilation_560")
APP = ("reid", "appearance", "lower_body")


def app_score(s):
    if not s.get("feasible"):
        return None
    vals = [v["value"] for k, v in s["components"].items() if k in APP
            and v["state"] == "MEASURED" and v["value"] is not None]
    return sum(vals) / len(vals) if vals else None


def audit(clip):
    d = json.load(open(os.path.join(OUT, f"v5_1_failure_trace_{clip}.json"), encoding="utf-8"))
    team = d["teams"]
    # chain -> (tracklets, first window court xy, last window court xy)
    info = {}
    for s in d["assignments"]:
        for i, r in enumerate(s["rows"]):
            w = [x for x in s["windows"][i] if x.get("court_xy")]
            info[r["chain"]] = {"tracklets": r["tracklets"], "start": r["start"],
                                "end": r["end"],
                                "first_xy": w[0]["court_xy"] if w else None,
                                "last_xy": w[-1]["court_xy"] if w else None}
    # founder person of every player: the person of the first chain it ever held
    person_of_chain = {c["chain"]: c.get("person") for c in d["commits"]}
    for s in d["assignments"]:
        for r in s["rows"]:
            person_of_chain[r["chain"]] = r.get("person")
    # a founding chain is never in a joint assignment (nothing to assign it to), so its person
    # is read from the player's FIRST snapshot, which must hold that one chain only
    founder, founder_check = {}, {}
    for s in d["assignments"]:
        for p in s["players"]:
            if p["pid"] in founder or not p["chains"]:
                continue
            fp = person_of_chain.get(p["chains"][0]) or p.get("person")
            founder[p["pid"]] = fp
            founder_check[p["pid"]] = {"first_snapshot_chains": len(p["chains"]),
                                       "persons": p.get("persons"), "founder_person": fp}
    rows = []
    for s in d["assignments"]:
        if s["phase"] != "batch" or not s["players"]:
            continue
        P = s["players"]
        # the TRUE player of a person is the player that person FOUNDED (its first chain): a
        # player's majority person drifts once V5 has mixed it, a founder never does
        holders = collections.defaultdict(list)
        for p in P:
            fp = founder.get(p["pid"])
            if fp:
                holders[fp].append(p["pid"])
        res = {r["chain"]: r for r in s["result"]}
        for i, r in enumerate(s["rows"]):
            person = r.get("person")
            if not person or len(holders.get(person, [])) != 1:
                continue
            true = holders[person][0]
            mates = [p["pid"] for p in P if p["team"] == team.get(person)
                     and p["pid"] != true]
            sc = {p["pid"]: s["matrix"][i][j] for j, p in enumerate(P)}
            feas = {k: v["score"] for k, v in sc.items() if v.get("feasible")
                    and v.get("score") is not None}
            appf = {k: app_score(v) for k, v in sc.items()}
            appf = {k: v for k, v in appf.items() if v is not None}
            ind = max(feas, key=feas.get) if feas else None
            app = max(appf, key=appf.get) if appf else None
            # tracker continuity: the player whose latest earlier chain ended on this raw track
            first_tid = r["tracklets"][0][0]
            prev = None
            for p in P:
                for cid in p["chains"]:
                    ci = info.get(cid)
                    if ci and any(t[0] == first_tid for t in ci["tracklets"]) and \
                            ci["end"] < r["start"]:
                        if prev is None or ci["end"] > prev[1]:
                            prev = (p["pid"], ci["end"])
            tracker = prev[0] if prev else None
            # court: nearest last known position among feasible candidates
            fxy = info[r["chain"]]["first_xy"]
            court = None
            if fxy:
                best = None
                for p in P:
                    if p["pid"] not in feas:
                        continue
                    last = max((info[c] for c in p["chains"] if info.get(c)
                                and info[c]["last_xy"] and info[c]["end"] < r["start"]),
                               key=lambda x: x["end"], default=None)
                    if last:
                        dist = math.dist(fxy, last["last_xy"])
                        if best is None or dist < best[0]:
                            best = (dist, p["pid"])
                court = best[1] if best else None
            wins = [max(((k, v["score"]) for k, v in w["scores"].items() if v),
                        key=lambda x: x[1])[0] for w in s["windows"][i]
                    if any(v for v in w["scores"].values())]
            jr = res.get(r["chain"]) or {}
            rows.append({
                "clip": clip, "scene": s["scene"], "chain": r["chain"], "person": person,
                "team": team.get(person), "true_player": true, "real": r["real"],
                "true_feasible": sc[true].get("feasible"),
                "true_infeasible_reason": sc[true].get("reason"),
                "true_appearance_raw": sc[true].get("appearance_raw"),
                "true_score": sc[true].get("score"),
                "teammate_scores": {m: sc[m].get("score") for m in mates},
                "joint": jr.get("player"), "joint_margin": jr.get("joint_margin"),
                "joint_score": jr.get("score"),
                "joint_confirmed": (jr.get("player") is not None and jr.get("score") is not None
                                    and jr["score"] >= 0.65 and (jr.get("joint_margin") or 0)
                                    >= 0.13 and r["real"] >= 15),
                "decision_v5": r.get("verdict"),
                "individual": ind, "individual_margin": (
                    None if not feas or len(feas) < 2 else
                    round(sorted(feas.values())[-1] - sorted(feas.values())[-2], 4)),
                "appearance": app, "tracker": tracker, "court": court,
                "windows": len(wins), "windows_true": sum(1 for w in wins if w == true),
            })
    return rows, founder_check


def main():
    rows, founders = [], {}
    for c in CLIPS:
        r, f = audit(c)
        rows += r
        founders[c] = f
    summary = {"founders": "player = the person of its founding chain", "founder_check": founders}
    conf = [x for x in rows if x["joint_confirmed"]]
    summary["joint_confirmed"] = {"n": len(conf),
                                  "right": sum(1 for x in conf if x["joint"] == x["true_player"]),
                                  "wrong": sum(1 for x in conf if x["joint"] != x["true_player"])}
    for sig in ("joint", "individual", "appearance", "tracker", "court"):
        avail = [x for x in rows if x[sig] is not None]
        summary[sig] = {"available": len(avail),
                        "right": sum(1 for x in avail if x[sig] == x["true_player"]),
                        "wrong": sum(1 for x in avail if x[sig] != x["true_player"])}
    same_kit = [x for x in rows if x["teammate_scores"] and any(
        v is not None for v in x["teammate_scores"].values())]
    summary["chains_audited"] = len(rows)
    summary["chains_with_a_feasible_teammate"] = len(same_kit)
    summary["true_player_infeasible"] = collections.Counter(
        x["true_infeasible_reason"] for x in rows if not x["true_feasible"])
    out = {"labels_status": "MODEL_MADE", "rows": rows, "summary": summary}
    json.dump(out, open(os.path.join(OUT, "v5_1_evidence_audit.json"), "w", encoding="utf-8"),
              indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))
    for x in rows:
        print("%-24s %-7s %-12s true=%-3s joint=%-4s ind=%-4s app=%-4s trk=%-4s court=%-4s win=%d/%d "
              "feas=%s %s jm=%s im=%s" % (
                  x["clip"][:24], x["chain"], x["person"][:12], x["true_player"], x["joint"],
                  x["individual"], x["appearance"], x["tracker"], x["court"],
                  x["windows_true"], x["windows"], x["true_feasible"],
                  x["true_infeasible_reason"] or "", x["joint_margin"], x["individual_margin"]))


if __name__ == "__main__":
    main()
