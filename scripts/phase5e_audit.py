"""
PHASE 5E audit - `scripts/phase5e_unified_rebuild.py audit`, after `qc`.

Writes the unified artifacts, runs the pipeline-source leakage test, the class / source /
player / unseen-video audits and the section-27 decision. The old BFMD windows are read ONLY
as the baseline side of the leakage test; no old window enters the unified corpus.

NO PRODUCTION MODEL IS TRAINED. The only models fitted here are DIAGNOSTIC logistic regressions
whose target is a generation path or a dataset - never a stroke class - evaluated out-of-fold
with folds grouped by video.

The decision rule for residual source separation was fixed before any Phase 5E result
existed: 5D's pre-registered large-effect convention (0.8 SD) converted to the AUC of two
equal-variance normal groups, AUC = Phi(0.8 / sqrt 2) = 0.714. The class-matched test (BFMD
generic serves vs ShuttleSet Low Serves, both through the unified path) decides it.
"""
from __future__ import annotations

import collections
import csv
import gzip
import io
import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5c_qc as Q5C                                                # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5d_audit as A5D                                             # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402

R = S.R
REPORTS = {"rebuild": R("reports", "PHASE_5E_UNIFIED_PERCEPTION_REBUILD_REPORT.md"),
           "leakage": R("reports", "PHASE_5E_PIPELINE_LEAKAGE_REPORT.md"),
           "classes": R("reports", "PHASE_5E_CLASS_DISTRIBUTION.md"),
           "qc": R("reports", "PHASE_5E_QC_REPORT.md"),
           "provenance": R("reports", "PHASE_5E_PROVENANCE_REPORT.md"),
           "rejections_csv": R("reports", "PHASE_5E_REJECTION_ANALYSIS.csv"),
           "comparison_csv": R("reports", "PHASE_5E_PIPELINE_COMPARISON.csv"),
           "equivalence": R("reports", "PHASE_5E_RALLY_EVENT_EQUIVALENCE.md"),
           "json": R("reports", "phase5e_unified_readiness.json")}
TESTS_LOG = os.path.join(E.OUT, "all_tests.log")
NINE = D.NINE
SERVES = ("high_serve", "low_serve")
SUBSTANTIAL_AUC = round(0.5 * (1.0 + math.erf(D.CONFOUND_EFFECT / 2.0)), 4)   # Phi(0.8/sqrt2)
GROUPS = A5D.GROUPS
GENERATION_PATH = ("unified perception (config/unified_pipeline.yaml via "
                   "run_unified_pipeline.load_configs) -> perception_to_evidence -> "
                   "contact-local court (court_frame_for) -> WindowBuilder(MODE_OFFLINE) -> "
                   "phase5b_serve_seed.qc_one")
OLD_PATH = "OLD_BFMD_PATH"
NEW_PATH = "UNIFIED_PERCEPTION_PATH"


def now():
    return D.now()


def rel(p):
    return S.rel(p)


# ==================================================================== corpus
def unified_rows(ident):
    """Every unified-corpus window with its identity. Built from the 5E artifacts only."""
    ssp = A5D.ss_players()
    pbv = S.load(E.BFMD_WIN_JSON)["players_by_video"]
    canon = ident["canonical_sha"]
    low_c = {c["event_id"]: c for c in S.load(C.LOW_CANDS)["candidates"]}
    rows = []
    for origin, r, x in Q.corpus_rows():
        vp = r["provenance"]["video_path"]
        if origin == "phase5e_bfmd_rebuild":
            match = r["match_id"]
            players = [D.norm_name(p) for p in pbv.get(r["video_id"], [])]
            hitter = D.norm_name(r.get("source_player"))
            partition = r["source_event"]["old_partition"]
            cache = E.span_path(r["span_id"])
            span = Q.PERCEPTION_SPAN["bfmd_rebuild"]
        else:
            ss_eid = r["event_id"].replace("xhigh_", "")
            match = r.get("match_id") or ssp.get("evt:" + ss_eid) or r.get("video_id")
            players = [D.norm_name(p) for p in (r.get("players_in_match") or ssp.get(match)
                                                or [])]
            hitter = None                          # ShuttleSet names the hitter only as A / B
            partition = None
            cache = (C.perc_path(low_c[r["event_id"]]) if origin == "phase5c_low_serve"
                     else Q.S_PERC_PATH(r))
            span = Q.PERCEPTION_SPAN["reference"]
        rows.append({"event_id": r["event_id"], "class": r["stroke_class"],
                     "dataset": r["dataset"], "origin": origin, "video_path": vp,
                     "video_sha256": r["video_sha256"],
                     "canonical_video": canon.get(vp, r["video_sha256"]), "match": match,
                     "players": [p for p in players if p], "hitter": hitter,
                     "side": r.get("side"), "contact_frame": r["contact_frame"],
                     "window": [r["window_start"], r["window_end"]],
                     "fps": (r.get("source_video") or {}).get("fps"),
                     "resolution": (r.get("source_video") or {}).get("resolution"),
                     "partition": partition, "cache": cache, "perception_span": span,
                     "X": x, "record": r})
    return rows


def control_rows(ident):
    canon = ident["canonical_sha"]
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    out = []
    for r, x in Q.controls():
        vp = r["provenance"]["video_path"]
        out.append({"event_id": r["event_id"], "class": None, "dataset": "BFMD",
                    "origin": "phase5e_generic_serve_control", "video_path": vp,
                    "canonical_video": canon.get(vp, r["video_sha256"]),
                    "match": r["match_id"], "fps": r["source_video"]["fps"],
                    "warmup": r["contact_frame"] - spans[r["span_id"]]["start"],
                    "window": [r["window_start"], r["window_end"]],
                    "cache": E.span_path(r["span_id"]), "X": x, "record": r})
    return out


# ==================================================================== artifacts
QC_COLUMNS = ["event_id", "origin", "role", "dataset", "video_id", "video_sha256", "side",
              "class_source", "stroke_class", "contact_annotation", "contact_frame",
              "contact_estimate", "contact_frame_status", "window_start", "window_end",
              "camera_cut", "court_orientation_status", "court_frame_distance",
              "player_present", "player_track_quality", "shuttle_present", "nan_count",
              "inf_count", "mask_violations", "feature_shape", "qc_status", "rejection_reason",
              "rejection_detail", "duplicate_of", "span_id"]


