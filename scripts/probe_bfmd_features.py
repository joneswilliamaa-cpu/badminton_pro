"""
Phase 16 section 5 - can the EXISTING feature extractor consume BFMD-derived records?

TWO RUNS, AND THE DIFFERENCE BETWEEN THEM IS THE FINDING.

  RUN A  the honest one. A BFMD hit carries BFMD's own status, not a project contact
         status. This is what actually happens if you hand BFMD to the feature layer.

  RUN B  a CAPABILITY PROBE. The same records, but the event is stamped with the project's
         CONTACT_EVENT_CANDIDATE status - which is a thing only the project's contact
         detector may produce. This measures what the feature layer WOULD yield if a real
         project contact event existed at that frame. Its output is a measurement of the
         FEATURE LAYER, never a training candidate, and nothing it produces is persisted.

Nothing here trains, and no feature value is copied from BFMD into a project feature.
BFMD's shuttle and player boxes are fed in as OBSERVATIONS, exactly as the pipeline feeds
its own detector output; the 19 features are then computed by the project's own code.
"""
import collections
import gc
import glob
import io
import json
import os
import sys

sys.path.insert(0, r"E:\badmitnton")

from src.components.shot_features import ShotFeatureExtractor          # noqa: E402
from streamlit_app.services import shot_event_service as SE            # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS       # noqa: E402

BASE = r"E:\badmitnton\dataset\BFMD_data\annotations"
OUT = (r"C:\Users\Welcome\AppData\Local\Temp\claude"
       r"\e--badmitnton\dbf5e4d1-c44e-4bf2-976d-8d89ffe8070d\scratchpad")

W, H, FPS = 1280, 720, 30.0

