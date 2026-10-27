"""
PHASE 5H - multi-source production dataset construction: assembly + gates. NO TRAINING.

    .venv313/Scripts/python.exe scripts/phase5h_corpus.py source-c   # audit Source C candidates
    .venv313/Scripts/python.exe scripts/phase5h_corpus.py audit      # sources, unified, gates

SOURCES (brief section 2)
    A  Phase 5F feature-ready corpus, ShuttleSet stroke acquisition excluded: BFMD (per-event +
       equivalent rally-start + 27 extra flick) and the reference serves (ShuttleSet Low Serve,
       cross-annotated High Serve). Imported, never reprocessed.
    B  The ShuttleSet stroke acquisition approved in Phase 5F (350/class target).
    C  Admitted only if it passes the source/provenance requirements; audited by `source-c`.
    FineBadminton-20K  REFERENCE_ONLY unless rights are cleared AND human contacts exist.
    A + B is exactly the Phase 5F corpus.

GATES - the frozen ones, unchanged: Blocker-2 = outputs/phase5f/source_gate_preregistration.json
(G1 coverage + G2 Cramer's V < 0.5); contact = outputs/phase5g/contact_gate_preregistration.json.
AUC is diagnostic only. No split is written and nothing is trained unless every gate passes.
"""
from __future__ import annotations

