"""
Descriptive check of the two-sided crossing evidence on the MODEL-LABELLED real crossings
(development evidence only; nothing here is a calibration or a decision).

    python scripts/hybrid_crossing_evidence_signs.py

For every crossing event on the labelled clips, the share of measured channels whose
statistic points the right way (CONTINUE > 0, SWAP < 0) by the model-made labels.
Writes outputs/hybrid_identity/resolution/evidence_signs.json.
"""
import collections
import importlib.util
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)
sys.path.insert(0, ROOT)
spec = importlib.util.spec_from_file_location("cal", os.path.join(ROOT, "scripts", "hybrid_crossing_calibration.py"))
CAL = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CAL)
from src.identity.hybrid import crossing_evidence as CE  # noqa: E402

pre = json.load(open(CAL.PREREG, encoding="utf-8"))
rows = []
for name in ("upload_85833c4c32", "heldout_compilation_560", "heldout_ashith_1000",
             "video5_s0", "upload_0e46ae10d1"):
    d = CAL.clip_data(name, pre)
    for ev in d["events"]:
        rows.append({"clip": name, "id": ev["event_id"], "truth": ev.get("truth_model_made"),
                     "people": ev.get("truth_people"), "S": ev["statistic"],
                     "same_half": ev["same_half"], "continue": ev["both_continue"],
                     "samples": ev["samples"]})
json.dump(rows, open(os.path.join(ROOT, "outputs", "hybrid_identity", "resolution", "evidence_signs.json"), "w"), indent=0, default=str)
for truth in ("CONTINUE", "SWAP"):
    sel = [r for r in rows if r["truth"] == truth]
    print(truth, len(sel))
    for c in CE.CHANNELS:
        v = [r["S"][c] for r in sel if r["S"].get(c) is not None]
        print(f"   {c:15s} measured {len(v):3d}  favour CONTINUE {sum(1 for x in v if x > 0):3d}  favour SWAP {sum(1 for x in v if x < 0):3d}")
for r in rows:
    if r["truth"] == "SWAP":
        print("SWAP event", r["clip"], r["id"], r["people"], {k: (round(v, 3) if v is not None else None) for k, v in r["S"].items()}, r["samples"])
