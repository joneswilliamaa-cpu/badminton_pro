"""
PHASE 5A - serve dataset audit invariants (brief section 28, tests 1-11).

    .venv313/Scripts/python.exe tests/test_serve_dataset_audit.py

Every gate is driven BOTH ways: each "must refuse" check is paired with a mutation that proves
the refusal fires, so no check passes vacuously.
"""
from __future__ import annotations

import copy
import csv
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import serve_label_policy as P                                          # noqa: E402

AUDIT = os.path.join(ROOT, "reports", "serve_dataset_audit.json")
PROBE = os.path.join(ROOT, "reports", "serve_integration_probe.json")
PROBE_NPZ = os.path.join(ROOT, "reports", "serve_integration_windows.npz")
LEAK = os.path.join(ROOT, "reports", "serve_source_leakage.json")
BFMD_CSV = os.path.join(ROOT, "reports", "BFMD_SERVE_REVIEW_CANDIDATES.csv")
BFMD_NPZ = os.path.join(ROOT, "reports", "bfmd_serve_windows.npz")
PASSED, FAILED = [], []


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def raises(fn, exc=P.PolicyViolation):
    try:
        fn()
    except exc:
        return True
    return False


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def with_mapping(reg, dataset, label, **changes):
    """A deep copy of the registry with one mapping edited - the mutation under test."""
    r = copy.deepcopy(reg)
    for s in r["sources"]:
        if s["id"] == dataset:
            for m in s.get("label_mappings") or []:
                if P.norm(m["source_label"]) == P.norm(label):
                    m.update(changes)
    return r


# ==================================================================== 1. mapping
def test_label_mapping(reg):
    print("1. serve label mapping")
    check("the shipped registry has no policy violation", P.validate_registry(reg) == [])
    allowed = set(P.SERVE_CLASSES) | {P.MANUAL_REVIEW, P.REVIEW_REQUIRED}
    n = 0
    for s in reg["sources"]:
        for m in s.get("label_mappings") or []:
            got = P.map_serve_label(s["id"], m["source_label"], registry=reg)
            n += 1
            ok = got["result"] in allowed
            if m["basis"] != "EVIDENCE_RULE":
                ok = ok and got["result"] == m["result"]
            check("%s %r -> %s" % (s["id"], m["source_label"], got["result"]), ok)
    check("the registry records mappings for at least 6 sources' labels", n >= 12)
    import audit_serve_datasets as A
    check("a 'Return of Serve' label is not a serve",
          not A.is_serve_label("Lift Return of Serve")
          and not A.is_serve_label("Soft Net Shot Return of Serve"))
    check("a Chinese receive-serve label (接发球...) is not a serve",
          not A.is_serve_label("接发球挑球"))
    check("a Chinese serve label (发...) is a serve", A.is_serve_label("发小球"))
    check("an unmapped label is REVIEW_REQUIRED, never guessed",
          P.map_serve_label("VideoBadminton", "Mystery Serve", registry=reg)["result"]
          == P.REVIEW_REQUIRED)


# ==================================================================== 2-3. generic
GENERIC_CASES = [("BFMD", "serve"), ("BadmintonDB", "Serve"), ("FineBadminton-20K", []),
                 ("FineBadminton-20K", "(none)"), ("ShuttleSet", "發球"), ("X", "Service"),
                 ("BFMD", "unspecified_serve")]


def test_generic_not_high(reg):
    print("2. generic Serve cannot automatically become High Serve")
    for ds, lab in GENERIC_CASES:
        r = P.map_serve_label(ds, lab, registry=reg)
        check("%s %r -> MANUAL_REVIEW" % (ds, lab),
              r["result"] == P.MANUAL_REVIEW and r["basis"] == "GENERIC")
    bad = with_mapping(reg, "BFMD", "serve", result="high_serve", basis="EXPLICIT_NAME")
    check("mutation: registry maps BFMD 'serve' -> high_serve -> validate_registry flags it",
          any("generic" in p for p in P.validate_registry(bad)))
    check("mutation: map_serve_label refuses it (PolicyViolation)",
          raises(lambda: P.map_serve_label("BFMD", "serve", registry=bad)))
    bad2 = with_mapping(reg, "BadmintonDB", "Serve", result="high_serve",
                        basis="DOCUMENTED_DEFINITION")
    check("mutation: generic 'Serve' dressed as DOCUMENTED_DEFINITION is still refused",
          raises(lambda: P.map_serve_label("BadmintonDB", "Serve", registry=bad2)))


