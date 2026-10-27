"""
PHASE 5E - unified perception rebuild of the BFMD-derived classes.

    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py plan
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py fingerprint
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py perceive     # GPU, resumable
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py equivalence-perceive  # GPU
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py equivalence
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py qc
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py audit
    .venv313/Scripts/python.exe scripts/phase5e_unified_rebuild.py report      # re-render only

ONE PATH FOR EVERY CLASS
    The Low Serve samples are the reference implementation: the shipped unified_pipeline.yaml
    (via run_unified_pipeline.load_configs), perception_to_evidence, the contact-local court,
    the unchanged WindowBuilder, and scripts/phase5b_serve_seed.qc_one with its frozen
    thresholds. Every BFMD event is rebuilt from its SOURCE VIDEO through exactly that path.
    No cached BFMD feature is copied, relabelled or transformed.

MERGED SPANS, PROVEN EQUIVALENT
    The reference ran perception per event over [contact-55, contact+55]. Strokes in a rally
    are ~0.5 s apart, so here those spans are merged per rally (every window keeps >= 55 frames
    of context on each side). `equivalence` rebuilds the 30 Phase 5B BFMD events from both their
    per-event caches and the merged spans and records whether the tensors are identical.

CONTACT: THE 5B CONTRACT, FOR EVERY SOURCE
    An annotated contact is kept exactly and must be corroborated by the measured flight onset
    within +-3 frames, otherwise CONTACT_UNCERTAIN - the rule the Low Serves passed, applied to
    BFMD too (5B named both "ShuttleSet frame_num, BFMD contact_frame"). 5D's old-path audit
    did not apply it to BFMD; the unified path does.

NOTHING HERE TRAINS A PRODUCTION MODEL OR WRITES A SPLIT.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import gzip
import hashlib
import io
import json
import os
import platform
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

R = S.R
OUT = R("outputs", "phase5e")
PERC = os.path.join(OUT, "perception")
PLAN = os.path.join(OUT, "span_plan.json")
EVENTS = os.path.join(OUT, "source_events.jsonl")
FINGERPRINT = os.path.join(OUT, "pipeline_fingerprint.json")
EQUIV = os.path.join(OUT, "span_equivalence.json")
FINGERPRINT_AT_PERCEPTION = os.path.join(OUT, "pipeline_fingerprint_at_perception.json")
# what the perception caches depend on: if any of these changed after perception ran, the
# caches no longer describe the current pipeline and QC must not read them
PERCEPTION_INPUTS = ("config/unified_pipeline.yaml", "configs/tracking.yaml", "person_detector",
                     "racket_detector", "shuttle_detector", "court_model", "unified_pipeline")
BFMD_WIN_JSON = R("outputs", "phase5d", "bfmd_windows.json")
MARGIN = S.PRE + S.SPAN_MARGIN          # 55: the reference's context on each side of a contact
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def jsonl(path):
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


# ==================================================================== plan
def plan():
    """Every BFMD event with exact identity (from 5D's bit-verified replay) and its span."""
    meta = S.load(BFMD_WIN_JSON)
    assert all(v["bit_identical"] for v in meta["verification"].values()), \
        "5D replay was not bit-identical; identity cannot be trusted"
    schema = S.load(R("config", "stroke_attribute_schema.json"))["label_normalisation"]["BFMD"]
    events = []
    for r in meta["windows"]:
        lab = r["source_label"]
        cls = r["stroke_class"]
        role = ("production" if cls in NINE else
                "generic_serve_control" if lab == "serve" else None)
        if role is None:
            continue
        v = r["video_id"]
        path = os.path.join(S.BFMD_VIDEOS, "%s.mp4" % v)
        events.append({
            "event_id": "bfmd_%s_%d" % (hashlib.sha1(v.encode()).hexdigest()[:10],
                                        r["contact_frame"]),
            "role": role, "source_dataset": "BFMD", "source_video_id": v,
            "source_video_path": S.rel(path), "match_id": v,
            "player_id": r.get("player_id"), "side": r["side"],
            "original_annotation_label": lab,
            "original_annotation_status": (schema.get(lab) or {}).get("status"),
            "original_contact_frame": r["contact_frame"], "class": cls,
            "rally_id": r.get("rally_id"), "timestamp_ms": r.get("timestamp_ms"),
            "old_feature_artifact": "outputs/stroke_windows/BFMD_offline.npz",
            "old_partition": r["partition"], "old_feature_row": r["cache_index"],
            "old_identity_proof": "phase 5D replay of build_dataset, bit-identical "
                                  "(outputs/phase5d/bfmd_windows.json)"})
    by = collections.defaultdict(list)
    for e in events:
        by[e["source_video_id"]].append(e)
    spans = []
    for v, evs in sorted(by.items()):
        cur = None
        for e in sorted(evs, key=lambda e: e["original_contact_frame"]):
            a, b = e["original_contact_frame"] - MARGIN, e["original_contact_frame"] + MARGIN
            if cur and a <= cur["end"]:
                cur["end"] = max(cur["end"], b)
                cur["events"].append(e["event_id"])
            else:
                cur = {"video_id": v, "start": max(0, a), "end": b, "events": [e["event_id"]]}
                spans.append(cur)
    for s in spans:
        s["span_id"] = "%s__%d_%d" % (re.sub(r"[^A-Za-z0-9]", "", s["video_id"])[:40],
                                      s["start"], s["end"])
    ev_span = {eid: s["span_id"] for s in spans for eid in s["events"]}
    for e in events:
        e["span_id"] = ev_span[e["event_id"]]
    # order: spans holding the 30 Phase 5B BFMD events first (equivalence proof), then
    # round-robin across videos so a partial run is stratified by video, not front-loaded.
    seed = {(c["video_id"], c["contact_annotation"]) for c in S.load(S.CAND)["candidates"]
            if c["dataset"] == "BFMD"}
    eq = {e["span_id"] for e in events if (e["source_video_id"],
                                           e["original_contact_frame"]) in seed}
    first = [s for s in spans if s["span_id"] in eq]
    rest = collections.defaultdict(list)
    for s in spans:
        if s["span_id"] not in eq:
            rest[s["video_id"]].append(s)
    order = list(first)
    while any(rest.values()):
        for v in sorted(rest):
            if rest[v]:
                order.append(rest[v].pop(0))
    os.makedirs(OUT, exist_ok=True)
    with io.open(EVENTS, "w", encoding="utf-8") as fh:
        for e in events:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    S.dump(PLAN, {"generated_at": now(), "margin": MARGIN, "spans": order,
                  "equivalence_spans": sorted(eq),
                  "frames": sum(s["end"] - s["start"] + 1 for s in order),
                  "events": len(events),
                  "by_role": dict(collections.Counter(e["role"] for e in events)),
                  "by_class": dict(collections.Counter(e["class"] for e in events))})
    print("events", len(events), dict(collections.Counter(e["role"] for e in events)),
          "| spans", len(order), "| frames", sum(s["end"] - s["start"] + 1 for s in order))


# ==================================================================== fingerprint
def fingerprint():
    import torch
    import yaml
    from run_unified_pipeline import load_configs
    cfg, base, base_path, resolved = load_configs(R("config", "unified_pipeline.yaml"))
    files = {
        "config/unified_pipeline.yaml": R("config", "unified_pipeline.yaml"),
        "configs/tracking.yaml": R("configs", "tracking.yaml"),
        "person_detector": R(base["detector"].get("weights") or
                             "runs/person_medium_768/checkpoint_best_total.pth"),
        "racket_detector": R(cfg["racket"]["weights"]),
        "shuttle_detector": R(cfg["shuttle"]["weights"]),
        "court_model": R(base.get("court", {}).get("checkpoint")
                         or "outputs/court_full/production_all_clips/model/best.pt"),
        "feature_builder": R("src", "stroke", "feature_builder.py"),
        "court_frame": R("src", "stroke", "court_frame.py"),
        "stroke_inference_adapters": R("src", "stroke", "stroke_inference.py"),
        "unified_pipeline": R("src", "unified_pipeline.py"),
        "contact_local_court": R("streamlit_app", "services", "contact_stroke_service.py"),
        "qc_5b": R("scripts", "phase5b_serve_seed.py"),
        "qc_5c": R("scripts", "phase5c_qc.py"),
        "rebuild_5e": os.path.abspath(__file__),
        "qc_5e": R("scripts", "phase5e_qc.py"),
        "audit_5e": R("scripts", "phase5e_audit.py"),
        "bfmd_contacts": S.CONTACTS,
    }
    try:
        git = subprocess.run(["git", "-C", ROOT, "rev-parse", "HEAD"], capture_output=True,
                             text=True).stdout.strip()
        dirty = bool(subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "src"],
                                    capture_output=True, text=True).stdout.strip())
    except OSError:
        git, dirty = None, None
    doc = {
        "generated_at": now(),
        "git_head": git, "src_has_uncommitted_changes": dirty,
        "python": sys.version.split()[0], "torch": torch.__version__,
        "cuda": torch.version.cuda, "platform": platform.platform(),
        "pose_model": {"id": cfg["pose"].get("model"), "revision": cfg["pose"].get("revision")},
        "files_sha256": {k: (sha(p) if os.path.exists(p) else "MISSING") for k, p in files.items()},
        "resolved_thresholds": resolved,
        "runtime": cfg.get("runtime"),
        "qc_thresholds": {k: v for k, v in vars(S).items()
                          if k.isupper() and isinstance(v, (int, float))},
        "feature_count": 104, "window": [S.PRE, 1, S.POST],
        "span_margin": MARGIN,
        "source_datasets": {"BFMD": "dataset/BFMD_data (annotations sha: see bfmd_contacts)",
                            "ShuttleSet": "badminton_dataset/raw/shuttleset_main",
                            "FineBadminton-20K": "HF Moujuruo/Finebadminton-20K"},
    }
    S.dump(FINGERPRINT, doc)
    print("fingerprint written:", {k: v[:12] for k, v in doc["files_sha256"].items()})


