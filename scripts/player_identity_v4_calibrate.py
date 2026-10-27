"""
DEVELOPMENT-ONLY selection record of the V4 (tracker-preserving) identity thresholds.

    python scripts/player_identity_v4_calibrate.py

DEVELOPMENT DATA
    upload_85833c4c32 only (the clip the identity work is about; labels v1.1 + the documented
    visual review of its encounters). No held-out, regression-only or new-footage label is read.

SELECTION RULES
    strong_contradiction_threshold  min Delta over dev reviewed CONTINUE pairs - 0.05, measured
                        with the V4 windows (bounded by neighbouring crossings and kinematic
                        jumps): no dev continue may reach the reassociation band. The same rule
                        the V3 dev selection used for its swap threshold.
    contradiction_threshold 0.10, ambiguity_margin 0.10, min_contradicting_channels 2,
    channel_contradiction_floor 0.05
                        DECLARED, not fitted: the band in which a crossing is investigated
                        rather than accepted, and the independence requirement. Reported here
                        against the dev distribution, never tuned on it.
    context_frames 45, reassociation_window_frames 300, identity_switch_confirmation_frames 15
                        INHERITED from the V3 configuration (1.5 s context, 10 s recovery,
                        0.5 s confirmation at 30 fps).

CHECKS (dev): zero reviewed CONTINUE pairs reassociated (a false reassociation destroys a good
identity); every reviewed SWAP pair either reassociated or preserved as IDENTITY_UNCERTAIN.

Writes outputs/player_identity_benchmark/v4_dev_selection.json. It does not write the config:
if the rule's value differs from config/player_identity.yaml, the script fails and says so.
"""
from __future__ import annotations

import collections
import importlib.util
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


HB = _load("player_identity_hardening_benchmark")
HC = _load("player_identity_hardening_calibrate")
DEV_CLIP = "upload_85833c4c32"
OUT = os.path.join(HB.OUT, "v4_dev_selection.json")


def label_v4_pairs(m, doc, tab, ctx):
    """Reviewed truth per V4-evaluated pair: CONTINUE / SWAP / SWITCH / None."""
    out = {}
    for g in doc["v4_crossings"]:
        for key, r in g["v4_pairs"].items():
            i, j = (int(x) for x in key.split("-"))
            pb, pa = {}, {}
            for k in (i, j):
                obs = [o for o in m.tracks.get(k, []) if o.real]
                pb[k] = HC.person_of(tab, k, [o.frame for o in obs
                                              if g["f0"] - ctx <= o.frame < g["f0"]])
                if k in g["survivors"]:
                    pa[k] = HC.person_of(tab, k, [o.frame for o in obs
                                                  if g["f1"] < o.frame <= g["f1"] + ctx])
            gt = None
            if pb.get(i) and pb.get(j) and pb[i] != pb[j] and pa and None not in pa.values():
                if all(pa[k] == pb[k] for k in pa):
                    gt = "CONTINUE"
                elif all(pa[k] == pb[j if k == i else i] for k in pa):
                    gt = "SWAP" if len(pa) == 2 else "SWITCH"
            out[(g["id"], key)] = {"group": g["id"], "pair": key, "f0": g["f0"],
                                   "f1": g["f1"], "gt": gt, "gt_source": "labels_v1_1",
                                   "delta": r.get("delta"), "channels": r.get("channels"),
                                   "verdict": r["verdict"], "why": r["why"],
                                   "uncertain": bool(r.get("uncertain")),
                                   "investigation_delta": (r.get("investigation") or {})
                                   .get("delta"),
                                   "group_decision": g["v4_decision"]}
    return out


