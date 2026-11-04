"""
Mutation check for the two-player stroke report diagnostics.

    python -X utf8 tests/stroke_report_diagnostics_mutation.py

Each mutant removes ONE safeguard in a temporary COPY of one service file
(stroke_report_diagnostics.py or match_report_service.py). The copy is put ahead of the
repository's file on `streamlit_app.services.__path__` inside a child process, which then runs
tests/test_stroke_report_diagnostics.py. A mutant is killed when any test fails. The repository
is never modified, and every child runs under the restricted-video guard (deny).

The run stops if the unmodified copy does not pass, if any child attempts a restricted video, or
if `git status` changes. Exit 0 only when every mutant is killed and nothing was left behind.
"""
import concurrent.futures as cf
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVICES = os.path.join(ROOT, "streamlit_app", "services")
TEST = os.path.join(ROOT, "tests", "test_stroke_report_diagnostics.py")
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import guarded_regression as GR                                           # noqa: E402

SRD, MRS = "stroke_report_diagnostics.py", "match_report_service.py"
MUTANTS = [
    ("stroke version: nested key ignored", SRD,
     'return (model.get("stroke_model_version") or model.get("model_version")\n'
     '            or nested.get("model_version"))',
     'return (model.get("stroke_model_version") or model.get("model_version"))'),
    ("contact version: nested key ignored", SRD,
     'return (model.get("contact_model_version") or model.get("detector_version")\n'
     '            or nested.get("model_version"))',
     'return (model.get("contact_model_version") or model.get("detector_version"))'),
    ("below threshold counted as a prediction", SRD,
     '"UNKNOWN_LOW_CONFIDENCE": ABSTAINED,', '"UNKNOWN_LOW_CONFIDENCE": PREDICTED,'),
    ("unknown status counted as a prediction", SRD,
     'return NOT_INVOKED, "UNRECOGNISED_STATUS_%s" % status',
     'return PREDICTED, "UNRECOGNISED_STATUS_%s" % status'),
    ("label shown without a prediction", SRD,
     'label = event.get("stroke_label") if outcome == PREDICTED else None',
     'label = event.get("stroke_label")'),
    ("missing model not reported", SRD,
     "    if stroke_model_available(result) is False:\n        return MODEL_UNAVAILABLE",
     "    if False:\n        return MODEL_UNAVAILABLE"),
    ("a named stroke does not make the video PREDICTED", SRD,
     "    elif counts.get(PREDICTED):\n        status = PREDICTED",
     "    elif False:\n        status = PREDICTED"),
    ("an unsound court passes", SRD,
     '"state": COURT_UNSOUND if reasons else COURT_SOUND,', '"state": COURT_SOUND,'),
    ("cross-check always consistent", SRD, "consistent = all(", "consistent = True or all("),
    ("court reason dropped from the explanation", SRD,
     'if court.get("state") == COURT_UNSOUND and unresolved:', "if False:"),
    ("unattributed contact marked attributed", SRD,
     '"attribution": "ATTRIBUTED" if event.get("player_id") else "UNATTRIBUTED",',
     '"attribution": "ATTRIBUTED",'),
    ("unattributed contact given to its side", SRD,
     '"player": event.get("player_id"),', '"player": event.get("player_id") or '
     'event.get("side"),'),
    ("classifier always reported as invoked", SRD,
     '"classifier": "INVOKED" if status in RAN else "NOT_INVOKED",', '"classifier": "INVOKED",'),
    ("unverified hitter verdict shown", SRD,
     "assoc = by_frame.get(str(frame)) if verified else None",
     "assoc = by_frame.get(str(frame))"),
    ("a refused contact counted as a model run", SRD,
     'RAN = ("CLASSIFIED", "UNKNOWN_LOW_CONFIDENCE")',
     'RAN = ("CLASSIFIED", "UNKNOWN_LOW_CONFIDENCE", "NO_HITTER_ASSOCIATION")'),
    ("diagnostics write into the result", SRD,
     "    recorded = {str(e.get(\"frame_id\")): e.get(\"stroke_status\")",
     "    (result or {}).setdefault(\"touched\", True)\n"
     "    recorded = {str(e.get(\"frame_id\")): e.get(\"stroke_status\")"),
    ("score presented as a probability", SRD,
     '"score and not a probability of being correct")', '"score")'),
    ("report: model field read top-level only", MRS,
     '"stroke_model": SRD.stroke_model_version(model),',
     '"stroke_model": model.get("stroke_model_version") or model.get("model_version"),'),
    ("report: contact field read top-level only", MRS,
     '"contact_detector": SRD.contact_model_version(model),',
     '"contact_detector": model.get("contact_model_version") or model.get('
     '"detector_version"),'),
    ("report: outcome columns dropped from the CSV", MRS,
     '               "stroke_outcome", "stroke_outcome_reason")', '               )'),
    ("report: trace built without the diagnostics", MRS,
     '"events_trace": SRD.event_trace(result, diagnostics),',
     '"events_trace": SRD.event_trace(result, None),'),
    ("report: CSV outcome is the raw status", MRS,
     '"stroke_outcome": row.get("outcome"),', '"stroke_outcome": event.get("stroke_status"),'),
]