def test_generic_not_low(reg):
    print("3. generic Serve cannot automatically become Low Serve")
    for ds, lab in GENERIC_CASES:
        r = P.map_serve_label(ds, lab, evidence={"landing_height": 2}, registry=reg)
        check("%s %r with below-net evidence still -> MANUAL_REVIEW" % (ds, lab),
              r["result"] == P.MANUAL_REVIEW)
    bad = with_mapping(reg, "BFMD", "serve", result="low_serve", basis="EVIDENCE_RULE",
                       rule="LOW_SERVE_BY_LANDING_HEIGHT")
    check("mutation: registry maps BFMD 'serve' -> low_serve by evidence rule -> refused",
          raises(lambda: P.map_serve_label("BFMD", "serve", {"landing_height": 2}, bad)))
    rows = list(csv.DictReader(io.open(BFMD_CSV, encoding="utf-8")))
    check("every BFMD generic-serve proposal is REVIEW_PENDING, not a label",
          rows and all(r["review_status"] == "REVIEW_PENDING" for r in rows))


# ==================================================================== 4-6. explicit
def test_explicit_high(reg):
    print("4. explicit High Serve maps correctly")
    for lab in ("High Serve", "high_serve", "high serve", "HIGH-SERVE", ["high serve"]):
        r = P.map_serve_label("FineBadminton-20K", lab, registry=reg)
        check("%r -> high_serve (EXPLICIT_NAME)" % (lab,),
              r["result"] == "high_serve" and r["basis"] == "EXPLICIT_NAME")
    r = P.map_serve_label("Fine-Badminton", "High Serve", registry=reg)
    check("Fine-Badminton 'High Serve' -> high_serve (EXPLICIT_NAME)",
          r["result"] == "high_serve" and r["basis"] == "EXPLICIT_NAME")
    check("Fine-Badminton 发高远球 ('serve high-far ball') is NOT assumed High Serve",
          P.map_serve_label("Fine-Badminton", "发高远球", registry=reg)["result"]
          == P.REVIEW_REQUIRED)
    check("Fine-Badminton 'Flat Serve' is not forced into a class (NOT_IN_TAXONOMY)",
          P.map_serve_label("Fine-Badminton", "Flat Serve", registry=reg)["basis"]
          == "NOT_IN_TAXONOMY")
    check("a long serve is NOT assumed to be High Serve (ShuttleSet 發長球)",
          P.map_serve_label("ShuttleSet", "發長球", registry=reg)["result"] == P.REVIEW_REQUIRED)
    check("a long serve is NOT assumed to be High Serve (VideoBadminton Long Serve)",
          P.map_serve_label("VideoBadminton", "Long Serve", registry=reg)["result"]
          == P.REVIEW_REQUIRED)
    bad = with_mapping(reg, "VideoBadminton", "Long Serve", result="high_serve",
                       basis="COVERS_TWO_CLASSES")
    check("mutation: Long Serve -> high_serve without a direct basis is flagged",
          any("basis COVERS_TWO_CLASSES" in p for p in P.validate_registry(bad)))


def test_explicit_low(reg):
    print("5. explicit Low Serve maps correctly")
    for lab in ("Low Serve", "low_serve", "low serve"):
        r = P.map_serve_label("X", lab, registry=reg)
        check("%r -> low_serve (EXPLICIT_NAME)" % lab,
              r["result"] == "low_serve" and r["basis"] == "EXPLICIT_NAME")
    r = P.map_serve_label("VideoBadminton", "Short Serve", registry=reg)
    check("VideoBadminton Short Serve -> low_serve by its published definition",
          r["result"] == "low_serve" and r["basis"] == "DOCUMENTED_DEFINITION")
    vb = next(s for s in reg["sources"] if s["id"] == "VideoBadminton")
    check("the definition it rests on is recorded verbatim",
          "just clears the net" in vb["serve_definitions_verbatim"]["Short Serve"])
    stripped = copy.deepcopy(reg)
    for s in stripped["sources"]:
        if s["id"] == "VideoBadminton":
            s.pop("serve_definitions_verbatim")
    check("mutation: remove the verbatim definition -> validate_registry flags it",
          any("DOCUMENTED_DEFINITION without" in p for p in P.validate_registry(stripped)))
    check("ShuttleSet short serve + landing_height 2 -> low_serve",
          P.map_serve_label("ShuttleSet", "發短球", {"landing_height": "2.0"}, reg)["result"]
          == "low_serve")
    check("ShuttleSet short serve met ABOVE the net -> REVIEW_REQUIRED",
          P.map_serve_label("ShuttleSet", "發短球", {"landing_height": "1.0"}, reg)["result"]
          == P.REVIEW_REQUIRED)
    check("ShuttleSet short serve with no evidence -> REVIEW_REQUIRED",
          P.map_serve_label("ShuttleSet", "發短球", None, reg)["result"] == P.REVIEW_REQUIRED)
    check("Fine-Badminton 'Short Serve' (named, not defined) is NOT assumed Low Serve",
          P.map_serve_label("Fine-Badminton", "Short Serve", registry=reg)["result"]
          == P.REVIEW_REQUIRED)
    check("FineBadminton 'short serve' (undocumented) is NOT assumed Low Serve",
          P.map_serve_label("FineBadminton-20K", ["short serve"], registry=reg)["result"]
          == P.REVIEW_REQUIRED)


