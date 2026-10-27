"""
Annotation QC - run BEFORE the lock. It reports and never repairs: an ERROR blocks the lock until
the reviewer fixes it in the annotation app (re-annotate or withdraw the event); a WARNING is
reported in the lock and the final report.

ERRORS   missing video id / event id / reviewer / ground truth; video not ACCEPTED by the leakage
         check; label outside the allowed vocabulary; serve-flag inconsistency; stroke label
         without a hitter side; contact frame outside the video; timestamp inconsistent with the
         frame; two events at ONE contact frame; overlapping duplicate events (same video,
         contacts <= OVERLAP_FRAMES apart - the same stroke twice); a contact inside a time range
         excluded by the leakage check; a reviewer no longer authorised.
WARNINGS a stroke contact too close to the video's start/end for a 31-frame window (it will be
         INSUFFICIENT_EVIDENCE, not padded); events annotated more than once (latest kept, all
         versions stay in the append-only store).
"""
from __future__ import annotations

import collections
from typing import Dict, List, Optional

from src.external_validation import common as K, annotation as A

OVERLAP_FRAMES = 5
PRE, POST = 15, 15


def run(gt: List[Dict], raw: List[Dict], inventory: Dict, leakage: Dict,
        registry: Optional[List[Dict]] = None) -> Dict:
    inv = {r["id"]: r for r in inventory["videos"] if r.get("id")}
    acc = {v["id"]: v for v in leakage["videos"] if v["decision"] == "ACCEPTED"}
    errors, warnings = [], []

    def err(e, msg):
        errors.append({"event_id": e.get("event_id"), "video": e.get("validation_video_id"),
                       "problem": msg})

    def warn(e, msg):
        warnings.append({"event_id": e.get("event_id"), "video": e.get("validation_video_id"),
                         "problem": msg})
    for e in gt:
        vid = e.get("validation_video_id")
        if not vid:
            err(e, "missing validation_video_id")
            continue
        if not e.get("event_id"):
            err(e, "missing event_id")
        if not e.get("reviewer"):
            err(e, "missing reviewer")
        else:
            try:
                A.authorised(e["reviewer"], registry)
            except A.AnnotationError as x:
                err(e, "reviewer not authorised: %s" % x)
        lab = e.get("ground_truth_class")
        if not lab:
            err(e, "missing ground truth")
        else:
            try:
                A.validate_label(lab, e.get("serve_flag", "NOT_A_SERVE"))
            except A.AnnotationError as x:
                err(e, "invalid label: %s" % x)
        if vid not in acc:
            err(e, "video %s is not ACCEPTED by the leakage check" % vid)
            continue
        v = inv[vid]
        cf = e.get("contact_frame")
        if not isinstance(cf, int) or cf < 0 or cf >= v["frames"]:
            err(e, "contact frame %r outside the video (0..%d)" % (cf, v["frames"] - 1))
            continue
        if e.get("timestamp_s") is not None and v["fps"] and \
                abs(e["timestamp_s"] - cf / v["fps"]) > 0.05:
            err(e, "timestamp %.3f s does not match frame %d at %s fps" % (
                e["timestamp_s"], cf, v["fps"]))
        if lab in K.PRODUCTION_CLASSES:
            if e.get("hitter_side") not in A.SIDES:
                err(e, "a stroke label without the hitter side")
            if cf < PRE or cf > v["frames"] - 1 - POST:
                warn(e, "contact %d is within 15 frames of the video edge: no 31-frame window "
                        "(will be INSUFFICIENT_EVIDENCE, never padded)" % cf)
        t = cf / v["fps"] if v["fps"] else None
        for a0, a1 in acc[vid].get("excluded_ranges_s") or []:
            if t is not None and a0 <= t <= a1:
                err(e, "contact at %.1f s lies in a range excluded by the leakage check" % t)
    by_vid = collections.defaultdict(list)
    for e in gt:
        if isinstance(e.get("contact_frame"), int):
            by_vid[e.get("validation_video_id")].append(e)
    for vid, es in by_vid.items():
        es = sorted(es, key=lambda x: x["contact_frame"])
        frames = collections.Counter(x["contact_frame"] for x in es)
        for f, n in frames.items():
            if n > 1:
                for x in es:
                    if x["contact_frame"] == f:
                        err(x, "%d events share contact frame %d (one contact, one event)" % (n, f))
        for a, b in zip(es, es[1:]):
            if 0 < b["contact_frame"] - a["contact_frame"] <= OVERLAP_FRAMES:
                err(b, "overlapping duplicate: %d frames after %s - the same stroke twice?" % (
                    b["contact_frame"] - a["contact_frame"], a["event_id"]))
    versions = collections.Counter(r["event_id"] for r in raw)
    for eid, n in versions.items():
        if n > 1:
            warnings.append({"event_id": eid, "video": eid.split("-f")[0],
                             "problem": "annotated %d times; the latest version is used" % n})
    counts = collections.Counter(e.get("ground_truth_class") for e in gt)
    return {"checked_at": K.now(), "events": len(gt), "errors": errors, "warnings": warnings,
            "error_count": len(errors), "warning_count": len(warnings),
            "class_counts": dict(counts), "blocking": bool(errors)}
