"""
Contact training-data workflow (Phase 5): the gate, then a dry run of the window builder.

    python scripts/contact_training_data.py gate      # outputs/contact_stroke/training/gate.json
    python scripts/contact_training_data.py dry-run   # outputs/contact_stroke/training/dry_run_manifest.json

`gate` evaluates every contact-label source this repository has against the training
requirements (src/contact_events/training_data.training_gate). `dry-run` builds windows from LIVE
perception on DEVELOPMENT rallies only, to prove the builder and feature contract v2 work end to
end. It writes counts and feature-completeness statistics, NO tensors, and trains nothing: the
gate is BLOCKED, and no model may be trained or selected until it is not.
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import math
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import gt_adapters as A                        # noqa: E402
from src.contact_events import training_data as TD                     # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "training")


def cmd_gate():
    srcs = {}
    for name, (recs, meta) in A.all_sources().items():
        units = sorted({DU.unit_key({"BFMD_SINGLES_HITS": "BFMD_SINGLES",
                                     "BFMD_DOUBLES_HITS": "BFMD_DOUBLES",
                                     "HIGH_SERVE_CONTACT": "HIGH_SERVE"}.get(name, name),
                                    r["video_key"] if name != "HIGH_SERVE_CONTACT"
                                    else r["video_sha256"], None) for r in recs})
        srcs[name] = {"review_levels": {r["review_level"] for r in recs} or
                      {meta.get("review_level")} - {None},
                      "usages": {(r.get("rights") or {}).get("usage") for r in recs},
                      "units": units, "records": len(recs),
                      "live_perception": name in ("BFMD_SINGLES_HITS", "BFMD_DOUBLES_HITS",
                                                  "HIGH_SERVE_CONTACT")}
    g = TD.training_gate(srcs)
    g["generated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    g["records_per_source"] = {k: v["records"] for k, v in srcs.items()}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "gate.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(g, fh, indent=1, default=list)
    print(json.dumps(g, indent=1, default=list))
    return 0


def cmd_dry_run():
    from streamlit_app.services.contact_stroke_service import court_frame_for
    from src.contact_events import feature_contract_v2 as FC
    d_recs, _ = A.bfmd_doubles()
    by = collections.defaultdict(list)
    for r in d_recs:
        by[r["video_key"]].append(r)
    plan = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics",
                                       "dev_sample_plan.json"), encoding="utf-8"))
    table = DU.used()
    kinds, missing, units, dropped = collections.Counter(), collections.Counter(), 0, 0
    names = FC.feature_names(True)
    n_samples = 0
    for u in plan["units"]:
        key = DU.unit_key("BFMD_DOUBLES", u["match"], u["span"])
        if "CONSUMED_FINAL_TEST" in DU.usages_of(key, table):
            raise SystemExit(f"refused: {u['unit_id']} overlaps a consumed final test")
        g = json.load(gzip.open(os.path.join(ROOT, "outputs", "contact_stroke", "diagnostics",
                                             "perception", u["unit_id"] + ".json.gz"),
                                "rt", encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        court = court_frame_for(u["unit_id"], recs)
        if court is None:
            continue
        a, b = u["interval"]
        truth = [r["frame"] for r in by[u["match"]] if r["event_type"] == "CONTACT"
                 and a <= r["frame"] <= b]
        other = {r["frame"]: r["event_type"] for r in by[u["match"]]
                 if r["event_type"] != "CONTACT" and a <= r["frame"] <= b}
        out = TD.build_windows(recs, truth, other, (max(a, g["span"][0] + 15),
                                                    min(b, g["span"][1] - 15)), fps, court)
        units += 1
        dropped += out["dropped_no_evidence"]
        for s in out["samples"]:
            n_samples += 1
            kinds[s["kind"].split("_")[0] if s["kind"].startswith("HARD") else s["kind"]] += 1
            x = s["x"]
            for j, name in enumerate(names[96:]):
                col = x[:, 96 + j]
                missing[name] += int(sum(1 for v in col if v != v))       # NaN count
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "status": "DRY_RUN_NOT_FOR_TRAINING",
           "why": "the training gate is BLOCKED (outputs/contact_stroke/training/gate.json)",
           "units": units, "samples": n_samples, "by_kind": dict(kinds),
           "dropped_no_evidence": dropped, "feature_contract": FC.CONTRACT_VERSION,
           "feature_count": len(names), "window_frames": 31,
           "nan_cells_in_v2_extra_features": dict(missing),
           "tensors_written": False}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, "dry_run_manifest.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps(doc, indent=1))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=("gate", "dry-run"))
    a = ap.parse_args(argv)
    return cmd_gate() if a.cmd == "gate" else cmd_dry_run()


if __name__ == "__main__":
    raise SystemExit(main())
