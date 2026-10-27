"""
PHASE 5E - unified perception rebuild invariants (brief section 22, tests A-AE).

    .venv313/Scripts/python.exe tests/test_phase5e_unified_rebuild.py

Reads the real 5E artifacts and audit document. Mutation cases work on COPIES (a perception
cache with one frame removed, a synthetic cut video, synthetic records) in a scratch folder,
with a SYNTHETIC reviewer and a temporary annotation store; nothing real is written.
"""
from __future__ import annotations

import collections
import gzip
import hashlib
import inspect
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
TMP = tempfile.mkdtemp(prefix="_p5e_", dir=os.path.join(ROOT, "outputs"))

import numpy as np                                                       # noqa: E402

import phase5b_serve_seed as S                                          # noqa: E402
import phase5c_serve_scale as C                                         # noqa: E402
import phase5c_qc as Q5C                                                # noqa: E402
import phase5d_readiness_audit as D                                     # noqa: E402
import phase5e_unified_rebuild as E                                     # noqa: E402
import phase5e_qc as Q                                                  # noqa: E402
import phase5e_audit as A                                               # noqa: E402
from streamlit_app.services import high_serve_contact_annotation_service as SVC  # noqa: E402

PASSED, FAILED = [], []
REV = [{"reviewer_id": "TEST_REVIEWER_NOT_A_PERSON", "display_name": "test",
        "role": "BADMINTON_DOMAIN_REVIEWER", "status": "ACTIVE",
        "scope": ["serve_contact_annotation"]}]
FROZEN = ["smash", "drop", "clear", "drive", "lift", "net_shot", "high_serve", "flick_serve",
          "low_serve"]
ORIG_PERC = Q.S_PERC_PATH


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def jsonl(path):
    return Q.jsonl(path)


def split_like(files):
    """Data files named like a partition manifest (a log or report is not a manifest)."""
    import re
    return [f for f in files if f.lower().endswith((".jsonl", ".json", ".csv", ".npz", ".txt"))
            and re.search(r"(^|[_\-.])(splits?|train|val|valid|validation|test)([_\-.]|$)",
                          f.lower())]


def h(x):
    return hashlib.sha256(np.ascontiguousarray(x, np.float32).tobytes()).hexdigest()


def meta():
    return jsonl(Q.U_META)


def rebuild():
    return jsonl(Q.REBUILD_QC)


def cache(path):
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        return json.load(fh)


def unified():
    z = np.load(Q.U_NPZ)
    return [str(k) for k in z["keys"]], [str(c) for c in z["classes"]], z["X"]


# ==================================================================== A-C identity
def tA(doc):
    print("A. source event recovery")
    win = load(E.BFMD_WIN_JSON)
    check("A. the 5D replay behind every identity is bit-identical",
          all(v["bit_identical"] for v in win["verification"].values()))
    by_key = {w["key"]: w for w in win["windows"]}
    ev = Q.events()
    check("A. event ids are unique", len({e["event_id"] for e in ev}) == len(ev))
    ok = True
    for e in ev:
        w = by_key.get("%s|%d" % (e["source_video_id"], e["original_contact_frame"]))
        ok = ok and w is not None and w["cache_index"] == e["old_feature_row"] \
            and w["partition"] == e["old_partition"] and w["side"] == e["side"] \
            and w["source_label"] == e["original_annotation_label"] \
            and w["stroke_class"] == (e["class"] if e["role"] == "production" else None)
    check("A. every event is exactly one 5D window (row, partition, side, label)", ok)
    old = {r["key"] for r in jsonl(D.BFMD_QC)}
    prod = {"%s|%d" % (e["source_video_id"], e["original_contact_frame"]) for e in ev
            if e["role"] == "production"}
    check("A. production events == the 8,214 BFMD windows 5D audited", prod == old
          and len(prod) == 8214)
    check("A. every generic-serve control is a BFMD 'serve' with no class",
          all(e["original_annotation_label"] == "serve" and e["class"] is None
              for e in ev if e["role"] == "generic_serve_control"))


def tB(doc, m):
    print("B. exact video identity")
    ident = load(Q.IDENTITY)
    canon = ident["canonical_sha"]
    check("B. every row's canonical video is the identity map's", all(
        r["canonical_video"] == canon.get(r["video_path"], r["video_sha256"]) for r in m))
    bf = [r for r in m if r["dataset"] == "BFMD"]
    check("B. BFMD rows carry the hashed sha of their video", all(
        r["video_sha256"] == ident["bfmd_videos"][r["video_path"]]["sha256"] for r in bf))
    small = min(ident["bfmd_videos"], key=lambda p: ident["bfmd_videos"][p]["frames"] or 0)
    check("B. spot check: recomputed sha256 of %s matches" % os.path.basename(small)[:40],
          D.sha256_file(S.R(small)) == ident["bfmd_videos"][small]["sha256"])
    tw = ident["twins"]
    check("B. twin tests ran (sha, geometry+frames, name)", all(
        k in tw for k in ("identical_sha", "identical_geometry_checked",
                          "same_broadcast_by_frames", "same_match_by_name")))
    base = load(os.path.join(C.REP5C, "video_identity.json"))
    check("B. the 5C broadcast twins still resolve to the ShuttleSet sha", all(
        canon.get(p["finebadminton"]) == base["canonical_sha"].get(p["finebadminton"])
        for p in base["same_broadcast_pairs"]))


