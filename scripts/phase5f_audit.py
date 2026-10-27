"""
PHASE 5F audit - both blockers, independently.

    BLOCKER 1  per-event equivalence (outputs/phase5f/equivalence_rule.json, fixed in advance)
               + the rebuild is complete + no rally-level window of a mid-rally event remains.
    BLOCKER 2  the owner's pre-registered source-independence gate
               (outputs/phase5f/source_gate_preregistration.json): G1 coverage AND G2 Cramer's V.

The source diagnostics (target = SOURCE, never stroke class; grouped CV by video / match) are
measured and reported; under the pre-registered gate they do not decide Blocker 2.
NOTHING HERE TRAINS A STROKE MODEL OR WRITES A SPLIT.
"""
from __future__ import annotations

import collections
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
import phase5e_audit as A                                               # noqa: E402
import phase5f_per_event as P                                           # noqa: E402
import phase5f_sources as SRC                                           # noqa: E402
import phase5f_qc as F                                                  # noqa: E402

R = S.R
NINE = D.NINE
REPORTS = {"rebuild": R("reports", "PHASE_5F_PER_EVENT_REBUILD_REPORT.md"),
           "equivalence": R("reports", "PHASE_5F_PER_EVENT_EQUIVALENCE.md"),
           "coverage": R("reports", "PHASE_5F_SOURCE_COVERAGE_REPORT.md"),
           "acquisition": R("reports", "PHASE_5F_DATASET_ACQUISITION_REPORT.md"),
           "leakage": R("reports", "PHASE_5F_SOURCE_LEAKAGE_REPORT.md"),
           "json": R("reports", "phase5f_readiness.json")}
U_NPZ = os.path.join(P.OUT, "unified_features.npz")
U_META = os.path.join(P.OUT, "unified_metadata.jsonl")
U_PROV = os.path.join(P.OUT, "unified_provenance.jsonl")
U_MANIFEST = os.path.join(P.OUT, "unified_manifest.json")
HASHES = os.path.join(P.OUT, "artifact_hashes.json")
GATE = os.path.join(P.OUT, "source_gate_preregistration.json")
TESTS_LOG = os.path.join(P.OUT, "all_tests.log")
DOMAINS = ("BFMD", "ShuttleSet", "BadmintonDB", "FineBadminton-20K", "Fine-Badminton", "other")
MATRIX_COLUMNS = ("BFMD", "ShuttleSet", "BadmintonDB", "Other")
COV_EVENTS, COV_MATCHES = D.LIMIT_EVENTS, D.LIMIT_MATCHES          # 30 / 3, the gate's floor
V_LIMIT = 0.5


def now():
    return P.now()


# ==================================================================== domains
def twins():
    base = S.load(os.path.join(C.REP5C, "video_identity.json"))
    return {p["finebadminton"]: p["shuttleset"] for p in base["same_broadcast_pairs"]}


def domain_of(video_path, tw=None):
    """The dataset owning the canonical source video. Broadcast twins resolve to ShuttleSet."""
    vp = (video_path or "").replace("\\", "/")
    tw = twins() if tw is None else tw
    if vp in tw:
        return "ShuttleSet"
    if vp.startswith("dataset/BFMD_data/"):
        return "BFMD"
    if "/ShuttleSet/" in vp or "shuttleset" in vp.lower():
        return "ShuttleSet"
    if "/BadmintonDB/" in vp:
        return "BadmintonDB"
    if "finebadminton/" in vp.lower():
        return "FineBadminton-20K"
    if "fine_badminton_zenodo" in vp.lower():
        return "Fine-Badminton"
    return "other"


