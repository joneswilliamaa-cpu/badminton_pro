"""
PHASE 5F - Blocker 1: per-event perception rebuild of the mid-rally BFMD events.

    .venv313/Scripts/python.exe scripts/phase5f_per_event.py manifest
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py reset-test --order A,B,A,C,A
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py reset-test --order A
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py perceive        # GPU, resumable
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py equivalence-perceive  # GPU
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py equivalence
    .venv313/Scripts/python.exe scripts/phase5f_per_event.py qc

WHAT CHANGES
    Only the perception state's starting point. Every rebuilt event is perceived on its own,
    over [contact-55, contact+55], by a run that starts from fresh state - exactly the
    per-event reference that produced the Low Serves (phase5b_serve_seed.perceive). Same
    config, checkpoints, thresholds, contact rule, feature builder and QC as Phase 5E.

WHICH EVENTS
    An event is rebuilt when its Phase 5E merged span did NOT start where its per-event span
    starts. Events whose merged span opens at max(0, contact-55) began from the same frame,
    with the same fresh state - Phase 5E proved those byte-identical in the window (19/19) -
    and are re-checked here on a further sample before they are reused.

NOTHING HERE TRAINS A MODEL OR WRITES A SPLIT. Phase 5E artifacts are read, never written.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import gzip
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402

R = S.R
OUT = R("outputs", "phase5f")
PER_EVENT = os.path.join(OUT, "per_event")
MANIFEST = os.path.join(OUT, "per_event_rebuild_manifest.jsonl")
MANIFEST_SUMMARY = os.path.join(OUT, "per_event_rebuild_summary.json")
RESET_DIR = os.path.join(OUT, "reset_test")
RESET_DOC = os.path.join(OUT, "reset_test.json")
EQ_SAMPLE = os.path.join(OUT, "equivalence_sample.json")
EQ_RERUN = os.path.join(OUT, "equivalence_rerun")          # independent re-runs (reverse order)
EQ_START = os.path.join(OUT, "equivalence_rally_start")    # per-event runs of rally-start events
FINGERPRINT_AT_START = os.path.join(OUT, "pipeline_fingerprint_at_perception.json")


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def per_event_span(cf):
    """5B's span_of for a BFMD candidate: search = cf +- 15, plus the 40-frame margin."""
    return max(0, cf - S.ANNOT_SEARCH - S.SPAN_MARGIN), cf + S.ANNOT_SEARCH + S.SPAN_MARGIN


def cache_path(event_id, folder=PER_EVENT):
    return os.path.join(folder, os.path.basename(Q.S_PERC_PATH({"event_id": event_id})))


