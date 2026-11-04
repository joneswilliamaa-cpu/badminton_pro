"""
PHASE 5C - serve scale-up and human-contact invariants (brief section 28, items 1-18).

    .venv313/Scripts/python.exe tests/test_phase5c_serve_scale.py

Annotation tests use a TEMPORARY store and a SYNTHETIC reviewer passed explicitly, so no test
record is ever attributed to a real person or written to the real store.
"""
from __future__ import annotations

import copy
import datetime
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)
TMP = tempfile.mkdtemp(prefix="_p5c_", dir=os.path.join(ROOT, "outputs"))
os.environ["HIGH_SERVE_CONTACT_STORE"] = os.path.join(TMP, "store.jsonl")

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5c_qc as Q                                                  # noqa: E402
from streamlit_app.services import high_serve_contact_annotation_service as SVC  # noqa: E402

PASSED, FAILED = [], []
TEST_REVIEWER = [{"reviewer_id": "TEST_REVIEWER_NOT_A_PERSON", "display_name": "test",
                  "role": "BADMINTON_DOMAIN_REVIEWER", "status": "ACTIVE",
                  "scope": ["serve_contact_annotation"]}]


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jsonl(path):
    with io.open(path, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


def store(name):
    return os.path.join(TMP, name)


# ------------------------------------------------------------------ 1
def t01_low_batch(doc, low):
    print("1. Low Serve batch processing")
    st = doc["status"]
    check("all 1,120 candidates processed", st["LOW_SERVE_CANDIDATES"] == 1120 == len(low))
    check("every Low Serve is PASS or REJECTED",
          all(r["qc_status"] in ("PASS", "REJECTED") for r in low))
    acc = jsonl(os.path.join(Q.LOW_DIR, "accepted.jsonl"))
    rej = jsonl(os.path.join(Q.LOW_DIR, "rejected.jsonl"))
    check("accepted + rejected files cover every candidate once",
          len(acc) + len(rej) == 1120 and len({r["event_id"] for r in acc + rej}) == 1120)
    check("accepted count matches the status", len(acc) == st["LOW_SERVE_VALID"])
    check("every rejection names a reason", all(r.get("rejection_reason") for r in rej))
    z = np.load(Q.LOW_NPZ)
    check("low_serve_features.npz holds exactly the accepted events",
          set(z["keys"]) == {r["event_id"] for r in acc})
    check("every accepted Low Serve is labelled low_serve by the evidence rule",
          all(r["stroke_class"] == "low_serve" and r["label_basis"].startswith("EVIDENCE_RULE")
              for r in acc))


# ------------------------------------------------------------------ 2-4
def t02_manual_record(queue):
    print("2. High Serve manual contact record")
    c = queue[0]
    rec = SVC.record_contact(c["event_id"], c["interval"][0] + 1, TEST_REVIEWER[0]["reviewer_id"],
                             "HIGH", queue=[c], store=store("a.jsonl"), reviewers=TEST_REVIEWER,
                             suggestion={"frame": c["interval"][0] + 1})
    for k, v in (("contact_frame_source", "HUMAN"),
                 ("contact_annotation_status", "CONTACT_CONFIRMED"),
                 ("stroke_class", "high_serve"), ("rejection_reason", None),
                 ("source_interval_start", c["interval"][0]),
                 ("source_interval_end", c["interval"][1])):
        check("record %s == %r" % (k, v), rec.get(k) == v)
    for k in ("event_id", "video_sha256", "dataset", "source_label", "contact_frame",
              "annotator_id", "annotation_timestamp", "confidence", "provenance"):
        check("record carries %s" % k, rec.get(k) not in (None, "", {}))
    check("the record is stored and is the latest for its event",
          SVC.latest(store("a.jsonl"))[c["event_id"]]["contact_frame"] == rec["contact_frame"])
    check("matching the suggestion is recorded, never used as the source",
          rec["matches_automatic_suggestion"] is True
          and rec["automatic_suggestion"]["used_as_contact"] is False)


def t03_human_required(queue):
    print("3. human contact required")
    c = queue[0]
    for who, why in (("NOBODY_REGISTERED", "unregistered"), ("", "empty")):
        try:
            SVC.record_contact(c["event_id"], c["interval"][0], who, "HIGH", queue=[c],
                               store=store("b.jsonl"), reviewers=TEST_REVIEWER)
            check("an %s annotator is refused" % why, False)
        except SVC.AnnotationError:
            check("an %s annotator is refused" % why, True)
    try:
        SVC.record_contact(c["event_id"], c["interval"][1] + 50, TEST_REVIEWER[0]["reviewer_id"],
                           "HIGH", queue=[c], store=store("b.jsonl"), reviewers=TEST_REVIEWER)
        check("a frame outside the source interval is refused", False)
    except SVC.AnnotationError:
        check("a frame outside the source interval is refused", True)
    inactive = [dict(TEST_REVIEWER[0], status="INACTIVE")]
    try:
        SVC.record_contact(c["event_id"], c["interval"][0], TEST_REVIEWER[0]["reviewer_id"],
                           "HIGH", queue=[c], store=store("b.jsonl"), reviewers=inactive)
        check("an INACTIVE reviewer is refused", False)
    except SVC.AnnotationError:
        check("an INACTIVE reviewer is refused", True)
    rej = SVC.record_rejection(c["event_id"], "CONTACT_NOT_VISIBLE",
                               TEST_REVIEWER[0]["reviewer_id"], queue=[c],
                               store=store("c.jsonl"), reviewers=TEST_REVIEWER)
    check("a reviewer rejection is CONTACT_UNCERTAIN with no frame",
          rej["contact_annotation_status"] == "CONTACT_UNCERTAIN" and rej["contact_frame"] is None)
    check("a rejected candidate never becomes a confirmed contact",
          c["event_id"] not in SVC.confirmed_contacts(store("c.jsonl")))


def t04_no_auto_approve(queue, doc):
    print("4. automatic prediction cannot auto-approve")
    import inspect
    writers = sorted(n for n, f in inspect.getmembers(SVC, inspect.isfunction)
                     if f.__module__ == SVC.__name__ and not n.startswith("_")
                     and "_append(" in inspect.getsource(f))
    check("only record_contact and record_rejection can write a record", writers == [
        "record_contact", "record_rejection"])
    check("no callable approves a suggestion", not [
        n for n, f in inspect.getmembers(SVC, callable) if "approve" in n.lower()])
    forged = store("forged.jsonl")
    c = queue[0]
    with io.open(forged, "w", encoding="utf-8") as fh:
        for src in ("AUTOMATIC_SUGGESTION", "flight_onset_estimator", None):
            fh.write(json.dumps({"event_id": c["event_id"], "contact_frame": c["interval"][0],
                                 "contact_frame_source": src,
                                 "contact_annotation_status": "CONFIRMED",
                                 "annotator_id": "x"}) + "\n")
    check("a stored record whose source is not HUMAN is never a confirmed contact",
          not SVC.confirmed_contacts(forged))
    sug = load(Q.SUGGESTIONS)["suggestions"]
    check("every stored suggestion is labelled AUTOMATIC_SUGGESTION",
          all(v["label"] == "AUTOMATIC_SUGGESTION" for v in sug.values()))
    hi = [r for r in doc_high() if r["qc_status"] == "PASS"]
    check("every accepted High Serve has a HUMAN contact", all(
        r["contact_frame_source"] == "HUMAN" for r in hi))
    pend = [r for r in doc_high() if r["qc_status"] == "PENDING_HUMAN_ANNOTATION"]
    check("unannotated candidates stay PENDING, never PASS", all(
        r["contact_frame"] is None and r["stroke_class"] is None for r in pend))


def doc_high():
    return (jsonl(os.path.join(Q.HIGH_DIR, "accepted.jsonl"))
            + jsonl(os.path.join(Q.HIGH_DIR, "rejected.jsonl")))


# ------------------------------------------------------------------ 5-12
def accepted_all():
    return jsonl(os.path.join(Q.LOW_DIR, "accepted.jsonl")) + jsonl(os.path.join(Q.HIGH_DIR,
                                                                                 "accepted.jsonl"))


def t05_to_t12():
    acc = accepted_all()
    print("5-12. window, cut, court, player, shuttle, shape, padding (%d accepted)" % len(acc))
    check("5. every accepted window is exactly 31 frames with contact at index 15", all(
        r["window_end"] - r["window_start"] + 1 == 31 and r["contact_index"] == 15 for r in acc))
    check("6. no accepted window has a camera cut", all(r["camera_cut"] is False for r in acc))
    cut = [r for r in jsonl(os.path.join(Q.LOW_DIR, "rejected.jsonl"))
           if r.get("rejection_reason") == "CAMERA_CUT"]
    check("6. every CAMERA_CUT rejection really saw a cut", all(r["camera_cut"] for r in cut))
    check("7. every accepted court is contact-local (inside the window, <= 15 frames)", all(
        r["window_start"] <= r["court_source_frame"] <= r["window_end"]
        and r["court_frame_distance"] <= 15 for r in acc))
    check("8. every accepted court has the far end at the top",
          all(r["court_orientation_status"] == "FAR_END_AT_TOP" for r in acc))
    check("9. every accepted hitter track is consistent",
          all(r["player_track_quality"] == "CONSISTENT" for r in acc))
    check("9. no accepted window was associated ambiguously", all(
        not str((r.get("diagnostics") or {}).get("association_at_frame", "")).startswith(
            "AMBIGUOUS") for r in acc))
    check("10. every accepted window sees the shuttle after contact", all(
        r["shuttle_track"]["post_contact"] >= S.MIN_POST_SHUTTLE for r in acc))
    check("10. pre-contact shuttle absence is not a rejection",
          any(r["shuttle_track"]["pre_contact"] == 0 for r in acc) or not acc)
    for npz in (Q.LOW_NPZ, Q.HIGH_NPZ):
        z = np.load(npz)
        check("11. %s is (N, 31, 104) and finite" % os.path.basename(npz),
              z["X"].shape[1:] == (31, 104) and bool(np.isfinite(z["X"]).all()))
    check("12. no padding: every window lies inside its video and decoded fully", all(
        r["window_start"] >= 0 and r["window_end"] < r["source_video"]["frame_count"]
        and r["decode_check"]["frames_decoded"] == 31 for r in acc))


def t08_09_units():
    print("8-9. refinement units")
    r = Q.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_COURT",
                  "rejection_detail": "COURT_ORIENTATION_FLIPPED: ..."}, {})
    check("8. a flipped court is named UPSIDE_DOWN_COURT", r["rejection_reason"] == "UPSIDE_DOWN_COURT")
    r = Q.refine({"qc_status": "PASS"}, {}, court_quad=[[0, 0], [10, 10], [10, 0], [0, 10]])
    check("8. a self-crossing court quad is COURT_GEOMETRY_INVALID",
          r["rejection_reason"] == "COURT_GEOMETRY_INVALID")
    r = Q.refine({"qc_status": "PASS"}, {}, court_quad=[[400, 200], [900, 200], [1100, 650],
                                                        [200, 650]])
    check("8. a real court quad passes the geometry gate", r["qc_status"] == "PASS")
    for d in ("HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE", "PLAYER_TRACK_INCONSISTENT: x"):
        r = Q.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_PLAYER",
                      "rejection_detail": d}, {})
        check("9. %s -> PLAYER_SELECTION_UNCERTAIN" % d.split(":")[0],
              r["rejection_reason"] == "PLAYER_SELECTION_UNCERTAIN")
    r = Q.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_PLAYER",
                  "rejection_detail": "HITTER_NOT_ASSOCIATED_NO_POSE"}, {})
    check("9. a missing player stays MISSING_PLAYER", r["rejection_reason"] == "MISSING_PLAYER")


