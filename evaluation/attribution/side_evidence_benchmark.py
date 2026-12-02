"""
Hitter-side attribution after a missed contact (defect O1). SYNTHETIC_ONLY.

The served contact model runs on generated rallies (evaluation/benchmarks/contact_detection
generator, a seed this module alone uses). Each detected contact that matches a true contact
is scored three ways:

    decoder        the side the pinned decoder publishes (what the product shows today)
    position cue   the court-position cue alone
    evidence-aware src/contact/side_evidence.py: a side, or HITTER_UNKNOWN

For the evidence-aware policy two numbers matter and neither is reported without the other:
ACCURACY among the contacts it attributes, and COVERAGE, the share it attributes at all.

The policy has two declared constants (the missed-contact gap, taken from the decoder's own
measured table, and a confidence floor). Neither was tuned on these rallies.

    python evaluation/attribution/side_evidence_benchmark.py
"""
from __future__ import annotations

import collections
import json
import os
import sys
import time

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SEED = 20261113
RALLIES = 90
TOLERANCE_FRAMES = 4


def _rate(ok, total):
    return round(ok / total, 4) if total else None


def main():
    from evaluation.benchmarks import contact_detection as CD
    from evaluation.metrics import temporal_metrics as TM
    from src.contact import side_evidence as SE
    from src.contact_events import synthetic_rally as SR
    from streamlit_app.services import contact_stroke_service as CSS
    started = time.time()
    bundle = CSS.ModelBundle().load()
    rng = np.random.default_rng(SEED)
    tally = collections.Counter()
    reasons = collections.Counter()
    by_kind = collections.defaultdict(collections.Counter)
    inferred_gaps = inferred_true = missed_total = 0
    for world in CD._rallies(RALLIES, rng):
        result = CSS.analyse(bundle, world["records"], SR.analysis(world))
        events = list((result.get("contact") or {}).get("events") or [])
        fps = float(result.get("fps") or 30.0)
        truth = world["contacts"]
        gt_frames = [c["frame"] for c in truth]
        predicted = [int(e["frame"]) for e in events]
        match = TM.match_events(gt_frames, predicted, TOLERANCE_FRAMES)
        matched = {a: b for a, b in match["pairs"]}
        verdicts = {row["frame"]: row for row in SE.attribute(events, fps)["contacts"]}
        out = SE.attribute(events, fps)
        # an inferred gap is right when a true contact really lies inside it, unmatched
        for gap in out["inferred_gaps"]:
            lo, hi = gap["between_frames"]
            inferred_gaps += 1
            inferred_true += int(any(lo < f < hi and i not in matched
                                     for i, f in enumerate(gt_frames)))
        missed_total += sum(1 for i in range(1, len(gt_frames)) if i not in matched)
        for a, b in match["pairs"]:
            want = str(truth[a]["side"]).lower()
            event = events[b]
            group = "after_missed" if (a > 0 and (a - 1) not in matched) else \
                ("first_detected" if a == 0 or not any(i in matched for i in range(a))
                 else "after_detected")
            row = verdicts[int(event["frame"])]
            decoder = str(event.get("side")).lower() if event.get("side") else None
            position = str(event.get("side_geometric")).lower() \
                if event.get("side_geometric") else None
            for scope in (group, "all"):
                tally[(scope, "n")] += 1
                tally[(scope, "decoder_ok")] += int(decoder == want)
                tally[(scope, "position_n")] += int(position is not None)
                tally[(scope, "position_ok")] += int(position == want)
                if row["hitter_state"] == SE.HITTER_ATTRIBUTED:
                    tally[(scope, "ea_n")] += 1
                    tally[(scope, "ea_ok")] += int(row["hitter_side"] == want)
                else:
                    tally[(scope, "ea_unknown")] += 1
                    # what the decoder said for the contacts the policy declined
                    tally[(scope, "declined_decoder_ok")] += int(decoder == want)
            if row["reason"]:
                reasons[row["reason"]] += 1
            kind = world["kind"]
            by_kind[kind]["n"] += 1
            by_kind[kind]["decoder_ok"] += int(decoder == want)
            if row["hitter_state"] == SE.HITTER_ATTRIBUTED:
                by_kind[kind]["ea_n"] += 1
                by_kind[kind]["ea_ok"] += int(row["hitter_side"] == want)

    def block(scope):
        n = tally[(scope, "n")]
        return {"matched_contacts": n,
                "decoder_accuracy": _rate(tally[(scope, "decoder_ok")], n),
                "position_cue_accuracy_where_present": _rate(tally[(scope, "position_ok")],
                                                             tally[(scope, "position_n")]),
                "position_cue_present": _rate(tally[(scope, "position_n")], n),
                "evidence_aware_accuracy_when_attributed": _rate(tally[(scope, "ea_ok")],
                                                                 tally[(scope, "ea_n")]),
                "evidence_aware_coverage": _rate(tally[(scope, "ea_n")], n),
                "evidence_aware_wrong_attributions": tally[(scope, "ea_n")]
                - tally[(scope, "ea_ok")],
                "decoder_wrong_attributions": n - tally[(scope, "decoder_ok")],
                "decoder_accuracy_on_declined": _rate(tally[(scope, "declined_decoder_ok")],
                                                      tally[(scope, "ea_unknown")])}
    out = {"benchmark": "side_evidence", "label": "SYNTHETIC_ONLY", "data_kind": "SYNTHETIC",
           "seed": SEED, "rallies": RALLIES, "tolerance_frames": TOLERANCE_FRAMES,
           "policy": {"missed_gap_seconds": SE.MISSED_CONTACT_GAP_SECONDS,
                      "min_confidence": SE.DEFAULT_MIN_CONFIDENCE,
                      "tuned_on_this_benchmark": False},
           "all": block("all"), "after_detected_contact": block("after_detected"),
           "after_missed_contact": block("after_missed"),
           "first_detected_contact_of_rally": block("first_detected"),
           "unknown_reasons": dict(reasons),
           "by_kind": {k: {"matched": v["n"], "decoder_accuracy": _rate(v["decoder_ok"], v["n"]),
                           "evidence_aware_accuracy_when_attributed": _rate(v["ea_ok"],
                                                                            v["ea_n"]),
                           "evidence_aware_coverage": _rate(v["ea_n"], v["n"])}
                       for k, v in by_kind.items()},
           "missed_contact_inference": {
               "inferred_gaps": inferred_gaps, "inferred_gaps_containing_a_missed_contact":
               inferred_true, "missed_contacts_after_the_first": missed_total,
               "precision": _rate(inferred_true, inferred_gaps)},
           "seconds": round(time.time() - started, 1),
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
    path = os.path.join(ROOT, "evaluation", "results", "side_evidence.json")
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(out, handle, indent=1)
    for name in ("all", "after_detected_contact", "after_missed_contact",
                 "first_detected_contact_of_rally"):
        print(name, json.dumps(out[name]))
    print("reasons", out["unknown_reasons"])
    print("inference", out["missed_contact_inference"])
    return out


if __name__ == "__main__":
    main()