def write_artifacts(rows, names, fp_sha):
    import numpy as np
    keys = [r["event_id"] for r in rows]
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate event id in the unified corpus")
    X = (np.stack([r["X"] for r in rows]).astype(np.float32) if rows
         else np.zeros((0, S.WINDOW, len(names)), np.float32))
    np.savez_compressed(Q.U_NPZ, keys=np.array(keys),
                        classes=np.array([r["class"] for r in rows]), X=X)
    with io.open(Q.U_META, "w", encoding="utf-8") as fm, \
            io.open(Q.U_PROV, "w", encoding="utf-8") as fpv:
        for i, r in enumerate(rows):
            rec = r["record"]
            fm.write(json.dumps({
                "row": i, "event_id": r["event_id"], "class": r["class"],
                "dataset": r["dataset"], "origin": r["origin"],
                "generation_path": GENERATION_PATH, "perception_span": r["perception_span"],
                "perception_cache": rel(r["cache"]), "video_path": r["video_path"],
                "video_sha256": r["video_sha256"], "canonical_video": r["canonical_video"],
                "match_id": r["match"], "players_in_match": r["players"],
                "hitter": r["hitter"], "side": r["side"], "contact_frame": r["contact_frame"],
                "contact_frame_source": rec.get("contact_frame_source"),
                "contact_frame_status": rec.get("contact_frame_status"),
                "window": r["window"], "fps": r["fps"], "resolution": r["resolution"],
                "feature_shape": list(r["X"].shape), "qc_status": rec["qc_status"],
                "existing_bfmd_split_partition": r["partition"],
                "pipeline_fingerprint_sha256": fp_sha}, ensure_ascii=False) + "\n")
            fpv.write(json.dumps({
                "row": i, "event_id": r["event_id"], "origin": r["origin"],
                "provenance": rec["provenance"], "source_event": rec.get("source_event"),
                "source_label": rec.get("source_label"), "label_basis": rec.get("label_basis"),
                "contact_evidence": rec.get("contact_evidence"),
                "human_annotation": rec.get("human_annotation")},
                ensure_ascii=False, default=str) + "\n")
    with io.open(Q.U_QC, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(QC_COLUMNS)
        for r in Q.jsonl(Q.REBUILD_QC):
            w.writerow([_cell(r, k, "phase5e_bfmd_rebuild") for k in QC_COLUMNS])
        for origin, r in Q.serve_records():
            w.writerow([_cell(r, k, origin) for k in QC_COLUMNS])
    return X


def _cell(r, k, origin):
    if k == "origin":
        return origin
    v = r.get(k)
    if k == "class_source" and v is None:
        v = r.get("proposed_class")
    return json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v


def artifact_hashes(extra):
    paths = [Q.U_NPZ, Q.U_META, Q.U_PROV, Q.U_QC, Q.REBUILD_QC, Q.REBUILD_NPZ, Q5C.LOW_NPZ,
             S.OUT_NPZ, Q5C.HIGH_NPZ, E.EVENTS, E.PLAN, E.FINGERPRINT,
             E.FINGERPRINT_AT_PERCEPTION, Q.IDENTITY, E.EQUIV, Q.REPRO] + list(extra)
    doc = {"generated_at": now(), "sha256": {}, "mtime": {}}
    for p in paths:
        if os.path.exists(p):
            doc["sha256"][rel(p)] = D.sha256_file(p)
            doc["mtime"][rel(p)] = os.path.getmtime(p)
    S.dump(Q.HASHES, doc)
    return doc


# ==================================================================== diagnostics
def auc1(a, b):
    """
    Orientation-free rank AUC (a separation measure, not a model), with ties counted as half -
    identical values give 0.5. (phase5d_audit.auc ranks ties by input order, so identical
    inputs score 1.0; it is not used here.)
    """
    import numpy as np
    from sklearn.metrics import roc_auc_score
    a, b = np.asarray(a, float), np.asarray(b, float)
    if not len(a) or not len(b):
        return None
    u = roc_auc_score(np.r_[np.zeros(len(a)), np.ones(len(b))], np.r_[a, b])
    return round(float(max(u, 1.0 - u)), 4)


def window_means(rows):
    import numpy as np
    return np.stack([np.asarray(r["X"], np.float64).mean(0) for r in rows])


def _grouped_cv(X, y, g, cols=None):
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    Z = X if cols is None else X[:, cols]
    folds = min(5, len(set(g)))
    p = np.zeros(len(y))
    for tr, te in GroupKFold(n_splits=folds).split(Z, y, g):
        if len(set(y[tr])) < 2:
            p[te] = y[tr].mean()
            continue
        m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000,
                                                              class_weight="balanced"))
        m.fit(Z[tr], y[tr])
        p[te] = m.predict_proba(Z[te])[:, 1]
    return p, folds


def diagnostic(rows_a, rows_b, names, label_a, label_b, group_key="canonical_video"):
    """
    A DIAGNOSTIC classifier (not the production model): logistic regression on window-mean
    features separating two sets of windows, out-of-fold with folds grouped by video so no video
    sits on both sides of a fold. AUC, accuracy, balanced accuracy, confusion matrix, the
    coefficient ranking of a model fitted on everything, univariate AUCs, and per-group AUCs
    (the same classifier restricted to one feature group).
    """
    import numpy as np
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (accuracy_score, balanced_accuracy_score, confusion_matrix,
                                 roc_auc_score)
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    ga = [r[group_key] for r in rows_a]
    gb = [r[group_key] for r in rows_b]
    base = {"labels": [label_a, label_b], "n": [len(rows_a), len(rows_b)],
            "groups": [len(set(ga)), len(set(gb))], "grouping": group_key}
    if min(len(rows_a), len(rows_b)) < 5 or len(set(ga) | set(gb)) < 2:
        return dict(base, status="INSUFFICIENT")
    A, B = window_means(rows_a), window_means(rows_b)
    X = np.vstack([A, B])
    y = np.r_[np.zeros(len(A)), np.ones(len(B))]
    g = np.array(ga + gb)
    p, folds = _grouped_cv(X, y, g)
    pred = (p >= 0.5).astype(int)
    m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=5000,
                                                          class_weight="balanced"))
    m.fit(X, y)
    coef = m[-1].coef_[0]
    top = sorted(range(len(names)), key=lambda i: -abs(coef[i]))[:12]
    uni = []
    for j in range(len(names)):
        if A[:, j].std() + B[:, j].std() > 0:
            uni.append((names[j], auc1(A[:, j], B[:, j])))
    uni.sort(key=lambda t: -t[1])
    per_group = {}
    for grp in GROUPS:
        cols = [i for i, n in enumerate(names) if A5D.group_of(n) == grp]
        pg, _ = _grouped_cv(X, y, g, cols)
        per_group[grp] = round(float(roc_auc_score(y, pg)), 4)
    return dict(base, status="OK", folds=folds,
                auc=round(float(roc_auc_score(y, p)), 4),
                accuracy=round(float(accuracy_score(y, pred)), 4),
                balanced_accuracy=round(float(balanced_accuracy_score(y, pred)), 4),
                confusion_matrix={"rows_true": [label_a, label_b],
                                  "cols_predicted": [label_a, label_b],
                                  "matrix": confusion_matrix(y, pred).tolist()},
                coefficient_ranking=[{"feature": names[i], "coef": round(float(coef[i]), 3)}
                                     for i in top],
                univariate_auc_top=[{"feature": n, "auc": round(v, 4)} for n, v in uni[:12]],
                group_auc=per_group)


def visibility_proxy(rows, names, serve_classes, other_classes):
    """5D's proxy, recomputed: window-mean pose visibility, serve classes vs each other class."""
    import numpy as np
    vis = [i for i, n in enumerate(names) if n.endswith(".visibility")]
    m = {c: [float(np.asarray(r["X"])[:, vis].mean()) for r in rows if r["class"] == c]
         for c in set(serve_classes) | set(other_classes)}
    pairs = {"%s vs %s" % (a, b): auc1(m[a], m[b]) for a in serve_classes for b in other_classes
             if len(m.get(a) or []) and len(m.get(b) or [])}
    q = lambda v: [round(float(x), 3) for x in np.percentile(v, [10, 25, 50, 75, 90])]  # noqa
    return {"statistic": "window-mean pose visibility",
            "quantiles_10_25_50_75_90": {c: q(v) for c, v in m.items() if v},
            "auc": pairs, "max_auc": max(pairs.values()) if pairs else None,
            "median_auc": (round(float(np.median(list(pairs.values()))), 4) if pairs
                           else None)}