# ------------------------------------------------------------------ 13-14
def t13_14_dedup():
    print("13-14. duplicate events and videos")
    ident = load(Q.VIDEO_IDENTITY)
    base = {"qc_status": "PASS", "side": "top", "provenance": {"video_path": "v.mp4"},
            "video_sha256": "aaa"}
    recs = [dict(base, event_id="e1", contact_frame=1000), dict(base, event_id="e2",
                                                                 contact_frame=1010),
            dict(base, event_id="e3", contact_frame=1500)]
    t = {"e1": 1, "e2": 2, "e3": 3}
    Q.dedup(recs, t, {"canonical_sha": {"v.mp4": "aaa"}}, [])
    check("13. the same serve twice is a DUPLICATE_EVENT once",
          [r["qc_status"] for r in recs] == ["PASS", "REJECTED", "PASS"]
          and recs[1]["rejection_reason"] == "DUPLICATE_EVENT" and "e2" not in t)
    prior = [{"event_id": "p", "canonical_sha": "aaa", "side": "top", "contact_frame": 1498,
              "origin": "phase5b"}]
    recs2 = [dict(base, event_id="e4", contact_frame=1500)]
    Q.dedup(recs2, {}, {"canonical_sha": {"v.mp4": "aaa"}}, prior)
    check("13. an event already counted in 5B is not counted again",
          recs2[0]["rejection_reason"] == "DUPLICATE_EVENT")
    same = ident["same_broadcast_pairs"]
    check("14. the 9 known FineBadminton-20K / ShuttleSet twins are registered", len(same) == 9)
    check("14. every twin maps to its ShuttleSet video's sha", all(
        p["shuttleset"] in ident["videos"] and ident["canonical_sha"].get(p["finebadminton"])
        == ident["videos"][p["shuttleset"]]["sha256"] for p in same))
    held = [p for p in same if os.path.exists(os.path.join(ROOT, p["finebadminton"]))]
    check("14. every twin held on disk is hashed on both sides",
          held and all(p["finebadminton"] in ident["videos"] for p in held))
    queued = {c["video_path"] for c in load(C.HIGH_QUEUE)["candidates"]}
    check("14. every twin with a queued High Serve is held and hashed", all(
        p["finebadminton"] in ident["videos"] for p in same if p["finebadminton"] in queued))
    fb = next(p for p in same if p["finebadminton"] in ident["videos"])
    a = dict(base, event_id="fbside", contact_frame=5000,
             video_sha256=ident["videos"][fb["finebadminton"]]["sha256"],
             provenance={"video_path": fb["finebadminton"]})
    b = dict(base, event_id="ssside", contact_frame=5002,
             video_sha256=ident["videos"][fb["shuttleset"]]["sha256"],
             provenance={"video_path": fb["shuttleset"]})
    check("14. twin files really differ (different sha) yet share a canonical identity",
          a["video_sha256"] != b["video_sha256"]
          and ident["canonical_sha"][fb["finebadminton"]]
          == ident["canonical_sha"][fb["shuttleset"]])
    Q.dedup([b, a], {}, ident, [])
    check("14. the same serve from the twin video is a duplicate", a["qc_status"] == "REJECTED")
    geo = ident.get("geometry_checks", {})
    groups = ident["identical_geometry_groups"]
    pairs = {"|".join(sorted((g[i], g[j]))) for g in groups for i in range(len(g))
             for j in range(i + 1, len(g))}
    check("14. every identical-geometry pair has a frame-hash verdict", pairs <= set(geo))
    check("14. no unknown duplicate video is left undetected", ident.get("new_duplicates") == [])
    acc = accepted_all()
    check("13. accepted event ids are unique", len({r["event_id"] for r in acc}) == len(acc))


