"""
Capture the corpus both association layers are measured on: ONE detector run, reused.

    python scripts/capture_association_corpus.py                 # 30 s per source
    python scripts/capture_association_corpus.py --seconds 10 --clips video3_usopen

Writes
    outputs/shuttle_association/capture/<clip>.jsonl
    outputs/shuttle_association/capture/manifest.json

WHY A NEW, LONGER CAPTURE RATHER THAN REUSING THE RACKET-ASSOCIATION ONE
    Two reasons, and neither is cosmetic.

    1. SIZE. The player-racket capture is 10 s per source (2,400 frames). Its labelled
       frozen test came to 14 episodes, and the resulting Wilson interval [0.70, 1.00] is
       the honest reason that layer was not promoted. A shuttle layer measured on the same
       window would inherit exactly that limitation before it started.

    2. THE RACKET ASSOCIATION ITSELF. The shuttle layer's eligibility rule is
       "player-racket association is ASSOCIATED", and the shipped configuration has
       `racket_association.enabled: false`, so the racket-association capture carries no
       `racket_association` key at all. The capture below turns the layer ON **at its
       LOCKED, validation-selected operating point** so the shuttle layer can be measured
       against the association it will actually consume.

       THIS IS A MEASUREMENT CONFIGURATION, NOT A PRODUCTION CHANGE. The shipped
       config/unified_pipeline.yaml is untouched and still ships `enabled: false`; this
       script deep-copies the config in memory and flips one flag. A test pins that.

    The capture windows START AT THE SAME OFFSETS as the racket-association capture, so
    the first 300 frames of each clip are the same frames and the existing labels remain
    addressable against this file.
"""
from __future__ import annotations

import argparse
import collections
import copy
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import yaml                                                          # noqa: E402

from scripts.audit_racket_interfaces import SOURCES                  # noqa: E402

OUT = os.path.join(HERE, "outputs", "shuttle_association", "capture")

# The one flag this script changes, and the values it uses. Read from the shipped config
# rather than restated here, so the capture cannot drift from the locked operating point.
CAPTURE_OVERRIDE = {
    "what": "racket_association.enabled false -> true",
    "why": "the shuttle layer's eligibility rule consumes PLAYER_RACKET_ASSOCIATION == "
           "ASSOCIATED, which the shipped configuration does not emit",
    "thresholds": "unchanged - the locked validation-selected operating point already in "
                  "config/unified_pipeline.yaml",
    "production_impact": "none. The shipped file still reads enabled: false.",
}


def load_cfg():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    with open(os.path.join(HERE, cfg["base_config"]), encoding="utf-8") as f:
        base = yaml.safe_load(f)
    base["detector"]["min_confidence"] = cfg["detector_overrides"][
        "person_min_confidence"]
    cfg["output"]["annotated_video"] = False
    cfg["benchmark"] = {"enabled": False, "cuda_sync": False, "warmup_frames": 0}
    return cfg, base


def clip_stats(recs) -> dict:
    """What this clip actually contributes, counted rather than assumed."""
    s = collections.Counter()
    assoc_status = collections.Counter()
    prov = collections.Counter()
    shuttle_conf = []
    for r in recs:
        s["frames"] += 1
        s["court_valid"] += int(r["court"]["valid"])
        s["shot_boundaries"] += int(r["shot"]["is_boundary"])
        rk = r.get("rackets") or []
        pl = r.get("players") or []
        s["rackets"] += len(rk)
        s["players"] += len(pl)
        s["frames_multi_racket"] += int(len(rk) > 1)
        s["frames_multi_player"] += int(len(pl) > 1)
        sh = r.get("shuttle")
        if sh is None:
            s["frames_without_shuttle"] += 1
        else:
            s["frames_with_shuttle"] += 1
            shuttle_conf.append(float(sh["confidence"]))
        n_assoc = 0
        for p in pl:
            prov[p["provenance"]] += 1
            ra = p.get("racket_association")
            if isinstance(ra, dict):
                assoc_status[ra["status"]] += 1
                n_assoc += int(ra["status"] == "ASSOCIATED")
            elif "racket_association" in p:
                assoc_status["null"] += 1
        if n_assoc:
            s["frames_with_an_associated_pair"] += 1
            if sh is not None:
                s["frames_with_shuttle_and_associated_pair"] += 1
                s["candidate_pairs_with_shuttle"] += n_assoc
    conf = sorted(shuttle_conf)
    return {
        **{k: int(v) for k, v in s.items()},
        "player_provenance": {k: int(v) for k, v in sorted(prov.items())},
        "racket_association_status": {k: int(v) for k, v in sorted(assoc_status.items())},
        "shuttle_confidence": ({} if not conf else {
            "n": len(conf), "min": round(conf[0], 4),
            "p25": round(conf[len(conf) // 4], 4),
            "median": round(conf[len(conf) // 2], 4),
            "p75": round(conf[(3 * len(conf)) // 4], 4),
            "max": round(conf[-1], 4)}),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seconds", type=float, default=30.0)
    ap.add_argument("--clips", default=None)
    ap.add_argument("--out-dir", default=OUT)
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)

    from src.unified_pipeline import UnifiedPerceptionPipeline
    cfg, base = load_cfg()
    if not cfg["racket_association"].get("enabled", False):
        cfg = copy.deepcopy(cfg)
        cfg["racket_association"]["enabled"] = True
    want = None if not a.clips else set(a.clips.split(","))
    per_clip, missing = {}, []

    for name, path, start, desc in SOURCES:
        if want and name not in want:
            continue
        if not os.path.exists(path):
            missing.append({"clip": name, "path": path})
            print(f"  {name:18s} SOURCE MISSING", flush=True)
            continue
        c = copy.deepcopy(cfg)
        c["video"] = {"start_sec": float(start), "seconds": float(a.seconds)}
        pipe = UnifiedPerceptionPipeline(c, base)
        recs = []
        meta = pipe.run(path, on_record=recs.append)
        with open(os.path.join(a.out_dir, f"{name}.jsonl"), "w", encoding="utf-8") as f:
            for r in recs:
                f.write(json.dumps(r, default=str) + "\n")
        st = clip_stats(recs)
        st.update({"description": desc, "source": path, "start_sec": float(start),
                   "seconds": float(a.seconds),
                   "width": int(meta["width"]), "height": int(meta["height"]),
                   "fps": meta.get("fps"),
                   "association_stats": meta.get("racket_association")})
        per_clip[name] = st
        print(f"  {name:18s} {st['frames']:5d} frames  shuttle {st['frames_with_shuttle']:5d}"
              f"  assoc-pairs {st['racket_association_status'].get('ASSOCIATED', 0):5d}"
              f"  shuttle+pair {st.get('frames_with_shuttle_and_associated_pair', 0):5d}",
              flush=True)
        del pipe

    tot = collections.Counter()
    for v in per_clip.values():
        for k in ("frames", "frames_with_shuttle", "frames_without_shuttle",
                  "frames_with_an_associated_pair",
                  "frames_with_shuttle_and_associated_pair",
                  "candidate_pairs_with_shuttle", "rackets", "players"):
            tot[k] += v.get(k, 0)
    doc = {"capture_override": CAPTURE_OVERRIDE,
           "seconds_per_source": a.seconds,
           "sources_missing": missing,
           "per_clip": per_clip,
           "totals": {k: int(v) for k, v in sorted(tot.items())}}
    with open(os.path.join(a.out_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1)
    print(f"\n  totals: {json.dumps(doc['totals'])}")
    print(f"  wrote {os.path.join(a.out_dir, 'manifest.json')}")


if __name__ == "__main__":
    main()
