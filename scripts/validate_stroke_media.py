"""
Verify that a proposed training example has media behind it.

WHY A LABEL IS NOT AN EXAMPLE
    This classifier consumes 104 features per frame over a contiguous 31-frame window
    (15 before the contact, the contact, 15 after). An annotation that names a stroke but
    has no decodable frames cannot produce one. ShuttleSet22 is the clean case: 3,054
    short-serve labels and zero video, so not one of them is a training example.

    Every check below is therefore about MEDIA, not about labels. `training_eligibility`
    is false unless a real window can be built.

WHAT IT CHECKS, PER EXAMPLE
    media exists              the source video file is on disk
    source video decodable    it opens and reports a frame count
    frame id valid            0 <= frame < frame_count
    window buildable          frame-15 >= 0 and frame+15 < frame_count
    frames decodable          both window edges and the contact frame actually decode
    timestamp valid           frame / fps, when fps is known

Usage:
    python scripts/validate_stroke_media.py --candidates reports/serve_subtype_annotation_candidates.json
    python scripts/validate_stroke_media.py --self-test
Exit:
    0 = every example checked is training-eligible
    1 = at least one is not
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

VALIDATOR_VERSION = "stroke_media_validator/1"

# The window the production feature builder requires.
PRE_FRAMES = 15
POST_FRAMES = 15
WINDOW_FRAMES = PRE_FRAMES + 1 + POST_FRAMES

_VIDEO_CACHE = {}


def _video_facts(path):
    """frame_count and fps for a video, read once per path."""
    if path in _VIDEO_CACHE:
        return _VIDEO_CACHE[path]
    facts = {"exists": os.path.exists(path), "frame_count": None, "fps": None,
             "decodable": False}
    if facts["exists"]:
        try:
            import cv2
            cap = cv2.VideoCapture(path)
            if cap.isOpened():
                facts["frame_count"] = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                fps = float(cap.get(cv2.CAP_PROP_FPS))
                facts["fps"] = round(fps, 3) if fps and fps > 0 else None
                facts["decodable"] = bool(facts["frame_count"])
            cap.release()
        except Exception as exc:                                     # noqa: BLE001
            facts["error"] = "%s: %s" % (type(exc).__name__, str(exc)[:120])
    _VIDEO_CACHE[path] = facts
    return facts


def _decodes_at(path, frame_id) -> bool:
    """Actually seek to a frame and read it. Presence in the header is not enough."""
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        if not cap.isOpened():
            return False
        cap.set(cv2.CAP_PROP_POS_FRAMES, int(frame_id))
        ok, frame = cap.read()
        cap.release()
        return bool(ok and frame is not None and frame.size)
    except Exception:                                                # noqa: BLE001
        return False


def validate_example(example, deep=False) -> dict:
    """
    One proposed training example. `deep` additionally decodes the window edges, which is
    slow and is the only way to catch a truncated or corrupt region of a file.
    """
    video = example.get("source_video")
    frame = example.get("frame")
    result = {
        "annotation_id": example.get("annotation_id"),
        "match_id": example.get("match_id"),
        "source_video": video,
        "frame": frame,
        "checks": {},
        "training_eligibility": False,
    }
    checks = result["checks"]

    path = None
    if video:
        path = video if os.path.isabs(video) else os.path.join(ROOT, video)
    facts = _video_facts(path) if path else {"exists": False, "decodable": False,
                                             "frame_count": None, "fps": None}

    checks["media_exists"] = bool(facts["exists"])
    checks["source_video_decodable"] = bool(facts["decodable"])
    checks["frame_id_present"] = frame is not None

    count = facts.get("frame_count")
    checks["frame_id_valid"] = bool(
        frame is not None and count and 0 <= int(frame) < count)
    checks["window_buildable"] = bool(
        frame is not None and count
        and int(frame) - PRE_FRAMES >= 0
        and int(frame) + POST_FRAMES < count)

    fps = facts.get("fps")
    if fps:
        result["fps"] = fps
        result["timestamp_seconds"] = (round(int(frame) / fps, 3)
                                       if frame is not None else None)
        checks["timestamp_valid"] = result["timestamp_seconds"] is not None
    else:
        result["fps"] = None
        result["timestamp_seconds"] = None
        checks["timestamp_valid"] = False

    if deep and checks["window_buildable"]:
        edges = (int(frame) - PRE_FRAMES, int(frame), int(frame) + POST_FRAMES)
        checks["frames_decodable"] = all(_decodes_at(path, f) for f in edges)
    else:
        checks["frames_decodable"] = None    # not attempted

    required = ["media_exists", "source_video_decodable", "frame_id_present",
                "frame_id_valid", "window_buildable"]
    result["training_eligibility"] = all(checks[name] for name in required)
    if checks["frames_decodable"] is False:
        result["training_eligibility"] = False
    result["failed_checks"] = [k for k in required if not checks[k]]
    result["validator_version"] = VALIDATOR_VERSION
    return result


def _self_test() -> int:
    """Drive the validator BOTH ways on real paths, so a green run means something."""
    from_hits = os.path.join(ROOT, "dataset", "BFMD_data", "annotations", "hit_inferred")
    videos = os.path.join(ROOT, "dataset", "BFMD_data", "videos")
    index = {}
    for folder, _dirs, files in os.walk(videos):
        for name in files:
            if name.lower().endswith(".mp4"):
                index[name[:-4]] = os.path.relpath(os.path.join(folder, name), ROOT)

    name = sorted(n for n in os.listdir(from_hits) if n.endswith(".json"))[0]
    match = name[:-5]
    data = json.load(io.open(os.path.join(from_hits, name), encoding="utf-8"))
    serve = next(h for h in data["hits"] if h["shot_type"] == "serve")

    good = validate_example({"annotation_id": "self-test-good", "match_id": match,
                             "source_video": index.get(match), "frame": serve["frame"]},
                            deep=True)
    bad_missing = validate_example({"annotation_id": "self-test-missing",
                                    "match_id": match,
                                    "source_video": "dataset/does_not_exist.mp4",
                                    "frame": serve["frame"]})
    bad_frame = validate_example({"annotation_id": "self-test-out-of-range",
                                  "match_id": match,
                                  "source_video": index.get(match),
                                  "frame": 99_000_000})
    bad_edge = validate_example({"annotation_id": "self-test-no-headroom",
                                 "match_id": match,
                                 "source_video": index.get(match), "frame": 3})

    print("self-test:")
    for label, row in (("real serve event", good), ("missing video", bad_missing),
                       ("frame out of range", bad_frame),
                       ("no window headroom", bad_edge)):
        print("  %-22s eligible=%-6s failed=%s"
              % (label, row["training_eligibility"], row["failed_checks"] or "none"))

    ok = (good["training_eligibility"] is True
          and bad_missing["training_eligibility"] is False
          and bad_frame["training_eligibility"] is False
          and bad_edge["training_eligibility"] is False)
    print("  self-test %s" % ("PASSED" if ok else "FAILED"))
    return 0 if ok else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--candidates", default=None)
    parser.add_argument("--deep", action="store_true",
                        help="decode the window edges; slow but catches corrupt regions")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args(argv)

    if args.self_test:
        return _self_test()
    if not args.candidates:
        print("nothing to do: pass --candidates or --self-test")
        return 0

    path = args.candidates if os.path.isabs(args.candidates) \
        else os.path.join(ROOT, args.candidates)
    with io.open(path, encoding="utf-8") as handle:
        payload = json.load(handle)
    examples = payload.get("candidates") or payload.get("examples") or []
    if args.limit:
        examples = examples[:args.limit]

    results = [validate_example(row, deep=args.deep) for row in examples]
    eligible = [r for r in results if r["training_eligibility"]]

    print("=" * 74)
    print("STROKE MEDIA VALIDATION")
    print("=" * 74)
    print("  examples checked    : %d" % len(results))
    print("  training-eligible   : %d" % len(eligible))
    print("  not eligible        : %d" % (len(results) - len(eligible)))
    reasons = {}
    for row in results:
        for failed in row["failed_checks"]:
            reasons[failed] = reasons.get(failed, 0) + 1
    for reason, n in sorted(reasons.items(), key=lambda kv: -kv[1]):
        print("    %-26s %d" % (reason, n))
    return 0 if len(eligible) == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
