"""Summarise every contact training report on disk."""
from __future__ import annotations

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding="utf-8")

paths = sorted(glob.glob(os.path.join(ROOT, "outputs", "contact_models",
                                      "*_training_report.json")))
if not paths:
    print("no training reports yet")
    raise SystemExit(0)

for p in paths:
    d = json.load(io.open(p, encoding="utf-8"))
    w = d["window"]
    print(f"======== {os.path.basename(p)} ========")
    print(f"  mode={w['window_mode']} T={w['window_length_frames']} "
          f"future={w['uses_future_frames']} arm={d['ranking'][0].get('architecture')}"
          f"  selected={d['selected_architecture']}")
    print(f"  {'arch':6s} {'thr':>5s} {'P':>8s} {'R':>8s} {'F1':>8s} {'AP':>8s} "
          f"{'params':>9s}")
    for r in d["ranking"]:
        print(f"  {r['architecture']:6s} {r['threshold']:5.2f} "
              f"{r['val_precision']:8.4f} {r['val_recall']:8.4f} {r['val_f1']:8.4f} "
              f"{r['val_average_precision']:8.4f} {(r['parameters'] or 0):9d}")
    sel = d["selected_architecture"]
    m = d["models"][sel]
    if "description" in m:
        print(f"  selected desc: {json.dumps(m['description'])}")
    if "pos_weight" in m:
        print(f"  pos_weight={m['pos_weight']} best_epoch={m.get('best_epoch')} "
              f"secs={m.get('train_seconds')}")
    print(f"  selection: {d['selection_metric']}")
    print(f"  level: {d['level'][:90]}")
    print()

# The detailed sweep for the primary configuration only
primary = os.path.join(ROOT, "outputs", "contact_models",
                       "contact_offline_h15_E_full_training_report.json")
if os.path.exists(primary):
    d = json.load(io.open(primary, encoding="utf-8"))
    sel = d["selected_architecture"]
    print(f"==== validation threshold sweep, offline h15, {sel} ====")
    print(f"  {'thr':>5s} {'P':>8s} {'R':>8s} {'F1':>8s} {'tp':>6s} {'fp':>7s} {'fn':>6s}")
    for r in d["models"][sel]["val_threshold_sweep"]["rows"]:
        print(f"  {r['threshold']:5.2f} {r['precision']:8.4f} {r['recall']:8.4f} "
              f"{r['f1']:8.4f} {r['tp']:6d} {r['fp']:7d} {r['fn']:6d}")
    print(f"  rule baseline d0 = {d['models']['rule']['d0']}")