def main():
    t0 = time.time()
    raw = HB.raw_section()
    c4 = PI.merge_config(dict(raw, mode=PI.MODE_CANDIDATE))["v4"]
    m, load = HB.load_clip(DEV_CLIP)
    gt = json.load(open(os.path.join(HB.GT_DIR, HB.CLIPS[DEV_CLIP]["gt"]), encoding="utf-8"))
    tab = HB.BENCH.gt_table(gt, m)
    doc = m.fork(dict(raw, mode=PI.MODE_CANDIDATE)).finalize()
    pairs = label_v4_pairs(m, doc, tab, int(c4["context_frames"]))
    n_review = HC.apply_review(pairs)
    measured = [p for p in pairs.values() if p["delta"] is not None and p["gt"]
                and not p["why"].startswith("COURT_SIDE")]
    cont = sorted(p["delta"] for p in measured if p["gt"] == "CONTINUE")
    swaps = sorted(p["delta"] for p in measured if p["gt"] in ("SWAP", "SWITCH"))
    if not cont:
        raise SystemExit("no measured dev CONTINUE pair: the strong threshold cannot be selected")
    strong = round(-(min(cont) - 0.05), 3)
    band = collections.Counter()
    for d in cont:
        band["agree (>= -contradiction)" if d >= -c4["contradiction_threshold"] else
             "strong band (<= -strong)" if d <= -strong else "investigate band"] += 1
    reviewed = [p for p in pairs.values() if p["gt"]]
    false_reassoc = [p for p in reviewed if p["gt"] == "CONTINUE"
                     and p["verdict"] == PI.TRACKER_CONFLICT]
    swap_outcomes = [{k: p[k] for k in ("group", "pair", "f0", "f1", "delta", "verdict", "why",
                                        "uncertain", "group_decision")}
                     for p in reviewed if p["gt"] in ("SWAP", "SWITCH")]
    sel = {
        "rules": __doc__.split("SELECTION RULES")[1].split("CHECKS")[0].strip(),
        "development_data": [DEV_CLIP],
        "labels": HB.CLIPS[DEV_CLIP]["gt"], "encounter_labels_from_review": n_review,
        "load": load,
        "pairs": len(pairs), "reviewed_pairs": len(reviewed),
        "measured_reviewed_pairs": len(measured),
        "unmeasurable_reviewed_pairs": dict(collections.Counter(
            p["gt"] for p in reviewed if p["delta"] is None
            and not p["why"].startswith("COURT_SIDE"))),
        "court_side_decided_pairs": sum(1 for p in pairs.values()
                                        if p["why"].startswith("COURT_SIDE")),
        "continue_deltas": [round(x, 4) for x in cont],
        "continue_delta_percentiles": {str(q): round(float(np.percentile(cont, q)), 4)
                                       for q in (0, 5, 10, 25, 50)},
        "swap_deltas": [round(x, 4) for x in swaps],
        "continue_pairs_by_band": dict(band),
        "strong_contradiction_threshold": {"rule_value": strong,
                                           "config_value": c4["strong_contradiction_threshold"],
                                           "matches": strong == round(
                                               c4["strong_contradiction_threshold"], 3)},
        "declared": {k: c4[k] for k in ("contradiction_threshold", "ambiguity_margin",
                                        "min_contradicting_channels",
                                        "channel_contradiction_floor")},
        "inherited": {k: c4[k] for k in ("context_frames", "reassociation_window_frames",
                                         "identity_switch_confirmation_frames")},
        "checks": {"false_reassociations_of_reviewed_continues": len(false_reassoc),
                   "false_reassociation_detail": false_reassoc,
                   "reviewed_swaps": swap_outcomes,
                   "reviewed_swaps_reassociated": sum(
                       1 for s in swap_outcomes if s["verdict"] == PI.TRACKER_CONFLICT),
                   "reviewed_swaps_preserved_uncertain": sum(
                       1 for s in swap_outcomes if s["verdict"] != PI.TRACKER_CONFLICT
                       and s["uncertain"]),
                   "reviewed_swaps_preserved_confident": sum(
                       1 for s in swap_outcomes if s["verdict"] != PI.TRACKER_CONFLICT
                       and not s["uncertain"])},
        "crossing_decisions": doc["stats"].get("v4_crossing_decisions"),
        "pair_detail": [{k: v for k, v in p.items()} for p in pairs.values()],
        "seconds": round(time.time() - t0, 1),
    }
    json.dump(sel, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print(json.dumps({k: sel[k] for k in ("reviewed_pairs", "measured_reviewed_pairs",
                                          "unmeasurable_reviewed_pairs", "continue_deltas",
                                          "swap_deltas", "continue_pairs_by_band",
                                          "strong_contradiction_threshold",
                                          "crossing_decisions")}, indent=1))
    print("checks", json.dumps({k: v for k, v in sel["checks"].items()
                                if k != "false_reassociation_detail"}, indent=1, default=str))
    print("written", OUT)
    if not sel["strong_contradiction_threshold"]["matches"]:
        raise SystemExit("the selection rule gives a different strong threshold than the "
                         "config: update config/player_identity.yaml from this record")
    if false_reassoc:
        raise SystemExit("a reviewed dev CONTINUE was reassociated: the V4 rule fails on dev")


if __name__ == "__main__":
    main()