def tC(doc, m):
    print("C. exact frame identity")
    ev = {e["event_id"]: e for e in Q.events()}
    bf = [r for r in m if r["origin"] == "phase5e_bfmd_rebuild"]
    check("C. every BFMD contact is the ORIGINAL annotated frame (never moved)", all(
        r["contact_frame"] == ev[r["event_id"]]["original_contact_frame"] for r in bf))
    check("C. every window is [contact-15, contact+15]", all(
        r["window"] == [r["contact_frame"] - 15, r["contact_frame"] + 15] for r in m))
    recs = {r["event_id"]: r for r in rebuild()}
    check("C. every counted window decoded seek-exact", all(
        recs[r["event_id"]]["decode_check"]["seek_frame_exact"] is not False for r in bf))
    sample = bf[:: max(1, len(bf) // 40)]
    ok = True
    for r in sample:
        d = cache(S.R(r["perception_cache"]))
        have = {x["frame_index"] for x in d["records"]}
        ok = ok and d["span"][0] <= r["window"][0] and d["span"][1] >= r["window"][1] \
            and all(f in have for f in range(r["window"][0], r["window"][1] + 1))
    check("C. the perception cache covers every frame of %d sampled windows" % len(sample), ok)


# ==================================================================== D-J one pipeline
def tD_H(doc):
    print("D-H. one perception pipeline, one configuration")
    src5e = inspect.getsource(E.perceive)
    src5b = inspect.getsource(S.perceive)
    src5c = inspect.getsource(C.perceive)
    for name, src in (("5E", src5e), ("5B", src5b), ("5C", src5c)):
        check("D. %s perception runs UnifiedPerceptionPipeline from config/unified_pipeline.yaml"
              % name, "UnifiedPerceptionPipeline(cfg, base)" in src
              and 'load_configs(R("config", "unified_pipeline.yaml"))' in src)
    check("D. model metadata was captured when the 5E run started",
          os.path.exists(os.path.join(E.OUT, "model_metadata_at_run.json")))
    at, cur = load(E.FINGERPRINT_AT_PERCEPTION), load(E.FINGERPRINT)
    for k, letter in (("person_detector", "E"), ("racket_detector", "E"),
                      ("shuttle_detector", "H"), ("court_model", "G"),
                      ("config/unified_pipeline.yaml", "E"), ("configs/tracking.yaml", "E"),
                      ("unified_pipeline", "D")):
        check("%s. %s unchanged since perception ran (%s)" % (letter, k, at["files_sha256"][k][:12]),
              at["files_sha256"][k] == cur["files_sha256"][k] != "MISSING")
    check("F. pose model and revision unchanged", at["pose_model"] == cur["pose_model"]
          and cur["pose_model"]["revision"])
    # the caches themselves: a 5E span and a 5C Low Serve cache have the same producers
    bf = next(r for r in meta() if r["origin"] == "phase5e_bfmd_rebuild")
    lo = next(r for r in meta() if r["origin"] == "phase5c_low_serve")
    a, b = cache(S.R(bf["perception_cache"]))["records"], cache(S.R(lo["perception_cache"]))[
        "records"]

    def models(recs):
        return {p["pose"].get("model") for x in recs for p in (x.get("players") or [])
                if (p.get("pose") or {}).get("model")}
    check("F. the same pose model produced the BFMD span and the Low Serve cache",
          models(a) and models(a) == models(b))
    check("G. the same court record schema in both caches",
          set(a[0]["court"]) == set(b[0]["court"]))
    sa = next((x["shuttle"] for x in a if x.get("shuttle")), None)
    sb = next((x["shuttle"] for x in b if x.get("shuttle")), None)
    check("H. the same shuttle record schema in both caches", sa and sb and set(sa) == set(sb))
    check("D. the same frame-record schema version", {x["schema_version"] for x in a}
          == {x["schema_version"] for x in b})


def tI_J(doc, m):
    print("I-J. one player-selection policy, one QC")
    src = inspect.getsource(Q.qc)
    check("J. 5E QC calls 5B qc_one, 5C refine, the contact-local quad and diagnostics",
          all(s in src for s in ("S.qc_one(", "Q5C.refine(", "Q5C.contact_local_quad(",
                                 "Q5C.diagnostics(")))
    fp = load(E.FINGERPRINT)
    check("J. the fingerprint's QC thresholds are the module's", all(
        getattr(S, k) == v for k, v in fp["qc_thresholds"].items()))
    check("I. player thresholds are the frozen 5B ones",
          (S.MIN_PLAYER_FRAMES, S.MAX_PLAYER_JUMP, S.MIN_POST_SHUTTLE, S.CONTACT_TOL,
           S.PRE, S.POST) == (16, 0.10, 5, 3, 15, 15))
    recs = {r["event_id"]: r for r in rebuild()}
    low = {r["event_id"]: r for r in jsonl(Q.LOW_ACC)}
    gate = ("camera_cut", "camera_cut_detail", "decode_check", "court_orientation_status",
            "court_frame_distance", "player_track", "player_track_quality", "shuttle_track",
            "mask_violations", "contact_frame_status", "contact_estimate", "feature_shape",
            "temporal_order_ok", "nan_count", "inf_count", "diagnostics")
    ok = all(all(k in (recs.get(r["event_id"]) or low.get(r["event_id"]) or {"x": 1})
                 for k in gate) for r in m if r["origin"] in ("phase5e_bfmd_rebuild",
                                                              "phase5c_low_serve"))
    check("J. BFMD and Low Serve windows carry the same QC evidence fields", ok)
    check("I. every counted BFMD hitter was associated by the same builder (player_track)",
          all("present_frames" in recs[r["event_id"]]["player_track"]
              for r in m if r["origin"] == "phase5e_bfmd_rebuild"))


# ==================================================================== K-S window + gates
def records_of(m):
    recs = {r["event_id"]: r for r in rebuild()}
    low = {r["event_id"]: r for r in jsonl(Q.LOW_ACC)}
    seed = {r["event_id"]: r for r in S.load(S.OUT_JSON)["records"]}
    hh = {r["event_id"]: r for r in jsonl(Q.HIGH_ACC)}
    return [(r, recs.get(r["event_id"]) or low.get(r["event_id"]) or hh.get(r["event_id"])
             or seed.get(r["event_id"])) for r in m]


def tK_S(doc, m):
    rs = records_of(m)
    print("K-S. window and gates over %d counted windows" % len(rs))
    check("every counted window has its QC record", all(r is not None for _, r in rs))
    check("K. exactly 31 frames, contact at index 15", all(
        q["window_end"] - q["window_start"] + 1 == 31 == q["window_frames"]
        and q["contact_index"] == 15 and q["temporal_order_ok"] for _, q in rs))
    keys, classes, X = unified()
    check("L. unified_features.npz is (N, 31, 104), finite", X.shape[1:] == (31, 104)
          and len(keys) == len(m) and bool(np.isfinite(X).all()))
    check("M. no window starts before frame 0 or ends after the last frame", all(
        q["window_start"] >= 0 and q["window_end"] < q["source_video"]["frame_count"]
        for _, q in rs))
    names = list(__import__("src.stroke.feature_builder", fromlist=["x"]).FEATURE_NAMES)
    check("N/O. the mask contract holds for every counted tensor",
          not any(S.mask_violations(x, names) for x in X))
    pi = names.index("player.present")
    check("N. absent-player frames are exactly zero in pose (no invented pose)", all(
        float(np.abs(x[x[:, pi] < .5][:, :51]).sum()) == 0.0 for x in X))
    si = names.index("shuttle.present")
    sh = [i for i, n in enumerate(names) if n.startswith("shuttle.") and n != "shuttle.present"
          and n.split(".")[1] in ("court_x", "court_y")]
    check("N. absent-shuttle frames have zero shuttle position (no invented shuttle)", all(
        float(np.abs(x[x[:, si] < .5][:, sh]).sum()) == 0.0 for x in X))
    bad = np.array(X[0], copy=True)
    k = int(np.argmin(bad[:, si]))
    bad[k, si] = 0.0
    bad[k, names.index("shuttle.court_x")] = 0.37
    check("O. mutation: a masked-but-nonzero shuttle value is a mask violation",
          bool(S.mask_violations(bad, names)))
    check("P. no counted window has a camera cut",
          all(q["camera_cut"] is False for _, q in rs))
    import cv2
    path = os.path.join(TMP, "cut.mp4")
    vw = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 25, (160, 90))
    for i in range(60):
        img = np.full((90, 160, 3), 20 if i < 30 else 230, np.uint8)
        img[20:40, 10 + i:30 + i] = (0, 128, 255) if i < 30 else (255, 0, 0)
        vw.write(img)
    vw.release()
    check("P. mutation: the histogram cut detector finds a synthetic cut",
          bool(S.decode_window(path, 15, 31, 25.0)["histogram_cuts"]))
    check("P. ... and none inside one continuous shot",
          not S.decode_window(path, 0, 25, 25.0)["histogram_cuts"])
    check("Q. every counted court has the far end at the top", all(
        (q.get("court_orientation_status") or q.get("court_orientation")) == "FAR_END_AT_TOP"
        for _, q in rs))
    r = Q5C.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_COURT",
                    "rejection_detail": "COURT_ORIENTATION_FLIPPED"}, {})
    check("Q. mutation: a flipped court is UPSIDE_DOWN_COURT",
          r["rejection_reason"] == "UPSIDE_DOWN_COURT")
    check("Q. mutation: a degenerate quad is invalid geometry",
          bool(Q5C.quad_problems([[0, 0], [1, 0], [1, 1], [0, 1]])))
    check("R. every counted hitter is present >= 16/31, at contact, consistent", all(
        q["player_track"]["present_frames"] >= 16 and q["player_track"]["present_at_contact"]
        and q["player_track_quality"] == "CONSISTENT" for _, q in rs))
    r = Q5C.refine({"qc_status": "REJECTED", "rejection_reason": "MISSING_PLAYER",
                    "rejection_detail": "HITTER_NOT_ASSOCIATED_AMBIGUOUS_SAME_SIDE"}, {})
    check("R. mutation: an ambiguous hitter is PLAYER_SELECTION_UNCERTAIN",
          r["rejection_reason"] == "PLAYER_SELECTION_UNCERTAIN")
    check("S. every counted window sees the shuttle in >= 5 post-contact frames",
          all(q["shuttle_track"]["post_contact"] >= 5 for _, q in rs))
    ms = [q for q in rebuild() if q.get("rejection_reason") == "MISSING_SHUTTLE"]
    check("S. every MISSING_SHUTTLE rejection really had < 5 post-contact frames",
          all(q["shuttle_track"]["post_contact"] < 5 for q in ms))
    check("contact: every counted BFMD contact was corroborated within +-3", all(
        q["contact_frame_status"] == "VALIDATED_BY_EVIDENCE"
        and abs(q["contact_estimate"] - q["contact_frame"]) <= 3
        for r_, q in rs if r_["origin"] == "phase5e_bfmd_rebuild"))


