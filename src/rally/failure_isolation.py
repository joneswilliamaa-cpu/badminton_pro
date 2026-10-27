"""
Failure isolation experiments (Phase 17).

THE THREE REQUIREMENTS, AND HOW EACH IS TESTED BY DELETING EVIDENCE

    "A single bad stroke classification must NOT destroy rally segmentation."
        Every stroke label in the stream is replaced - with None, and with a wrong label -
        and the boundaries are compared byte for byte. They must be identical, because no
        transition reads a stroke label.

    "A missed shuttle detection must NOT automatically terminate a rally."
        A fraction of shuttle detections is deleted at random, at rising rates, and the
        rally F1 and boundary error are remeasured. A rule that ended a rally on the first
        missing detection would collapse immediately; this measures how far it actually
        degrades.

    "A missed contact event must NOT automatically terminate a rally."
        The same, on contacts.

    Both are then deleted TOGETHER, because the end condition ANDs the two clocks and the
    interesting case is when both signals thin out at once.

WHY DELETION AND NOT SIMULATION
    Deleting a real detection produces exactly the evidence a detector dropout produces:
    an absent observation. Synthesising a plausible-but-wrong detection would be inventing
    data, and the resulting number would measure the invention.

SEEDED, SO A RUN CAN BE REPEATED
    Every drop uses a seeded RNG and the seed is recorded with the result.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import io
import json
import os
import random
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.rally import BOUNDARY_GROUND_TRUTH                            # noqa: E402
from src.rally import evaluate as EV                                   # noqa: E402
from src.rally import rally_corpus_loader as RC                        # noqa: E402
from src.rally import segmenter as SEG                                 # noqa: E402
from src.rally import state_machine as SM                              # noqa: E402
from src.rally.calibrate import (IOU_THRESHOLD, OUT_DIR,               # noqa: E402
                                 TOLERANCE_FRAMES, load_policy)

ISOLATION_VERSION = "rally_failure_isolation/1"
DEFAULT_SEED = 20260918
DROP_RATES = (0.0, 0.1, 0.2, 0.3, 0.5, 0.7, 0.9)


def drop_shuttle(stream: Sequence[SM.FrameEvidence], rate: float,
                 seed: int = DEFAULT_SEED) -> List[SM.FrameEvidence]:
    """Delete a fraction of shuttle detections. The frame stays; the detection goes."""
    rng = random.Random(seed)
    return [dataclasses.replace(e, shuttle_present=False)
            if (e.shuttle_present and rng.random() < rate) else e
            for e in stream]


def drop_contacts(stream: Sequence[SM.FrameEvidence], rate: float,
                  seed: int = DEFAULT_SEED) -> List[SM.FrameEvidence]:
    """Delete a fraction of contact events."""
    rng = random.Random(seed)
    return [dataclasses.replace(e, contact=False, player_id=None, side=None)
            if (e.contact and rng.random() < rate) else e
            for e in stream]


def blank_stroke_labels(stream: Sequence[SM.FrameEvidence]
                        ) -> List[SM.FrameEvidence]:
    return [dataclasses.replace(e, stroke_label=None, stroke_confidence=None)
            for e in stream]


def corrupt_stroke_labels(stream: Sequence[SM.FrameEvidence],
                          label: str = "WRONG_LABEL_ON_PURPOSE"
                          ) -> List[SM.FrameEvidence]:
    return [dataclasses.replace(e, stroke_label=label, stroke_confidence=0.01)
            if e.contact else e for e in stream]


def _boundaries(out: Dict[str, Any]) -> List[tuple]:
    return [(r["start_frame"], r["end_frame"]) for r in out["rallies"]]


def stroke_independence(stream: Sequence[SM.FrameEvidence], video_id: str,
                        policy: Dict[str, Any], fps: float = 30.0) -> Dict[str, Any]:
    """
    Boundaries must be identical with real labels, no labels and wrong labels.

    This is the strongest form of the requirement: not "degrades gracefully" but
    "structurally cannot be affected", because no transition reads the field.
    """
    base = SEG.segment(stream, video_id, policy, fps)
    blank = SEG.segment(blank_stroke_labels(stream), video_id, policy, fps)
    wrong = SEG.segment(corrupt_stroke_labels(stream), video_id, policy, fps)
    b0, b1, b2 = _boundaries(base), _boundaries(blank), _boundaries(wrong)
    return {
        "rallies_with_real_labels": len(b0),
        "rallies_with_no_labels": len(b1),
        "rallies_with_wrong_labels": len(b2),
        "boundaries_identical_when_labels_removed": b0 == b1,
        "boundaries_identical_when_labels_corrupted": b0 == b2,
        "requirement_met": b0 == b1 == b2,
        "why": ("no transition in the state machine reads stroke_label; it is carried on "
                "the record only"),
    }


def evidence_degradation(stream: Sequence[SM.FrameEvidence], video_id: str,
                         truth: Sequence[dict], policy: Dict[str, Any],
                         fps: float = 30.0, rates: Sequence[float] = DROP_RATES,
                         seed: int = DEFAULT_SEED) -> Dict[str, Any]:
    """Rally F1 and boundary error as shuttle and contact evidence are deleted."""
    def score(s):
        out = SEG.segment(s, video_id, policy, fps)
        m = EV.evaluate_video(truth, out["rallies"], video_id, IOU_THRESHOLD,
                              TOLERANCE_FRAMES, fps)
        return {
            "predicted_rallies": m["predicted_rallies"],
            "rally_f1": m["rally_f1"],
            "rally_precision": m["rally_precision"],
            "rally_recall": m["rally_recall"],
            "temporal_iou_mean": m["temporal_iou_mean"],
            "start_mean_abs_frames": m["start_frame_error"]["mean_abs_frames"],
            "end_mean_abs_frames": m["end_frame_error"]["mean_abs_frames"],
            "over_segmentation_rate": m["over_segmentation_rate"],
            "under_segmentation_rate": m["under_segmentation_rate"],
        }

    out: Dict[str, Any] = {"seed": seed, "annotated_rallies": len(truth),
                           "rates": list(rates)}
    for name, fn in (("shuttle_dropped", drop_shuttle),
                     ("contacts_dropped", drop_contacts)):
        rows = []
        for r in rates:
            s = fn(stream, r, seed) if r > 0 else list(stream)
            rows.append(dict(score(s), drop_rate=r))
        out[name] = rows
    both = []
    for r in rates:
        s = list(stream)
        if r > 0:
            s = drop_contacts(drop_shuttle(s, r, seed), r, seed + 1)
        both.append(dict(score(s), drop_rate=r))
    out["both_dropped"] = both
    return out


def run(video_id: Optional[str] = None, dataset: str = "BFMD", fps: float = 30.0,
        partition: str = "test", out_dir: str = OUT_DIR,
        seed: int = DEFAULT_SEED, verbose: bool = True) -> Dict[str, Any]:
    """
    Run every isolation experiment on a held-out video.

    Held out on purpose: the policy was calibrated on TRAIN, so measuring robustness on a
    training video would flatter it.
    """
    policy = load_policy(dataset, out_dir)
    if video_id is None:
        vids = RC.videos_for(partition, dataset)
        if not vids:
            raise RuntimeError(f"no {dataset} videos in {partition!r}")
        video_id = vids[0]
    if verbose:
        print(f"  isolation on {video_id[:52]} ({partition})", file=sys.stderr)
    stream, meta = SEG.evidence_from_annotations(video_id, dataset, fps)
    truth = [r for r in SEG.ground_truth_records(video_id, dataset, fps)
             if r.get("boundary_source") == BOUNDARY_GROUND_TRUTH]

    report = {
        "isolation_version": ISOLATION_VERSION,
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "video_id": video_id,
        "partition": partition,
        "dataset": dataset,
        "fps": fps,
        "policy": policy,
        "policy_provenance": "calibrated on TRAIN videos; this video is held out",
        "evidence": meta,
        "stroke_independence": stroke_independence(stream, video_id, policy, fps),
        "evidence_degradation": evidence_degradation(stream, video_id, truth, policy,
                                                     fps, DROP_RATES, seed),
        "method": ("evidence is DELETED, never synthesised: a deleted detection is exactly "
                   "what a detector dropout produces, and a fabricated one would make the "
                   "number measure the fabrication"),
    }
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"{dataset}_rally_failure_isolation.json")
    with io.open(path, "w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=1, ensure_ascii=False)
    report["report_file"] = os.path.relpath(path, ROOT).replace("\\", "/")
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dataset", default="BFMD")
    ap.add_argument("--video-id", default=None)
    ap.add_argument("--partition", default="test")
    ap.add_argument("--fps", type=float, default=30.0)
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out-dir", default=OUT_DIR)
    a = ap.parse_args(argv)
    rep = run(a.video_id, a.dataset, a.fps, a.partition, a.out_dir, a.seed)
    sys.stdout.reconfigure(encoding="utf-8")
    d = rep["evidence_degradation"]
    print(json.dumps({
        "video_id": rep["video_id"],
        "annotated_rallies": d["annotated_rallies"],
        "stroke_independence": rep["stroke_independence"],
        "shuttle_dropped": [{k: r[k] for k in
                             ("drop_rate", "predicted_rallies", "rally_f1",
                              "temporal_iou_mean", "start_mean_abs_frames")}
                            for r in d["shuttle_dropped"]],
        "contacts_dropped": [{k: r[k] for k in
                              ("drop_rate", "predicted_rallies", "rally_f1",
                               "temporal_iou_mean", "start_mean_abs_frames")}
                             for r in d["contacts_dropped"]],
        "both_dropped": [{k: r[k] for k in
                          ("drop_rate", "predicted_rallies", "rally_f1",
                           "temporal_iou_mean")}
                         for r in d["both_dropped"]],
        "report_file": rep["report_file"],
    }, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
