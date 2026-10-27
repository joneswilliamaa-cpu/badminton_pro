"""
PHASE 5G - unified multi-source corpus invariants (brief section 29).

    .venv313/Scripts/python.exe tests/test_phase5g.py
"""
from __future__ import annotations

import collections
import csv
import io
import json
import math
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
import finebadminton20k_audit as FB                                     # noqa: E402
import phase5g_corpus as G                                              # noqa: E402

PASSED, FAILED = [], []
NINE = G.NINE
UNI = os.path.join(G.OUT, "unified")


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def meta():
    return G.jl(os.path.join(UNI, "unified_metadata.jsonl"))


def t_provenance(doc):
    print("source provenance and rights metadata")
    m = meta()
    need = ("source_dataset", "source_video_id", "source_match_id", "source_annotation_id",
            "source_label", "production_label", "contact_method", "contact_frame",
            "feature_artifact", "pipeline_fingerprint", "provenance_status", "license_status")
    check("every unified row carries the section-3 provenance fields", all(
        all(r.get(k) not in (None, "") for k in need) for r in m))
    check("every unified row is provenance COMPLETE", all(r["provenance_status"] == "COMPLETE"
                                                         for r in m))
    check("every unified row keeps its source and LICENSE_BLOCKED rights", all(
        r["source"] in ("source_a", "source_c") and r["license_status"] == "LICENSE_BLOCKED"
        for r in m))
    check("rights status is LICENSE_BLOCKED and separate from technical status",
          doc["rights_status"] == "LICENSE_BLOCKED" and "technical_status" in doc)
    check("rights-blocked material never yields READY_FOR_TRAINING",
          doc["final_status"] != "READY_FOR_TRAINING")


def t_mapping(doc):
    print("class mapping")
    z = np.load(os.path.join(UNI, "unified_features.npz"))
    check("every unified class is one of the frozen nine", {str(c) for c in z["classes"]}
          <= set(NINE))
    check("FineBadminton 'kill' is never an automatic Smash",
          FB.propose("kill", [])[0] is None
          and FB.propose("kill", ["jump smash"])[1] == "SOURCE_DEFINED_MAPPING_PENDING")
    check("generic serve never becomes a serve subtype", FB.propose("serve", [])[0] is None)
    cnt = collections.Counter(str(c) for c in z["classes"])
    check("class counts come from the artifact", all(
        doc["distribution"][c]["combined"] == cnt.get(c, 0) for c in NINE))


def t_contact(doc):
    print("contact validation")
    check("the contact gate file is the one hashed before evaluation",
          G.sha256(G.CONTACT_GATE) == io.open(os.path.join(
              G.OUT, "contact_gate_preregistration.sha256"), encoding="utf-8").read().split()[0]
          == doc["contact"]["gate_sha256"])
    pairs = [(r.get("contact_estimate"), r["contact_annotation"]) for r in G.jl(
        S.R("outputs", "phase5f", "bfmd_qc.jsonl")) if "contact_estimate" in r
        and r.get("contact_annotation") is not None]
    m = G._metrics(pairs)
    check("the contact metrics recompute from the QC records (within3 %s%%)" % m["within_3_pct"],
          m == doc["contact"]["overall"])
    check("the verdict follows the pre-registered 90%% bar", doc["contact"]["verdict"] ==
          ("PASS" if m["within_3_pct"] >= 90.0 else "FAIL"))
    check("a failed rule gives FineBadminton 0 feature-ready",
          doc["contact"]["verdict"] == "PASS" or
          doc["summaries"]["finebadminton20k"]["feature_ready"] == 0)
    check("every counted window has an evidence-validated contact", all(
        str(r["contact_method"]).find("VALIDATED") >= 0 for r in meta()))
    check("the metric helper counts a missing estimate as a miss",
          G._metrics([(None, 10), (10, 10)])["within_3_pct"] == 50.0)


def t_shape_fingerprint(doc):
    print("[31,104] and fingerprint")
    z = np.load(os.path.join(UNI, "unified_features.npz"))
    check("unified features are (N,31,104), finite", z["X"].shape[1:] == (31, 104)
          and bool(np.isfinite(z["X"]).all()) and len(z["keys"]) == len(meta()))
    fp = doc["fingerprint"]
    check("Phase 5E and 5F content fingerprints are identical", fp["identical"])
    check("the content fingerprint ignores generation timestamps",
          G.content_fingerprint({"files_sha256": {}, "generated_at": "a"})
          == G.content_fingerprint({"files_sha256": {}, "generated_at": "b"}))
    check("every unified row names a pipeline fingerprint", all(r["pipeline_fingerprint"]
                                                                for r in meta()))