def tM_mutation():
    print("M/V. mutation on a real cache: a missing frame rejects; the intact cache reproduces")
    acc = next((r for r in rebuild() if r["qc_status"] == "PASS"), None)
    if acc is None:
        check("M. a passing BFMD event exists to mutate", False)
        return
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    e = acc["source_event"]
    c = Q.candidate(e)
    d = cache(E.span_path(e["span_id"]))
    keep = os.path.join(TMP, "intact.json.gz")
    with gzip.open(keep, "wt", encoding="utf-8") as fh:
        json.dump(d, fh)
    cut = dict(d, records=[x for x in d["records"]
                           if x.get("frame_index") != acc["contact_frame"] + 3])
    holed = os.path.join(TMP, "holed.json.gz")
    with gzip.open(holed, "wt", encoding="utf-8") as fh:
        json.dump(cut, fh)
    try:
        S.perc_path = lambda _c: keep
        a = S.qc_one(dict(c), False, FB, names)
        S.perc_path = lambda _c: holed
        b = S.qc_one(dict(c), False, FB, names)
    finally:
        S.perc_path = ORIG_PERC
    stored = Q.load_npz(Q.REBUILD_NPZ)[acc["event_id"]]
    check("V. the intact cache reproduces the stored tensor bit-for-bit",
          a.get("_X") is not None and h(a["_X"]) == h(stored))
    check("M. one missing frame rejects the window (no padding, no interpolation)",
          b["qc_status"] == "REJECTED" and b["rejection_reason"] == "INVALID_WINDOW"
          and "MISSING_FRAME" in b["rejection_detail"])