def evidence_stats(rows, names):
    """The section-15 measures per set of windows, from the feature tensors."""
    import numpy as np
    if not rows:
        return {}
    A = np.stack([np.asarray(r["X"]) for r in rows])
    ix = lambda n: names.index(n)                                           # noqa: E731
    vis = [i for i, n in enumerate(names) if n.endswith(".visibility")]
    px = [i for i, n in enumerate(names) if n.startswith("pose.") and n.endswith(".x_rel")]
    py = [i for i, n in enumerate(names) if n.startswith("pose.") and n.endswith(".y_rel")]
    pres = A[:, :, ix("player.present")] > .5
    return {"windows": len(rows),
            "pose_visibility_mean": round(float(A[:, :, vis].mean()), 4),
            "pose_visibility_when_player_present": round(float(A[:, :, vis][pres].mean()), 4)
            if pres.any() else None,
            "pose_x_rel_mean": round(float(A[:, :, px].mean()), 4),
            "pose_y_rel_mean": round(float(A[:, :, py].mean()), 4),
            "player_present_rate": round(float(pres.mean()), 4),
            "opponent_present_rate": round(float((A[:, :, ix("opponent.present")] > .5).mean()),
                                           4),
            "shuttle_present_rate": round(float((A[:, :, ix("shuttle.present")] > .5).mean()),
                                          4),
            "court_valid_rate": round(float((A[:, :, ix("context.court_valid")] > .5).mean()),
                                      4),
            "zero_value_fraction": round(float((A == 0).mean()), 4),
            "player_bbox_h_norm_mean": round(float(A[:, :, ix("player.bbox_h_norm")][pres]
                                                   .mean()), 4) if pres.any() else None}


def detector_confidence(rows):
    """
    Detector behaviour inside each window, read from the perception caches (NOT model inputs):
    person / shuttle / court / racket confidences and detection rates. Explains separation;
    never used as a feature.
    """
    import numpy as np
    by_cache = collections.defaultdict(list)
    for r in rows:
        by_cache[r["cache"]].append(r)
    per = []
    for path, rs in by_cache.items():
        if not os.path.exists(path):
            continue
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            recs = {x["frame_index"]: x for x in json.load(fh)["records"]
                    if isinstance(x.get("frame_index"), int)}
        for r in rs:
            fr = [recs[f] for f in range(r["window"][0], r["window"][1] + 1) if f in recs]
            pc = [p.get("confidence") for x in fr for p in (x.get("players") or [])
                  if p.get("is_player") and p.get("confidence") is not None]
            sc = [(x.get("shuttle") or {}).get("confidence") for x in fr if x.get("shuttle")]
            cc = [(x.get("court") or {}).get("confidence") for x in fr
                  if (x.get("court") or {}).get("confidence") is not None]
            per.append({"person_conf": np.mean(pc) if pc else np.nan,
                        "players_per_frame": np.mean([sum(1 for p in (x.get("players") or [])
                                                          if p.get("is_player")) for x in fr]),
                        "shuttle_rate": len(sc) / max(1, len(fr)),
                        "shuttle_conf": np.mean([c for c in sc if c is not None])
                        if any(c is not None for c in sc) else np.nan,
                        "court_conf": np.mean(cc) if cc else np.nan,
                        "racket_rate": np.mean([1.0 if x.get("rackets") else 0.0 for x in fr])})
    if not per:
        return {}
    keys = per[0].keys()
    return {"windows": len(per),
            **{k: round(float(np.nanmean([p[k] for p in per])), 4) for k in keys},
            "_values": {k: [float(p[k]) for p in per] for k in keys}}


def compare_detectors(a, b):
    out = {}
    for k in a.get("_values", {}):
        va = [v for v in a["_values"][k] if v == v]
        vb = [v for v in b.get("_values", {}).get(k, []) if v == v]
        out[k] = {"a": a.get(k), "b": b.get(k), "auc": auc1(va, vb) if va and vb else None}
    return out


def paired_old_vs_unified(rows, names):
    """The same BFMD events: old BFMD-path window vs unified rebuild. Per-feature effects."""
    import numpy as np
    zb = np.load(D.BFMD_WIN_NPZ)
    XO = zb["X"]
    old = {str(k): XO[i] for i, k in enumerate(zb["keys"])}
    pairs = []
    for r in rows:
        if r["origin"] != "phase5e_bfmd_rebuild":
            continue
        key = "%s|%d" % (r["record"]["video_id"], r["contact_frame"])
        if key in old:
            pairs.append((r, old[key]))
    if not pairs:
        return {"pairs": 0}, [], []
    N = np.stack([np.asarray(r["X"], np.float64).mean(0) for r, _ in pairs])
    O = np.stack([np.asarray(o, np.float64).mean(0) for _, o in pairs])
    sd = np.vstack([N, O]).std(0)
    eff = np.where(sd > 1e-9, (N - O).mean(0) / np.where(sd > 1e-9, sd, 1.0), 0.0)
    old_rows = [dict(r, X=o) for r, o in pairs]
    groups = {}
    for g in GROUPS:
        idx = [i for i, n in enumerate(names) if A5D.group_of(n) == g]
        j = max(idx, key=lambda i: abs(eff[i]))
        groups[g] = {"max_abs_effect": round(float(abs(eff[j])), 3), "feature": names[j],
                     "median_abs_effect": round(float(np.median(np.abs(eff[idx]))), 3)}
    table = [{"feature": names[i], "group": A5D.group_of(names[i]),
              "old_mean": round(float(O[:, i].mean()), 5),
              "unified_mean": round(float(N[:, i].mean()), 5),
              "paired_effect_sd": round(float(eff[i]), 4),
              "auc_old_vs_unified": auc1(O[:, i], N[:, i])} for i in range(len(names))]
    identical = sum(1 for r, o in pairs if np.array_equal(np.asarray(r["X"]), o))
    return ({"pairs": len(pairs), "bit_identical_pairs": identical, "groups": groups,
             "largest": sorted(({"feature": t["feature"], "effect": t["paired_effect_sd"]}
                                for t in table), key=lambda d: -abs(d["effect"]))[:10]},
            old_rows, table)


