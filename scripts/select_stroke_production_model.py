"""
Apply the production selection hierarchy to every benchmarked model and write the six reports.

    .venv313/Scripts/python.exe scripts/select_stroke_production_model.py

Hierarchy (brief section 25): 1 production gates, 2 no leakage, 3 unseen-video macro-F1,
4 per-class recall, 5 seed stability, 6 calibration, 7 latency, 8 memory, 9 deployment
compatibility, 10 operational simplicity. Validation macro-F1 alone never selects.

While any production gate fails the result is "Model selection is deferred"; the hierarchy is
still applied to the EXPERIMENTAL results and reported as an indication only.
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import subprocess
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, gates as GT              # noqa: E402
from src.stroke_alternatives import representations as R                # noqa: E402

EXP = os.path.join(ROOT, "outputs", "stroke_alternatives", "experimental")
REPORTS = os.path.join(ROOT, "reports")
PARTS = (("val", "validation"), ("test", "test"), ("unseen", "unseen-video"))
NICE = {"mlp": "MLP", "gru": "GRU", "tcn": "TCN", "transformer": "Temporal Transformer",
        "multimodal": "Multimodal Transformer", "random_forest": "Random Forest",
        "xgboost": "XGBoost", "lightgbm": "LightGBM", "linear_svm": "Linear SVM",
        "rbf_svm": "RBF SVM", "knn": "k-NN", "prototype": "Prototype"}
# deployment: what the runtime must ship; simplicity: fewer moving parts first
DEPLOY = {"knn": "scikit-learn", "linear_svm": "scikit-learn", "rbf_svm": "scikit-learn",
          "random_forest": "scikit-learn",
          "xgboost": "xgboost (+ scikit-learn API)",
          "prototype": "torch", "mlp": "torch", "gru": "torch", "tcn": "torch",
          "transformer": "torch", "multimodal": "torch + racket/shuttle-confidence streams"}
DEPLOY_RANK = {"scikit-learn": 0, "xgboost (+ scikit-learn API)": 1, "torch": 2,
               "torch + racket/shuttle-confidence streams": 3}
SIMPLICITY = ["linear_svm", "knn", "random_forest", "rbf_svm", "xgboost", "mlp", "prototype",
              "tcn", "gru", "transformer", "multimodal"]
MIN_BAND = 0.02


def J(p, default=None):
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []


def f3(x):
    return "-" if x is None or (isinstance(x, float) and np.isnan(x)) else "%.3f" % x


def f1(x):
    return "-" if x is None else "%.1f" % x


def ms(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "-"
    return "%.3f ± %.3f" % (np.mean(xs), np.std(xs, ddof=1)) if len(xs) > 1 else \
        "%.3f (1 run)" % xs[0]


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return "\n".join(out + ["| " + " | ".join(str(c) for c in r) + " |" for r in rows])


def now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ==================================================================== load everything
class Results:
    def __init__(self):
        self.split = J(os.path.join(EXP, "split.json"))
        self.search = jl(os.path.join(EXP, "search.jsonl"))
        self.runs = jl(os.path.join(EXP, "runs.jsonl"))
        self.neural = jl(os.path.join(EXP, "neural.jsonl"))
        self.registered = jl(os.path.join(EXP, "registered.jsonl"))
        self.lgb = J(os.path.join(EXP, "lightgbm_availability.json"), {})
        self.ev = J(os.path.join(EXP, "evaluation.json"), {})
        self.bench = J(os.path.join(EXP, "benchmark.json"), {})
        self.fewshot = J(os.path.join(EXP, "fewshot.json"))
        self.vlm = J(os.path.join(EXP, "vlm", "summary.json"))
        tracks = list(((self.vlm or {}).get("runs") or {}).keys()) or ["zero_shot", "few_shot"]
        self.vlm_rows = {t: jl(os.path.join(EXP, "vlm", "%s.jsonl" % t)) for t in tracks}
        self.gate = GT.status()
        self.groups = collections.OrderedDict()
        for r in self.runs + self.neural:
            r["_eval"] = J(os.path.join(ROOT, r.get("run_dir") if "artifact" in r
                                        else r["eval_dir"], "evaluation.json"))
            self.groups.setdefault((r["model_type"], r["representation"]), []).append(r)

    def condition(self, key):
        mt, rep = key
        if rep in R.MODALITY_CONDITION:
            return R.MODALITY_CONDITION[rep]
        return "ENGINEERED_104+POSE_GRAPH+SHUTTLE+RACKET+CONTEXT" if mt == "multimodal" \
            else "ENGINEERED_104"

    def stat(self, key, part, field="macro_f1_present_classes"):
        return [r[part].get(field) for r in self.groups[key]]

    def ece_after_T(self, key, part):
        name = dict(PARTS) and {"val": "val", "test": "test", "unseen": "unseen"}[part]
        return [((r["_eval"] or {}).get(name, {}).get("calibration_after_temperature") or {})
                .get("ece") for r in self.groups[key]]

    def min_recall(self, key, part="unseen"):
        vals = []
        for r in self.groups[key]:
            rec = r[part].get("per_class_recall") or {}
            if rec:
                vals.append(min(rec.values()))
        return vals

    def bench_row(self, key, device="cpu"):
        art = [x for x in self.registered if (x["model_type"], x["representation"]) == key]
        if not art:
            return None
        name = os.path.basename(art[0]["artifact"])
        for b in self.bench.get("runs", []):
            if b.get("artifact") == name and b.get("device") == device:
                return b
        return None

    def registered_art(self, key):
        a = [x for x in self.registered if (x["model_type"], x["representation"]) == key]
        return J(os.path.join(ROOT, a[0]["artifact"], "artifact.json")) if a else None

    def primary(self):
        """Per family, the VALIDATION-best ENGINEERED_104 representation (+ every other condition)."""
        best = {}
        for key in self.groups:
            mt = key[0]
            cond = self.condition(key)
            k2 = (mt, cond)
            v = np.mean(self.stat(key, "val"))
            if k2 not in best or v > best[k2][1]:
                best[k2] = (key, v)
        return [v[0] for v in best.values()]


def complexity(res, key):
    """Model size in its own units, read from the registered artifact (no retraining)."""
    rec = res.registered_art(key)
    if rec is None:
        return "-"
    if rec.get("family") == "neural":
        g = res.groups[key][0]
        return "{:,} params".format(g.get("parameters") or 0)
    try:
        from src.stroke_alternatives import registry as REG, classical as CL
        path = [x for x in res.registered if (x["model_type"], x["representation"]) ==
                key][0]["artifact"]
        m, _ = CL.load_artifact(os.path.join(ROOT, path), REG.factory,
                                current_fingerprint=_FP(), allow_experimental=True)
        mt = m.model_type
        if mt == "random_forest":
            return "{:,} tree nodes ({} trees)".format(
                sum(t.tree_.node_count for t in m.est.estimators_), len(m.est.estimators_))
        if mt == "xgboost":
            b = m.est.get_booster()
            return "{:,} trees ({} rounds x 9)".format(len(b.get_dump()),
                                                     b.num_boosted_rounds())
        if mt == "linear_svm":
            return "{:,} coefficients".format(m.est.coef_.size + m.est.intercept_.size)
        if mt == "rbf_svm":
            sv = m.est.support_vectors_
            return "{:,} support vectors x {} dims".format(sv.shape[0], sv.shape[1])
        if mt == "knn":
            return "{:,} stored rows x {} dims".format(m.fit_info.get("stored_rows") or
                                                       m.est.n_samples_fit_,
                                                       m.est.n_features_in_)
        if mt == "prototype":
            return "{:,} params + 9 prototypes".format(sum(p.numel() for p in
                                                           m.net.parameters()))
    except Exception as e:                                           # noqa: BLE001
        return "n/a (%s)" % type(e).__name__
    return "-"


_fp_cache = {}


def _FP():
    if "fp" not in _fp_cache:
        from src.stroke_multimodal import fingerprint as FP
        _fp_cache["fp"] = FP.compute()
    return _fp_cache["fp"]


# ==================================================================== selection
def robustness_summary(res, k):
    """Mean and worst Δ macro-F1 over the robustness conditions (registered model, test+unseen)."""
    r = (res.ev.get("robustness") or {}).get("%s|%s" % k)
    if not r:
        return None
    d = {c: v["delta_macro_f1"] for c, v in r.items() if c != "clean"}
    worst = min(d, key=d.get)
    court = d.get("court_unavailable")
    return {"mean_delta": float(np.mean(list(d.values()))), "worst": worst,
            "worst_delta": d[worst], "court_unavailable_delta": court}


def tournament(match: str):
    """Event name up to and including its year, e.g. YONEX-All-England-Open-2025."""
    import re
    m = re.match(r"^(.*?\b(?:19|20)\d{2})\b", match.replace("_", "-"))
    return m.group(1) if m else None


def shared_tournament(res):
    """(unseen match, train match) from the same tournament, read from split.json - or None."""
    mi = res.split.get("match_ids", {})
    train = {tournament(m): m for m in mi.get("train", []) if tournament(m)}
    for m in mi.get("unseen_video_test", []):
        t = tournament(m)
        if t and t in train:
            return m, train[t]
    return None


def select(res):
    keys = list(res.groups)
    info = {}
    for k in keys:
        u = res.stat(k, "unseen")
        b = res.bench_row(k) or {}
        info[k] = {"unseen_mean": float(np.mean(u)), "unseen_sd": float(np.std(u, ddof=1))
                   if len(u) > 1 else 0.0, "seeds": len(u),
                   "test_mean": float(np.mean(res.stat(k, "test"))),
                   "val_mean": float(np.mean(res.stat(k, "val"))),
                   "min_recall": float(np.mean(res.min_recall(k))) if res.min_recall(k)
                   else None,
                   "ece": float(np.nanmean([x for x in res.ece_after_T(k, "unseen")
                                            if x is not None] or [np.nan])),
                   "latency_ms": b.get("predict_single_ms_median"),
                   "rss_mb": b.get("rss_increase_mb"),
                   "deploy": DEPLOY.get(k[0], "?"),
                   "robustness": robustness_summary(res, k),
                   "simplicity": SIMPLICITY.index(k[0]) if k[0] in SIMPLICITY else 99}
    lead = max(keys, key=lambda k: info[k]["unseen_mean"])
    band = max(MIN_BAND, 2 * info[lead]["unseen_sd"])
    tied = [k for k in keys if info[lead]["unseen_mean"] - info[k]["unseen_mean"] <= band]
    best_rec = max(info[k]["min_recall"] or 0 for k in tied)
    tied4 = [k for k in tied if (info[k]["min_recall"] or 0) >= best_rec - 0.05]
    order = sorted(tied4, key=lambda k: (info[k]["unseen_sd"] if info[k]["seeds"] > 1 else 0.0,
                                         info[k]["ece"] if not np.isnan(info[k]["ece"]) else 1,
                                         info[k]["latency_ms"] or 1e9,
                                         info[k]["rss_mb"] or 1e9,
                                         DEPLOY_RANK.get(info[k]["deploy"], 9),
                                         info[k]["simplicity"]))
    val_lead = max(keys, key=lambda k: info[k]["val_mean"])
    return {"info": info, "unseen_leader": lead, "band": band, "tied_on_unseen": tied,
            "tied_after_recall": tied4, "indication": order[0] if order else None,
            "order": order, "validation_leader": val_lead,
            "deferred": not res.gate["ready"]}


def label(k):
    return "%s [%s]" % (NICE.get(k[0], k[0]), k[1])


# ==================================================================== reports
def header(title, audience):
    return ["# %s" % title, "", "Generated %s by `scripts/select_stroke_production_model.py` "
            "from `outputs/stroke_alternatives/experimental/`. %s" % (now(), audience), "",
            "> **EXPERIMENTAL.** Every number here comes from the Phase 5E corpus and its "
            "EXPERIMENTAL grouped split, which have NOT passed the production dataset gates. "
            "No model below is production-ready.", ""]


def data_facts(res):
    sp = res.split
    cc = sp["class_counts"]
    rows = [[n] + [cc[p][n] for p in ("train", "val", "test", "unseen_video_test")]
            for n in C.CLASS_NAMES]
    cv = res.ev.get("cramers_v", {})
    return ["## Dataset and split", "",
            "Corpus fingerprint `%s`; split `%s` (hash `%s`, %s). Videos per partition: %s. "
            "Video leakage %d, match leakage %d." % (
                sp["dataset_fingerprint"][:16], sp["split_version"], sp["split_hash"][:16],
                sp["grouping_rule"].split(";")[0], ", ".join("%s %d" % (p, len(v)) for p, v in
                                                            sp["video_ids"].items()),
                len(sp["video_leakage"]), len(sp["match_leakage"])), "",
            table(["class", "train", "val", "test", "unseen"], rows), "",
            "High Serve: 3 training windows and **0 held-out** - not evaluated by any model. "
            "Flick Serve: 25 training, 3 unseen. The unseen partition is **one video** (240 "
            "windows); test is 3 videos (94). Every class comes from one source dataset, so the "
            "frozen source-independence statistic is %s (Cramér's V, corpus; gate V < 0.5)." % (
                f3((cv.get("corpus") or {}).get("V"))), ""]


def bakeoff_table(res, sel):
    rows = []
    seen = set()
    for k in sorted(res.groups, key=lambda k: (SIMPLICITY.index(k[0]) if k[0] in SIMPLICITY
                                               else 99, k[1])):
        if k in seen:
            continue
        seen.add(k)
        i = sel["info"][k]
        g = res.groups[k]
        cpu = res.bench_row(k, "cpu") or {}
        gpu = res.bench_row(k, "cuda") or {}
        art = res.registered_art(k) or {}
        rows.append([NICE.get(k[0], k[0]), k[1].replace("/1", ""), complexity(res, k),
                     "%.1f s" % np.mean([r["fit_seconds"] for r in g]),
                     "%s / %s" % ("%.2f ms" % cpu["predict_single_ms_median"] if cpu else "-",
                                  "%.2f ms" % gpu["predict_single_ms_median"] if gpu else "-"),
                     "%s / %s" % ("%+.0f MB" % cpu["rss_increase_mb"] if cpu else "-",
                                  "n/a" if k[0] == "xgboost" else
                                  "%.0f MB" % gpu["peak_vram_mb"] if gpu and
                                  gpu.get("peak_vram_mb") is not None else "-"),
                     ms(res.stat(k, "val")), ms(res.stat(k, "test")), ms(res.stat(k, "unseen")),
                     ms(res.stat(k, "unseen", "balanced_accuracy")),
                     f3(i["ece"]),
                     "%.2f MB" % (art.get("model_size_bytes", 0) / 2 ** 20) if art else "-",
                     "NO (gates fail)"])
    rows.append(["LightGBM", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-",
                 "NOT_AVAILABLE: " + "; ".join(res.lgb.get("reasons", []))])
    rows += fewshot_rows(res) + vlm_rows(res)
    return table(["Model", "Representation", "Parameters / size", "Train time",
                  "Latency CPU / GPU (1 sample, full API)", "RAM / VRAM", "Val macro-F1",
                  "Test macro-F1", "Unseen macro-F1", "Unseen bal. acc", "Unseen ECE",
                  "Model size", "Production eligible"], rows)


def fewshot_rows(res):
    fs = res.fewshot
    if not fs:
        return [["Few-shot Prototype", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-",
                 "NOT_RUN"]]
    out = []
    for n in ("5",):
        for var in ("ALL_CLASS", "NOVEL_CLASS"):
            runs = [v for v in fs["runs"].values() if v["variant"] == var]
            f = {p: [r["fewshot"][n]["aggregate"][p]["macro_f1_mean"] for r in runs]
                 for p in ("val", "test", "unseen")}
            out.append(["Few-shot Prototype (%s-shot, %s)" % (n, var), "RAW_ENGINEERED",
                        "as Prototype", "-", "as Prototype", "as Prototype", ms(f["val"]),
                        ms(f["test"]), ms(f["unseen"]), "-", "-", "as Prototype",
                        "NO (experimental study)"])
    return out


def vlm_metrics(rows):
    from src.stroke_multimodal import metrics as MT
    if not rows:
        return None
    y = np.array([C.CLASS_NAMES.index(r["true"]) for r in rows])
    valid = np.array([r["parse"]["status"] == "VALID" for r in rows])
    pred = np.array([C.CLASS_NAMES.index(r["predicted"]) if r.get("predicted") else -1
                     for r in rows])
    P = np.zeros((len(rows), 9))
    for i, p in enumerate(pred):
        if p >= 0:
            P[i, p] = 1.0
        else:
            P[i, :] = 0.0
    # a non-VALID answer is a missed prediction: it scores as wrong for every class
    rep = MT.classification_report(y, P + 1e-12 * (P.sum(1, keepdims=True) == 0))
    lat = [r.get("latency_s") for r in rows if r.get("latency_s")]
    return {"n": len(rows), "valid": int(valid.sum()),
            "status_counts": dict(collections.Counter(r["parse"]["status"] for r in rows)),
            "accuracy_all": float((pred == y).mean()),
            "accuracy_valid_only": float((pred[valid] == y[valid]).mean()) if valid.any()
            else None,
            "macro_f1": rep["macro_f1_present_classes"],
            "per_class_recall": {k: v["recall"] for k, v in rep["per_class"].items()
                                 if v["support"]},
            "predicted_distribution": dict(collections.Counter(r.get("predicted") or
                                                               r["parse"]["status"]
                                                               for r in rows)),
            "latency_median_s": float(np.median(lat)) if lat else None,
            "latency_p95_s": float(np.percentile(lat, 95)) if lat else None,
            "rows": [r["row"] for r in rows]}


TRACK_NAMES = {"zero_shot": "Zero-shot VLM",
               "zero_shot_small": "Zero-shot VLM (small tiles)",
               "few_shot": "Few-shot VLM (9 separate example images)",
               "few_shot_small": "Few-shot VLM (9 separate images, small tiles)",
               "few_shot_sheet": "Few-shot VLM (one labelled support sheet)"}


def track_name(t):
    return TRACK_NAMES.get(t, t)


def vlm_rows(res):
    out = []
    runs = (res.vlm or {}).get("runs") or {}
    if not res.vlm:
        return [[n, "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "-", "NOT_RUN"]
                for n in ("Zero-shot VLM", "Few-shot VLM")]
    for t, info in runs.items():
        m = vlm_metrics(res.vlm_rows.get(t))
        nm = track_name(t)
        tile = "%dx%d tiles" % tuple(info["tile"])
        if info.get("outcome", "").startswith("FAILED") or not m or not m["valid"]:
            out.append([nm, "6-frame grid, " + tile, "8.8B (qwen3-vl:8b Q4_K_M)", "none", "-",
                        "-", "-", "-", info.get("outcome") or "no VALID answer", "-", "-",
                        "6.1 GB", "NO (isolated experiment)"])
            continue
        out.append([nm, "6-frame grid, " + tile, "8.8B (qwen3-vl:8b Q4_K_M)", "none",
                    "%s s / query (GPU, local)" % f1(m["latency_median_s"]), "~6-8 GB (Ollama)",
                    "-", "-", "%s on %d test+unseen windows (%d VALID answers)" % (
                        f3(m["macro_f1"]), m["n"], m["valid"]), "-", "-", "6.1 GB",
                    "NO (isolated experiment)"])
    return out


def bakeoff_report(res, sel):
    L = header("Stroke model bake-off report", "Written for the project owner and the engineers "
               "who will run the official benchmark.")
    L += ["## Decision", "",
          "**Model selection is deferred.** The production dataset gates have not passed "
          "(%d failures, below), so no model is selected and none is production-ready. The "
          "hierarchy of brief section 25 is applied to the EXPERIMENTAL results only to show "
          "what it would currently indicate; on the final corpus and frozen split it must be "
          "re-run from scratch." % len(res.gate["failures"]), ""]
    L += data_facts(res)
    L += ["## 4. Every model evaluated (section 24 table)", "",
          "Mean ± sd over the three seeds (1234, 2345, 3456) where the model is stochastic; "
          "k-NN and RBF SVM are deterministic (one run). Macro-F1 is over classes present in "
          "the partition. Latency is one `predict(sample)` call through the common interface "
          "(input validation + representation + model), median of 50; RAM is the resident-"
          "memory increase after loading the model in its own process. ECE is on unseen "
          "windows after the validation-only temperature decision.", "",
          bakeoff_table(res, sel), ""]
    L += hyper_section(res) + results_section(res, sel) + perclass_section(res, sel)
    L += calib_section(res) + latency_section(res) + seed_section(res)
    L += source_section(res, sel) + failure_section(res, sel) + ensemble_section(res)
    L += gate_section(res) + selection_section(res, sel) + risks_section(res, sel)
    return "\n".join(L) + "\n"


def hyper_section(res):
    rows = []
    for k, g in res.groups.items():
        r0 = g[0]
        if "params" in r0:
            rows.append([NICE.get(k[0], k[0]), k[1], json.dumps(r0["params"], sort_keys=True),
                         "candidate #%s of %d (val-best)" % (r0.get("candidate"), len(
                             [s for s in res.search if (s["model_type"], s["representation"])
                              == k]))])
        else:
            rows.append([NICE.get(k[0], k[0]), k[1], "configs/stroke_multimodal (existing run)",
                         "trained by src/stroke_multimodal on the same split"])
    return ["## 5. Hyperparameters", "", "Every candidate tried, with its validation score, is "
            "in STROKE_CLASSICAL_MODEL_REPORT.md.", "",
            table(["model", "representation", "selected configuration", "how chosen"], rows), ""]


def results_section(res, sel):
    L = ["## 6-8. Validation, test and unseen-video results (never averaged together)", ""]
    rows = []
    for k in res.primary():
        rows.append([label(k), ms(res.stat(k, "val")), ms(res.stat(k, "test")),
                     ms(res.stat(k, "unseen")), ms(res.stat(k, "test", "balanced_accuracy")),
                     ms(res.stat(k, "unseen", "balanced_accuracy")),
                     ms([r["test_bfmd"].get("macro_f1_present_classes") for r in res.groups[k]])])
    L += [table(["model [representation]", "val macro-F1", "test macro-F1",
                 "unseen macro-F1", "test bal. acc", "unseen bal. acc",
                 "test macro-F1 (BFMD rows only)"], rows), "",
          "One row per model family and modality condition: the validation-best "
          "representation. All representations are in the classical report.", ""]
    return L


def perclass_section(res, sel):
    L = ["## 9-10. Per-class metrics and confusion matrices", "",
         "Per-class recall on unseen (mean over seeds). High Serve has no held-out window; "
         "Low Serve is absent from unseen and ShuttleSet-only in test.", ""]
    names = [n for n in C.CLASS_NAMES if n not in ("High Serve", "Low Serve")]
    rows = []
    for k in res.primary():
        rec = collections.defaultdict(list)
        for r in res.groups[k]:
            for n, v in (r["unseen"].get("per_class_recall") or {}).items():
                rec[n].append(v)
        rows.append([label(k)] + [f3(np.mean(rec[n])) if rec[n] else "-" for n in names])
    L += [table(["model"] + names, rows), ""]
    k = sel["indication"]
    if k:
        g = sorted(res.groups[k], key=lambda r: r["val"]["macro_f1_present_classes"])
        ev = g[len(g) // 2]["_eval"] or {}
        short = ["Sma", "Dro", "Cle", "Dri", "Lif", "Net", "HiS", "FlS", "LoS"]
        for part in ("test", "unseen"):
            cm = (ev.get(part) or {}).get("confusion_matrix")
            if cm:
                L += ["Confusion matrix, %s, %s (median-validation seed; rows true):" % (
                    label(k), part), "",
                      table(["true \\ pred"] + short, [[C.CLASS_NAMES[i]] + cm[i]
                                                        for i in range(9)]), ""]
    L += ["Confusion matrices for every run are in "
          "`outputs/stroke_alternatives/experimental/runs/*/evaluation.json` and "
          "`.../neural/*/evaluation.json`.", ""]
    return L


def calib_section(res):
    rows = []
    for k in res.primary():
        ad = [r["temperature"]["adopted"] for r in res.groups[k]]
        T = [r["temperature"]["fitted_temperature"] for r in res.groups[k]]
        rows.append([label(k), "%d/%d" % (sum(ad), len(ad)), ms(T),
                     ms([(r["_eval"] or {}).get("unseen", {}).get("calibration", {}).get("ece")
                         for r in res.groups[k]]),
                     ms(res.ece_after_T(k, "unseen")),
                     ms([(r["_eval"] or {}).get("unseen", {}).get(
                         "calibration_after_temperature", {}).get("brier")
                         for r in res.groups[k]])])
    return ["## 11. Calibration", "",
            "Temperature fitted on VALIDATION and adopted only if it improves held-out "
            "calibration on both video-hash halves of validation (the multimodal protocol). "
            "Test and unseen never choose it. Probabilities of decision-value models (SVM) and "
            "log-probability models (forest, XGBoost, k-NN) go through the same step.", "",
            table(["model", "T adopted (seeds)", "fitted T", "unseen ECE (T=1)",
                   "unseen ECE (applied T)", "unseen Brier (applied T)"], rows), ""]


def latency_section(res):
    b = res.bench
    if not b:
        return ["## 12-14. Latency, RAM/VRAM, model size", "", "Benchmark not run yet.", ""]
    rows = []
    for x in b.get("runs", []):
        if "error" in x:
            rows.append([x["artifact"], x["device"], "ERROR", "", "", "", "", ""])
            continue
        mo = x.get("model_only") or {}
        rows.append([NICE.get(x["model_type"], x["model_type"]),
                     x["representation"].replace("/1", ""), x["device"],
                     "%.2f / %.2f" % (x["predict_single_ms_median"], x["predict_single_ms_p95"]),
                     "%.2f" % mo["single_ms"] if mo else "-",
                     "%.0f" % x["throughput_windows_per_s"],
                     "%+.0f" % x["rss_increase_mb"],
                     ("n/a (XGBoost allocates outside torch)" if x["model_type"] == "xgboost"
                      and x["device"] == "cuda" else "%.0f" % x["peak_vram_mb"])
                     if x.get("peak_vram_mb") is not None else "-",
                     "%.2f" % (x["model_size_bytes"] / 2 ** 20) if x.get("model_size_bytes")
                     else "-"])
    ctx = b.get("gpu_context_start", {})
    return ["## 12-14. Latency, RAM/VRAM, model size", "",
            "Each model in its own process; CPU %s. GPU state at start: %s; other compute "
            "workloads: %s - %s" % (
                b.get("cpu"), ctx.get("gpu_utilization_and_memory"),
                "; ".join(ctx.get("compute_workloads", [])) or "none",
                "GPU figures are CONTENDED upper bounds." if ctx.get("contended") else
                "uncontended."), "",
            table(["model", "representation", "device", "predict() ms median / p95",
                   "model-only ms (1 window)", "windows/s (batch 256)", "RAM MB",
                   "VRAM MB", "size MB"], rows), "",
            "Random-forest and k-NN single-window latency is dominated by fixed overhead "
            "(the forest's trained `n_jobs=-1` thread pool dispatches 300-800 trees per call; "
            "k-NN computes distances to every stored row) - their model-only and batch columns "
            "show the per-window cost. GPU single-window figures exceed CPU ones for these "
            "small models: kernel launch and transfer dominate, on a GPU shared with other "
            "work.", "",
            "End-to-end latency is dominated by perception (about 115 s per 3.7 s event on the "
            "shared GPU, STROKE_MULTIMODAL_EVALUATION_REPORT.md): every classifier here is "
            "orders of magnitude below that, so deployment cost is decided by memory, "
            "dependencies and maintainability rather than classifier latency.", ""]


def seed_section(res):
    rows = []
    for k, g in res.groups.items():
        if len(g) < 2:
            rows.append([label(k), len(g), "deterministic", "-", "-"])
            continue
        rows.append([label(k), len(g)] + ["%.3f" % np.std(res.stat(k, p), ddof=1)
                                         for p in ("val", "test", "unseen")])
    return ["## 15. Seed variance (sd of macro-F1 over seeds)", "",
            table(["model", "runs", "val sd", "test sd", "unseen sd"], rows), ""]


def source_section(res, sel):
    cv = res.ev.get("cramers_v", {})
    rows = [[p, f3((cv.get(p) or {}).get("V")), (cv.get(p) or {}).get("n"),
             (cv.get(p) or {}).get("status", "")]
            for p in ("corpus", "train", "val", "test", "unseen_video_test")]
    L = ["## 16. Source-wise analysis", "",
         "Cramér's V of class x source dataset, computed with the frozen gate implementation "
         "(`%s`; gate %s). **Source-independent generalisation is NOT claimed**: the gate "
         "fails." % (cv.get("implementation"), cv.get("gate")), "",
         table(["population", "Cramér's V", "n", "note"], rows), ""]
    gen = res.ev.get("generalisation", {})
    rows = []
    for k in res.primary():
        g = gen.get("%s|%s" % k, {})
        bs = g.get("by_source", {})
        hs = g.get("hitter_seen_in_train", {})
        rows.append([label(k)] + [f3((bs.get(s) or {}).get("macro_f1_present_classes"))
                                  for s in ("BFMD", "ShuttleSet")] +
                    [f3((hs.get(s) or {}).get("macro_f1_present_classes")) + " (n %s)" %
                     (hs.get(s) or {}).get("n", 0) for s in ("hitter seen in train",
                                                              "hitter not in train")])
    L += ["Registered (median-seed) models on test + unseen, by source and by whether the "
          "hitter appears in TRAIN:", "",
          table(["model", "BFMD", "ShuttleSet", "hitter seen in train", "hitter not in train"],
                rows), "",
          "ShuttleSet rows are all Low Serve, so a ShuttleSet score measures one class that is "
          "separable by source; it is not evidence of cross-source skill. Per-video, per-match "
          "and per-player tables are in `evaluation.json`.", ""]
    return L


def failure_section(res, sel):
    pairs = collections.Counter()
    for k in res.primary():
        g = sorted(res.groups[k], key=lambda r: r["val"]["macro_f1_present_classes"])
        ev = g[len(g) // 2]["_eval"] or {}
        for part in ("test", "unseen"):
            cm = (ev.get(part) or {}).get("confusion_matrix")
            if not cm:
                continue
            for i in range(9):
                for j in range(9):
                    if i != j and cm[i][j]:
                        pairs[(C.CLASS_NAMES[i], C.CLASS_NAMES[j])] += cm[i][j]
    rows = [[a, b, n] for (a, b), n in pairs.most_common(10)]
    rob = res.ev.get("robustness", {})
    rrows = []
    conds = ["missing_pose", "missing_shuttle", "missing_racket", "partial_player_visibility",
             "occlusion", "noisy_features", "court_degraded_half_frames", "court_unavailable"]
    for k in res.primary():
        r = rob.get("%s|%s" % k)
        if not r:
            continue
        rrows.append([label(k), f3(r["clean"]["macro_f1_present_classes"])] +
                     ["%+.3f" % r[c]["delta_macro_f1"] for c in conds])
    return ["## 17. Failure analysis", "",
            "Most frequent confusions summed over the registered (median-seed) model of every "
            "family, test + unseen:", "", table(["true", "predicted as", "windows"], rows), "",
            "Robustness (test + unseen; Δ macro-F1 vs clean; missing evidence is masked the way "
            "the builder encodes it, never imputed):", "",
            table(["model", "clean"] + conds, rrows), ""]


def ensemble_section(res):
    e = res.ev.get("ensemble")
    if not e or e.get("status") == "NOT_RUN":
        return ["## Ensemble experiment", "", "Not run: %s" % (e or {}).get("why", "pending"), ""]
    rows = []
    for name, v in list(e["strategies"].items()) + [("member: " + m, v) for m, v in
                                                     e["individual"].items()]:
        rows.append([name] + [f3(v[s]["macro_f1_present_classes"])
                              for s in ("val", "test", "unseen")])
    best_member_unseen = max(v["unseen"]["macro_f1_present_classes"]
                             for v in e["individual"].values())
    best_ens_unseen = max(v["unseen"]["macro_f1_present_classes"]
                          for k, v in e["strategies"].items())
    verdict = ("an ensemble beats the best single member on unseen by %.3f" % (
        best_ens_unseen - best_member_unseen)) if best_ens_unseen > best_member_unseen + 0.01 \
        else "no ensemble beats the best single member on unseen by more than 0.01 - it has "
    "not earned its complexity"
    return ["## Ensemble experiment (weights and stacking chosen on VALIDATION only)", "",
            "Members: %s." % ", ".join(e["members"].values()), "",
            table(["strategy", "val macro-F1", "test macro-F1", "unseen macro-F1"], rows), "",
            "Verdict: %s." % verdict, ""]


def gate_section(res):
    rows = [[k, why, "PASS" if res.gate["gates"].get(k) is True else "**FAIL**"]
            for k, why in GT.REQUIRED.items()]
    return ["## 18. Production gate status", "",
            "Phase 5H final status **%s**. `gates.assert_production_ready()` raises "
            "`ProductionDatasetNotReady`; `train_stroke_alternatives.py --mode PRODUCTION` exits "
            "2 before loading data. There is no override flag." % res.gate.get("final_status"),
            "", table(["gate", "meaning", "status"], rows), ""]


def selection_section(res, sel):
    i = sel["info"]
    lead, ind = sel["unseen_leader"], sel["indication"]
    trace = [
        "1. Production dataset gates: **FAIL** -> selection deferred (below is an indication).",
        "2. Leakage: every model used the same split (hash `%s`): 0 videos, 0 matches across "
        "partitions -> all pass." % res.split["split_hash"][:12],
        "3. Unseen-video macro-F1: leader %s, %.3f. Models within %.3f (the larger of %.2f and "
        "twice the leader's seed sd) are treated as tied: %s." % (
            label(lead), i[lead]["unseen_mean"], sel["band"], MIN_BAND,
            ", ".join(label(k) for k in sel["tied_on_unseen"])),
        "4. Per-class recall (worst present class on unseen, mean over seeds): kept within "
        "0.05 of the best: %s." % ", ".join("%s (%s)" % (label(k), f3(i[k]["min_recall"]))
                                           for k in sel["tied_after_recall"]),
        "5-10. Remaining order (seed sd, ECE, CPU latency, RAM, deployment, simplicity): %s." %
        " > ".join(label(k) for k in sel["order"])]
    rob_rows = [[label(k), f3(i[k]["unseen_mean"]), f3(i[k]["test_mean"]),
                 f3(i[k]["min_recall"]),
                 "%.3f" % i[k]["robustness"]["mean_delta"] if i[k]["robustness"] else "-",
                 "%s %+.3f" % (i[k]["robustness"]["worst"], i[k]["robustness"]["worst_delta"])
                 if i[k]["robustness"] else "-",
                 "%+.3f" % i[k]["robustness"]["court_unavailable_delta"]
                 if i[k]["robustness"] else "-"] for k in sel["tied_on_unseen"]]
    trace += ["", "Robustness of the models inside the unseen band (the brief's final rule names "
              "robustness; it is not one of the ten hierarchy steps, so it is reported beside the "
              "ranking rather than folded into it):", "",
              table(["model", "unseen", "test", "worst-class recall", "mean Δ (8 conditions)",
                     "worst condition", "Δ court unavailable"], rob_rows)]
    if ind and i[ind]["robustness"]:
        most_court = min((k for k in sel["tied_on_unseen"] if i[k]["robustness"]),
                         key=lambda k: i[k]["robustness"]["court_unavailable_delta"])
        shared = shared_tournament(res)
        if most_court == ind and shared:
            trace += ["", "**Caveat (an inference the data cannot settle):** the indicated model "
                      "is the one in the band that depends most on court-space features (Δ %+.3f "
                      "when they are removed), and the unseen video `%s` is from the same "
                      "tournament as the training video `%s` - the same venue and, very likely, "
                      "the same broadcast camera set-up. Part of its unseen lead may be venue "
                      "familiarity rather than generalisation; only unseen venues in the final "
                      "split can separate the two." % (
                          i[ind]["robustness"]["court_unavailable_delta"], shared[0],
                          shared[1])]
    return ["## 19-21. Recommended model, reasons, rejected alternatives", "",
            "**Model selection is deferred** - the production gates have not passed.", "",
            "EXPERIMENTAL indication from the section 25 hierarchy: **%s**." % (
                label(ind) if ind else "none"), ""] + trace + [
        "",
        "Validation alone would have chosen %s (%.3f): the hierarchy does not use it, and on "
        "unseen that model scores %.3f." % (
            label(sel["validation_leader"]), i[sel["validation_leader"]]["val_mean"],
            i[sel["validation_leader"]]["unseen_mean"]),
        "",
        "Why every other model is not indicated: it falls outside the unseen band, or loses a "
        "later criterion within it - the ordered list above is the complete reason. LightGBM "
        "was not evaluated (NOT_AVAILABLE). The VLM tracks are isolated experiments and are "
        "never eligible.", "",
        "**This indication is weak by construction**: unseen is ONE video (240 windows), test "
        "is three; High Serve is never evaluated; Low Serve is single-source. The official "
        "choice must be re-made on the final corpus and frozen split.", ""]


def risks_section(res, sel):
    return ["## 22. Remaining risks", "",
            "- The held-out evidence is tiny (1 unseen video, 3 test videos); rankings inside "
            "the unseen band can change with one more video.",
            "- Every class is single-source (Cramér's V %s): models may learn source cues; the "
            "BFMD-only columns are the only within-source evidence." % f3(
                (res.ev.get("cramers_v", {}).get("corpus") or {}).get("V")),
            "- High Serve (3 train, 0 held-out) and Flick Serve (3 unseen) cannot be assessed.",
            "- Heavy-tailed measured builder values (wrist accel up to 1.4e7) are bounded by "
            "asinh in dense / neural models and are irrelevant to trees; their physical validity "
            "is a perception question.",
            "- The racket stream (MULTIMODAL_SUMMARY, multimodal Transformer) is unvalidated "
            "detector output.",
            "- joblib model files are pickles: integrity is checked by sha256, but artifacts must "
            "only ever come from this project.",
            "- Timing figures were taken while the Phase 5F rebuild and a local VLM shared the "
            "GPU.", ""]


def selection_report(res, sel):
    L = header("Stroke production model selection", "Written for the project owner.")
    L += ["## Result", "", "**Model selection is deferred.**", "",
          "The production dataset gates have not passed, so no model is selected, registered "
          "under `models/stroke_classifier/production/`, or described as production-ready.", ""]
    L += gate_section(res) + selection_section(res, sel)
    L += ["## What happens when the gates pass", "",
          "1. Rebuild the canonical corpus from the final Phase 5 features; freeze the grouped "
          "split (`split.json` with version, fingerprint, video/match ids, rule).",
          "2. `train_stroke_alternatives.py --mode PRODUCTION --corpus <final> --split <frozen>` "
          "(retrains every family from scratch) and the neural models via "
          "`train_stroke_multimodal.py --mode PRODUCTION`.",
          "3. `evaluate_stroke_alternatives.py`, `benchmark_stroke_models.py`, "
          "`run_fewshot_study.py`, then this script: the same hierarchy, now binding.",
          "4. Register the selected artifact under `models/stroke_classifier/production/` "
          "(immutable).", ""]
    return "\n".join(L) + "\n"


def classical_report(res, sel):
    L = header("Stroke classical model report", "Written for engineers.")
    L += data_facts(res)
    L += ["## Representations", "",
          table(["id", "columns", "modality condition", "definition"],
                [[R.RAW, len(R.names(R.RAW)), R.MODALITY_CONDITION[R.RAW],
                  "[31,104] flattened, t-15..t+15 x feature; NaN = masked"],
                 [R.STATS, len(R.names(R.STATS)), R.MODALITY_CONDITION[R.STATS],
                  "per feature over measured frames: mean, std, min, max, first, last, "
                  "pre-contact mean, contact, post-contact mean, slope, range + measured fraction"],
                 [R.MULTI, len(R.names(R.MULTI)), R.MODALITY_CONDITION[R.MULTI],
                  "TEMPORAL_STATISTICS + the same statistics of racket box x5 and shuttle "
                  "detector confidence"]]), "",
          "Missing evidence: NaN in the representation; trees route it natively; dense models "
          "use 0 in normalised space plus a missingness indicator - the neural [x*m, m] "
          "encoding.", "",
          "## Search (seed %s, validation macro-F1)" % (res.search[0]["seed"] if res.search
                                                       else "-"), ""]
    by = collections.defaultdict(list)
    for s in res.search:
        by[(s["model_type"], s["representation"])].append(s)
    for k, rows in by.items():
        best = max(rows, key=lambda r: r["val_macro_f1"])
        L += ["**%s, %s**" % (NICE.get(k[0], k[0]), k[1]), "",
              table(["#", "configuration", "val macro-F1", "fit s", "notes"],
                    [[r["candidate"], json.dumps(r["params"], sort_keys=True),
                      ("**%s**" if r is best else "%s") % f3(r["val_macro_f1"]),
                      "%.1f" % r["fit_seconds"],
                      json.dumps(r.get("fit_info") or {})[:80]] for r in rows]), ""]
    L += ["LightGBM: **%s** - %s." % (res.lgb.get("status"), "; ".join(res.lgb.get("reasons",
                                                                                 []))), ""]
    rows = []
    for k, g in res.groups.items():
        if "artifact" not in g[0]:
            continue
        rows.append([NICE.get(k[0], k[0]), k[1], len(g), ms(res.stat(k, "val")),
                     ms(res.stat(k, "test")), ms(res.stat(k, "unseen")),
                     ms([r["unseen_bfmd"].get("macro_f1_present_classes") for r in g])])
    L += ["## Selected configurations, all seeds", "",
          table(["model", "representation", "runs", "val", "test", "unseen",
                 "unseen (BFMD)"], rows), ""]
    ex = res.ev.get("explainability", {})
    L += ["## Explainability (VALIDATION population)", ""]
    for key, e in ex.items():
        mt, rep = key.split("|")
        if "permutation_importance_by_group" not in e:
            continue
        L += ["**%s, %s** (val macro-F1 %s)" % (NICE.get(mt, mt), rep, f3(e["val_macro_f1"])),
              ""]
        rows = [[g, "%.3f ± %.3f" % (v["macro_f1_drop_mean"], v["macro_f1_drop_sd"]),
                 ", ".join("%s %.2f" % (c, d) for c, d in sorted(
                     v["per_class_recall_drop"].items(), key=lambda x: -x[1])[:3])]
                for g, v in sorted(e["permutation_importance_by_group"].items(),
                                   key=lambda x: -x[1]["macro_f1_drop_mean"])]
        L += [table(["feature group (permuted)", "macro-F1 drop", "largest per-class recall "
                     "drops"], rows), ""]
        if e.get("top_features"):
            L += ["Top impurity/gain features: " + ", ".join(
                "`%s` %.4f" % (n, v) for n, v in e["top_features"][:10]), ""]
        abl = e.get("ablations", {})
        if abl:
            L += ["Temporal / modality ablation Δ macro-F1: " + ", ".join(
                "%s %+.3f" % (c, v["delta_macro_f1"]) for c, v in abl.items()), ""]
    knn = [s for s in res.search if s["model_type"] == "knn" and s.get("fit_info")]
    if knn:
        L += ["## k-NN cost", "", "Brute-force k-NN stores every training row: %s. Query cost "
              "and memory grow linearly with the corpus; it is a diagnostic baseline." %
              knn[0]["fit_info"].get("query_cost"), ""]
    return "\n".join(L) + "\n"


def fewshot_report(res):
    L = header("Stroke few-shot report", "Written for engineers deciding whether few-shot "
               "learning can help rare classes.")
    fs = res.fewshot
    if not fs:
        return "\n".join(L + ["Not run yet."]) + "\n"
    L += ["**This study does not bypass the production gates and does not show that few-shot "
          "learning solves insufficient production coverage.** High Serve has %d TRAIN windows "
          "and 0 held-out windows: no method can be evaluated on it." %
          fs["train_counts"]["High Serve"], "",
          "Encoder: the prototype model (%s; %s). Support sets: N TRAIN windows per class, "
          "%d seeded draws per N, without replacement (a class with fewer than N TRAIN windows "
          "contributes all it has). Queries: validation, test, unseen - never support." % (
              json.dumps(fs["params"]), fs["params_from"], fs["draws"]), "",
          "Held-out windows per class: " + "; ".join(
              "%s: %s" % (p, ", ".join("%s %d" % kv for kv in v.items() if kv[1]))
              for p, v in fs["held_out_counts"].items()), ""]
    for var in ("ALL_CLASS", "NOVEL_CLASS"):
        runs = [v for v in fs["runs"].values() if v["variant"] == var]
        if not runs:
            continue
        rows = []
        ref = ("encoder's TRAIN prototypes - High/Flick Serve have NO prototype"
               if var == "NOVEL_CLASS" else "all TRAIN windows (reference)")
        for n in [str(s) for s in fs["shots"]] + ["full"]:
            row = [n if n != "full" else ref]
            for p in ("val", "test", "unseen"):
                if n == "full":
                    v = [r["full_train_prototypes"][p]["macro_f1_present_classes"]
                         for r in runs]
                    row.append(ms(v))
                else:
                    means = [r["fewshot"][n]["aggregate"][p]["macro_f1_mean"] for r in runs]
                    sds = [r["fewshot"][n]["aggregate"][p]["macro_f1_sd_over_support_draws"]
                           for r in runs]
                    row.append("%s (draw sd %.3f)" % (ms(means), np.mean(sds)))
            if n != "full":
                conf = np.mean([r["fewshot"][n]["aggregate"]["unseen"]["mean_confidence"]
                                for r in runs])
                fl = [r["fewshot"][n]["aggregate"]["unseen"]["per_class_recall_mean"].get(
                    "Flick Serve") for r in runs]
                row += ["%.3f" % conf, ms([x for x in fl if x is not None])]
            else:
                row += ["-", ms([r["full_train_prototypes"]["unseen"]["per_class_recall"].get(
                    "Flick Serve") for r in runs])]
            rows.append(row)
        L += ["## %s encoder (%d seeds)" % (var, len(runs)), "",
              ("High Serve and Flick Serve were EXCLUDED from encoder training; their "
               "prototypes come only from the N-shot support." if var == "NOVEL_CLASS" else
               "Encoder trained on every TRAIN class; only the prototypes are rebuilt."), "",
              table(["N-shot", "val macro-F1", "test macro-F1", "unseen macro-F1",
                     "unseen mean confidence", "Flick Serve recall (3 unseen windows)"], rows),
              ""]
    L += ["Reading: macro-F1 is mean ± sd over encoder seeds; 'draw sd' is the support-set "
          "sensitivity (sd over draws, averaged over seeds). Flick Serve recall rests on 3 "
          "windows from one video and is not a stable estimate.", ""]
    return "\n".join(L) + "\n"


def vlm_report(res):
    L = header("Stroke VLM report", "Written for engineers and reviewers; an isolated "
               "EXPERIMENTAL track.")
    s = res.vlm
    if not s:
        return "\n".join(L + ["Not run yet."]) + "\n"
    if s.get("status") == "NOT_RUN":
        return "\n".join(L + ["**NOT_RUN**: %s" % s["model"].get("why")]) + "\n"
    L += ["**Isolated from production.** The VLM module (`src/stroke_alternatives/vlm.py`) is "
          "never imported by the inference path (a test enforces it). It may assist research, "
          "annotation and difficult-example review; it is not a classifier candidate. "
          "Production use would need its own gate (deterministic version, availability, "
          "privacy, latency, cost, reproducibility, calibration, exact-label compliance, "
          "offline fallback).", "",
          table(["field", "value"], [
              ["model", "%s (digest %s, %s, %s)" % (s["model"]["name"], s["model"]["digest"][:12],
                                                    (s["model"].get("details") or {}).get(
                                                        "parameter_size"),
                                                    (s["model"].get("details") or {}).get(
                                                        "quantization_level"))],
              ["endpoint", s["model"]["endpoint"] + " - no external API was called"],
              ["licence", "Apache-2.0 (Ollama model card)"],
              ["prompt versions", ", ".join(s["prompt_versions"].values())],
              ["input representation", "per track (below): a 3x2 grid of 6 frames at "
                                       "offsets -12, -6, -2, 0, +3, +9"],
              ["reasoning", "%s; budget %d tokens; only the final answer is parsed" % (
                  s.get("reasoning_mode"), s.get("token_budget", 0))],
              ["decoding", s.get("decoding", "")],
              ["queries", "%s (%s)" % (s.get("query_population"), ", ".join(
                  "%s %d" % kv for kv in s.get("query_class_counts", {}).items() if kv[1]))],
              ["few-shot support", "one TRAIN window per class: %s" % ", ".join(
                  "%s row %s" % kv for kv in s.get("support_rows", {}).items())],
              ["cost", s.get("cost")]]), ""]
    for t, info in ((s.get("runs") or {}).items()):
        m = vlm_metrics(res.vlm_rows.get(t))
        head = "## %s - %s, %d queries, context %s" % (
            track_name(t), info["input_representation"], info["queries"],
            info.get("num_ctx") or "server default")
        if info.get("outcome"):
            L += [head, "", "**%s**" % info["outcome"], ""]
            continue
        if not m:
            L += [head, "", "not run", ""]
            continue
        L += [head, "",
              "Parse status: %s. Accuracy over all queries (a non-VALID answer counts as wrong) "
              "%s; accuracy among VALID answers %s; macro-F1 %s. Latency median %s s, p95 "
              "%s s per query (local GPU, shared). Answers that ran out of the %d-token "
              "reasoning budget before stating a label: %d." % (
                  ", ".join("%s %d" % kv for kv in m["status_counts"].items()),
                  f3(m["accuracy_all"]), f3(m["accuracy_valid_only"]), f3(m["macro_f1"]),
                  f1(m["latency_median_s"]), f1(m["latency_p95_s"]),
                  s.get("token_budget", 0), sum(1 for r in res.vlm_rows.get(t)
                                                if r.get("done_reason") == "length")), "",
              "Predicted-label distribution: " + ", ".join(
                  "%s %d" % kv for kv in sorted(m["predicted_distribution"].items(),
                                                key=lambda x: -x[1])), "",
              "Per-class recall: " + ", ".join("%s %.2f" % kv for kv in
                                               m["per_class_recall"].items()), ""]
        cmp = vlm_comparison(res, m["rows"], t)
        if cmp:
            L += ["Every other model on these SAME %d windows:" % m["n"], "",
                  table(["model", "macro-F1", "accuracy"], cmp), ""]
    return "\n".join(L) + "\n"


def vlm_comparison(res, rows_q, track):
    if not rows_q:
        return []
    from src.stroke_multimodal import metrics as MT
    out = []
    y = np.array([res_y(res, q) for q in rows_q])
    for k in res.primary():
        g = sorted(res.groups[k], key=lambda r: r["val"]["macro_f1_present_classes"])
        r = g[len(g) // 2]
        z = np.load(os.path.join(ROOT, r.get("eval_dir") or r["run_dir"], "scores.npz"))
        pos = {}
        for part in ("test", "unseen"):
            for jj, row in enumerate(z["%s_index" % part]):
                pos[int(row)] = (part, jj)
        S = np.stack([z[pos[q][0]][pos[q][1]] for q in rows_q])
        rep = MT.classification_report(y, MT.softmax(S, r["temperature"]["temperature"]))
        out.append([label(k), f3(rep["macro_f1_present_classes"]), f3(rep["accuracy"])])
    m = vlm_metrics(res.vlm_rows.get(track))
    if m:
        out.append(["**%s**" % track_name(track), f3(m["macro_f1"]), f3(m["accuracy_all"])])
    return out


_Y = {}


def res_y(res, row):
    if "y" not in _Y:
        _Y["y"] = np.load(os.path.join(ROOT, "outputs", "stroke_multimodal",
                                       "corpus_phase5e.npz"))["class_id"]
    return int(_Y["y"][row])


def protected_paths_evidence(prot):
    """Three independent checks - git cannot attest untracked files, so it is not the only one."""
    out = []
    tracked = subprocess.run(["git", "-C", ROOT, "ls-files", "--"] + prot, capture_output=True,
                             text=True).stdout.split()
    mod = subprocess.run(["git", "-C", ROOT, "status", "--porcelain", "--"] + tracked,
                         capture_output=True, text=True).stdout.strip() if tracked else ""
    out.append("git-tracked (%s): %s" % (", ".join(tracked) or "none", "unmodified"
                                         if not mod else "MODIFIED: " + "; ".join(
                                             mod.splitlines())))
    untracked = [x for x in prot if not any(t == x or t.startswith(x + "/") for t in tracked)]
    out.append("not tracked by git, so git cannot attest them: %s" % ", ".join(untracked))
    def newer_than(ref):
        t0 = os.path.getmtime(os.path.join(ROOT, ref))
        hits = []
        for x in prot:
            full = os.path.join(ROOT, x)
            files = [full] if os.path.isfile(full) else [os.path.join(d, f) for d, _, fs in
                                                          os.walk(full) if "__pycache__" not in d
                                                          for f in fs]
            hits += [os.path.relpath(f, ROOT).replace(os.sep, "/") for f in files
                     if os.path.getmtime(f) > t0]
        return datetime.datetime.fromtimestamp(t0).strftime("%Y-%m-%d %H:%M"), hits
    t_alt, n_alt = newer_than("src/stroke_alternatives/__init__.py")
    t_mm, n_mm = newer_than("src/stroke_multimodal/__init__.py")
    out.append("modified since THIS alternative-model work began (%s): %s" % (
        t_alt, ", ".join(n_alt) or "none"))
    out.append("modified since the multimodal classifier work began (%s): %s%s" % (
        t_mm, ", ".join(n_mm) or "none",
        " - written by that work itself (gates.py was created there and later given the "
        "computed feature-freshness gate)" if n_mm and all(h.startswith(
            "src/stroke_multimodal/") for h in n_mm) else ""))
    rec = None
    for x in jl(os.path.join(EXP, "registered.jsonl")):
        f = os.path.join(ROOT, x["artifact"], "pipeline_fingerprint.json")
        if os.path.exists(f):
            rec = J(f)
            break
    if rec:
        cur = _FP()["files_sha256"]
        keys = ("feature_builder", "court_frame", "stroke_inference_adapters")
        same = [k for k in keys if rec["files_sha256"].get(k) == cur.get(k)]
        out.append("builder files hashed into the pipeline fingerprint (%s): %d of %d identical "
                   "to the fingerprint recorded at training time" % (", ".join(keys), len(same),
                                                                       len(keys)))
    return out


def audit_report(res):
    import importlib.metadata as md
    L = header("Stroke alternative models - audit", "Written for engineers and the project "
               "owner (environment, dependencies, contracts).")

    def ver(p):
        try:
            return md.version(p)
        except md.PackageNotFoundError:
            return None
    deps = [["scikit-learn", ver("scikit-learn"), "BSD-3-Clause", ".venv313 (pre-existing)",
             "random forest, SVMs, k-NN, stacking", "yes if a scikit-learn model is selected"],
            ["xgboost", "3.4.1", "Apache-2.0", "NOT in .venv313. Installed there once after a "
             "pip dry run showed no other package change, but it broke existing behaviour: "
             "`streamlit_app/services/stroke_model_training_service.py` treats XGBoost as "
             "optional and its never-exercised XGBoost branch failed on string labels (14 new "
             "failures in `src/tests/test_stroke_model_training.py`). Reverted - `pip freeze` "
             "identical to before. The benchmark imports an isolated copy from "
             "`outputs/stroke_alternatives/vendor/xgboost-3.4.1/` (git-ignored), lazily, only "
             "when an XGBoost model is built or loaded",
             "gradient-boosted trees (benchmark only)",
             "only if XGBoost is selected - and then the training service's XGBoost branch must "
             "be fixed before XGBoost can enter the production environment"],
            ["lightgbm", ver("lightgbm"), "MIT (upstream)", "not installed",
             "gradient-boosted trees", "NOT_AVAILABLE: no explicit project approval"],
            ["joblib", ver("joblib"), "BSD-3-Clause", ".venv313 (pre-existing)",
             "scikit-learn model files", "with any scikit-learn model"],
            ["torch", ver("torch"), "BSD-3-Clause", ".venv313 (pre-existing)",
             "prototype + neural models", "if a torch model is selected"],
            ["Ollama + qwen3-vl:8b", "server 0.34.4 / digest 901cae732162", "MIT / Apache-2.0",
             "local service (pre-existing)", "isolated VLM experiment", "no - never production"],
            ["onnx / onnxruntime", None, "-", "not installed", "-",
             "not installed by this task (brief section 32)"]]
    prot = ["src/stroke", "src/stroke_temporal", "src/components/rally_segmentation.py",
            "src/components/contact_detection.py",
            "streamlit_app/services/stroke_annotation_service.py",
            "configs/stroke_multimodal/class_mapping.json", "src/stroke_multimodal/gates.py"]
    contract = protected_paths_evidence(prot)
    L += ["## Environment", "",
          "Python %s, torch %s, scikit-learn %s, xgboost 3.4.1 (isolated copy, not in the "
          "venv), RTX 3060 12 GB, i7-13700K." % (
              sys.version.split()[0], ver("torch"), ver("scikit-learn")), "",
          "## Dependencies (brief section 32)", "",
          table(["package", "version", "licence", "environment", "purpose",
                 "required for production"], deps), "",
          "## Contracts kept", "",
          "- Protected paths (%s):" % ", ".join("`%s`" % x for x in prot)] + [
              "    - %s" % line for line in contract] + [
          "- Every model consumes the canonical corpus built by "
          "`src/stroke_multimodal/input_adapter.py` from the unchanged [31,104] builder; no "
          "pose/shuttle/court feature is recomputed.",
          "- One split for every model (hash `%s`) - the same one the neural models were "
          "trained on (verified for every neural run)." % res.split["split_hash"][:16],
          "- Class mapping: `configs/stroke_multimodal/class_mapping.json` (frozen order); "
          "every artifact stores its hash and loading refuses a different one.",
          "- Production gates: `src/stroke_multimodal/gates.py`, not changed by this work; "
          "PRODUCTION mode calls `assert_production_ready()` before loading anything.", ""]
    L += data_facts(res)
    L += ["## Files", "",
          "`src/stroke_alternatives/` (dataset, representations, classical, rf, xgboost_model, "
          "lightgbm_model, svm, knn, prototype, fewshot, robustness, metrics, calibration, "
          "inference, registry, vlm), `scripts/` (train_stroke_alternatives, "
          "evaluate_stroke_alternatives, benchmark_stroke_models, run_fewshot_study, "
          "run_vlm_stroke_experiment, select_stroke_production_model), "
          "`configs/stroke_alternatives/*.yaml`, `tests/test_stroke_alternatives.py`.", ""]
    return "\n".join(L) + "\n"


def main():
    res = Results()
    if not res.groups:
        raise SystemExit("no benchmark runs found - run train_stroke_alternatives.py first")
    sel = select(res)
    docs = {"STROKE_ALTERNATIVE_MODELS_AUDIT.md": audit_report(res),
            "STROKE_CLASSICAL_MODEL_REPORT.md": classical_report(res, sel),
            "STROKE_FEWSHOT_REPORT.md": fewshot_report(res),
            "STROKE_VLM_REPORT.md": vlm_report(res),
            "STROKE_MODEL_BAKEOFF_REPORT.md": bakeoff_report(res, sel),
            "STROKE_PRODUCTION_MODEL_SELECTION.md": selection_report(res, sel)}
    os.makedirs(REPORTS, exist_ok=True)
    for f, text in docs.items():
        with open(os.path.join(REPORTS, f), "w", encoding="utf-8") as fh:
            fh.write(text)
    summary = {"deferred": sel["deferred"], "gate_failures": res.gate["failures"],
               "indication": label(sel["indication"]) if sel["indication"] else None,
               "unseen_leader": label(sel["unseen_leader"]),
               "validation_leader": label(sel["validation_leader"]),
               "band": sel["band"], "tied_on_unseen": [label(k) for k in sel["tied_on_unseen"]],
               "order": [label(k) for k in sel["order"]],
               "info": {label(k): v for k, v in sel["info"].items()}}
    with open(os.path.join(EXP, "selection.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1, default=str)
    print(json.dumps({k: summary[k] for k in ("deferred", "indication", "unseen_leader",
                                              "validation_leader", "order")}, indent=1))


if __name__ == "__main__":
    main()
