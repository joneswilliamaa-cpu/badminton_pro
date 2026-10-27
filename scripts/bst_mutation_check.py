"""
Mutation check for the BST stroke classifier's safeguards (`bst_mutation_check/1`).

Each mutant disables ONE safeguard by re-executing that module's source, with one line changed,
inside the already-imported module object (in memory). Then it runs the test meant to catch it,
and restores the original source, whatever happens. A mutant is KILLED when its test fails.
No file is edited.

    python scripts/bst_mutation_check.py            print
    python scripts/bst_mutation_check.py --write    also outputs/stroke_classification/bst/mutation_check.json
"""
from __future__ import annotations

import datetime
import inspect
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "tests")):
    if p not in sys.path:
        sys.path.insert(0, p)

import test_bst_stroke_classifier as T                                   # noqa: E402
from src.stroke_bst import classifier as C                              # noqa: E402
from src.stroke_bst import labels as L                                  # noqa: E402
from src.stroke_bst import model as M                                   # noqa: E402
from src.stroke_bst import preprocessing as PP                          # noqa: E402
from src.stroke_bst import segmentation as SEG                          # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "bst", "mutation_check.json")

MUTANTS = [
    ("player isolation: a track switch inside the window allowed", C,
     "elif len(top) > 1 or len(bottom) > 1:", "elif False:", "test_19"),
    ("predicted (unmeasured) boxes accepted as players", PP,
     'if p.get("is_player") is False or p.get("provenance") not in USABLE_PLAYER_PROVENANCE:',
     'if p.get("is_player") is False:', "test_19"),
    ("slot order reversed (BOTTOM first)", PP,
     'people.sort(key=lambda q: q["pos"][1])', 'people.sort(key=lambda q: -q["pos"][1])',
     "test_18"),
    ("missing shuttle counted as detected", PP,
     '"shuttle_present": sc is not None,', '"shuttle_present": True,', "test_21"),
    ("temporally rejected shuttle used", PP,
     'if sh.get("temporal_status") in REJECTED_SHUTTLE_STATES or \\',
     'if False and sh.get("temporal_status") in REJECTED_SHUTTLE_STATES or \\', "test_21"),
    ("shuttle-coverage check removed", C,
     'if valid and not out["quality"]["shuttle_valid"]:', "if False:", "test_21"),
    ("long failed run allowed", C,
     'if max_failed > int(round(fps * q["max_failed_run_seconds"])):', "if False:", "test_20"),
    ("invalid court geometry used", PP,
     'if not court.get("valid") or H is None:', "if H is None:", "test_22"),
    ("pose quality gate removed", PP,
     'if min(q["pose_rank"] for q in people) < POSE_STATUS_RANK[min_pose_status]:', "if False:",
     "test_22"),
    ("non-SINGLES video accepted", C,
     'if video.get("match_format") != SINGLES:', "if False:", "test_23"),
    ("checkpoint sha256 not verified", C,
     'if digest != ck["sha256"]:', "if False:", "test_12"),
    ("checkpoint loaded with pickle (weights_only=False)", C,
     "weights_only=True)", "weights_only=False)", "test_13"),
    ("config problems do not disable", C,
     'if problems:\n        cfg["enabled"] = False', 'if False:\n        cfg["enabled"] = False',
     "test_10"),
    ("non-finite logits turned into a confidence", C,
     "if logits.ndim != 1 or not np.isfinite(logits).all():", "if logits.ndim != 1:", "test_26"),
    ("streaming buffer never pruned", C,
     "for k in [k for k in buf if k < keep_from]:", "for k in []:", "test_30"),
    ("upstream joint centring off by default", PP,
     "center_align: bool = True, min_pose_status", "center_align: bool = False, min_pose_status",
     "test_16"),
    ("sequence stride ignores padding", PP,
     "stride = video_len // target_len + int(need_padding)", "stride = video_len // target_len",
     "test_06"),
    ("label order changed", L,
     '_MERGED_TYPES = ["放小球", "擋小球"', '_MERGED_TYPES = ["擋小球", "放小球"', "test_01"),
    ("BST unknown class reported as a stroke", L,
     '"hitter_side": None, "unknown": True}', '"hitter_side": None, "unknown": False}',
     "test_24"),
    ("neighbouring hits from another camera shot used", SEG,
     'return o is not None and shot is not None and o.get("shot_id") == shot',
     "return o is not None", "test_29"),
    ("vendored model arithmetic changed (clean-gate weighting)", M,
     "p1_conclusion = alpha * p1_conclusion", "p1_conclusion = (1 - alpha) * p1_conclusion",
     "test_08"),
]


def _exec(module, source):
    exec(compile(source, module.__file__, "exec"), module.__dict__)


def run_one(name, module, old, new, test_prefix):
    original = inspect.getsource(module)
    if original.count(old) != 1:
        return {"mutant": name, "killed": None, "error": "anchor not found exactly once"}
    test = next(fn for n, fn in T._all() if n.startswith(test_prefix))
    try:
        _exec(module, original.replace(old, new, 1))
        C._MODEL_CACHE.clear()
        try:
            test()
            return {"mutant": name, "test": test.__name__, "killed": False}
        except Exception as exc:                                      # noqa: BLE001
            return {"mutant": name, "test": test.__name__, "killed": True,
                    "how": ("%s: %s" % (type(exc).__name__, exc))[:160]}
    finally:
        _exec(module, original)
        C._MODEL_CACHE.clear()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for n, fn in T._all():                         # the unmutated suite must pass first
        fn()
    rows = [run_one(*m) for m in MUTANTS]
    for n, fn in T._all():                         # and still pass after every restore
        fn()
    doc = {"version": "bst_mutation_check/1",
           "measured_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "mutants": len(rows), "killed": sum(1 for r in rows if r["killed"]),
           "survived": [r["mutant"] for r in rows if r["killed"] is False],
           "invalid": [r["mutant"] for r in rows if r["killed"] is None],
           "suite_passes_before_and_after": True, "results": rows,
           "isolation": "in-memory re-execution of one module at a time, restored in finally; "
                        "no file was edited"}
    if "--write" in argv:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(doc, fh, indent=1, ensure_ascii=False)
    print(json.dumps({k: doc[k] for k in ("mutants", "killed", "survived", "invalid")},
                     ensure_ascii=False))
    return 0 if not doc["survived"] and not doc["invalid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