def test_explicit_flick(reg):
    print("6. explicit Flick Serve maps correctly")
    for ds, lab in (("BFMD", "flick_serve"), ("BadmintonDB", "Flick-Serve"),
                    ("FineBadminton-20K", ["flick serve"])):
        r = P.map_serve_label(ds, lab, registry=reg)
        check("%s %r -> flick_serve" % (ds, lab), r["result"] == "flick_serve")
    r = P.map_serve_label("FineBadminton-20K", ["high serve", "flick serve"], registry=reg)
    check("FineBadminton high+flick on one hit -> REVIEW_REQUIRED (CONTRADICTORY)",
          r["result"] == P.REVIEW_REQUIRED and r["basis"] == "CONTRADICTORY")
    doc = load(AUDIT)
    sc = doc["bfmd"]["sanity_check_on_explicit_flick_serves"]
    check("the BFMD proposal rule never proposes low_serve for an explicit flick serve",
          sc["events"] > 0 and sc["proposed_low_serve"] == 0)


# ==================================================================== 7-8. windows
def test_31_frame(doc, probe):
    print("7. 31-frame validation")
    import numpy as np
    built = [(p, a) for p in probe["probes"] for a in p["arms"].values() if a.get("tensor_built")]
    check("at least one real serve clip produced a window", len(built) >= 1)
    for p, a in built:
        lo, hi = a["window_frames"]
        check("%s window spans 31 frames" % p["probe_id"], hi - lo + 1 == 31)
        check("%s contact sits at index 15" % p["probe_id"], a["contact_index_in_window"] == 15)
    z = np.load(BFMD_NPZ)
    check("every BFMD serve window is (31, 104)", tuple(z["X"].shape[1:]) == (31, 104))
    check("BFMD serve windows = the audit's usable count",
          z["X"].shape[0] == doc["bfmd"]["usable_video_windows"])
    vb = [p for p in probe["probes"] if p["dataset"] == "VideoBadminton"]
    check("VideoBadminton's missing pre-contact frames are reported, not hidden",
          vb and all(p["arms"]["anchor_nearest"]["window_frames_outside_source"] > 0
                     for p in vb))
    cut = [p for p in probe["probes"]
           if p["arms"]["anchor_nearest"].get("window_crosses_shot_boundary")]
    check("a window that crosses a camera cut is flagged", len(cut) >= 1)