# ------------------------------------------------------------------ 15-18
def t15_provenance():
    print("15. provenance")
    ident = load(Q.VIDEO_IDENTITY)["videos"]
    for r in accepted_all():
        p = r["provenance"]
        ok = (r.get("dataset") and r.get("video_id") and r.get("video_sha256")
              and r["video_sha256"] == (ident.get(p["video_path"]) or {}).get("sha256")
              and p.get("video_url") and p.get("source_file") and p.get("source_row")
              and p.get("rights_status") and r.get("contact_frame_source")
              and r.get("stroke_class") and r.get("feature_shape") == [31, 104]
              and r.get("source_label"))
        check("%s provenance complete" % r["event_id"][:36], bool(ok))


def t16_seed_regression():
    print("16. Phase 5B regression cases")
    seed = {r["event_id"]: r for r in load(S.OUT_JSON)["records"]
            if r["qc_status"] == "PASS" and r["target"] == "low_serve"}
    now = {r["event_id"]: r for r in jsonl(os.path.join(Q.LOW_DIR, "accepted.jsonl"))}
    for eid, r in seed.items():
        n = now.get(eid)
        check("seed Low Serve %s still PASSES with the same contact and window" % eid[:24],
              n is not None and n["contact_frame"] == r["contact_frame"]
              and n["window_start"] == r["window_start"])