# ==================================================================== corpus
def corpus():
    import numpy as np                                                   # noqa: F401
    ident = S.load(Q.IDENTITY)
    canon = ident["canonical_sha"]
    tw = twins()
    pbv = S.load(E.BFMD_WIN_JSON)["players_by_video"]
    ssp = A5D.ss_players()
    spans = {s["span_id"]: s for s in S.load(E.PLAN)["spans"]}
    rows = []

    def add(origin, r, x, cache, partition=None, players=None, hitter=None):
        vp = r["provenance"]["video_path"]
        rows.append({"event_id": r["event_id"], "class": r["stroke_class"],
                     "dataset": r["dataset"], "domain": domain_of(vp, tw), "origin": origin,
                     "generation": r.get("generation", "PER_EVENT_REFERENCE"),
                     "video_path": vp, "video_sha256": r["video_sha256"],
                     "canonical_video": canon.get(vp, r["video_sha256"]),
                     "match": r.get("match_id") or r.get("video_id"),
                     "players": [p for p in (players or []) if p], "hitter": hitter,
                     "side": r.get("side"), "contact_frame": r["contact_frame"],
                     "window": [r["window_start"], r["window_end"]],
                     "fps": (r.get("source_video") or {}).get("fps"),
                     "resolution": (r.get("source_video") or {}).get("resolution"),
                     "partition": partition, "cache": cache,
                     "perception_span": r.get("perception_span") or Q.PERCEPTION_SPAN["reference"],
                     "X": x, "record": r})
    bx = Q.load_npz(F.BFMD_NPZ)
    for r in Q.jsonl(F.BFMD_QC):
        if r.get("role") != "production" or r["qc_status"] != "PASS":
            continue
        e = r.get("source_event") or {}
        if r.get("generation") == "RALLY_START_RALLY_LEVEL":
            lo, _ = P.per_event_span(e["original_contact_frame"])
            assert spans[e["span_id"]]["start"] == lo, r["event_id"]
            cache = E.span_path(e["span_id"])
        else:
            cache = R(r["perception_cache"])
        add("phase5f_bfmd", r, bx[r["event_id"]], cache, e.get("old_partition"),
            [D.norm_name(p) for p in pbv.get(r["video_id"], [])],
            D.norm_name(r.get("source_player")))
    sx = Q.load_npz(F.SS_NPZ) if os.path.exists(F.SS_NPZ) else {}
    for r in Q.jsonl(F.SS_QC):
        if r["qc_status"] == "PASS":
            add("phase5f_shuttleset", r, sx[r["event_id"]], R(r["perception_cache"]), None,
                [D.norm_name(p) for p in (r.get("players_in_match") or [])])
    tx = {"phase5c_low_serve": Q.load_npz(Q5C.LOW_NPZ), "phase5b_high_serve": Q.load_npz(S.OUT_NPZ),
          "phase5c_high_serve_human": Q.load_npz(Q5C.HIGH_NPZ)}
    low_c = {c["event_id"]: c for c in S.load(C.LOW_CANDS)["candidates"]}
    for origin, r in Q.serve_records():
        m = r.get("match_id") or ssp.get("evt:" + r["event_id"].replace("xhigh_", "")) \
            or r.get("video_id")
        cache = (C.perc_path(low_c[r["event_id"]]) if origin == "phase5c_low_serve"
                 else Q.S_PERC_PATH(r))
        add(origin, dict(r, match_id=m), tx[origin][r["event_id"]], cache, None,
            [D.norm_name(p) for p in (r.get("players_in_match") or ssp.get(m) or [])])
    return rows


def controls():
    """BFMD generic serves (never a production class) - the class-matched serve control."""
    tw = twins()
    canon = S.load(Q.IDENTITY)["canonical_sha"]
    bx = Q.load_npz(F.BFMD_NPZ)
    out = []
    for r in Q.jsonl(F.BFMD_QC):
        if r.get("role") == "generic_serve_control" and r["qc_status"] == "CONTROL_PASS":
            vp = r["provenance"]["video_path"]
            out.append({"event_id": r["event_id"], "class": None, "domain": domain_of(vp, tw),
                        "canonical_video": canon.get(vp, r["video_sha256"]),
                        "match": r.get("match_id"), "fps": r["source_video"]["fps"],
                        "players": [], "X": bx[r["event_id"]], "record": r})
    return out