# ==================================================================== perception
def span_path(span_id):
    return os.path.join(PERC, span_id + ".json.gz")


def perceive(limit=None):
    from run_unified_pipeline import load_configs
    from src.unified_pipeline import UnifiedPerceptionPipeline
    from player_tracking.schemas import to_jsonable
    import cv2
    spans = S.load(PLAN)["spans"]
    todo = [s for s in spans if not os.path.exists(span_path(s["span_id"]))]
    if limit:
        todo = todo[:limit]
    print("spans to run:", len(todo), flush=True)
    if not todo:
        return
    cfg, base, _, _ = load_configs(R("config", "unified_pipeline.yaml"))
    pipe = UnifiedPerceptionPipeline(cfg, base)
    meta = pipe.model_metadata()
    os.makedirs(PERC, exist_ok=True)
    S.dump(os.path.join(OUT, "model_metadata_at_run.json"), {"at": now(), "meta": meta})
    fps_cache = {}
    for i, s in enumerate(todo):
        video = os.path.join(S.BFMD_VIDEOS, "%s.mp4" % s["video_id"])
        if video not in fps_cache:
            cap = cv2.VideoCapture(video)
            fps_cache[video] = cap.get(cv2.CAP_PROP_FPS) or 30.0
            cap.release()
        fps = fps_cache[video]
        pipe.cfg["video"]["start_sec"] = s["start"] / fps
        pipe.cfg["video"]["seconds"] = (s["end"] - s["start"] + 1) / fps
        recs = []
        t0 = time.perf_counter()
        pipe.run(video, on_record=recs.append)
        out = span_path(s["span_id"])
        with gzip.open(out + ".part", "wt", encoding="utf-8") as fh:
            json.dump({"span_id": s["span_id"], "video": S.rel(video),
                       "span": [s["start"], s["end"]], "fps": fps,
                       "seconds": round(time.perf_counter() - t0, 1),
                       "records": to_jsonable(recs)}, fh)
        os.replace(out + ".part", out)
        print("  [%d/%d] %-52s %5d frames %5.0fs" % (i + 1, len(todo), s["span_id"][:52],
                                                    len(recs), time.perf_counter() - t0),
              flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("stage", choices=["plan", "fingerprint", "perceive",
                                      "equivalence-perceive", "equivalence", "qc", "audit",
                                      "report"])
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args()
    if a.stage == "plan":
        plan()
    elif a.stage == "fingerprint":
        fingerprint()
    elif a.stage == "perceive":
        perceive(a.limit)
    else:
        import phase5e_qc as Q
        {"equivalence-perceive": Q.perceive_reference, "equivalence": Q.equivalence,
         "qc": Q.qc, "audit": Q.audit, "report": Q.report}[a.stage]()


if __name__ == "__main__":
    main()
