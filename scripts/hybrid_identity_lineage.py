"""
Lineage manifest and final-split audit for the hybrid identity evaluation clips.

    python scripts/hybrid_identity_lineage.py

Writes outputs/hybrid_identity/lineage/LINEAGE_MANIFEST.json and FINAL_SPLIT_AUDIT.json.
Every field is read from files (clip registry, perception metadata, analysis records, frame
records, ground-truth files, rights registries) or hashed; nothing is recalled.

Independence rule (fixed here, before any new footage exists): a FINAL test clip is independent
only if its source video (sha256) is used by no development, validation, regression or trial
clip. Players, venue and match cannot be compared (no match or player registry exists), so a
clip that passes this rule is "source-independent", not proven player-independent.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
OUT = os.path.join(ROOT, "outputs", "hybrid_identity", "lineage")

# how each clip has been USED so far (the registry role, plus its use by the hybrid layer)
USE = {"upload_85833c4c32": ("DEVELOPMENT", "policy v1-v4 designed and tuned on it; trial items"),
       "heldout_compilation_560": ("CONSUMED_VALIDATION", "validation of earlier identity "
                                   "versions; policy-v4 evaluation; trial items"),
       "heldout_ashith_1000": ("CONSUMED_TEST", "test of earlier versions, then the policy-v4 "
                               "validation clip; trial items"),
       "v4_dev_compilation_120": ("DEVELOPMENT", "V4 development"),
       "v4_val_ashith_140": ("VALIDATION", "V4 validation"),
       "v4_test_compilation_900": ("FINAL_TEST", "declared final test; never read by the hybrid "
                                   "work"),
       "video5_s0": ("REGRESSION", "singles regression; trial item"),
       "upload_acde4ff912": ("REGRESSION", "doubles regression; known failure; trial item"),
       "upload_0e46ae10d1": ("REGRESSION", "singles regression; trial item")}
RIGHTS_FILES = ["config/stroke_video_rights_registry.json",
                "config/footage_rights_declaration.json",
                "config/first_party_recording_consent.json"]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_SHA = {}


def sha(path):
    if path not in _SHA:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 22), b""):
                h.update(chunk)
        _SHA[path] = h.hexdigest()
    return _SHA[path]


def frame_range(jsonl):
    lo = hi = None
    fps = None
    with open(jsonl, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict):
                continue
            f = r.get("frame_index", r.get("frame"))
            if f is None:
                continue
            lo = f if lo is None else min(lo, f)
            hi = f if hi is None else max(hi, f)
            fps = fps or r.get("fps")
    return lo, hi, fps


def rights_index():
    out = {}
    for f in RIGHTS_FILES:
        p = os.path.join(ROOT, f)
        if not os.path.exists(p):
            continue
        txt = open(p, encoding="utf-8").read()
        doc = json.loads(txt)
        rows = doc.get("videos") or doc.get("declarations") or doc.get("records") or []
        for r in rows if isinstance(rows, list) else []:
            shas = [r.get(k) for k in ("sha256", "video_sha256", "source_sha256")]
            if isinstance(r.get("file"), dict):
                shas.append(r["file"].get("sha256"))
            for s in {x for x in shas if x}:
                out.setdefault(s, []).append({"file": f, "status": r.get("rights_state") or
                                              r.get("rights_status") or r.get("status"),
                                              "id": r.get("video_id") or r.get("id")})
    return out


def main() -> int:
    hbm = _load("hybrid_identity_benchmark")
    B5, PB = hbm.B5, hbm.PB
    rights = rights_index()
    rows = []
    for name, meta in B5.CLIPS.items():
        video = PB.B51.video_of(name)
        row = {"clip_id": name, "kind": meta["kind"], "format": meta["format"],
               "registry_role": meta["role"], "split": USE.get(name, ("UNKNOWN", ""))[0],
               "use_so_far": USE.get(name, ("", ""))[1], "source_video": video,
               "source_video_exists": os.path.exists(video)}
        row["source_video_sha256"] = sha(video) if row["source_video_exists"] else None
        if meta["kind"] == "perception":
            pm = json.load(open(os.path.join(B5.PERC, f"{meta.get('perception', name)}"
                                             ".meta.json"), encoding="utf-8"))
            row.update(start_sec=pm["start_sec"], seconds=pm["seconds"], frames=pm["frames"],
                       frame_records=pm["jsonl"])
        else:
            if meta["kind"] == "analysis":
                a = json.load(open(os.path.join(ROOT, "outputs", "analysis", f"{name}.json"),
                                   encoding="utf-8"))
                jsonl = a["jsonl"]
            else:
                # a segment clip: its episodes file carries the parent range
                ep_path = PB.B51.IO.segment_paths(name)[1]
                ep = json.load(open(ep_path, encoding="utf-8"))
                row.update(start_sec=ep["start_sec"], seconds=ep["seconds"],
                           frames=ep["frames_processed"], frame_records=ep_path)
                jsonl = None
            if jsonl:
                row["frame_records"] = jsonl
            if jsonl and os.path.exists(jsonl):
                lo, hi, fps = frame_range(jsonl)
                fps = fps or 30.0
                row.update(start_sec=round(lo / fps, 2), seconds=round((hi - lo + 1) / fps, 2),
                           frames=hi - lo + 1, frame_index_range=[lo, hi])
        gtf = meta.get("gt")
        if gtf:
            g = json.load(open(os.path.join(B5.GT_DIR, gtf), encoding="utf-8"))
            ann = str(g.get("annotator", ""))
            row["annotation"] = {"file": f"outputs/player_identity_benchmark/ground_truth/{gtf}",
                                 "status": "MODEL_MADE_NOT_HUMAN" if "claude" in ann.lower()
                                 or "model" in ann.lower() else "UNVERIFIED_SOURCE",
                                 "annotator": ann[:160]}
        else:
            row["annotation"] = {"file": None, "status": "NONE"}
        row["human_identity_ground_truth"] = "NONE (identity_gt: 0 frozen sessions)"
        row["rights"] = rights.get(row["source_video_sha256"]) or "NO_RIGHTS_RECORD"
        row["match_id"] = "UNKNOWN (no match registry; a compilation can hold several matches)"
        row["title_from_file_name"] = os.path.basename(video)
        row["intended_use"] = {"DEVELOPMENT": "development only",
                               "CONSUMED_VALIDATION": "development (consumed)",
                               "CONSUMED_TEST": "development (consumed)",
                               "VALIDATION": "validation", "REGRESSION": "regression",
                               "FINAL_TEST": "final test (if independent)"}.get(row["split"])
        rows.append(row)
    groups = {}
    for r in rows:
        groups.setdefault(r["source_video_sha256"], []).append(r["clip_id"])
    for r in rows:
        r["source_group"] = (r["source_video_sha256"] or "missing")[:12]
        r["same_source_clips"] = [c for c in groups[r["source_video_sha256"]]
                                  if c != r["clip_id"]]
        r["overlaps_s"] = {}
        for o in rows:
            if o is r or o["source_video_sha256"] != r["source_video_sha256"] or \
                    r.get("start_sec") is None or o.get("start_sec") is None:
                continue
            a0, a1 = r["start_sec"], r["start_sec"] + r["seconds"]
            b0, b1 = o["start_sec"], o["start_sec"] + o["seconds"]
            r["overlaps_s"][o["clip_id"]] = round(max(0.0, min(a1, b1) - max(a0, b0)), 2)
    finals = [r for r in rows if r["split"] == "FINAL_TEST"]
    audit = []
    for f in finals:
        shared = [c for c in f["same_source_clips"]
                  if next(x for x in rows if x["clip_id"] == c)["split"] != "FINAL_TEST"]
        audit.append({"clip_id": f["clip_id"], "source_group": f["source_group"],
                      "shares_source_with": shared,
                      "independent": not shared,
                      "verdict": "SOURCE_INDEPENDENT" if not shared else
                      "NOT_INDEPENDENT (same source video as development/validation clips)"})
    os.makedirs(OUT, exist_ok=True)
    man = {"schema": "hybrid_identity_lineage/1", "built_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "rule": __doc__.split("Independence rule")[1].strip(), "clips": rows,
           "source_groups": {k[:12] if k else "missing": v for k, v in groups.items()}}
    with open(os.path.join(OUT, "LINEAGE_MANIFEST.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(man, fh, indent=1, default=str)
    res = {"built_at": man["built_at"], "final_test_clips": audit,
           "independent_final_test_exists": any(a["independent"] for a in audit),
           "human_ground_truth_on_any_clip": False,
           "conclusion": "no independent, human-labelled final test exists; new footage from a "
                         "source not used anywhere else is required (Phase 5/6)"
           if not any(a["independent"] for a in audit) else "see final_test_clips"}
    with open(os.path.join(OUT, "FINAL_SPLIT_AUDIT.json"), "w", encoding="utf-8",
              newline="\n") as fh:
        json.dump(res, fh, indent=1)
    for r in rows:
        print(f"{r['clip_id']:26s} {r['split']:20s} {r['source_group']} "
              f"{r.get('start_sec')}+{r.get('seconds')}s ann={r['annotation']['status']} "
              f"rights={'NO_RIGHTS_RECORD' if isinstance(r['rights'], str) else r['rights'][0]['status']}")
    print(json.dumps(res, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
