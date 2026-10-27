"""
PHASE 5G - unified multi-source 9-class corpus: assembly + readiness audit. NO TRAINING.

    .venv313/Scripts/python.exe scripts/phase5g_corpus.py contact     # contact-rule evaluation
    .venv313/Scripts/python.exe scripts/phase5g_corpus.py build       # source corpora + unified
    .venv313/Scripts/python.exe scripts/phase5g_corpus.py audit       # gates, reports, status

SOURCES
    A  Phase 5F feature-ready corpus WITHOUT the 5F ShuttleSet stroke acquisition:
       BFMD (per-event rebuild + rally-start windows proven equivalent + 27 extra flick serves)
       and the reference serves (ShuttleSet Low Serve, cross-annotated High Serve).
    B  FineBadminton-20K (audit: outputs/phase5f/finebadminton20k).
    C  ShuttleSet non-serve strokes - the cross-source acquisition the repository owner
       approved in Phase 5F (350/class, 36 aligned matches), perceived per event.
    A + C is exactly the Phase 5F corpus; nothing is counted twice.

GATES
    Contact: outputs/phase5g/contact_gate_preregistration.json (fixed before evaluation).
    Source independence: outputs/phase5f/source_gate_preregistration.json (G1 coverage +
    G2 Cramer's V < 0.5) - the pre-registered gate. A grouped source AUC is reported with a
    bootstrap CI; the brief's "AUC < 0.5" is not the pre-registered value and is unattainable
    for an orientation-free AUC, so it is reported, never silently substituted.
"""
from __future__ import annotations

import collections
import csv
import datetime
import hashlib
import io
import json
import math
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402

