"""
PHASE 5B - serve seed invariants.

    .venv313/Scripts/python.exe tests/test_phase5b_serve_seed.py

Pins the seed's outputs AND drives each gate both ways on synthetic input, so a gate that could
never fire cannot pass: a synthetic hard cut must be detected, a shuttle moving TOWARD the
server must not count as a flight onset, a masked-but-nonzero value and an identity swap must
both be caught.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402

PASSED, FAILED = [], []
ACCEPTED = ("PASS", "CONTROL_PASS", "BFMD_SERVE_REVIEW_REQUIRED")


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def test_outputs(doc, cands):
    print("outputs and QC table")
    recs = doc["records"]
    check("one QC record per frozen candidate", len(recs) == len(cands["candidates"])
          and {r["event_id"] for r in recs} == {c["event_id"] for c in cands["candidates"]})
    with io.open(S.OUT_CSV, encoding="utf-8") as fh:
        rd = csv.DictReader(fh)
        rows = list(rd)
        cols = rd.fieldnames
    check("QC CSV has exactly the brief's 19 columns in order", cols == S.QC_COLUMNS)
    check("QC CSV has one row per candidate", len(rows) == len(recs))
    check("every rejection carries a brief category",
          all(r["rejection_reason"] in S.REJECTION_CATEGORIES for r in recs
              if r["qc_status"] == "REJECTED"))
    check("every accepted record has no rejection reason",
          all(r.get("rejection_reason") is None for r in recs if r["qc_status"] in ACCEPTED))
    frozen_high = [r for r in recs if r["target"] == "high_serve"
                   and r["dataset"] != "FineBadminton-20K x ShuttleSet"]
    check("the frozen seed stays inside the brief's 20-50 per target",
          20 <= len(frozen_high) <= 50 and 20 <= doc["status"]["LOW_SERVE_CANDIDATES"] <= 50)
    ext = [r for r in recs if r["dataset"] == "FineBadminton-20K x ShuttleSet"]
    check("the cross-annotated extension is declared in the status breakdown",
          str(len(ext)) in doc["status"]["HIGH_SERVE_CANDIDATES_BREAKDOWN"])
    check("every extension candidate takes its contact from an annotation, never an estimate",
          all(r.get("contact_frame_source") in (None, "source_annotation") for r in ext))


def test_windows(doc):
    print("windows: exact, unpadded, uncut, contact-local court")
    acc = [r for r in doc["records"] if r["qc_status"] in ACCEPTED]
    for r in acc:
        e = r["event_id"][:40]
        src = r["source_video"]
        ok = (r["window_end"] - r["window_start"] + 1 == 31 and r["window_frames"] == 31
              and r["contact_index"] == 15 and r["temporal_order_ok"]
              and r["window_start"] == r["contact_frame"] - 15
              and r["window_start"] >= 0 and r["window_end"] < src["frame_count"])
        check("%s: 31 exact frames inside the source, contact at index 15" % e, ok)
        check("%s: no camera cut by either detector" % e,
              r["camera_cut"] is False and len(r["camera_cut_detail"]["pipeline_shot_ids"]) == 1
              and not r["camera_cut_detail"]["histogram_cuts"])
        check("%s: court from inside the window, nearest the contact" % e,
              r["court_source_frame"] is not None
              and r["window_start"] <= r["court_source_frame"] <= r["window_end"]
              and r["court_frame_distance"] == abs(r["court_source_frame"] - r["contact_frame"]))
        check("%s: every window frame decoded, no timestamp gap" % e,
              r["decode_check"]["frames_decoded"] == 31 and not r["decode_check"]["corrupt_frames"]
              and not r["decode_check"]["timestamp_discontinuities"])
        check("%s: player and shuttle evidence" % e,
              r["player_present"] and r["shuttle_present"]
              and r["player_track_quality"] == "CONSISTENT")
    check("padding is never used", doc["padding_used"] is False)


def test_contact(doc):
    print("contact frames")
    for r in doc["records"]:
        ann = r.get("contact_annotation")
        if ann is not None and r.get("contact_frame") is not None:
            check("%s: annotated contact is never moved" % r["event_id"][:40],
                  r["contact_frame"] == ann)
    acc = [r for r in doc["records"] if r["qc_status"] in ACCEPTED]
    check("every accepted sample has a VALIDATED contact",
          all(r["contact_frame_status"].startswith("VALIDATED") for r in acc))
    ev = doc["estimator_validation"]
    interval_ok = [r for r in acc if r["contact_frame_source"].startswith("flight_onset")]
    check("an interval-source contact is accepted only if the estimator passed validation",
          ev["valid"] or not interval_ok)
    check("estimator validation uses the thresholds fixed in code",
          ev["tolerance_frames"] == S.CONTACT_TOL and ev["required_agreement"] == S.EST_MIN_AGREE
          and ev["required_coverage"] == S.EST_MIN_COVER)
    check("estimator validation ran on BFMD annotated contacts", ev["events"] >= 20)


def test_labels(doc):
    print("labels")
    recs = doc["records"]
    for r in recs:
        if r["target"] == "low_serve_review":
            check("BFMD generic %s is never labelled" % r["event_id"][:30],
                  r.get("stroke_class") is None and r["qc_status"] != "PASS")
    hs = [r for r in recs if r["qc_status"] == "PASS" and r["target"] == "high_serve"]
    check("every valid High Serve rests on an explicit source label",
          all(r["stroke_class"] == "high_serve" and r["label_basis"] == "EXPLICIT_NAME"
              for r in hs))
    ls = [r for r in recs if r["qc_status"] == "PASS" and r["target"] == "low_serve"]
    check("every valid Low Serve rests on an evidence rule or a documented definition",
          all(r["stroke_class"] == "low_serve" and (r["label_basis"].startswith("EVIDENCE_RULE")
                                                   or r["label_basis"] == "DOCUMENTED_DEFINITION")
              for r in ls))
    vb = [r for r in recs if r["dataset"] == "VideoBadminton"]
    check("every VideoBadminton clip is rejected for pre-contact evidence, unpadded",
          vb and all(r["qc_status"] == "REJECTED"
                     and r["rejection_reason"] == "INSUFFICIENT_PRECONTACT"
                     and r.get("feature_shape") is None for r in vb))


def test_features(doc):
    print("features")
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    z = np.load(S.OUT_NPZ)
    keys = list(z["keys"])
    acc = {r["event_id"] for r in doc["records"] if r["qc_status"] in ACCEPTED}
    check("saved tensors are exactly the accepted samples", set(keys) == acc)
    X = z["X"]
    check("saved tensors are (N, 31, 104)", X.ndim == 3 and X.shape[1:] == (31, 104))
    check("no NaN or inf", bool(np.isfinite(X).all()))
    check("no masked-but-nonzero value in any saved tensor",
          all(not S.mask_violations(x, names) for x in X))
    if len(X):
        bad = X[0].copy()
        pi = names.index("player.present")
        absent = np.where(bad[:, pi] < .5)[0]
        f = int(absent[0]) if len(absent) else 0
        bad[f, pi] = 0.0
        bad[f, names.index("player.court_x")] = 0.7
        check("mutation: a masked-but-nonzero value is caught", bool(S.mask_violations(bad, names)))
        sw = X[0].copy()
        pres = np.where(sw[:, pi] > .5)[0]
        j = int(pres[-1])
        sw[j, names.index("player.court_y")] = 1.0 - sw[j, names.index("player.court_y")]
        trk = S.player_track(sw, names, 0.5)
        check("mutation: a mid-window identity swap is caught",
              (trk["side_flips"] or 0) > 0 or (trk["max_step"] or 0) > S.MAX_PLAYER_JUMP)
        from src.stroke_temporal import classifier as CL
        import torch
        net = CL.TemporalStrokeClassifier().build()
        net.eval()
        with torch.no_grad():
            out = net(torch.from_numpy(X).float())
        check("the 9-class consumer accepts every saved sample -> [N, 9]",
              list(out.shape) == [len(X), 9])


def test_gates_both_ways():
    print("gates driven both ways on synthetic input")
    import cv2
    tmp = tempfile.mkdtemp(prefix="_p5b_")      # the temp folder: no video is written in the repo
    path = os.path.join(tmp, "cut.mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (160, 90))
    for i in range(40):
        img = np.zeros((90, 160, 3), np.uint8)
        img[:, :, :] = 20 if i < 20 else 230
        img[10:30, 10 + i:30 + i] = 128
        vw.write(img)
    vw.release()
    d = S.decode_window(path, 5, 31, 25.0)
    check("mutation: a synthetic hard cut is detected", len(d["histogram_cuts"]) >= 1)
    d2 = S.decode_window(path, 0, 15, 25.0)
    check("no cut is reported inside one continuous shot", not d2["histogram_cuts"])
    check("a synthetic 31-frame read decodes every frame", d["frames_decoded"] == 31)
    import shutil
    shutil.rmtree(tmp, ignore_errors=True)

    class Court:
        net_y = 0.5

        def to_court(self, x, y):
            return x / 1000.0, y / 1000.0

        def side_of(self, y):
            return "top" if y < 0.5 else "bottom"

    court = Court()
    box = [400.0, 600.0, 460.0, 760.0]              # bottom half, 160 px tall
    kp = [[430.0, 700.0]] * 17
    pose = {"bbox": box, "keypoints_pixels": kp, "visibility": [1.0] * 17}
    poses = {f: [pose] for f in range(0, 40)}
    away = {f: {"x": 455.0 + 12 * (f - 20), "y": 640.0 - 15 * (f - 20)} for f in range(20, 30)}
    t, _ = S.flight_onset(poses, away, "bottom", court, (10, 35))
    check("a shuttle leaving the server gives an onset at its first frame", t == 20)
    toward = {f: {"x": 700.0 - 30 * (f - 20), "y": 400.0 + 30 * (f - 20)} for f in range(20, 30)}
    t2, why = S.flight_onset(poses, toward, "bottom", court, (10, 35))
    check("a shuttle arriving at the server is NOT an onset", t2 is None)
    held = {f: {"x": 440.0, "y": 650.0} for f in range(15, 30)}
    t3, _ = S.flight_onset(poses, held, "bottom", court, (10, 35))
    check("a shuttle held still in the hand is NOT an onset", t3 is None)


def test_no_training(doc, cands):
    print("no training, no splits, src untouched")
    check("no training performed", doc["training_performed"] is False)
    for part in ("train", "val", "test"):
        check("no production_stroke_%s.jsonl" % part,
              not os.path.exists(os.path.join(ROOT, "data", "manifests",
                                              "production_stroke_%s.jsonl" % part)))
    import datetime
    t0 = datetime.datetime.fromisoformat(cands["generated_at"]).timestamp()
    for rel in ("src/stroke/feature_builder.py", "src/stroke_temporal/classifier.py",
                "src/stroke/stroke_inference.py", "src/stroke/court_frame.py"):
        check("%s not modified during the phase" % rel,
              os.path.getmtime(os.path.join(ROOT, rel)) < t0)
    st = doc["status"]
    check("FINAL_STATUS is PASS exactly when every success criterion holds",
          (st["FINAL_STATUS"] == "SEED_VALIDATION_PASS") == all(st["SUCCESS_CRITERIA"].values()))
    check("training reported NOT_PERFORMED", st["TRAINING"] == "NOT_PERFORMED")


def test_provenance(doc):
    # Until 2026-10-25 this re-hashed every source video the records name (64 files: FineBadminton,
    # Fine-Badminton, VideoBadminton, ShuttleSet broadcasts, BFMD) on every regression. Those are
    # restricted, so no source video is opened or stat'ed here: the records are checked against
    # the project's recorded fingerprints, and the builder's hashing on a synthetic clip.
    print("provenance (records only; no source video is opened)")
    exts = (".mp4", ".mov", ".avi", ".mkv", ".m4v", ".webm")
    opened, armed = [], [True]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], str) and \
                args[0].lower().endswith(exts):
            opened.append(args[0])
    sys.addaudithook(hook)
    try:
        ident = load(os.path.join(ROOT, "reports", "phase5c", "video_identity.json"))["videos"]
        by_path = {}
        for r in doc["records"]:
            if r["qc_status"] == "REJECTED" and r["rejection_reason"] == "SOURCE_VIDEO_UNAVAILABLE":
                continue
            p, sha, eid = r["provenance"]["video_path"], r.get("video_sha256") or "", r["event_id"][:40]
            check("%s: a sha256 is recorded" % eid,
                  len(sha) == 64 and all(c in "0123456789abcdef" for c in sha))
            check("%s: provenance names the source file and rights" % eid,
                  bool(r["provenance"].get("source_file")) and "rights_status" in r["provenance"])
            by_path.setdefault(p, set()).add(sha)
            known = ident.get(p) or ident.get(p.replace("\\", "/"))
            if known:
                check("%s: sha256 equals the project's recorded fingerprint" % eid,
                      known.get("sha256") == sha)
        check("every source video carries ONE sha256 across its records",
              all(len(s) == 1 for s in by_path.values()))
        covered = [p for p in by_path if ident.get(p) or ident.get(p.replace("\\", "/"))]
        check("the recorded-fingerprint cross-check is not vacuous (%d of %d source videos)"
              % (len(covered), len(by_path)), len(covered) > 0)
    finally:
        armed[0] = False                       # an audit hook cannot be removed; disarmed
    check("no source video was opened", opened == [])
    # the builder records a file's OWN sha256 - shown on a synthetic clip in the temp folder
    import cv2
    import shutil
    d = tempfile.mkdtemp(prefix="_p5b_sha_")
    try:
        path = os.path.join(d, "synthetic.mp4")
        vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (64, 48))
        for i in range(10):
            vw.write(np.full((48, 64, 3), i * 20, np.uint8))
        vw.release()
        src = S.source_validation({"video_path": path})
        check("the builder's recorded sha256 is the file's own (synthetic clip)",
              src.get("sha256") == sha256_of(path))
        check("the builder decodes the synthetic clip and counts its frames",
              src.get("decodes") is True and src.get("frame_count") == 10)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def main():
    doc = load(S.OUT_JSON)
    cands = load(S.CAND)
    test_outputs(doc, cands)
    test_windows(doc)
    test_contact(doc)
    test_labels(doc)
    test_features(doc)
    test_gates_both_ways()
    test_no_training(doc, cands)
    test_provenance(doc)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
