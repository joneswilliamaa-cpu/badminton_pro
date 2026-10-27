"""
V6 standalone jersey-text benchmark (brief section 28) - BEFORE any OCR enters V6.

    python scripts/player_identity_v6_jersey_benchmark.py [--providers qwen3_vl_8b_ollama,easyocr_en]

Crops: labelled keyframes (upper body) of the development, validation and regression clips
(model-made labels; never the final test). Per person-scene unit (a person between two camera
cuts - what V6 reads per chain): the 3 best keyframes (BACK-facing first, then height, then
sharpness) + 2 random ones (seed 0), so hard conditions are measured too.

Truth: the printed names the labels record (player_identity_v6_common.PRINTED_NAMES). For a
person with a known printed name a read is CORRECT (name similarity >= 0.70), a MISREAD (some
other text), or a FALSE RECOGNITION when it names another labelled player of the clip (the
dangerous case). For a person without a recorded printed name a read is UNVERIFIABLE unless it
names another player (FALSE RECOGNITION).

Per provider and per condition - BACK, FRONT, unknown facing, small (h < 200 px), low resolution
(h < 150 px), motion blur (sharpness < 100), occluded (coverage > 0.05), post-cut (<= 30 frames
after a cut): read rate, correct rate, misread rate, false recognition rate, unavailable rate.
Number recognition: numbers read (badminton kit is mostly unnumbered). Confidence calibration:
EasyOCR confidence bins vs correctness; unit-level consensus (default parameters) vs truth.
Writes outputs/player_identity_benchmark/v6_jersey_benchmark.json (reads cached on disk).
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import random
import sys
import time
from collections import Counter, defaultdict

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_v6_evidence as EV         # noqa: E402


def _load(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


C = _load("player_identity_v6_common")
OUT = os.path.join(C.B5.OUT, "v6_jersey_benchmark.json")
MATCH = 0.70
K_BEST, K_RANDOM = 3, 2


def conditions(r):
    out = ["ALL", "BACK" if r["facing"] == "BACK" else "FRONT" if r["facing"] == "FRONT"
           else "FACING_UNKNOWN"]
    if r["h"] < 200:
        out.append("SMALL_H_LT_200")
    if r["h"] < 150:
        out.append("LOW_RES_H_LT_150")
    if r["sharpness"] < 100:
        out.append("MOTION_BLUR")
    if r["coverage"] > 0.05:
        out.append("OCCLUDED")
    if r["post_cut"]:
        out.append("POST_CUT")
    return out


def thinking_read(prov, jpeg):
    """The earlier THINKING-mode read of the same crop (chat endpoint, format json, 512-token
    cap), if its cache entry exists - for the no-reasoning vs reasoning comparison only."""
    if prov.name != "qwen3_vl_8b_ollama":
        return None
    import hashlib
    pid = hashlib.sha256((prov.PROMPT + "512" + "json").encode()).hexdigest()[:16]
    key = hashlib.sha256(jpeg + prov.name.encode() + pid.encode()).hexdigest()
    path = os.path.join(prov.cache_dir, prov.name, key[:2], key + ".json")
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return None


def judge(read, person, printed):
    name = read.get("name")
    if read.get("state") != EV.MEASURED or not name:
        return "NO_READ"
    own = printed.get(person)
    others = [v for p, v in printed.items() if p != person]
    if any((EV.name_similarity(name, o) or 0) >= MATCH for o in others):
        return "FALSE_RECOGNITION"
    if own is None:
        return "UNVERIFIABLE"
    return "CORRECT" if (EV.name_similarity(name, own) or 0) >= MATCH else "MISREAD"


def sample(rows):
    units = defaultdict(list)
    for r in rows:
        if r["person"] and r["level"] == "PERSON" and r["role"] == "PLAYER":
            units[(r["person"], r["scene"])].append(r)
    rng = random.Random(0)
    out = []
    for key in sorted(units):
        rs = units[key]
        best = sorted(rs, key=lambda r: (r["facing"] != "BACK", -r["h"], -r["sharpness"]))
        pick = best[:K_BEST]
        rest = [r for r in rs if r not in pick]
        pick += rng.sample(rest, min(K_RANDOM, len(rest)))
        for r in pick:
            out.append(dict(r, unit=key, best=r in best[:K_BEST]))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--providers", default="qwen3_vl_8b_ollama,easyocr_en")
    a = ap.parse_args()
    provs = {}
    for name in a.providers.split(","):
        p = EV.make_jersey(name, purpose="benchmark")
        provs[name] = p
        print(name, p.status, p.reason)
    cfg = PI.DEFAULTS["v6"]["jersey"]["consensus"] if "v6" in PI.DEFAULTS else {
        "cluster_similarity": 0.70, "min_reads": 2, "min_agreement": 0.67}
    res = {n: {"per_condition": defaultdict(Counter), "numbers": Counter(),
               "easyocr_calibration": defaultdict(Counter), "units": {},
               "vs_thinking": Counter()}
           for n in provs}
    clips_meta = {}
    for clip in C.LABELLED:
        m, rows, info = C.load_labelled(clip)
        picks = sample(rows)
        clips_meta[clip] = {"units": len({p["unit"] for p in picks}), "crops": len(picks),
                            "printed_names": info["printed"]}
        print(clip, clips_meta[clip], flush=True)
        for name, prov in provs.items():
            if not prov.available():
                continue
            unit_reads = defaultdict(list)
            for r in picks:
                rd = prov.read_jpeg(r["upper"])
                v = judge(rd, r["person"], info["printed"])
                old = thinking_read(prov, r["upper"])
                if old is not None:
                    vt = res[name]["vs_thinking"]
                    vo = ("EMPTY" if old.get("raw") == "EMPTY_RESPONSE" else
                          judge(old, r["person"], info["printed"]))
                    vt["n"] += 1
                    vt[f"thinking_{vo}"] += 1
                    vt[f"direct_{v}"] += 1
                    vt["same_name"] += bool(old.get("name") == rd.get("name"))
                    vt[f"thinking_{vo}->direct_{v}"] += 1
                for cnd in conditions(r):
                    res[name]["per_condition"][cnd][v] += 1
                    res[name]["per_condition"][cnd]["n"] += 1
                    res[name]["per_condition"][cnd]["state_" + rd.get("state", "?")] += 1
                if rd.get("number"):
                    res[name]["numbers"][rd["number"]] += 1
                if rd.get("confidence") is not None and v in ("CORRECT", "MISREAD",
                                                              "FALSE_RECOGNITION"):
                    b = f"{min(9, int(rd['confidence'] * 10)) / 10:.1f}"
                    res[name]["easyocr_calibration"][b][v] += 1
                if r["best"]:
                    unit_reads[r["unit"]].append(rd)
            for unit, reads in unit_reads.items():
                cons = EV.jersey_consensus(reads, cfg)
                person = unit[0]
                v = judge({"state": cons["state"], "name": cons.get("name")}, person,
                          info["printed"]) if cons["state"] == EV.MEASURED else cons["state"]
                res[name]["units"][f"{clip}|{person}|{unit[1]}"] = {
                    "verdict": v, "consensus": cons.get("name"), "support": cons.get("support"),
                    "state": cons["state"], "reads": [x.get("name") for x in reads]}
            print("  ", name, dict(res[name]["per_condition"]["ALL"]), flush=True)
    out = {"schema": "player_identity_v6_jersey_benchmark/1",
           "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "labels": "MODEL_MADE",
           "final_test_read": False, "match_similarity": MATCH, "consensus_cfg": cfg,
           "sampling": f"per person-scene unit: {K_BEST} best + {K_RANDOM} random keyframes",
           "clips": clips_meta, "providers": {}}
    for name, prov in provs.items():
        r = res[name]
        units = r["units"]
        uv = Counter(u["verdict"] for u in units.values())
        pc = {}
        for cnd, c in r["per_condition"].items():
            n = c["n"]
            pc[cnd] = {"n": n, **{k: round(c[k] / n, 4) for k in
                                  ("CORRECT", "MISREAD", "FALSE_RECOGNITION", "UNVERIFIABLE",
                                   "NO_READ")},
                       "read_rate": round(1 - c["NO_READ"] / n, 4) if n else None,
                       "states": {k[6:]: v for k, v in c.items() if k.startswith("state_")}}
        out["providers"][name] = {
            "model_info": prov.model_info(), "available": prov.available(),
            "latency_s_total": round(prov.latency_s, 2), "calls": prov.stats.get("calls", 0),
            "cache_hits": prov.stats.get("cache_hits", 0),
            "latency_s_per_call": (round(prov.latency_s / prov.stats["calls"], 2)
                                   if prov.stats.get("calls") else None),
            "per_condition": pc, "numbers_read": dict(r["numbers"]),
            "easyocr_confidence_calibration": {b: dict(v) for b, v in
                                               r["easyocr_calibration"].items()},
            "unit_consensus": dict(uv), "units": units,
            "vs_thinking_mode": dict(r["vs_thinking"])}
    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1, default=str)
    print("written", OUT)


if __name__ == "__main__":
    main()