# THE AUTHORITATIVE PRODUCTION RUNTIME CONFIG, read from its source of truth.
#
# There are TWO configurations and they differ, which is worth stating precisely because
# an earlier version of this probe conflated them:
#
#   BASE_CONFIG               config/unified_pipeline.yaml. Ships enabled:false with the
#                             five calibrated values null. It is a base, not what runs.
#   PRODUCTION_RUNTIME_CONFIG what analyse_video.py actually executes, produced by
#                             experimental_full_stack.build_production_config(). It
#                             enables the layer with declared windows of 0.25 s either
#                             side and real minimums.
#
# The runtime config is authoritative for anything analyse_video.py does, and it is READ
# here rather than retyped so this probe cannot drift from the pipeline it is measuring.
def _production_shot_feature_config():
    import yaml
    from src import experimental_full_stack as EFS
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    with open(os.path.join(root, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    prod = EFS.build_production_config(cfg, domain_sport="badminton",
                                       domain_declared=True, enable_llm=False)
    block = dict(prod["shot_feature_extraction"])
    # ShotFeaturePolicy rejects unknown keys, so pass only what it declares.
    allowed = {"enabled", "mode", "action", "policy_version", "pre_window_seconds",
               "post_window_seconds", "min_pre_observations", "min_post_observations",
               "min_temporal_coverage", "default_fps", "max_retained_frames",
               "max_active_events", "emit_metric_when_court_valid",
               "require_attribution_for_player_features"}
    return {k: v for k, v in block.items() if k in allowed}


PROBE_POLICY = _production_shot_feature_config()

SAMPLE_MATCHES = 3          # representative: one per tournament family, sorted order
RALLIES_PER_MATCH = 6


def percent_box(p):
    """BFMD percent coords -> pixel xyxy. A unit conversion, not a feature."""
    x = p["x"] * W / 100.0
    y = p["y"] * H / 100.0
    return (x, y, x + p["width"] * W / 100.0, y + p["height"] * H / 100.0)


def load_shuttle(match):
    path = os.path.join(BASE, "shuttle", match + ".json")
    doc = json.load(io.open(path, encoding="utf-8"))
    seq = (((doc.get("predictions") or [{}])[0].get("result") or [{}])[0]
           .get("value") or {}).get("sequence") or []
    return {p["frame"]: percent_box(p) for p in seq if p.get("enabled")}


def load_pose(match):
    """rally key -> {frame:int -> [persons]}. Returned per rally to bound memory."""
    path = os.path.join(BASE, "pose", match + ".json")
    doc = json.load(io.open(path, encoding="utf-8"))
    out = {}
    for rk, rv in doc["videos"].items():
        out[rk] = {int(f): persons for f, persons in rv["frames"].items()}
    del doc
    gc.collect()
    return out


def load_hits(match):
    path = os.path.join(BASE, "hit_inferred", match + ".json")
    return json.load(io.open(path, encoding="utf-8"))["hits"]


def build_record(frame, shuttle_boxes, persons):
    """
    One project-shaped perception record built from BFMD observations.

    court is INVALID and rackets is EMPTY, because BFMD supplies neither a homography nor
    a racket detection. Both are stated rather than filled with something plausible.
    """
    players = []
    for i, p in enumerate(persons or []):
        bb = p.get("bbox")
        if not (isinstance(bb, list) and len(bb) == 4):
            continue
        players.append({
            "bbox": [float(v) for v in bb],          # BFMD pose bbox is already pixels
            "local_track_id": i + 1,
            "provenance": "detected",
        })
    rec = {
        "frame_index": int(frame),
        "timestamp_seconds": float(frame) / FPS,
        "players": players,
        "rackets": [],                                # BFMD HAS NO RACKET LAYER
        "court": {"valid": False},                    # BFMD supplies corners, no homography
    }
    box = shuttle_boxes.get(frame)
    if box is not None:
        rec["shuttle"] = {"bbox": list(box)}
    return rec


def run():
    matches = sorted(os.path.basename(p)[:-5]
                     for p in glob.glob(os.path.join(BASE, "hit_inferred", "*.json")))
    chosen = matches[:SAMPLE_MATCHES]
    print(f"sample: {len(chosen)} matches, up to {RALLIES_PER_MATCH} rallies each")

    tallies = {
        "shots_attempted": 0,
        "shots_with_sufficient_context": 0,
        "A_status": collections.Counter(),
        "A_reasons": collections.Counter(),
        "B_status": collections.Counter(),
        "B_reasons": collections.Counter(),
        "B_measured_feature_counts": collections.Counter(),
        "B_features_measured": collections.Counter(),
        "B_unavailable": collections.Counter(),
        "rallies_used": 0,
        "frames_fed": 0,
        "shuttle_frames": 0,
        "pose_frames": 0,
    }
    per_shot = []

    for match in chosen:
        shuttle = load_shuttle(match)
        pose = load_pose(match)
        hits = load_hits(match)

        # rally key -> (game, rally) is not published, so index rallies by frame span
        spans = []
        for rk, frames in pose.items():
            parts = rk.split("_")
            if len(parts) == 4:
                spans.append((int(parts[2]), int(parts[3]), rk))
        spans.sort()
        used = spans[:RALLIES_PER_MATCH]

        for lo, hi, rk in used:
            tallies["rallies_used"] += 1
            frames = pose[rk]
            ex = ShotFeatureExtractor(dict(PROBE_POLICY))
            post_frames = int(round(PROBE_POLICY["post_window_seconds"] * FPS))

            # STREAM, exactly as the pipeline does. The extractor retains only the last
            # `max_retained_frames` (240) observations by construction, and a rally is
            # ~620 frames - so feeding a whole rally and extracting afterwards evicts the
            # window and reports every feature UNAVAILABLE for the harness's own reason.
            # Each shot is extracted the moment its post-window has been observed.
            due = collections.defaultdict(list)
            in_rally = [h for h in hits if lo <= h["frame"] <= hi]
            for h in in_rally:
                due[int(h["frame"]) + post_frames].append(h)

            for frame in sorted(frames):
                rec = build_record(frame, shuttle, frames[frame])
                if "shuttle" in rec:
                    tallies["shuttle_frames"] += 1
                if rec["players"]:
                    tallies["pose_frames"] += 1
                ex.observe(rec)
                tallies["frames_fed"] += 1

                for h in due.get(frame, ()):
                    tallies["shots_attempted"] += 1
                    peak = int(h["frame"])
                    eid = f"bfmd_{match[:8]}_{peak}"
                    have_ctx = peak in frames and peak in shuttle
                    if have_ctx:
                        tallies["shots_with_sufficient_context"] += 1

                    a = ex.extract({"event_id": eid, "status": "BFMD_HIT_ANNOTATION",
                                    "peak_frame": peak, "start_frame": peak,
                                    "end_frame": peak, "track_id": 1}, fps=FPS)
                    tallies["A_status"][a["feature_status"]] += 1
                    for r in a["reason_codes"]:
                        tallies["A_reasons"][r] += 1

                    b = ex.extract({"event_id": eid + "_probe",
                                    "status": "CONTACT_EVENT_CANDIDATE",
                                    "peak_frame": peak, "start_frame": peak,
                                    "end_frame": peak, "track_id": 1}, fps=FPS)
                    tallies["B_status"][b["feature_status"]] += 1
                    for r in b["reason_codes"]:
                        tallies["B_reasons"][r] += 1
                    for u in b["unavailable_features"]:
                        tallies["B_unavailable"][u] += 1
                    # The canonical flattening. shot_event_service owns the mapping
                    # from the extractor's nested blocks to the 19 dotted schema
                    # names; re-implementing it here would be a second answer.
                    vec = SDS.feature_vector({"features": SE._audit_features(b)})
                    tallies["B_measured_feature_counts"][len(vec)] += 1
                    for name in vec:
                        tallies["B_features_measured"][name] += 1
                    q = b.get("quality") or {}
                    per_shot.append({
                        "match_id": match, "hit_frame": peak,
                        "source_label": h["shot_type"],
                        "context_sufficient": have_ctx,
                        "A_status": a["feature_status"],
                        "A_reasons": list(a["reason_codes"]),
                        "B_status": b["feature_status"],
                        "B_measured": len(vec),
                        "B_shuttle_coverage": q.get("shuttle_observation_coverage"),
                        "B_temporal_coverage": q.get("temporal_observation_coverage"),
                    })
        del shuttle, pose
        gc.collect()

    print()
    print(f"rallies used            {tallies['rallies_used']}")
    print(f"frames fed              {tallies['frames_fed']:,}")
    print(f"  with a shuttle box    {tallies['shuttle_frames']:,}")
    print(f"  with a player box     {tallies['pose_frames']:,}")
    print(f"shots attempted         {tallies['shots_attempted']}")
    print(f"shots w/ context        {tallies['shots_with_sufficient_context']}")
    print()
    print("RUN A - BFMD's own event status")
    print(f"  status  {dict(tallies['A_status'])}")
    print(f"  reasons {dict(tallies['A_reasons'])}")
    print()
    print("RUN B - capability probe (project CANDIDATE status stamped on)")
    print(f"  status  {dict(tallies['B_status'])}")
    print(f"  reasons {dict(tallies['B_reasons'])}")
    print(f"  measured-feature-count distribution {dict(sorted(tallies['B_measured_feature_counts'].items()))}")
    print("  features MEASURED at least once:")
    for name, n in tallies["B_features_measured"].most_common():
        print(f"     {name:44} {n}")
    print("  unavailable families:")
    for name, n in tallies["B_unavailable"].most_common(12):
        print(f"     {name:44} {n}")

    payload = {k: (dict(v) if isinstance(v, collections.Counter) else v)
               for k, v in tallies.items()}
    payload["per_shot_sample"] = per_shot[:200]
    payload["per_shot_total"] = len(per_shot)
    payload["sample_matches"] = chosen
    payload["probe_policy"] = PROBE_POLICY
    json.dump(payload, io.open(os.path.join(OUT, "bfmd_feature_probe.json"), "w",
                               encoding="utf-8"), indent=1)
    print("\nwrote bfmd_feature_probe.json")


if __name__ == "__main__":
    run()
