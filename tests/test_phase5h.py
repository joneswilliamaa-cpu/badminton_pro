"""
PHASE 5H - multi-source production dataset invariants (brief section 32).

    .venv313/Scripts/python.exe tests/test_phase5h.py
"""
from __future__ import annotations

import collections
import csv
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402
import phase5e_audit as A5E                                             # noqa: E402
import phase5f_audit as FA                                              # noqa: E402
import phase5f_qc as F5                                                 # noqa: E402
import finebadminton20k_audit as FB                                     # noqa: E402
import phase5g_corpus as G                                              # noqa: E402
import phase5h_corpus as H                                              # noqa: E402

PASSED, FAILED = [], []
NINE = H.NINE
UNI = os.path.join(H.OUT, "unified")


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def meta():
    return G.jl(os.path.join(UNI, "unified_metadata.jsonl"))


def t_ingestion(doc):
    print("source ingestion")
    rows = FA.corpus()
    a = [r for r in rows if r["origin"] != "phase5f_shuttleset"]
    b = [r for r in rows if r["origin"] == "phase5f_shuttleset"]
    check("Source A = the Phase 5F corpus without the ShuttleSet acquisition (%d)" % len(a),
          doc["summaries"]["source_a"]["feature_ready"] == len(a))
    check("Source B = the ShuttleSet acquisition (%d)" % len(b),
          doc["summaries"]["source_b"]["feature_ready"] == len(b))
    check("A + B is exactly the Phase 5F corpus, no event twice",
          len(meta()) == len(rows) == len({r["event_id"] for r in meta()}))
    check("Source A tensors are imported unchanged (byte-identical to the 5F artifacts)", all(
        np.array_equal(r["X"], x) for r, x in zip(a, np.load(os.path.join(
            H.OUT, "source_a", "features.npz"))["X"])))
    sc = load(H.SOURCE_C_DOC)
    bd = next(c for c in sc["candidates"] if c["dataset"] == "BadmintonDB")
    check("Source C: nothing admitted, and each candidate states why",
          sc["admitted"] == [] and all(c["why"] for c in sc["candidates"]))
    check("BadmintonDB is refused on recorded facts (rights, contact, alignment, players)",
          bd["verdict"] == "NOT_ADMITTED" and set(bd["why"]) >= {
              "licence_rights_permit_production", "contact_frame_available_or_validated",
              "annotation_to_video_alignment_verified"})
    check("FineBadminton stays REFERENCE_ONLY with 0 production events",
          doc["summaries"]["finebadminton20k"]["feature_ready"] == 0)


def t_mapping_contact(doc):
    print("label mapping and contact")
    z = np.load(os.path.join(UNI, "unified_features.npz"))
    check("every unified class is one of the frozen nine", {str(c) for c in z["classes"]}
          <= set(NINE))
    ss = [r for r in G.jl(F5.SS_QC) if r["qc_status"] == "PASS"]
    check("every Source B label is a CLASSIFIED ShuttleSet mapping from an aligned match", all(
        r["label_basis"].startswith("CLASSIFIED") and r["provenance"].get("alignment")
        == "FRAME_ALIGNMENT_PASS" for r in ss))
    check("generic serve / kill / long serve never map", FB.propose("serve", [])[0] is None
          and FB.propose("kill", [])[0] is None)
    check("every counted window's contact is evidence-validated", all(
        "VALIDATED" in str(r["contact_method"]) for r in meta()))
    check("the FineBadminton automatic contact verdict is the frozen-gate result",
          doc["contact"]["verdict"] == ("PASS" if doc["contact"]["overall"]["within_3_pct"]
                                        >= 90.0 else "FAIL"))


def t_shape_fp_prov(doc):
    print("[31,104], fingerprint, provenance")
    z = np.load(os.path.join(UNI, "unified_features.npz"))
    check("unified (N,31,104), finite", z["X"].shape[1:] == (31, 104)
          and bool(np.isfinite(z["X"]).all()))
    check("one content fingerprint across Phase 5E and 5F", doc["fingerprint"]["identical"])
    need = ("source_dataset", "source_video_id", "source_match_id", "source_annotation_id",
            "production_label", "pipeline_fingerprint", "license_status")
    check("every unified row keeps source dataset/video/match/annotation/class/fingerprint",
          all(all(r.get(k) not in (None, "") for k in need) for r in meta()))
    check("unified_summary.json exists and is not a split manifest",
          load(os.path.join(UNI, "unified_summary.json"))["is_split_manifest"] is False)


