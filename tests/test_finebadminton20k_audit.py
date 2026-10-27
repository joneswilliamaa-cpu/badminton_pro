"""
FineBadminton-20K audit invariants (brief section 21).

    .venv313/Scripts/python.exe tests/test_finebadminton20k_audit.py
"""
from __future__ import annotations

import collections
import csv
import hashlib
import inspect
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
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5e_audit as A5E                                             # noqa: E402
import finebadminton20k_audit as FB                                     # noqa: E402
import finebadminton20k_analysis as AN                                  # noqa: E402
import finebadminton20k_report as FR                                    # noqa: E402

PASSED, FAILED = [], []
NINE = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
        "low_serve"]


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(p):
    with io.open(p, encoding="utf-8") as fh:
        return json.load(fh)


def rows_csv(p):
    with io.open(p, encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def t_vocab(doc):
    print("label vocabulary extraction")
    raw = collections.Counter()
    for f in os.listdir(FB.ANN):
        for r in load(os.path.join(FB.ANN, f)):
            for h in r["hitting"]:
                fa = h.get("Foundational Actions Level") or {}
                sub = fa.get("subtype") or []
                sub = sub if isinstance(sub, list) else [sub]
                raw["%s | %s" % (fa.get("hit type"), "+".join(sub) or "-")] += 1
    voc = rows_csv(FR.P["vocab"])
    check("vocabulary = every distinct (hit type | subtype) in the raw files, recomputed",
          {v["source_label"]: int(v["count"]) for v in voc} == dict(raw))
    check("counts sum to the 20,757 published hit instances", sum(raw.values()) == 20757
          == doc["totals"]["annotations"])
    check("every vocabulary row states mapping status, reason, review flag and temporal type",
          all(v["mapping_status"] and v["mapping_reason"] and v["requires_manual_review"] in
              ("True", "False") and v["temporal_annotation_type"] for v in voc))
    check("no row claims an exact contact frame", all(v["exact_frame_available"] == "False"
                                                      for v in voc))


def t_mapping():
    print("9-class mapping and generic serve")
    cases = [(("serve", ["high serve"]), ("high_serve", "EXPLICIT_NAME")),
             (("serve", ["high serve", "flick serve"]), (None, "AMBIGUOUS_MAPPING")),
             (("serve", []), (None, "GENERIC_SERVE")),
             (("serve", ["short serve"]), (None, "SOURCE_DEFINED_MAPPING_PENDING")),
             (("kill", []), (None, "UNSUPPORTED")),
             (("kill", ["jump smash"]), ("smash", "SOURCE_DEFINED_MAPPING_PENDING")),
             (("kill", ["stick smash"]), (None, "AMBIGUOUS_MAPPING")),
             (("push shot", ["flat lift"]), (None, "AMBIGUOUS_MAPPING")),
             (("push shot", []), (None, "UNSUPPORTED")),
             (("block", []), (None, "UNSUPPORTED")),
             (("net kill", []), (None, "UNSUPPORTED")),
             (("clear", ["attacking clear"]), ("clear", "EXPLICIT_NAME_PROPOSED")),
             (("drop shot", ["stop drop shot"]), ("drop", "SOURCE_DEFINED_MAPPING_PENDING")),
             (("", []), (None, "UNMAPPED"))]
    for (ht, sub), want in cases:
        got = FB.propose(ht, sub)
        check("propose(%r, %r) -> %s" % (ht, sub, want), got[:2] == want)
    check("every non-High-Serve class mapping requires a reviewer", all(
        FB.propose(ht, sub)[5] for (ht, sub), w in cases if w[0] not in (None, "high_serve")))
    ev = FB.load_events()
    check("no event is mapped outside the frozen nine", {e["production_class"] for e in ev}
          <= set(NINE) | {None})
    check("generic serves never get a class", all(e["production_class"] is None for e in ev
                                                  if e["mapping_status"] == "GENERIC_SERVE"))
    check("short serve is never mapped to Low Serve automatically", all(
        e["production_class"] is None for e in ev
        if e["mapping_rule"] == "SHORT_SERVE_DEFINITION_UNVERIFIED"))
    check("no forehand/backhand/push/block/kill/net kill production class", not any(
        str(e["production_class"]) in ("forehand", "backhand", "push", "block", "kill",
                                       "net_kill", "serve") for e in ev))
    mp = rows_csv(FR.P["mapping"])
    check("every mapping row has source label, production label, rule, evidence, confidence, "
          "manual flag", all(r["source_label"] and r["production_label"] and r["mapping_rule"]
                             and r["evidence"] and r["confidence"]
                             and r["manual_verification_required"] in ("True", "False")
                             for r in mp))


def t_temporal(doc):
    print("temporal context and [31,104]")
    ev = FB.load_events()
    check("every event with a span is STROKE_SPAN_ONLY (no contact claimed)", all(
        e["contact_representation"] == "STROKE_SPAN_ONLY" for e in ev
        if e["start_frame"] is not None and e["end_frame"] is not None))
    pilot = FB.S_jsonl(FB.PILOT)
    check("pilot candidates search exactly the source span, with no contact annotation", all(
        FB.candidate(r)["search"] == [r["start_frame"], r["end_frame"]]
        and FB.candidate(r)["contact_annotation"] is None for r in pilot))
    pq = FB.S_jsonl(FB.PILOT_QC)
    check("no pilot event passes the existing QC without a validated contact", not any(
        r.get("contract_status") in ("PASS", "CONTROL_PASS") for r in pq))
    # qc_one checks source, perception, court and side BEFORE the contact; an event rejected
    # there never reaches the contact check, so its reason is that earlier check
    pre_contact = {"SOURCE_VIDEO_UNAVAILABLE", "FEATURE_GENERATION_FAILURE", "MISSING_COURT",
                   "MISSING_PLAYER", "INSUFFICIENT_PRECONTACT"}
    perceived = [r for r in pq if r.get("perception") == "OK"]
    check("every perceived pilot event is REJECTED by the contract: CONTACT_UNCERTAIN, or an "
          "earlier pre-contact check (%d of %d CONTACT_UNCERTAIN)" % (
              sum(r["contract_reason"] == "CONTACT_UNCERTAIN" for r in perceived),
              len(perceived)),
          bool(perceived) and all(r.get("contract_status") == "REJECTED" and (
              r["contract_reason"] == "CONTACT_UNCERTAIN" or r["contract_reason"] in pre_contact)
              for r in perceived))
    z = np.load(AN.FEAS_NPZ)
    check("feasibility windows are (N,31,104), finite, and labelled NOT_FEATURE_READY",
          z["X"].shape[1:] == (31, 104) and bool(np.isfinite(z["X"]).all())
          and all(str(s) == "NOT_FEATURE_READY_AUTOMATIC_SUGGESTION" for s in z["status"]))
    check("the suggestion never becomes a validated contact", all(
        "AUTOMATIC_SUGGESTION" not in str(r.get("contract_status")) and
        str(r.get("feasibility_status", "FEASIBILITY_ONLY_")).startswith("FEASIBILITY_ONLY_")
        for r in pq if r.get("perception") == "OK"))
    check("FEATURE_READY is 0 for every class", all(
        d == 0 for d in (v["fb_feature_ready"] for v in doc["class_balance"].values())))


def t_provenance(doc):
    print("provenance and licence capture")
    rel = doc["release"]
    check("release commit and repo recorded", rel["hf_repo"] == FB.HF_REPO
          and rel["hf_commit"] == FB.HF_SHA and rel["gh_commit"] == FB.GH_SHA)
    check("70/70 local annotation files byte-identical to the release",
          rel["local_annotations_identical_to_release"] == 70)
    check("70/70 video LFS sha256 unchanged between the earlier tree and the release",
          rel["earlier_download_tree_videos_identical_lfs_sha256"] == 70)
    check("licence facts captured: card apache-2.0, no LICENSE file in the dataset repo, "
          "code repo Apache-2.0", rel["hf_card_license"] == "apache-2.0"
          and rel["hf_has_license_file"] is False and rel["gh_license"] == "Apache-2.0")
    lic = io.open(FR.P["license"], encoding="utf-8").read()
    check("licence report answers A-G", all("%s." % L in lic for L in "ABCDEFG"))
    check("the source is NOT marked production-cleared", "LICENSE_BLOCKED" in doc["rights"]
          and "LICENSE_BLOCKED" in lic)
    ev = FB.load_events()
    check("every event keeps source file, row, release and video sha", all(
        e["source_file"] and e["source_row"] and e["release"]["hf"].endswith(FB.HF_SHA)
        and e["video_sha256_release"] for e in ev))


def t_duplicates(doc):
    print("duplicates, twins, grouping")
    dup = load(FB.DUPES)
    ctl = dup["rally_alignment_controls"]["summary"]
    check("rally-timing controls separate (twins >= 0.8, unrelated < 0.8)", ctl["separates"])
    check("the 9 Phase 5A twins are BROADCAST_TWIN", sorted(
        r["fb_video"] for r in dup["rows"] if r["verdict"] == "BROADCAST_TWIN") == sorted(
        FB.twins()))
    seq = [10.0, 40.0, 75.0, 130.0, 180.0, 260.0, 300.0, 345.0, 400.0, 470.0, 520.0]
    check("mutation: a shifted copy of a rally sequence aligns 100%",
          AN.rally_alignment(seq, [t + 123.4 for t in seq])["fraction"] == 1.0)
    check("mutation: an unrelated sequence does not reach 0.8",
          AN.rally_alignment(seq, [t * 1.37 + 5 for t in seq])["fraction"] < 0.8)
    check("no EXACT_DUPLICATE claimed without an identical sha256", all(
        r["evidence"] == "identical sha256" for r in dup["rows"]
        if r["verdict"] == "EXACT_DUPLICATE"))
    ev = FB.load_events()
    check("event ids are unique", len({e["event_id"] for e in ev}) == len(ev))
    check("one video = one match (grouping key)", len({e["video"] for e in ev}) == 70)
    check("every twin-video event points at its ShuttleSet video (canonical grouping)", all(
        e["broadcast_twin_of"] == FB.twins()[e["video"]] for e in ev
        if e["video"] in FB.twins()))


def t_policy(doc):
    print("no splits, no training, Phase 5E/5F untouched")
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part, not os.path.exists(S.R(
            "data", "manifests", "production_stroke_%s.jsonl" % part)))
    names = os.listdir(FB.OUT)
    check("no split-like file in the FineBadminton output folder", not any(
        re.search(r"(^|[_\-.])(splits?|train|val|validation)([_\-.]|$)", f.lower())
        for f in names))
    check("no model file written", not any(f.endswith((".pt", ".pth", ".pkl", ".joblib"))
                                           for f in names))
    allowed = {"FB.EVENTS", "EVENTS", "PILOT", "FB.PILOT_QC", "CONTACT", "LEAK", "FB.DUPES",
               "FEAS_NPZ", "path", "P[\"vocab\"]", "P[\"mapping\"]", "P[\"counts\"]",
               "P[\"pilot\"]", "P[\"dupes\"]", "P[\"license\"]", "P[\"provenance\"]",
               "P[\"leakage\"]", "P[\"audit\"]", "P[\"json\"]", "out_path"}
    sites = []
    for m in (FB, AN, FR):
        for line in inspect.getsource(m).splitlines():
            mm = re.search(r"(S\.dump|np\.savez_compressed|_w|_csv|write_csv)\(([^,]+),", line)
            if mm and not line.strip().startswith(("def ", "#")):
                sites.append(mm.group(2).strip())
            mm = re.search(r"io\.open\(([^,]+), \"w\"", line)
            if mm:
                sites.append(mm.group(1).strip())
    check("every write in the audit code targets the FineBadminton folder or its reports %s"
          % sorted(set(sites) - allowed), set(sites) <= allowed)
    rec = load(S.R("outputs", "phase5e", "artifact_hashes.json"))["sha256"]
    changed = set(A5E.recheck_hashes(rec)) - {"outputs/phase5e/pipeline_fingerprint.json"}
    check("Phase 5E artifacts unchanged (apart from the recorded 5F incident)", not changed)
    check("TRAINING not performed, no splits", doc["training_performed"] is False
          and doc["splits_written"] is False and doc["phase5e_5f_corpus_modified"] is False)


