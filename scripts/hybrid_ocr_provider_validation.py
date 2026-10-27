"""
Validate a jersey-text (OCR / VLM) provider against independently human-labelled text.

    python scripts/hybrid_ocr_provider_validation.py run --provider <name> --dataset <dir>
                                                         --sources <sources.json>

Runs ONLY when (a) the provider's registry entry is APPROVED by the owner (with approved_by /
approved_at) and (b) the dataset is HUMAN_GROUND_TRUTH with adjudicated text ground truth
(src/identity_gt/eval_dataset.py). Otherwise it writes a refusal record and exits 2: no
provider is evaluated on model-made labels for release purposes.

Per read it records the provider name, model version / digest, licence and approved use, the
crop reference (frame, track, bbox, sha256 - the crop is re-rendered and must match the sha256
the annotators saw), the human text and the outcome (EXACT / NORMALIZED / MISREAD / ABSTAINED /
FALSE_READ / CORRECT_ABSTENTION / CROP_CHANGED / PROVIDER_ERROR). Aggregates: accuracy by
distance (box height), resolution (crop height), blur (sharpness), angle (annotated), text
size (crop height is the only proxy - text height is not annotated), latency, process memory,
cost per read in seconds, failure modes. Zero observed errors are reported with their 95 %
upper bound (rule of three), never as "error-free".
Writes outputs/hybrid_identity/ocr_validation/<provider>.json.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import sys
import time
from collections import Counter, defaultdict
from typing import Any, Dict, List, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.identity.hybrid import human_eval as HE                        # noqa: E402

OUT_DIR = os.path.join(ROOT, "outputs", "hybrid_identity", "ocr_validation")


def _script(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, "scripts",
                                                                     f"{name}.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def preconditions(provider: str, dataset_dir: str) -> List[str]:
    why = []
    gate = _script("hybrid_provider_eval_gate").evaluate()
    row = next((p for p in gate["providers"] if p["provider"] == provider), None)
    if row is None:
        why.append(f"{provider!r} is not in a provider registry")
    elif row["approval_status"] != "APPROVED":
        why.append(f"{provider!r} is {row['approval_status']}: evaluation needs the owner's "
                   f"approval first")
    if not dataset_dir or not os.path.exists(os.path.join(dataset_dir, "dataset.json")):
        why.append("no frozen evaluation dataset")
    else:
        from src.identity_gt import eval_dataset as DS
        man = DS.load(dataset_dir)
        if man["status"] != "HUMAN_GROUND_TRUTH":
            why.append(f"the dataset is {man['status']}, not human ground truth")
        if not man["text_ground_truth"]:
            why.append("the dataset has no adjudicated human text ground truth")
    return why


def upper_bound_if_zero(k: int, n: int):
    return round(min(1.0, 3.0 / n), 4) if n and k == 0 else None


def score(provider, items: Sequence[Dict[str, Any]], info: Dict[str, Any]) -> Dict[str, Any]:
    """`items`: {"crop_jpeg": bytes, "crop": {frame, track_id, bbox, sha256, h, sharpness},
    "truth": human text observation}. Never raises on a provider failure."""
    try:
        import psutil
        rss0 = psutil.Process().memory_info().rss
    except Exception:                                                     # noqa: BLE001
        psutil, rss0 = None, None
    rows, lat, fails = [], [], Counter()
    for it in items:
        crop = it["crop"]
        row = {"crop": {k: crop.get(k) for k in ("frame", "track_id", "bbox", "sha256")}}
        if hashlib.sha256(it["crop_jpeg"]).hexdigest() != it["truth"]["crop_sha256"]:
            row["outcome"] = {"jersey_number": "CROP_CHANGED", "player_name": "CROP_CHANGED"}
            fails["CROP_CHANGED"] += 1
            rows.append(row)
            continue
        t0 = time.perf_counter()
        try:
            r = provider.read_jpeg(it["crop_jpeg"])
        except Exception as exc:                                          # noqa: BLE001
            r = {"state": "UNAVAILABLE", "raw": f"inference failed: {type(exc).__name__}"}
        lat.append(time.perf_counter() - t0)
        failed = r.get("state") == "UNAVAILABLE" or \
            str(r.get("raw") or "").startswith("inference failed")
        if failed:
            fails["PROVIDER_ERROR"] += 1
        row["outcome"], row["read"], row["truth"] = {}, {}, {}
        for cue, field, gcue in (("jersey_number", "number", "jersey_number"),
                                 ("player_name", "name", "printed_name")):
            t = it["truth"][gcue]
            val = None if failed or r.get("state") != "MEASURED" else r.get(field)
            row["read"][cue] = val
            row["truth"][cue] = {"state": t["state"], "text": t.get("text")}
            if failed:
                o = "PROVIDER_ERROR"
            elif t["state"] == "READABLE":
                o = ("ABSTAINED" if val is None else "EXACT" if val == t["text"] else
                     "NORMALIZED" if HE._norm(cue, val) == HE._norm(cue, t["text"]) else
                     "MISREAD")
            else:
                o = "FALSE_READ" if val is not None else "CORRECT_ABSTENTION"
            row["outcome"][cue] = o
        row["strata"] = {
            "distance_box_height": HE.bin_of(crop.get("box_h"), [100, 150, 200, 300], "px"),
            "resolution_crop_height": HE.bin_of(crop.get("h"), [48, 96, 160], "px"),
            "blur_sharpness": HE.bin_of(crop.get("sharpness"), [60, 150, 400]),
            "angle": (it["truth"].get("conditions") or {}).get("angle") or "unknown",
            "text_size_proxy_crop_height": HE.bin_of(crop.get("h"), [48, 96, 160], "px")}
        rows.append(row)
    agg = {}
    for cue in ("jersey_number", "player_name"):
        c = Counter(r["outcome"][cue] for r in rows)
        read = c["EXACT"] + c["NORMALIZED"] + c["MISREAD"]
        by = defaultdict(Counter)
        for r in rows:
            for k, v in (r.get("strata") or {}).items():
                by[f"{k}={v}"][r["outcome"][cue]] += 1
        agg[cue] = {"outcomes": dict(c),
                    "accuracy_when_read": HE.rate(c["EXACT"] + c["NORMALIZED"], read),
                    "misread_rate_when_read": HE.rate(c["MISREAD"], read),
                    "misread_upper95_if_none_seen": upper_bound_if_zero(c["MISREAD"], read),
                    "false_read_rate": HE.rate(c["FALSE_READ"],
                                               c["FALSE_READ"] + c["CORRECT_ABSTENTION"]),
                    "abstention_on_readable": HE.rate(c["ABSTAINED"], read + c["ABSTAINED"]),
                    "by_condition": {k: dict(v) for k, v in sorted(by.items())}}
    rss1 = psutil.Process().memory_info().rss if psutil else None
    return {"provider": info, "reads": len(rows), "results": agg, "rows": rows,
            "latency_s": {"median": sorted(lat)[len(lat) // 2] if lat else None,
                          "total": round(sum(lat), 3)},
            "cost": {"seconds_per_read": round(sum(lat) / len(lat), 3) if lat else None},
            "memory_mb_delta": round((rss1 - rss0) / 2 ** 20, 1) if rss0 and rss1 else None,
            "failure_modes": dict(fails),
            "note": "a sample without wrong reads is not error-free: see the upper bounds"}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--provider", required=True)
    r.add_argument("--dataset")
    r.add_argument("--sources")
    args = ap.parse_args(argv)
    os.makedirs(OUT_DIR, exist_ok=True)
    out = os.path.join(OUT_DIR, f"{args.provider}.json")
    why = preconditions(args.provider, args.dataset)
    if why:
        rec = {"provider": args.provider, "status": "NOT_EVALUATED", "refused_because": why,
               "measured_at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with open(out, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(rec, fh, indent=1)
        print(json.dumps(rec, indent=1))
        return 2
    from src.identity import player_identity_v6_evidence as V6E
    from src.identity_gt import eval_dataset as DS
    man = DS.load(args.dataset)
    sources = json.load(open(args.sources, encoding="utf-8"))
    items = render_items(man, args.dataset, sources)
    p = V6E.make_jersey(args.provider, purpose="identity")
    reg = V6E.load_registry(V6E.JERSEY_REGISTRY)
    entry = next((e for e in reg.get("providers") or [] if e.get("name") == args.provider), {})
    info = {"name": args.provider, "model": p.model_info(), "licence": entry.get("license"),
            "approved_use": (entry.get("approval") or {}), "health": p.health_check()}
    res = score(p, items, info)
    res.update(status="EVALUATED", dataset=man["fingerprint"],
               measured_at=time.strftime("%Y-%m-%dT%H:%M:%S"))
    with open(out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(res, fh, indent=1, default=str)
    print(json.dumps({k: v for k, v in res.items() if k != "rows"}, indent=1, default=str))
    return 0


def render_items(man, dataset_dir, sources) -> List[Dict[str, Any]]:
    """Re-render every annotated crop (the V6 shirt crop at the tracker box of that frame);
    the sha256 check in score() proves it is the crop the annotators saw."""
    import types
    import cv2
    from src.identity.hybrid.cues import extract as X
    items = []
    mroot = os.path.join(man["store_root"], "manifests")
    for t in man["text_ground_truth"]:
        tg = json.load(open(os.path.join(dataset_dir, f"text_{t['clip_id']}.json"),
                            encoding="utf-8"))
        entry = None
        for bv in os.listdir(mroot):
            mm = json.load(open(os.path.join(mroot, bv, "manifest.json"), encoding="utf-8"))
            entry = next((v for v in mm["videos"] if v["video_sha256"] == t["video_sha256"]),
                         entry)
        src = sources.get(entry["video_id"]) if entry else None
        if not src:
            continue
        boxes = {(int(it["track_id"]), int(o[0])): o[1:5] for it in entry["items"]
                 for o in it.get("observations") or []}
        cap = cv2.VideoCapture(src["video"])
        try:
            for o in sorted(tg["observations"], key=lambda x: x["frame"]):
                bb = boxes.get((int(o["track_id"]), int(o["frame"])))
                if bb is None:
                    continue
                cap.set(cv2.CAP_PROP_POS_FRAMES, int(o["frame"]))
                ok, img = cap.read()
                if not ok:
                    continue
                ob = types.SimpleNamespace(bbox=tuple(float(v) for v in bb), torso=None,
                                           legs=None)
                crop, cb, _ = X.text_crop(img, ob, "box_upper")
                if crop is None:
                    continue
                okj, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 92])
                g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                items.append({"crop_jpeg": buf.tobytes(), "truth": o,
                              "crop": {"frame": o["frame"], "track_id": o["track_id"],
                                       "bbox": cb, "sha256": hashlib.sha256(
                                           buf.tobytes()).hexdigest(),
                                       "h": int(crop.shape[0]),
                                       "box_h": float(bb[3]) - float(bb[1]),
                                       "sharpness": float(cv2.Laplacian(g, cv2.CV_64F).var())}})
        finally:
            cap.release()
    return items


if __name__ == "__main__":
    raise SystemExit(main())