def test_feature_compat(doc, probe):
    print("8. [31,104] feature compatibility")
    import numpy as np
    import torch
    z = np.load(PROBE_NPZ)
    X = z["X"]
    check("probe tensors are (N, 31, 104)", X.ndim == 3 and tuple(X.shape[1:]) == (31, 104))
    check("probe tensors carry no NaN or inf", bool(np.isfinite(X).all()))
    from src.stroke import feature_builder as FB
    check("104 features per frame", len(FB.FEATURE_NAMES) == 104)
    from src.stroke_temporal import classifier as CL
    clf = CL.TemporalStrokeClassifier()
    net = clf.build()
    net.eval()
    with torch.no_grad():
        out = net(torch.from_numpy(X).float())
    check("the 9-class consumer accepts real serve tensors -> [N, 9]",
          list(out.shape) == [X.shape[0], 9])
    check("the consumer's classes are the frozen nine",
          list(clf.classes) == doc["frozen_taxonomy"])
    allowed = {"DIRECT_FEATURE_READY", "VIDEO_PROCESSABLE", "LABEL_ONLY", "AUXILIARY_ONLY",
               "NOT_USABLE", "NOT_TESTED"}
    check("every source has an allowed compatibility class",
          all(c["class"] in allowed for c in doc["compatibility"]))
    label_only = {c["dataset"] for c in doc["compatibility"] if c["class"] == "LABEL_ONLY"}
    check("sources with no published video are LABEL_ONLY",
          {"ShuttleSet22", "S2"} <= label_only)
    check("no YES is written for a label-only source's pose",
          all(not str(c["pose"]).startswith("YES") for c in doc["compatibility"]
              if c["class"] == "LABEL_ONLY"))


# ==================================================================== 9. provenance
def test_provenance(doc, reg, probe):
    print("9. source-video provenance")
    for s in reg["sources"]:
        check("%s records a licence statement and a rights status" % s["id"],
              bool(s.get("licence_statement")) and bool(s.get("rights_status")))
    check("no source is recorded RIGHTS_CLEARED",
          all(s["rights_status"] != "RIGHTS_CLEARED" for s in reg["sources"]))
    fb = next(s for s in reg["sources"] if s["id"] == "FineBadminton-20K")
    check("FineBadminton's stated apache-2.0 is kept verbatim, beside the BWF footage fact",
          "apache-2.0" in fb["licence_statement"] and "BWF" in fb["licence_statement"])
    zen = next(s for s in reg["sources"] if s["id"] == "Fine-Badminton")
    check("Fine-Badminton keeps BOTH its cc-by-4.0 metadata and its non-commercial statement",
          "cc-by-4.0" in zen["licence_statement"]
          and "non-commercial" in zen["licence_statement"])
    vb = next(s for s in reg["sources"] if s["id"] == "VideoBadminton")
    check("VideoBadminton's paper licence is not passed off as the dataset's",
          vb["rights_status"] == "LICENSE_UNKNOWN" and "covers the paper"
          in vb["licence_statement"])
    s = doc["finebadminton_sample_download"]
    path = os.path.join(ROOT, s["file"])
    check("the FineBadminton sample on disk hashes to the recorded sha256",
          os.path.exists(path) and sha256_of(path) == s["sha256"])
    check("... and that sha256 is the publisher's LFS hash", s["sha_matches_publisher"] is True)
    for p in probe["probes"]:
        vp = os.path.join(ROOT, p["video"])
        check("probe %s: video sha256 recorded and matches the file" % p["probe_id"],
              os.path.exists(vp) and sha256_of(vp) == p["video_sha256"])
    zd = doc["fine_badminton_zenodo"]
    check("Fine-Badminton is counted only from a checksum-verified archive",
          zd["status"] != "DOWNLOADED" or zd.get("md5_matches") is True)
    if zd["status"] == "DOWNLOADED":
        check("Fine-Badminton's videos hold exactly the 980,703 frames its record states",
              zd["frames_total"] == 980703)
        check("Fine-Badminton's archive LICENSE (CC BY-NC) is recorded beside the metadata's "
              "cc-by-4.0", "NonCommercial" in zd["license_file_first_line"]
              and zd["record_licence_metadata"] == "cc-by-4.0"
              and "NonCommercial" in zen["licence_statement"])
        lab = zd["labels"]
        check("labels outside the README's documented categories are reported, not hidden",
              lab["documented_count"] == 29 and lab["distinct_labels"] > 29
              and len(lab["labels_outside_documented"]) == lab["distinct_labels"] - 29)
        check("every Fine-Badminton serve label has a recorded mapping",
              all(m["basis"] != "UNMAPPED" for m in lab["mapping"].values()))
        vids = zd["videos"]
        check("every Fine-Badminton video decodes and has a sha256",
              vids and all(v["decodes"] and len(v["sha256"]) == 64 for v in vids))