import collections
import csv
import io
import json
import os
import statistics
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for _p in (ROOT, os.path.join(ROOT, "scripts")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import phase5b_serve_seed as S                                          # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5g_corpus as G                                              # noqa: E402

R = S.R
OUT = R("outputs", "phase5h")
SOURCE_C_DOC = os.path.join(OUT, "source_c_audit.json")
NINE = G.NINE
STATUS = os.path.join(OUT, "phase5h_final_status.json")
REPORTS = {"main": R("reports", "PHASE_5H_MULTI_SOURCE_CORPUS.md"),
           "matrix": R("reports", "PHASE_5H_CLASS_SOURCE_MATRIX.csv"),
           "classes": R("reports", "PHASE_5H_CLASS_DISTRIBUTION.csv"),
           "leakage": R("reports", "PHASE_5H_SOURCE_LEAKAGE.md"),
           "dedup": R("reports", "PHASE_5H_DEDUPLICATION.csv"),
           "provenance": R("reports", "PHASE_5H_PROVENANCE.md"),
           "rights": R("reports", "PHASE_5H_RIGHTS_STATUS.md"),
           "split": R("reports", "PHASE_5H_SPLIT_READINESS.md"),
           "status": STATUS}


# ==================================================================== source C
def badmintondb_facts():
    rows = [json.loads(l) for l in io.open(S.MANIFEST, encoding="utf-8") if '"BadmintonDB"' in l]
    rows = [r for r in rows if r["dataset"] == "BadmintonDB"]
    matches = sorted({r["match_id"] for r in rows})
    players = sorted({D.norm_name(p) for r in rows for p in (r.get("players_in_match") or [])})
    reg = S.load(R("config", "serve_source_registry.json"))
    entry = next(s for s in reg["sources"] if (s.get("id") or "") == "BadmintonDB"
                 or "BadmintonDB" in (s.get("name") or ""))
    return {"matches": matches, "players": players, "events": len(rows),
            "classified": dict(collections.Counter(r["stroke_class"] for r in rows
                                                   if r.get("stroke_class"))),
            "alignment": dict(collections.Counter(
                (r.get("provenance") or {}).get("video", {}).get("alignment") for r in rows)),
            "rights": dict(collections.Counter(
                (r.get("rights_reference") or {}).get("rights_status") for r in rows)),
            "annotation": entry.get("annotation"), "licence_statement":
                entry.get("licence_statement"), "original_video_note":
                entry.get("original_video_note"), "video_availability":
                entry.get("video_availability")}


def source_c():
    """
    Every remaining candidate for an independent Source C, against the brief's section-13
    requirements (licence, provenance, vocabulary, contact, video, duplicates, independence).
    BadmintonDB is the only one with local video; its matches are rally-timed against every
    ShuttleSet / FineBadminton match of the same two players.
    """
    import finebadminton20k_analysis as AN
    import finebadminton20k_audit as FB
    bd = badmintondb_facts()
    oth = AN.other_matches()
    fbv = AN.fb_videos()
    bd_players = set(bd["players"])
    indep = []
    for m in bd["matches"]:
        a = AN.rally_starts_other("BadmintonDB", m)
        for ds in ("ShuttleSet", "ShuttleSet22"):
            for om, o in oth.get(ds, {}).items():
                if len(set(o["players"]) & bd_players) >= 2:
                    al = AN.rally_alignment(a, AN.rally_starts_other(ds, om))
                    indep.append({"badmintondb_match": m, "other": "%s:%s" % (ds, om),
                                  **al, "same_match": bool(al["fraction"] is not None
                                                           and al["fraction"] >= AN.ALIGN_SAME
                                                           and al["fb_rallies"] >= AN.ALIGN_MIN)})
        for v, fv in fbv.items():
            if len(fv["players"] & bd_players) >= 2:
                al = AN.rally_alignment(a, AN.rally_starts_fb(v))
                indep.append({"badmintondb_match": m, "other": "FineBadminton-20K:%s" % v, **al,
                              "same_match": bool(al["fraction"] is not None
                                                 and al["fraction"] >= AN.ALIGN_SAME
                                                 and al["fb_rallies"] >= AN.ALIGN_MIN)})
    contact = S.load(G.CONTACT_DOC)
    req = collections.OrderedDict([
        ("licence_rights_permit_production", False),
        ("provenance_documented", True),
        ("label_vocabulary_mapped", bool(bd["classified"])),
        ("contact_frame_available_or_validated",
         (bd["annotation"] or {}).get("contact_frame") not in (None, "unavailable")
         or contact.get("verdict") == "PASS"),
        ("continuous_video_available", True),
        ("annotation_to_video_alignment_verified",
         set(bd["alignment"]) == {"FRAME_ALIGNMENT_PASS"}),
        ("independent_of_existing_sources", not any(x["same_match"] for x in indep)),
        ("player_diversity", len(bd["players"]) > 2)])
    candidates = [
        {"dataset": "BadmintonDB", "verdict": "NOT_ADMITTED", "requirements": req,
         "why": [k for k, ok in req.items() if not ok], "facts": bd,
         "independence_checks": indep},
        {"dataset": "FineBadminton-20K", "verdict": "REFERENCE_ONLY",
         "why": ["LICENSE_BLOCKED (no rights decision)",
                 "automatic contact rule %s its frozen gate (%s%% within +-3)" % (
                     contact.get("verdict"), contact.get("overall", {}).get("within_3_pct")),
                 "0 human contact marks"]},
        {"dataset": "Fine-Badminton (Zenodo)", "verdict": "NOT_ADMITTED",
         "why": ["interval-only annotations, no contact frame", "21 High Serve only (< 30)",
                 "CC BY-NC vs cc-by-4.0 conflict; LICENSE_BLOCKED"]},
        {"dataset": "VideoBadminton", "verdict": "NOT_ADMITTED",
         "why": ["hit-to-hit clips: 0 pre-contact frames, a 31-frame window is impossible"]},
        {"dataset": "ShuttleSet22 / S2", "verdict": "NOT_ADMITTED",
         "why": ["no published video"]}]
    doc = {"generated_at": G.now(), "admitted": [c["dataset"] for c in candidates
                                                 if c["verdict"] == "ADMITTED"],
           "candidates": candidates}
    os.makedirs(OUT, exist_ok=True)
    S.dump(SOURCE_C_DOC, doc)
    for c in candidates:
        print(c["dataset"], c["verdict"], c["why"])
    print("BadmintonDB independence:", collections.Counter(
        (x["other"].split(":")[0], x["same_match"]) for x in indep))
    return doc


# ==================================================================== build + audit
DESCRIPTIONS = {
    "source_a": "Phase 5F feature-ready corpus without the ShuttleSet stroke acquisition: BFMD "
                "(per-event + rally-start + 27 extra flick) and reference serves (ShuttleSet "
                "Low Serve, cross-annotated High Serve). Imported, not reprocessed.",
    "source_b": "ShuttleSet stroke acquisition approved in Phase 5F (350/class target, 36 "
                "alignment-PASS matches), perceived per event through the unified pipeline.",
    "source_c": "No admitted source (see outputs/phase5h/source_c_audit.json).",
    "finebadminton20k": "REFERENCE_ONLY: LICENSE_BLOCKED, automatic contact failed, 0 human "
                        "contacts - 0 events can enter the production corpus."}


def incidents():
    out = []
    for d in (R("outputs", "phase5f"), R("outputs", "phase5g"), OUT):
        if os.path.isdir(d):
            for f in sorted(os.listdir(d)):
                if f.startswith("INCIDENT_"):
                    x = S.load(os.path.join(d, f))
                    out.append({"file": S.rel(os.path.join(d, f)), "incident": x.get("incident"),
                                "resolved": bool(x.get("resolution"))})
    return out


def class_source_v(uni):
    """Cramer's V of class x Source (A/B) - reported beside the frozen class x domain gate."""
    import phase5f_audit as FA
    return FA.cramers_v([{"class": r["class"], "domain": r["h_source"]} for r in uni])


def audit():
    import numpy as np
    import phase5e_audit as A
    import phase5f_audit as FA
    from src.stroke import feature_builder as FBld
    names = list(FBld.FEATURE_NAMES)
    import phase5f_per_event as P
    fp_sha = G.sha256(P.FINGERPRINT) if os.path.exists(P.FINGERPRINT) else None
    rows = G.five_f_rows()
    for r in rows:
        r["h_source"] = "source_b" if r["origin"] == "phase5f_shuttleset" else "source_a"
    a = [r for r in rows if r["h_source"] == "source_a"]
    b = [r for r in rows if r["h_source"] == "source_b"]
    import phase5f_qc as F5
    ssq = G.jl(F5.SS_QC)
    bq = G.jl(F5.BFMD_QC)
    rej_a = [{"event_id": r["event_id"], "class": r.get("class_source"), "status":
              r["qc_status"], "reason": r.get("rejection_reason")} for r in bq
             if r["qc_status"] not in ("PASS", "CONTROL_PASS") and r.get("role") == "production"]
    rej_b = [{"event_id": r["event_id"], "class": r.get("class_source"), "status":
              r["qc_status"], "reason": r.get("rejection_reason")} for r in ssq
             if r["qc_status"] != "PASS"]
    rej_fb, ladder = G.fb_source()
    src_c = S.load(SOURCE_C_DOC)
    summ = {}
    summ["source_a"], ma = G.write_source("source_a", a, fp_sha, rej_a, base=OUT,
                                          description=DESCRIPTIONS["source_a"])
    summ["source_b"], mb = G.write_source(
        "source_b", b, fp_sha, rej_b, base=OUT, description=DESCRIPTIONS["source_b"],
        extra={"target_per_class": 350, "sampled": dict(collections.Counter(
            r.get("class_source") for r in ssq)), "pending_perception": sum(
            1 for r in ssq if r["qc_status"] == "PENDING_PERCEPTION")})
    summ["source_c"], _ = G.write_source("source_c", [], fp_sha, [], base=OUT,
                                         description=DESCRIPTIONS["source_c"],
                                         extra={"admitted": src_c["admitted"]})
    summ["finebadminton20k"], _ = G.write_source(
        "finebadminton20k", [], fp_sha, rej_fb, base=OUT,
        description=DESCRIPTIONS["finebadminton20k"], extra={"ladder": ladder,
                                                             "status": "REFERENCE_ONLY"})
    uni = a + b
    d = os.path.join(OUT, "unified")
    os.makedirs(d, exist_ok=True)
    keys = [r["event_id"] for r in uni]
    assert len(set(keys)) == len(keys), "duplicate event id across sources"
    X = (np.stack([r["X"] for r in uni]).astype(np.float32) if uni
         else np.zeros((0, 31, 104), np.float32))
    np.savez_compressed(os.path.join(d, "unified_features.npz"), keys=np.array(keys),
                        classes=np.array([r["class"] for r in uni]),
                        sources=np.array([r["h_source"] for r in uni]), X=X)
    for m_, src in ((ma, "source_a"), (mb, "source_b")):
        for m in m_:
            m["source"] = src
    metas = [dict(m, unified_row=i) for i, m in enumerate(ma + mb)]
    with io.open(os.path.join(d, "unified_metadata.jsonl"), "w", encoding="utf-8") as fh:
        for m in metas:
            fh.write(json.dumps(m, ensure_ascii=False) + "\n")
    with io.open(os.path.join(d, "unified_provenance.csv"), "w", encoding="utf-8",
                 newline="") as fh:
        w = csv.writer(fh)
        w.writerow(G.META_COLS + ["unified_row"])
        for m in metas:
            w.writerow([json.dumps(m[k], ensure_ascii=False) if isinstance(m[k], list) else m[k]
                        for k in G.META_COLS] + [m["unified_row"]])
    with io.open(os.path.join(d, "unified_qc.csv"), "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["event_id", "source", "class", "qc_status", "shape", "fingerprint"])
        for r, m in zip(uni, metas):
            w.writerow([r["event_id"], m["source"], r["class"], r["record"]["qc_status"],
                        list(r["X"].shape), m["pipeline_fingerprint"]])
    # ---- distribution, matrix, gates
    dist = {}
    for cl in NINE:
        rs = [r for r in uni if r["class"] == cl]
        dist[cl] = {"source_a": sum(1 for r in rs if r["h_source"] == "source_a"),
                    "source_b": sum(1 for r in rs if r["h_source"] == "source_b"),
                    "source_c": 0, "finebadminton20k": 0, "total": len(rs),
                    "videos": len({r["canonical_video"] for r in rs}),
                    "matches": len({r["match"] for r in rs}),
                    "players": len({p for r in rs for p in r["players"]}),
                    "domains": dict(collections.Counter(r["domain"] for r in rs))}
        dist[cl]["flag"] = G.class_flag(dist[cl]["total"], dist[cl]["matches"])
        dist[cl]["missing_source_cells"] = [s for s in ("source_a", "source_b", "source_c")
                                            if not dist[cl][s]]
    cells, g1 = FA.coverage(uni)
    v_dom = FA.cramers_v(uni)
    v_src = class_source_v(uni)
    gate = FA.blocker2(g1, v_dom)
    shared = [cl for cl in NINE if any(r["class"] == cl and r["domain"] == "BFMD" for r in uni)
              and any(r["class"] == cl and r["domain"] == "ShuttleSet" for r in uni)]
    bf = [r for r in uni if r["domain"] == "BFMD" and r["class"] in shared]
    ss = [r for r in uni if r["domain"] == "ShuttleSet" and r["class"] in shared]
    shared_pl = ({p for r in bf for p in r["players"]} & {p for r in ss for p in r["players"]})
    auc = {"pooled_by_video": G.bootstrap_auc(bf, ss, names),
           "pooled_by_match": G.bootstrap_auc(bf, ss, names, group_key="match"),
           "player_matched": G.bootstrap_auc([r for r in bf if r["hitter"] in shared_pl],
                                             [r for r in ss if set(r["players"]) & shared_pl],
                                             names, reps=200),
           "frame_rate_matched": G.bootstrap_auc([r for r in bf if r["fps"] == 30.0],
                                                 [r for r in ss if r["fps"] == 30.0], names,
                                                 reps=200),
           "per_class": {cl: G.bootstrap_auc([r for r in bf if r["class"] == cl],
                                             [r for r in ss if r["class"] == cl], names, reps=200)
                         for cl in shared}, "shared_classes": shared,
           "shared_players": sorted(shared_pl)}
    dedup, n_dup = G.dedup_rows(uni)
    split = A.existing_split(uni, S.load(R("outputs", "phase5e", "video_identity.json")))
    unseen = {cl: (split["unseen_video_coverage"][cl] if split["unseen_video_coverage"][cl][
        "events"] else "NO_UNSEEN_VIDEO_EVALUATION") for cl in NINE}
    fpi = G.fingerprints()
    inc = incidents()
    contact = S.load(G.CONTACT_DOC)
    gaps = FA.provenance_gaps(uni)
    rb = FA.rebuild_state()
    phase5f_done = not rb["pending"] and not rb["failed"] and not any(
        r["qc_status"] == "PENDING_PERCEPTION" for r in ssq)
    rights = {"source_a": "LICENSE_BLOCKED (BFMD: BWF broadcast; ShuttleSet: BWF broadcast)",
              "source_b": "LICENSE_BLOCKED (ShuttleSet: BWF broadcast)",
              "source_c": "n/a (none admitted)",
              "finebadminton20k": "LICENSE_BLOCKED (Apache-2.0 card field only; BWF broadcast)",
              "values_in_corpus": dict(collections.Counter(
                  (r["record"].get("provenance") or {}).get("rights_status") for r in uni))}
    gates = collections.OrderedDict([
        ("all_9_classes_meaningful_coverage", all(dist[cl]["flag"] != "CRITICALLY_LOW"
                                                  for cl in NINE)),
        ("contact_validated", all((r["record"].get("contact_frame_status") or "").startswith(
            "VALIDATED") for r in uni)),
        ("every_event_31x104", all(tuple(r["X"].shape) == (31, 104) for r in uni)),
        ("same_pipeline_fingerprint", fpi["identical"]),
        ("provenance_complete", not gaps),
        ("qc_passed", all(r["record"]["qc_status"] == "PASS" for r in uni)),
        ("duplicates_resolved", n_dup == 0),
        ("video_leakage_0", not (split["video_leakage"] or split["cross_source_video_overlap"])),
        ("match_leakage_0", not split["match_leakage"]),
        ("cramers_v_below_0_5_frozen_gate", gate["status"] == "PASS"),
        ("unseen_video_strategy_exists", all(not isinstance(u, str) for u in unseen.values())),
        ("rights_permit_production", False),
        ("phase5f_complete", phase5f_done),
        ("no_unresolved_integrity_incident", not any(not i["resolved"] for i in inc))])
    technical = [k for k, ok in gates.items() if not ok and k != "rights_permit_production"]
    final = "READY_FOR_SPLIT" if all(gates.values()) else "NOT_READY_FOR_SPLIT"
    doc = {"generated_at": G.now(), "training_performed": False, "splits_created": False,
           "descriptions": DESCRIPTIONS, "summaries": summ, "source_c_audit": src_c,
           "fb_ladder": ladder, "distribution": dist,
           "class_source_matrix": {cl: {s: dist[cl][s] for s in ("source_a", "source_b",
                                                                   "source_c")} for cl in NINE},
           "cramers_v": {"frozen_gate_class_x_domain": v_dom, "class_x_source_AB": v_src,
                         "method": "Pearson chi-square of the contingency table, V = sqrt(chi2 / "
                                   "(n (min(r,c)-1))), no continuity correction",
                         "gate_file": S.rel(G.GATE_5F), "gate_sha256": G.sha256(G.GATE_5F)},
           "g1": g1, "source_gate": gate, "auc_diagnostic": auc, "dedup_count": n_dup,
           "dedup_types": dict(collections.Counter(x["duplicate_type"] for x in dedup)),
           "existing_split": split, "unseen": unseen, "fingerprint": fpi, "incidents": inc,
           "contact": {k: contact.get(k) for k in ("rule", "verdict", "overall", "gate",
                                                   "interim", "events_pending_perception")},
           "provenance_gaps": gaps, "rights": rights, "rebuild": {k: rb[k] for k in (
               "target", "processed", "pending", "failed", "valid", "rejected")},
           "gates": gates, "technical_failures": technical,
           "technical_status": "TECHNICALLY_READY" if not technical else
                               "NOT_TECHNICALLY_READY",
           "rights_status": "LICENSE_BLOCKED", "final_status": final,
           "unique": {"videos": len({r["canonical_video"] for r in uni}),
                      "matches": len({r["match"] for r in uni}),
                      "players": len({p for r in uni for p in r["players"]})}}
    import phase5h_report as REP
    REP.write_all(doc, dedup, REPORTS)
    print(REP.summary(doc))
    return doc


if __name__ == "__main__":
    {"source-c": source_c, "audit": audit}[sys.argv[1]]()
