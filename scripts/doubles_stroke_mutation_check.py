"""
Mutation check for the doubles stroke layer's safeguards (`doubles_stroke_mutation_check/1`).

Each mutant disables ONE safeguard by re-executing that module's source, with one line changed,
inside the already-imported module object (in memory), runs the test meant to catch it, and
restores the original source whatever happens. A mutant is KILLED when its test fails.
No file is edited.

    python scripts/doubles_stroke_mutation_check.py            print
    python scripts/doubles_stroke_mutation_check.py --write    also outputs/stroke_classification/doubles/mutation_check.json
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

import test_doubles_stroke_classification as T                         # noqa: E402
from src.stroke_doubles import contract as K                            # noqa: E402
from src.stroke_doubles import evaluation_manifest as EMF               # noqa: E402
from src.stroke_doubles import acceptance as ACCM                       # noqa: E402
from src.stroke_doubles import buffers as BUF                           # noqa: E402
from src.stroke_doubles import metrics as MX                            # noqa: E402
from src.stroke_doubles import pipeline as P                            # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_classification", "doubles", "mutation_check.json")

MUTANTS = [
    ("doubles strokes classified (four-player refusal removed)", P,
     "        if fmt != SINGLES:\n", "        if False:\n", "test_13"),
    ("unknown match format treated as singles-capable", P,
     "        if fmt != SINGLES:\n", "        if fmt == DOUBLES:\n", "test_13"),
    ("stroke classified for an unknown hitter", P,
     'if attribution.get("attribution") != "TRACK":', "if False:", "test_14"),
    ("owner score threshold ignored", P,
     "if t is not None and c < t:", "if False:", "test_15"),
    ("non-finite backend score accepted", P,
     "if not isinstance(c, (int, float)) or not math.isfinite(c):", "if False:", "test_15"),
    ("BST hitter disagreement ignored", P,
     'if r.get("hitter_track_id") != attribution.get("track_id"):', "if False:", "test_16"),
    ("player sequence takes in other track ids", P,
     'if isinstance(p, dict) and p.get("local_track_id") == track_id]',
     "if isinstance(p, dict)]", "test_06"),
    ("predicted boxes used as measured pose", P,
     'if p.get("provenance") == "predicted":', "if False:", "test_06"),
    ("duplicate contacts not suppressed", P,
     "kept, dropped = CA.dedupe(rows)", "kept, dropped = rows, []", "test_11"),
    ("non-anchor contacts become events", P,
     "if status not in ANCHOR_STATUSES:", "if False:", "test_12"),
    ("disabled layer reads frames", P,
     '        if not self.cfg.get("enabled"):\n            return {"version": VERSION, '
     '"status": "DISABLED"',
     '        if False:\n            return {"version": VERSION, "status": "DISABLED"',
     "test_02"),
    ("video context not validated", P,
     "bad = validate_video(video)", "bad = []", "test_03"),
    ("attribution rule loosened", P,
     "ctx.traj, win, tracker, court is not None, ctx.video_id, ctx.versions,",
     'ctx.traj, win, tracker, court is not None, ctx.video_id, ctx.versions, '
     'cfg={"min_margin_ratio": 0.0},', "test_23"),
    ("unknown hitter reported as a candidate", K,
     'known = att.get("attribution") == "TRACK"', "known = True", "test_09"),
    ("court half mapped to the wrong side", K,
     'SIDE_OF_HALF = {"top": "FAR", "bottom": "NEAR"}',
     'SIDE_OF_HALF = {"top": "NEAR", "bottom": "FAR"}', "test_05"),
    ("confidence typed without a score", K,
     '"confidence_type": "uncalibrated" if classification.get("confidence") is not None\n'
     '        else None,', '"confidence_type": "uncalibrated",', "test_17"),
    ("stroke events claimed validated", K,
     '"validated_stroke_event": False,', '"validated_stroke_event": True,', "test_17"),
    ("attribution accuracy hides unknowns", MX,
     '"accuracy_unknown_counted_wrong": _ratio(hitter_ok, with_hitter),',
     '"accuracy_unknown_counted_wrong": _ratio(hitter_ok, attributed),', "test_25"),
    ("stroke accuracy not conditioned on the right hitter", MX,
     'if right_track and ref.get("stroke") is not None:',
     'if ref.get("stroke") is not None:', "test_25"),
    ("abstentions counted as a class", MX,
     "key = ABSTAINED if p is None else p", "key = p", "test_25"),
    # round 2 (2026-10-12)
    ("near-duplicate hits not suppressed", P,
     'if last is not None and r["frame_index"] - last["frame_index"] <= tol:', "if False:",
     "test_29"),
    ("court-requiring classifier run without a court", P,
     'if getattr(b, "requires_court_geometry", False) and \\', "if False and \\", "test_28"),
    ("BST court failure reported as generic insufficient input", P,
     'if q.get("court_geometry_valid") is False:', "if False:", "test_28"),
    ("manifest template accepted as a dataset", EMF,
     'if manifest.get("template") is not False:', "if False:", "test_27"),
    ("match group allowed in several partitions", EMF,
     "if len(parts) > 1:", "if False:", "test_27"),
    ("singles-only held-out set accepted", EMF,
     'if not any(s.get("match_format") == "DOUBLES" for s in held):', "if False:", "test_27"),
    ("doubles event accepted without a hitter label", EMF,
     'if fmt == "DOUBLES" and h.get("kind") not in HITTER_KINDS:', "if False:", "test_27"),
    ("duplicate events not counted", MX,
     "duplicates = sum(1 for j, ev in enumerate(predicted) if j not in matched_pred and",
     "duplicates = 0 * sum(1 for j, ev in enumerate(predicted) if j not in matched_pred and",
     "test_25"),
    # round 3 (2026-10-12, evening)
    ("stale tracks never retired from the buffers", BUF,
     "for tid in [k for k, last in self._last_seen.items() if f - last > self.stale_frames]:",
     "for tid in []:", "test_30"),
    ("a fifth track shares a slot", BUF,
     "free = [s for s in SLOTS if s not in self._slot_of.values()]", "free = list(SLOTS)",
     "test_30"),
    ("out-of-order frames accepted into the buffers", BUF,
     "if self.last_frame is not None and f <= self.last_frame:", "if False:", "test_30"),
    ("undecided rights accepted", EMF,
     'if cur.get("state") != "DECIDED":', "if False:", "test_33"),
    ("evaluation use not required", EMF,
     'if "evaluation" not in (cur.get("permitted_uses") or []):', "if False:", "test_33"),
    ("manifest rights reference not checked", EMF,
     'if not ref or not str(cur.get("entry_sha256") or "").startswith(ref):', "if False:",
     "test_33"),
    ("acceptance values valid without an owner approval", ACCM,
     'if not doc.get("owner_approval_reference"):', "if False:", "test_34"),
    ("missing metrics give a verdict", ACCM,
     'verdict = "INCOMPLETE" if missing else ("FAIL" if failed else "PASS")',
     'verdict = "FAIL" if failed else "PASS"', "test_34"),
    ("a required metric may be left out of the criteria", ACCM,
     "if m not in covered:", "if False:", "test_34"),
    ("inference attempts a write inside the repository", P,
     "        ctx = self.build_context(frames, video)\n",
     "        ctx = self.build_context(frames, video)\n"
     "        try:\n"
     "            open(os.path.join(ROOT, '_mutant_no_such_dir_', 'probe.txt'), 'w')\n"
     "        except OSError:\n"
     "            pass\n", "test_35"),
]


def _exec(module, source):
    exec(compile(source, module.__file__, "exec"), module.__dict__)


def run_one(name, module, old, new, test_prefix):
    original = inspect.getsource(module)
    if original.count(old) != 1:
        return {"mutant": name, "killed": None, "error": "anchor found %d times"
                % original.count(old)}
    test = next(fn for n, fn in T._all() if n.startswith(test_prefix))
    try:
        _exec(module, original.replace(old, new, 1))
        try:
            test()
            return {"mutant": name, "test": test.__name__, "killed": False}
        except Exception as exc:                                      # noqa: BLE001
            return {"mutant": name, "test": test.__name__, "killed": True,
                    "how": ("%s: %s" % (type(exc).__name__, exc))[:160]}
    finally:
        _exec(module, original)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    for _, fn in T._all():                         # the unmutated suite must pass first
        fn()
    rows = [run_one(*m) for m in MUTANTS]
    for _, fn in T._all():                         # and still pass after every restore
        fn()
    doc = {"version": "doubles_stroke_mutation_check/1",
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
            json.dump(doc, fh, indent=1)
    print(json.dumps({k: doc[k] for k in ("mutants", "killed", "survived", "invalid")}))
    return 0 if not doc["survived"] and not doc["invalid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