# ==================================================================== T-X artifacts
def tT_X(doc, m):
    print("T-X. freshness, provenance, reproducibility, duplicates, fingerprint")
    arts = [Q.U_NPZ, Q.REBUILD_NPZ, Q5C.LOW_NPZ, S.OUT_NPZ, Q5C.HIGH_NPZ]
    reps = [A.REPORTS[k] for k in A.REPORTS]
    check("T. no report is older than a feature artifact", D.stale_reports(reps, arts) == [])
    check("T. the audit recorded freshness YES", doc["status"]["FEATURE_ARTIFACT_FRESH"] == "YES")
    old = os.path.join(TMP, "old.md")
    with io.open(old, "w") as fh:
        fh.write("x")
    past = time.time() - 10 ** 7
    os.utime(old, (past, past))
    check("T. mutation: an old report is flagged stale", D.stale_reports([old], arts) == [old])
    hs = load(Q.HASHES)["sha256"]
    for k in ("outputs/phase5e/unified_features.npz", "outputs/phase5e/unified_metadata.jsonl",
              "outputs/phase5e/unified_provenance.jsonl", "outputs/phase5e/unified_qc.csv"):
        check("T. %s sha256 matches artifact_hashes.json" % os.path.basename(k),
              D.sha256_file(S.R(k)) == hs.get(k))
    check("U. no provenance gaps", doc["provenance_gaps"] == {}
          and doc["status"]["PROVENANCE_COMPLETE"] == "YES")
    prov = jsonl(Q.U_PROV)
    check("U. every provenance row names source file, row and LICENSE_BLOCKED rights", all(
        p["provenance"].get("source_file") and p["provenance"].get("source_row")
        and p["provenance"].get("rights_status") == "LICENSE_BLOCKED" for p in prov))
    check("U. every BFMD row links its old artifact, row and identity proof", all(
        p["provenance"].get("old_feature_artifact") and p["provenance"].get(
            "old_feature_row") is not None and p["provenance"].get("old_identity_proof")
        for p in prov if p["origin"] == "phase5e_bfmd_rebuild"))
    check("U. metadata and provenance rows align 1:1 with the feature rows", [
        r["event_id"] for r in m] == [p["event_id"] for p in prov] == unified()[0])
    rp = load(Q.REPRO)
    for k in ("low_serve", "high_serve_seed", "bfmd_rebuild_sample"):
        check("V. %s: %d of %d recomputed tensors identical" % (
            k, rp[k]["identical"], rp[k]["recomputed"]),
              rp[k]["recomputed"] > 0 and rp[k]["identical"] == rp[k]["recomputed"])
    keys, _, X = unified()
    src = {**Q.load_npz(Q.REBUILD_NPZ), **Q.load_npz(Q5C.LOW_NPZ), **Q.load_npz(S.OUT_NPZ),
           **Q.load_npz(Q5C.HIGH_NPZ)}
    check("V. every unified tensor equals its generating artifact",
          all(h(X[i]) == h(src[k]) for i, k in enumerate(keys)))
    check("W. no duplicate physical event remains", doc["duplicates_remaining"] == []
          and A.remaining_duplicates([{"canonical_video": r["canonical_video"],
                                       "side": r["side"], "contact_frame": r["contact_frame"],
                                       "event_id": r["event_id"]} for r in m]) == [])
    recs = [{"role": "production", "qc_status": "PASS", "event_id": "a", "side": "top",
             "contact_frame": 100, "video_sha256": "s1",
             "provenance": {"video_path": "v.mp4"}},
            {"role": "production", "qc_status": "PASS", "event_id": "b", "side": "top",
             "contact_frame": 110, "video_sha256": "s1",
             "provenance": {"video_path": "v_twin.mp4"}},
            {"role": "production", "qc_status": "PASS", "event_id": "c", "side": "bottom",
             "contact_frame": 110, "video_sha256": "s2",
             "provenance": {"video_path": "v.mp4"}}]
    Q.dedup(recs, {"v.mp4": "s1", "v_twin.mp4": "s1"}, [])
    check("W. mutation: the same event under a twin filename is a DUPLICATE_EVENT",
          recs[1]["qc_status"] == "REJECTED" and recs[1]["duplicate_of"] == "a")
    check("W. mutation: the opposite side at the same time is not a duplicate",
          recs[2]["qc_status"] == "PASS")
    fp = load(E.FINGERPRINT)
    check("X. fingerprint names git head, python, torch, pose model and thresholds", all(
        fp.get(k) for k in ("git_head", "python", "torch", "pose_model", "qc_thresholds",
                            "resolved_thresholds")))
    check("X. no fingerprinted file is MISSING", "MISSING" not in fp["files_sha256"].values())
    check("X. every fingerprinted file still has its recorded hash", all(
        E.sha(p) == fp["files_sha256"][k] for k, p in fingerprint_files().items()))
    check("X. every rebuilt record carries the fingerprint sha", all(
        r.get("pipeline_fingerprint_sha256") == E.sha(E.FINGERPRINT)
        for r in rebuild() if r["qc_status"] != "PENDING_PERCEPTION"))


def fingerprint_files():
    src = inspect.getsource(E.fingerprint)
    fp = load(E.FINGERPRINT)
    out = {}
    for k in fp["files_sha256"]:
        p = {"config/unified_pipeline.yaml": S.R("config", "unified_pipeline.yaml"),
             "configs/tracking.yaml": S.R("configs", "tracking.yaml"),
             "feature_builder": S.R("src", "stroke", "feature_builder.py"),
             "court_frame": S.R("src", "stroke", "court_frame.py"),
             "stroke_inference_adapters": S.R("src", "stroke", "stroke_inference.py"),
             "unified_pipeline": S.R("src", "unified_pipeline.py"),
             "contact_local_court": S.R("streamlit_app", "services",
                                        "contact_stroke_service.py"),
             "qc_5b": S.R("scripts", "phase5b_serve_seed.py"),
             "qc_5c": S.R("scripts", "phase5c_qc.py"),
             "rebuild_5e": S.R("scripts", "phase5e_unified_rebuild.py"),
             "qc_5e": S.R("scripts", "phase5e_qc.py"),
             "audit_5e": S.R("scripts", "phase5e_audit.py"),
             "bfmd_contacts": S.CONTACTS}.get(k)
        if p and ('"%s"' % k) in src:
            out[k] = p
    return out


