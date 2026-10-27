"""
Train and evaluate the alternative stroke classifiers on the SAME corpus, split, class mapping and
metrics as the neural models, and register the existing neural models next to them.

    # EXPERIMENTAL (current Phase 5E corpus, the EXPERIMENTAL split; never writes production/)
    .venv313/Scripts/python.exe scripts/train_stroke_alternatives.py --mode EXPERIMENTAL \
        --corpus outputs/stroke_multimodal/corpus_phase5e.npz \
        --config configs/stroke_alternatives/benchmark.yaml

    # PRODUCTION (refuses with ProductionDatasetNotReady until every gate passes; then needs the
    # frozen grouped split). There is deliberately no flag that skips a gate.
    .venv313/Scripts/python.exe scripts/train_stroke_alternatives.py --mode PRODUCTION \
        --corpus <final corpus> --split <frozen split json> \
        --config configs/stroke_alternatives/benchmark.yaml

Stages (resumable; each appends to a JSONL log and skips work already logged):
    search    every candidate of every family x representation, seed 1, VALIDATION macro-F1
    seeds     the validation-best candidate per family x representation, every seed, full
              evaluation (val / test / unseen separately, temperature decided on val)
    neural    the existing neural runs re-scored with the same metrics + calibration protocol
    register  the median-validation seed of each -> models/stroke_classifier/experimental/
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import time

import numpy as np
import yaml

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, fingerprint as FP, training as TR  # noqa: E402
from src.stroke_multimodal.gates import ProductionDatasetNotReady       # noqa: E402
from src.stroke_alternatives import dataset as DS, representations as R  # noqa: E402
from src.stroke_alternatives import classical as CL, registry as REG    # noqa: E402
from src.stroke_alternatives import metrics as M, calibration as CAL    # noqa: E402
from src.stroke_alternatives import lightgbm_model as LGB               # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_alternatives")
EVAL_PARTS = (("val", "val"), ("test", "test"), ("unseen", "unseen_video_test"))


def load_family(spec):
    path, _, sub = spec.partition("#")
    with open(os.path.join(ROOT, path), encoding="utf-8") as fh:
        doc = yaml.safe_load(fh)
    return doc[sub] if sub else doc


def jl(path):
    return [json.loads(l) for l in open(path, encoding="utf-8")] if os.path.exists(path) else []


def append(path, rec):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, default=str) + "\n")


class Bench:
    def __init__(self, a):
        self.mode = a.mode
        self.data = DS.Data(a.corpus, a.mode, a.split)        # gates first in PRODUCTION
        self.out = os.path.join(OUT, a.mode.lower())
        self.split_doc = self.data.write_split(os.path.join(self.out, "split.json"))
        with open(a.config, encoding="utf-8") as fh:
            self.cfg = yaml.safe_load(fh)
        self.seeds = [int(s) for s in self.cfg["seeds"]]
        self.reps = {}
        self.fp = FP.compute()
        self.commit = TR.git_state()["commit"]
        self.only = set(a.families.split(",")) if a.families else None

    def X(self, rep):
        if rep not in self.reps:
            self.reps[rep] = R.build(self.data.corpus.arrays, rep)
        return self.reps[rep]

    def families(self):
        for spec in self.cfg["families"]:
            fam = load_family(spec)
            if fam["model_type"] == "lightgbm":
                continue
            if self.only and fam["model_type"] not in self.only:
                continue
            if fam["model_type"] not in REG.FAMILIES:
                print("skip %s: not available" % fam["model_type"])
                continue
            yield fam

    # ------------------------------------------------------------ search
    def search(self):
        log = os.path.join(self.out, "search.jsonl")
        done = {(r["model_type"], r["representation"], r["candidate"]) for r in jl(log)}
        d = self.data
        tr, va = d.idx["train"], d.idx["val"]
        for fam in self.families():
            for rep in fam["representations"]:
                X = self.X(rep)
                for ci, cand in enumerate(fam["candidates"]):
                    if (fam["model_type"], rep, ci) in done:
                        continue
                    t0 = time.perf_counter()
                    m = REG.build(fam["model_type"], rep, cand, self.seeds[0])
                    m.fit(X[tr], d.y[tr], X[va], d.y[va])
                    fit_s = time.perf_counter() - t0
                    r = M.classification_report(d.y[va], M.softmax(m.scores(X[va])))
                    rec = {"model_type": fam["model_type"], "representation": rep,
                           "candidate": ci, "params": cand, "seed": self.seeds[0],
                           "val_macro_f1": r["macro_f1_present_classes"],
                           "fit_seconds": round(fit_s, 2), "fit_info": m.fit_info}
                    append(log, rec)
                    print("search %-13s %-22s #%d val mF1 %.3f (%.1fs)" % (
                        fam["model_type"], rep, ci, rec["val_macro_f1"], fit_s), flush=True)

    def best(self):
        """Validation-best candidate per (family, representation); ties -> earliest (simplest)."""
        by = {}
        for r in jl(os.path.join(self.out, "search.jsonl")):
            k = (r["model_type"], r["representation"])
            if k not in by or r["val_macro_f1"] > by[k]["val_macro_f1"]:
                by[k] = r
        return by

    # ------------------------------------------------------------ seeds
    def evaluate(self, scores, y, idx):
        """Full report per partition, temperature decided on VALIDATION only."""
        rows = self.data.corpus.rows
        temp = CAL.decide(scores["val"], y[idx["val"]], [rows[i]["video"] for i in idx["val"]])
        res = {"temperature": temp}
        for short, part in EVAL_PARTS:
            yy = y[idx[part]]
            r = M.classification_report(yy, CAL.probabilities(scores[short]))
            r["calibration_after_temperature"] = M.calibration(
                yy, CAL.probabilities(scores[short], temp["temperature"]))
            pr = CAL.probabilities(scores[short], temp["temperature"])
            r["by_source"] = M.grouped(yy, pr, [rows[i]["dataset"] for i in idx[part]])
            r["by_video"] = M.grouped(yy, pr, [rows[i]["video"][:12] for i in idx[part]])
            r["by_match"] = M.grouped(yy, pr, [rows[i]["match"] for i in idx[part]])
            r["by_player"] = M.grouped(yy, pr, [rows[i].get("hitter") for i in idx[part]])
            bf = np.array([rows[i]["dataset"] == "BFMD" for i in idx[part]])
            r["bfmd_only"] = M.summary(M.classification_report(yy[bf], pr[bf])) \
                if bf.any() else {"n": 0}
            res[short] = r
        return res

    def seeds_stage(self):
        log = os.path.join(self.out, "runs.jsonl")
        done = {(r["model_type"], r["representation"], r["seed"]) for r in jl(log)}
        d = self.data
        idx = d.idx
        for (mt, rep), b in sorted(self.best().items()):
            if self.only and mt not in self.only:
                continue
            fam_cls = REG.FAMILIES[mt]
            seeds = self.seeds[:1] if fam_cls.deterministic else self.seeds
            X = self.X(rep)
            for seed in seeds:
                if (mt, rep, seed) in done:
                    continue
                t0 = time.perf_counter()
                m = REG.build(mt, rep, b["params"], seed)
                m.fit(X[idx["train"]], d.y[idx["train"]], X[idx["val"]], d.y[idx["val"]])
                fit_s = time.perf_counter() - t0
                scores = {s: m.scores(X[idx[p]]) for s, p in EVAL_PARTS}
                ev = self.evaluate(scores, d.y, idx)
                T = ev["temperature"]["temperature"]
                rec = CL.artifact_record(m, d, T, self.label(), {
                    s: M.summary(ev[s]) for s, _ in EVAL_PARTS}, self.commit, self.fp)
                art = CL.save_artifact(m, rec, self.fp, root=os.path.join(self.out,
                                                                          "artifacts"))
                run_dir = os.path.join(self.out, "runs", os.path.basename(art))
                os.makedirs(run_dir, exist_ok=True)
                np.savez_compressed(os.path.join(run_dir, "scores.npz"),
                                    **{s: v for s, v in scores.items()},
                                    **{"%s_index" % s: idx[p] for s, p in EVAL_PARTS})
                with open(os.path.join(run_dir, "evaluation.json"), "w", encoding="utf-8") as fh:
                    json.dump(ev, fh, indent=1, default=str)
                extra = {}
                if hasattr(m, "history"):
                    extra["history"] = m.history
                out = {"model_type": mt, "representation": rep, "seed": seed,
                       "candidate": b["candidate"], "params": b["params"],
                       "deterministic": fam_cls.deterministic,
                       "artifact": C.relpath(art), "run_dir": C.relpath(run_dir),
                       "fit_seconds": round(fit_s, 2), "fit_info": m.fit_info,
                       "model_size_bytes": json.load(open(os.path.join(
                           art, "artifact.json")))["model_size_bytes"],
                       "temperature": ev["temperature"],
                       **{s: M.summary(ev[s]) for s, _ in EVAL_PARTS},
                       **{"%s_bfmd" % s: ev[s]["bfmd_only"] for s, _ in EVAL_PARTS}, **extra}
                append(log, out)
                print("seed   %-13s %-22s s%d  val %.3f test %.3f unseen %.3f (%.1fs)" % (
                    mt, rep, seed, out["val"]["macro_f1_present_classes"],
                    out["test"]["macro_f1_present_classes"],
                    out["unseen"]["macro_f1_present_classes"], fit_s), flush=True)

    def label(self):
        return "PRODUCTION" if self.mode == C.MODE_PRODUCTION else \
            "%s - NOT A PRODUCTION MODEL" % self.mode

    # ------------------------------------------------------------ neural
    def neural(self):
        log = os.path.join(self.out, "neural.jsonl")
        done = {r["run_dir"] for r in jl(log)}
        runs = jl(os.path.join(ROOT, self.cfg["neural"]["runs"]))
        d = self.data
        for mt, sel in self.cfg["neural"]["models"].items():
            for r in runs:
                if r["group"] != sel["group"] or r["key"] != sel["key"]:
                    continue
                if r["out_dir"] in done:
                    continue
                run_dir = os.path.join(ROOT, r["out_dir"])
                if not d.check_run_split(os.path.join(run_dir, "split.json")):
                    raise RuntimeError("%s was trained on another split" % r["out_dir"])
                z = np.load(os.path.join(run_dir, "predictions.npz"))
                idx = {p: z["%s_index" % p] for p in ("val", "test", "unseen_video_test")}
                for p in idx:
                    if not np.array_equal(np.sort(idx[p]), np.sort(d.idx[p])):
                        raise RuntimeError("%s partition %s differs" % (r["out_dir"], p))
                scores = {"val": z["val_logits"], "test": z["test_logits"],
                          "unseen": z["unseen_video_test_logits"]}
                ev = self.evaluate(scores, d.y, idx)
                exp = json.load(open(os.path.join(run_dir, "experiment.json"), encoding="utf-8"))
                out = {"model_type": mt, "representation": REG.NEURAL_REPRESENTATION,
                       "seed": r["seed"], "run_dir": r["out_dir"], "deterministic": False,
                       "fit_seconds": exp["training_time_seconds"],
                       "parameters": exp["parameters"],
                       "model_size_bytes": os.path.getsize(os.path.join(run_dir, "model.pt")),
                       "peak_vram_mb_training": exp["environment"]["peak_vram_mb"],
                       "temperature": ev["temperature"],
                       **{s: M.summary(ev[s]) for s, _ in EVAL_PARTS},
                       **{"%s_bfmd" % s: ev[s]["bfmd_only"] for s, _ in EVAL_PARTS}}
                eval_dir = os.path.join(self.out, "neural", os.path.basename(r["out_dir"]))
                os.makedirs(eval_dir, exist_ok=True)
                with open(os.path.join(eval_dir, "evaluation.json"), "w", encoding="utf-8") as fh:
                    json.dump(ev, fh, indent=1, default=str)
                np.savez_compressed(os.path.join(eval_dir, "scores.npz"),
                                    **scores, **{"%s_index" % s: idx[p] for s, p in EVAL_PARTS})
                out["eval_dir"] = C.relpath(eval_dir)
                append(log, out)
                print("neural %-12s s%d  val %.3f test %.3f unseen %.3f" % (
                    mt, r["seed"], out["val"]["macro_f1_present_classes"],
                    out["test"]["macro_f1_present_classes"],
                    out["unseen"]["macro_f1_present_classes"]), flush=True)

    # ------------------------------------------------------------ register
    def register(self):
        log = os.path.join(self.out, "registered.jsonl")
        done = {(r["model_type"], r["representation"]) for r in jl(log)}
        groups = {}
        for r in jl(os.path.join(self.out, "runs.jsonl")) + jl(os.path.join(self.out,
                                                                            "neural.jsonl")):
            groups.setdefault((r["model_type"], r["representation"]), []).append(r)
        root = CL.PRODUCTION_ROOT if self.mode == C.MODE_PRODUCTION else CL.EXPERIMENTAL_ROOT
        for k, rs in sorted(groups.items()):
            if k in done:
                continue
            rs = sorted(rs, key=lambda r: r["val"]["macro_f1_present_classes"])
            med = rs[len(rs) // 2]
            if "artifact" in med:
                src = os.path.join(ROOT, med["artifact"])
                dst = os.path.join(root, os.path.basename(src))
                if os.path.exists(dst):
                    raise CL.ArtifactError("%s exists - artifacts are immutable" % dst)
                shutil.copytree(src, dst)
            else:
                dst = REG.register_neural(os.path.join(ROOT, med["run_dir"]), self.data,
                                          med["temperature"]["temperature"],
                                          {s: med[s] for s, _ in EVAL_PARTS}, root=root)
            append(log, {"model_type": k[0], "representation": k[1], "seed": med["seed"],
                         "artifact": C.relpath(dst)})
            print("registered %s %s seed %d -> %s" % (k[0], k[1], med["seed"],
                                                      C.relpath(dst)), flush=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mode", choices=[C.MODE_EXPERIMENTAL, C.MODE_PRODUCTION],
                    default=C.MODE_EXPERIMENTAL)
    ap.add_argument("--corpus", default=os.path.join(ROOT, "outputs", "stroke_multimodal",
                                                     "corpus_phase5e.npz"))
    ap.add_argument("--split", help="frozen grouped production split (PRODUCTION only)")
    ap.add_argument("--config", default=os.path.join(ROOT, "configs", "stroke_alternatives",
                                                     "benchmark.yaml"))
    ap.add_argument("--stage", choices=["search", "seeds", "neural", "register", "all"],
                    default="all")
    ap.add_argument("--families", help="comma list of model types (default: all)")
    a = ap.parse_args(argv)
    if a.mode != C.MODE_PRODUCTION and a.split:
        ap.error("--split is the frozen PRODUCTION split")
    try:
        b = Bench(a)
    except ProductionDatasetNotReady as e:
        print("REFUSED: %s" % e, file=sys.stderr)
        return 2
    with open(a.config, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    lgb = LGB.availability({"lightgbm_dependency_approved": cfg.get(
        "lightgbm_dependency_approved", False)})
    with open(os.path.join(b.out, "lightgbm_availability.json"), "w", encoding="utf-8") as fh:
        json.dump(lgb, fh, indent=1)
    print("LIGHTGBM = %s" % lgb["status"])
    stages = ["search", "seeds", "neural", "register"] if a.stage == "all" else [a.stage]
    for st in stages:
        {"search": b.search, "seeds": b.seeds_stage, "neural": b.neural,
         "register": b.register}[st]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