# ==================================================================== manifest
def manifest():
    """The exact rebuild population, from the Phase 5E provenance artifacts."""
    evs = Q.events()
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    qc5e = {r["event_id"]: r for r in Q.jsonl(Q.REBUILD_QC)}
    rows, excluded = [], collections.Counter()
    for e in evs:
        cf = e["original_contact_frame"]
        lo, hi = per_event_span(cf)
        sp = spans[e["span_id"]]
        r5 = qc5e.get(e["event_id"]) or {}
        if sp["start"] == lo:
            excluded[e["class"] or "generic_serve_control"] += 1
            continue
        rows.append({"event_id": e["event_id"], "role": e["role"], "class": e["class"],
                     "source_video_id": e["source_video_id"],
                     "source_video_path": e["source_video_path"],
                     "contact_frame": cf, "side": e["side"],
                     "per_event_span": [lo, hi],
                     "phase5e_span_id": e["span_id"],
                     "phase5e_merged_span": [sp["start"], sp["end"]],
                     "phase5e_warmup_frames": cf - sp["start"],
                     "per_event_warmup_frames": cf - lo,
                     "phase5e_qc_status": r5.get("qc_status"),
                     "phase5e_rejection_reason": r5.get("rejection_reason"),
                     "reason": "MID_RALLY: Phase 5E merged span started %d frames before the "
                               "per-event span" % (lo - sp["start"]),
                     "cache": S.rel(cache_path(e["event_id"]))})
    # order: the 17 Phase 5E mid-rally references first, then the 5F equivalence sample,
    # then round-robin over videos so a partial run is stratified by video
    ref = [c["event_id"] for c in Q.equivalence_sample()["candidates"]]
    samp = [r["event_id"] for r in equivalence_rows(rows)["rebuilt"]]
    first = ref + [x for x in samp if x not in ref]
    by_id = {r["event_id"]: r for r in rows}
    head = [by_id[x] for x in first if x in by_id]
    rest = collections.defaultdict(list)
    for r in sorted(rows, key=lambda r: (r["source_video_id"], r["contact_frame"])):
        if r["event_id"] not in set(first):
            rest[r["source_video_id"]].append(r)
    order = list(head)
    while any(rest.values()):
        for v in sorted(rest):
            if rest[v]:
                order.append(rest[v].pop(0))
    assert len(order) == len(rows) == len({r["event_id"] for r in order})
    os.makedirs(OUT, exist_ok=True)
    with io.open(MANIFEST, "w", encoding="utf-8") as fh:
        for i, r in enumerate(order):
            fh.write(json.dumps(dict(r, order=i), ensure_ascii=False) + "\n")
    summary = {"generated_at": now(), "source_events": len(evs), "rebuild": len(rows),
               "excluded_rally_start": sum(excluded.values()),
               "rebuild_by_class": dict(collections.Counter(
                   r["class"] or "generic_serve_control" for r in rows)),
               "excluded_by_class": dict(excluded),
               "frames": sum(r["per_event_span"][1] - r["per_event_span"][0] + 1 for r in rows),
               "rule": "rebuild iff the Phase 5E merged span did not start at the per-event "
                       "span start max(0, contact-55)",
               "provenance": {"events": S.rel(E.EVENTS), "plan": S.rel(E.PLAN),
                              "phase5e_qc": S.rel(Q.REBUILD_QC)}}
    S.dump(MANIFEST_SUMMARY, summary)
    print({k: summary[k] for k in ("source_events", "rebuild", "excluded_rally_start",
                                   "frames")}, summary["rebuild_by_class"])
    return summary


def load_manifest():
    return Q.jsonl(MANIFEST)


# ==================================================================== perception
def _pipeline():
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    cfg, base, _, _ = load_configs(R("config", "unified_pipeline.yaml"))
    return UnifiedPerceptionPipeline(cfg, base)


def run_event(pipe, event_id, video_rel, lo, hi, out_path):
    """
    One event from fresh state - the body of phase5b_serve_seed.perceive, unchanged:
    start_sec = lo / fps, seconds = (hi - lo + 1) / fps, pipe.run builds every stateful
    component anew. Written atomically.
    """
    import cv2
    from player_tracking.schemas import to_jsonable
    video = R(video_rel)
    cap = cv2.VideoCapture(video)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    cap.release()
    pipe.cfg["video"]["start_sec"] = lo / fps
    pipe.cfg["video"]["seconds"] = (hi - lo + 1) / fps
    recs = []
    t0 = time.perf_counter()
    pipe.run(video, on_record=recs.append)
    secs = round(time.perf_counter() - t0, 1)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with gzip.open(out_path + ".part", "wt", encoding="utf-8") as fh:
        json.dump({"event_id": event_id, "video": video_rel, "span": [lo, hi], "fps": fps,
                   "seconds": secs, "records": to_jsonable(recs)}, fh)
    os.replace(out_path + ".part", out_path)
    return len(recs), secs


FINGERPRINT = os.path.join(OUT, "pipeline_fingerprint.json")
FINGERPRINT_5F_FILES = {"per_event_5f": os.path.join(ROOT, "scripts", "phase5f_per_event.py"),
                        "sources_5f": os.path.join(ROOT, "scripts", "phase5f_sources.py"),
                        "qc_5f": os.path.join(ROOT, "scripts", "phase5f_qc.py"),
                        "audit_5f": os.path.join(ROOT, "scripts", "phase5f_audit.py")}


def fingerprint():
    """
    Phase 5E's fingerprint logic, written to the PHASE 5F path (never to outputs/phase5e),
    plus the hashes of the Phase 5F scripts.
    """
    saved = E.FINGERPRINT
    try:
        E.FINGERPRINT = FINGERPRINT
        E.fingerprint()
    finally:
        E.FINGERPRINT = saved
    doc = S.load(FINGERPRINT)
    doc["files_sha256"].update({k: E.sha(p) for k, p in FINGERPRINT_5F_FILES.items()
                                if os.path.exists(p)})
    S.dump(FINGERPRINT, doc)
    return doc


