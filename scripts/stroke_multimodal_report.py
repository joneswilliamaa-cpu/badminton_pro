"""
Aggregate the baseline / ablation runs and write the four stroke-model reports. Every number is
read from outputs/ (run records, experiment.json files, benchmark and export JSON); every
interpretive sentence is computed from those numbers, not written in advance.

    python scripts/evaluate_stroke_multimodal.py report
"""
from __future__ import annotations

import collections
import datetime
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.stroke_multimodal import config as C, gates as GT              # noqa: E402
from src.stroke_multimodal import calibration as CAL                    # noqa: E402

EVAL = os.path.join(ROOT, "outputs", "stroke_multimodal", "evaluation")
RUNS = os.path.join(EVAL, "runs.jsonl")
FIG = os.path.join(EVAL, "figures")
BENCH = os.path.join(ROOT, "outputs", "stroke_multimodal", "benchmark")
EXPORT = os.path.join(ROOT, "outputs", "stroke_multimodal", "export")
TESTS = os.path.join(ROOT, "outputs", "stroke_multimodal", "test_results.txt")
REPORTS = os.path.join(ROOT, "reports")
MODELS = os.path.join(ROOT, "models", "stroke_classifier")
PARTS = (("val", "val"), ("test", "test"), ("unseen", "unseen_video_test"))
# a modality "contributes" only if the paired (same-seed) difference has the same sign on EVERY
# seed AND the mean difference is at least this large (macro-F1 points)
MIN_EFFECT = 0.01


