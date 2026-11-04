"""
Mutation check for courtside_viz.

    python -X utf8 courtside_viz/tests/mutation_check.py

Each mutant removes ONE safeguard in a COPY of the package (a temporary folder); the package's
tests then run against that copy and must fail. The repository is never modified. Every run is
under the restricted-video guard (deny). The run stops if the unmodified copy does not pass, if
a restricted video is touched, or if `git status` changes. Exit 0 only when every mutant is
killed and nothing was left behind.
"""
import concurrent.futures as cf
import os
import shutil
import subprocess
import sys
import tempfile

PKG = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROOT = os.environ.get("COURTSIDE_VIZ_REPO_ROOT") or os.path.dirname(PKG)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import guarded_regression as GR                                           # noqa: E402

MUTANTS = [
    ("gate verdict ignored", "orchestrator.py",
     '    if verdict.get("verdict") != R.PASS:', "    if False:"),
    ("other bytes accepted", "orchestrator.py",
     "    if not os.path.isfile(video_path) or R.fingerprint(video_path) != sha:",
     "    if not os.path.isfile(video_path):"),
    ("perception run twice", "orchestrator.py",
     "    records, perception_meta = perceive(video_path, start_sec, seconds)",
     "    perceive(video_path, start_sec, seconds)\n"
     "    records, perception_meta = perceive(video_path, start_sec, seconds)"),
    ("models reloaded every call", "orchestrator.py",
     '    if _MODELS["bundle"] is None:', "    if True:"),
    ("frame conversion not reflected", "court.py",
     "    return float(x), COURT_LENGTH_M - float(y)\n\n\ndef courtside_to_project",
     "    return float(x), float(y)\n\n\ndef courtside_to_project"),
    ("unsound court still places players", "court.py",
     '    if court_state.get("state") != COURT_SOUND:\n        return None,',
     '    if False:\n        return None,'),
    ("court check skipped", "court.py",
     '    return {"state": COURT_FAILED if reasons else COURT_SOUND,',
     '    return {"state": COURT_SOUND,'),
    ("mini-court draws far at the bottom", "court.py",
     "    return int(round(PAD + float(x) * scale)), int(round(PAD + float(y) * scale))",
     "    return (int(round(PAD + float(x) * scale)),\n"
     "            int(round(PAD + (COURT_LENGTH_M - float(y)) * scale)))"),
    ("label shown without a prediction", "adapter.py",
     '"label": row.get("label") if row.get("outcome") == SRD.PREDICTED else None,',
     '"label": row.get("label"),'),
    ("unattributed contact given a player", "adapter.py",
     '"player": (row.get("hitter") or {}).get("player") or UNATTRIBUTED,',
     '"player": (row.get("hitter") or {}).get("player") or "T1",'),
    ("shuttle given a court position", "adapter.py",
     '"confidence": s.get("confidence"), "court_xy": UNAVAILABLE}',
     '"confidence": s.get("confidence"), "court_xy": (0.0, 0.0)}'),
    ("absent pose drawn as a skeleton", "adapter.py",
     "    if not isinstance(kps, list) or len(kps) != 17:\n        return None",
     "    if not isinstance(kps, list):\n        return [(0.0, 0.0, 1.0)] * 17\n"
     "    if len(kps) != 17:\n        return None"),
    ("call text labels a non-prediction", "render.py",
     '    if event.get("outcome") == "PREDICTED" and event.get("label"):',
     '    if event.get("label"):'),
    ("score shown as a percentage", "render.py",
     '        return "%s  score %.2f" % (str(event["label"]).upper(), score) \\',
     '        return "%s %d%%" % (str(event["label"]).upper(), score * 100) \\'),
    ("unsound court plotted on the mini-court", "render.py",
     "    if state != CT.COURT_SOUND:\n        why",
     "    if False:\n        why"),
    ("skeleton ignores the confidence floor", "render.py",
     "        if keypoints[a][2] >= KP_MIN_CONF and keypoints[b][2] >= KP_MIN_CONF:",
     "        if True:"),
    ("trail fabricates a missing detection", "render.py",
     "        if not s:\n            continue",
     "        if not s:\n            s = {\"xy\": (653.0, 375.0)}"),
    ("replay places an unattributed contact", "render.py",
     '    if event.get("player") in (None, "UNATTRIBUTED") or event.get("track_id") is None:',
     '    if event.get("track_id") is None:'),
    ("adapter keeps an unattributed tracklet", "adapter.py",
     '            "track_id": event.get("track_id") if (row.get("hitter") or {}).get("player")\n'
     '            else None,',
     '            "track_id": event.get("track_id"),'),
    ("replay shows an older contact over a newer one", "render.py",
     "    for ef, event in sorted(view[\"events\"].items(), reverse=True):",
     "    for ef, event in sorted(view[\"events\"].items()):"),
    ("replay opens the video", "render.py",
     "    img = minimap(view, frame, scale)\n    fv = view",
     "    import cv2 as _c\n    _c.VideoCapture()\n"
     "    img = minimap(view, frame, scale)\n    fv = view"),
    # ---- side-first attribution and landing in the view (round 2)
    ("a landing drawn on an unsound court", "render.py",
     '    if (fv.get("court") or {}).get("state") != CT.COURT_SOUND:\n        return []',
     "    if False:\n        return []"),
    ("an abstained landing turned into a point", "adapter.py",
     '        if r.get("status") == "ESTIMATED":',
     '        if r.get("status") in ("ESTIMATED", "ABSTAINED"):'),
    ("an UNKNOWN attribution shown with its track", "adapter.py",
     '        ok = r.get("attribution") == "TRACK" and r.get("track_id") is not None',
     '        ok = r.get("track_id") is not None'),
    ("the layers attached to a second analysis", "orchestrator.py",
     "        result = TRL.attach(result, records, analysis, switch)",
     "        result = TRL.attach(analyse(records, analysis), records, analysis, switch)"),
    ("a landing marker kept forever", "render.py",
     '            and 0 <= frame - d["landing_frame"] <= LAND_FRAMES]',
     '            and 0 <= frame - d["landing_frame"]]'),
    ("a refused landing not labelled", "render.py",
     '        if d.get("status") == "ABSTAINED" and isinstance(cf, int) and \\',
     '        if False and isinstance(cf, int) and \\'),
    ("an estimate not labelled as unverified", "render.py",
     '        return "landing (est.) %s +/-%s m, unverified" % (',
     '        return "landing %s +/-%s m" % ('),
    ("a side-first track not labelled as unverified", "render.py",
     '        return "side-first (unverified): %s %s" % (sf.get("track_label"), sf.get("side"))',
     '        return "side-first: %s %s" % (sf.get("track_label"), sf.get("side"))'),
    ("the layers run before the gate", "orchestrator.py",
     "    # 1 the gate, from the records alone\n",
     "    # 1 the gate, from the records alone\n"
     "    from src.contact_events import trajectory_layers as _T\n"
     "    if _T.current().any_enabled:\n"
     "        _T.attach({}, [], {}, _T.current())\n"),
    ("a failed landing layer still gives a view", "adapter.py",
     '    block = (result or {}).get("landing_estimate")\n'
     '    if not isinstance(block, dict) or block.get("state") != "OK":',
     '    block = (result or {}).get("landing_estimate")\n'
     '    if not isinstance(block, dict):'),
]


