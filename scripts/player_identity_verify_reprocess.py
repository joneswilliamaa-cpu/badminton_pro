"""
Verify the reprocessed validation clip (brief section 25) before any benchmark uses it.

    python scripts/player_identity_verify_reprocess.py

The first run of heldout_compilation_560 stopped at 713.8 s (4,613 of 5,400 frames) on a
shot_features SchemaError: court geometry emitted while the EMITTING frame's court was invalid
(src/components/shot_features.py now withholds it; the schema contract is unchanged). The clip
was reprocessed in full as heldout_compilation_560_full. This checks:

  duration / frame coverage   5,400 frames, contiguous indices, timestamps 560.0 -> 740.0 s
  perception records          every record passes the frozen schema validator
  shot features               no court value on an invalid-court emitting frame
  the labelled prefix         the frames the first run produced are identical in the reprocess
                              (tracker ids, boxes, court positions), so the frozen labels -
                              written against the first run's track ids - still apply to them
  identity records            the identity layer resolves the whole clip (legacy and V4)

Writes outputs/player_identity_benchmark/perception/heldout_compilation_560_full.verification.json
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402

PERC = os.path.join(ROOT, "outputs", "player_identity_benchmark", "perception")
OLD, NEW = "heldout_compilation_560", "heldout_compilation_560_full"


def player_key(rec):
    return sorted((p.get("local_track_id", p.get("track_id")),
                   tuple(round(float(v), 2) for v in (p.get("bbox") or [])),
                   tuple(round(float(v), 3) for v in ((p.get("court_position") or {}).get(
                       "x"), (p.get("court_position") or {}).get("y")) if v is not None))
                  for p in rec.get("players") or [])


def main():
    from src.schemas import perception_schema as S
    meta = json.load(open(os.path.join(PERC, f"{NEW}.meta.json"), encoding="utf-8"))
    old_meta = json.load(open(os.path.join(PERC, f"{OLD}.meta.json"), encoding="utf-8"))
    frames, ts, schema_errors, withheld_ok, court_leaks = [], [], [], 0, []
    new_prefix = {}
    old_last = old_meta["last_frame_index"]
    for rec in IO.iter_jsonl(os.path.join(PERC, f"{NEW}.jsonl")):
        f = rec["frame_index"]
        frames.append(f)
        ts.append(rec.get("timestamp_seconds"))
        try:
            S.validate(rec)
        except Exception as exc:                                          # noqa: BLE001
            schema_errors.append({"frame": f, "error": str(exc)[:200]})
        sf = (rec.get("experimental_analytics") or {}).get("shot_features")
        geo = (sf or {}).get("court_geometry") or {}
        if geo and not (rec.get("court") or {}).get("valid"):
            # the frame that crashed the first run (21413) is one of these
            if any(isinstance(v, dict) and v.get("value") is not None for v in geo.values()):
                court_leaks.append(f)
            else:
                withheld_ok += 1
        if f <= old_last:
            new_prefix[f] = player_key(rec)
    same = differ = 0
    first_diff = None
    for rec in IO.iter_jsonl(os.path.join(PERC, f"{OLD}.jsonl")):
        f = rec["frame_index"]
        if new_prefix.get(f) == player_key(rec):
            same += 1
        else:
            differ += 1
            first_diff = first_diff if first_diff is not None else f
    contiguous = frames == list(range(frames[0], frames[0] + len(frames))) if frames else False
    fps = IO.cap_fps(meta["video"])
    out = {
        "clip": NEW, "planned_seconds": 180.0, "start_sec": meta["start_sec"],
        "frames": len(frames), "expected_frames": int(round(180.0 * fps)),
        "first_frame": frames[0] if frames else None, "last_frame": frames[-1] if frames else None,
        "first_timestamp": ts[0] if ts else None, "last_timestamp": ts[-1] if ts else None,
        "duration_seconds": round((ts[-1] - ts[0]) + 1.0 / fps, 3) if ts else None,
        "contiguous_frame_indices": contiguous,
        "schema_errors": schema_errors[:20], "schema_error_count": len(schema_errors),
        "schema_validator": "src/schemas/perception_schema.py::validate (the frozen contract)",
        "invalid_court_shot_features": {"withheld": withheld_ok, "leaks": court_leaks[:20]},
        "first_run_prefix": {"frames": same + differ, "identical": same, "different": differ,
                             "first_different_frame": first_diff,
                             "old_last_frame": old_last},
    }
    # identity records over the whole clip
    m = PI.PlayerIdentityManager({"appearance": False, "mode": PI.MODE_V3}, video_id=NEW,
                                 fps=fps)
    for rec in IO.iter_jsonl(os.path.join(PERC, f"{NEW}.jsonl")):
        m.update(rec)
    ids = {}
    for mode in (PI.MODE_LEGACY, PI.MODE_CANDIDATE):
        d = m.fork({"mode": mode, "appearance": False}).finalize()
        ids[mode] = {"frames": d["stats"]["frames"], "tracklets": d["stats"]["tracklets"],
                     "participants": d["stats"]["participants"],
                     "identity_version": d["identity_version"]}
    out["identity_records"] = ids
    out["verdict"] = ("VERIFIED" if out["frames"] == out["expected_frames"] and contiguous
                      and not schema_errors and not court_leaks and differ == 0
                      and all(v["frames"] == out["frames"] for v in ids.values())
                      else "NOT_VERIFIED")
    p = os.path.join(PERC, f"{NEW}.verification.json")
    json.dump(out, open(p, "w"), indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