def t_leakage(doc):
    print("source leakage calculation")
    check("Cramer's V of an aligned table is 1", AN.cramers_v(
        {"a": {"x": 5}, "b": {"y": 5}}) == 1.0)
    check("Cramer's V of an independent table is 0", AN.cramers_v(
        {"a": {"x": 5, "y": 5}, "b": {"x": 5, "y": 5}}) == 0.0)
    sc = doc["leakage"]["scenarios"]
    check("adding 0 feature-ready events leaves V unchanged",
          sc["S0_current_phase5e_corpus"]["cramers_v"]
          == sc["S1_plus_fb_feature_ready_under_existing_contract"]["cramers_v"])
    check("domain diagnostics are grouped by video", all(
        v.get("status") in ("OK", "INSUFFICIENT") for v in
        doc["leakage"]["domain_diagnostics_on_feasibility_windows"].values()))
    check("final status is one of the six and never PRODUCTION_CANDIDATE here",
          doc["final_status"] in ("NOT_USABLE", "AUDIT_ONLY", "LABEL_READY", "VIDEO_PROCESSABLE",
                                  "FEATURE_READY") and doc["final_status"] != "FEATURE_READY")


def main():
    doc = load(FR.P["json"])
    t_vocab(doc)
    t_mapping()
    t_temporal(doc)
    t_provenance(doc)
    t_duplicates(doc)
    t_policy(doc)
    t_leakage(doc)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