# ==================================================================== blocker 1
def rebuild_state():
    man = P.load_manifest()
    recs = {r["event_id"]: r for r in Q.jsonl(F.BFMD_QC)}
    processed = failed = 0
    bad = []
    for r in man:
        p = P.cache_path(r["event_id"])
        if not os.path.exists(p):
            continue
        try:
            span, by = Q._records(p)
            assert list(span) == r["per_event_span"]
            processed += 1
        except Exception as ex:                                  # noqa: BLE001 - reported
            failed += 1
            bad.append({"event_id": r["event_id"], "why": str(ex)[:200]})
    st = collections.Counter(recs.get(r["event_id"], {}).get("qc_status", "NOT_IN_QC")
                             for r in man)
    return {"target": len(man), "processed": processed, "failed": failed, "failed_rows": bad,
            "pending": len(man) - processed - failed,
            "valid": st["PASS"] + st["CONTROL_PASS"], "rejected": st["REJECTED"],
            "qc_status": dict(st),
            "reasons": dict(collections.Counter(
                recs[r["event_id"]].get("rejection_reason") for r in man
                if recs.get(r["event_id"], {}).get("qc_status") == "REJECTED")),
            "by_class": {c: dict(collections.Counter(
                recs.get(r["event_id"], {}).get("qc_status", "NOT_IN_QC") for r in man
                if (r["class"] or "generic_serve_control") == c))
                for c in sorted({r["class"] or "generic_serve_control" for r in man})}}


def blocker1(eq, rb, rows):
    mid_rally_level = [r["event_id"] for r in rows if r["dataset"] == "BFMD"
                       and r["generation"] == "RALLY_START_RALLY_LEVEL"
                       and r["event_id"] in {m["event_id"] for m in P.load_manifest()}]
    reasons = []
    if eq.get("verdict_on_samples") != "PASS":
        reasons.append("equivalence samples: %s" % eq.get("verdict_on_samples", "NOT_RUN"))
    if rb["pending"] or rb["failed"]:
        reasons.append("rebuild incomplete: %d pending, %d failed of %d"
                       % (rb["pending"], rb["failed"], rb["target"]))
    if mid_rally_level:
        reasons.append("%d rally-level windows of mid-rally events in the corpus"
                       % len(mid_rally_level))
    return {"status": "PASS" if not reasons else "FAIL", "reasons": reasons,
            "mid_rally_rally_level_windows": len(mid_rally_level)}


# ==================================================================== blocker 2
def cramers_v(rows):
    tab = collections.defaultdict(collections.Counter)
    for r in rows:
        tab[r["class"]][r["domain"]] += 1
    classes = sorted(tab)
    doms = sorted({d for v in tab.values() for d in v})
    n = sum(sum(v.values()) for v in tab.values())
    if n == 0 or len(classes) < 2 or len(doms) < 2:
        return {"V": None, "n": n, "classes": len(classes), "domains": len(doms),
                "status": "UNDEFINED (fewer than 2 classes or 2 domains)"}
    rt = {c: sum(tab[c].values()) for c in classes}
    ct = {d: sum(tab[c][d] for c in classes) for d in doms}
    chi2 = sum((tab[c][d] - rt[c] * ct[d] / n) ** 2 / (rt[c] * ct[d] / n)
               for c in classes for d in doms)
    v = math.sqrt(chi2 / (n * (min(len(classes), len(doms)) - 1)))
    return {"V": round(v, 4), "chi2": round(chi2, 3), "n": n, "classes": len(classes),
            "domains": len(doms), "table": {c: dict(tab[c]) for c in classes}}


def coverage(rows):
    cells = {}
    for c in NINE:
        for dmn in DOMAINS:
            rs = [r for r in rows if r["class"] == c and r["domain"] == dmn]
            cells[(c, dmn)] = {"windows": len(rs), "matches": len({r["match"] for r in rs}),
                               "meets_floor": len(rs) >= COV_EVENTS
                               and len({r["match"] for r in rs}) >= COV_MATCHES}
    g1 = {}
    for c in NINE:
        ok = [d for d in DOMAINS if cells[(c, d)]["meets_floor"]]
        present = [d for d in DOMAINS if cells[(c, d)]["windows"]]
        g1[c] = {"domains_meeting_floor": ok, "domains_present": present,
                 "pass": len(ok) >= 2}
    return cells, g1


