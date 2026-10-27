"""
Rally integration, observed on the DEV doubles units only.

    python scripts/contact_rally_integration.py   # writes outputs/contact_stroke/rally_integration_dev.json

Runs the candidate layer, then the existing rally segmenter through `rally_adapter` under both
adapter policies, with the adapter enabled IN MEMORY (the shipped config stays disabled), and
compares each predicted rally with the annotated Rally interval of that unit. DEV only: the
FINAL_TEST units are read once, by the contact evaluation, and by nothing else.
"""
from __future__ import annotations

import gzip
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import candidates as C                         # noqa: E402
from src.contact_events import rally_adapter as RA                     # noqa: E402

PLAN = os.path.join(ROOT, "outputs", "contact_stroke", "eval", "plan.json")
PERC = os.path.join(ROOT, "outputs", "contact_stroke", "eval", "perception")
OUT = os.path.join(ROOT, "outputs", "contact_stroke", "rally_integration_dev.json")


def main():
    from src.contact import detect as CDET
    from src.rally.calibrate import load_policy
    from streamlit_app.services.contact_stroke_service import CONTACT_CHECKPOINT, court_frame_for
    plan = json.load(open(PLAN, encoding="utf-8"))
    det = CDET.ContactDetector.load(CONTACT_CHECKPOINT, expect_mode="offline")
    policy = load_policy("BFMD")
    rows = []
    for u in plan["doubles"]["units"]:
        if u["split"] != "DEV":
            continue
        g = json.load(gzip.open(os.path.join(PERC, u["unit_id"] + ".json.gz"), "rt",
                                encoding="utf-8"))
        recs, fps = g["records"], float(g["fps"])
        court = court_frame_for(u["unit_id"], recs)
        if court is None:
            rows.append({"unit_id": u["unit_id"], "status": "NO_COURT"})
            continue
        res = C.build(det, recs, fps, u["unit_id"], court)
        a, b = u["interval"]
        row = {"unit_id": u["unit_id"], "annotated_rally": [a, b], "fps": fps,
               "candidates": {s: sum(1 for c in res["candidates"] if c["status"] == s)
                              for s in C.STATUSES}, "policies": {}}
        for pol in ("CONFIRMED_ONLY", "PRODUCTION_EQUIVALENT"):
            cfg = {"enabled": True, "mode": "experimental", "policy": pol,
                   "dedup_window_seconds": 0.2}
            out = RA.segment(recs, res["candidates"], fps, u["unit_id"], cfg, policy)
            rallies = [{"start": r["start_frame"], "end": r["end_frame"],
                        "start_error_s": round((r["start_frame"] - a) / fps, 3),
                        "end_error_s": round((r["end_frame"] - b) / fps, 3),
                        "contacts": len(r["contacts"]),
                        "contacts_with_provenance": sum(1 for c in r["contacts"]
                                                        if c.get("provenance")),
                        "excluded_candidates_inside": len(r["excluded_candidates"]),
                        "any_unresolved": r["contact_uncertainty"]["any_unresolved"]}
                       for r in out["rallies"]]
            row["policies"][pol] = {"rallies": rallies, "passed": out["adapter"]["passed"],
                                    "duplicates_merged": len(out["adapter"]
                                                             ["duplicates_merged"]),
                                    "contacts_outside_any_rally": len(
                                        out["contacts_outside_any_rally"])}
        rows.append(row)
        print(json.dumps(row), flush=True)
    doc = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "split": "DEV",
           "note": ("observe-only. The adapter is enabled in memory for this run; "
                    "config/contact_candidates.experimental.json stays disabled"),
           "units": rows}
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