# ==================================================================== Y leakage
def tY(doc):
    print("Y. pipeline-source leakage audit")
    lk = doc["leakage"]
    b = lk["baseline"]
    check("Y. the 5D baseline is reproduced (pose-visibility proxy >= 0.99)",
          b["visibility_proxy"]["max_auc"] >= 0.99)
    check("Y. the rank AUC counts ties as half: identical inputs give 0.5",
          A.auc1([1.0] * 50, [1.0] * 60) == 0.5 and A.auc1([0, 1], [2, 3]) == 1.0)
    uni = {u["feature"]: u["auc"] for u in lk["residual_dataset_source"]["classifier"].get(
        "univariate_auc_top", [])}
    check("Y. a feature identical in every window never ranks as separating "
          "(context.is_contact_frame)", uni.get("context.is_contact_frame", 0.5) == 0.5)
    for name, c in (("baseline classifier", b["classifier"]),
                    ("residual class-matched classifier",
                     lk["residual_dataset_source"]["classifier"])):
        check("Y. %s reports AUC, accuracy, balanced accuracy, confusion matrix, ranking" % name,
              c.get("status") == "OK" and all(k in c for k in (
                  "auc", "accuracy", "balanced_accuracy", "confusion_matrix",
                  "coefficient_ranking", "univariate_auc_top", "group_auc")))
    check("Y. the unified corpus has one generation path and no old-path window",
          not lk["rebuilt"]["mixture_of_generation_paths"]
          and lk["rebuilt"]["old_path_windows_in_corpus"] == 0
          and len(lk["rebuilt"]["generation_paths"]) == 1)
    keys, _, X = unified()
    old = np.load(D.BFMD_WIN_NPZ)["X"]
    old_h = {h(x) for x in old}
    check("Y. no unified tensor is a copy of any old BFMD window",
          not any(h(x) in old_h for x in X))
    check("Y. the rule threshold is Phi(0.8/sqrt2), fixed from 5D's convention",
          abs(A.SUBSTANTIAL_AUC - 0.7142) < 1e-3)
    dec = doc["decision"]
    res = lk["residual_dataset_source"]["classifier"].get("auc")
    st = doc["status"]
    if res is not None and res >= A.SUBSTANTIAL_AUC:
        check("Y. AUC >= 0.714 => PIPELINE_LEAKAGE_STATUS FAIL, NOT_READY_FOR_SPLIT + review",
              dec["pipeline_leakage_gate"] == "FAIL" == st["PIPELINE_LEAKAGE_STATUS"]
              and st["FINAL_STATUS"] == "NOT_READY_FOR_SPLIT"
              and any("ENGINEERING_REVIEW" in r for r in dec["engineering_review"]))
    elif res is not None:
        check("Y. AUC < 0.714 => gate PASS (and nothing more is claimed from it)",
              dec["pipeline_leakage_gate"] == "PASS" == st["PIPELINE_LEAKAGE_STATUS"])
    else:
        check("Y. an unmeasured gate blocks the split", dec["pipeline_leakage_gate"] ==
              "NOT_MEASURED" and st["FINAL_STATUS"] == "NOT_READY_FOR_SPLIT")
    check("Y. the status threshold is the pre-registered 0.714",
          abs(float(st["PIPELINE_LEAKAGE_THRESHOLD"]) - 0.7142) < 1e-3)
    part = doc["partial_snapshot"]
    check("Y. the partial AUC is read from the frozen snapshot (sha matches the file)",
          part is not None and part["sha256"] == D.sha256_file(A.PARTIAL_SNAPSHOT)
          and str(part["visibility_proxy_max_auc"]) in st[
              "PHASE_5E_PARTIAL_PIPELINE_LEAKAGE_AUC"])
    check("Y. the partial number is labelled as the proxy, not the class-matched gate",
          "proxy" in st["PHASE_5E_PARTIAL_PIPELINE_LEAKAGE_AUC"]
          and "class-matched" in st["PHASE_5E_FINAL_PIPELINE_LEAKAGE_AUC"])
    check("Y. the final gate AUC in the status is the class-matched classifier's",
          st["PHASE_5E_FINAL_PIPELINE_LEAKAGE_AUC"].startswith(str(res)))
    rdk = lk["residual_dataset_source"]
    check("Y. the cause is inspected: fps, shared players, within-BFMD reference, detectors",
          all(k in rdk for k in ("classifier_30fps_only", "classifier_shared_players",
                                 "within_bfmd_reference", "detector_confidence", "evidence")))
    rng = np.random.default_rng(0)
    mk = lambda mu, n, v: [{"X": rng.normal(mu, 1, (31, 104)), "canonical_video": "%s%d" % (
        v, i % 6)} for i in range(n)]                                       # noqa: E731
    from src.stroke import feature_builder as FB
    names = list(FB.FEATURE_NAMES)
    same = A.diagnostic(mk(0, 60, "a"), mk(0, 60, "b"), names, "A", "B")
    far = A.diagnostic(mk(0, 60, "a"), mk(1, 60, "b"), names, "A", "B")
    check("Y. sanity: identical distributions give AUC near 0.5 (%.2f)" % same["auc"],
          same["auc"] < 0.7)
    check("Y. sanity: shifted distributions give AUC near 1 (%.2f)" % far["auc"],
          far["auc"] > 0.95)
    cls = {c: {"feature_ready": 100, "unique_matches": 5, "unique_players": 5} for c in FROZEN}
    split = {"video_leakage": [], "match_leakage": [], "cross_source_video_overlap": [],
             "unseen_video_leakage": [],
             "unseen_video_coverage": {c: {"events": 1} for c in FROZEN}}
    leak = {"rebuilt": {"mixture_of_generation_paths": False},
            "residual_dataset_source": {"classifier": {"auc": 0.95}},
            "class_aligned_with_dataset": True,
            "classes_from_one_dataset_only": {"low_serve": "ShuttleSet", "smash": "BFMD"}}
    cov = {"deferred_spans": 0, "failed_spans": 0, "total_spans": 1, "failed": [],
           "events": {"deferred": 0}}
    eq = {"verdict": "PASS", "by_kind": {}}
    dec_ = lambda **kw: A.decide(cls, leak, kw.get("cov", cov), [], {}, {},  # noqa: E731
                                 kw.get("eq", eq), True, split)
    d = dec_()
    check("Y. mutation: AUC 0.95 fails the leakage gate and blocks the split",
          d["status"] == "NOT_READY_FOR_SPLIT" and d["pipeline_leakage_gate"] == "FAIL")
    leak["residual_dataset_source"]["classifier"]["auc"] = 0.7142
    check("Y. mutation: AUC exactly at the threshold fails (>=)",
          dec_()["pipeline_leakage_gate"] == "FAIL")
    leak["residual_dataset_source"]["classifier"]["auc"] = 0.55
    check("Y. mutation: an inseparable source with nothing else wrong is READY_FOR_SPLIT",
          dec_()["status"] == "READY_FOR_SPLIT")
    check("EQ. mutation: a FAILED rally/event equivalence blocks the split",
          dec_(eq={"verdict": "FAIL", "by_kind": {}})["status"] == "NOT_READY_FOR_SPLIT")
    check("EQ. mutation: an INCOMPLETE equivalence blocks the split",
          dec_(eq={"verdict": "INCOMPLETE", "by_kind": {}})["status"] == "NOT_READY_FOR_SPLIT")
    check("COV. mutation: deferred spans block the split", dec_(cov=dict(
        cov, deferred_spans=3, events={"deferred": 9}))["status"] == "NOT_READY_FOR_SPLIT")
    check("COV. mutation: failed spans block the split", dec_(cov=dict(
        cov, failed_spans=1, failed=[{"span_id": "x"}]))["status"] == "NOT_READY_FOR_SPLIT")
    split["unseen_video_coverage"]["low_serve"] = {"events": 0}
    d = dec_()
    check("Y. mutation: a class absent from the unseen test alone gives WITH_LIMITATIONS",
          d["status"] == "READY_FOR_SPLIT_WITH_LIMITATIONS")
    leak["rebuilt"]["mixture_of_generation_paths"] = True
    check("Y. mutation: a mixture of generation paths blocks the split",
          dec_()["status"] == "NOT_READY_FOR_SPLIT")