# the static acquisition knowledge behind CANDIDATE / NOT_AVAILABLE (verified in this phase)
CANDIDATE_NOTES = {
    ("low_serve", "BFMD"): ("CANDIDATE", "918 BFMD serves (833 generic + 85 flick-labelled hits) "
                            "await the serve-subtype human review (serve_review_app.py); 0 "
                            "reviewed. Phase 5A measured the generic ones as short serves, which "
                            "is evidence for review, never a label"),
    ("high_serve", "BFMD"): ("NOT_AVAILABLE", "no subtype label, and 0 of 833 generic serves "
                             "propose high (Phase 5A)"),
    ("flick_serve", "ShuttleSet"): ("NOT_AVAILABLE", "ShuttleSet's long serve covers high AND "
                                    "flick (REVIEW_REQUIRED); no flick label exists"),
    ("high_serve", "FineBadminton-20K"): ("CANDIDATE", "228 explicit high serves (249 with the "
                                          "Zenodo 21) await human contact marks "
                                          "(high_serve_contact_app.py); 0 confirmed"),
    ("high_serve", "Fine-Badminton"): ("CANDIDATE", "21 explicit High Serve, human contact "
                                       "required; < 30 even if all pass"),
    ("flick_serve", "BadmintonDB"): ("CANDIDATE", "45 explicit Flick-Serve on 9 videos of ONE "
                                     "player pair (Ginting-Momota); alignment REVIEW 9/9 and no "
                                     "contact frame (StrokeBegin/End only) -> needs alignment "
                                     "resolution + human contact"),
    ("low_serve", "BadmintonDB"): ("NOT_AVAILABLE", "generic Serve only"),
    ("high_serve", "BadmintonDB"): ("NOT_AVAILABLE", "generic Serve only"),
    ("flick_serve", "FineBadminton-20K"): ("NOT_AVAILABLE", "flick appears only as the "
                                           "contradictory 'high+flick' label"),
    ("low_serve", "FineBadminton-20K"): ("NOT_AVAILABLE", "'short serve' is undocumented "
                                         "(REVIEW_REQUIRED)"),
}
NON_SERVE_NOTES = {
    "BadmintonDB": ("CANDIDATE", "CLASSIFIED labels on 9 local videos, but ONE player pair, "
                    "alignment REVIEW 9/9 and no contact frame"),
    "FineBadminton-20K": ("NOT_AVAILABLE", "no approved label mapping for its non-serve "
                          "vocabulary in config/stroke_attribute_schema.json"),
    "Fine-Badminton": ("NOT_AVAILABLE", "no approved label mapping for its non-serve "
                       "vocabulary"),
}


def matrix(cells):
    """class x {BFMD, ShuttleSet, BadmintonDB, Other}: VERIFIED / CANDIDATE / NOT_AVAILABLE."""
    out = {}
    for c in NINE:
        row = {}
        for col in MATRIX_COLUMNS:
            doms = (col,) if col != "Other" else ("FineBadminton-20K", "Fine-Badminton", "other")
            n = sum(cells[(c, d)]["windows"] for d in doms)
            m = sum(cells[(c, d)]["matches"] for d in doms)
            if n:
                row[col] = {"status": "VERIFIED", "windows": n, "matches": m,
                            "note": "feature-ready [31,104] windows in the Phase 5F corpus"}
                continue
            notes = [CANDIDATE_NOTES.get((c, d)) for d in doms if CANDIDATE_NOTES.get((c, d))]
            if c not in ("high_serve", "low_serve", "flick_serve"):
                notes += [NON_SERVE_NOTES[d] for d in doms if d in NON_SERVE_NOTES]
                if col == "ShuttleSet":
                    notes.append(("CANDIDATE", "sampled (350/class, 36 aligned matches); "
                                  "per-event perception queued after the rebuild"))
            cand = [n_ for n_ in notes if n_[0] == "CANDIDATE"]
            row[col] = {"status": "CANDIDATE" if cand else "NOT_AVAILABLE", "windows": 0,
                        "matches": 0,
                        "note": "; ".join(t for _, t in (cand or notes)) or
                                "no labelled source event with usable video"}
        out[c] = row
    return out


def blocker2(g1, v):
    reasons = []
    failing = [c for c, x in g1.items() if not x["pass"]]
    if failing:
        reasons.append("G1 coverage: %s lack >= 2 domains with >= %d windows from >= %d matches"
                       % (failing, COV_EVENTS, COV_MATCHES))
    if v["V"] is None:
        reasons.append("G2 undefined: %s" % v["status"])
    elif v["V"] >= V_LIMIT:
        reasons.append("G2 association: Cramer's V %.4f >= %.1f" % (v["V"], V_LIMIT))
    return {"status": "PASS" if not reasons else "FAIL", "reasons": reasons,
            "g1_failing_classes": failing, "cramers_v": v["V"]}


