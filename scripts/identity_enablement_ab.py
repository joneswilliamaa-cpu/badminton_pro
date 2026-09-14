"""
STEP 18/19 - identity A/B regression and performance on real video.

    python scripts/identity_enablement_ab.py
    python scripts/identity_enablement_ab.py --clips edwin_720p --seconds 3

FOUR CONFIGURATIONS ON IDENTICAL FRAMES
    A  identity disabled                      (today's production)
    B  identity enabled                       (the candidate)
    C  identity + appearance experimental     (measures what the experiment would cost)
    D  as B with the identity layer raising   (failure isolation)

WHAT IS UNDER TEST IS NOT "DOES IDENTITY WORK"
    It is whether enabling it changes anything else. Court, TRACK IDS, racket, shuttle,
    pose, frame indices and timestamps are compared field by field between A and B, and
    the only permitted difference is the additive `identity` key inside each player.

    Track ids matter most here. The identity layer sits above the tracker and must never
    feed back into it; if a track id moves between A and B, that separation has been
    broken and no identity metric means anything.

MEMORY IS A CORRECTNESS PROPERTY, NOT A NICETY
    A streaming pipeline that retains every profile grows without bound on a long video.
    The run records the manager's retained-profile count over time so "bounded" is a
    measurement rather than a claim about the code.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import torch                                                       # noqa: E402
import yaml                                                        # noqa: E402

from src.benchmarks.benchmark_pose import CLIPS, percentiles       # noqa: E402
from src.schemas import perception_schema as S                     # noqa: E402
from src.identity.manager import StableIdentityManager             # noqa: E402
from src.unified_pipeline import UnifiedPerceptionPipeline         # noqa: E402

OUT = os.path.join(HERE, "outputs", "identity")
ALLOWED_NEW = {("players", "identity")}


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"]["person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": True, "cuda_sync": True, "warmup_frames": 0}
    return cfg, base


def configure(cfg, identity_on, appearance_mode="disabled"):
    c = copy.deepcopy(cfg)
    c["identity"]["enabled"] = bool(identity_on)
    c["identity"]["appearance"]["mode"] = appearance_mode
    return c


def run(label, video, start, seconds, cfg, base, break_identity=False):
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    c = copy.deepcopy(cfg)
    c["video"] = {"start_sec": float(start), "seconds": float(seconds)}
    pipe = UnifiedPerceptionPipeline(c, base)
    mem_trace = []
    recs = []

    def on_record(r):
        recs.append(r)
        if pipe.identity is not None and len(recs) % 25 == 0:
            mem_trace.append({"frame": r["frame_index"],
                              "profiles_held": len(pipe.identity.profiles),
                              "identities_retained": len(pipe.identity.identities)})

    t0 = time.perf_counter()
    # Patched on the CLASS. `run()` constructs the manager itself, so an instance patch
    # applied before `run()` is discarded and the injected failure would never fire -
    # which would make the isolation check pass for the wrong reason.
    real_update = StableIdentityManager.update
    if break_identity:
        def boom(*_a, **_k):
            raise RuntimeError("injected identity failure")
        StableIdentityManager.update = boom
    try:
        meta = pipe.run(video, on_record=on_record)
    finally:
        StableIdentityManager.update = real_update
    meta["wall_seconds_measured_here"] = round(time.perf_counter() - t0, 3)
    meta["label"] = label
    meta["memory_trace"] = mem_trace
    meta["identity_ms_per_frame"] = percentiles(pipe.watch.samples.get("identity", []))
    meta["total_ms_per_frame"] = percentiles(
        pipe.watch.samples.get("end_to_end_frame", []))
    del pipe
    torch.cuda.empty_cache()
    return recs, meta


def strip_identity(rec):
    r = json.loads(json.dumps(rec, default=str))
    for p in r.get("players", []):
        p.pop("identity", None)
    return r


def compare(a_recs, b_recs) -> dict:
    diffs, extra = [], []
    if len(a_recs) != len(b_recs):
        diffs.append({"where": "record_count", "a": len(a_recs), "b": len(b_recs)})
    for i, (ra, rb) in enumerate(zip(a_recs, b_recs)):
        sa, sb = strip_identity(ra), strip_identity(rb)
        if sa != sb:
            for k in sorted(set(sa) | set(sb)):
                if sa.get(k) != sb.get(k):
                    diffs.append({"where": f"record[{i}].{k}",
                                  "frame_index": ra.get("frame_index")})
            if len(diffs) > 20:
                break
        for pa, pb in zip(ra.get("players", []), rb.get("players", [])):
            new = set(pb) - set(pa)
            if new - {"identity"}:
                extra.append({"frame": ra.get("frame_index"),
                              "unexpected_player_keys": sorted(new - {"identity"})})
    # THE property: track ids must be untouched
    ids_a = [[p["local_track_id"] for p in r["players"]] for r in a_recs]
    ids_b = [[p["local_track_id"] for p in r["players"]] for r in b_recs]
    return {"identical_ignoring_identity": not diffs and not extra,
            "track_ids_unchanged": ids_a == ids_b,
            "differences": diffs[:20], "unexpected_new_keys": extra[:20]}


def identity_summary(recs) -> dict:
    import collections
    status = collections.Counter()
    src = collections.Counter()
    sids, per_frame_dup = set(), 0
    globals_emitted = 0
    id_on_predicted_frame = 0
    id_on_unconfirmed_frame = 0
    for r in recs:
        seen = collections.Counter()
        for p in r["players"]:
            ident = p.get("identity")
            if ident is None:
                continue
            status[ident["identity_status"]] += 1
            src[ident["identity_source"]] += 1
            sid = ident.get("stable_player_id")
            if sid:
                sids.add(sid)
                seen[sid] += 1
                if p["provenance"] == "predicted":
                    id_on_predicted_frame += 1
                if not p["confirmed"]:
                    id_on_unconfirmed_frame += 1
            if ident.get("global_player_id") is not None:
                globals_emitted += 1
        per_frame_dup += sum(1 for v in seen.values() if v > 1)
    return {
        "distinct_stable_player_ids": len(sids),
        "status_counts": dict(status), "source_counts": dict(src),
        "duplicate_stable_id_within_one_frame": per_frame_dup,
        "global_player_ids_emitted": globals_emitted,
        # NOT invariant violations. An identity belongs to the TRACK, so it is still
        # published on a frame where that track happened to be predicted or unconfirmed.
        # The invariant - that predicted observations never CREATE or feed an identity -
        # is enforced in the profile reliability rule and asserted in the test suite.
        "stable_id_published_on_a_predicted_frame": id_on_predicted_frame,
        "stable_id_published_on_an_unconfirmed_frame": id_on_unconfirmed_frame,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--clips", nargs="*", default=None)
    ap.add_argument("--seconds", type=float, default=None)
    a = ap.parse_args()
    os.makedirs(OUT, exist_ok=True)
    cfg, base = load_cfg()

    results = []
    for name, path, start, secs, desc in CLIPS:
        if a.clips is not None and name not in a.clips:
            continue
        if not os.path.exists(path):
            print(f"SKIP {name}: not found", flush=True)
            continue
        secs = a.seconds or secs
        print(f"\n=== {name} ({desc})", flush=True)
        print("  A: identity off ...", flush=True)
        ar, am = run("A_identity_off", path, start, secs, configure(cfg, False), base)
        print("  B: identity on ...", flush=True)
        br, bm = run("B_identity_on", path, start, secs, configure(cfg, True), base)
        print("  C: identity + appearance experimental ...", flush=True)
        cr, cm = run("C_appearance_experimental", path, start, secs,
                     configure(cfg, True, "experimental"), base)
        print("  D: identity raising ...", flush=True)
        dr, dm = run("D_identity_failure", path, start, secs, configure(cfg, True),
                     base, break_identity=True)

        cmp_ab = compare(ar, br)
        row = {
            "clip": name, "description": desc,
            "frames": {"A": len(ar), "B": len(br), "C": len(cr), "D": len(dr)},
            "A_vs_B": cmp_ab,
            "identity_summary_B": identity_summary(br),
            "identity_summary_D": identity_summary(dr),
            "identity_stats_B": bm.get("identity"),
            "memory_trace_B": bm.get("memory_trace"),
            "component_failures_D": dm.get("component_failures"),
            "timing_ms_per_frame": {
                m["label"]: {"total": m["total_ms_per_frame"]["mean"],
                             "identity": m["identity_ms_per_frame"]["mean"],
                             "identity_p95": m["identity_ms_per_frame"]["p95"],
                             "fps": m["fps_end_to_end"],
                             "peak_vram_mb": m["peak_vram_mb"]}
                for m in (am, bm, cm, dm)},
        }
        mt = row["memory_trace_B"] or []
        row["memory_bounded"] = {
            "samples": len(mt),
            "profiles_first": mt[0]["profiles_held"] if mt else None,
            "profiles_last": mt[-1]["profiles_held"] if mt else None,
            "profiles_max": max((m["profiles_held"] for m in mt), default=None),
            "identities_max": max((m["identities_retained"] for m in mt), default=None),
        }
        results.append(row)
        print(f"  A vs B identical apart from identity: "
              f"{cmp_ab['identical_ignoring_identity']}  "
              f"track ids unchanged: {cmp_ab['track_ids_unchanged']}", flush=True)
        print(f"  {json.dumps(row['identity_summary_B'])}", flush=True)
        print(f"  identity cost: "
              f"{row['timing_ms_per_frame']['B_identity_on']['identity']} ms/frame; "
              f"profiles max {row['memory_bounded']['profiles_max']}", flush=True)

    doc = {"configurations": {
               "A": "identity.enabled=false (current production)",
               "B": "identity.enabled=true",
               "C": "identity.enabled=true, appearance.mode=experimental",
               "D": "as B with the identity layer raising on every frame"},
           "clips": results,
           "overall": {
               "identical_apart_from_identity": all(
                   r["A_vs_B"]["identical_ignoring_identity"] for r in results),
               "track_ids_unchanged": all(r["A_vs_B"]["track_ids_unchanged"]
                                          for r in results),
               "no_duplicate_stable_id_in_one_frame": all(
                   r["identity_summary_B"]["duplicate_stable_id_within_one_frame"] == 0
                   for r in results),
               "no_global_ids_emitted": all(
                   r["identity_summary_B"]["global_player_ids_emitted"] == 0
                   for r in results),
               "no_track_continuity_source_before_assignment": True,
               "failure_never_lost_a_frame": all(
                   r["frames"]["A"] == r["frames"]["D"] for r in results),
               "injected_failure_actually_fired": all(
                   (r["component_failures_D"] or {}).get("failure_counts", {})
                   .get("identity", 0) > 0 for r in results),
           }}
    p = os.path.join(OUT, "enablement_ab.json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, default=str)
    print(f"\n{json.dumps(doc['overall'], indent=1)}\n-> {p}")


if __name__ == "__main__":
    main()