# ==================================================================== equivalence, coverage
def tEQ(doc):
    print("EQ. rally-level vs event-level equivalence")
    eq = load(E.EQUIV)
    st = doc["status"]["RALLY_EVENT_EQUIVALENCE"]
    check("EQ. the verdict is PASS, FAIL or INCOMPLETE and the status agrees",
          eq["verdict"] in ("PASS", "FAIL", "INCOMPLETE")
          and (st == "PASS") == (eq["verdict"] == "PASS"))
    check("EQ. tolerance is 0 (byte-for-byte) and the rules are recorded",
          eq["tolerance"] == 0 and "fixed before" in eq["verdict_rule"]
          and "fixed before" in eq["sample_rule"])
    samp = load(Q.EQUIV_SAMPLE)
    mid = [r for r in eq["rows"] if r["kind"] == "MID_RALLY"]
    check("EQ. every pre-registered mid-rally event is in the comparison",
          [r["event_id"] for r in mid] == [c["event_id"] for c in samp["candidates"]])
    done = [r for r in eq["rows"] if r["status"] == "COMPARED"]
    check("EQ. mid-rally events really have a LONGER merged warm-up than the reference",
          all(r["warmup_frames"]["merged"] > r["warmup_frames"]["reference"]
              for r in done if r["kind"] == "MID_RALLY"))
    check("EQ. first-event comparisons start on the same frame",
          all(r["warmup_frames"]["merged"] == r["warmup_frames"]["reference"]
              for r in done if r["kind"] == "FIRST_EVENT"))
    check("EQ. an event is equivalent only if QC, tensor and measured components agree", all(
        r["equivalent"] == (r["qc_identical"] and r["measured_identical_in_window"] and (
            r["tensors"] == "neither" or r["tensor_identical"])) for r in done))
    check("EQ. the verdict follows from the rows", eq["verdict"] == "INCOMPLETE" or (
        eq["verdict"] == "PASS") == all(r["equivalent"] for r in done))
    check("EQ. the equivalence report exists and states the verdict",
          os.path.exists(Q.EQUIV_REPORT) and eq["verdict"] in io.open(
              Q.EQUIV_REPORT, encoding="utf-8").read())
    # mutation: the comparison itself - identical caches are equivalent; one nudged keypoint
    # inside the window is not
    r0 = next((r for r in done if r["kind"] == "MID_RALLY"), None)
    if r0 is None:
        check("EQ. a compared mid-rally event exists for the mutation", False)
        return
    c = next(x for x in samp["candidates"] if x["event_id"] == r0["event_id"])
    ref = Q.ref_cache(c)
    same = Q.compare_event(c, ref, ref, "MID_RALLY")
    check("EQ. mutation: a cache compared with itself is equivalent", same["equivalent"])
    d = cache(ref)
    f = c["contact_annotation"] + 2
    nudged = False
    for x in d["records"]:
        if x.get("frame_index") == f:
            for p in x.get("players") or []:
                kp = (p.get("pose") or {}).get("keypoints")
                if kp:
                    kp[9]["x"] = float(kp[9]["x"]) + 0.01
                    nudged = True
                    break
    path = os.path.join(TMP, "nudged.json.gz")
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump(d, fh)
    diff = Q.compare_event(c, ref, path, "MID_RALLY")
    check("EQ. mutation: a 0.01 px keypoint change inside the window breaks equivalence",
          nudged and not diff["equivalent"]
          and diff["components"]["pose"]["window_frames_differing"] == 1)