def t17_known_high(queue, doc):
    print("17. the 13 cross-annotated High Serves")
    reg = [c for c in queue if c.get("regression_reference")]
    x = [c for c in load(S.CAND)["candidates"] if c["event_id"].startswith("xhigh_")]
    check("13 regression examples in the queue", len(reg) == 13 == len(x))
    check("each points at its 5B cross-annotated event",
          {c["regression_reference"]["xhigh_event_id"] for c in reg} == {c["event_id"] for c in x})
    prior = [r for r in load(S.OUT_JSON)["records"]
             if r["qc_status"] == "PASS" and r["target"] == "high_serve"]
    check("the 5B High Serves are counted in the final High Serve total",
          doc["status"]["FINAL_HIGH_SERVE_FEATURE_READY"] >= len(prior) == 3)
    c = reg[0]
    rec = SVC.record_contact(c["event_id"], c["interval"][0], TEST_REVIEWER[0]["reviewer_id"],
                             "MEDIUM", queue=[c], store=store("r.jsonl"),
                             reviewers=TEST_REVIEWER, suggestion={})
    check("a regression reference is revealed only in the saved record",
          rec["regression"]["reference_revealed_after_save"] is True
          and rec["regression"]["delta"] == c["interval"][0]
          - c["regression_reference"]["shuttleset_contact_frame"])