R = S.R
OUT = R("outputs", "phase5g")
CONTACT_GATE = os.path.join(OUT, "contact_gate_preregistration.json")
CONTACT_DOC = os.path.join(OUT, "contact_validation.json")
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def jl(p):
    if not os.path.exists(p):
        return []
    with io.open(p, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for b in iter(lambda: fh.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


# ==================================================================== contact rule
def _metrics(pairs):
    """pairs: [(estimate | None, reference)] -> the pre-registered metrics."""
    n = len(pairs)
    err = [e - r for e, r in pairs if e is not None]
    ae = sorted(abs(x) for x in err)
    within = lambda k: round(100.0 * sum(1 for x in ae if x <= k) / n, 2) if n else None  # noqa
    return {"n": n, "with_estimate": len(err), "failure_rate_pct":
            round(100.0 * (n - len(err)) / n, 2) if n else None,
            "median_signed_error": statistics.median(err) if err else None,
            "mean_absolute_error": round(sum(ae) / len(ae), 3) if ae else None,
            "p90_absolute_error": ae[int(0.9 * (len(ae) - 1))] if ae else None,
            "within_1_pct": within(1), "within_3_pct": within(3), "within_5_pct": within(5)}


def contact():
    """
    AUTO_CONTACT_V1 against the INDEPENDENT reference: BFMD human-annotated contacts, on
    windows perceived with per-event-equivalent state. The estimate is the one qc_one already
    computed with the search window centred on the annotation (optimistic). Every event that
    reached the contact step counts; a missing estimate is a miss.
    """
    gate = S.load(CONTACT_GATE)
    rows = []
    # mid-rally: Phase 5F per-event QC; rally-start (+ extra flick): the same file carries them
    for r in jl(R("outputs", "phase5f", "bfmd_qc.jsonl")):
        if "contact_estimate" not in r or r.get("contact_annotation") is None:
            continue
        cls = r.get("class_source") or "generic_serve_control"
        rows.append({"event_id": r["event_id"], "class": cls,
                     "generation": r.get("generation"), "reference": r["contact_annotation"],
                     "estimate": r.get("contact_estimate")})
    allp = [(x["estimate"], x["reference"]) for x in rows]
    per = {c: _metrics([(x["estimate"], x["reference"]) for x in rows if x["class"] == c])
           for c in sorted({x["class"] for x in rows})}
    m = _metrics(allp)
    verdict = ("PASS" if m["n"] and m["within_3_pct"] >= 90.0 else "FAIL")
    # circular comparison, information only
    circ = []
    for r in jl(R("outputs", "phase5c", "low_serve", "accepted.jsonl")) + \
            jl(R("outputs", "phase5f", "shuttleset_qc.jsonl")):
        if r.get("qc_status") == "PASS" and r.get("contact_estimate") is not None:
            circ.append((r["contact_estimate"], r["contact_frame"]))
    pending = sum(1 for r in jl(R("outputs", "phase5f", "bfmd_qc.jsonl"))
                  if r["qc_status"] == "PENDING_PERCEPTION")
    doc = {"generated_at": now(), "gate_sha256": sha256(CONTACT_GATE),
           "rule": gate["candidate_rule"]["id"], "reference": "BFMD human-annotated contacts",
           "events_pending_perception": pending, "overall": m, "per_class": per,
           "gate": gate["gate"], "verdict": verdict,
           "interim": bool(pending),
           "circular_shuttleset_comparison": dict(
               _metrics(circ), note="CIRCULAR - these contacts were accepted because this "
                                    "estimator agreed within +-3; agreement is guaranteed by "
                                    "construction and says nothing about accuracy"),
           "consequence": ("no FineBadminton event receives an automatic contact; contacts "
                           "can only come from human marks" if verdict == "FAIL" else
                           "AUTO_CONTACT_V1 may propose FineBadminton contacts")}
    os.makedirs(OUT, exist_ok=True)
    S.dump(CONTACT_DOC, doc)
    print(verdict, m)
    for c, v in per.items():
        print("  %-22s n=%5d within3=%s%% fail=%s%%" % (c, v["n"], v["within_3_pct"],
                                                      v["failure_rate_pct"]))
    return doc


# ==================================================================== sources
SOURCES = {"source_a": "Phase 5F corpus without the ShuttleSet stroke acquisition: BFMD "
                       "(per-event + equivalent rally-start + 27 extra flick) and the reference "
                       "serves (ShuttleSet Low Serve, cross-annotated High Serve)",
           "finebadminton20k": "FineBadminton-20K @ iLearn-Lab/Finebadminton-20K 72cae601",
           "source_c": "ShuttleSet non-serve strokes - the Phase 5F owner-approved cross-source "
                       "acquisition (350/class, 36 alignment-PASS matches), perceived per event"}
RELEASE = {"BFMD": {"version": "dataset/BFMD_data (local release)", "commit": None},
           "ShuttleSet": {"version": "ShuttleSet (KDD 2023) main release, local copy "
                                     "badminton_dataset/raw/shuttleset_main", "commit": None},
           "FineBadminton-20K": {"version": "iLearn-Lab/Finebadminton-20K",
                                 "commit": "72cae601e08c83ee8ec7e19f8fd7850e9158af7d"}}
META_COLS = ["event_id", "source", "source_dataset", "source_version", "source_commit",
             "source_video_id", "source_match_id", "source_player_id", "source_annotation_id",
             "source_label", "production_label", "contact_method", "contact_frame",
             "feature_artifact", "feature_row", "pipeline_fingerprint", "provenance_status",
             "license_status", "canonical_video", "source_domain", "partition_existing",
             "players"]


def five_f_rows():
    import phase5f_audit as FA
    return FA.corpus()


def meta_row(src, r, artifact, i, fp_sha):
    rec = r["record"]
    pv = rec.get("provenance") or {}
    ds = r["dataset"]
    rel = RELEASE.get(ds) or (RELEASE["ShuttleSet"] if "ShuttleSet" in ds else {})
    return {"event_id": r["event_id"], "source": src, "source_dataset": ds,
            "source_version": (rel or {}).get("version"), "source_commit": (rel or {}).get("commit"),
            "source_video_id": rec.get("video_id"), "source_match_id": r["match"],
            "source_player_id": rec.get("source_player"),
            "source_annotation_id": pv.get("source_row"),
            "source_label": rec.get("source_label"), "production_label": r["class"],
            "contact_method": "%s (%s)" % (rec.get("contact_frame_source"),
                                           rec.get("contact_frame_status")),
            "contact_frame": r["contact_frame"], "feature_artifact": S.rel(artifact),
            "feature_row": i, "pipeline_fingerprint": rec.get("pipeline_fingerprint_sha256")
            or fp_sha, "provenance_status": "COMPLETE" if (
                pv.get("source_file") and pv.get("source_row") and r["video_sha256"]) else
            "INCOMPLETE", "license_status": pv.get("rights_status"),
            "canonical_video": r["canonical_video"], "source_domain": r["domain"],
            "partition_existing": r["partition"], "players": r["players"]}


def write_source(name, rows, fp_sha, rejected=None, extra=None, base=None, description=None):
    import numpy as np
    d = os.path.join(base or OUT, name)
    os.makedirs(d, exist_ok=True)
    npz = os.path.join(d, "features.npz")
    X = (np.stack([r["X"] for r in rows]).astype(np.float32) if rows
         else np.zeros((0, 31, 104), np.float32))
    np.savez_compressed(npz, keys=np.array([r["event_id"] for r in rows]),
                        classes=np.array([r["class"] for r in rows]), X=X)
    metas = [meta_row(name, r, npz, i, fp_sha) for i, r in enumerate(rows)]
    with io.open(os.path.join(d, "metadata.jsonl"), "w", encoding="utf-8") as fh:
        for m in metas:
            fh.write(json.dumps(m, ensure_ascii=False) + "\n")
    with io.open(os.path.join(d, "provenance.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(META_COLS)
        for m in metas:
            w.writerow([json.dumps(m[c], ensure_ascii=False) if isinstance(m[c], list)
                        else m[c] for c in META_COLS])
    qcrows = [{"event_id": r["event_id"], "status": "FEATURE_READY", "reason": "",
               "class": r["class"]} for r in rows] + (rejected or [])
    with io.open(os.path.join(d, "qc.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event_id", "class", "status", "reason"])
        for q in qcrows:
            w.writerow([q["event_id"], q.get("class"), q["status"], q.get("reason")])
    summ = {"source": name, "description": description or SOURCES[name], "generated_at": now(),
            "feature_ready": len(rows),
            "by_class": dict(collections.Counter(r["class"] for r in rows)),
            "rejected": len(rejected or []),
            "rejection_reasons": dict(collections.Counter(q.get("reason") for q in
                                                          (rejected or []))),
            "features_sha256": sha256(npz), **(extra or {})}
    S.dump(os.path.join(d, "summary.json"), summ)
    return summ, metas


def fb_source():
    """FineBadminton: the honest ladder RAW -> MAPPED -> CONTACT_VALIDATED -> ... -> READY."""
    import finebadminton20k_audit as FB
    ev = FB.load_events()
    contact = S.load(CONTACT_DOC)
    pilot = {r["event_id"]: r for r in jl(FB.PILOT_QC)}
    rej = []
    for e in ev:
        if not e["production_class"]:
            reason = "NOT_MAPPED_%s" % e["mapping_status"]
        elif e["broadcast_twin_of"]:
            reason = "BROADCAST_TWIN_OF_SHUTTLESET (same footage; not independent evidence)"
        else:
            reason = ("CONTACT_NOT_VALIDATED (AUTO_CONTACT_V1 %s its pre-registered gate; no "
                      "human contact marks exist)" % contact.get("verdict"))
        if e["event_id"] in pilot and e["production_class"]:
            reason += "; pilot perceived, existing QC: %s" % pilot[e["event_id"]].get(
                "contract_reason")
        rej.append({"event_id": e["event_id"], "class": e["production_class"],
                    "status": "REJECTED", "reason": reason})
    ladder = {"RAW_ANNOTATIONS": len(ev),
              "MAPPED_ANNOTATIONS": sum(1 for e in ev if e["production_class"]),
              "MAPPED_INDEPENDENT (not on twin videos)": sum(
                  1 for e in ev if e["production_class"] and not e["broadcast_twin_of"]),
              "CONTACT_VALIDATED": 0,
              "PERCEPTION_PROCESSED (pilot, feasibility only)": sum(
                  1 for r in pilot.values() if r.get("perception") == "OK"),
              "FEATURE_READY": 0}
    return rej, ladder


def build():
    """Source corpora (A, B, C) and the unified corpus - feature-ready events only."""
    import numpy as np
    import phase5f_per_event as P
    fp_sha = sha256(P.FINGERPRINT) if os.path.exists(P.FINGERPRINT) else None
    rows = five_f_rows()
    a = [r for r in rows if r["origin"] != "phase5f_shuttleset"]
    c = [r for r in rows if r["origin"] == "phase5f_shuttleset"]
    import phase5f_qc as F5
    ssq = jl(F5.SS_QC)
    rej_c = [{"event_id": r["event_id"], "class": r.get("class_source"), "status":
              r["qc_status"], "reason": r.get("rejection_reason")} for r in ssq
             if r["qc_status"] != "PASS"]
    bq = jl(F5.BFMD_QC)
    rej_a = [{"event_id": r["event_id"], "class": r.get("class_source"), "status":
              r["qc_status"], "reason": r.get("rejection_reason")} for r in bq
             if r["qc_status"] not in ("PASS", "CONTROL_PASS") and r.get("role") == "production"]
    sa, ma = write_source("source_a", a, fp_sha, rej_a)
    rej_b, ladder = fb_source()
    sb, mb = write_source("finebadminton20k", [], fp_sha, rej_b, {"ladder": ladder})
    sc, mc = write_source("source_c", c, fp_sha, rej_c, {
        "pending_perception": sum(1 for r in ssq if r["qc_status"] == "PENDING_PERCEPTION")})
    # unified = A + B + C feature-ready (B contributes nothing it has not earned)
    uni = a + c
    d = os.path.join(OUT, "unified")
    os.makedirs(d, exist_ok=True)
    keys = [r["event_id"] for r in uni]
    assert len(set(keys)) == len(keys), "duplicate event id across sources"
    X = (np.stack([r["X"] for r in uni]).astype(np.float32) if uni
         else np.zeros((0, 31, 104), np.float32))
    np.savez_compressed(os.path.join(d, "unified_features.npz"), keys=np.array(keys),
                        classes=np.array([r["class"] for r in uni]),
                        sources=np.array(["source_c" if r["origin"] == "phase5f_shuttleset"
                                          else "source_a" for r in uni]),
                        X=X)
    metas = [dict(m, unified_row=i) for i, m in enumerate(ma + mc)]
    with io.open(os.path.join(d, "unified_metadata.jsonl"), "w", encoding="utf-8") as fh:
        for m in metas:
            fh.write(json.dumps(m, ensure_ascii=False) + "\n")
    with io.open(os.path.join(d, "unified_provenance.csv"), "w", encoding="utf-8",
                 newline="") as fh:
        w = csv.writer(fh)
        w.writerow(META_COLS + ["unified_row"])
        for m in metas:
            w.writerow([json.dumps(m[k], ensure_ascii=False) if isinstance(m[k], list) else m[k]
                        for k in META_COLS] + [m["unified_row"]])
    with io.open(os.path.join(d, "unified_qc.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event_id", "source", "class", "qc_status", "shape", "fingerprint"])
        for r, m in zip(uni, metas):
            w.writerow([r["event_id"], m["source"], r["class"], r["record"]["qc_status"],
                        list(r["X"].shape), m["pipeline_fingerprint"]])
    print({"source_a": sa["feature_ready"], "finebadminton20k": sb["feature_ready"],
           "source_c": sc["feature_ready"], "unified": len(uni)})
    return {"a": a, "c": c, "uni": uni, "summaries": {"source_a": sa, "finebadminton20k": sb,
                                                      "source_c": sc}, "ladder": ladder}


# ==================================================================== audit
CONTENT_KEYS = ("config/unified_pipeline.yaml", "configs/tracking.yaml", "person_detector",
                "racket_detector", "shuttle_detector", "court_model", "feature_builder",
                "court_frame", "stroke_inference_adapters", "unified_pipeline",
                "contact_local_court", "qc_5b", "qc_5c")
GATE_5F = R("outputs", "phase5f", "source_gate_preregistration.json")
REPORTS = {"main": R("reports", "PHASE_5G_UNIFIED_CORPUS_REPORT.md"),
           "classes": R("reports", "PHASE_5G_CLASS_DISTRIBUTION.csv"),
           "sources": R("reports", "PHASE_5G_SOURCE_DISTRIBUTION.csv"),
           "leakage": R("reports", "PHASE_5G_SOURCE_LEAKAGE.md"),
           "contact": R("reports", "PHASE_5G_CONTACT_VALIDATION.md"),
           "dedup": R("reports", "PHASE_5G_DEDUPLICATION.csv"),
           "provenance": R("reports", "PHASE_5G_PROVENANCE.md"),
           "rights": R("reports", "PHASE_5G_RIGHTS_STATUS.md"),
           "readiness": R("reports", "PHASE_5G_TRAINING_READINESS.md"),
           "status": os.path.join(OUT, "phase5g_final_status.json")}


def content_fingerprint(fp):
    body = {"files": {k: fp["files_sha256"].get(k) for k in CONTENT_KEYS},
            "pose_model": fp.get("pose_model"), "resolved_thresholds":
                fp.get("resolved_thresholds"), "qc_thresholds": fp.get("qc_thresholds")}
    return hashlib.sha256(json.dumps(body, sort_keys=True, default=str).encode()).hexdigest()


def fingerprints():
    fp5e = S.load(R("outputs", "phase5e", "pipeline_fingerprint.json"))
    fp5f = S.load(R("outputs", "phase5f", "pipeline_fingerprint.json"))
    rep = S.load(R("outputs", "phase5e", "hash_reproducibility.json"), {}) or {}
    c5e, c5f = content_fingerprint(fp5e), content_fingerprint(fp5f)
    return {"phase5e_content": c5e, "phase5f_content": c5f, "identical": c5e == c5f,
            "reference_serves": {k: "%s/%s identical" % (v.get("identical"), v.get("recomputed"))
                                 for k, v in rep.items() if isinstance(v, dict)},
            "content_keys": list(CONTENT_KEYS) + ["pose_model", "resolved_thresholds",
                                                  "qc_thresholds"],
            "torch": fp5f.get("torch"), "cuda": fp5f.get("cuda"), "python": fp5f.get("python"),
            "git_head": fp5f.get("git_head"), "pose_model": fp5f.get("pose_model"),
            "files_sha256": {k: fp5f["files_sha256"].get(k) for k in CONTENT_KEYS},
            "note": "the fingerprint FILES carry a generation timestamp, so their sha256 "
                    "differs per stage; the CONTENT fingerprint (every perception input, the "
                    "feature builder, the QC code, pose model and thresholds) is what must "
                    "match. Reference serves predate the fingerprint and are covered by the "
                    "Phase 5E bit-identical recomputation under today's code."}


def dedup_rows(uni):
    import finebadminton20k_audit as FB
    import phase5e_audit as A
    out = []
    dups = A.remaining_duplicates([{"canonical_video": r["canonical_video"], "side": r["side"],
                                    "contact_frame": r["contact_frame"],
                                    "event_id": r["event_id"]} for r in uni])
    for a_, b_ in dups:
        out.append({"event_id": b_, "source": "unified", "duplicate_of": a_,
                    "duplicate_type": "EXACT_DUPLICATE", "duplicate_confidence": "HIGH",
                    "evidence": "same canonical video, side, contact within 15 frames"})
    cs = S.load(R("outputs", "phase5f", "finebadminton20k", "contact_semantics.json"))
    tw = FB.twins()
    for r in cs["rows"]:
        out.append({"event_id": r["event_id"], "source": "finebadminton20k",
                    "duplicate_of": "ShuttleSet:%s@frame%d" % (tw[r["video"]], r["ss_frame"]),
                    "duplicate_type": "BROADCAST_TWIN", "duplicate_confidence": "HIGH",
                    "evidence": "FB video frame-identical to the ShuttleSet video (Phase 5A) and "
                                "rally-aligned; ShuttleSet stroke within the FB span +-30"})
    dup = S.load(FB.DUPES)
    for r in dup["rows"]:
        if r["verdict"] in ("SAME_PLAYERS_DIFFERENT_MATCH", "SAME_MATCH_CANDIDATE_UNVERIFIED"):
            out.append({"event_id": "fb20k_video_%s" % r["fb_video"], "source": "finebadminton20k",
                        "duplicate_of": "%s:%s" % (r["dataset"], r["match"]),
                        "duplicate_type": "UNRELATED" if r["verdict"] ==
                        "SAME_PLAYERS_DIFFERENT_MATCH" else "SAME_MATCH_DIFFERENT_SOURCE",
                        "duplicate_confidence": "HIGH" if r["verdict"] ==
                        "SAME_PLAYERS_DIFFERENT_MATCH" else "UNVERIFIED (no video)",
                        "evidence": r["evidence"]})
    for r in uni:
        if r["origin"] == "phase5b_high_serve":
            out.append({"event_id": r["event_id"], "source": "source_a",
                        "duplicate_of": "FineBadminton-20K label on the same ShuttleSet video",
                        "duplicate_type": "SAME_VIDEO_DIFFERENT_ANNOTATION",
                        "duplicate_confidence": "HIGH",
                        "evidence": "cross-annotated High Serve (Phase 5B): FineBadminton "
                                    "subtype + ShuttleSet corroborated contact; one window"})
    return out, len(dups)


def bootstrap_auc(rows_a, rows_b, names, group_key="canonical_video", reps=500, seed=7):
    """Grouped-CV source AUC and a bootstrap 95% CI resampling GROUPS (videos)."""
    import numpy as np
    import phase5e_audit as A
    from sklearn.metrics import roc_auc_score
    if min(len(rows_a), len(rows_b)) < 5:
        return {"status": "INSUFFICIENT", "n": [len(rows_a), len(rows_b)]}
    Xa, Xb = A.window_means(rows_a), A.window_means(rows_b)
    X = np.vstack([Xa, Xb])
    y = np.r_[np.zeros(len(Xa)), np.ones(len(Xb))]
    g = np.array([r[group_key] for r in rows_a] + [r[group_key] for r in rows_b])
    p, folds = A._grouped_cv(X, y, g)
    auc = roc_auc_score(y, p)
    rng = np.random.default_rng(seed)
    groups = sorted(set(g))
    idx = {k: np.where(g == k)[0] for k in groups}
    bs = []
    for _ in range(reps):
        pick = rng.choice(groups, size=len(groups), replace=True)
        ii = np.concatenate([idx[k] for k in pick])
        if len(set(y[ii])) == 2:
            u = roc_auc_score(y[ii], p[ii])
            bs.append(max(u, 1 - u))
    bs.sort()
    return {"status": "OK", "n": [len(rows_a), len(rows_b)], "groups": len(groups),
            "folds": folds, "auc": round(float(max(auc, 1 - auc)), 4),
            "ci95": [round(float(bs[int(0.025 * len(bs))]), 4),
                     round(float(bs[int(0.975 * len(bs)) - 1]), 4)] if bs else None,
            "bootstrap_reps": len(bs)}


def class_flag(n, m):
    if n < 30 or m < 3:
        return "CRITICALLY_LOW"
    if m < 9:
        return "LOW"
    return "ADEQUATE"


def audit():
    import phase5e_audit as A
    import phase5f_audit as FA
    from src.stroke import feature_builder as FBld
    names = list(FBld.FEATURE_NAMES)
    b = build()
    uni, a, c = b["uni"], b["a"], b["c"]
    contact_doc = S.load(CONTACT_DOC)
    fpi = fingerprints()
    dedup, n_dup = dedup_rows(uni)
    for r in uni:
        r["source"] = "source_c" if r["origin"] == "phase5f_shuttleset" else "source_a"
    # ---- distribution
    dist = {}
    for cl in NINE:
        rs = [r for r in uni if r["class"] == cl]
        dist[cl] = {"source_a": sum(1 for r in rs if r["source"] == "source_a"),
                    "finebadminton20k": 0,
                    "source_c": sum(1 for r in rs if r["source"] == "source_c"),
                    "combined": len(rs), "videos": len({r["canonical_video"] for r in rs}),
                    "matches": len({r["match"] for r in rs}),
                    "players": len({p for r in rs for p in r["players"]}),
                    "domains": dict(collections.Counter(r["domain"] for r in rs))}
        dist[cl]["flag"] = class_flag(dist[cl]["combined"], dist[cl]["matches"])
    counts = [v["combined"] for v in dist.values()]
    imbalance = {"min": min(counts), "median": statistics.median(counts), "max": max(counts),
                 "ratio_max_over_min": (round(max(counts) / min(counts), 2) if min(counts)
                                        else None),
                 "weakest": min(dist, key=lambda k: dist[k]["combined"])}
    # ---- source independence (the pre-registered 5F gate) + reported AUCs
    cells, g1 = FA.coverage(uni)
    v = FA.cramers_v(uni)
    b2 = FA.blocker2(g1, v)
    shared = [cl for cl in NINE if any(r["class"] == cl and r["domain"] == "BFMD" for r in uni)
              and any(r["class"] == cl and r["domain"] == "ShuttleSet" for r in uni)]
    bf = [r for r in uni if r["domain"] == "BFMD" and r["class"] in shared]
    ss = [r for r in uni if r["domain"] == "ShuttleSet" and r["class"] in shared]
    pooled = bootstrap_auc(bf, ss, names)
    pooled_match = bootstrap_auc(bf, ss, names, group_key="match")
    per_class = {cl: bootstrap_auc([r for r in bf if r["class"] == cl],
                                   [r for r in ss if r["class"] == cl], names, reps=200)
                 for cl in shared}
    shared_pl = ({p for r in bf for p in r["players"]} & {p for r in ss for p in r["players"]})
    player_m = bootstrap_auc([r for r in bf if r["hitter"] in shared_pl],
                             [r for r in ss if set(r["players"]) & shared_pl], names, reps=200)
    fps_m = bootstrap_auc([r for r in bf if r["fps"] == 30.0],
                          [r for r in ss if r["fps"] == 30.0], names, reps=200)
    p5f = S.load(R("reports", "phase5f_readiness.json"), {}) or {}
    p5f_status = p5f.get("status", {})
    # ---- leakage / unseen
    split = A.existing_split(uni, S.load(R("outputs", "phase5e", "video_identity.json")))
    unseen = {cl: (split["unseen_video_coverage"][cl] if split["unseen_video_coverage"][cl][
        "events"] else "NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS") for cl in NINE}
    # ---- gates
    rights = {"BFMD": "LICENSE_BLOCKED", "ShuttleSet": "LICENSE_BLOCKED",
              "FineBadminton-20K": "LICENSE_BLOCKED (Apache-2.0 card field; no LICENSE/NOTICE "
                                   "file in the dataset release; BWF broadcast video)",
              "license_status_values_in_corpus": dict(collections.Counter(
                  (r["record"].get("provenance") or {}).get("rights_status") for r in uni))}
    gaps = FA.provenance_gaps(uni)
    shapes_ok = all(tuple(r["X"].shape) == (31, 104) for r in uni)
    gates = collections.OrderedDict([
        ("all_9_classes_present", all(dist[cl]["combined"] > 0 for cl in NINE)),
        ("every_event_31x104", shapes_ok),
        ("contact_validated", all((r["record"].get("contact_frame_status") or "").startswith(
            "VALIDATED") for r in uni)),
        ("common_pipeline_fingerprint", fpi["identical"]),
        ("provenance_complete", not gaps),
        ("qc_passes", all(r["record"]["qc_status"] == "PASS" for r in uni)),
        ("duplicates_resolved", n_dup == 0),
        ("video_leakage_0", not (split["video_leakage"] or split["cross_source_video_overlap"])),
        ("match_leakage_0", not split["match_leakage"]),
        ("source_leakage_gate_passes", b2["status"] == "PASS"),
        ("class_coverage_acceptable", all(dist[cl]["flag"] != "CRITICALLY_LOW" for cl in NINE)),
        ("unseen_video_strategy_defined", False),
        ("rights_permit_training", False),
        ("phase5f_complete", not FA.rebuild_state()["pending"] and not any(
            r["qc_status"] == "PENDING_PERCEPTION" for r in jl(R("outputs", "phase5f",
                                                                 "shuttleset_qc.jsonl"))))])
    technical = [k for k, ok in gates.items() if not ok and k != "rights_permit_training"]
    final = ("READY_FOR_TRAINING" if all(gates.values()) else
             "TECHNICALLY_READY_RIGHTS_BLOCKED" if not technical else "NOT_READY_FOR_TRAINING")
    doc = {"generated_at": now(), "training_performed": False, "splits_created": False,
           "sources": SOURCES, "summaries": b["summaries"], "fb_ladder": b["ladder"],
           "distribution": dist, "imbalance": imbalance, "contact": contact_doc,
           "fingerprint": fpi, "dedup_count": n_dup, "dedup_rows": len(dedup),
           "dedup_types": dict(collections.Counter(d["duplicate_type"] for d in dedup)),
           "source_gate": {"preregistration": S.load(GATE_5F), "sha256": sha256(GATE_5F),
                           "g1": g1, "cramers_v": v, "verdict": b2},
           "source_auc": {"pooled_by_video": pooled, "pooled_by_match": pooled_match,
                          "per_class": per_class, "player_matched": player_m,
                          "frame_rate_matched": fps_m, "shared_classes": shared,
                          "shared_players": sorted(shared_pl)},
           "history": {"phase5e_class_matched_auc": 0.8024,
                       "phase5f": {"SOURCE_LEAKAGE_AUC": p5f_status.get("SOURCE_LEAKAGE_AUC"),
                                   "SOURCE_CLASS_COVERAGE": p5f_status.get(
                                       "SOURCE_CLASS_COVERAGE"),
                                   "FINAL_STATUS": p5f_status.get("FINAL_STATUS"),
                                   "generated_at": p5f.get("generated_at")}},
           "threshold_note": "The brief quotes 'AUC < 0.5 as pre-registered'. The "
                             "pre-registered Blocker-2 gate (sha above) is G1 coverage + G2 "
                             "Cramer's V < 0.5; AUC 0.7142 is the Phase 5E large-effect "
                             "reference, reported not gating. An orientation-free AUC cannot "
                             "be below 0.5, so 'AUC < 0.5' could never pass. The pre-registered "
                             "gate is applied unchanged.",
           "existing_split": split, "unseen": unseen, "provenance_gaps": gaps,
           "rights": rights, "gates": gates, "technical_failures": technical,
           "technical_status": "TECHNICALLY_READY" if not technical else "NOT_TECHNICALLY_READY",
           "rights_status": "LICENSE_BLOCKED", "final_status": final}
    import phase5g_report as REP
    REP.write_all(doc, uni, dedup, REPORTS)
    print(REP.summary(doc))
    return doc


if __name__ == "__main__":
    {"contact": contact, "build": build, "audit": audit}[sys.argv[1]]()