HARNESS = r"""
import os, runpy, sys
sys.path.insert(0, {root!r})
import streamlit_app.services as services
services.__path__.insert(0, {overlay!r})
runpy.run_path({test!r}, run_name="__main__")
"""


def git_status():
    r = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=all"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.splitlines()


def run(overlay):
    log = os.path.join(tempfile.mkdtemp(prefix="srd_mut_guard_"), "guard.jsonl")
    env = dict(GR.guard_env(log), PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               TORCH_FORCE_WEIGHTS_ONLY_LOAD="1")
    code = HARNESS.format(root=ROOT, overlay=overlay, test=TEST)
    try:
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", code], cwd=ROOT, env=env,
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=1800)
        attempts = GR.summarise(log)["restricted_access_attempts"]
    finally:
        shutil.rmtree(os.path.dirname(log), ignore_errors=True)
    summary = [l for l in r.stdout.splitlines() if "passed," in l]
    failed = [l.split()[1].rstrip(":") for l in r.stdout.splitlines() if l.startswith("  FAIL")]
    return (summary[-1] if summary else "NO SUMMARY: " + r.stderr[-300:]), failed, attempts


def one(mutant):
    name, fname, old, new = mutant
    overlay = tempfile.mkdtemp(prefix="srd_mut_")
    try:
        with open(os.path.join(SERVICES, fname), encoding="utf-8") as fh:
            src = fh.read()
        if src.count(old) != 1:
            return name, "BAD MUTANT (%d matches)" % src.count(old), [], 0
        with open(os.path.join(overlay, fname), "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))
        summary, failed, attempts = run(overlay)
        return name, summary, failed, attempts
    finally:
        shutil.rmtree(overlay, ignore_errors=True)


def main() -> int:
    before = git_status()
    empty = tempfile.mkdtemp(prefix="srd_mut_base_")
    try:
        base, failed, attempts = run(empty)
    finally:
        shutil.rmtree(empty, ignore_errors=True)
    print("unmodified:", base, failed, "guard attempts:", attempts, flush=True)
    if failed or " 0 failed" not in base or attempts:
        print("STOPPED: the unmodified run must pass with no restricted access")
        return 2
    killed, bad, survivors, attempts_total = 0, 0, [], 0
    with cf.ThreadPoolExecutor(max_workers=3) as ex:
        for name, summary, failed, attempts in ex.map(one, MUTANTS):
            attempts_total += attempts
            if summary.startswith("BAD MUTANT"):
                bad += 1
                print("  %s: %s" % (summary, name), flush=True)
                continue
            ok = bool(failed) or summary.startswith("NO SUMMARY")
            killed += ok
            if not ok:
                survivors.append(name)
            print("  %s %-50s %s" % ("KILLED  " if ok else "SURVIVED", name,
                                     ",".join(f.split("_")[1] for f in failed) or summary[:60]),
                  flush=True)
    left = [] if git_status() == before else ["GIT STATUS CHANGED"]
    print("\n%d / %d mutants killed (%d could not be applied)" % (killed, len(MUTANTS), bad))
    print("survivors:", survivors)
    print("restricted-video attempts:", attempts_total, "| left behind:", left or "nothing")
    return 0 if killed == len(MUTANTS) and not bad and not attempts_total and not left else 1


if __name__ == "__main__":
    sys.exit(main())