# ==================================================================== source diagnostics
def diagnostics(rows, ctrl, names):
    """Target = SOURCE (BFMD vs ShuttleSet). Grouped CV by video, and by match."""
    out = {}
    bf = [r for r in rows if r["domain"] == "BFMD"]
    ss = [r for r in rows if r["domain"] == "ShuttleSet"]
    shared_classes = [c for c in NINE if any(r["class"] == c for r in bf)
                      and any(r["class"] == c for r in ss)]
    pool_b = [r for r in bf if r["class"] in shared_classes]
    pool_s = [r for r in ss if r["class"] in shared_classes]
    out["shared_classes"] = shared_classes
    out["pooled_by_video"] = A.diagnostic(pool_b, pool_s, names, "BFMD", "SHUTTLESET")
    out["pooled_by_match"] = A.diagnostic(pool_b, pool_s, names, "BFMD", "SHUTTLESET",
                                          group_key="match")
    out["video_equals_match"] = all(len({r["match"] for r in rows if r["canonical_video"] == v})
                                    == 1 for v in {r["canonical_video"] for r in rows})
    out["per_class"] = {c: A.diagnostic([r for r in bf if r["class"] == c],
                                        [r for r in ss if r["class"] == c], names,
                                        "BFMD_" + c, "SHUTTLESET_" + c)
                        for c in shared_classes}
    low = [r for r in ss if r["class"] == "low_serve"]
    out["serve_control_5e_style"] = A.diagnostic(ctrl, low, names, "BFMD_GENERIC_SERVE",
                                                 "SHUTTLESET_LOW_SERVE")
    shared_players = ({p for r in bf for p in r["players"]} & {p for r in ss for p in r["players"]})
    out["shared_players"] = sorted(shared_players)
    out["player_matched"] = A.diagnostic(
        [r for r in pool_b if r["hitter"] in shared_players],
        [r for r in pool_s if set(r["players"]) & shared_players], names,
        "BFMD_SHARED_PLAYERS", "SHUTTLESET_SHARED_PLAYER_MATCHES")
    out["frame_rate_matched"] = A.diagnostic(
        [r for r in pool_b if r["fps"] == 30.0], [r for r in pool_s if r["fps"] == 30.0], names,
        "BFMD_30FPS", "SHUTTLESET_30FPS")
    out["camera_source_matched"] = {
        "status": "NOT_AVAILABLE",
        "why": "no tournament broadcast is shared between the domains (BFMD %s, ShuttleSet %s) "
               "and every video is 1280x720, so no camera/source-matched subset exists beyond "
               "resolution" % (sorted({y for r in bf for y in Q._years(r["match"])}),
                               sorted({y for r in ss for y in Q._years(r["match"])}))}
    return out


# ==================================================================== artifacts
def write_artifacts(rows, names, fp_sha):
    import numpy as np
    keys = [r["event_id"] for r in rows]
    if len(set(keys)) != len(keys):
        raise SystemExit("duplicate event id in the Phase 5F corpus")
    X = (np.stack([r["X"] for r in rows]).astype(np.float32) if rows
         else np.zeros((0, S.WINDOW, len(names)), np.float32))
    np.savez_compressed(U_NPZ, keys=np.array(keys),
                        classes=np.array([r["class"] for r in rows]),
                        domains=np.array([r["domain"] for r in rows]), X=X)
    with io.open(U_META, "w", encoding="utf-8") as fm, io.open(U_PROV, "w", encoding="utf-8") \
            as fp_:
        for i, r in enumerate(rows):
            rec = r["record"]
            fm.write(json.dumps({
                "row": i, "event_id": r["event_id"], "class": r["class"],
                "dataset": r["dataset"], "source_domain": r["domain"], "origin": r["origin"],
                "generation": r["generation"], "perception_span": r["perception_span"],
                "perception_cache": S.rel(r["cache"]), "video_path": r["video_path"],
                "video_sha256": r["video_sha256"], "canonical_video": r["canonical_video"],
                "match_id": r["match"], "players_in_match": r["players"],
                "hitter": r["hitter"], "side": r["side"], "contact_frame": r["contact_frame"],
                "contact_frame_source": rec.get("contact_frame_source"),
                "contact_frame_status": rec.get("contact_frame_status"),
                "window": r["window"], "fps": r["fps"], "feature_shape": list(r["X"].shape),
                "qc_status": rec["qc_status"],
                "existing_bfmd_split_partition": r["partition"],
                "pipeline_fingerprint_sha256": rec.get("pipeline_fingerprint_sha256") or fp_sha},
                ensure_ascii=False) + "\n")
            fp_.write(json.dumps({"row": i, "event_id": r["event_id"], "origin": r["origin"],
                                  "provenance": rec["provenance"],
                                  "source_event": rec.get("source_event"),
                                  "source_label": rec.get("source_label"),
                                  "label_basis": rec.get("label_basis"),
                                  "contact_evidence": rec.get("contact_evidence")},
                                 ensure_ascii=False, default=str) + "\n")
    return X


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
                      ("domain", r["domain"] != "other"), ("cache", os.path.exists(r["cache"]))):
            if not ok:
                gaps[k] += 1
        if r["origin"].startswith("phase5f") and not rec.get("pipeline_fingerprint_sha256"):
            gaps["pipeline_fingerprint_sha256"] += 1
    return dict(gaps)


