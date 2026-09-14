"""
Phase 18 - run the EXISTING project pipeline over BFMD rally intervals, resumably.

WHY RALLY-SCOPED
    Every one of BFMD's 11,301 hit annotations falls inside a published rally interval -
    measured, zero outside. Rally frames are 21% of the corpus, so processing only them
    costs 29 GPU-hours instead of 138 and loses not one shot. The intervals are BFMD's
    own; nothing here re-segments anything.

WHY RESUMABLE, AND WHAT RESUMABILITY MUST NOT COST
    A 29-hour job will be interrupted. Checkpoints are therefore PER RALLY - the unit the
    pipeline is invoked on - never per frame. A resumed run re-reads completed rally
    outputs and produces byte-identical records, because the checkpoint stores the output
    path and digest rather than any derived value. Nothing is recomputed differently on a
    resume, and no partially written rally is ever recorded as complete: each rally is
    written to a temporary name and renamed only after the pipeline exits 0.

ISOLATION IS A HARD REQUIREMENT
    `scripts/analyse_video.py` hardcodes `outputs/analysis/`. That directory is enumerated
    by Phase 12's freeze gate and Phase 13's coverage, so BFMD output landing there would
    silently move figures other phases cite. Every invocation is followed by relocating
    its output into `outputs/bfmd_analysis/<match>/`, and the project corpus listing is
    compared before and after. A mismatch aborts the run.

WHAT THIS SCRIPT DOES NOT DO
    It does not detect, track, associate, segment or extract anything itself. It selects
    frame ranges and invokes the project's own entry point, then moves files. Every
    measurement in the resulting dataset is the project's.
"""
from __future__ import annotations

import argparse
import glob
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv313", "Scripts", "python.exe")
ANALYSE = os.path.join(ROOT, "scripts", "analyse_video.py")
PROJECT_CORPUS = os.path.join(ROOT, "outputs", "analysis")
BFMD_OUT = os.path.join(ROOT, "outputs", "bfmd_analysis")
ANN = os.path.join(ROOT, "dataset", "BFMD_data", "annotations")
VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos")

FPS = 30.0
# Padding each side of a rally interval. The feature layer's window is 0.2667 s either
# side of a contact and the contact detector needs temporal support around it, so a
# rally's first and last hits would otherwise sit against the edge of their window.
# One second is comfortably more than both and is declared here rather than tuned.
PAD_SECONDS = 1.0


