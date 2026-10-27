"""
Stroke recognition gate (Phase 5): decide, from the contact evidence, whether stroke training
or evaluation may start, and record the taxonomy facts either way.

    python scripts/stroke_recognition_gate.py      # writes outputs/contact_stroke/stroke_gate.json

Trains nothing and scores nothing. When the gate is BLOCKED, the existing stroke baselines are
cited from their reports rather than re-measured, because re-measuring them on contacts whose
quality is not established would produce numbers the gate exists to prevent.
"""
from __future__ import annotations

import collections
import glob
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import gt_adapters as A                        # noqa: E402
from src.contact_events import stroke_gate as SG                       # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "stroke_gate.json")
FINAL = os.path.join(ROOT, "outputs", "contact_stroke", "eval", "final_results.json")


def label_counts():
    """What each taxonomy could draw on, per source - counts only, nothing is trained."""
    singles = collections.Counter()
    for p in glob.glob(os.path.join(A.BFMD, "annotations", "hit_inferred", "*.json")):
        for h in json.load(open(p, encoding="utf-8")).get("hits") or []:
            singles[h.get("shot_type")] += 1
    hs, _ = A.high_serve()
    nine = {c: singles.get(c, 0) for c in SG.NINE_EXPECTED}
    nine["high_serve"] = sum(1 for r in hs if r["observability"] == "OBSERVED")
    six, excluded = collections.Counter(), collections.Counter()
    for label, n in singles.items():
        tgt, sub, why = SG.to_six(label)
        if tgt:
            six[tgt] += n
        else:
            excluded[f"{label}: {why}"] += n
    six["serve"] += nine["high_serve"]
    return {"bfmd_singles_labels": dict(singles.most_common()),
            "nine_class_available": nine,
            "nine_class_note": ("counts of samples with a HUMAN contact frame. high_serve: the "
                                "human High Serve contact marks. low_serve: 0 - ShuttleSet's "
                                "human 'short serve' stroke labels exist, but their contact "
                                "frames on this project's video copies come from the ShuttleSet "
                                "frame (~1 s placement) corroborated by flight onset, a refused "
                                "contact source. BFMD 'serve' is undifferentiated and is not "
                                "split into subtypes."),
            "six_class_available": dict(six), "six_class_excluded": dict(excluded),
            "rights": "every count is research-only footage (BFMD / FineBadminton)"}


def main():
    acc = json.load(open(os.path.join(ROOT, "CONTACT_GROUND_TRUTH_FINAL.json"),
                         encoding="utf-8"))["acceptance_criteria"]
    final = json.load(open(FINAL, encoding="utf-8")) if os.path.exists(FINAL) else None
    doubles = ((final or {}).get("results") or {}).get("DOUBLES", {}).get("PRODUCTION")
    srcs = [A.bfmd_doubles()[0], A.high_serve()[0]]
    contact = {"review_levels": {r["review_level"] for s in srcs for r in s},
               "usages": {r["rights"]["usage"] for s in srcs for r in s},
               "final_test": doubles, "acceptance": acc}
    g = SG.gate(contact)
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "gate": g,
           "contact_evidence_used": {"review_levels": sorted(contact["review_levels"]),
                                     "usages": sorted(contact["usages"]),
                                     "final_test_source": ("DOUBLES / PRODUCTION arm of "
                                                           "outputs/contact_stroke/eval/"
                                                           "final_results.json"
                                                           if doubles else None),
                                     "acceptance_source": "CONTACT_GROUND_TRUTH_FINAL.json"},
           "taxonomy": {"nine_class": SG.nine_class(), "six_class_experiment": list(SG.SIX),
                        "serve_subtypes": list(SG.SERVE_SUBTYPES),
                        "prohibited_mappings": {f"{a}->{b}": w for (a, b), w in
                                                SG.PROHIBITED.items()},
                        "seven_class_annotation_contract": (
                            "STROKE_LABEL_SPECIFICATION.json via "
                            "streamlit_app/services/stroke_annotation_service.py - not modified")},
           "labels": label_counts(),
           "baselines_cited_not_rerun": {
               "served_checkpoint": ("outputs/stroke_models/BFMD_offline_tcn.pt: 12 BFMD "
                                     "classes, 0.688 end-to-end accuracy on 16 gradeable "
                                     "contacts (reports/end_to_end_stroke_report.md)"),
               "experimental_bakeoff": ("reports/STROKE_MODEL_BASELINE_REPORT.md: best "
                                        "unseen macro-F1 0.896 (MLP) on ONE video; High Serve "
                                        "not evaluated (0 val/test windows)")},
           "trained": False, "evaluated": False}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps(g, indent=1))
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
