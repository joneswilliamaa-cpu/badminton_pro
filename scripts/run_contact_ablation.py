"""
Feature ablation for the contact detector (Phase 16), plus the association ablation.

    .venv313/Scripts/python.exe scripts/run_contact_ablation.py

WHAT IS HELD FIXED AND WHY
    Same cached windows, same split, same architecture (`tcn`, the winner of the architecture
    comparison), same training schedule, same seed. Only the FEATURE MASK changes. The mask is
    applied AFTER standardisation, so a removed channel is set to its training mean rather than
    to a raw zero - a raw zero is a real, informative value on a signed feature and would leak.

    Each arm's decision threshold is RECALIBRATED on validation, because an arm that sees less
    is entitled to a different operating point and reusing the full model's threshold would
    understate the weaker arms rather than measure them.

D AND E ARE THE SAME ARM, BY CONSTRUCTION
    Phase 16's ladder ends `D_pose_player_shuttle` then `E_full`, which differ only if there is
    a feature group left to add at E. There is not: the only group that would have distinguished
    them is RACKET, and there are no racket features in this build at all, because BFMD carries
    zero racket annotations. So `ABLATION_ARMS["D_pose_player_shuttle"]` and
    `ABLATION_ARMS["E_full"]` are identical tuples and the two arms are the same model. This is
    reported as an identity rather than trained twice and presented as two results that happen
    to agree.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

PY = os.path.join(ROOT, ".venv313", "Scripts", "python.exe")
OUT = os.path.join(ROOT, "outputs", "contact_eval")

# In ladder order. E_full is already trained; D is identical to it and is not retrained.
ARMS = ("A_shuttle_only", "B_shuttle_interaction", "C_player_shuttle", "E_full")


def run(cmd, log_path) -> int:
    print(f"    $ {' '.join(os.path.basename(c) if c == PY else c for c in cmd)}",
          file=sys.stderr, flush=True)
    with io.open(log_path, "w", encoding="utf-8") as fh:
        p = subprocess.run(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
    return p.returncode


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", default="offline")
    ap.add_argument("--half", type=int, default=15)
    ap.add_argument("--arch", default="tcn")
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--skip-train", action="store_true")
    ap.add_argument("--arms", nargs="*", default=list(ARMS))
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")
    os.makedirs(OUT, exist_ok=True)
    logs = os.path.join(ROOT, "outputs", "ablation_logs")
    os.makedirs(logs, exist_ok=True)

    for arm in a.arms:
        ck = os.path.join(ROOT, "outputs", "contact_models",
                          f"contact_{a.mode}_h{a.half}_{a.arch}_{arm}.pt")
        ev = os.path.join(OUT, f"contact_{a.mode}_h{a.half}_{a.arch}_{arm}_events.json")
        print(f"\n=== arm {arm}", file=sys.stderr, flush=True)
        if not a.skip_train and not (arm == "E_full" and os.path.exists(ck)):
            t0 = time.perf_counter()
            rc = run([PY, "-m", "src.contact.train", "--mode", a.mode,
                      "--half", str(a.half), "--arch", a.arch,
                      "--epochs", str(a.epochs), "--ablation-arm", arm],
                     os.path.join(logs, f"train_{arm}.log"))
            print(f"    train rc={rc} in {time.perf_counter()-t0:.0f}s",
                  file=sys.stderr, flush=True)
            if rc != 0:
                print(f"    see {logs}\\train_{arm}.log", file=sys.stderr)
                return rc
        if not os.path.exists(ev) or arm != "E_full":
            t0 = time.perf_counter()
            rc = run([PY, "scripts/eval_contact_events.py", "--mode", a.mode,
                      "--half", str(a.half), "--arch", a.arch, "--arm", arm],
                     os.path.join(logs, f"eval_{arm}.log"))
            print(f"    eval rc={rc} in {time.perf_counter()-t0:.0f}s",
                  file=sys.stderr, flush=True)
            if rc != 0:
                print(f"    see {logs}\\eval_{arm}.log", file=sys.stderr)
                return rc

    # ---------------- collect
    import src.contact.features as CF
    rows = []
    for arm in ARMS:
        p = os.path.join(OUT, f"contact_{a.mode}_h{a.half}_{a.arch}_{arm}_events.json")
        if not os.path.exists(p):
            continue
        with io.open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        kept = sorted({n for g in CF.ABLATION_ARMS[arm] for n in CF.FEATURE_GROUPS[g]})
        row = {"arm": arm, "groups": list(CF.ABLATION_ARMS[arm]),
               "features_visible": len(kept),
               "features_total": CF.FEATURE_COUNT,
               "threshold": d["event_threshold"]}
        for part in ("val", "test", "unseen_video_test"):
            agg = d["partitions"][part]["aggregate"]
            row[part] = {"precision": agg["precision"], "recall": agg["recall"],
                         "f1": agg["f1"],
                         "temporal_mae_frames": agg["temporal_error"]["mean_abs_frames"],
                         "side_accuracy": agg["player_association"]["side_accuracy"]}
        rows.append(row)

    summary = {
        "what_this_measures": ("which feature groups the contact detector's recall actually "
                               "depends on, with everything except the visible feature set "
                               "held fixed"),
        "architecture": a.arch,
        "window_mode": a.mode,
        "half_window_frames": a.half,
        "masking": ("applied after standardisation, so a removed channel equals the training "
                    "mean; the dataset is never re-extracted per arm"),
        "threshold_protocol": "recalibrated on validation for every arm, independently",
        "racket_features_in_any_arm": 0,
        "D_equals_E": (list(CF.ABLATION_ARMS["D_pose_player_shuttle"])
                       == list(CF.ABLATION_ARMS["E_full"])),
        "D_equals_E_reason": ("the only group that would separate them is racket, and this "
                              "build has no racket features because BFMD carries no racket "
                              "annotations"),
        "feature_group_sizes": {g: len(v) for g, v in CF.FEATURE_GROUPS.items()},
        "arms": rows,
    }
    path = os.path.join(OUT, "contact_ablation.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, ensure_ascii=False)

    hdr = (f"{'arm':<24}{'feat':>6}{'thr':>6}{'val F1':>9}{'test F1':>9}"
           f"{'unseen R':>10}{'unseen P':>10}{'unseen F1':>11}{'MAE f':>8}")
    print("\n" + hdr)
    print("-" * len(hdr))
    for r in rows:
        u = r["unseen_video_test"]
        print(f"{r['arm']:<24}{r['features_visible']:>6}{r['threshold']:>6.2f}"
              f"{r['val']['f1']:>9.4f}{r['test']['f1']:>9.4f}"
              f"{u['recall']:>10.4f}{u['precision']:>10.4f}{u['f1']:>11.4f}"
              f"{u['temporal_mae_frames']:>8.3f}")
    print(f"\nwrote {os.path.relpath(path, ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