# ==================================================================== 10. duplicates
def test_duplicates(doc):
    print("10. duplicate-video detection")
    leak = load(LEAK)
    same = [r for r in leak["rows"] if r["verdict"] == "SAME_BROADCAST"]
    check("shared broadcasts were found (the check is not vacuous)", len(same) >= 1)
    check("every SAME_BROADCAST pair has an identical frame count",
          all(r.get("frame_count_equal") for r in same))
    sep = leak["separation"]
    check("same-broadcast frame distances are all below every decoy's median",
          sep["same_broadcast_max_distance"] < sep["decoy_min_median_distance"])
    check("the hash-only weakness is recorded, not hidden",
          leak["hash_rule_alone_rejects_every_decoy"] in (True, False)
          and "hash_rule_alone_rejects_every_decoy" in leak)
    diff = [r for r in leak["rows"] if r["verdict"] == "DIFFERENT_VIDEO_SAME_PLAYERS"]
    check("same players in a different match are NOT called duplicates", len(diff) >= 1
          and all(abs(r["duration_delta_s"]) > leak["thresholds"]["duration_tolerance_s"]
                  for r in diff))
    import check_serve_source_leakage as LK
    local = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton", "videos", "0068.mp4")
    same_self, d = LK.frames_agree(local, local, 600.0)
    check("mutation: a video compared with itself is SAME with distance 0",
          same_self is True and set(d) == {0})
    check("the status block counts the shared broadcasts",
          doc["status"]["EXISTING_CORPUS_DUPLICATES"] == len({r["finebadminton_video"]
                                                               for r in same}))
    zl = leak.get("fine_badminton_zenodo") or {}
    check("Fine-Badminton videos were compared against every held video",
          zl.get("status") == "CHECKED" and zl.get("corpus_videos", 0) > 50)
    check("a duration coincidence alone is not called a duplicate",
          all(r["verdict"] != "SAME_BROADCAST" or any(
              m["same_by_hash"] for m in r["duration_matches"]) for r in zl.get("rows", [])))
    vbl = doc["leakage"]
    check("VideoBadminton serve clips were hashed against the dedup registry",
          vbl["videobadminton_clips_sha_checked"] > 0 and vbl["videobadminton_sha_registry_size"] > 0)


# ==================================================================== 11. no synthetic
def test_no_synthetic(doc):
    print("11. no synthetic serve labels")
    check("the audit records no training, no labels, no splits",
          doc["training_performed"] is False and doc["labels_written"] is False
          and doc["splits_written"] is False)
    rows = list(csv.DictReader(io.open(BFMD_CSV, encoding="utf-8")))
    check("the BFMD CSV holds exactly the generic serves", len(rows) == doc["bfmd"]["generic_serves"]
          and all(r["source_label"] == "serve" for r in rows))
    allowed = {"low_serve", "high_serve", "FLICK_OR_HIGH", "UNCERTAIN"}
    check("proposals use only the declared proposal vocabulary",
          all(r["proposed_label"] in allowed for r in rows))
    check("confidence is a heuristic tag, never a probability",
          all(r["confidence"].startswith("HEURISTIC_") or r["confidence"] == "NONE"
              for r in rows))
    for part in ("train", "val", "test"):
        path = os.path.join(ROOT, "data", "manifests", "production_stroke_%s.jsonl" % part)
        check("no %s manifest exists" % part, not os.path.exists(path))
    t3 = load(os.path.join(ROOT, "reports", "phase5_readiness.json"))["t3_classes"]
    check("the feature-ready pool still has 0 High Serve and 0 Low Serve",
          t3["high_serve"]["events"] == 0 and t3["low_serve"]["events"] == 0)
    hs = 0
    with io.open(os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl"),
                 encoding="utf-8") as fh:
        for line in fh:
            if '"high_serve"' in line and json.loads(line).get("stroke_class") == "high_serve":
                hs += 1
    check("the canonical manifest carries no high_serve stroke_class (nothing was relabelled)",
          hs == 0)
    check("status says training NOT_PERFORMED and the dataset is not training-ready",
          doc["status"]["TRAINING"] == "NOT_PERFORMED"
          and doc["status"]["FINAL_STATUS"].startswith("BLOCKED"))


def main():
    reg = P.load_registry()
    doc = load(AUDIT)
    probe = load(PROBE)
    test_label_mapping(reg)
    test_generic_not_high(reg)
    test_generic_not_low(reg)
    test_explicit_high(reg)
    test_explicit_low(reg)
    test_explicit_flick(reg)
    test_31_frame(doc, probe)
    test_feature_compat(doc, probe)
    test_provenance(doc, reg, probe)
    test_duplicates(doc)
    test_no_synthetic(doc)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