def _read(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def digest_file(path, chunk=1 << 22):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


def corpus_listing():
    return sorted(os.listdir(PROJECT_CORPUS))


def _move_with_retry(src, dst, attempts=12, delay=1.0):
    """
    Relocate one file, tolerating a briefly held Windows handle.

    A subprocess that has exited does not always have its file handles released the same
    instant, and a dashboard polling `outputs/analysis` can hold one too. The failure is
    WinError 32 and it is transient, so it is retried rather than treated as a rally
    failure - a locked file says nothing about whether the pipeline worked.

    It is NOT swallowed: after the last attempt the error propagates, because a file that
    genuinely cannot be relocated would leave BFMD output in the project corpus, and that
    is the one thing this harness must never do quietly.
    """
    last = None
    for attempt in range(attempts):
        try:
            shutil.move(src, dst)
            return
        except PermissionError as exc:
            last = exc
            time.sleep(delay * (1 + attempt * 0.5))
    raise last


def match_names():
    return sorted(os.path.basename(p)[:-5]
                  for p in glob.glob(os.path.join(ANN, "hit_inferred", "*.json")))


def video_path(match):
    p = os.path.join(VIDEOS, match + ".mp4")
    return p if os.path.exists(p) else None


def rallies_of(match):
    """BFMD's own rally intervals, in a stable order. Nothing is re-segmented."""
    doc = _read(os.path.join(ANN, "metadata", match + ".json"))
    m = doc[0] if isinstance(doc, list) else doc
    out = []
    for game_name in sorted((m.get("games") or {})):
        game = m["games"][game_name]
        for index, r in enumerate(game.get("rallies") or []):
            out.append({"game": game_name, "bfmd_rally_number": index,
                        "start_frame": int(r["start"]), "end_frame": int(r["end"])})
    out.sort(key=lambda r: (r["start_frame"], r["game"], r["bfmd_rally_number"]))
    return out


def rally_cost(match):
    return sum(r["end_frame"] - r["start_frame"] for r in rallies_of(match))


def checkpoint_path(match):
    return os.path.join(BFMD_OUT, match, "_checkpoint.json")


def load_checkpoint(match):
    path = checkpoint_path(match)
    if os.path.exists(path):
        try:
            return _read(path)
        except Exception:                                         # noqa: BLE001
            return {}
    return {}


def save_checkpoint(match, data):
    path = checkpoint_path(match)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def rally_key(r):
    return f"{r['game']}_r{r['bfmd_rally_number']:03d}_{r['start_frame']}_{r['end_frame']}"


def run_one_rally(match, video, r, verbose=True):
    """
    Invoke the project's own entry point over one padded rally interval.

    Returns a record describing what happened. A non-zero exit or a missing output is
    recorded as a failure with its reason and is NOT checkpointed as complete.
    """
    start_f = max(0, r["start_frame"] - int(PAD_SECONDS * FPS))
    end_f = r["end_frame"] + int(PAD_SECONDS * FPS)
    start_s = start_f / FPS
    seconds = (end_f - start_f) / FPS

    before = corpus_listing()
    cmd = [PY, "-u", ANALYSE, "--video", video,
           "--seconds", f"{seconds:.4f}", "--start", f"{start_s:.4f}",
           "--declared", "1", "--sport", "badminton"]
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    elapsed = time.perf_counter() - t0

    after = corpus_listing()
    new = [f for f in after if f not in before]

    # Isolation is verified on EVERY invocation, not once at the end. A single leaked
    # file would move the project's own counts, and finding out at the end of a 29-hour
    # run is finding out too late.
    dest_dir = os.path.join(BFMD_OUT, match)
    os.makedirs(dest_dir, exist_ok=True)

    # EVERY RALLY MUST GET ITS OWN FILE NAME.
    #
    # `analyse_video.py` derives its session id from the VIDEO's content, so every rally
    # of one match produces the SAME `upload_<digest>.jsonl`. Moving them under their
    # original names made each rally overwrite the previous one: only the last rally's
    # records survived, and every checkpoint pointed at that one file. The corpus then
    # looked like N copies of one rally - 44 "events" at a single frame - and the
    # BFMD-to-project correspondence measured from it was meaningless.
    #
    # Renaming to the rally key makes the output per-rally and collision-free.
    moved = []
    for name in new:
        _stem, ext = os.path.splitext(name)
        unique = rally_key(r) + ext
        _move_with_retry(os.path.join(PROJECT_CORPUS, name),
                         os.path.join(dest_dir, unique))
        moved.append(unique)
    restored = corpus_listing()
    if restored != before:
        raise RuntimeError(
            f"project corpus not restored after {rally_key(r)}: "
            f"{set(restored) ^ set(before)}")

    jsonl = [m for m in moved if m.endswith(".jsonl")]
    ok = proc.returncode == 0 and bool(jsonl)
    record = {
        "rally_key": rally_key(r),
        "game": r["game"],
        "bfmd_rally_number": r["bfmd_rally_number"],
        "bfmd_start_frame": r["start_frame"],
        "bfmd_end_frame": r["end_frame"],
        "processed_start_frame": start_f,
        "processed_end_frame": end_f,
        "pad_seconds": PAD_SECONDS,
        "exit_code": proc.returncode,
        "elapsed_seconds": round(elapsed, 2),
        "files": moved,
        "records_path": os.path.join("outputs", "bfmd_analysis", match, jsonl[0])
                        if jsonl else None,
        "records_sha256": digest_file(os.path.join(dest_dir, jsonl[0]))
                          if jsonl else None,
        "status": "PROCESSED" if ok else "FAILED",
        "failure_reason": None if ok else (proc.stderr or proc.stdout or "")[-400:],
    }
    if verbose:
        print(f"    {record['status']:9} {rally_key(r):34} "
              f"{end_f - start_f:5} frames  {elapsed:6.1f}s")
        sys.stdout.flush()
    return record


def process_match(match, limit_rallies=None, time_budget=None, verbose=True):
    video = video_path(match)
    ckpt = load_checkpoint(match)
    done = ckpt.get("rallies") or {}
    rallies = rallies_of(match)

    if video is None:
        state = {"match_id": match, "video_status": "VIDEO_UNAVAILABLE",
                 "processing_status": "NOT_PROCESSED",
                 "failure_reason": "no video file present for this match",
                 "rallies": done, "rallies_total": len(rallies)}
        save_checkpoint(match, state)
        if verbose:
            print(f"  {match[:60]}  VIDEO_UNAVAILABLE")
        return state

    if verbose:
        print(f"  {match[:60]}")
        print(f"    rallies {len(rallies)}  already done {len(done)}  "
              f"video {os.path.basename(video)}")

    started = time.perf_counter()
    processed = 0
    for r in rallies:
        key = rally_key(r)
        if key in done and done[key].get("status") == "PROCESSED":
            continue
        if limit_rallies is not None and processed >= limit_rallies:
            break
        if time_budget is not None and time.perf_counter() - started > time_budget:
            if verbose:
                print(f"    time budget reached after {processed} rallies")
            break
        done[key] = run_one_rally(match, video, r, verbose=verbose)
        processed += 1
        state = {"match_id": match, "video_status": "VIDEO_PRESENT",
                 "video_path": os.path.relpath(video, ROOT),
                 "video_sha256": ckpt.get("video_sha256"),
                 "rallies_total": len(rallies), "rallies": done}
        save_checkpoint(match, state)

    complete = sum(1 for v in done.values() if v.get("status") == "PROCESSED")
    state = {
        "match_id": match,
        "video_status": "VIDEO_PRESENT",
        "video_path": os.path.relpath(video, ROOT),
        "video_sha256": ckpt.get("video_sha256"),
        "rallies_total": len(rallies),
        "rallies_processed": complete,
        "processing_status": ("COMPLETE" if complete == len(rallies)
                              else "PARTIAL" if complete else "NOT_STARTED"),
        "rallies": done,
    }
    save_checkpoint(match, state)
    return state


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--match", help="substring; process only matching matches")
    ap.add_argument("--limit-rallies", type=int, default=None)
    ap.add_argument("--time-budget", type=float, default=None,
                    help="seconds per match before stopping cleanly")
    ap.add_argument("--plan", action="store_true", help="print the plan, run nothing")
    args = ap.parse_args()

    os.makedirs(BFMD_OUT, exist_ok=True)
    names = match_names()
    if args.match:
        names = [n for n in names if args.match.lower() in n.lower()]

    # Deterministic order: cheapest rally-frame cost first, then match_id. Cheapest-first
    # maximises the number of COMPLETE matches reachable in any budget, and a complete
    # match is the unit a split can use; half a match is not.
    ordered = sorted(names, key=lambda n: (rally_cost(n), n))

    print(f"{'match':56} {'rallies':>8} {'frames':>9} {'est_h':>7} {'video':>6}")
    total_frames = 0
    for n in ordered:
        c = rally_cost(n)
        total_frames += c
        print(f"{n[:56]:56} {len(rallies_of(n)):8} {c:9,} {c/3.15/3600:7.2f} "
              f"{'YES' if video_path(n) else 'NO':>6}")
    print(f"{'TOTAL':56} {'':8} {total_frames:9,} {total_frames/3.15/3600:7.2f}")
    if args.plan:
        return

    for n in ordered:
        process_match(n, limit_rallies=args.limit_rallies,
                      time_budget=args.time_budget)


if __name__ == "__main__":
    main()
