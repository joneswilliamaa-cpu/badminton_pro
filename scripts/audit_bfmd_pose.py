"""Aggregate pose audit across all 12 BFMD pose files, plus shot<->pose alignment.

One file at a time; each is ~130 MB of JSON and is released before the next is read.
"""
import collections
import gc
import glob
import io
import json
import os

BASE = r"E:\badmitnton\dataset\BFMD_data\annotations"
OUT = (r"C:\Users\Welcome\AppData\Local\Temp\claude"
       r"\e--badmitnton\dbf5e4d1-c44e-4bf2-976d-8d89ffe8070d\scratchpad")

agg = {
    "files": 0, "rallies": 0, "frames": 0, "persons": 0,
    "kp_len": collections.Counter(), "entry_len": collections.Counter(),
    "persons_per_frame": collections.Counter(),
    "fps": collections.Counter(), "wh": collections.Counter(),
    "rally_key_shape": collections.Counter(),
    "person_keys": collections.Counter(),
    "x_out_of_unit": 0, "y_out_of_unit": 0,
    "score_min": 1e9, "score_max": -1e9, "score_sum": 0.0, "score_n": 0,
    "zero_xy": 0, "null_kp": 0,
    "per_joint_sum": [0.0] * 17, "per_joint_n": [0] * 17,
    "per_joint_min": [1e9] * 17,
    "bbox_bad": 0,
}
match_frames = {}          # match -> set of frames that have pose
match_rallies = {}         # match -> [(idx, start, end)]

for f in sorted(glob.glob(os.path.join(BASE, "pose", "*.json"))):
    name = os.path.basename(f)[:-5]
    doc = json.load(io.open(f, encoding="utf-8"))
    agg["files"] += 1
    frames_here = set()
    rallies_here = []
    for rk, rv in doc["videos"].items():
        agg["rallies"] += 1
        parts = rk.split("_")
        agg["rally_key_shape"][f"{parts[0]}_<idx>_<start>_<end>" if len(parts) == 4
                               else f"UNEXPECTED({len(parts)} parts)"] += 1
        if len(parts) == 4:
            rallies_here.append((int(parts[1]), int(parts[2]), int(parts[3])))
        agg["fps"][rv.get("fps")] += 1
        agg["wh"][(rv.get("width"), rv.get("height"))] += 1
        for fk, persons in rv["frames"].items():
            agg["frames"] += 1
            frames_here.add(int(fk))
            agg["persons_per_frame"][len(persons)] += 1
            for p in persons:
                agg["persons"] += 1
                agg["person_keys"][tuple(sorted(p.keys()))] += 1
                bb = p.get("bbox")
                if not (isinstance(bb, list) and len(bb) == 4):
                    agg["bbox_bad"] += 1
                kp = p.get("keypoints")
                if kp is None:
                    agg["null_kp"] += 1
                    continue
                agg["kp_len"][len(kp)] += 1
                for j, e in enumerate(kp):
                    if e is None:
                        agg["null_kp"] += 1
                        continue
                    agg["entry_len"][len(e)] += 1
                    x, y, s = e[0], e[1], e[2]
                    if not (0.0 <= x <= 1.0):
                        agg["x_out_of_unit"] += 1
                    if not (0.0 <= y <= 1.0):
                        agg["y_out_of_unit"] += 1
                    if x == 0 and y == 0:
                        agg["zero_xy"] += 1
                    agg["score_min"] = min(agg["score_min"], s)
                    agg["score_max"] = max(agg["score_max"], s)
                    agg["score_sum"] += s
                    agg["score_n"] += 1
                    if j < 17:
                        agg["per_joint_sum"][j] += s
                        agg["per_joint_n"][j] += 1
                        agg["per_joint_min"][j] = min(agg["per_joint_min"][j], s)
    match_frames[name] = frames_here
    match_rallies[name] = rallies_here
    print(f"  {name[:52]:54} rallies={len(rallies_here):4} "
          f"frames={len(frames_here):6}")
    del doc
    gc.collect()

