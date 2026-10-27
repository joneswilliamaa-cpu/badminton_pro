"""
EXPERIMENTAL zero-shot and few-shot VLM track - isolated from the production classifier.

    .venv313/Scripts/python.exe scripts/run_vlm_stroke_experiment.py [--per-class 5]

Model: a LOCAL Ollama model only (default qwen3-vl:8b). If it is not available locally the
experiment is recorded NOT_RUN; no external API is ever called.

Queries: a stratified sample (seeded) of TEST + UNSEEN windows - the VLM is not trained or tuned,
so nothing is selected on them; every other model is scored on the SAME sample for comparison.
Few-shot support: one example per class drawn (seeded) from TRAIN only - never a validation, test
or unseen window. Frames are read from the source video, sent to the local model and NOT written
to disk (only their sha256 is recorded).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C                           # noqa: E402
from src.stroke_alternatives import dataset as DS, vlm as V             # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental", "vlm")
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
META = os.path.join(ROOT, "outputs", "phase5e", "unified_metadata.jsonl")
SEED = 20261003


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen3-vl:8b")
    ap.add_argument("--per-class", type=int, default=5)
    ap.add_argument("--subset-per-class", type=int, default=0,
                    help="keep only the first k queries per class of the seeded sample")
    ap.add_argument("--tracks", default="zero_shot,few_shot")
    ap.add_argument("--tile", choices=sorted(V.TILES), default="standard")
    ap.add_argument("--num-ctx", type=int, default=0)
    ap.add_argument("--suffix", default="", help="appended to track file names")
    a = ap.parse_args()
    tile = V.TILES[a.tile]
    os.makedirs(OUT, exist_ok=True)
    av = V.available(a.model)
    summary = {"experimental": True, "isolated_from_production": True, "model": av,
               "prompt_versions": {"zero_shot": V.PROMPT_VERSION_ZERO,
                                   "few_shot": V.PROMPT_VERSION_FEW},
               "input_representation": V.INPUT_REPRESENTATION,
               "reasoning_mode": V.REASONING_MODE, "token_budget": V.TOKEN_BUDGET,
               "decoding": "temperature 0, seed 1",
               "cost": "local inference: no per-call fee; GPU time only (latency recorded)"}
    if not av["available"]:
        summary["status"] = "NOT_RUN"
        json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
        print("NOT_RUN:", av["why"])
        return 0
    data = DS.Data(CORPUS)
    meta = {}
    for line in open(META, encoding="utf-8"):
        r = json.loads(line)
        meta[r["event_id"]] = r
    keys, y, idx = data.corpus.keys, data.y, data.idx
    rng = np.random.default_rng(SEED)
    pool = np.concatenate([idx["test"], idx["unseen_video_test"]])
    query = []
    for c in range(C.N_CLASSES):
        cand = np.sort(pool[y[pool] == c])
        if len(cand):
            query += list(rng.choice(cand, min(a.per_class, len(cand)), replace=False))
    query = sorted(int(i) for i in query)
    if a.subset_per_class:
        keep, seen = [], {}
        for i in query:
            c = int(y[i])
            if seen.get(c, 0) < a.subset_per_class:
                keep.append(i)
                seen[c] = seen.get(c, 0) + 1
        query = keep
    support = {}
    for c in range(C.N_CLASSES):
        cand = np.sort(idx["train"][y[idx["train"]] == c])
        support[c] = int(rng.choice(cand)) if len(cand) else None
    summary.update(status="RUN", seed=SEED, query_rows=query,
                   query_population="stratified sample of test + unseen_video_test",
                   query_class_counts={C.CLASS_NAMES[c]: int((y[query] == c).sum())
                                       for c in range(9)},
                   support_rows={C.CLASS_NAMES[c]: v for c, v in support.items()},
                   support_partition="train", split_hash=data.split_hash)
    sup_ids = {keys[v] for v in support.values() if v is not None}
    if sup_ids & {keys[i] for i in query}:
        raise RuntimeError("a support example is also a query")
    cache = {}

    def image(i):
        if i not in cache:
            m = meta[keys[i]]
            cache[i] = V.grid_jpeg(os.path.join(ROOT, m["video_path"]),
                                   int(m["contact_frame"]), tile)
        return cache[i]
    sup_imgs, sup_labels = [], []
    for c in range(C.N_CLASSES):
        if support[c] is not None:
            sup_imgs.append(image(support[c]))
            sup_labels.append(C.CLASS_NAMES[c])
    tracks = a.tracks.split(",")
    sheet = V.support_sheet(sup_imgs, sup_labels) if "few_shot_sheet" in tracks else None
    for track in tracks:
        path = os.path.join(OUT, "%s%s.jsonl" % (track, a.suffix))
        done = {json.loads(l)["row"] for l in open(path, encoding="utf-8")} \
            if os.path.exists(path) else set()
        for i in query:
            if i in done:
                continue
            m = meta[keys[i]]
            img = image(i)
            if track == "zero_shot":
                prompt, imgs = V.zero_shot_prompt(m.get("side")), [img]
            elif track == "few_shot_sheet":
                prompt = V.few_shot_sheet_prompt(sup_labels, m.get("side"))
                imgs = [sheet, img]
            else:
                prompt, imgs = V.few_shot_prompt(sup_labels, m.get("side")), sup_imgs + [img]
            try:
                out = V.classify(a.model, prompt, imgs, num_ctx=a.num_ctx or None)
                parsed = V.parse_label(out["text"])
            except Exception as e:                                   # noqa: BLE001
                out, parsed = {"error": repr(e)[:300]}, {"status": "ERROR", "label": None}
            rec = {"row": i, "event_id": keys[i], "true": C.CLASS_NAMES[int(y[i])],
                   "partition": "test" if i in set(idx["test"]) else "unseen_video_test",
                   "dataset": data.corpus.rows[i]["dataset"], "track": track,
                   "prompt_version": {"zero_shot": V.PROMPT_VERSION_ZERO,
                                      "few_shot_sheet": V.PROMPT_VERSION_SHEET}.get(
                                          track, V.PROMPT_VERSION_FEW),
                   "model": a.model, "model_digest": av["digest"],
                   "image_sha256": hashlib.sha256(img).hexdigest(), "tile": list(tile),
                   "num_ctx": a.num_ctx or None, "n_images": len(imgs), **out,
                   "parse": parsed, "predicted": parsed.get("label")}
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec) + "\n")
            print("%-9s %-34s true %-11s -> %-18s %s (%.1fs)" % (
                track, keys[i], rec["true"], parsed["status"], parsed.get("label") or
                parsed.get("candidate") or "", out.get("latency_s", -1)), flush=True)
    prev = json.load(open(os.path.join(OUT, "summary.json"))) \
        if os.path.exists(os.path.join(OUT, "summary.json")) else {}
    runs = dict(prev.get("runs") or {})
    for track in tracks:
        runs[track + a.suffix] = {"tile": list(tile), "input_representation":
                                  V.input_representation(tile), "num_ctx": a.num_ctx or None,
                                  "queries": len(query), "query_rows": query,
                                  "prompt_version": {"zero_shot": V.PROMPT_VERSION_ZERO,
                                                     "few_shot_sheet": V.PROMPT_VERSION_SHEET
                                                     }.get(track, V.PROMPT_VERSION_FEW)}
    summary["runs"] = runs
    if not a.suffix:
        pass
    elif "query_rows" in prev:
        summary["query_rows"] = prev["query_rows"]
        summary["query_class_counts"] = prev.get("query_class_counts")
    json.dump(summary, open(os.path.join(OUT, "summary.json"), "w"), indent=1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