def guard_fingerprint():
    """Freeze the perception-time fingerprint once; refuse to run if the inputs moved since."""
    cur = fingerprint()
    at5e = S.load(E.FINGERPRINT_AT_PERCEPTION)
    moved = [k for k in E.PERCEPTION_INPUTS
             if at5e["files_sha256"].get(k) != cur["files_sha256"].get(k)]
    if at5e.get("pose_model") != cur.get("pose_model"):
        moved.append("pose_model")
    if moved:
        raise SystemExit("PERCEPTION INPUTS DIFFER FROM PHASE 5E: %s - STOP" % moved)
    if not os.path.exists(FINGERPRINT_AT_START):
        os.makedirs(OUT, exist_ok=True)
        S.dump(FINGERPRINT_AT_START, cur)
    return cur


def perceive(limit=None):
    guard_fingerprint()
    todo = [r for r in load_manifest() if not os.path.exists(R(r["cache"]))]
    if limit:
        todo = todo[:limit]
    print("per-event rebuild: %d to run" % len(todo), flush=True)
    if not todo:
        return
    pipe = _pipeline()
    S.dump(os.path.join(OUT, "model_metadata_at_run.json"),
           {"at": now(), "meta": pipe.model_metadata()})
    for i, r in enumerate(todo):
        lo, hi = r["per_event_span"]
        n, secs = run_event(pipe, r["event_id"], r["source_video_path"], lo, hi, R(r["cache"]))
        print("  [%d/%d] %-26s %4d frames %4.0fs" % (i + 1, len(todo), r["event_id"], n, secs),
              flush=True)


# ==================================================================== reset test
def reset_events():
    """A, B, C: the first manifest events of three different videos (fixed by the order)."""
    out, seen = [], set()
    for r in load_manifest():
        if r["source_video_id"] not in seen:
            seen.add(r["source_video_id"])
            out.append(r)
        if len(out) == 3:
            break
    return dict(zip("ABC", out))


def reset_test(order):
    """
    Independence of event state: run the events in `order` (e.g. A,B,A,C,A) in ONE process,
    writing each run to its own file; a second invocation with order A runs A first in a
    FRESH process. `reset_compare` then requires every A run to be byte-identical.
    """
    guard_fingerprint()
    ev = reset_events()
    pipe = _pipeline()
    tag = "".join(order)
    for k, letter in enumerate(order):
        r = ev[letter]
        lo, hi = r["per_event_span"]
        p = os.path.join(RESET_DIR, "%s_pos%d_%s.json.gz" % (tag, k, letter))
        n, secs = run_event(pipe, r["event_id"], r["source_video_path"], lo, hi, p)
        print("  reset-test %s pos %d %s %s %d frames %.0fs" % (tag, k, letter, r["event_id"],
                                                                n, secs), flush=True)


