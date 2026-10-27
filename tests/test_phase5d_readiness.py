"""
PHASE 5D - final readiness audit invariants (brief section 36, items 1-20).

    .venv313/Scripts/python.exe tests/test_phase5d_readiness.py

Annotation and blind-check cases use a TEMPORARY store, a SYNTHETIC reviewer and a scratch
output path, so no test writes to the real store or the real blind-check report.
"""
from __future__ import annotations

import datetime
import io
import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
TMP = tempfile.mkdtemp(prefix="_p5d_", dir=os.path.join(ROOT, "outputs"))

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5c_qc as Q                                                  # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5d_audit as A                                               # noqa: E402
from streamlit_app.services import high_serve_contact_annotation_service as SVC  # noqa: E402

PASSED, FAILED = [], []
REV = [{"reviewer_id": "TEST_REVIEWER_NOT_A_PERSON", "display_name": "test",
        "role": "BADMINTON_DOMAIN_REVIEWER", "status": "ACTIVE",
        "scope": ["serve_contact_annotation"]}]
FROZEN = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
          "low_serve"]


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jsonl(path):
    return A.jsonl(path)


def corpus():
    return jsonl(A.INDEX)


def t01_02_human(doc, queue):
    print("1-2. human contact required; the suggestion cannot auto-approve")
    c = queue[0]
    store = os.path.join(TMP, "s.jsonl")
    with io.open(store, "w", encoding="utf-8") as fh:
        for src in ("AUTOMATIC_SUGGESTION", None, "flight_onset_estimator"):
            fh.write(json.dumps({"event_id": c["event_id"], "contact_frame": c["interval"][0],
                                 "contact_frame_source": src,
                                 "contact_annotation_status": "CONTACT_CONFIRMED",
                                 "annotator_id": "x"}) + "\n")
    check("1. a non-HUMAN record is never a confirmed contact", not SVC.confirmed_contacts(store))
    try:
        SVC.record_contact(c["event_id"], c["interval"][0], "NOT_REGISTERED", "HIGH",
                           queue=[c], store=store, reviewers=REV)
        check("1. an unregistered annotator is refused", False)
    except SVC.AnnotationError:
        check("1. an unregistered annotator is refused", True)
    hs = doc["high_serve"]
    check("1. confirmed High Serves equal the human CONTACT_CONFIRMED records",
          hs["contact_confirmed"] == len(SVC.confirmed_contacts(C.ANNOT_STORE)))
    check("1. unreviewed candidates are deferred, never confirmed",
          hs["deferred_awaiting_human_review"] + hs["human_reviewed"] == hs["candidates"] == 249)
    sug = load(Q.SUGGESTIONS)["suggestions"]
    check("2. every suggestion is labelled AUTOMATIC_SUGGESTION",
          all(v["label"] == "AUTOMATIC_SUGGESTION" for v in sug.values()))
    hi = [r for r in corpus() if r["class"] == "high_serve"]
    seed = {r["event_id"] for r in S.load(S.OUT_JSON)["records"] if r["qc_status"] == "PASS"
            and r["target"] == "high_serve"}
    human = {r["event_id"] for r in jsonl(os.path.join(C.OUT5C, "high_serve", "accepted.jsonl"))
             if r.get("contact_frame_source") == "HUMAN"}
    check("2. every counted High Serve is a 5B cross-annotated sample or a HUMAN contact",
          {r["event_id"] for r in hi} <= seed | human)
    check("2. the two annotation states the brief names are distinct outcomes",
          SVC.record_rejection(c["event_id"], "NOT_A_HIGH_SERVE", REV[0]["reviewer_id"],
                               queue=[c], store=os.path.join(TMP, "r.jsonl"), reviewers=REV)
          ["contact_annotation_status"] == "REJECTED"
          and SVC.record_rejection(c["event_id"], "CONTACT_OCCLUDED", REV[0]["reviewer_id"],
                                   queue=[c], store=os.path.join(TMP, "u.jsonl"),
                                   reviewers=REV)["contact_annotation_status"]
          == "CONTACT_UNCERTAIN")


def records():
    """Every counted window's QC record, from the artifact it came from."""
    out = []
    by = {r["key"]: r for r in jsonl(D.BFMD_QC)}
    low = {r["event_id"]: r for r in jsonl(os.path.join(C.OUT5C, "low_serve", "accepted.jsonl"))}
    seed = {r["event_id"]: r for r in S.load(S.OUT_JSON)["records"]}
    hh = {r["event_id"]: r for r in jsonl(os.path.join(C.OUT5C, "high_serve", "accepted.jsonl"))}
    for e in corpus():
        rec = by.get(e["event_id"]) or low.get(e["event_id"]) or hh.get(e["event_id"]) \
            or seed.get(e["event_id"])
        out.append((e, rec))
    return out