def artifact_hashes():
    paths = [U_NPZ, U_META, U_PROV, U_MANIFEST, F.BFMD_QC, F.BFMD_NPZ, F.SS_QC, F.SS_NPZ,
             F.EQUIV, P.MANIFEST, P.EQ_SAMPLE, SRC.SS_SAMPLE, SRC.BFMD_EXTRA, GATE,
             F.EQUIV_RULE, P.RESET_DOC, Q5C.LOW_NPZ, S.OUT_NPZ, Q5C.HIGH_NPZ,
             P.FINGERPRINT_AT_START]
    doc = {"generated_at": now(), "sha256": {}}
    for p in paths:
        if os.path.exists(p):
            doc["sha256"][S.rel(p)] = D.sha256_file(p)
    S.dump(HASHES, doc)
    return doc["sha256"]


# ==================================================================== the audit
def inventory():
    """Coverage matrix from whatever exists now (usable before every stage has run)."""
    rows = corpus()
    cells, g1 = coverage(rows)
    doc = {"generated_at": now(), "matrix": matrix(cells), "g1": g1,
           "cramers_v": cramers_v(rows)}
    S.dump(os.path.join(P.OUT, "source_inventory.json"), doc)
    for c, row in doc["matrix"].items():
        print("%-12s %s" % (c, {k: (v["status"], v["windows"]) for k, v in row.items()}))
    return doc


