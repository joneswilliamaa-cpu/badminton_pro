"""
DEVELOPMENT-ONLY selection of the V5.1 parameters.

    python scripts/player_identity_v5_1_calibrate.py

DEVELOPMENT DATA (labels model-made; nothing else is read)
    upload_85833c4c32         labels v1.1 - the original development clip
    heldout_compilation_560   the clip F-V5-1 was found on (consumed by V3/V4/V5; from V5.1 on
                              it is development data and no V5.1 number on it is held out)
    Validation (heldout_ashith_1000), the regression clips, the new footage and the final test
    are NOT read here.

JUDGE (founder truth): a cross-cut link (confirmed, by exclusion, or recovered) is RIGHT when the
chain's labelled person is the person whose chain FOUNDED the persistent player, WRONG when it is
someone else, UNVERIFIABLE without a labelled person on either side.

SELECTION RULES (pre-declared; the V5 rule "largest wrong margin + 0.05", iterated to a fixed
point because galleries depend on earlier decisions)
    identity_inertia.switch_margin       arm B (inertia only). Start at 0. While a WRONG link
                     passed a switch check: m = (largest own margin among those) + 0.05. Never
                     below 0.05.
    identity_inertia.switch_cost         arm C (B + cost). The value in {0, 0.05, 0.10, 0.15,
                     0.20} with the fewest WRONG links; ties: most RIGHT links; ties: smallest.
    same_kit.appearance_dominance_limit  arm E (C + temporal confirmation + same-kit). Start at
                     0. While a WRONG link was accepted on its OWN same-kit evidence:
                     limit = (largest decisive own margin among those) + 0.05. Never below 0.05.
    DECLARED (not fitted)  temporal_confirmation 30-frame windows, >= 10 frames, >= 2 windows,
                     support 0.75; kit_similarity 0.80 (= the cross-team guard);
                     max_gap_frames 450; post_cut_update_delay 15 (= confirmation_frames);
                     body_crops.min_visibility 0.80.

Writes outputs/player_identity_benchmark/v5_1_dev_selection.json. It never writes the
configuration: if the rule's values differ from config/player_identity.yaml it says so and fails.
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

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v5 as V5                 # noqa: E402
from src.identity import player_identity_v5_1 as V51              # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B5 = _load("player_identity_v5_benchmark")
VB, HB, CAL, BENCH = B5.VB, B5.HB, B5.CAL, B5.BENCH
DEV = ("upload_85833c4c32", "heldout_compilation_560")
OUT = os.path.join(B5.OUT, "v5_1_dev_selection.json")
COST_GRID = (0.0, 0.05, 0.10, 0.15, 0.20)
LINKS = (V5.D_CONFIRMED, V5.D_RECOVERED, V51.D_EXCLUSION)


def arm_cfg(arm: str, switch_margin=0.0, switch_cost=0.0, limit=0.0, raw=None):
    """The cumulative V5.1 arms B..F as configurations (mode v5_1)."""
    raw = raw or HB.raw_section()
    order = "BCDEF"
    on = lambda a: order.index(arm) >= order.index(a)
    c51 = {"identity_inertia": {"enabled": True, "switch_margin": switch_margin,
                                "switch_cost": switch_cost if on("C") else 0.0},
           "temporal_confirmation": {"enabled": on("D")},
           "same_kit": {"conflict_detection": on("E"), "appearance_dominance_limit": limit},
           "body_crops": {"adaptive_selection": on("F")}}
    return CAL.deep(raw, {"mode": PI.MODE_V51, "v5_1": c51})


def chain_persons(doc, m, tab):
    cnt = collections.defaultdict(collections.Counter)
    for e in doc["track_map"]:
        cc = e.get("cross_cut")
        if not cc:
            continue
        for o in m.tracks[e["track_id"]]:
            if o.real and e["start_frame"] <= o.frame <= e["end_frame"]:
                v = tab.get((o.frame, e["track_id"]))
                if v and v[2] == "PERSON" and v[3] == "PLAYER":
                    cnt[cc["chain"]][v[0]] += 1
    return cnt


def judge(doc, m, tab, teams):
    """Every cross-cut link against founder truth (see JUDGE)."""
    cp = chain_persons(doc, m, tab)
    top = lambda c: c.most_common(1)[0][0] if c else None
    recs = [c for b in doc["v5"]["batches"] for c in b["chains"]]
    founder = {c["player_id"]: top(cp[c["chain"]]) for c in recs
               if c["decision"] in (V5.D_FOUNDING, V5.D_NEW) and c.get("player_id")}
    out = []
    for c in recs:
        if c["decision"] not in LINKS:
            continue
        person, ref = top(cp[c["chain"]]), founder.get(c.get("player_id"))
        verdict = ("UNVERIFIABLE" if person is None or ref is None else
                   "RIGHT" if person == ref else "WRONG")
        v = c.get("v51") or {}
        sk = v.get("same_kit") or {}
        margins = [x for x in (sk.get("own_appearance_margins") or {}).values()
                   if x is not None]
        out.append({"chain": c["chain"], "decision": c["decision"],
                    "player_id": c.get("player_id"), "person": person, "player_founder": ref,
                    "verdict": verdict,
                    "relation": (None if verdict != "WRONG" else
                                 "SAME_TEAM" if teams.get(person) == teams.get(ref)
                                 else "CROSS_TEAM"),
                    "observations": c["real"], "score": c.get("score"),
                    "joint_margin": c.get("joint_margin"),
                    "switch": v.get("switch"), "same_kit_resolution": sk.get("resolution"),
                    "same_kit_decisive_margin": min(margins) if margins else None,
                    "anchor_chain": v.get("anchor_chain")})
    return out


def run_dev(loaded, cfg):
    res = {}
    for name, (m, tab, teams) in loaded.items():
        doc = m.fork(cfg).finalize()
        j = judge(doc, m, tab, teams)
        res[name] = {"judged": j, "verdicts": dict(collections.Counter(x["verdict"] for x in j)),
                     "decisions": doc["stats"].get("v5_decisions")}
    return res


def wrong(res, pred=lambda x: True):
    return [x for r in res.values() for x in r["judged"] if x["verdict"] == "WRONG" and pred(x)]


def count(res, verdict):
    return sum(r["verdicts"].get(verdict, 0) for r in res.values())


def main():
    t0 = time.time()
    loaded = {}
    for name in DEV:
        m, _ = VB.load_clip(name)
        gt = json.load(open(os.path.join(B5.GT_DIR, B5.CLIPS[name]["gt"]), encoding="utf-8"))
        loaded[name] = (m, BENCH.gt_table(gt, m),
                        {p: v.get("team") for p, v in gt["persons"].items()})
    log = {"rules": __doc__.split("SELECTION RULES")[1].split("Writes ")[0].strip(),
           "development_data": list(DEV), "labels": "MODEL_MADE", "steps": []}

    # ---- B: switch_margin
    sm, it = 0.0, 0
    while True:
        res = run_dev(loaded, arm_cfg("B", switch_margin=sm))
        bad = wrong(res, lambda x: x["switch"] is not None)
        log["steps"].append({"arm": "B", "switch_margin": sm, "wrong_links": len(wrong(res)),
                             "wrong_switches": [(x["chain"], x["switch"]["own_margin"])
                                                for x in bad],
                             "right_links": count(res, "RIGHT")})
        if not bad or it > 10:
            break
        sm = round(max(max(x["switch"]["own_margin"] for x in bad) + 0.05, 0.05), 4)
        it += 1
    sm = max(sm, 0.05)
    # ---- C: switch_cost
    grid = []
    for c in COST_GRID:
        res = run_dev(loaded, arm_cfg("C", switch_margin=sm, switch_cost=c))
        grid.append({"switch_cost": c, "wrong_links": len(wrong(res)),
                     "right_links": count(res, "RIGHT")})
    log["steps"].append({"arm": "C", "grid": grid})
    sc = sorted(grid, key=lambda g: (g["wrong_links"], -g["right_links"],
                                     g["switch_cost"]))[0]["switch_cost"]
    # ---- E: appearance_dominance_limit
    lim, it = 0.0, 0
    while True:
        res = run_dev(loaded, arm_cfg("E", switch_margin=sm, switch_cost=sc, limit=lim))
        bad = wrong(res, lambda x: x["same_kit_resolution"] == "OWN_EVIDENCE")
        log["steps"].append({"arm": "E", "limit": lim, "wrong_links": len(wrong(res)),
                             "wrong_own_evidence": [(x["chain"], x["same_kit_decisive_margin"])
                                                    for x in bad],
                             "right_links": count(res, "RIGHT"),
                             "remaining_wrong": [(x["chain"], x["decision"],
                                                  x["same_kit_resolution"]) for x in wrong(res)]})
        if not bad or it > 10:
            break
        lim = round(max(max(x["same_kit_decisive_margin"] for x in bad) + 0.05, 0.05), 4)
        it += 1
    lim = max(lim, 0.05)
    final = run_dev(loaded, arm_cfg("E", switch_margin=sm, switch_cost=sc, limit=lim))
    cfg = PI.merge_config(dict(HB.raw_section(), mode=PI.MODE_V51))["v5_1"]
    rule = {"switch_margin": sm, "switch_cost": sc, "appearance_dominance_limit": lim}
    conf = {"switch_margin": cfg["identity_inertia"]["switch_margin"],
            "switch_cost": cfg["identity_inertia"]["switch_cost"],
            "appearance_dominance_limit": cfg["same_kit"]["appearance_dominance_limit"]}
    sel = dict(log, rule_values=rule, config_values=conf,
               matches=all(abs(rule[k] - conf[k]) < 1e-9 for k in rule),
               at_selected={"wrong_links": wrong(final), "right_links": count(final, "RIGHT"),
                            "per_clip": {k: {"verdicts": v["verdicts"],
                                             "decisions": v["decisions"]}
                                         for k, v in final.items()}},
               seconds=round(time.time() - t0, 1))
    json.dump(sel, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: sel[k] for k in ("rule_values", "config_values", "matches")}, indent=1))
    for s in sel["steps"]:
        print(json.dumps(s, default=str)[:600])
    print("at selected: wrong", len(sel["at_selected"]["wrong_links"]), "right",
          sel["at_selected"]["right_links"])
    print("written", OUT)
    if not sel["matches"]:
        raise SystemExit("the selection rule gives other values than the configuration: update "
                         "config/player_identity.yaml (v5_1) and DEFAULTS from this record")


if __name__ == "__main__":
    main()