def _canon(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        d = json.load(fh)
    return json.dumps(d["records"], sort_keys=True)


def reset_compare():
    import hashlib
    ev = reset_events()
    runs = sorted(f for f in os.listdir(RESET_DIR) if f.endswith(".json.gz"))
    by = collections.defaultdict(list)
    for f in runs:
        letter = f.split("_")[-1].split(".")[0]
        by[letter].append(f)
    rows = {}
    for letter, fs in sorted(by.items()):
        hs = {f: hashlib.sha256(_canon(os.path.join(RESET_DIR, f)).encode()).hexdigest()
              for f in fs}
        rows[letter] = {"event_id": ev[letter]["event_id"], "runs": hs,
                        "identical": len(set(hs.values())) == 1}
    a = rows.get("A", {})
    doc = {"generated_at": now(),
           "design": "A run alone in a fresh process, and first / third / fifth in one process "
                     "after B and C (different videos); every A run must be byte-identical "
                     "(all frame records, all fields)",
           "events": {k: v["event_id"] for k, v in ev.items()}, "rows": rows,
           "a_runs": len(a.get("runs", {})),
           "verdict": ("PASS" if a.get("identical") and len(a.get("runs", {})) >= 4 else
                       "INCOMPLETE" if len(a.get("runs", {})) < 4 else "FAIL")}
    S.dump(RESET_DOC, doc)
    print(doc["verdict"], {k: (len(v["runs"]), v["identical"]) for k, v in rows.items()})
    return doc


# ==================================================================== equivalence sample
def equivalence_rows(rows=None):
    """
    Pre-registered (fixed before any 5F perception ran): per video, the rebuilt events at
    the 25th and 75th percentile of contact order (independence re-run), and the rally-start
    events at the 25th and 75th percentile, excluding the 19 Phase 5E first-event checks
    (rally-start per-event vs rally-level).
    """
    if os.path.exists(EQ_SAMPLE):
        return S.load(EQ_SAMPLE)
    rows = rows if rows is not None else load_manifest()
    rebuilt = collections.defaultdict(list)
    for r in rows:
        rebuilt[r["source_video_id"]].append(r)
    rb_ids = {r["event_id"] for r in rows}
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    prior = {r.get("unified_event_id") for r in S.load(E.EQUIV)["rows"]}
    start = collections.defaultdict(list)
    for e in Q.events():
        lo, _ = per_event_span(e["original_contact_frame"])
        if e["event_id"] not in rb_ids and spans[e["span_id"]]["start"] == lo \
                and e["event_id"] not in prior:
            start[e["source_video_id"]].append(e)

    def quart(xs, key):
        xs = sorted(xs, key=key)
        return [] if not xs else sorted({xs[int(len(xs) * q)]["event_id"]
                                         for q in (0.25, 0.75)})
    out_rb, out_rs = [], []
    by_id = {r["event_id"]: r for r in rows}
    ev_id = {e["event_id"]: e for e in Q.events()}
    for v in sorted(rebuilt):
        out_rb += [by_id[i] for i in quart(rebuilt[v], lambda r: r["contact_frame"])]
    for v in sorted(start):
        for i in quart(start[v], lambda e: e["original_contact_frame"]):
            e = ev_id[i]
            lo, hi = per_event_span(e["original_contact_frame"])
            out_rs.append({"event_id": i, "role": e["role"], "class": e["class"],
                           "source_video_id": e["source_video_id"],
                           "source_video_path": e["source_video_path"],
                           "contact_frame": e["original_contact_frame"], "side": e["side"],
                           "per_event_span": [lo, hi], "phase5e_span_id": e["span_id"]})
    doc = {"generated_at": now(),
           "rule": "fixed before any Phase 5F perception: per video, the 25th/75th percentile "
                   "event by contact frame - of the rebuilt events (independence re-run in a "
                   "fresh process, REVERSE order) and of the rally-start events not already "
                   "checked in Phase 5E (per-event vs rally-level)",
           "rebuilt": out_rb, "rally_start": out_rs}
    os.makedirs(OUT, exist_ok=True)
    S.dump(EQ_SAMPLE, doc)
    return doc


def equivalence_perceive():
    """GPU: independent re-runs (reverse order, fresh process) + rally-start per-event runs."""
    guard_fingerprint()
    doc = equivalence_rows()
    pipe = _pipeline()
    jobs = [(r, os.path.join(EQ_RERUN, os.path.basename(cache_path(r["event_id"]))))
            for r in reversed(doc["rebuilt"])]
    jobs += [(r, os.path.join(EQ_START, os.path.basename(cache_path(r["event_id"]))))
             for r in doc["rally_start"]]
    for i, (r, p) in enumerate(jobs):
        if os.path.exists(p):
            continue
        lo, hi = r["per_event_span"]
        n, secs = run_event(pipe, r["event_id"], r["source_video_path"], lo, hi, p)
        print("  [%d/%d] %s %d frames %.0fs" % (i + 1, len(jobs), r["event_id"], n, secs),
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["manifest", "reset-test", "reset-compare", "perceive",
                                      "equivalence-perceive", "equivalence", "qc"])
    ap.add_argument("--order", default="A")
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    if a.stage == "manifest":
        manifest()
    elif a.stage == "reset-test":
        reset_test(a.order.split(","))
    elif a.stage == "reset-compare":
        reset_compare()
    elif a.stage == "perceive":
        perceive(a.limit)
    elif a.stage == "equivalence-perceive":
        equivalence_perceive()
    else:
        import phase5f_qc as F
        {"equivalence": F.equivalence, "qc": F.qc}[a.stage]()


if __name__ == "__main__":
    main()