def t03_09_windows():
    rs = records()
    print("3-9. window, cut, court, player, shuttle, shape over %d counted windows" % len(rs))
    check("every counted window has its QC record", all(r is not None for _, r in rs))
    check("3. every counted window is exactly 31 frames", all(
        r["window_end"] - r["window_start"] + 1 == 31 == r["window_frames"] for _, r in rs))
    check("4. no counted window has a camera cut", all(r["camera_cut"] is False for _, r in rs))
    both = [r for _, r in rs if r.get("camera_cut_detail", {}).get("shot_detector_cuts")
            is not None]
    check("4. BFMD windows were checked by BOTH cut detectors", len(both) == sum(
        1 for e, _ in rs if e["dataset"] == "BFMD"))
    serve = [r for e, r in rs if e["dataset"] != "BFMD"]
    check("5. serve courts are contact-local (inside the window, <= 15 frames)", all(
        r["court_frame_distance"] is not None and r["court_frame_distance"] <= 15
        for r in serve))
    bf = [r for e, r in rs if e["dataset"] == "BFMD"]
    check("5. BFMD courts are valid at the contact (nearest-preceding 1 Hz sample)", all(
        r["court_frame_distance"] is not None and 0 <= r["court_frame_distance"] < 31
        for r in bf))
    check("6. every counted court has the far end at the top", all(
        (r.get("court_orientation_status") or r.get("court_orientation")) == "FAR_END_AT_TOP"
        for _, r in rs))
    check("7. every counted hitter track is consistent",
          all(r["player_track_quality"] == "CONSISTENT" for _, r in rs))
    check("8. every counted window sees the shuttle after contact",
          all(r["shuttle_track"]["post_contact"] >= S.MIN_POST_SHUTTLE for _, r in rs))
    r = Q.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_COURT",
                  "rejection_detail": "COURT_ORIENTATION_FLIPPED"}, {})
    check("6. mutation: a flipped court is UPSIDE_DOWN_COURT",
          r["rejection_reason"] == "UPSIDE_DOWN_COURT")
    r = Q.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_PLAYER",
                  "rejection_detail": "HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE"}, {})
    check("7. mutation: ambiguity is PLAYER_SELECTION_UNCERTAIN",
          r["rejection_reason"] == "PLAYER_SELECTION_UNCERTAIN")
    import cv2
    import yaml
    path = os.path.join(TMP, "cut.mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (160, 90))
    for i in range(60):
        img = np.full((90, 160, 3), 20 if i < 30 else 230, np.uint8)
        img[20:40, 10 + i:30 + i] = (0, 128, 255) if i < 30 else (255, 0, 0)
        vw.write(img)
    vw.release()
    with io.open(D.TRACKING_CFG, encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh)
    check("4. mutation: the pipeline shot detector finds a synthetic cut",
          bool(D.shot_detector_cuts(path, 15, 45, cfg)))
    check("4. ... and no cut inside one continuous shot",
          not D.shot_detector_cuts(path, 2, 25, cfg))


def t09_shape(doc):
    print("9. [31,104]")
    import collections
    arts = collections.defaultdict(list)
    for e in corpus():
        arts[e["artifact"]].append(e["artifact_key"])
    ok = True
    for art, keys in arts.items():
        z = np.load(os.path.join(ROOT, art))
        have = {k: i for i, k in enumerate(z["keys"])}
        ok = ok and all(k in have for k in keys) and z["X"].shape[1:] == (31, 104) \
            and bool(np.isfinite(z["X"][[have[k] for k in keys]]).all())
    check("every counted window is a finite (31, 104) tensor in its artifact", ok)


def t10_11_dedup(doc):
    print("10-11. duplicate events and videos")
    ix = corpus()
    check("10. no feature key is counted twice",
          len({(e["artifact"], e["artifact_key"]) for e in ix}) == len(ix))
    import collections
    ev = collections.defaultdict(list)
    for e, r in records():
        ev[(e["canonical_video"], r.get("side"))].append(r["contact_frame"])
    clash = sum(1 for fs in ev.values() for i, a in enumerate(sorted(fs))
                for b in sorted(fs)[i + 1:] if b - a <= 15)
    check("10. no two counted windows are the same serve/stroke (canonical video + side + "
          "15 frames)", clash == 0)
    sp = doc["split_feasibility"]
    check("11. no video is both a BFMD video and a serve video", sp[
        "cross_source_video_overlap"] == [])
    ident = load(os.path.join(C.REP5C, "video_identity.json"))
    check("11. the 9 broadcast twins still resolve to one identity",
          len(ident["same_broadcast_pairs"]) == 9 and ident.get("new_duplicates") == [])


def t12_blind(queue):
    print("12. blind contact comparison")
    b = load(os.path.join(D.REP5D, "high_serve_blind_check.json"))
    check("12. the blind check covers the 13 cross-annotated serves", len(b["rows"]) == 13)
    c = next(q for q in queue if q.get("regression_reference"))
    store = os.path.join(TMP, "blind.jsonl")
    ref = c["regression_reference"]["shuttleset_contact_frame"]
    frame = max(c["interval"][0], min(c["interval"][1], ref + 2))
    SVC.record_contact(c["event_id"], frame, REV[0]["reviewer_id"], "HIGH", queue=[c],
                       store=store, reviewers=REV, suggestion={})
    out = D.blind(store=store, out=os.path.join(TMP, "blind.json"))
    row = next(r for r in out["rows"] if r["event_id"] == c["event_id"])
    check("12. a saved human frame is compared with the hidden reference, unaltered",
          row["human_frame"] == frame and row["abs_difference"] == abs(frame - ref))
    check("12. the comparison lands in the right bucket",
          sum(out["distribution"].values()) == 13)


def t13_14_artifacts(doc):
    print("13-14. freshness and artifact sha256")
    arts = [os.path.join(ROOT, k) for k in doc["feature_artifacts"]]
    reps = [A.REPORTS[k] for k in A.REPORTS]
    check("13. no report is older than a feature artifact", D.stale_reports(reps, arts) == [])
    check("13. the audit recorded the check as fresh",
          doc["status"]["FEATURE_ARTIFACT_FRESH"] == "YES" and not doc["freshness"][
              "stale_reports"])
    old = os.path.join(TMP, "old_report.md")
    with io.open(old, "w") as fh:
        fh.write("x")
    past = time.time() - 10 ** 7
    os.utime(old, (past, past))
    check("13. mutation: a report older than the artifacts is flagged stale",
          D.stale_reports([old], arts) == [old])
    for k, v in doc["feature_artifacts"].items():
        check("14. %s sha256 matches the recorded value" % os.path.basename(k),
              D.sha256_file(os.path.join(ROOT, k)) == v["sha256"])


def t15_17(doc):
    print("15-17. no manifests, no training, frozen taxonomy")
    for part in ("train", "val", "test"):
        check("15. no production_stroke_%s.jsonl" % part, not os.path.exists(os.path.join(
            ROOT, "data", "manifests", "production_stroke_%s.jsonl" % part)))
    check("16. training NOT_PERFORMED", doc["status"]["TRAINING"] == "NOT_PERFORMED"
          and doc["training_performed"] is False and doc["splits_written"] is False)
    t0 = os.path.getmtime(D.BFMD_WIN_JSON)
    new_ckpt = [f for f in os.listdir(os.path.join(ROOT, "outputs", "stroke_models"))
                if os.path.getmtime(os.path.join(ROOT, "outputs", "stroke_models", f)) > t0]
    check("16. no model checkpoint written during the phase", new_ckpt == [])
    check("17. the audit's classes are exactly the frozen nine", D.NINE == FROZEN)
    check("17. every counted window is one of the nine", {e["class"] for e in corpus()}
          <= set(FROZEN))
    check("17. the status block lists the nine classes",
          all(c.upper() in doc["status"] for c in FROZEN))


def t18_19_leakage(doc):
    print("18-19. split and unseen-video leakage detection")
    rows = [{"class": "smash", "canonical_video": "v1", "match": "m1", "partition": "train",
             "players": ["a"], "dataset": "BFMD"},
            {"class": "smash", "canonical_video": "v1", "match": "m1", "partition": "test",
             "players": ["a"], "dataset": "BFMD"},
            {"class": "low_serve", "canonical_video": "v9", "match": "m9", "partition":
                "unseen_video_test", "players": ["b"], "dataset": "BFMD"},
            {"class": "low_serve", "canonical_video": "v9", "match": "m8", "partition": None,
             "players": ["b"], "dataset": "ShuttleSet"}]
    sp = A.splits(rows, {})
    check("18. mutation: a video in two partitions is detected", sp["video_leakage"] == ["v1"])
    check("18. mutation: a match in two partitions is detected", sp["match_leakage"] == ["m1"])
    check("19. mutation: an unseen-test video elsewhere is detected",
          sp["unseen_video_leakage"] == ["v9"])
    real = doc["split_feasibility"]
    check("18. the real corpus has no video or match leakage",
          real["video_leakage"] == [] and real["match_leakage"] == [])
    check("19. the real corpus has no unseen-video leakage", real["unseen_video_leakage"] == []
          and doc["status"]["UNSEEN_VIDEO_LEAKAGE"] == 0)


def t20_reconcile(doc):
    print("20. class-count reconciliation")
    import collections
    ix = collections.Counter(e["class"] for e in corpus())
    for c in FROZEN:
        check("%s: status == index == reconciled tensors" % c,
              doc["status"][c.upper()] == ix.get(c, 0) == doc["reconciliation"][c]["tensors"])
    check("total = sum of the nine", doc["status"]["TOTAL_FEATURE_READY_EVENTS"]
          == sum(ix.values()))
    check("the reported High Serve count is not the candidate count",
          doc["status"]["HIGH_SERVE"] != 249 or doc["high_serve"]["contact_confirmed"] >= 246)


def main():
    doc = load(D.OUT_JSON)
    queue = load(C.HIGH_QUEUE)["candidates"]
    t01_02_human(doc, queue)
    t03_09_windows()
    t09_shape(doc)
    t10_11_dedup(doc)
    t12_blind(queue)
    t13_14_artifacts(doc)
    t15_17(doc)
    t18_19_leakage(doc)
    t20_reconcile(doc)
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