def t_dedup_leakage(doc):
    print("duplicates, video/match leakage, unseen isolation")
    m = meta()
    rows = [{"canonical_video": r["canonical_video"], "side": None, "contact_frame":
             r["contact_frame"], "event_id": r["event_id"]} for r in m]
    check("no duplicate in the unified corpus", doc["dedup_count"] == 0)
    check("every FineBadminton twin-video event is marked BROADCAST_TWIN, not counted",
          doc["dedup_types"].get("BROADCAST_TWIN", 0) > 0
          and doc["summaries"]["finebadminton20k"]["feature_ready"] == 0)
    sp = doc["existing_split"]
    check("video leakage 0", not sp["video_leakage"] and not sp["cross_source_video_overlap"])
    check("match leakage 0", not sp["match_leakage"])
    fake = [{"class": "smash", "canonical_video": "v", "match": "m", "partition": "train",
             "dataset": "BFMD", "players": []},
            {"class": "smash", "canonical_video": "v", "match": "m", "partition": "test",
             "dataset": "BFMD", "players": []}]
    leak = A5E.existing_split(fake, {"twins": {}})
    check("mutation: one video in two partitions is video AND match leakage",
          leak["video_leakage"] == ["v"] and leak["match_leakage"] == ["m"])
    for c in ("high_serve", "low_serve"):
        check("%s reports NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS when absent" % c,
              doc["unseen"][c] == "NO_UNSEEN_VIDEO_EVALUATION_FOR_CLASS"
              or doc["unseen"][c]["events"] > 0)
    check("unseen-video leakage 0", not sp["unseen_video_leakage"])
    check("no serve-source window carries a partition", all(
        r["partition_existing"] is None for r in m if r["source_dataset"] != "BFMD"))


def t_source(doc):
    print("source leakage")
    check("the source gate is the pre-registered 5F file",
          G.sha256(G.GATE_5F) == doc["source_gate"]["sha256"])
    m = meta()
    t = collections.defaultdict(collections.Counter)
    for r in m:
        t[r["production_label"]][r["source_domain"]] += 1
    rows = [{"class": c, "domain": d_} for c, v in t.items() for d_, n in v.items()
            for _ in range(n)]
    check("Cramer's V recomputed from the metadata matches",
          FA.cramers_v(rows)["V"] == doc["source_gate"]["cramers_v"]["V"])
    check("the threshold note records the brief's 'AUC < 0.5' versus the pre-registered gate",
          "Cramer's V < 0.5" in doc["threshold_note"] and "AUC < 0.5" in doc["threshold_note"])
    rng = np.random.default_rng(3)
    from src.stroke import feature_builder as FBld
    nm = list(FBld.FEATURE_NAMES)
    mk = lambda mu, v: [{"X": rng.normal(mu, 1, (31, 104)), "canonical_video": "%s%d" % (v, i % 8),
                         "match": "%s%d" % (v, i % 8)} for i in range(80)]  # noqa: E731
    same = G.bootstrap_auc(mk(0, "a"), mk(0, "b"), nm, reps=100)
    far = G.bootstrap_auc(mk(0, "a"), mk(1, "b"), nm, reps=100)
    check("sanity: identical sources -> AUC < 0.7 with a CI", same["auc"] < 0.7
          and same["ci95"] is not None)
    check("sanity: shifted sources -> AUC > 0.95", far["auc"] > 0.95)
    check("the source gate verdict is G1 and G2", (doc["source_gate"]["verdict"]["status"]
                                                   == "PASS") == (all(
        v["pass"] for v in doc["source_gate"]["g1"].values()) and doc["source_gate"][
        "cramers_v"]["V"] is not None and doc["source_gate"]["cramers_v"]["V"] < 0.5))


def t_raw_vs_ready(doc):
    print("raw vs feature-ready separation")
    lad = doc["fb_ladder"]
    check("FineBadminton ladder: RAW >= MAPPED >= CONTACT_VALIDATED >= FEATURE_READY",
          lad["RAW_ANNOTATIONS"] >= lad["MAPPED_ANNOTATIONS"] >= lad["CONTACT_VALIDATED"]
          >= lad["FEATURE_READY"])
    z = np.load(os.path.join(G.OUT, "finebadminton20k", "features.npz"))
    check("the FineBadminton source corpus holds exactly its feature-ready events",
          len(z["keys"]) == doc["summaries"]["finebadminton20k"]["feature_ready"])
    with io.open(os.path.join(G.OUT, "finebadminton20k", "qc.csv"), encoding="utf-8") as fh:
        q = list(csv.DictReader(fh))
    check("every FineBadminton raw record is kept, each with a rejection reason",
          len(q) == lad["RAW_ANNOTATIONS"] and all(r["reason"] for r in q
                                                   if r["status"] == "REJECTED"))


def t_policy(doc):
    print("no training, no split before readiness")
    check("no training performed", doc["training_performed"] is False)
    check("no splits created", doc["splits_created"] is False)
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part, not os.path.exists(S.R(
            "data", "manifests", "production_stroke_%s.jsonl" % part)))
    bad = []
    for root, _, files in os.walk(G.OUT):
        for f in files:
            if f.endswith((".pt", ".pth", ".pkl", ".joblib")):
                bad.append(f)
            if re.search(r"(^|[_\-.])(train|val|test)([_\-.]|$)", f.lower()) and \
                    f.endswith((".jsonl", ".json", ".csv")):
                bad.append(f)
    check("no model or split file under outputs/phase5g %s" % bad, bad == [])
    check("FINAL_STATUS is NOT_READY_FOR_TRAINING whenever a technical gate fails",
          not doc["technical_failures"] or doc["final_status"] == "NOT_READY_FOR_TRAINING")
    check("Phase 5E artifacts unchanged apart from the recorded 5F incident", not (set(
        A5E.recheck_hashes(load(S.R("outputs", "phase5e", "artifact_hashes.json"))["sha256"]))
        - {"outputs/phase5e/pipeline_fingerprint.json"}))


def main():
    doc = load(G.REPORTS["status"])
    t_provenance(doc)
    t_mapping(doc)
    t_contact(doc)
    t_shape_fingerprint(doc)
    t_dedup_leakage(doc)
    t_source(doc)
    t_raw_vs_ready(doc)
    t_policy(doc)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