print()
print("=== aggregate ===")
for k in ("files", "rallies", "frames", "persons", "null_kp", "bbox_bad",
          "x_out_of_unit", "y_out_of_unit", "zero_xy"):
    print(f"  {k:18} {agg[k]:,}")
print(f"  kp_len             {dict(agg['kp_len'])}")
print(f"  entry_len          {dict(agg['entry_len'])}")
print(f"  persons_per_frame  {dict(sorted(agg['persons_per_frame'].items()))}")
print(f"  fps                {dict(agg['fps'])}")
print(f"  width x height     {dict(agg['wh'])}")
print(f"  rally key shape    {dict(agg['rally_key_shape'])}")
print(f"  person record keys {dict(agg['person_keys'])}")
print(f"  score              min={agg['score_min']:.4f} max={agg['score_max']:.4f} "
      f"mean={agg['score_sum'] / max(1, agg['score_n']):.4f}  n={agg['score_n']:,}")

COCO = ("nose", "left_eye", "right_eye", "left_ear", "right_ear",
        "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
        "left_wrist", "right_wrist", "left_hip", "right_hip",
        "left_knee", "right_knee", "left_ankle", "right_ankle")
print()
print("  per-joint mean confidence, ASSUMING the README's COCO order:")
order = sorted(range(17), key=lambda j: agg["per_joint_sum"][j] / max(1, agg["per_joint_n"][j]))
for j in order[:8]:
    mean = agg["per_joint_sum"][j] / max(1, agg["per_joint_n"][j])
    print(f"     [{j:2}] {COCO[j]:16} mean={mean:.4f} min={agg['per_joint_min'][j]:.4f}")

# ------------------------------------------------- shot <-> pose alignment
print()
print("=== SECTION 12: shot <-> pose alignment ===")
rows = []
status = collections.Counter()
offsets = collections.Counter()
for hf in sorted(glob.glob(os.path.join(BASE, "hit_inferred", "*.json"))):
    name = os.path.basename(hf)[:-5]
    d = json.load(io.open(hf, encoding="utf-8"))
    have = match_frames.get(name)
    if have is None:
        for h in d["hits"]:
            status["NO_POSE_FILE"] += 1
        continue
    for i, h in enumerate(d["hits"]):
        fr = h["frame"]
        if fr in have:
            st, off = "EXACT", 0
        else:
            off = None
            for w in range(1, 6):
                if fr - w in have:
                    off = -w
                    break
                if fr + w in have:
                    off = w
                    break
            st = "WITHIN_WINDOW" if off is not None else "UNALIGNED"
        status[st] += 1
        offsets[off] += 1
        rows.append({"match_id": name, "game": h["game"], "rally": h["rally"],
                     "shot_index": i, "shot_label": h["shot_type"],
                     "hit_frame": fr, "pose_frame_available": fr in have,
                     "alignment_offset": off, "alignment_status": st})

tot = sum(status.values())
print(f"  shots checked: {tot:,}")
for k, v in status.most_common():
    print(f"    {k:16} {v:6}  {100 * v / tot:6.2f}%")
print(f"  offsets: {dict(sorted((k, v) for k, v in offsets.items() if k is not None))}")

def _k(v):
    if isinstance(v, collections.Counter):
        return {str(a): b for a, b in v.items()}
    return v

json.dump({"aggregate": {k: _k(v) for k, v in agg.items()},
           "alignment_status": dict(status),
           "alignment_offsets": {str(k): v for k, v in offsets.items()},
           "rows_sample": rows[:400],
           "rows_total": len(rows),
           "pose_frames_per_match": {k: len(v) for k, v in match_frames.items()},
           "pose_rallies_per_match": {k: len(v) for k, v in match_rallies.items()}},
          io.open(os.path.join(OUT, "bfmd_pose_audit.json"), "w", encoding="utf-8"),
          indent=1)
print("\nwrote bfmd_pose_audit.json")
