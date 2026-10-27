"""
Robustness, generalisation, explainability, source dependence and the ensemble experiment for
every REGISTERED model (classical and neural), behind the common interface.

    .venv313/Scripts/python.exe scripts/evaluate_stroke_alternatives.py [--mode EXPERIMENTAL]

Population rules: robustness and generalisation are measured on test + unseen; every choice that
could be tuned (ensemble weights, stacking) uses VALIDATION only; permutation and temporal /
modality ablations (explainability) run on VALIDATION so test and unseen stay read-once.
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import os
import sys

import numpy as np
import torch

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, fingerprint as FP        # noqa: E402
from src.stroke_multimodal.encoders import RobustNormaliser              # noqa: E402
from src.stroke_alternatives import dataset as DS, registry as REG      # noqa: E402
from src.stroke_alternatives import representations as R, robustness as RB  # noqa: E402
from src.stroke_alternatives import metrics as M, calibration as CAL    # noqa: E402

OUT = os.path.join(ROOT, "outputs", "stroke_alternatives")
CORPUS = os.path.join(ROOT, "outputs", "stroke_multimodal", "corpus_phase5e.npz")
GROUPS = {"pose": lambda n: n.startswith("pose."), "joints": lambda n: n.startswith("joint."),
          "player": lambda n: n.startswith("player."), "shuttle": lambda n: n.startswith(
              "shuttle."), "interaction": lambda n: n.startswith("interaction."),
          "opponent": lambda n: n.startswith("opponent."),
          "context": lambda n: n.startswith("context.")}
ENSEMBLE = ("mlp", "tcn", "xgboost", "prototype")


def jl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8")] if os.path.exists(p) else []


class Scorer:
    """Probabilities from canonical arrays for one registered model (temperature applied)."""

    def __init__(self, path, fp):
        self.pred = REG.load(path, allow_experimental=True, current_fingerprint=fp)
        self.rec = self.pred.record
        self.T = float(self.rec.get("temperature") or 1.0)
        self.neural = self.rec.get("family") == "neural"

    def scores(self, arrays, evidence):
        if self.neural:
            clf = self.pred.clf
            dev = clf.dev
            b = {k: torch.as_tensor(v, device=dev) for k, v in arrays.items()}
            b = {k: (v.bool() if k.endswith("mask") else v.float()) for k, v in b.items()}
            b["modality_available"] = torch.as_tensor(RB.availability(evidence), device=dev)
            out = []
            with torch.no_grad():
                for s in range(0, len(evidence), 256):
                    out.append(clf.net({k: v[s:s + 256] for k, v in b.items()})["logits"]
                               .float().cpu().numpy())
            return np.concatenate(out)
        X = R.build(arrays, self.pred.model.representation)
        return self.pred.model.scores(X)

    def probs(self, arrays, evidence):
        return CAL.probabilities(self.scores(arrays, evidence), self.T)


def subset(arrays, ix):
    return {k: v[ix] for k, v in arrays.items()}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", default=C.MODE_EXPERIMENTAL)
    a = ap.parse_args()
    out_dir = os.path.join(OUT, a.mode.lower())
    data = DS.Data(CORPUS, a.mode)
    fp = FP.compute()
    reg = jl(os.path.join(out_dir, "registered.jsonl"))
    if not reg:
        raise SystemExit("nothing registered yet - run train_stroke_alternatives.py first")
    corp, idx, y = data.corpus, data.idx, data.y
    rows, arrays = corp.rows, corp.arrays
    ev_all = corp.evidence
    held = np.concatenate([idx["test"], idx["unseen_video_test"]])
    va = idx["val"]
    scorers = {"%s|%s" % (r["model_type"], r["representation"]): Scorer(os.path.join(
        ROOT, r["artifact"]), fp) for r in reg}
    res = {"population": {"robustness": "test + unseen_video_test (%d windows)" % len(held),
                          "explainability": "validation (%d windows)" % len(va)},
           "models": {k: {"artifact": s.rec["model_id"], "temperature": s.T}
                      for k, s in scorers.items()}}

    # ---------------------------------------------------------------- robustness
    tr_X = arrays["engineered_features"][idx["train"]]
    tr_M = arrays["engineered_mask"][idx["train"]]
    rn = RobustNormaliser(C.N_FEATURES).fit(torch.as_tensor(tr_X).float(),
                                             torch.as_tensor(tr_M).bool())
    scale = rn.scale.numpy()
    A0, E0 = subset(arrays, held), [ev_all[i] for i in held]
    yh = y[held]
    rob = collections.defaultdict(dict)
    clean = {}
    for k, s in scorers.items():
        clean[k] = M.summary(M.classification_report(yh, s.probs(A0, E0)))
        rob[k]["clean"] = clean[k]
    for cond in RB.CONDITIONS:
        Ac, Ec = RB.apply(A0, E0, cond, seed=20261003, robust_scale=scale)
        for k, s in scorers.items():
            r = M.summary(M.classification_report(yh, s.probs(Ac, Ec)))
            r["delta_macro_f1"] = (r["macro_f1_present_classes"] or 0) - \
                (clean[k]["macro_f1_present_classes"] or 0)
            rob[k][cond] = r
        print("robustness %s done" % cond, flush=True)
    res["robustness"] = rob

    # ---------------------------------------------------------------- generalisation groups
    train_players = {p for i in idx["train"] for p in (rows[i].get("players") or [])}
    train_matches = {rows[i]["match"] for i in idx["train"]}
    gen = {}
    for k, s in scorers.items():
        pr = s.probs(A0, E0)
        g = {"by_source": M.grouped(yh, pr, [rows[i]["dataset"] for i in held]),
             "by_video": M.grouped(yh, pr, [rows[i]["video"][:12] for i in held]),
             "by_match": M.grouped(yh, pr, [rows[i]["match"] for i in held]),
             "by_player": M.grouped(yh, pr, [rows[i].get("hitter") for i in held]),
             "by_partition": M.grouped(yh, pr, ["test" if i in set(idx["test"]) else
                                                "unseen_video_test" for i in held]),
             "hitter_seen_in_train": M.grouped(yh, pr, [
                 "hitter seen in train" if rows[i].get("hitter") in train_players else
                 "hitter not in train" for i in held]),
             "match_seen_in_train": M.grouped(yh, pr, [
                 "match in train" if rows[i]["match"] in train_matches else "unseen match"
                 for i in held])}
        gen[k] = g
    res["generalisation"] = gen

    # ---------------------------------------------------------------- source dependence
    res["cramers_v"] = {"corpus": M.cramers_v(y, [r["dataset"] for r in rows]),
                        **{p: M.cramers_v(y[ix], [rows[i]["dataset"] for i in ix])
                           for p, ix in idx.items()},
                        "implementation": "scripts/phase5f_audit.cramers_v (frozen gate)",
                        "gate": "V < 0.5"}

    # ---------------------------------------------------------------- explainability (VAL)
    Av, Ev = subset(arrays, va), [ev_all[i] for i in va]
    yv = y[va]
    names = C.feature_schema()["names"]
    expl = {}
    rng = np.random.default_rng(20261003)
    for k, s in scorers.items():
        base = M.classification_report(yv, s.probs(Av, Ev))
        e = {"val_macro_f1": base["macro_f1_present_classes"], "ablations": {}}
        for cond in list(RB.TEMPORAL) + ["missing_pose", "missing_shuttle", "missing_racket",
                                         "court_unavailable"]:
            Ac, Ec = RB.apply(Av, Ev, cond, seed=1, robust_scale=scale)
            r = M.classification_report(yv, s.probs(Ac, Ec))
            e["ablations"][cond] = {
                "delta_macro_f1": r["macro_f1_present_classes"] - base["macro_f1_present_classes"],
                "per_class_recall_delta": {c: r["per_class"][c]["recall"] -
                                           base["per_class"][c]["recall"]
                                           for c in C.CLASS_NAMES
                                           if base["per_class"][c]["support"]}}
        if not s.neural:
            mdl = s.pred.model
            rep = mdl.representation
            Xv = R.build(Av, rep)
            col_feat = [c.split(":")[-1] if rep == R.RAW else c.split(":")[0]
                        for c in R.names(rep)]
            perm = {}
            for gname, pred in GROUPS.items():
                cols = [j for j, f in enumerate(col_feat) if pred(f)]
                if not cols:
                    continue
                drops, cls = [], collections.defaultdict(list)
                for rep_i in range(3):
                    Xp = Xv.copy()
                    Xp[:, cols] = Xv[rng.permutation(len(Xv))][:, cols]
                    r = M.classification_report(yv, CAL.probabilities(mdl.scores(Xp), s.T))
                    drops.append(base["macro_f1_present_classes"] - r["macro_f1_present_classes"])
                    for c in C.CLASS_NAMES:
                        if base["per_class"][c]["support"]:
                            cls[c].append(base["per_class"][c]["recall"] -
                                          r["per_class"][c]["recall"])
                perm[gname] = {"macro_f1_drop_mean": float(np.mean(drops)),
                               "macro_f1_drop_sd": float(np.std(drops)),
                               "per_class_recall_drop": {c: float(np.mean(v))
                                                         for c, v in cls.items()}}
            e["permutation_importance_by_group"] = perm
            if hasattr(mdl, "feature_importance"):
                imp = mdl.feature_importance()
                n_in = len(R.names(rep))
                imp = imp[:n_in]
                order = np.argsort(-imp)[:20]
                e["top_features"] = [[R.names(rep)[j], float(imp[j])] for j in order]
                e["importance_by_group"] = {g: float(sum(imp[j] for j, f in enumerate(col_feat)
                                                         if pred(f)))
                                            for g, pred in GROUPS.items()}
            if mdl.model_type == "prototype":
                e["prototype_cosine_similarity"] = np.round(mdl.prototype_similarity(),
                                                            3).tolist()
                e["prototype_counts"] = mdl.net.proto_count.tolist()
        expl[k] = e
        print("explain %s done" % k, flush=True)
    res["explainability"] = expl

    # ---------------------------------------------------------------- ensemble (VAL-selected)
    res["ensemble"] = ensemble(out_dir, data)
    with open(os.path.join(out_dir, "evaluation.json"), "w", encoding="utf-8") as fh:
        json.dump(res, fh, indent=1, default=str)
    print("wrote", os.path.join(out_dir, "evaluation.json"))


def member_probs(out_dir, data, model_type, reg):
    """Saved val/test/unseen scores of the registered (median-seed) model, temperature applied."""
    r = [x for x in reg if x["model_type"] == model_type]
    if not r:
        return None
    if model_type in REG.NEURAL:
        runs = [x for x in jl(os.path.join(out_dir, "neural.jsonl")) if x["model_type"] ==
                model_type and x["seed"] == r[0]["seed"]][0]
        z = np.load(os.path.join(ROOT, runs["eval_dir"], "scores.npz"))
        T = runs["temperature"]["temperature"]
        rep = REG.NEURAL_REPRESENTATION
    else:
        cands = [x for x in r if R.MODALITY_CONDITION.get(x["representation"]) ==
                 "ENGINEERED_104"]
        allruns = jl(os.path.join(out_dir, "runs.jsonl"))
        best = max(cands, key=lambda x: [y for y in allruns if y["model_type"] == model_type and
                                         y["representation"] == x["representation"] and
                                         y["seed"] == x["seed"]][0]["val"][
            "macro_f1_present_classes"])
        run = [y for y in allruns if y["model_type"] == model_type and
               y["representation"] == best["representation"] and y["seed"] == best["seed"]][0]
        z = np.load(os.path.join(ROOT, run["run_dir"], "scores.npz"))
        T = run["temperature"]["temperature"]
        rep = best["representation"]
    return {"label": "%s (%s)" % (model_type, rep),
            **{s: CAL.probabilities(z[s], T) for s in ("val", "test", "unseen")}}


def ensemble(out_dir, data):
    reg = jl(os.path.join(out_dir, "registered.jsonl"))
    mem = {m: member_probs(out_dir, data, m, reg) for m in ENSEMBLE}
    mem = {m: v for m, v in mem.items() if v is not None}
    if len(mem) < 2:
        return {"status": "NOT_RUN", "why": "fewer than 2 members registered"}
    y = {s: data.y[data.idx[p]] for s, p in (("val", "val"), ("test", "test"),
                                              ("unseen", "unseen_video_test"))}
    names = list(mem)

    def evaluate(P):
        return {s: M.summary(M.classification_report(y[s], P[s])) for s in P}
    out = {"members": {m: mem[m]["label"] for m in names}, "strategies": {}}
    avg = {s: np.mean([mem[m][s] for m in names], 0) for s in ("val", "test", "unseen")}
    out["strategies"]["probability_average"] = evaluate(avg)
    grid = [w for w in itertools.product(np.arange(0, 1.01, 0.1), repeat=len(names))
            if abs(sum(w) - 1) < 1e-9]
    best_w, best = None, -1
    for w in grid:
        pv = sum(wi * mem[m]["val"] for wi, m in zip(w, names))
        f = M.classification_report(y["val"], pv)["macro_f1_present_classes"]
        if f > best:
            best, best_w = f, w
    wavg = {s: sum(wi * mem[m][s] for wi, m in zip(best_w, names))
            for s in ("val", "test", "unseen")}
    out["strategies"]["weighted_average_val_selected"] = dict(
        evaluate(wavg), weights={m: round(float(w), 2) for m, w in zip(names, best_w)},
        selected_on="validation macro-F1 (grid step 0.1)")
    vote = {}
    for s in ("val", "test", "unseen"):
        V = np.zeros_like(avg[s])
        for m in names:
            V[np.arange(len(V)), mem[m][s].argmax(1)] += 1
        V = V + 1e-3 * avg[s]                          # ties -> highest mean probability
        vote[s] = V / V.sum(1, keepdims=True)
    out["strategies"]["majority_vote"] = evaluate(vote)
    from sklearn.linear_model import LogisticRegression
    Zv = np.log(np.concatenate([mem[m]["val"] for m in names], 1) + 1e-6)
    lr = LogisticRegression(C=1.0, max_iter=2000)
    lr.fit(Zv, y["val"])
    stk = {}
    for s in ("val", "test", "unseen"):
        Z = np.log(np.concatenate([mem[m][s] for m in names], 1) + 1e-6)
        stk[s] = np.zeros((len(Z), C.N_CLASSES))
        stk[s][:, lr.classes_] = lr.predict_proba(Z)
    out["strategies"]["stacking_logreg_on_val"] = dict(
        evaluate(stk), note="meta-model fitted on VALIDATION predictions; its validation "
                            "score is in-sample and is not comparable")
    out["individual"] = {m: evaluate({s: mem[m][s] for s in ("val", "test", "unseen")})
                         for m in names}
    return out


if __name__ == "__main__":
    main()