def t18_flick(doc):
    print("18. existing Flick Serve control")
    t3 = load(S.R("reports", "phase5_readiness.json"))["t3_classes"]["flick_serve"]["events"]
    check("final Flick Serve = the existing feature-ready BFMD windows",
          doc["status"]["FINAL_FLICK_SERVE_FEATURE_READY"] == t3 == 58)


def t_fresh():
    print("outputs are from ONE complete QC run")
    t_npz = max(os.path.getmtime(Q.LOW_NPZ), os.path.getmtime(Q.HIGH_NPZ))
    for f in (C.OUT_JSON, C.OUT_CSV, S.R("reports", "PHASE_5C_SERVE_SCALE_REPORT.md"),
              S.R("reports", "LOW_SERVE_SCALE_REPORT.md"),
              S.R("reports", "HIGH_SERVE_CONTACT_ANNOTATION_REPORT.md")):
        check("%s is not older than the tensors (a run that died midway would leave it stale)"
              % os.path.basename(f), os.path.getmtime(f) >= t_npz - 1)


def t_no_training(doc):
    print("no training, no manifests, src untouched")
    check("training NOT_PERFORMED", doc["status"]["TRAINING"] == "NOT_PERFORMED"
          and doc["training_performed"] is False)
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part, not os.path.exists(os.path.join(
            ROOT, "data", "manifests", "production_stroke_%s.jsonl" % part)))
    t0 = datetime.datetime.fromisoformat(load(C.LOW_CANDS)["generated_at"]).timestamp()
    for rel in ("src/stroke/feature_builder.py", "src/stroke_temporal/classifier.py",
                "src/stroke/court_frame.py"):
        check("%s not modified in this phase" % rel,
              os.path.getmtime(os.path.join(ROOT, rel)) < t0)
    st = doc["status"]
    check("FINAL_STATUS is COMPLETE exactly when every criterion holds",
          (st["FINAL_STATUS"] == "SERVE_SCALE_COMPLETE") == all(st["SUCCESS_CRITERIA"].values()))