def audit():
    import numpy as np
    nm = F.names()
    fp_sha = E.sha(P.FINGERPRINT)
    rows = corpus()
    ctrl = controls()
    X = write_artifacts(rows, nm, fp_sha)
    shapes_ok = bool(len(rows) == 0 or (X.shape[1:] == (S.WINDOW, len(nm))
                                        and np.isfinite(X).all()
                                        and not any(S.mask_violations(x, nm) for x in X)))
    eq = S.load(F.EQUIV, {}) or {}
    rb = rebuild_state()
    b1 = blocker1(eq, rb, rows)
    cells, g1 = coverage(rows)
    v = cramers_v(rows)
    b2 = blocker2(g1, v)
    mtx = matrix(cells)
    diag = diagnostics(rows, ctrl, nm)
    split = A.existing_split(rows, S.load(Q.IDENTITY))
    gaps = provenance_gaps(rows)
    hs = A.high_serve_state()
    counts = collections.Counter(r["class"] for r in rows)
    split_files = [p for p in ("train", "val", "test")
                   if os.path.exists(R("data", "manifests", "production_stroke_%s.jsonl" % p))]
    S.dump(U_MANIFEST, {"generated_at": now(), "phase": "5F", "is_split_manifest": False,
                        "training_performed": False, "rows": len(rows),
                        "classes": {c: counts.get(c, 0) for c in NINE},
                        "domains": dict(collections.Counter(r["domain"] for r in rows)),
                        "generations": dict(collections.Counter(r["generation"] for r in rows)),
                        "note": "artifact manifest of the Phase 5F corpus - NOT a split"})
    hashes = artifact_hashes()
    limits = {c: w for c, w in {
        c: [t for t, bad in (("events < 30", counts.get(c, 0) < 30),
                             ("absent from the unseen-video test",
                              split["unseen_video_coverage"][c]["events"] == 0)) if bad]
        for c in NINE}.items() if w}
    crit = []
    if not shapes_ok:
        crit.append("FEATURE_CONTRACT")
    if gaps:
        crit.append("PROVENANCE_INCOMPLETE %s" % gaps)
    if split["video_leakage"] or split["match_leakage"] or split["unseen_video_leakage"]:
        crit.append("VIDEO_OR_MATCH_LEAKAGE")
    if split_files:
        crit.append("SPLIT_FILES_PRESENT %s" % split_files)
    status = ("NOT_READY_FOR_SPLIT" if b1["status"] != "PASS" or b2["status"] != "PASS" or crit
              else "READY_FOR_SPLIT_WITH_LIMITATIONS" if limits else "READY_FOR_SPLIT")

    def dom_line(d):
        return ", ".join("%s %d" % (c, cells[(c, d)]["windows"]) for c in NINE
                         if cells[(c, d)]["windows"]) or "none"

    def cross(c):
        x = g1[c]
        return ("YES (%s)" % ", ".join("%s %d" % (d, cells[(c, d)]["windows"])
                                       for d in x["domains_meeting_floor"]) if x["pass"] else
                "NO (present: %s)" % (", ".join("%s %d" % (d, cells[(c, d)]["windows"])
                                                for d in x["domains_present"]) or "none"))
    pooled = diag["pooled_by_video"]
    st = collections.OrderedDict([
        ("PER_EVENT_REBUILD", "%d of %d per-event caches; %d rally-level windows of mid-rally "
                              "events in the corpus" % (rb["processed"], rb["target"],
                                                        b1["mid_rally_rally_level_windows"])),
        ("TOTAL_TARGET_EVENTS", rb["target"]),
        ("PROCESSED", rb["processed"]),
        ("VALID", rb["valid"]),
        ("REJECTED", rb["rejected"]),
        ("FAILED", rb["failed"]),
        ("RALLY_EVENT_EQUIVALENCE", b1["status"]),
        ("EQUIVALENT_EVENTS", eq.get("equivalent_events")),
        ("NON_EQUIVALENT_EVENTS", eq.get("non_equivalent_events")),
        ("SOURCE_CLASS_COVERAGE", "G1 %s (classes without 2 qualifying domains: %s); G2 "
                                  "Cramer's V %s (limit %.1f)" % (
                                      "PASS" if not b2["g1_failing_classes"] else "FAIL",
                                      ", ".join(b2["g1_failing_classes"]) or "none", v["V"],
                                      V_LIMIT)),
        ("BFMD", dom_line("BFMD")),
        ("SHUTTLESET", dom_line("ShuttleSet")),
        ("BADMINTONDB", dom_line("BadmintonDB")),
        ("OTHER", ", ".join("%s: %s" % (d, dom_line(d)) for d in
                            ("FineBadminton-20K", "Fine-Badminton", "other")
                            if dom_line(d) != "none") or "none"),
        ("HIGH_SERVE_CROSS_SOURCE", cross("high_serve")),
        ("FLICK_SERVE_CROSS_SOURCE", cross("flick_serve")),
        ("LOW_SERVE_CROSS_SOURCE", cross("low_serve")),
        ("SOURCE_LEAKAGE_AUC", "%s (BFMD vs ShuttleSet over the classes both hold, grouped by "
                               "video; reported - the pre-registered gate is G1+G2)"
         % pooled.get("auc", pooled.get("status"))),
        ("SOURCE_LEAKAGE_THRESHOLD", "%s (Phase 5E large-effect rule; reported, not gating)"
         % A.SUBSTANTIAL_AUC),
        ("PLAYER_MATCHED_SOURCE_AUC", diag["player_matched"].get(
            "auc", diag["player_matched"].get("status"))),
        ("FRAME_RATE_MATCHED_SOURCE_AUC", diag["frame_rate_matched"].get(
            "auc", diag["frame_rate_matched"].get("status"))),
        ("VIDEO_LEAKAGE", len(split["video_leakage"]) + len(split["cross_source_video_overlap"])),
        ("MATCH_LEAKAGE", len(split["match_leakage"])),
        ("UNSEEN_VIDEO_LEAKAGE", len(split["unseen_video_leakage"])),
        ("HIGH_SERVE_CONFIRMED", hs["contact_confirmed"]),
        ("HIGH_SERVE_DEFERRED", hs["deferred_awaiting_human_review"]),
        ("FEATURE_SHAPE", "[31,104]" if shapes_ok else "VIOLATION"),
        ("PROVENANCE_COMPLETE", "YES" if not gaps else "NO"),
        ("TRAINING", "NOT_PERFORMED"),
        ("SPLIT_MANIFESTS", "NOT_CREATED" if not split_files else "PRESENT"),
        ("FINAL_STATUS", status),
    ])
    doc = {"generated_by": "scripts/phase5f_audit.py", "generated_at": now(),
           "training_performed": False, "splits_written": False, "status": st,
           "blocker_1": b1, "blocker_2": b2, "critical": crit, "limitations": limits,
           "rebuild": rb, "equivalence": {k: v_ for k, v_ in eq.items() if k != "rows"},
           "equivalence_rows": eq.get("rows", []), "reset_test": S.load(P.RESET_DOC, {}),
           "coverage_cells": {"%s|%s" % k: v_ for k, v_ in cells.items()}, "g1": g1,
           "cramers_v": v, "matrix": mtx, "diagnostics": diag, "existing_split_audit": split,
           "provenance_gaps": gaps, "high_serve": hs,
           "counts": {c: counts.get(c, 0) for c in NINE},
           "domains": dict(collections.Counter(r["domain"] for r in rows)),
           "generations": dict(collections.Counter(r["generation"] for r in rows)),
           "gate_preregistration": S.load(GATE), "gate_sha256": D.sha256_file(GATE),
           "equivalence_rule_sha256": D.sha256_file(F.EQUIV_RULE),
           "acquisition": acquisition_summary(),
           "incidents": [S.load(x) for x in sorted(
               os.path.join(P.OUT, f) for f in os.listdir(P.OUT) if f.startswith("INCIDENT_"))],
           "artifact_hashes": hashes,
           "rights": "every source remains LICENSE_BLOCKED for production; technical readiness "
                     "grants no licence; licence metadata unchanged",
           "tests_log": open(TESTS_LOG, encoding="utf-8").read() if os.path.exists(TESTS_LOG)
           else None}
    import phase5f_report as REP
    REP.write_all(doc, REPORTS)
    finalize(doc, REP)
    print("PHASE_5F_STATUS")
    print("---------------")
    for k, v_ in st.items():
        print("%s: %s" % (k, v_))
    return doc