def leakage(rows, ctrl, names):
    """Section 15, in full. Every number is recomputed from artifacts here."""
    rows5d, _, _ = A5D.load_corpus()
    others = [c for c in NINE if c not in SERVES]
    out = {"substantial_auc": SUBSTANTIAL_AUC,
           "substantial_auc_basis": "5D large-effect convention 0.8 SD as AUC = Phi(0.8/sqrt2);"
                                    " fixed before any 5E result"}
    # ---- 1. baseline: the 5D corpus
    old_path = [r for r in rows5d if r["feature_source"] == "BFMD_ANNOTATION"]
    perc_path = [r for r in rows5d if r["feature_source"] == "PERCEPTION"]
    out["baseline"] = {
        "corpus": "Phase 5D final corpus (7,895 windows)",
        "visibility_proxy": visibility_proxy(rows5d, names, SERVES, others),
        "classifier": diagnostic(old_path, perc_path, names, OLD_PATH, NEW_PATH),
        "evidence": {OLD_PATH: evidence_stats(old_path, names),
                     NEW_PATH: evidence_stats(perc_path, names)}}
    # ---- 2. the rebuilt corpus: one path
    paths = collections.Counter(GENERATION_PATH for _ in rows)
    spans = collections.Counter(r["perception_span"] for r in rows)
    out["rebuilt"] = {
        "corpus": "Phase 5E unified corpus",
        "generation_paths": dict(paths), "perception_span_kinds": dict(spans),
        "mixture_of_generation_paths": len(paths) > 1,
        "old_path_windows_in_corpus": 0,
        "pipeline_source_classifier": "NOT_APPLICABLE: every window has the same generation "
                                      "path, so PIPELINE_SOURCE has one value",
        "visibility_proxy": visibility_proxy(rows, names, SERVES, others)}
    # ---- 3. same events, both paths: is the old process still in the rebuilt features?
    paired, old_rows, table = paired_old_vs_unified(rows, names)
    paired_ids = {o["event_id"] for o in old_rows}
    new_rows = [r for r in rows if r["event_id"] in paired_ids]
    out["same_events_old_vs_unified"] = dict(paired, classifier=diagnostic(
        old_rows, new_rows, names, OLD_PATH, NEW_PATH) if old_rows else {"status": "NO_PAIRS"})
    # ---- 4. residual: class-matched serves, same pipeline, different dataset
    low = [r for r in rows if r["class"] == "low_serve"]
    low30 = [r for r in low if r["fps"] == 30.0]
    res = {"a": "BFMD generic serves (unified path, control)",
           "b": "ShuttleSet Low Serves (unified path)",
           "classifier": diagnostic(ctrl, low, names, "BFMD_SERVE", "SHUTTLESET_LOW_SERVE"),
           "classifier_30fps_only": diagnostic(ctrl, low30, names, "BFMD_SERVE",
                                               "SHUTTLESET_LOW_SERVE_30FPS"),
           # sensitivity (added after the equivalence result, before any complete leakage
           # result): only controls whose merged span opens at contact-55, i.e. generated with
           # exactly the per-event reference context. The gate itself uses every control.
           "classifier_reference_context_only": diagnostic(
               [r for r in ctrl if r["warmup"] <= E.MARGIN], low, names,
               "BFMD_SERVE_REFERENCE_CONTEXT", "SHUTTLESET_LOW_SERVE"),
           "evidence": {"BFMD_SERVE": evidence_stats(ctrl, names),
                        "SHUTTLESET_LOW_SERVE": evidence_stats(low, names)},
           "fps": {"BFMD_SERVE": dict(collections.Counter(r["fps"] for r in ctrl)),
                   "SHUTTLESET_LOW_SERVE": dict(collections.Counter(r["fps"] for r in low))}}
    da, db = detector_confidence(ctrl), detector_confidence(low)
    res["detector_confidence"] = compare_detectors(da, db)
    # player composition: only ShuttleSet matches featuring a player who also plays in BFMD,
    # against BFMD serves hit by those shared players
    shared = ({p for r in rows if r["dataset"] == "BFMD" for p in r["players"]}
              & {p for r in low for p in r["players"]})
    low_sh = [r for r in low if set(r["players"]) & shared]
    ctrl_sh = [r for r in ctrl if D.norm_name(r["record"].get("source_player")) in shared]
    res["classifier_shared_players"] = dict(diagnostic(
        ctrl_sh, low_sh, names, "BFMD_SERVE_SHARED_PLAYERS",
        "SHUTTLESET_LOW_SERVE_SHARED_PLAYER_MATCHES"), shared_players=sorted(shared))
    # within-dataset reference: how separable are two halves of ONE dataset by tournament?
    tour = lambda r: r["match"].split("-Open")[0].split("-")[-1]                # noqa: E731
    ts = sorted({tour(r) for r in ctrl})
    half = set(ts[:len(ts) // 2])
    res["within_bfmd_reference"] = dict(diagnostic(
        [r for r in ctrl if tour(r) in half], [r for r in ctrl if tour(r) not in half], names,
        "BFMD_SERVE_" + "+".join(sorted(half)), "BFMD_SERVE_OTHER_TOURNAMENTS"),
        tournaments=ts)
    out["residual_dataset_source"] = res
    # ---- 5. dataset composition of each class after unification
    comp = {c: dict(collections.Counter(r["dataset"] for r in rows if r["class"] == c))
            for c in NINE}
    out["class_dataset_composition"] = comp
    single = {c: next(iter(v)) for c, v in comp.items() if len(v) == 1}
    out["classes_from_one_dataset_only"] = single
    out["class_aligned_with_dataset"] = (len(set(single.values())) > 1 and
                                         len(single) == sum(1 for v in comp.values() if v))
    return out, table


# ==================================================================== distributions
def durations(ident):
    base = S.load(os.path.join(C.REP5C, "video_identity.json"))["videos"]
    out = {p: (v or {}).get("duration_s") for p, v in base.items()}
    out.update({p: v.get("duration_s") for p, v in ident["bfmd_videos"].items()})
    return out


def rejected_by_class():
    rej = collections.defaultdict(collections.Counter)
    for r in Q.jsonl(Q.REBUILD_QC):
        if r.get("role") == "production" and r["qc_status"] not in ("PASS",
                                                                     "PENDING_PERCEPTION"):
            rej[r["class_source"]][r.get("rejection_reason") or r["qc_status"]] += 1
    for r in Q.jsonl(os.path.join(C.OUT5C, "low_serve", "rejected.jsonl")):
        rej["low_serve"][r.get("rejection_reason") or r["qc_status"]] += 1
    for r in S.load(S.OUT_JSON)["records"]:
        if r["target"] == "high_serve" and r["qc_status"] != "PASS":
            rej["high_serve"][r.get("rejection_reason")] += 1
    for r in Q.jsonl(os.path.join(C.OUT5C, "high_serve", "rejected.jsonl")):
        if r.get("qc_status") == "REJECTED":
            rej["high_serve"][r.get("rejection_reason")] += 1
    return rej


def class_stats(rows, names, ident):
    dur = durations(ident)
    rej = rejected_by_class()
    out = {}
    for c in NINE:
        rs = [r for r in rows if r["class"] == c]
        vids = {r["video_path"] for r in rs}
        minutes = sum((dur.get(v) or 0.0) for v in vids) / 60.0
        out[c] = {"feature_ready": len(rs),
                  "unique_videos": len({r["canonical_video"] for r in rs}),
                  "unique_matches": len({r["match"] for r in rs}),
                  "unique_players": len({p for r in rs for p in r["players"]}),
                  "unique_named_hitters": len({r["hitter"] for r in rs if r["hitter"]}),
                  "source_datasets": dict(collections.Counter(r["dataset"] for r in rs)),
                  "origins": dict(collections.Counter(r["origin"] for r in rs)),
                  "fps": {str(k): v for k, v in collections.Counter(r["fps"] for r in rs)
                          .items()},
                  "resolution": {"x".join(map(str, k or [])): v for k, v in collections.Counter(
                      tuple(r["resolution"] or []) for r in rs).items()},
                  "events_per_video": dict(collections.Counter(r["match"] for r in rs)),
                  "events_per_named_hitter": dict(collections.Counter(
                      r["hitter"] for r in rs if r["hitter"])),
                  "events_per_source_minute": round(len(rs) / minutes, 3) if minutes else None,
                  "rejected": sum(rej.get(c, {}).values()),
                  "rejection_reasons": dict(rej.get(c, {})),
                  "evidence": evidence_stats(rs, names)}
    return out


def existing_split(rows, ident):
    """The only split that exists (BFMD, video-level). Audited, never modified or extended."""
    parts = ("train", "val", "test", "unseen_video_test")
    by = collections.defaultdict(collections.Counter)
    vids = collections.defaultdict(set)
    for r in rows:
        p = r["partition"] or "UNASSIGNED (no split covers this source)"
        by[p][r["class"]] += 1
        vids[p].add(r["canonical_video"])
    vparts = collections.defaultdict(set)
    mparts = collections.defaultdict(set)
    for r in rows:
        if r["partition"]:
            vparts[r["canonical_video"]].add(r["partition"])
            mparts[r["match"]].add(r["partition"])
    bfmd_v = {r["canonical_video"] for r in rows if r["dataset"] == "BFMD"}
    serve_v = {r["canonical_video"] for r in rows if r["dataset"] != "BFMD"}
    players = collections.defaultdict(set)
    for r in rows:
        players[r["partition"] or "SERVE_SOURCES"].update(r["players"])
    pair = lambda a, b: sorted(players[a] & players[b])                     # noqa: E731
    unseen_v = collections.defaultdict(set)
    unseen_m = collections.defaultdict(set)
    for r in rows:
        if r["partition"] == "unseen_video_test":
            unseen_v[r["class"]].add(r["canonical_video"])
            unseen_m[r["class"]].add(r["match"])
    unseen = {c: {"events": by["unseen_video_test"].get(c, 0), "videos": len(unseen_v[c]),
                  "matches": len(unseen_m[c])} for c in NINE}
    # an unseen-test video (or match) that appears anywhere else - another partition or a serve
    # source - is leakage whatever split comes next; computed from event identities
    unseen_all_v = {r["canonical_video"] for r in rows if r["partition"] == "unseen_video_test"}
    unseen_all_m = {r["match"] for r in rows if r["partition"] == "unseen_video_test"}
    elsewhere_v = {r["canonical_video"] for r in rows if r["partition"] != "unseen_video_test"}
    elsewhere_m = {r["match"] for r in rows if r["partition"] != "unseen_video_test"}
    unseen_leak = sorted((unseen_all_v & elsewhere_v) | (unseen_all_m & elsewhere_m))
    twins = ident["twins"]
    return {"existing_split": "badminton_dataset/unified/splits (video-level, BFMD only)",
            "class_by_partition": {p: dict(v) for p, v in by.items()},
            "videos_by_partition": {p: len(v) for p, v in vids.items()},
            "video_leakage": sorted(v for v, ps in vparts.items() if len(ps) > 1),
            "match_leakage": sorted(m for m, ps in mparts.items() if len(ps) > 1),
            "cross_source_video_overlap": sorted(bfmd_v & serve_v),
            "broadcast_twins_bfmd_vs_serve": {k: len(v) for k, v in twins.items()},
            "player_overlap": {"train_val": pair("train", "val"),
                               "train_test": pair("train", "test"),
                               "val_test": pair("val", "test"),
                               "unseen_vs_train": pair("unseen_video_test", "train"),
                               "serve_sources_vs_bfmd": sorted(players["SERVE_SOURCES"] & (
                                   players["train"] | players["val"] | players["test"]
                                   | players["unseen_video_test"]))},
            "unseen_video_coverage": unseen,
            "unseen_video_leakage": unseen_leak,
            "unseen_video_test_videos": len(unseen_all_v),
            "classes_absent_from_unseen_video_test": [c for c in NINE
                                                      if unseen[c]["events"] == 0],
            "matches_per_class": {c: len({r["match"] for r in rows if r["class"] == c})
                                  for c in NINE},
            "partitions": parts}


def remaining_duplicates(rows):
    """Independent recheck over the FINAL corpus: no two rows are one physical event."""
    seen = collections.defaultdict(list)
    dups = []
    for r in rows:
        k = (r["canonical_video"], r["side"])
        for o in seen[k]:
            if abs(o["contact_frame"] - r["contact_frame"]) <= Q5C.DEDUP_FRAMES:
                dups.append([o["event_id"], r["event_id"]])
        seen[k].append(r)
    return dups


def provenance_gaps(rows):
    gaps = collections.Counter()
    for r in rows:
        rec = r["record"]
        pv = rec.get("provenance") or {}
        for k, ok in (("video_sha256", r["video_sha256"]), ("source_file", pv.get("source_file")),
                      ("source_row", pv.get("source_row")),
                      ("rights_status", pv.get("rights_status")),
                      ("contact_frame_source", rec.get("contact_frame_source")),
                      ("label_basis", rec.get("label_basis")), ("match", r["match"]),
                      ("window", r["window"])):
            if not ok:
                gaps[k] += 1
        if r["origin"] == "phase5e_bfmd_rebuild":
            for k in ("old_feature_artifact", "old_feature_row", "span_id"):
                if pv.get(k) is None:
                    gaps[k] += 1
            if not rec.get("pipeline_fingerprint_sha256"):
                gaps["pipeline_fingerprint_sha256"] += 1
    return dict(gaps)


def old_vs_new_outcomes():
    old = {r["key"]: r for r in Q.jsonl(D.BFMD_QC)}
    tab = collections.Counter()
    flick = []
    for r in Q.jsonl(Q.REBUILD_QC):
        if r.get("role") != "production":
            continue
        e = r["source_event"]
        o = old.get("%s|%d" % (e["source_video_id"], e["original_contact_frame"]))
        tab[(e["class"], o["qc_status"] if o else "NOT_IN_5D", r["qc_status"])] += 1
        if e["class"] == "flick_serve":
            flick.append({"event_id": r["event_id"], "video": e["source_video_id"],
                          "contact_frame": e["original_contact_frame"], "side": e["side"],
                          "old_5d_status": o["qc_status"] if o else None,
                          "old_5d_reason": o.get("rejection_reason") if o else None,
                          "unified_status": r["qc_status"],
                          "unified_reason": r.get("rejection_reason"),
                          "decision": ("REBUILT (old window came from the BFMD annotation "
                                       "path, not the unified pipeline - never retained)")})
    return ({"%s|%s|%s" % k: v for k, v in sorted(tab.items())}, flick)


def rebuild_summary():
    recs = Q.jsonl(Q.REBUILD_QC)
    prod = [r for r in recs if r.get("role") == "production"]
    ctrl = [r for r in recs if r.get("role") == "generic_serve_control"]
    return {"events": len(recs), "production": len(prod), "controls": len(ctrl),
            "pending_perception": sum(1 for r in recs if r["qc_status"] == "PENDING_PERCEPTION"),
            "production_status": dict(collections.Counter(r["qc_status"] for r in prod)),
            "production_reasons": dict(collections.Counter(
                r.get("rejection_reason") for r in prod if r["qc_status"] == "REJECTED")),
            "control_status": dict(collections.Counter(r["qc_status"] for r in ctrl)),
            "control_reasons": dict(collections.Counter(
                r.get("rejection_reason") for r in ctrl if r["qc_status"] == "REJECTED")),
            "by_class": {c: dict(collections.Counter(r["qc_status"] for r in prod
                                                     if r["class_source"] == c))
                         for c in NINE if c not in SERVES},
            "reasons_by_class": {c: dict(collections.Counter(
                r.get("rejection_reason") for r in prod
                if r["class_source"] == c and r["qc_status"] == "REJECTED"))
                for c in NINE if c not in SERVES},
            "contact_detail": dict(collections.Counter(
                r.get("contact_frame_status") for r in prod
                if r["qc_status"] != "PENDING_PERCEPTION")),
            "perception_spans_done": sum(1 for s in S.load(E.PLAN)["spans"]
                                         if os.path.exists(E.span_path(s["span_id"]))),
            "perception_spans_total": len(S.load(E.PLAN)["spans"])}


def high_serve_state():
    from streamlit_app.services import high_serve_contact_annotation_service as HS
    lat = HS.latest()
    st = collections.Counter(v.get("contact_annotation_status") for v in lat.values())
    queue = HS.load_queue()
    return {"candidates": len(queue), "human_reviewed": len(lat),
            # only a HUMAN frame with an annotator counts - the service's own strict reading
            "contact_confirmed": len(HS.confirmed_contacts()),
            "contact_uncertain": st[HS.CONTACT_UNCERTAIN], "rejected": st[HS.REJECTED],
            "deferred_awaiting_human_review": len(queue) - len(lat),
            "store": rel(HS.STORE), "store_exists": os.path.exists(HS.STORE)}


# ==================================================================== coverage
PARTIAL_SNAPSHOT = os.path.join(E.OUT, "partial_snapshot_readiness_14spans.json")


def span_coverage():
    """
    Every planned span: DEFERRED (no cache yet), FAILED (cache unreadable or not the planned
    bounds), else PROCESSED - VALID if it yields >= 1 feature-ready production window,
    REJECTED if every one of its events was rejected. Frames missing inside a processed span
    are counted (QC rejects any window that needs one).
    """
    plan = S.load(E.PLAN)
    by_span = collections.defaultdict(list)
    for r in Q.jsonl(Q.REBUILD_QC):
        by_span[r["source_event"]["span_id"]].append(r)
    state, missing, failed = {}, 0, []
    for s in plan["spans"]:
        sid = s["span_id"]
        p = E.span_path(sid)
        if not os.path.exists(p):
            state[sid] = "DEFERRED"
            continue
        try:
            span, by = Q._records(p)
        except Exception as ex:                                  # noqa: BLE001 - reported
            state[sid] = "FAILED"
            failed.append({"span_id": sid, "why": "unreadable: %s" % ex})
            continue
        if list(span) != [s["start"], s["end"]]:
            state[sid] = "FAILED"
            failed.append({"span_id": sid, "why": "bounds %s != planned %s" % (
                span, [s["start"], s["end"]])})
            continue
        missing += sum(1 for f in range(s["start"], s["end"] + 1) if f not in by)
        ok = any(r.get("role") == "production" and r["qc_status"] == "PASS"
                 for r in by_span[sid])
        state[sid] = "VALID" if ok else "REJECTED"
    cnt = collections.Counter(state.values())
    recs = Q.jsonl(Q.REBUILD_QC)
    ev_state = collections.Counter()
    for r in recs:
        st = state[r["source_event"]["span_id"]]
        ev_state["FAILED" if st == "FAILED" else "DEFERRED" if r["qc_status"] ==
                 "PENDING_PERCEPTION" else "VALID" if r["qc_status"] in Q.ACCEPT
                 else "REJECTED"] += 1
    return {"total_spans": len(plan["spans"]),
            "processed_spans": cnt["VALID"] + cnt["REJECTED"],
            "valid_spans": cnt["VALID"], "rejected_spans": cnt["REJECTED"],
            "failed_spans": cnt["FAILED"], "deferred_spans": cnt["DEFERRED"],
            "failed": failed, "frames_missing_in_processed_spans": missing,
            "planned_frames": plan["frames"],
            "events": {"total": len(recs), **{k.lower(): ev_state[k] for k in (
                "VALID", "REJECTED", "FAILED", "DEFERRED")}},
            "definitions": {
                "VALID_SPAN": ">= 1 feature-ready production window",
                "REJECTED_SPAN": "processed, every event rejected by QC",
                "FAILED_SPAN": "cache unreadable or not the planned bounds",
                "DEFERRED_SPAN": "not yet processed",
                "VALID_EVENT": "PASS (production) or CONTROL_PASS (generic-serve control)"}}


def contact_by_class():
    """Contact corroboration outcome per class, over events that REACHED the contact check."""
    out = {}
    for c in [x for x in NINE if x not in SERVES] + ["generic_serve_control"]:
        rs = [r for r in Q.jsonl(Q.REBUILD_QC) if "contact_estimate" in r and
              (r.get("class_source") or "generic_serve_control") == c]
        unc = [r for r in rs if r.get("rejection_reason") == "CONTACT_UNCERTAIN"]
        none = sum(1 for r in unc if r.get("contact_estimate") is None)
        deltas = collections.Counter(r["contact_estimate"] - r["contact_annotation"]
                                     for r in rs if r.get("contact_estimate") is not None)
        out[c] = {"reached_contact_check": len(rs), "contact_uncertain": len(unc),
                  "rate": round(len(unc) / len(rs), 4) if rs else None,
                  "no_departure_detected": none,
                  "departure_outside_3_frames": len(unc) - none,
                  "delta_estimate_minus_annotation": {str(k): v for k, v in
                                                      sorted(deltas.items())}}
    return out


def partial_snapshot():
    """The partial-run numbers, read from the frozen snapshot - never recomputed."""
    if not os.path.exists(PARTIAL_SNAPSHOT):
        return None
    d = S.load(PARTIAL_SNAPSHOT)
    lk = d["leakage"]
    c = lk["residual_dataset_source"]["classifier"]
    return {"file": rel(PARTIAL_SNAPSHOT), "sha256": D.sha256_file(PARTIAL_SNAPSHOT),
            "generated_at": d["generated_at"],
            "spans_done": d["rebuild"]["perception_spans_done"],
            "visibility_proxy_max_auc": lk["rebuilt"]["visibility_proxy"]["max_auc"],
            "class_matched_status": c.get("status"), "class_matched_auc": c.get("auc"),
            "class_matched_n": c.get("n")}


def twin_summary(ident):
    base = S.load(os.path.join(C.REP5C, "video_identity.json"))
    tw = ident["twins"]
    new = len(tw["identical_sha"]) + len(tw["same_broadcast_by_frames"]) + len(
        tw["same_match_by_name"])
    return {"bfmd_vs_serve_twins_found": new,
            "known_finebadminton_shuttleset_pairs": len(base["same_broadcast_pairs"]),
            "serve_new_duplicates_5c": len(base.get("new_duplicates") or []),
            "identical_geometry_pairs_frame_checked": len(tw["identical_geometry_checked"])}


def recheck_hashes(recorded):
    """Section 26: every artifact must still have the hash the reports record."""
    bad = {}
    for k, v in recorded.items():
        p = S.R(k)
        if not os.path.exists(p) or D.sha256_file(p) != v:
            bad[k] = v
    return bad


# ==================================================================== decision
def decide(cls, leak, cov, dups, gaps, repro, equiv, shapes_ok, split):
    """The section-27 rules as the completion brief states them (sections 15 and 29)."""
    blockers, review, limits = [], [], {}
    if cov["deferred_spans"] or cov["events"]["deferred"]:
        blockers.append("REBUILD_INCOMPLETE: %d of %d spans not yet processed (%d events)"
                        % (cov["deferred_spans"], cov["total_spans"],
                           cov["events"]["deferred"]))
    if cov["failed_spans"]:
        blockers.append("PERCEPTION_FAILED: %d spans %s" % (cov["failed_spans"],
                                                            cov["failed"][:5]))
    zero = [c for c in NINE if cls[c]["feature_ready"] == 0]
    if zero:
        blockers.append("EMPTY_CLASS: %s" % zero)
    if leak["rebuilt"]["mixture_of_generation_paths"]:
        blockers.append("MIXED_GENERATION_PATHS")
    if not shapes_ok:
        blockers.append("FEATURE_CONTRACT: a window is not [31,104] / has NaN, inf or a mask "
                        "violation")
    if gaps:
        blockers.append("PROVENANCE_INCOMPLETE: %s" % gaps)
    if dups:
        blockers.append("DUPLICATES_REMAIN: %d pairs" % len(dups))
    bad_repro = {k: v for k, v in repro.items() if isinstance(v, dict) and "recomputed" in v
                 and (v["identical"] != v["recomputed"] or not v["recomputed"])}
    if bad_repro:
        blockers.append("FEATURE_HASH_NOT_REPRODUCIBLE: %s" % {
            k: "%d/%d" % (v["identical"], v["recomputed"]) for k, v in bad_repro.items()})
    if split["video_leakage"] or split["match_leakage"] or split["cross_source_video_overlap"] \
            or split["unseen_video_leakage"]:
        blockers.append("VIDEO_OR_MATCH_LEAKAGE in the existing split")
    eqv = equiv.get("verdict") or "NOT_RUN"
    if eqv != "PASS":
        blockers.append("RALLY_EVENT_EQUIVALENCE_%s: %s" % (eqv, {
            k: "%d/%d equivalent" % (v["equivalent"], v["compared"])
            for k, v in equiv.get("by_kind", {}).items()}))
    res = leak["residual_dataset_source"]["classifier"]
    auc = res.get("auc")
    gate = ("NOT_MEASURED" if auc is None else
            "FAIL" if auc >= SUBSTANTIAL_AUC else "PASS")
    if gate == "FAIL":
        blockers.append("PIPELINE_SOURCE_LEAKAGE_SUBSTANTIAL: BFMD serves vs ShuttleSet Low "
                        "Serves through the SAME pipeline separate at grouped-CV AUC %.4f "
                        "(>= %.3f). Classes from one dataset only: %s"
                        % (auc, SUBSTANTIAL_AUC, leak["classes_from_one_dataset_only"]))
        review.append("ENGINEERING_REVIEW_REQUIRED: substantial residual source separability")
    elif gate == "NOT_MEASURED":
        blockers.append("PIPELINE_SOURCE_LEAKAGE_NOT_MEASURED: %s" % res.get("status"))
    for c in NINE:
        w = [t for t, bad in (("events < %d" % D.LIMIT_EVENTS,
                               cls[c]["feature_ready"] < D.LIMIT_EVENTS),
                              ("matches < %d" % D.LIMIT_MATCHES,
                               cls[c]["unique_matches"] < D.LIMIT_MATCHES),
                              ("players < %d" % D.LIMIT_PLAYERS,
                               cls[c]["unique_players"] < D.LIMIT_PLAYERS)) if bad]
        if split["unseen_video_coverage"][c]["events"] == 0:
            w.append("absent from the unseen-video test")
        if w:
            limits[c] = w
    status = ("NOT_READY_FOR_SPLIT" if blockers or review else
              "READY_FOR_SPLIT_WITH_LIMITATIONS" if limits else "READY_FOR_SPLIT")
    return {"status": status, "blockers": blockers, "engineering_review": review,
            "limitations": limits, "zero_classes": zero,
            "pipeline_leakage_gate": gate, "residual_dataset_source_auc": auc,
            "class_aligned_with_dataset": leak["class_aligned_with_dataset"],
            "dataset_source_confound": gate == "FAIL", "rally_event_equivalence": eqv}


# ==================================================================== the audit
def audit():
    import numpy as np
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    fp = S.load(E.FINGERPRINT)
    fp_sha = E.sha(E.FINGERPRINT)
    ident = S.load(Q.IDENTITY)
    rows = unified_rows(ident)
    ctrl = control_rows(ident)
    X = write_artifacts(rows, names, fp_sha)
    shapes_ok = bool(len(rows) == 0 or (X.shape[1:] == (S.WINDOW, len(names))
                                        and not np.isnan(X).any() and not np.isinf(X).any()
                                        and not any(S.mask_violations(x, names) for x in X)))
    counts = collections.Counter(r["class"] for r in rows)
    z = np.load(Q.U_NPZ)
    from_artifact = collections.Counter(str(c) for c in z["classes"])
    if dict(from_artifact) != dict(counts):
        raise SystemExit("class counts do not reconcile with unified_features.npz")
    repro = Q.reproducibility()
    equiv = S.load(E.EQUIV, {}) or {}
    rs = rebuild_summary()
    cov = span_coverage()
    leak, table = leakage(rows, ctrl, names)
    cls = class_stats(rows, names, ident)
    split = existing_split(rows, ident)
    dups = remaining_duplicates(rows)
    gaps = provenance_gaps(rows)
    outcomes, flick = old_vs_new_outcomes()
    hs = high_serve_state()
    twins = twin_summary(ident)
    part = partial_snapshot()
    contact = contact_by_class()
    dec = decide(cls, leak, cov, dups, gaps, repro, equiv, shapes_ok, split)
    old = S.load(D.OUT_JSON)["status"]
    manifest = {
        "generated_at": now(), "phase": "5E",
        "is_split_manifest": False, "training_performed": False,
        "note": "artifact manifest of the unified corpus - NOT a train/validation/test split",
        "rows": len(rows), "classes": {c: counts.get(c, 0) for c in NINE},
        "generation_path": GENERATION_PATH, "perception_span_kinds":
            leak["rebuilt"]["perception_span_kinds"],
        "pipeline_fingerprint": rel(E.FINGERPRINT), "pipeline_fingerprint_sha256": fp_sha,
        "artifacts": {k: rel(p) for k, p in (("features", Q.U_NPZ), ("metadata", Q.U_META),
                                              ("provenance", Q.U_PROV), ("qc", Q.U_QC),
                                              ("hashes", Q.HASHES))},
        "controls_not_in_corpus": {"bfmd_generic_serves_passing": len(ctrl),
                                   "why": "a generic serve has no High/Low/Flick subtype; used "
                                          "only as the class-matched dataset-source control"}}
    S.dump(Q.U_MANIFEST, manifest)
    hashes = artifact_hashes([Q.U_MANIFEST])
    base = leak["baseline"]
    rd = leak["residual_dataset_source"]["classifier"]
    sp = split["player_overlap"]
    split_files = [p for p in ("train", "val", "test")
                   if os.path.exists(S.R("data", "manifests", "production_stroke_%s.jsonl" % p))]
    status = collections.OrderedDict([
        ("TOTAL_SPANS", cov["total_spans"]),
        ("PROCESSED_SPANS", cov["processed_spans"]),
        ("VALID_SPANS", cov["valid_spans"]),
        ("REJECTED_SPANS", cov["rejected_spans"]),
        ("FAILED_SPANS", cov["failed_spans"]),
        ("TOTAL_FEATURE_READY_EVENTS", len(rows)),
        *[(c.upper(), counts.get(c, 0)) for c in NINE],
        ("UNIQUE_VIDEOS", len({r["canonical_video"] for r in rows})),
        ("UNIQUE_MATCHES", len({r["match"] for r in rows})),
        ("UNIQUE_PLAYERS", len({p for r in rows for p in r["players"]})),
        ("RALLY_EVENT_EQUIVALENCE", dec["rally_event_equivalence"]
         if dec["rally_event_equivalence"] in ("PASS", "FAIL")
         else "FAIL (%s)" % dec["rally_event_equivalence"]),
        ("PHASE_5D_PIPELINE_LEAKAGE_AUC",
         "%s (pose-visibility proxy, serve vs other classes; OLD_BFMD_PATH vs PERCEPTION "
         "classifier %s)" % (base["visibility_proxy"]["max_auc"], base["classifier"].get("auc"))),
        ("PHASE_5E_PARTIAL_PIPELINE_LEAKAGE_AUC",
         "%s (pose-visibility proxy at %s spans; the class-matched test was %s)" % (
             part["visibility_proxy_max_auc"], part["spans_done"],
             part["class_matched_status"]) if part else "not recorded"),
        ("PHASE_5E_FINAL_PIPELINE_LEAKAGE_AUC",
         "%s (class-matched: BFMD generic serves vs ShuttleSet Low Serves, same pipeline, "
         "grouped-CV logistic; pose-visibility proxy %s)" % (
             rd.get("auc"), leak["rebuilt"]["visibility_proxy"]["max_auc"])),
        ("PIPELINE_LEAKAGE_THRESHOLD", SUBSTANTIAL_AUC),
        ("PIPELINE_LEAKAGE_STATUS", dec["pipeline_leakage_gate"]),
        ("VIDEO_LEAKAGE", len(split["video_leakage"]) + len(split["cross_source_video_overlap"])),
        ("MATCH_LEAKAGE", len(split["match_leakage"])),
        ("UNSEEN_VIDEO_LEAKAGE", len(split["unseen_video_leakage"])),
        ("PLAYER_OVERLAP", "train/val %d, train/test %d, val/test %d, unseen/train %d, serve "
                           "sources vs BFMD %d players" % (
                               len(sp["train_val"]), len(sp["train_test"]), len(sp["val_test"]),
                               len(sp["unseen_vs_train"]), len(sp["serve_sources_vs_bfmd"]))),
        ("FEATURE_SHAPE", "[31,104]" if shapes_ok else "VIOLATION"),
        ("FEATURE_ARTIFACT_FRESH", "PENDING"),
        ("PROVENANCE_COMPLETE", "YES" if not gaps else "NO"),
        ("DUPLICATES", "%d removed, %d remaining" % (
            sum(1 for r in Q.jsonl(Q.REBUILD_QC) if r.get("rejection_reason") ==
                "DUPLICATE_EVENT"), len(dups))),
        ("BROADCAST_TWINS", "%d BFMD-vs-serve twins found; %d known FineBadminton/ShuttleSet "
                            "pairs resolved to one identity" % (
                                twins["bfmd_vs_serve_twins_found"],
                                twins["known_finebadminton_shuttleset_pairs"])),
        ("HIGH_SERVE_CONTACT_CONFIRMED", hs["contact_confirmed"]),
        ("HIGH_SERVE_CONTACT_DEFERRED", hs["deferred_awaiting_human_review"]),
        ("TRAINING", "NOT_PERFORMED"),
        ("SPLIT_MANIFESTS", "NOT_CREATED" if not split_files else "PRESENT: %s" % split_files),
        ("FINAL_STATUS", dec["status"]),
    ])
    doc = {"generated_by": "scripts/phase5e_unified_rebuild.py audit", "generated_at": now(),
           "training_performed": False, "splits_written": False, "status": status,
           "decision": dec, "rebuild": rs, "span_coverage": cov,
           "contact_by_class": contact, "partial_snapshot": part, "leakage": leak,
           "classes": cls, "existing_split_audit": split, "duplicates_remaining": dups,
           "broadcast_twins": twins,
           "provenance_gaps": gaps, "hash_reproducibility": {
               k: {kk: vv for kk, vv in v.items() if kk != "rows"} if isinstance(v, dict) else v
               for k, v in repro.items()},
           "reproducibility_hashes": {k: v["rows"] for k, v in repro.items()
                                      if isinstance(v, dict) and "rows" in v},
           "span_equivalence": {k: v for k, v in equiv.items() if k != "rows"},
           "span_equivalence_rows": equiv.get("rows", []),
           "old_vs_new_qc_outcomes": outcomes, "flick_serve_events": flick,
           "high_serve": hs, "identity": {k: v for k, v in ident.items()
                                          if k not in ("canonical_sha",)},
           "fingerprint": {k: fp.get(k) for k in ("git_head", "src_has_uncommitted_changes",
                                                  "python", "torch", "cuda", "pose_model",
                                                  "files_sha256", "resolved_thresholds",
                                                  "qc_thresholds", "span_margin")},
           "fingerprint_at_perception_sha256": E.sha(E.FINGERPRINT_AT_PERCEPTION),
           "artifact_hashes": hashes["sha256"], "manifest": manifest,
           "old_5d_status": old,
           "rights": "every source remains LICENSE_BLOCKED for production (reports/"
                     "serve_dataset_audit.json; participant consent NO, rights-cleared 0). "
                     "Technical readiness grants no licence.",
           "tests_log": open(TESTS_LOG, encoding="utf-8").read() if os.path.exists(TESTS_LOG)
           else None}
    write_csvs(doc, table)
    import phase5e_report as REP
    REP.write_all(doc, REPORTS)
    finalize(doc, REP)
    print("PHASE_5E_FINAL_STATUS")
    print("---------------------")
    for k, v in status.items():
        print("%s: %s" % (k, v))
    return doc


def finalize(doc, REP):
    """Section 26: fresh reports AND unchanged artifact hashes, or the run fails."""
    arts = [Q.U_NPZ, Q.REBUILD_NPZ, Q5C.LOW_NPZ, S.OUT_NPZ, Q5C.HIGH_NPZ]
    stale = D.stale_reports(list(REPORTS.values()), arts)
    changed = recheck_hashes(doc["artifact_hashes"])
    doc["status"]["FEATURE_ARTIFACT_FRESH"] = "NO" if stale or changed else "YES"
    doc["freshness"] = {"newest_feature_artifact_mtime": max(os.path.getmtime(p) for p in arts),
                        "report_mtimes": {rel(p): os.path.getmtime(p) for p in REPORTS.values()},
                        "stale_reports": [rel(p) for p in stale],
                        "artifacts_changed_since_hashing": sorted(changed)}
    REP.write_all(doc, REPORTS)
    if stale or changed:
        raise SystemExit("QC FAILED: stale reports %s / artifacts changed since hashing %s"
                         % (stale, sorted(changed)))


def report_only():
    """Re-render the reports from the saved JSON (e.g. after the regression log is written)."""
    import phase5e_report as REP
    doc = S.load(REPORTS["json"])
    if os.path.exists(TESTS_LOG):
        doc["tests_log"] = open(TESTS_LOG, encoding="utf-8").read()
    REP.write_all(doc, REPORTS)
    finalize(doc, REP)
    return doc


def write_csvs(doc, table):
    with io.open(REPORTS["rejections_csv"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["class", "dataset", "video", "qc_status", "rejection_reason", "count"])
        tally = collections.Counter()
        for r in Q.jsonl(Q.REBUILD_QC):
            if r.get("role") == "production":
                tally[(r["class_source"], "BFMD", r["source_event"]["source_video_id"],
                       r["qc_status"], r.get("rejection_reason") or "")] += 1
        for r in Q.jsonl(os.path.join(C.OUT5C, "low_serve", "rejected.jsonl")) + \
                Q.jsonl(Q.LOW_ACC):
            tally[("low_serve", r["dataset"], r.get("match_id") or r.get("video_id"),
                   r["qc_status"], r.get("rejection_reason") or "")] += 1
        for k, v in sorted(tally.items(), key=lambda kv: tuple(str(x) for x in kv[0])):
            w.writerow(list(k) + [v])
    with io.open(REPORTS["comparison_csv"], "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        cols = ["feature", "group", "old_mean", "unified_mean", "paired_effect_sd",
                "auc_old_vs_unified"]
        w.writerow(cols)
        for t in table:
            w.writerow([t[c] for c in cols])