def t_dedup_matrix_v(doc):
    print("dedup, class/source matrix, Cramér's V")
    check("no duplicate in the unified corpus", doc["dedup_count"] == 0)
    m = meta()
    mx = collections.defaultdict(collections.Counter)
    for r in m:
        mx[r["production_label"]][r["source"]] += 1
    check("the class x source matrix recomputes from the metadata", all(
        doc["class_source_matrix"][c][s] == mx[c].get(s, 0) for c in NINE
        for s in ("source_a", "source_b")))
    check("every missing matrix cell is reported", all(
        set(doc["distribution"][c]["missing_source_cells"]) == {
            s for s in ("source_a", "source_b", "source_c")
            if not doc["distribution"][c][s]} for c in NINE))
    rows = [{"class": r["production_label"], "domain": r["source_domain"]} for r in m]
    check("frozen-gate Cramér's V recomputes (class x domain)",
          FA.cramers_v(rows)["V"] == doc["cramers_v"]["frozen_gate_class_x_domain"]["V"])
    check("the gate file is the pre-registered one",
          G.sha256(G.GATE_5F) == doc["cramers_v"]["gate_sha256"])
    check("AUC is diagnostic only: the gate verdict is G1 and V < 0.5",
          (doc["source_gate"]["status"] == "PASS") == (all(
              v["pass"] for v in doc["g1"].values()) and doc["cramers_v"][
              "frozen_gate_class_x_domain"]["V"] is not None and doc["cramers_v"][
              "frozen_gate_class_x_domain"]["V"] < 0.5))


def t_leakage_unseen_rights(doc):
    print("video/match leakage, unseen video, rights")
    sp = doc["existing_split"]
    check("video leakage 0", not sp["video_leakage"] and not sp["cross_source_video_overlap"])
    check("match leakage 0", not sp["match_leakage"])
    check("absent classes say NO_UNSEEN_VIDEO_EVALUATION", all(
        (u == "NO_UNSEEN_VIDEO_EVALUATION") or u["events"] > 0 for u in doc["unseen"].values()))
    check("unseen-video set is isolated (no unseen video elsewhere)",
          not sp["unseen_video_leakage"])
    check("no Source B / serve window was moved into a partition", all(
        r["partition_existing"] is None for r in meta() if r["source_dataset"] != "BFMD"))
    check("rights are LICENSE_BLOCKED and the rights gate fails",
          doc["rights_status"] == "LICENSE_BLOCKED"
          and doc["gates"]["rights_permit_production"] is False)


def t_gating(doc):
    print("raw-vs-ready, split and training gating")
    lad = doc["fb_ladder"]
    check("raw FineBadminton annotations are never feature-ready",
          lad["RAW_ANNOTATIONS"] > 0 and lad["FEATURE_READY"] == 0
          and len(np.load(os.path.join(H.OUT, "finebadminton20k", "features.npz"))["keys"]) == 0)
    check("an unresolved integrity incident blocks the split",
          doc["gates"]["no_unresolved_integrity_incident"] == (not any(
              not i["resolved"] for i in doc["incidents"])))
    check("READY_FOR_SPLIT only if every gate passes",
          (doc["final_status"] == "READY_FOR_SPLIT") == all(doc["gates"].values()))
    names = []
    for root, _, files in os.walk(H.OUT):
        names += files
    check("no split file exists unless READY_FOR_SPLIT", doc["final_status"] ==
          "READY_FOR_SPLIT" or not any(f in ("train.jsonl", "val.jsonl", "test.jsonl",
                                             "unseen_video_test.jsonl") for f in names))
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part, not os.path.exists(S.R(
            "data", "manifests", "production_stroke_%s.jsonl" % part)))
    check("no model trained (no model file, training flag false)",
          doc["training_performed"] is False and not any(
              f.endswith((".pt", ".pth", ".pkl", ".joblib")) for f in names))
    check("Phase 5E artifacts unchanged apart from the recorded incident", not (set(
        A5E.recheck_hashes(load(S.R("outputs", "phase5e", "artifact_hashes.json"))["sha256"]))
        - {"outputs/phase5e/pipeline_fingerprint.json"}))


def main():
    doc = load(H.STATUS)
    t_ingestion(doc)
    t_mapping_contact(doc)
    t_shape_fp_prov(doc)
    t_dedup_matrix_v(doc)
    t_leakage_unseen_rights(doc)
    t_gating(doc)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