def _synthetic_queue(d):
    """One queued candidate on a synthetic clip in the temp folder. Until 2026-10-25 this test
    rendered the REAL queue, decoding frames of restricted dataset videos on every regression."""
    import cv2
    import numpy as np
    path = os.path.join(d, "synthetic_serve.mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (320, 180))
    for i in range(60):
        vw.write(np.full((180, 320, 3), (i * 4) % 256, np.uint8))
    vw.release()
    return [{"event_id": "synthetic_high_serve_0", "video_path": path, "interval": [10, 40],
             "dataset": "SYNTHETIC", "source_label": "High Serve", "side": "top",
             "source_player": "A"}]


def t_app():
    print("annotation app loads (synthetic queue and clip; no dataset video is decoded)")
    from streamlit_app.services import high_serve_contact_annotation_service as SVC
    from streamlit_app.services import video_eligibility_service as VE
    d = tempfile.mkdtemp(prefix="_p5c_app_")
    orig = (SVC.load_queue, SVC.suggestions)
    try:
        queue = _synthetic_queue(d)
        check("the app's queue is synthetic and lives in the temp folder",
              all(os.path.normcase(c["video_path"]).startswith(
                  os.path.normcase(tempfile.gettempdir())) for c in queue))
        SVC.load_queue = lambda *a, **k: copy.deepcopy(queue)
        SVC.suggestions = lambda *a, **k: {}
        from streamlit.testing.v1 import AppTest
        at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "high_serve_contact_app.py"),
                               default_timeout=120)
        at.run()
        check("a clip the records do not clear is refused in words, with no frame and no marking",
              not at.exception and any("not cleared for annotation" in e.value for e in at.error)
              and not at.slider and not any(b.label.startswith("Mark contact") for b in at.button))
        for c in queue:
            VE.register_synthetic(c["video_path"])
        at = AppTest.from_file(os.path.join(ROOT, "streamlit_app", "high_serve_contact_app.py"),
                               default_timeout=120)
        at.run()
        check("the app renders without an exception", not at.exception)
        labels = [b.label for b in at.button]
        check("the app offers frame stepping, mark, and reject",
              any(l == "+1" for l in labels) and any(l.startswith("Mark contact") for l in labels)
              and any(l.startswith("Reject") for l in labels))
        check("the app never offers to approve the suggestion",
              not any("approve" in l.lower() for l in labels))
        s0 = at.slider[0].value
        next(b for b in at.button if b.label == "+1").click().run()
        s1 = at.slider[0].value
        next(b for b in at.button if b.label == "-1").click().run()
        check("frame stepping moves exactly one frame each way",
              s1 == s0 + 1 and at.slider[0].value == s0 and not at.exception)
    except Exception as e:                                                # noqa: BLE001
        check("the app renders without an exception (%s)" % e, False)
    finally:
        SVC.load_queue, SVC.suggestions = orig
        for c in queue:
            VE.unregister_synthetic(c["video_path"])
        import shutil
        shutil.rmtree(d, ignore_errors=True)


def main():
    doc = load(C.OUT_JSON)
    low = jsonl(os.path.join(Q.LOW_DIR, "accepted.jsonl")) + jsonl(os.path.join(Q.LOW_DIR,
                                                                              "rejected.jsonl"))
    queue = load(C.HIGH_QUEUE)["candidates"]
    t01_low_batch(doc, low)
    t02_manual_record(queue)
    t03_human_required(queue)
    t04_no_auto_approve(queue, doc)
    t05_to_t12()
    t08_09_units()
    t13_14_dedup()
    t15_provenance()
    t16_seed_regression()
    t17_known_high(queue, doc)
    t18_flick(doc)
    t_fresh()
    t_no_training(doc)
    t_app()
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
