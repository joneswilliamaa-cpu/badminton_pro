"""
Contact ground-truth audit (Phase 2): which contact labels exist, who made them, how they were
reviewed, how precise they are in time, what they can be used for, and whether their frame
numbers line up with the perception pipeline's.

    python scripts/contact_gt_audit.py            # writes outputs/contact_stroke/contact_gt_audit.json

Reads every source through `src.contact_events.gt_adapters` (read-only), validates with
`gt_schema.validate`, and runs a FRAME-ALIGNMENT check on a seeded sample of high-serve marks:
the labelled frame is decoded three ways - the annotation app's direct seek, the pipeline's
seek-then-read (`VideoReader`), and a sequential decode from frame 0 (the reference) - and the
three images are compared. No detector output is read.
"""
from __future__ import annotations

import collections
import hashlib
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import gt_adapters as A                        # noqa: E402
from src.contact_events import gt_schema as G                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "contact_stroke", "contact_gt_audit.json")
SEED = "contact-gt-alignment-2026-10-10"
ALIGN_SAMPLE = 6


def _thumb(img):
    import cv2
    return hashlib.sha256(cv2.resize(img, (64, 36)).tobytes()).hexdigest()[:12]


def alignment(path, frame, lead=40, radius=12):
    import cv2
    ref = {}
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    for i in range(frame + radius + 1):
        ok, img = cap.read()
        if not ok:
            break
        if i >= frame - radius:
            ref[i] = _thumb(img)
    cap.release()
    inv = {v: k for k, v in ref.items()}
    cap = cv2.VideoCapture(path)
    cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame))
    ok, img = cap.read()
    cap.release()
    app = inv.get(_thumb(img)) if ok else None
    cap = cv2.VideoCapture(path)
    off = int(((frame - lead) / fps) * fps)
    cap.set(cv2.CAP_PROP_POS_FRAMES, off)
    img = None
    for _ in range(frame - off + 1):
        ok, img = cap.read()
    cap.release()
    pipe = inv.get(_thumb(img)) if img is not None else None
    return {"labelled_frame": frame, "fps": fps,
            "annotation_app_decodes_true_frame": app,
            "pipeline_decodes_true_frame": pipe,
            # what evaluation needs: the human mark and the perception record show the SAME
            # image under the same index (both may differ from a sequential count on a
            # variable-frame-rate file and still agree with each other)
            "app_and_pipeline_agree": app is not None and app == pipe,
            "aligned": app == frame and pipe == frame}


def main():
    t0 = time.time()
    sources = A.all_sources()
    out = {"generated_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "schema": G.SCHEMA,
           "sources": {}, "refused_sources": G.REFUSED_SOURCES}
    for name, (recs, meta) in sources.items():
        v = G.validate(recs)
        out["sources"][name] = {
            "meta": {k: m for k, m in meta.items()},
            "records": len(recs),
            "by_event_type": dict(collections.Counter(r["event_type"] for r in recs)),
            "by_role": dict(collections.Counter(r["contact_role"] for r in recs
                                                if r["event_type"] == "CONTACT")),
            "by_observability": dict(collections.Counter(r["observability"] for r in recs)),
            "by_coverage": dict(collections.Counter(r["coverage_kind"] for r in recs)),
            "temporal_precision_frames": sorted({r["temporal_precision_frames"]
                                                 for r in recs} - {None}),
            "videos": len({r["video_key"] for r in recs}),
            "validation": {"problems": v["problems"][:20], "warnings": v["warnings"][:20],
                           "counts": v["counts"]},
            "fingerprint": G.fingerprint(recs) if recs else None}
    # ---- frame alignment on a seeded sample: one event from each of the first N videos
    hs, _ = sources["HIGH_SERVE_CONTACT"]
    by_video = collections.defaultdict(list)
    for r in hs:
        if isinstance(r["frame"], int) and (r["source_ref"] or {}).get("video_path"):
            by_video[r["video_sha256"]].append(r)
    order = sorted(by_video, key=lambda s: hashlib.sha256(f"{SEED}|{s}".encode()).hexdigest())
    checks = []
    for s in order[:ALIGN_SAMPLE]:
        r = sorted(by_video[s], key=lambda x: x["frame"])[0]
        path = os.path.join(ROOT, r["source_ref"]["video_path"])
        if not os.path.exists(path):
            checks.append({"event": r["source_ref"]["event_id"], "status": "VIDEO_MISSING"})
            continue
        c = alignment(path, r["frame"])
        c["event"] = r["source_ref"]["event_id"]
        checks.append(c)
        print("alignment", c, flush=True)
    out["frame_alignment"] = {
        "method": ("decode the labelled frame by the annotation app's direct seek "
                   "(CAP_PROP_POS_FRAMES=f) and by the pipeline's seek-then-read "
                   "(VideoReader), and compare with a sequential decode from frame 0"),
        "sample": f"one event from each of the first {ALIGN_SAMPLE} videos in seeded order "
                  f"({SEED})", "checks": checks,
        "all_aligned": all(c.get("aligned") for c in checks) if checks else None,
        "all_app_and_pipeline_agree": (all(c.get("app_and_pipeline_agree") for c in checks)
                                       if checks else None),
        "full_check": ("scripts/contact_candidate_eval.py clock checks EVERY high-serve "
                       "event: outputs/contact_stroke/eval/clock_check.json")}
    pg = os.path.join(ROOT, "outputs", "phase5g", "contact_validation.json")
    if os.path.exists(pg):
        d = json.load(open(pg, encoding="utf-8"))
        out["flight_onset"] = {
            "definition": ("scripts/phase5b_serve_seed.flight_onset: the first frame at which "
                           "the shuttle is within 0.6 x hitter-box height of the hitter and "
                           "then moves >= 0.15 x box height (and >= 6 px) away, seen in >= 3 "
                           "of the next 4 frames"),
            "what_it_measures": "shuttle departure from the hitter, from detections",
            "equivalent_to_racket_contact": False,
            "evidence": {"reference": d.get("reference"), "overall": d.get("overall"),
                         "gate": "PASS iff >= 90 % within +-3 frames; FAILED"}}
    out["seconds"] = round(time.time() - t0, 1)
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(out, fh, indent=1, default=str)
    print("written", OUT)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