def tCOV(doc):
    print("COV. span coverage and section 26")
    cov = doc["span_coverage"]
    st = doc["status"]
    check("COV. spans: processed + failed + deferred == total", cov["processed_spans"]
          + cov["failed_spans"] + cov["deferred_spans"] == cov["total_spans"] == 1024)
    check("COV. spans: valid + rejected == processed",
          cov["valid_spans"] + cov["rejected_spans"] == cov["processed_spans"])
    check("COV. status span counts come from the coverage audit", all(
        st[k] == cov[v] for k, v in (("TOTAL_SPANS", "total_spans"),
                                     ("PROCESSED_SPANS", "processed_spans"),
                                     ("VALID_SPANS", "valid_spans"),
                                     ("REJECTED_SPANS", "rejected_spans"),
                                     ("FAILED_SPANS", "failed_spans"))))
    recs = rebuild()
    check("COV. event states add up", sum(cov["events"][k] for k in (
        "valid", "rejected", "failed", "deferred")) == cov["events"]["total"] == len(recs))
    check("COV. deferred events == events still PENDING_PERCEPTION",
          cov["events"]["deferred"] == sum(1 for r in recs
                                           if r["qc_status"] == "PENDING_PERCEPTION"))
    cb = doc["contact_by_class"]
    check("COV. contact rejection is reported for the seven BFMD classes and the control",
          set(cb) == {"smash", "drop", "clear", "drive", "lift", "net_shot", "flick_serve",
                      "generic_serve_control"})
    check("COV. contact rejection counts agree with the QC records", all(
        v["contact_uncertain"] == sum(1 for r in recs if r.get("rejection_reason") ==
                                      "CONTACT_UNCERTAIN" and (r.get("class_source") or
                                                               "generic_serve_control") == c)
        for c, v in cb.items()))
    check("26. no recorded artifact hash has changed",
          A.recheck_hashes(doc["artifact_hashes"]) == {}
          and doc["freshness"]["artifacts_changed_since_hashing"] == [])
    tmp = os.path.join(TMP, "art.bin")
    with io.open(tmp, "wb") as fh:
        fh.write(b"a")
    k = os.path.relpath(tmp, ROOT).replace("\\", "/")
    check("26. mutation: an artifact whose hash differs from the recorded one is flagged",
          k in A.recheck_hashes({k: "0" * 64}))
    check("UNSEEN_VIDEO_LEAKAGE is 0 and computed from event identities",
          st["UNSEEN_VIDEO_LEAKAGE"] == 0 == len(doc["existing_split_audit"][
              "unseen_video_leakage"]))
    check("SPLIT_MANIFESTS NOT_CREATED", st["SPLIT_MANIFESTS"] == "NOT_CREATED")
    check("the status block has exactly the section-31 fields", list(st) == [
        "TOTAL_SPANS", "PROCESSED_SPANS", "VALID_SPANS", "REJECTED_SPANS", "FAILED_SPANS",
        "TOTAL_FEATURE_READY_EVENTS", "SMASH", "DROP", "CLEAR", "DRIVE", "LIFT", "NET_SHOT",
        "HIGH_SERVE", "FLICK_SERVE", "LOW_SERVE", "UNIQUE_VIDEOS", "UNIQUE_MATCHES",
        "UNIQUE_PLAYERS", "RALLY_EVENT_EQUIVALENCE", "PHASE_5D_PIPELINE_LEAKAGE_AUC",
        "PHASE_5E_PARTIAL_PIPELINE_LEAKAGE_AUC", "PHASE_5E_FINAL_PIPELINE_LEAKAGE_AUC",
        "PIPELINE_LEAKAGE_THRESHOLD", "PIPELINE_LEAKAGE_STATUS", "VIDEO_LEAKAGE",
        "MATCH_LEAKAGE", "UNSEEN_VIDEO_LEAKAGE", "PLAYER_OVERLAP", "FEATURE_SHAPE",
        "FEATURE_ARTIFACT_FRESH", "PROVENANCE_COMPLETE", "DUPLICATES", "BROADCAST_TWINS",
        "HIGH_SERVE_CONTACT_CONFIRMED", "HIGH_SERVE_CONTACT_DEFERRED", "TRAINING",
        "SPLIT_MANIFESTS", "FINAL_STATUS"])


# ==================================================================== Z-AE policy
def tZ_AB(doc, m):
    print("Z-AB. no training, no split manifests, frozen taxonomy")
    check("Z. TRAINING NOT_PERFORMED", doc["status"]["TRAINING"] == "NOT_PERFORMED"
          and doc["training_performed"] is False)
    t0 = os.path.getmtime(E.PLAN)
    md = os.path.join(ROOT, "outputs", "stroke_models")
    new_ckpt = [f for f in os.listdir(md) if os.path.getmtime(os.path.join(md, f)) > t0] \
        if os.path.isdir(md) else []
    check("Z. no stroke model checkpoint written during the phase", new_ckpt == [])
    check("Z. no model file in the 5E namespace", not any(
        f.endswith((".pt", ".pth", ".pkl", ".joblib")) for f in os.listdir(E.OUT)))
    for part in ("train", "val", "test"):
        check("AA. no production_stroke_%s.jsonl" % part, not os.path.exists(os.path.join(
            ROOT, "data", "manifests", "production_stroke_%s.jsonl" % part)))
    man = load(Q.U_MANIFEST)
    check("AA. the unified manifest is declared NOT a split",
          man["is_split_manifest"] is False and doc["splits_written"] is False)
    check("AA. no split-manifest-like data file in the 5E namespace",
          split_like(os.listdir(E.OUT)) == [])
    check("AA. mutation: the check flags split manifests and ignores logs", split_like(
        ["train.jsonl", "bfmd_split.json", "val-events.csv", "test_phase5e.log",
         "unified_manifest.json", "equivalence_sample.json"])
          == ["train.jsonl", "bfmd_split.json", "val-events.csv"])
    check("AB. the audit's classes are exactly the frozen nine", A.NINE == FROZEN == D.NINE)
    check("AB. every counted window is one of the nine", {r["class"] for r in m}
          <= set(FROZEN))
    check("AB. the status block lists the nine", all(c.upper() in doc["status"]
                                                    for c in FROZEN))
    ctrl = [r for r in rebuild() if r.get("role") == "generic_serve_control"]
    check("AB. no generic serve was given a subtype", all(r.get("stroke_class") is None
                                                          for r in ctrl))
    check("AB. no generic serve is in the unified corpus",
          not ({r["event_id"] for r in ctrl} & {r["event_id"] for r in m}))