def git_status():
    r = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--untracked-files=all"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.stdout.splitlines()


def _copy():
    d = tempfile.mkdtemp(prefix="csv_mut_")
    shutil.copytree(PKG, os.path.join(d, "courtside_viz"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    return d


def run(copy_root):
    log = os.path.join(tempfile.mkdtemp(prefix="csv_mut_guard_"), "guard.jsonl")
    tmp = tempfile.mkdtemp(prefix="csv_mut_tmp_")
    env = dict(GR.guard_env(log), PYTHONIOENCODING="utf-8", PYTHONUTF8="1",
               TORCH_FORCE_WEIGHTS_ONLY_LOAD="1", COURTSIDE_VIZ_REPO_ROOT=ROOT,
               TEMP=tmp, TMP=tmp)
    # the copy first, then the repository; the guard's sitecustomize stays on the path
    env["PYTHONPATH"] = os.pathsep.join([copy_root, ROOT, GR.GUARD_DIR])
    try:
        r = subprocess.run([sys.executable, "-X", "utf8",
                            os.path.join(copy_root, "courtside_viz", "tests",
                                         "test_courtside_viz.py")],
                           cwd=ROOT, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=1800)
        attempts = GR.summarise(log)["restricted_access_attempts"]
    finally:
        shutil.rmtree(os.path.dirname(log), ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)
    summary = [l for l in r.stdout.splitlines() if "passed," in l]
    failed = [l.split()[1].rstrip(":") for l in r.stdout.splitlines() if l.startswith("  FAIL")]
    return (summary[-1] if summary else "NO SUMMARY: " + r.stderr[-300:]), failed, attempts


def one(mutant):
    name, fname, old, new = mutant
    d = _copy()
    try:
        p = os.path.join(d, "courtside_viz", fname)
        with open(p, encoding="utf-8") as fh:
            src = fh.read()
        if src.count(old) != 1:
            return name, "BAD MUTANT (%d matches)" % src.count(old), [], 0
        with open(p, "w", encoding="utf-8", newline="") as fh:
            fh.write(src.replace(old, new))
        return (name,) + run(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main() -> int:
    before = git_status()
    d = _copy()
    try:
        base, failed, attempts = run(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
    print("unmodified copy:", base, failed, "guard attempts:", attempts, flush=True)
    if failed or " 0 failed" not in base or attempts:
        print("STOPPED: the unmodified copy must pass with no restricted access")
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
            print("  %s %-44s %s" % ("KILLED  " if ok else "SURVIVED", name,
                                     ",".join(f.split("_")[1] for f in failed) or summary[:60]),
                  flush=True)
    left = [] if git_status() == before else ["GIT STATUS CHANGED"]
    print("\n%d / %d mutants killed (%d could not be applied)" % (killed, len(MUTANTS), bad))
    print("survivors:", survivors)
    print("restricted-video attempts:", attempts_total, "| left behind:", left or "nothing")
    return 0 if killed == len(MUTANTS) and not bad and not attempts_total and not left else 1


if __name__ == "__main__":
    sys.exit(main())