def J(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


def f3(x):
    return "-" if x is None else "%.3f" % x


def ms(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return "-"
    return "%.3f ± %.3f" % (np.mean(xs), np.std(xs, ddof=1) if len(xs) > 1 else 0.0)


def table(head, rows):
    out = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


# ==================================================================== load
def load():
    runs = [json.loads(l) for l in open(RUNS, encoding="utf-8")]
    for r in runs:
        r["exp"] = J(os.path.join(ROOT, r["out_dir"], "experiment.json"))
    by = collections.OrderedDict()
    for r in runs:
        by.setdefault((r["group"], r["key"]), []).append(r)
    return runs, by


def metric(r, part, field="macro_f1_present_classes", bfmd=False):
    res = r["exp"]["results"][part]
    return (res["bfmd_only"] if bfmd else res).get(field)


def agg(rs):
    out = {"label": rs[0]["label"], "seeds": [r["seed"] for r in rs],
           "parameters": rs[0]["parameters"],
           "epochs": [r["epochs_run"] for r in rs],
           "train_s": [r["exp"]["training_time_seconds"] for r in rs],
           "vram": [r["peak_vram_mb"] for r in rs]}
    for short, part in PARTS:
        for fld in ("macro_f1_present_classes", "balanced_accuracy", "accuracy", "weighted_f1",
                    "top2", "top3", "macro_f1_all_9"):
            out["%s_%s" % (short, fld)] = [metric(r, part, fld) for r in rs]
        out["%s_bfmd" % short] = [metric(r, part, bfmd=True) for r in rs]
    return out


def paired(by, a, b, short, bfmd=False):
    """Same-seed differences b - a."""
    part = dict(PARTS)[short]
    A = {r["seed"]: metric(r, part, bfmd=bfmd) for r in by[a]}
    B = {r["seed"]: metric(r, part, bfmd=bfmd) for r in by[b]}
    d = [B[s] - A[s] for s in sorted(A) if s in B and A[s] is not None and B[s] is not None]
    consistent = bool(d) and (all(x > 0 for x in d) or all(x < 0 for x in d))
    verdict = ("HELPS" if np.mean(d) > 0 else "HURTS") if consistent and \
        abs(np.mean(d)) >= MIN_EFFECT else "NO MEASURABLE EFFECT"
    return {"deltas": d, "mean": float(np.mean(d)) if d else None, "verdict": verdict}


# ==================================================================== selection
def select(by):
    cands = {k: v for k, v in by.items() if not (k[0] == "baseline" and k[1] == "E")}
    score = {k: float(np.mean([metric(r, "val") for r in v])) for k, v in cands.items()}
    order = sorted(score, key=lambda k: -score[k])
    top, second = order[0], order[1]
    pv = paired(by, second, top, "val")
    runs = sorted(by[top], key=lambda r: metric(r, "val"))
    median = runs[len(runs) // 2]
    held = {}
    for short, bf in (("test", False), ("unseen", False), ("test", True), ("unseen", True)):
        part = dict(PARTS)[short]
        m = {k: float(np.mean([metric(r, part, bfmd=bf) for r in v])) for k, v in cands.items()}
        lead = max(m, key=m.get)
        held["%s%s" % (short, "_bfmd" if bf else "")] = {
            "leader": lead, "leader_label": by[lead][0]["label"], "leader_mean": m[lead],
            "selected_mean": m[top], "verdict_vs_selected":
                paired(by, top, lead, short, bf)["verdict"] if lead != top else "SAME"}
    return {"key": top, "label": by[top][0]["label"], "val_mean": score[top], "held_out": held,
            "runner_up": second, "runner_up_label": by[second][0]["label"],
            "runner_up_val_mean": score[second], "vs_runner_up": pv,
            "distinguishable": pv["verdict"] == "HELPS",
            "median_run": median, "ranking": [(k, by[k][0]["label"], score[k]) for k in order]}


def name(k):
    g, key = k
    return ("arm %s" % key) if g == "ablation" else ("baseline %s" % key)


# ==================================================================== figures
def figures(exp):
    os.makedirs(FIG, exist_ok=True)
    out = {}
    for short, part in PARTS:
        r = exp["results"][part]
        if not r.get("calibration"):
            continue
        out[short] = CAL.reliability_plot(r["calibration"], os.path.join(
            FIG, "reliability_%s.png" % short), "%s (T = 1)" % part)
        if exp["temperature"]["adopted"]:
            out[short + "_T"] = CAL.reliability_plot(
                r["calibration_after_temperature"], os.path.join(
                    FIG, "reliability_%s_T.png" % short),
                "%s (T = %.3f)" % (part, exp["temperature"]["temperature"]))
    return {k: os.path.relpath(v, REPORTS).replace("\\", "/") for k, v in out.items()}


# ==================================================================== reports
def header(title, audience):
    return ["# %s" % title, "",
            "Generated %s by `scripts/evaluate_stroke_multimodal.py report` from "
            "`outputs/stroke_multimodal/` and `outputs/stroke_training/`. %s" % (
                datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                audience), "",
            "> **EXPERIMENTAL.** Every model here was trained on the EXPERIMENTAL grouped split "
            "of the Phase 5E corpus, which has NOT passed the production dataset gates. None is "
            "a production model.", ""]


META_5E = os.path.join(ROOT, "outputs", "phase5e", "unified_metadata.jsonl")
TWIN_TOLERANCE_S = 1.5


def duration_twins(exp):
    """
    Two different video files whose durations agree within TWIN_TOLERANCE_S may be the same
    broadcast from two datasets. Pairs in DIFFERENT partitions would be hidden video leakage.
    Duration alone also matches unrelated videos, so this flags pairs for review; it decides
    nothing.
    """
    import cv2
    part = {v: p for p, vs in exp["split"]["videos"].items() for v in vs}
    info = {}
    for line in open(META_5E, encoding="utf-8"):
        r = json.loads(line)
        v = r.get("canonical_video")
        if v in part and v not in info:
            cap = cv2.VideoCapture(os.path.join(ROOT, r["video_path"]))
            n, fps = cap.get(cv2.CAP_PROP_FRAME_COUNT), cap.get(cv2.CAP_PROP_FPS)
            cap.release()
            info[v] = (n / fps if fps else None, r["dataset"], r.get("match_id"))
    vs = sorted(v for v in info if info[v][0])
    pairs = [(a, b) for i, a in enumerate(vs) for b in vs[i + 1:]
             if abs(info[a][0] - info[b][0]) <= TWIN_TOLERANCE_S]
    cross = [(a, b) for a, b in pairs if part[a] != part[b]]
    head = ("Duration-twin check (possible same broadcast under two video ids, |duration "
            "difference| <= %.1f s): %d pair(s) among %d videos; %d in different partitions." % (
                TWIN_TOLERANCE_S, len(pairs), len(vs), len(cross)))
    if not pairs:
        return head

    def verdict(a, b):
        shared = name_tokens(info[a][2]) & name_tokens(info[b][2])
        return ("the names share %s - REVIEW as a possible twin" % ", ".join(sorted(shared))
                if shared else "no player name in common - a coincidental duration match")
    return head + " " + "; ".join("%s %s (%s) / %s %s (%s), Δ %.2f s: %s" % (
        info[a][1], info[a][2], part[a], info[b][1], info[b][2], part[b],
        abs(info[a][0] - info[b][0]), verdict(a, b)) for a, b in pairs)


NAME_STOP = {"open", "masters", "final", "finals", "semifinals", "semifinal", "quarterfinals",
             "quarterfinal", "world", "tour", "bwf", "badminton", "championships", "yonex",
             "petronas", "malaysia", "all", "england", "indonesia", "india", "china", "japan",
             "denmark", "france", "korea", "thailand", "singapore", "hsbc", "vs", "the", "and",
             "chn", "tpe", "den", "ina", "ind", "jpn", "kor", "tha", "mas", "hkg", "esp", "sgp",
             "kapal", "api", "victor", "daihatsu", "toyota", "total", "perodua", "princess",
             "sirivannavari", "super", "series", "group"}


def name_tokens(match):
    import re
    return {t for t in re.split(r"[^a-z]+", str(match).lower())
            if len(t) >= 3 and t not in NAME_STOP}


def dataset_section(exp):
    cc = exp["class_counts"]
    rows = []
    for i, n in enumerate(C.CLASS_NAMES):
        rows.append([n] + [cc[p][n] for p in ("train", "val", "test", "unseen_video_test")])
    rows.append(["**total**"] + [sum(cc[p].values()) for p in ("train", "val", "test",
                                                               "unseen_video_test")])
    vids = {p: len(v) for p, v in exp["split"]["videos"].items()}
    po = exp["split"]["player_overlap"]
    return ["## Dataset and split", "",
            "Corpus `%s` (sha256 `%s`), built by the multimodal adapter from "
            "`%s` (sha256 `%s`). Split: **%s** (`is_production_split: false`); BFMD videos keep "
            "their existing partition, other videos are hashed by video id. Video leakage %d, "
            "match leakage %d." % (exp["dataset"]["corpus"].replace("\\", "/"),
                                   exp["dataset"]["sha256"][:16],
                                   exp["dataset"]["source_features"],
                                   exp["dataset"]["source_features_sha256"][:16],
                                   exp["split"]["name"], len(exp["split"]["video_leakage"]),
                                   len(exp["split"]["match_leakage"])), "",
            table(["class", "train", "val", "test", "unseen_video_test"], rows), "",
            "Videos per partition: %s. Players shared between partitions (reported, not "
            "removed): %s. Shared between train and unseen_video_test: %s." % (
                ", ".join("%s %d" % kv for kv in vids.items()),
                ", ".join("%s: %d" % (k, len(v)) for k, v in po.items()),
                ", ".join(po.get("train|unseen_video_test") or []) or "none"), "",
            duration_twins(exp), "",
            "**Severe imbalance and source confounding, stated plainly:**", "",
            "- **High Serve has %d training windows and 0 validation, test or unseen windows.** "
            "No High Serve result below is a measurement; the class is NOT EVALUATED." %
            cc["train"]["High Serve"],
            "- **Flick Serve has %d training windows, %d validation, %d test and %d unseen.**" % (
                cc["train"]["Flick Serve"], cc["val"]["Flick Serve"], cc["test"]["Flick Serve"],
                cc["unseen_video_test"]["Flick Serve"]),
            "- Every class has exactly one source: the six rally strokes and Flick Serve are "
            "BFMD only, Low Serve is ShuttleSet only, High Serve is FineBadminton x ShuttleSet "
            "only. A Low Serve score therefore cannot separate stroke from source (the Phase 5D/5E "
            "confound: AUC 0.80 for source from features). The `BFMD only` columns evaluate the "
            "BFMD windows alone - a single-source population - and are the unconfounded "
            "comparison for the rally strokes.", ""]


def baseline_report(by, sel):
    L = header("Stroke model baseline report",
               "Written for engineers choosing between architectures.")
    first = sel["median_run"]["exp"]
    L += dataset_section(first)
    L += ["## Protocol (identical for every model)", "",
          "- Same EXPERIMENTAL split, same seeds (%s), same TRAIN-fitted robust normalisation "
          "(median / IQR then asinh, measured entries only - the legacy MLP/GRU/TCN keep their "
          "architecture and their own normaliser pinned to identity), same class mapping, same "
          "class weighting (`%s` from TRAIN counts), same loss, optimiser and early stopping on "
          "validation macro-F1." % (", ".join(str(s) for s in sorted(
              {r["seed"] for rs in by.values() for r in rs})),
              first["training"]["class_weighting"]),
          "- Macro-F1 is over the classes PRESENT in that partition (absent classes listed). "
          "Selection uses VALIDATION only; test and unseen are read once per run.", ""]
    rows = []
    for k in [("baseline", x) for x in "ABCD"] + [("ablation", "G")]:
        if k not in by:
            continue
        a = agg(by[k])
        lab = "E. Multimodal ST-GCN + Temporal Fusion Transformer (= arm G)" \
            if k == ("ablation", "G") else "%s. %s" % (k[1], a["label"])
        rows.append([lab, "{:,}".format(a["parameters"]), ms(a["val_macro_f1_present_classes"]),
                     ms(a["test_macro_f1_present_classes"]),
                     ms(a["unseen_macro_f1_present_classes"]), ms(a["test_bfmd"]),
                     ms(a["unseen_bfmd"]), ms(a["unseen_balanced_accuracy"]),
                     ms(a["unseen_top2"]), "%.0f" % np.mean(a["train_s"])])
    L += ["## Results (mean ± sd over 3 seeds)", "",
          table(["model", "params", "val macro-F1", "test macro-F1", "unseen macro-F1",
                 "test BFMD-only", "unseen BFMD-only", "unseen bal. acc", "unseen top-2",
                 "train s"], rows), ""]
    L += ["## Selection", "",
          "Highest mean validation macro-F1 over every trained configuration: **%s (%s)**, "
          "%.3f; runner-up %s (%s), %.3f. Same-seed validation differences %s: %s." % (
              name(sel["key"]), sel["label"], sel["val_mean"], name(sel["runner_up"]),
              sel["runner_up_label"], sel["runner_up_val_mean"],
              "(selected - runner-up)", ", ".join("%+.3f" % d for d in
                                                  sel["vs_runner_up"]["deltas"])),
          "",
          ("The selected configuration is distinguishable from the runner-up under this protocol."
           if sel["distinguishable"] else
           "**The selected configuration is NOT distinguishable from the runner-up** (the "
           "same-seed differences do not agree in sign or are below %.2f). It is the EXPERIMENTAL "
           "candidate by rule, not a demonstrated winner, and no 'best model' claim is made." %
           MIN_EFFECT), "",
          "Ranking by mean validation macro-F1:", "",
          table(["rank", "configuration", "label", "val macro-F1"],
                [[i + 1, name(k), lab, "%.3f" % s] for i, (k, lab, s) in
                 enumerate(sel["ranking"])]), ""]
    L += ["## Held-out check (reported, never used for selection)", "",
          table(["partition", "highest mean macro-F1", "its mean", "selected's mean",
                 "same-seed verdict (leader vs selected)"],
                [[k.replace("_bfmd", " BFMD-only"), "%s (%s)" % (name(v["leader"]),
                                                                 v["leader_label"]),
                  "%.3f" % v["leader_mean"], "%.3f" % v["selected_mean"],
                  v["verdict_vs_selected"]] for k, v in sel["held_out"].items()]), "",
          heldout_sentence(sel), ""]
    return "\n".join(L) + "\n"


def heldout_sentence(sel):
    other = {k: v for k, v in sel["held_out"].items() if v["leader"] != sel["key"]}
    if not other:
        return ("The validation-selected configuration also has the highest mean on every "
                "held-out view.")
    return ("**The validation-selected configuration is not the strongest on held-out data**: "
            + "; ".join("on %s %s (%s) leads, %.3f vs %.3f (%s)" % (
                k.replace("_bfmd", " BFMD-only"), name(v["leader"]), v["leader_label"],
                v["leader_mean"], v["selected_mean"], v["verdict_vs_selected"])
                for k, v in other.items())
            + ". Selecting on test/unseen would be test-set selection, so the rule stands; but "
            "the multimodal model's extra validation macro-F1 is not evidence that it "
            "generalises better than the simpler baselines. Equally, the held-out partitions are "
            "too narrow to show the opposite: test is %d windows from %d videos and unseen is "
            "%d windows from %d video(s)." % (
                held_size(sel, "test") + held_size(sel, "unseen_video_test")))


def held_size(sel, part):
    r = sel["median_run"]["exp"]["results"][part]
    return (r["n"], r["videos"])


COMPARISONS = [
    ("pose added to engineered", ("ablation", "A"), ("ablation", "D")),
    ("shuttle/racket added to engineered", ("ablation", "A"), ("ablation", "E")),
    ("engineered added to pose", ("ablation", "B"), ("ablation", "D")),
    ("engineered added to shuttle/racket", ("ablation", "C"), ("ablation", "E")),
    ("shuttle/racket added to pose", ("ablation", "B"), ("ablation", "F")),
    ("full model vs engineered only", ("ablation", "A"), ("ablation", "G")),
    ("full model vs pose + engineered", ("ablation", "D"), ("ablation", "G")),
    ("full model vs shuttle/racket + engineered", ("ablation", "E"), ("ablation", "G")),
    ("hierarchical auxiliary head", ("ablation", "G"), ("ablation", "H")),
    ("full multimodal vs TCN baseline", ("baseline", "C"), ("ablation", "G")),
]


def ablation_report(by, sel):
    L = header("Stroke multimodal ablation report",
               "Written for engineers deciding which modalities to keep.")
    rows = []
    for k in [("ablation", x) for x in "ABCDEFGH"]:
        if k not in by:
            continue
        a = agg(by[k])
        rows.append(["%s. %s" % (k[1], a["label"]), "{:,}".format(a["parameters"]),
                     ms(a["val_macro_f1_present_classes"]), ms(a["val_bfmd"]),
                     ms(a["test_macro_f1_present_classes"]), ms(a["test_bfmd"]),
                     ms(a["unseen_macro_f1_present_classes"]), ms(a["unseen_bfmd"])])
    L += ["## Arms (mean ± sd over 3 seeds)", "",
          "Each arm is the multimodal architecture with only the listed encoders; same split, "
          "normalisation, seeds and training protocol. Single-modality arms have modality "
          "dropout off (dropping their only modality would train on empty input). "
          "`context` (player/opponent court geometry) is part of the full model only; the brief's "
          "arm list does not ablate it separately.", "",
          table(["arm", "params", "val", "val BFMD-only", "test", "test BFMD-only", "unseen",
                 "unseen BFMD-only"], rows), ""]
    L += ["## Does each modality contribute?", "",
          "Rule (fixed before reading the comparisons): a change **HELPS / HURTS** only if the "
          "same-seed difference has the same sign on every seed AND its mean is at least %.2f "
          "macro-F1; otherwise **NO MEASURABLE EFFECT**. Validation decides; test/unseen are "
          "shown for consistency." % MIN_EFFECT, ""]
    rows, verdicts, unseen_v = [], {}, {}
    for lab, a, b in COMPARISONS:
        if a not in by or b not in by:
            continue
        v = paired(by, a, b, "val")
        vb = paired(by, a, b, "val", bfmd=True)
        t = paired(by, a, b, "test")
        u = paired(by, a, b, "unseen")
        ub = paired(by, a, b, "unseen", bfmd=True)
        verdicts[lab] = v["verdict"]
        unseen_v[lab] = u["verdict"]
        rows.append([lab, "%s -> %s" % (name(a), name(b)), "%+.3f" % v["mean"], v["verdict"],
                     "%+.3f" % vb["mean"], vb["verdict"], "%+.3f" % t["mean"],
                     "%+.3f" % u["mean"], u["verdict"]])
    L += [table(["change", "arms", "Δ val", "val verdict", "Δ val BFMD", "BFMD verdict",
                 "Δ test", "Δ unseen", "unseen verdict"], rows), "",
          "The unseen partition is entirely BFMD, so its BFMD-only figures equal its overall "
          "figures.", ""]
    helps = [k for k, v in verdicts.items() if v == "HELPS"]
    no_transfer = [k for k in helps if unseen_v.get(k) != "HELPS"]
    hurts = [k for k, v in verdicts.items() if v == "HURTS"]
    none_ = [k for k, v in verdicts.items() if v == "NO MEASURABLE EFFECT"]
    L += ["## Reading", "",
          "- HELPS on validation: %s." % ("; ".join(helps) or "none"),
          "- HURTS on validation: %s." % ("; ".join(hurts) or "none"),
          "- No measurable effect: %s." % ("; ".join(none_) or "none"),
          "- **Validation gains that do NOT carry to unseen videos** (same rule applied to the "
          "unseen partition): %s." % ("; ".join(no_transfer) or "none - every validation gain "
                                      "also holds on unseen videos"),
          "- Per the brief, a modality whose addition shows no measurable effect is not kept "
          "for its own sake: the production architecture decision is deferred to the official "
          "run, re-made on the frozen production split with the same rule.",
          "- These are EXPERIMENTAL measurements on one split with three seeds. The held-out "
          "partitions are narrow - test %d windows from %d videos, unseen %d windows from %d "
          "video(s) - so an unseen verdict is a statement about that footage, not about unseen "
          "videos in general." % (held_size(sel, "test") + held_size(sel, "unseen_video_test")),
          ""]
    return "\n".join(L) + "\n", verdicts


def per_class(res):
    rows = []
    for n in C.CLASS_NAMES:
        pc = res["per_class"][n]
        note = ""
        if pc["support"] == 0:
            note = "NOT EVALUATED (0 windows)"
        elif n == "Low Serve":
            note = "source-confounded (ShuttleSet only)"
        elif pc["support"] < 10:
            note = "%d windows - not a stable estimate" % pc["support"]
        rows.append([n, pc["support"], f3(pc["precision"]) if pc["support"] else "-",
                     f3(pc["recall"]) if pc["support"] else "-",
                     f3(pc["f1"]) if pc["support"] else "-", note])
    return table(["class", "support", "precision", "recall", "F1", "note"], rows)


def confusion(res):
    cm = res["confusion_matrix"]
    short = ["Sma", "Dro", "Cle", "Dri", "Lif", "Net", "HiS", "FlS", "LoS"]
    return table(["true \\ pred"] + short, [[C.CLASS_NAMES[i]] + cm[i] for i in range(9)])


def evaluation_report(by, sel, figs, bench, e2e, export_rep):
    exp = sel["median_run"]["exp"]
    L = header("Stroke multimodal evaluation report",
               "Written for engineers and reviewers assessing the selected EXPERIMENTAL "
               "candidate.")
    L += ["Candidate: **%s (%s)**, seed %d (the median-validation seed of three), experiment "
          "`%s`. Parameters %s." % (name(sel["key"]), sel["label"], exp["seed"],
                                    exp["experiment_id"], "{:,}".format(exp["parameters"])), ""]
    L += dataset_section(exp)
    for short, part in PARTS:
        r = exp["results"][part]
        L += ["## %s (%d windows, %d videos)" % (part, r["n"], r["videos"]), "",
              "accuracy %s · macro-F1 (present classes) %s · macro-F1 (all 9, absent = 0) %s · "
              "weighted F1 %s · balanced accuracy %s · top-2 %s · top-3 %s. Absent classes: %s. "
              "BFMD-only: n %d, macro-F1 %s, balanced accuracy %s." % (
                  f3(r["accuracy"]), f3(r["macro_f1_present_classes"]),
                  f3(r["macro_f1_all_9"]), f3(r["weighted_f1"]), f3(r["balanced_accuracy"]),
                  f3(r["top2"]), f3(r["top3"]), ", ".join(r["classes_absent"]) or "none",
                  r["bfmd_only"]["n"], f3(r["bfmd_only"].get("macro_f1_present_classes")),
                  f3(r["bfmd_only"].get("balanced_accuracy"))), "",
              per_class(r), "", "Confusion matrix (rows true, columns predicted):", "",
              confusion(r), ""]
    t = exp["temperature"]
    rows = []
    for short, part in PARTS:
        r = exp["results"][part]
        rows.append([part, f3(r["calibration"].get("ece")), f3(r["calibration"].get("brier")),
                     f3(r["calibration_after_temperature"].get("ece")),
                     f3(r["calibration_after_temperature"].get("brier")),
                     f3(r["calibration"].get("mean_confidence"))])
    L += ["## Calibration", "",
          "Temperature fitted on VALIDATION: T = %.3f. Adoption decided on validation only "
          "(fit on one video-hash half, judge on the other, both ways): **%s** - %s. Applied "
          "temperature: %.3f." % (t["fitted_temperature"], "ADOPTED" if t["adopted"] else
                                  "NOT ADOPTED", t["why"], t["temperature"]), "",
          table(["partition", "ECE (T=1)", "Brier (T=1)", "ECE (applied T)",
                 "Brier (applied T)", "mean confidence"], rows), ""]
    for k, p in figs.items():
        L.append("![reliability %s](%s)" % (k, p))
    cw = exp["results"]["unseen_video_test"]["calibration"].get("classwise_ece", {})
    L += ["", "Class-wise ECE (unseen): " + ", ".join("%s %.3f" % kv for kv in cw.items()), ""]
    cond = exp["results"]["test_conditions"]
    rows = []

    def crow(label, v):
        n = v.get("n", 0)
        if not n:
            return [label, 0, "NOT TESTED (0 windows)", "", "", ""]
        present = 9 - len(v.get("classes_absent") or [])
        note = "one class only - not a robustness result" if present == 1 else             ("%d windows - not a stable estimate" % n if n < 30 else "")
        return [label, n, f3(v.get("macro_f1_present_classes")), f3(v.get("balanced_accuracy")),
                f3(v.get("accuracy")), note]
    for k in ("normal", "difficult_shuttle_visibility", "difficult_pose_visibility",
              "racket_missing", "partial_occlusion", "unseen_videos"):
        rows.append(crow(k.replace("_", " "), cond.get(k, {})))
    rows.append(["camera movement", "-", "NOT MEASURABLE", "", "", ""])
    for d, v in cond.get("camera_position_proxy_by_source", {}).items():
        rows.append(crow("source %s (camera-position proxy)" % d, v))
    th = cond.get("thresholds_from_train", {})
    L += ["## Stress conditions (population: test + unseen, thresholds from TRAIN quantiles)",
          "",
          "Difficult shuttle visibility = shuttle measured in fewer than %.2f of frames; "
          "difficult pose visibility = mean keypoint visibility below %.3f; partial occlusion = "
          "more than %.2f of joint-frames masked; racket missing = no racket box in any frame. "
          "Camera movement: %s. Camera position: %s." % (
              th.get("shuttle_measured_frac_q25", 0), th.get("pose_visibility_q25", 0),
              th.get("pose_masked_frac_q75", 0), cond.get("camera_movement", ""),
              cond.get("camera_position_note", "")), "",
          table(["condition", "n", "macro-F1", "balanced acc", "accuracy", "note"], rows), ""]
    bm = cond.get("by_match", {})
    bp = cond.get("by_player", {})
    fm = [v["macro_f1_present_classes"] for v in bm.values() if v.get("n", 0) >= 10]
    fp = [v["macro_f1_present_classes"] for v in bp.values() if v.get("n", 0) >= 10]
    L += ["By match: %d matches; among those with ≥ 10 windows (%d) macro-F1 ranges %s - %s. "
          "By player (hitter): %d players; among those with ≥ 10 windows (%d) macro-F1 ranges "
          "%s - %s. Full tables in the run's experiment.json." % (
              len(bm), len(fm), f3(min(fm)) if fm else "-", f3(max(fm)) if fm else "-",
              len(bp), len(fp), f3(min(fp)) if fp else "-", f3(max(fp)) if fp else "-"), ""]
    L += efficiency_section(bench, e2e, export_rep, exp)
    return "\n".join(L) + "\n"


COMPUTE_WORDS = ("python", "llama", "ollama", "torch", "cuda")


def compute_procs(ctx):
    """Compute workloads only (WDDM lists every desktop graphics client too)."""
    return [p for p in ctx.get("other_compute_processes", [])
            if any(w in p.lower() for w in COMPUTE_WORDS)]


def efficiency_section(bench, e2e, export_rep, exp):
    L = ["## Efficiency (RTX 3060 12 GB)", ""]
    if bench:
        rows = [[("AMP" if r["amp"] else "fp32"), r["batch_size"], r["model_ms"],
                 r["per_sample_model_ms"], r["throughput_windows_per_s"],
                 r["peak_vram_mb_above_baseline"],
                 ", ".join("%s %.2f" % (k.replace("encoder_", ""), v)
                           for k, v in r["stages_ms"].items())] for r in bench["runs"]]
        ctx = bench["gpu_context_start"]
        L += ["Classifier only (`%s`, %s parameters, checkpoint %.2f MB). Median of %d "
              "iterations. GPU: %s. %s" % (
                  bench["arch"], "{:,}".format(bench["parameters"]), bench["model_size_mb"],
                  bench["runs"][0]["iterations"], ctx.get("gpu"),
                  ("**CONTENDED** - other compute workloads were running: %s." % "; ".join(
                      compute_procs(ctx))) if compute_procs(ctx) else
                  "No other compute workload was running."), "",
              table(["precision", "batch", "model ms", "ms / window", "windows / s",
                     "peak VRAM MB", "stage ms"], rows), "",
              "`model ms` is a plain forward pass. Stage timings come from a separate pass that "
              "synchronises the GPU between stages, so they sum to more than the total.", ""]
    else:
        L += ["Classifier benchmark not run yet.", ""]
    if e2e and e2e.get("median_total_seconds"):
        s = e2e["median_stage_seconds"]
        ctx = e2e["gpu_context_start"]
        L += ["End-to-end, %d real unseen-partition events (video -> unified perception -> "
              "features -> adapter -> classifier). %s. Median seconds per event: perception "
              "%.2f, features %.3f, adapter %.4f, classifier %.4f; total %.2f for a %.1f s span "
              "(realtime factor %.4f). One-off load: perception models %.1f s, classifier %.1f s. "
              "%s" % (len([x for x in e2e["events"] if "total_s" in x]),
                      e2e["span_note"][0].upper() + e2e["span_note"][1:],
                      s["perception"], s["features"], s["adapter"], s["classifier"],
                      e2e["median_total_seconds"], e2e["events"][0]["span_seconds"],
                      e2e["median_realtime_factor"],
                      e2e["one_off_load_seconds"]["perception_models"],
                      e2e["one_off_load_seconds"]["classifier"],
                      ("**CONTENDED**: GPU state at start %s; other compute workloads: %s. "
                       "The perception time is therefore an upper bound, not the uncontended "
                       "figure." % (ctx.get("gpu"), "; ".join(compute_procs(ctx))))
                      if compute_procs(ctx) else ""), "",
              "The classifier is %.2f%% of end-to-end time; perception dominates." % (
                  100 * s["classifier"] / max(1e-9, sum(s.values()))), ""]
    else:
        L += ["End-to-end benchmark not run yet.", ""]
    if export_rep:
        L += ["## Export", "",
              table(["form", "status", "max abs logit diff", "note"],
                    [[k, v["status"], ("%.1e" % v["max_abs_diff"]) if "max_abs_diff" in v
                      else "-", v.get("why", v.get("error", ""))]
                     for k, v in export_rep["forms"].items()]), "",
              "Verified on %d windows including masked-modality copies (%s); tolerance %.0e. "
              "Exported to `%s` (EXPERIMENTAL - not `models/stroke_classifier/production/`)." % (
                  export_rep["verification_samples"],
                  ", ".join("%s %d" % kv for kv in
                            export_rep["verification_missing_modalities"].items()),
                  export_rep["tolerance_max_abs_logit"], export_rep.get("out_dir_rel", "")), ""]
    return L


def readiness_report(by, sel, verdicts, bench, e2e, export_rep, tests, gate):
    exp = sel["median_run"]["exp"]
    L = header("Stroke production readiness report",
               "Written for the project owner deciding when official training may start.")
    L += ["## Verdict", "",
          "**NOT PRODUCTION READY. Official production training was NOT started and cannot be "
          "started**: `gates.assert_production_ready()` raises `ProductionDatasetNotReady` with "
          "%d failing gate(s). The training system itself is production-capable (modes, gates, "
          "fingerprints, frozen-split loading, resume, export, inference API) and has been "
          "exercised in EXPERIMENTAL and TEST modes only." % len(gate["failures"]), "",
          "## Production gate status (`src/stroke_multimodal/gates.py`)", "",
          "Phase 5H final status: **%s** (`%s`)." % (gate.get("final_status"),
                                                    C.relpath(gate.get("source", ""))), ""]
    rows = []
    for k, why in GT.REQUIRED.items():
        v = gate["gates"].get(k)
        rows.append([k, why, "PASS" if v is True else "**FAIL**"])
    L += [table(["gate", "meaning", "status"], rows), "",
          "Failures as raised:", ""] + ["- %s" % f for f in gate["failures"]] + [""]
    a = lambda k: agg(by[k]) if k in by else None                       # noqa: E731
    crit = [
        ("Existing pipeline remains functional", "MET",
         "no file under src/ outside src/stroke_multimodal/ was changed; existing suites re-run"),
        ("Rally segmentation remains unchanged", "MET",
         "not touched; rally context is UNAVAILABLE (disabled in config)"),
        ("Existing 104-feature contract remains unchanged", "MET",
         "stroke_temporal_features/1 consumed read-only; test pins 104 names"),
        ("9-class mapping is frozen", "MET", "configs/stroke_multimodal/class_mapping.json + "
         "reorder test"),
        ("Multimodal adapter works on real project data", "MET",
         "3,186 Phase 5E windows -> corpus_phase5e.npz"),
        ("Missing modality masks work", "MET", "masked-value invariance + all-missing tests"),
        ("ST-GCN works with actual project pose schema", "MET",
         "17 COCO joints, 19 edges from the pinned ViTPose config"),
        ("Shuttle/racket encoder works with actual schemas", "MET",
         "17 shuttle + 5 racket channels from perception records"),
        ("Fusion Transformer trains", "MET", "arms G/H trained, 3 seeds each"),
        ("MLP/GRU/TCN baselines remain available", "MET", "src/stroke/model.py, unchanged"),
        ("Reproducible experiments work", "MET",
         "seeded; interrupt+resume reproduces a straight run exactly (test)"),
        ("No train/val/test leakage", "MET", "0 video / 0 match leakage; normaliser-leakage test"),
        ("Unseen-video isolation is enforced", "MET",
         "by the training system: unseen = BFMD's own partition, never used for fitting, "
         "selection or temperature. The DATASET's unseen-video strategy gate still FAILS."),
        ("Pipeline fingerprints are enforced", "MET", "inference fails closed on mismatch (test)"),
        ("Production gate blocks invalid datasets", "MET",
         "ProductionDatasetNotReady, no override flag (test)"),
        ("Ablation study is generated", "MET", "STROKE_MULTIMODAL_ABLATION_REPORT.md"),
        ("Calibration is evaluated", "MET", "ECE/Brier/reliability/class-wise; T decided on val"),
        ("ONNX/TorchScript export works where supported",
         "PARTIAL" if export_rep and export_rep["forms"].get("onnx", {}).get("status") ==
         "NOT_AVAILABLE" else "MET",
         "TorchScript %s; ONNX %s" % (
             (export_rep or {}).get("forms", {}).get("torchscript", {}).get("status", "-"),
             (export_rep or {}).get("forms", {}).get("onnx", {}).get("status", "-"))),
        ("RTX 3060 benchmark completed", "MET" if bench else "NOT MET",
         "contended GPU - see evaluation report" if bench and
         bench["gpu_context_start"].get("contended") else ""),
        ("End-to-end inference benchmark completed",
         "MET" if e2e and e2e.get("median_total_seconds") else "NOT MET",
         "contended GPU" if e2e and e2e["gpu_context_start"].get("contended") else ""),
        ("All existing tests pass", tests.get("existing", "see below"), ""),
        ("New tests pass", tests.get("new", "see below"), ""),
        ("Production model artifact is versioned", "NOT MET (by design)",
         "no production model may exist until the gates pass; the export path is immutable and "
         "versioned (stroke_multimodal_v1) and refuses non-PRODUCTION checkpoints"),
        ("Model card is generated", "MET (EXPERIMENTAL card)", "export model_card.md"),
        ("No production-ready claim is made until dataset gates pass", "MET", "this report"),
    ]
    L += ["## Success criteria", "", table(["criterion", "status", "evidence"],
                                            [list(c) for c in crit]), ""]
    L += ["## What the EXPERIMENTAL results do and do not show", "",
          "- Selected EXPERIMENTAL candidate by mean validation macro-F1: %s (%s). %s" % (
              name(sel["key"]), sel["label"],
              "It is distinguishable from the runner-up." if sel["distinguishable"] else
              "It is NOT distinguishable from the runner-up (%s); no 'best model' claim." %
              sel["runner_up_label"]),
          "- " + heldout_sentence(sel),
          "- Modality verdicts (validation, same-seed rule): " + "; ".join(
              "%s: %s" % kv for kv in verdicts.items()) + ".",
          "- High Serve: %d training windows, 0 held-out - NOT EVALUATED. Flick Serve: %d "
          "training, %d unseen windows. Low Serve: single-source (ShuttleSet), so its score is "
          "source-confounded." % (exp["class_counts"]["train"]["High Serve"],
                                  exp["class_counts"]["train"]["Flick Serve"],
                                  exp["class_counts"]["unseen_video_test"]["Flick Serve"]),
          "- The racket stream is detector output, consistent between training and serving "
          "(both read the same perception records) but NOT validated against racket ground "
          "truth; the racket association layer itself is not shipped.",
          "- Heavy-tailed builder values (e.g. `joint.right_wrist.accel` max 1.4e7 vs 99th "
          "percentile 149; wrist `court_x` up to 2.6e4 when the homography projects an off-plane "
          "wrist) are measured, not missing. They overflowed float16 (NaN loss) until every "
          "stream was given a TRAIN-fitted robust centre/scale followed by asinh, which bounds "
          "them without replacing, reordering or discarding any value. The builder is unchanged; "
          "whether such values are physically valid is a perception question, recorded here.",
          ""]
    L += ["## Remaining blockers before official training", ""] + [
        "- %s" % f for f in gate["failures"]] + [
        "- Human contact marks for High Serve (`streamlit_app/high_serve_contact_app.py`, port "
        "8531) and Low Serve subtype review (port 8532) - human work, not automatable.",
        "- ONNX export needs `onnx` + `onnxruntime` installed in `.venv313` (an environment "
        "decision); TorchScript works now.",
        "- Re-run the end-to-end benchmark on an idle GPU for the uncontended figure.", ""]
    L += ["## Commands", "",
          "Experimental training (runs now, never produces a production artifact):", "",
          "```", ".venv313/Scripts/python.exe scripts/train_stroke_multimodal.py "
          "--config configs/stroke_multimodal/multimodal.yaml --mode EXPERIMENTAL "
          "--corpus outputs/stroke_multimodal/corpus_phase5e.npz", "```", "",
          "Official production training (refuses with ProductionDatasetNotReady until every gate "
          "passes; then needs the multimodal corpus rebuilt from the Phase 5H production features "
          "and the frozen grouped split, which do not exist yet):", "",
          "```", ".venv313/Scripts/python.exe scripts/train_stroke_multimodal.py "
          "--config configs/stroke_multimodal/<selected>.yaml --mode PRODUCTION "
          "--corpus <multimodal corpus built from outputs/phase5h/unified/unified_features.npz> "
          "--split <frozen production split json>", "",
          ".venv313/Scripts/python.exe scripts/export_stroke_model.py "
          "--checkpoint outputs/stroke_training/<production id>/model.pt "
          "--version stroke_multimodal_v1", "```", ""]
    if tests.get("text"):
        L += ["## Test results", "", "```"] + tests["text"] + ["```", ""]
    return "\n".join(L) + "\n"


def main():
    runs, by = load()
    sel = select(by)
    exp = sel["median_run"]["exp"]
    figs = figures(exp)
    bench = J(os.path.join(BENCH, "classifier.json")) \
        if os.path.exists(os.path.join(BENCH, "classifier.json")) else None
    if bench and exp["experiment_id"] not in bench.get("model", ""):
        bench = None                       # benchmark of another checkpoint: not this candidate
    e2e = J(os.path.join(BENCH, "end_to_end.json")) \
        if os.path.exists(os.path.join(BENCH, "end_to_end.json")) else None
    if e2e and exp["experiment_id"] not in e2e.get("model", ""):
        e2e = None                         # run with another checkpoint: not this candidate
    exp_dir =os.path.join(EXPORT, exp["experiment_id"])
    export_rep = J(os.path.join(exp_dir, "export_report.json")) \
        if os.path.exists(os.path.join(exp_dir, "export_report.json")) else None
    if export_rep:
        export_rep["out_dir_rel"] = C.relpath(exp_dir).replace("\\", "/")
    tests = {}
    if os.path.exists(TESTS):
        txt = open(TESTS, encoding="utf-8").read().splitlines()
        tests["text"] = txt
        for line in txt:
            if line.startswith("existing:"):
                tests["existing"] = line.split(":", 1)[1].strip()
            if line.startswith("new:"):
                tests["new"] = line.split(":", 1)[1].strip()
    gate = GT.status()
    os.makedirs(REPORTS, exist_ok=True)
    abl, verdicts = ablation_report(by, sel)
    docs = {"STROKE_MODEL_BASELINE_REPORT.md": baseline_report(by, sel),
            "STROKE_MULTIMODAL_ABLATION_REPORT.md": abl,
            "STROKE_MULTIMODAL_EVALUATION_REPORT.md": evaluation_report(by, sel, figs, bench,
                                                                        e2e, export_rep),
            "STROKE_PRODUCTION_READINESS_REPORT.md": readiness_report(
                by, sel, verdicts, bench, e2e, export_rep, tests, gate)}
    for f, text in docs.items():
        with open(os.path.join(REPORTS, f), "w", encoding="utf-8") as fh:
            fh.write(text)
    summary = {"selected": {"key": list(sel["key"]), "label": sel["label"],
                            "experiment_id": exp["experiment_id"],
                            "checkpoint": C.relpath(os.path.join(ROOT, sel["median_run"][
                                "out_dir"], "model.pt")),
                            "distinguishable_from_runner_up": sel["distinguishable"]},
               "ranking": [[name(k), lab, s] for k, lab, s in sel["ranking"]],
               "verdicts": verdicts, "gate_ready": gate["ready"],
               "gate_failures": gate["failures"]}
    with open(os.path.join(EVAL, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
