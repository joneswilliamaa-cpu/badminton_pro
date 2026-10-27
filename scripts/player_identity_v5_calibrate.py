"""
DEVELOPMENT-ONLY selection record of the V5 cross-cut thresholds.

    python scripts/player_identity_v5_calibrate.py

DEVELOPMENT DATA
    upload_85833c4c32   labels v1.1 (model-made, self-reviewed): the clip with the camera cuts
                        and same-kit teammates the V5 brief is about
    frozen continuity episodes, DEV split only (video1, video2)
    Nothing held out, consumed or new is read; the new footage has no labels at all.

SELECTION RULE (one parameter is selected; everything else is inherited or declared)
    recovery.ambiguity_margin   run V5 with margin 0 (every positive joint margin accepted);
                        m* = (largest joint margin among WRONG dev cross-cut decisions) + 0.05,
                        at least 0.05: no development error survives - the V3 / V4 rule.
                        Then the dev episodes must show 0 DIFFERENT_PLAYER merges at m*.
    INHERITED  min_identity_score 0.65 = v1 min_identity_confidence 0.55 +
                   long_gap_extra_confidence 0.10 (a cross-cut link is a long-gap re-id)
               new_player_max_score 0.35 = 0.55 - v1 ambiguity_margin 0.20 (v1's "resembles
                   somebody" boundary: thr - margin)
               confirmation_frames 15 = V3/V4 identity_switch_confirmation_frames
               min_cross_cut_appearance 0.80 = v1 min_cross_scene_appearance
               update_confidence 0.70, contamination_margin 0.02 = v1 gallery
               change_of_ends_min_seconds 30 = v1 stitching
    DECLARED   window_frames 30 (1 s), batch_window_frames 30, handover_overlap_frames 8,
               history_tau_seconds 120, max_gap_seconds 600, min_quality 60 px, weights
               (appearance / lower body / ReID 1, pose 0.5 - the V3/V4 evidence weights;
               gallery 0.5, court context 0.5, history 0.25, body shape 0: no estimator)

A cross-cut decision is judged against the person behind the player it joined, taken from
that player's OTHER chains (so a big chain cannot make its own join look right).

Writes outputs/player_identity_benchmark/v5_dev_selection.json. It never writes the config:
if the rule gives another margin than config/player_identity.yaml, it fails and says so.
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


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HB = _load("player_identity_hardening_benchmark")
BENCH, CAL = HB.BENCH, HB.CAL
DEV_CLIP = "upload_85833c4c32"
OUT = os.path.join(HB.OUT, "v5_dev_selection.json")


def v5_cfg(**recovery):
    raw = HB.raw_section()
    c = CAL.deep(raw, {"mode": PI.MODE_V5})
    if recovery:
        c = CAL.deep(c, {"v5": {"recovery": recovery}})
    return c


def judge(doc, m, tab):
    """Every assigned cross-cut chain: RIGHT / WRONG / UNVERIFIABLE against the labels."""
    def person_of(e):
        c = collections.Counter(tab[(o.frame, e["track_id"])][0] for o in m.tracks[e["track_id"]]
                                if o.real and e["start_frame"] <= o.frame <= e["end_frame"]
                                and (o.frame, e["track_id"]) in tab
                                and tab[(o.frame, e["track_id"])][2] == "PERSON")
        return c
    chain_person = collections.defaultdict(collections.Counter)
    chain_player = {}
    for e in doc["track_map"]:
        cc = e.get("cross_cut")
        if not cc:
            continue
        chain_person[cc["chain"]].update(person_of(e))
        chain_player[cc["chain"]] = e["player_id"] if cc["decision"] in V5.ASSIGNED else None
    out = []
    for b in doc["v5"]["batches"]:
        for c in b["chains"]:
            if c["decision"] not in (V5.D_CONFIRMED, V5.D_RECOVERED):
                continue
            pid = c["player_id"]
            own = chain_person[c["chain"]].most_common(1)
            own = own[0][0] if own else None
            others = collections.Counter()
            for ch, p in chain_player.items():
                if p == pid and ch != c["chain"]:
                    others.update(chain_person[ch])
            ref = others.most_common(1)[0][0] if others else None
            verdict = ("UNVERIFIABLE" if own is None or ref is None else
                       "RIGHT" if own == ref else "WRONG")
            out.append({"chain": c["chain"], "decision": c["decision"], "player_id": pid,
                        "person": own, "player_person": ref, "verdict": verdict,
                        "score": c.get("score") or c.get("recovered_score"),
                        "joint_margin": c.get("joint_margin")
                        if c["decision"] == V5.D_CONFIRMED else c.get("recovered_margin"),
                        "observations": c["real"]})
    return out


def main():
    t0 = time.time()
    m, load = HB.load_clip(DEV_CLIP)
    gt = json.load(open(os.path.join(HB.GT_DIR, HB.CLIPS[DEV_CLIP]["gt"]), encoding="utf-8"))
    tab = BENCH.gt_table(gt, m)
    doc0 = m.fork(v5_cfg(ambiguity_margin=0.0)).finalize()
    j0 = judge(doc0, m, tab)
    wrong = [x["joint_margin"] for x in j0 if x["verdict"] == "WRONG"
             and x["joint_margin"] is not None]
    m_star = round(max([0.0] + wrong) + 0.05, 3)
    m_star = max(m_star, 0.05)
    cfg_margin = PI.merge_config(v5_cfg())["v5"]["recovery"]["ambiguity_margin"]
    doc1 = m.fork(v5_cfg(ambiguity_margin=m_star)).finalize()
    j1 = judge(doc1, m, tab)
    eps = BENCH.run_episodes({"V5": v5_cfg(ambiguity_margin=m_star)})["V5"]
    sel = {
        "rules": __doc__.split("SELECTION RULE")[1].split("A cross-cut decision")[0].strip(),
        "development_data": [DEV_CLIP, "frozen continuity episodes: dev split (video1, video2)"],
        "labels": HB.CLIPS[DEV_CLIP]["gt"], "load": load,
        "at_margin_0": {"decisions": collections.Counter(x["verdict"] for x in j0),
                        "wrong": [x for x in j0 if x["verdict"] == "WRONG"],
                        "right_margins": sorted(x["joint_margin"] for x in j0
                                                if x["verdict"] == "RIGHT"
                                                and x["joint_margin"] is not None)},
        "ambiguity_margin": {"rule_value": m_star, "config_value": cfg_margin,
                             "matches": abs(m_star - cfg_margin) < 1e-9},
        "at_selected_margin": {"decisions": collections.Counter(x["verdict"] for x in j1),
                               "detail": j1,
                               "v5_decisions": doc1["stats"]["v5_decisions"]},
        "dev_episodes_at_selected_margin": eps["dev"],
        "checks": {"wrong_dev_cross_cut_decisions": sum(x["verdict"] == "WRONG" for x in j1),
                   "dev_episode_false_merges": eps["dev"].get("false_merges")},
        "seconds": round(time.time() - t0, 1),
    }
    json.dump(sel, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: sel[k] for k in ("at_margin_0", "ambiguity_margin", "checks",
                                          "dev_episodes_at_selected_margin")},
                     indent=1, default=str)[:3000])
    print("written", OUT)
    if not sel["ambiguity_margin"]["matches"]:
        raise SystemExit("the selection rule gives a different ambiguity_margin than the "
                         "configuration: update config/player_identity.yaml (v5.recovery) and "
                         "src/identity/player_identity.py DEFAULTS from this record")
    if sel["checks"]["wrong_dev_cross_cut_decisions"] or sel["checks"][
            "dev_episode_false_merges"]:
        raise SystemExit("the selected margin still errs on development data")


if __name__ == "__main__":
    main()
