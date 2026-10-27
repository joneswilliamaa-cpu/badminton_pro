"""
Event-level contact evaluation: calibrate on validation, then measure val/test/unseen.

    .venv313/Scripts/python.exe scripts/eval_contact_events.py
    .venv313/Scripts/python.exe scripts/eval_contact_events.py --mode online

THE ONE NUMBER THIS PRODUCES
    Event recall after temporal NMS, which is the quantity the 27% baseline was measured in.
    Frame-level numbers live in the training report and are not comparable.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact import dataset as CD
from src.contact import detect as CDET
from src.contact import evaluate as CE
from src.contact import features as CF

OUT_DIR = os.path.join(ROOT, "outputs", "contact_eval")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--mode", default=CF.MODE_OFFLINE, choices=list(CF.WINDOW_MODES))
    ap.add_argument("--half", type=int, default=CF.DEFAULT_HALF)
    ap.add_argument("--arch", default="tcn")
    ap.add_argument("--arm", default="E_full")
    ap.add_argument("--tolerance", type=int, default=CE.EVENT_TOLERANCE)
    ap.add_argument("--nms-window", type=int, default=CDET.DEFAULT_NMS_WINDOW)
    ap.add_argument("--threshold", type=float, default=None,
                    help="skip calibration and use this value (for ablation arms)")
    ap.add_argument("--no-alternation", action="store_true",
                    help="disable the sequence prior entirely, so the per-contact geometric "
                         "association is what the detector emits")
    ap.add_argument("--decoder", default="viterbi", choices=("viterbi", "alternating"),
                    help="viterbi uses the measured gap-dependent transition; alternating is "
                         "the strict two-hypothesis baseline")
    ap.add_argument("--partitions", nargs="*",
                    default=["val", "test", "unseen_video_test"])
    ap.add_argument("--out-dir", default=OUT_DIR)
    a = ap.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8")

    ckpt = os.path.join(ROOT, "outputs", "contact_models",
                        f"contact_{a.mode}_h{a.half}_{a.arch}_{a.arm}.pt")
    det = CDET.ContactDetector.load(ckpt, threshold=a.threshold,
                                    expect_mode=a.mode, nms_window=a.nms_window,
                                    use_alternation=not a.no_alternation,
                                    decoder=a.decoder)

    if a.threshold is None:
        val_videos = CD.videos_for("val")
        cal = CE.calibrate_event_threshold(det, val_videos, 30.0, a.tolerance)
        det.threshold = float(cal["selected"]["threshold"])
        det.threshold_level = "event"
        det.threshold_source = "calibrated in this run on validation"
        # PERSISTED beside the checkpoint. Without this the end-to-end run would load the
        # checkpoint's FRAME-level threshold and operate at a point no report measures.
        sidecar = CDET.save_event_threshold(ckpt, det.threshold, cal, a.tolerance,
                                           a.nms_window)
        print(f"  event threshold {det.threshold} persisted to "
              f"{os.path.relpath(sidecar, ROOT)}", file=sys.stderr)
    else:
        cal = {"selected": {"threshold": a.threshold},
               "selection_rule": "supplied on the command line",
               "selected_on": "not calibrated in this run"}

    parts = {p: CE.evaluate_partition(det, p, det.threshold, 30.0, a.tolerance)
             for p in a.partitions}

    report = {
        "evaluator_version": CE.EVALUATOR_VERSION,
        "generated_at": CE._now(),
        "model": det.describe(),
        "checkpoint": os.path.relpath(ckpt, ROOT).replace("\\", "/"),
        "event_threshold": det.threshold,
        "event_threshold_calibration": cal,
        "tolerance_frames": a.tolerance,
        "tolerance_justification": (
            "5 frames = 167 ms at 30 fps. The stroke classifier degrades under 0.02 macro-F1 "
            "at +-2 frames and 0.08 at +-6, so 5 frames is the band inside which a contact is "
            "still useful downstream."),
        "nms_window_frames": a.nms_window,
        "partitions": parts,
        "level": "EVENT level, after temporal NMS. Comparable to the 27% baseline.",
    }
    os.makedirs(a.out_dir, exist_ok=True)
    suffix = ("_noassoc" if a.no_alternation
              else ("" if a.decoder == "viterbi" else f"_{a.decoder}"))
    path = os.path.join(a.out_dir,
                        f"contact_{a.mode}_h{a.half}_{a.arch}_{a.arm}{suffix}_events.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)

    print(json.dumps({
        "model": {k: det.describe()[k] for k in
                  ("architecture", "window_mode", "causal_safe", "window_frames",
                   "parameters", "racket_features")},
        "event_threshold": det.threshold,
        "threshold_rule": cal.get("selection_rule"),
        "tolerance_frames": a.tolerance,
        "partitions": {p: {
            "videos": v["videos"],
            "annotated_contacts": v["aggregate"]["annotated_contacts"],
            "predicted_events": v["aggregate"]["predicted_events"],
            "precision": v["aggregate"]["precision"],
            "recall": v["aggregate"]["recall"],
            "f1": v["aggregate"]["f1"],
            "recall_per_video": v["aggregate"]["recall_per_video"],
            "temporal_error": v["aggregate"]["temporal_error"],
            "player_association": v["aggregate"]["player_association"],
            "per_stroke": v["aggregate"]["per_stroke"],
        } for p, v in parts.items()},
        "written": os.path.relpath(path, ROOT).replace("\\", "/"),
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