def tAC_AD(doc, m):
    print("AC-AD. High Serve human confirmation")
    queue = load(C.HIGH_QUEUE)["candidates"]
    c = queue[0]
    hs = doc["high_serve"]
    check("AC. confirmed == the service's strict HUMAN confirmations",
          hs["contact_confirmed"] == len(SVC.confirmed_contacts())
          == doc["status"]["HIGH_SERVE_CONTACT_CONFIRMED"])
    check("AC. deferred + reviewed == 249 candidates",
          hs["deferred_awaiting_human_review"] + hs["human_reviewed"] == hs["candidates"] == 249
          and doc["status"]["HIGH_SERVE_CONTACT_DEFERRED"] == hs["deferred_awaiting_human_review"])
    seed = {r["event_id"] for r in S.load(S.OUT_JSON)["records"] if r["qc_status"] == "PASS"
            and r["target"] == "high_serve"}
    human = {r["event_id"] for r in jsonl(Q.HIGH_ACC) if r.get("contact_frame_source") == "HUMAN"}
    check("AC. every counted High Serve is a 5B cross-annotated sample or a HUMAN contact",
          {r["event_id"] for r in m if r["class"] == "high_serve"} <= seed | human)
    store = os.path.join(TMP, "s.jsonl")
    try:
        SVC.record_contact(c["event_id"], c["interval"][0], "NOT_REGISTERED", "HIGH",
                           queue=[c], store=store, reviewers=REV)
        check("AC. an unregistered annotator is refused", False)
    except SVC.AnnotationError:
        check("AC. an unregistered annotator is refused", True)
    with io.open(store, "w", encoding="utf-8") as fh:
        for src in ("AUTOMATIC_SUGGESTION", None, "flight_onset_estimator"):
            fh.write(json.dumps({"event_id": c["event_id"], "contact_frame": c["interval"][0],
                                 "contact_frame_source": src,
                                 "contact_annotation_status": "CONTACT_CONFIRMED",
                                 "annotator_id": "x"}) + "\n")
    check("AD. an automatic suggestion never becomes a confirmed contact",
          not SVC.confirmed_contacts(store))
    sug = load(Q5C.SUGGESTIONS)["suggestions"]
    check("AD. every suggestion is labelled AUTOMATIC_SUGGESTION",
          all(v["label"] == "AUTOMATIC_SUGGESTION" for v in sug.values()))
    check("AD. 5E never writes the annotation store",
          "record_contact" not in inspect.getsource(Q) + inspect.getsource(A)
          and "_append(" not in inspect.getsource(Q) + inspect.getsource(A))


def tAE(doc, m):
    print("AE. unseen-video serve coverage")
    sp = doc["existing_split_audit"]
    cov = sp["unseen_video_coverage"]
    check("AE. Low Serve reported absent from the unseen-video test (0 videos, 0 matches)",
          cov["low_serve"] == {"events": 0, "videos": 0, "matches": 0})
    check("AE. High Serve reported absent from the unseen-video test (0 videos, 0 matches)",
          cov["high_serve"] == {"events": 0, "videos": 0, "matches": 0})
    rep = io.open(A.REPORTS["classes"], encoding="utf-8").read()
    check("AE. the class-distribution report names every absent class", all(
        A.__dict__.get("NINE") and ("Absent from the unseen-video test" in rep)
        and __import__("phase5e_report").DISPLAY[c] in rep.split(
            "Absent from the unseen-video test")[1].split("\n")[0]
        for c in sp["classes_absent_from_unseen_video_test"]))
    check("AE. unseen coverage reports events, videos and matches per class", all(
        set(v) >= {"events", "videos", "matches"} for v in cov.values()))
    check("AE. High Serve and Low Serve absence is a documented limitation", all(
        "absent from the unseen-video test" in doc["decision"]["limitations"].get(c, [])
        for c in ("high_serve", "low_serve")))
    check("AE. no serve window was given a partition (nothing moved into the test)", all(
        r["existing_bfmd_split_partition"] is None for r in m if r["dataset"] != "BFMD"))
    ev = {e["event_id"]: e["old_partition"] for e in Q.events()}
    check("AE. every BFMD window keeps its existing partition", all(
        r["existing_bfmd_split_partition"] == ev[r["event_id"]] for r in m
        if r["origin"] == "phase5e_bfmd_rebuild"))
    check("AE. counts per class in the unseen test agree with the metadata", all(
        cov[c]["events"] == sum(1 for r in m if r["class"] == c and
                                r["existing_bfmd_split_partition"] == "unseen_video_test")
        for c in FROZEN))


def t_counts(doc, m):
    print("counts come from the artifacts")
    keys, classes, X = unified()
    cnt = collections.Counter(classes)
    for c in FROZEN:
        check("%s: status == npz == metadata" % c, doc["status"][c.upper()] == cnt.get(c, 0)
              == sum(1 for r in m if r["class"] == c))
    check("total == npz rows", doc["status"]["TOTAL_FEATURE_READY_EVENTS"] == len(keys))
    check("the old 5D total is quoted, not recomputed into the new corpus",
          doc["old_5d_status"]["TOTAL_FEATURE_READY_EVENTS"] == 7895)


def main():
    doc = load(A.REPORTS["json"])
    m = meta()
    tA(doc)
    tB(doc, m)
    tC(doc, m)
    tD_H(doc)
    tI_J(doc, m)
    tK_S(doc, m)
    tM_mutation()
    tT_X(doc, m)
    tY(doc)
    tZ_AB(doc, m)
    tAC_AD(doc, m)
    tAE(doc, m)
    tEQ(doc)
    tCOV(doc)
    t_counts(doc, m)
    import shutil
    shutil.rmtree(TMP, ignore_errors=True)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