def acquisition_summary():
    ss = S.load(SRC.SS_SAMPLE_DOC, {})
    ssq = Q.jsonl(F.SS_QC)
    ex = Q.jsonl(SRC.BFMD_EXTRA)
    bq = {r["event_id"]: r for r in Q.jsonl(F.BFMD_QC)}
    return {"shuttleset_sample": ss,
            "shuttleset_qc": {c: dict(collections.Counter(r["qc_status"] for r in ssq
                                                          if r.get("class_source") == c))
                              for c in SRC.NON_SERVE},
            "shuttleset_reasons": dict(collections.Counter(r.get("rejection_reason") for r in ssq
                                                           if r["qc_status"] == "REJECTED")),
            "bfmd_extra_flick": {"events": len(ex), "qc": dict(collections.Counter(
                bq.get(c["event_id"], {}).get("qc_status", "NOT_IN_QC") for c in ex))}}


def finalize(doc, REP):
    arts = [U_NPZ, F.BFMD_NPZ, Q5C.LOW_NPZ, S.OUT_NPZ, Q5C.HIGH_NPZ] + (
        [F.SS_NPZ] if os.path.exists(F.SS_NPZ) else [])
    stale = D.stale_reports([p for k, p in REPORTS.items()], arts)
    changed = A.recheck_hashes(doc["artifact_hashes"])
    doc["freshness"] = {"stale_reports": [S.rel(p) for p in stale],
                        "artifacts_changed_since_hashing": sorted(changed)}
    REP.write_all(doc, REPORTS)
    if stale or changed:
        raise SystemExit("QC FAILED: stale %s / changed %s" % (stale, sorted(changed)))


def report_only():
    import phase5f_report as REP
    doc = S.load(REPORTS["json"])
    if os.path.exists(TESTS_LOG):
        doc["tests_log"] = open(TESTS_LOG, encoding="utf-8").read()
    REP.write_all(doc, REPORTS)
    finalize(doc, REP)
    return doc


if __name__ == "__main__":
    {"audit": audit, "inventory": inventory, "report": report_only}[sys.argv[1]]()
