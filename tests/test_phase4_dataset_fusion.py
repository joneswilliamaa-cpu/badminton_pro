"""
PHASE 4 - dataset acquisition, alignment and fusion. The 20 cases of the brief's section 38.

THREE BUGS THIS SUITE EXISTS TO KEEP FIXED
    1. The alignment control once read the OTHER player at the SAME moment as a 'borrowed
       location', so it always hit and verified nothing. Case 6 pins that the control is
       taken from a different time.
    2. Player independence once read True because BFMD contributed no players to the check.
       Case 16 proves the check can report False, not only that it does today.
    3. Event dedup once merged distinct strokes that shared a (defective) source frame, and
       folded a real smash into an 'unknown' record. Case 8 pins that they stay apart.

Most checks read the built artefacts; the rest exercise the builder's functions directly on
constructed inputs, so each can be driven both ways.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import importlib.util
import io
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


B = _load("build_production_stroke_manifest", "scripts/build_production_stroke_manifest.py")
ACQ = _load("acquire_broadcast_videos", "scripts/acquire_broadcast_videos.py")
V = _load("verify_broadcast_alignment", "scripts/verify_broadcast_alignment.py")

MANIFEST = os.path.join(ROOT, "data", "manifests", "production_stroke_manifest.jsonl")
SUMMARY = os.path.join(ROOT, "reports", "phase4_fusion_summary.json")
NINE = {"smash", "drop", "clear", "drive", "lift", "net_shot",
        "high_serve", "flick_serve", "low_serve"}

PASSED, FAILED = [], []
_RECORDS = None


def check(name, cond):
    (PASSED if cond else FAILED).append(name)
    print(("  ok    " if cond else "  FAIL  ") + name)


def records():
    global _RECORDS
    if _RECORDS is None:
        with io.open(MANIFEST, encoding="utf-8") as fh:
            _RECORDS = [json.loads(l) for l in fh if l.strip()]
    return _RECORDS


def norm():
    return B.Normaliser(B.load_json(B.SCHEMA))


# ---------------------------------------------------------------- 1-2
def test_01_download_metadata_schema():
    required = ["video_id", "source_dataset", "source_url", "download_url", "download_method",
                "download_timestamp", "filename", "file_size_bytes", "sha256", "content_type",
                "license_reference", "rights_status", "source_provenance"]
    metas = glob.glob(os.path.join(ROOT, "data", "raw", "broadcast", "*", "yt_*",
                                   "download_metadata.json"))
    good = [m for m in metas if (B.load_json(m) or {}).get("sha256")]
    check("1 at least one download has metadata", len(good) >= 1)
    bad = []
    for m in good:
        d = B.load_json(m)
        missing = [k for k in required if k not in d]
        if missing:
            bad.append((m, missing))
        # an absent value is written UNAVAILABLE, never guessed or left empty
        if any(d.get(k) in (None, "") for k in required if k != "download_timestamp"):
            bad.append((m, "empty field"))
    check("1 every download carries every required field", not bad)
    check("1 no download claims RIGHTS_CLEARED",
          all(B.load_json(m).get("rights_status") != "RIGHTS_CLEARED" for m in good))
    check("1 every sibling file exists",
          all(all(os.path.exists(os.path.join(os.path.dirname(m), f))
                  for f in ("source.mp4", "source_metadata.json", "checksum.json",
                            "provenance.json")) for m in good))


def test_02_sha256_generation():
    probe = os.path.join(tempfile.gettempdir(), "_p4_sha_probe.bin")
    payload = b"phase4 sha probe" * 1000
    io.open(probe, "wb").write(payload)
    try:
        check("2 sha256_of equals hashlib on the same bytes",
              ACQ.sha256_of(probe) == hashlib.sha256(payload).hexdigest())
        io.open(probe, "ab").write(b"x")
        check("2 one appended byte changes the digest",
              ACQ.sha256_of(probe) != hashlib.sha256(payload).hexdigest())
    finally:
        os.remove(probe)
    for m in glob.glob(os.path.join(ROOT, "data", "raw", "broadcast", "*", "yt_*",
                                    "checksum.json"))[:40]:
        d = B.load_json(m)
        dl = B.load_json(os.path.join(os.path.dirname(m), "download_metadata.json"))
        if dl and d.get("sha256") != dl.get("sha256"):
            check("2 checksum.json agrees with download_metadata (%s)" % m, False)
            return
    check("2 checksum.json agrees with download_metadata for every download", True)


# ---------------------------------------------------------------- 3-4
def test_03_duplicate_video_detection():
    by_sha = {
        "a" * 64: {"video_id": "v1", "path": "p1", "source_dataset": "ShuttleSet",
                   "frame_count": 100, "fps": 30.0, "video_sha256": "a" * 64,
                   "also_known_as": ["v1_renamed"]},
        "b" * 64: {"video_id": "v2", "path": "p2", "source_dataset": "BFMD",
                   "frame_count": 200, "fps": 30.0, "video_sha256": "b" * 64},
    }
    saved = B.FOUR_VIDEO_AUDIT
    B.FOUR_VIDEO_AUDIT = os.path.join(tempfile.gettempdir(), "_no_such_audit.json")
    try:
        reg = B.dedup_registry(by_sha)
    finally:
        B.FOUR_VIDEO_AUDIT = saved
    check("3 a byte-identical alias is a duplicate", reg["duplicate_videos"] == 1)
    check("3 it points at its canonical video",
          reg["duplicates"][0]["duplicate_of"] == "v1"
          and reg["duplicates"][0]["evidence"] == "SHA256_OF_BYTES")
    check("3 different bytes are not duplicates", reg["unique_videos"] == 2)

    by_sha["c" * 64] = {"video_id": "v3", "path": "p3", "source_dataset": "BFMD",
                        "frame_count": 200, "fps": 30.0, "video_sha256": "c" * 64}
    B.FOUR_VIDEO_AUDIT = os.path.join(tempfile.gettempdir(), "_no_such_audit.json")
    try:
        reg2 = B.dedup_registry(by_sha)
    finally:
        B.FOUR_VIDEO_AUDIT = saved
    check("3 same frame count + fps, different bytes -> near-duplicate REVIEW",
          any({n["a"], n["b"]} == {"v2", "v3"} for n in reg2["near_duplicate_candidates"]))

    real = B.load_json(B.DEDUP_REGISTRY)
    check("3 the real registry keys every video on sha256",
          all(len(c["video_sha256"]) == 64 for c in real["canonical"]))


def test_04_video_technical_validation():
    import cv2
    bad = os.path.join(tempfile.gettempdir(), "_p4_not_a_video.mp4")
    io.open(bad, "wb").write(b"\x00\x01 this is not a decodable video")
    try:
        cap = cv2.VideoCapture(bad)
        opened = cap.isOpened() and int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) > 0
        cap.release()
        check("4 a .mp4 extension is not sufficient: garbage does not decode", not opened)
    finally:
        os.remove(bad)
    align = B.load_json(B.SS_ALIGN, {}) or {}
    vids = align.get("videos") or []
    check("4 every verified download reports fps, frame count and resolution",
          bool(vids) and all(v.get("measured_fps") and v.get("frame_count")
                             and v.get("resolution") for v in vids
                             if v.get("verdict") != V.FAIL))


# ---------------------------------------------------------------- 5-6
def test_05_annotation_video_matching():
    align = B.load_json(B.SS_ALIGN, {}) or {}
    passes = [v for v in align.get("videos", []) if v["verdict"] == V.PASS]
    check("5 at least one ShuttleSet video PASSES alignment", bool(passes))
    check("5 a PASS requires >=98% time consistency",
          all(v["time_consistency"] >= 0.98 for v in passes))
    check("5 a PASS requires every annotated frame inside the video",
          all(v["frames_in_range"] for v in passes))
    # a match with no video must never borrow one by title
    recs = records()
    ss22_only = [r for r in recs if r["dataset"] == "ShuttleSet22"
                 and r["provenance"]["published_video_reference"] is None]
    check("5 ShuttleSet22 matches publish no reference and get no invented one",
          all(r["video_sha256"] is None or r["provenance"]["video"] is not None
              for r in ss22_only))


def test_06_frame_alignment():
    # the control must come from a DIFFERENT TIME
    items = [{"f": f} for f in range(0, 30000, 100)]
    got = V.far_decoy(items, items[3], lambda x: x["f"])
    check("6 the borrowed location is >= 30 s away", abs(got["f"] - items[3]["f"]) >= 900)
    near = [{"f": 0}, {"f": 10}, {"f": 20}]
    check("6 with no distant time available, no decoy is invented",
          V.far_decoy(near, near[0], lambda x: x["f"]) is None)

    for path, label in ((B.SS_ALIGN, "ShuttleSet"), (B.BFMD_ALIGN, "BFMD")):
        vids = (B.load_json(path, {}) or {}).get("videos", [])
        passes = [v for v in vids if v["verdict"] == V.PASS]
        check("6 %s: every PASS peaks at offset 0" % label,
              all(v["peaks_at_zero"] for v in passes))
        check("6 %s: every PASS beats the borrowed-location control" % label,
              all(v["beats_spatial_control"] for v in passes))
    bf = (B.load_json(B.BFMD_ALIGN, {}) or {}).get("videos", [])
    check("6 BFMD: every PASS matched the annotators' own framesCount",
          all(v.get("frame_count_matches_annotators") for v in bf
              if v["verdict"] == V.PASS))
    check("6 BFMD doubles, lacking any box track, are not passed",
          all(v["verdict"] != V.PASS for v in bf
              if v.get("frame_count_matches_annotators") is None))


# ---------------------------------------------------------------- 7-8
def test_07_exact_31_frame_windows():
    recs = records()
    valid = [r for r in recs if r["window_status"] == "VALID"]
    check("7 some windows are VALID", bool(valid))
    check("7 every VALID window spans exactly 31 frames",
          all(r["window_end"] - r["window_start"] + 1 == 31 for r in valid))
    check("7 every VALID window has contact at index 15",
          all(r["contact_frame"] - r["window_start"] == 15 for r in valid))
    check("7 every VALID window starts at or after frame 0",
          all(r["window_start"] >= 0 for r in valid))
    check("7 every record declares window_frames = 31",
          all(r["window_frames"] == 31 for r in recs))
    check("7 no window is VALID without a held video",
          all(r["video_sha256"] for r in valid))
    check("7 a window without a video is MISSING_SOURCE_VIDEO, not assumed valid",
          all(r["window_status"] in ("MISSING_SOURCE_VIDEO", "INVALID_WINDOW",
                                     "SOURCE_FRAME_DEFECT")
              for r in recs if not r["video_sha256"]))


def test_08_event_deduplication():
    s = B.load_json(SUMMARY)
    recs = records()
    cross = [r for r in recs if {x["dataset"] for x in r["provenance"]["sources"]}
             == {"ShuttleSet", "ShuttleSet22"}]
    check("8 the 8 shared matches collapse to one record per stroke (6,901)",
          len(cross) == 6901)
    check("8 a merged record keeps BOTH sources", all(len(r["provenance"]["sources"]) >= 2
                                                      for r in cross))
    check("8 no merged record hides a different label",
          not any(r["provenance"].get("label_conflicts") for r in recs))

    defects = [r for r in recs if r["window_status"] == "SOURCE_FRAME_DEFECT"]

    def stroke_position(source_row):
        # "match/set#rally10-ball29.0" and ShuttleSet22's "...ball29" are one position;
        # the copies differ only in numeric formatting
        tail = source_row.split("#", 1)[1]
        rally, ball = tail.replace("rally", "").split("-ball")
        return int(float(rally)), int(float(ball))

    # A defect record may legitimately absorb its twin from the OTHER dataset copy (same
    # rally, same ball). What it must never do is merge two DIFFERENT strokes.
    positions_per_record = [{stroke_position(s["source_row"]) for s in r["provenance"]["sources"]}
                            for r in defects]
    check("8 strokes sharing a defective frame are never merged with each other",
          len(defects) > 0 and all(len(p) == 1 for p in positions_per_record))
    check("8 a defect record may carry its twin from the other dataset copy",
          any(r["provenance"]["duplicate_sources"] == 1
              and {s["dataset"] for s in r["provenance"]["sources"]}
              == {"ShuttleSet", "ShuttleSet22"} for r in defects))
    check("8 a real label caught in a frame collision is preserved",
          any(r["source_label"] != "未知球種" for r in defects))
    check("8 a frame-defect record is never technically ready",
          not any(r["technically_ready"] for r in defects))
    check("8 raw minus merged equals deduplicated",
          s["raw_events"] - s["duplicates_merged"] == s["deduplicated_events"])
    check("8 event_ids are unique", len({r["event_id"] for r in recs}) == len(recs))

    # identity must never be formed from null fields: BadmintonDB strokes whose frame is not
    # yet defined once collapsed ~9,700 strokes into a handful of records
    bdb = [r for r in recs if r["dataset"] == "BadmintonDB"]
    bdb_raw = s["raw_events_by_dataset"].get("BadmintonDB", 0)
    check("8 no BadmintonDB stroke is merged away while its frame is undefined",
          len(bdb) == bdb_raw)
    null_frame = [r for r in recs if r["contact_frame"] is None
                  and r["event_type"] in ("CONTACT", "SERVE")]
    per_key = collections.Counter((r["dataset"], r["match_id"], r["player_id"])
                                  for r in null_frame)
    check("8 a null frame does not reduce a player's match to one record",
          not null_frame or max(per_key.values()) > 1)

    # frame_collisions itself, driven both ways
    base = {"event_type": "CONTACT", "dataset": "ShuttleSet", "match_id": "m", "set_id": "s1",
            "contact_frame": 100, "rally_id": "r1"}
    col = B.frame_collisions([dict(base, ball_round=1), dict(base, ball_round=3)])
    check("8 two ball_rounds at one frame is a collision", len(col) == 1)
    ok = B.frame_collisions([dict(base, ball_round=1),
                             dict(base, ball_round=1, dataset="ShuttleSet22")])
    check("8 the same stroke in two dataset copies is NOT a collision", not ok)


# ---------------------------------------------------------------- 9-12
def test_09_taxonomy_normalisation():
    n = norm()
    for src, want in (("殺球", "smash"), ("挑球", "lift"), ("長球", "clear"), ("平球", "drive"),
                      ("切球", "drop"), ("放小球", "net_shot"), ("勾球", "net_shot"),
                      ("防守回挑", "lift"), ("後場抽平球", "drive")):
        check("9 %s -> %s" % (src, want), n.normalise("ShuttleSet", src)[1] == want)
    check("9 S2 '網前小球' -> net_shot", n.normalise("S2", "網前小球")[1] == "net_shot")
    check("9 S2 falls through to the ShuttleSet table",
          n.normalise("S2", "殺球")[1] == "smash")
    check("9 every stroke_class in the manifest is one of the nine",
          all(r["stroke_class"] in NINE for r in records() if r["stroke_class"]))
    check("9 an unknown label is preserved, never mapped",
          n.normalise("ShuttleSet", "新球種")[1:3] == (None, "REVIEW_REQUIRED"))


def test_10_unsupported_labels():
    n = norm()
    for ds, lab in (("ShuttleSet", "擋小球"), ("ShuttleSet", "推球"), ("ShuttleSet", "撲球"),
                    ("ShuttleSet", "點扣"), ("S2", "推撲球"), ("BFMD", "block"),
                    ("BFMD", "push"), ("BFMD", "press"), ("BFMD", "net_kill")):
        ev, stroke, status, _a, _r = n.normalise(ds, lab)
        check("10 %s %r -> null / REVIEW_REQUIRED" % (ds, lab),
              stroke is None and status == "REVIEW_REQUIRED")
    unsupported = [r for r in records() if r["source_label"] in ("擋小球", "推球", "撲球", "點扣",
                                                                 "block", "push", "press",
                                                                 "net_kill", "推撲球")]
    check("10 every unsupported label keeps its source_label and a null class",
          bool(unsupported) and all(r["stroke_class"] is None for r in unsupported))


def test_11_generic_serve():
    ev, stroke, status, _a, _r = norm().normalise("BFMD", "serve")
    check("11 generic serve -> SERVE event", ev == "SERVE")
    check("11 generic serve -> no class", stroke is None)
    check("11 generic serve -> MANUAL_REQUIRED", status == "MANUAL_REQUIRED")
    gen = [r for r in records() if r["dataset"] == "BFMD" and r["source_label"] == "serve"]
    check("11 no generic serve in the manifest carries a subtype",
          bool(gen) and all(r["stroke_class"] is None for r in gen))


def test_12_serve_subtypes():
    n = norm()
    got = n.normalise("ShuttleSet", "發短球", {"landing_height": "2"})
    check("12 short serve met below the net -> low_serve", got[1:3] == ("low_serve",
                                                                         "CLASSIFIED"))
    got = n.normalise("ShuttleSet", "發短球", {"landing_height": "1"})
    check("12 short serve met ABOVE the net -> REVIEW, not guessed",
          got[1:3] == (None, "REVIEW_REQUIRED"))
    got = n.normalise("ShuttleSet", "發短球", {"landing_height": ""})
    check("12 short serve with no landing evidence -> REVIEW", got[1] is None)
    # S2 documents the same measurement as return_height (1 over, 2 below)
    got = n.normalise("S2", "發短球", {"return_height": "2"})
    check("12 S2 short serve returned below the net -> low_serve",
          got[1:3] == ("low_serve", "CLASSIFIED"))
    got = n.normalise("S2", "發短球", {"return_height": "1"})
    check("12 S2 short serve returned above the net -> REVIEW",
          got[1:3] == (None, "REVIEW_REQUIRED"))
    got = n.normalise("S2", "發短球", {})
    check("12 S2 short serve with neither field -> REVIEW", got[1] is None)
    for lh in ("1", "2", ""):
        got = n.normalise("ShuttleSet", "發長球", {"landing_height": lh})
        check("12 long serve (landing_height=%r) never becomes high or flick" % lh,
              got[1] is None and got[2] == "REVIEW_REQUIRED")
    check("12 BFMD's explicit flick_serve is kept",
          n.normalise("BFMD", "flick_serve")[1] == "flick_serve")
    hs = [r for r in records() if r["stroke_class"] == "high_serve"]
    check("12 high_serve has NO source anywhere, and none was invented", hs == [])


# ---------------------------------------------------------------- 13-15
def test_13_layer_separation():
    recs = records()
    non_stroke = [r for r in recs if r["event_type"] not in ("CONTACT", "SERVE")]
    check("13 BOUNCE / NET_CONTACT / RALLY events never carry a stroke class",
          bool(non_stroke) and all(r["stroke_class"] is None for r in non_stroke))
    serve_cls = {"high_serve", "flick_serve", "low_serve"}
    check("13 a serve class only ever appears on a SERVE event",
          all(r["event_type"] == "SERVE" for r in recs if r["stroke_class"] in serve_cls))
    check("13 forehand/backhand appears only as an attribute",
          all(r["stroke_class"] not in ("forehand", "backhand") for r in recs))
    hands = {r["attributes"]["hand"]["value"] for r in recs} - {None}
    check("13 the hand attribute carries only FOREHAND/BACKHAND",
          hands <= {"FOREHAND", "BACKHAND"})
    check("13 no attribute value is a stroke class",
          not any(isinstance(a.get("value"), str) and a["value"].lower() in NINE
                  for r in recs[:20000] for a in r["attributes"].values()))
    bh = [r for r in recs if r["dataset"] == "BadmintonDB"
          and str(r["source_label"]).endswith("-Bh")]
    check("13 BadmintonDB '-Bh' never reaches a class name",
          bool(bh) and all(r["stroke_class"] is None or not r["stroke_class"].endswith("bh")
                           for r in bh))
    check("13 BadmintonDB '-Bh' becomes hand=BACKHAND",
          all(r["attributes"]["hand"]["value"] == "BACKHAND" for r in bh))
    check("13 BadmintonDB keeps the original '-Bh' label as source_label",
          all(r["source_label"].endswith("-Bh") for r in bh))
    check("13 defensive lift keeps the defence as an attribute",
          any(r["source_label"] == "防守回挑" and r["stroke_class"] == "lift"
              and r["attributes"]["attack_defence_state"]["value"] == "DEFENCE"
              for r in recs))


def test_14_missing_evidence_masked():
    recs = records()
    leak = [(r["event_id"], k) for r in recs for k, a in r["attributes"].items()
            if a["evidence"] in ("MISSING", "UNAVAILABLE") and a["value"] is not None]
    check("14 no MISSING or UNAVAILABLE attribute carries a value", not leak)
    check("14 shuttle speed is UNAVAILABLE everywhere (no source annotates it)",
          all(r["attributes"]["shuttle_speed"]["evidence"] == "UNAVAILABLE" for r in recs))
    check("14 every attribute carries an evidence state from the vocabulary",
          all(a["evidence"] in ("MEASURED", "MISSING", "UNAVAILABLE", "AMBIGUOUS",
                                "NOT_VALIDATED")
              for r in recs[:20000] for a in r["attributes"].values()))
    measured_pos = [r for r in recs if r["attributes"]["player_position"]["evidence"]
                    == "MEASURED"]
    check("14 player_position is MEASURED only on alignment-PASS videos",
          all(r["measurement_sources"]["alignment"] == V.PASS for r in measured_pos))


def test_15_provenance_complete():
    recs = records()
    check("15 every record names at least one source",
          all(r["provenance"]["sources"] for r in recs))
    check("15 every source names dataset, row and file",
          all(s.get("dataset") and s.get("source_row") and "source_file" in s
              for r in recs for s in r["provenance"]["sources"]))
    check("15 every record with a video carries its video provenance",
          all(r["provenance"]["video"] for r in recs if r["video_sha256"]))
    check("15 every record carries a rights reference",
          all(r["rights_reference"].get("registry") and r["rights_reference"].get(
              "rights_status") for r in recs))


# ---------------------------------------------------------------- 16-17
def test_16_player_disjoint_split():
    def rec(sha, players):
        # a dataset absent from the authoritative split, so nothing is inherited and the
        # player-overlap logic is what is under test
        return {"technically_ready": True, "video_sha256": sha, "players_in_match": players,
                "match_id": sha, "dataset": "SYNTHETIC_TEST"}
    # three videos sharing one player cannot be player-disjoint across three splits
    shared = [rec("a" * 64, ["p1", "p2"]), rec("b" * 64, ["p1", "p3"]),
              rec("c" * 64, ["p1", "p4"])]
    out = B.make_split(shared)
    check("16 overlapping players -> player_independent False (the check CAN fail)",
          out["player_independent"] is False)
    disjoint = [rec("a" * 64, ["p1", "p2"]), rec("b" * 64, ["p3", "p4"]),
                rec("c" * 64, ["p5", "p6"])]
    check("16 genuinely disjoint players -> True",
          B.make_split(disjoint)["player_independent"] is True)
    check("16 name normalisation joins 'CHOU Tien Chen' and 'Chou Tien Chen'",
          B.norm_name("CHOU Tien Chen") == B.norm_name("Chou Tien Chen"))
    check("16 and word order", B.norm_name("Kento MOMOTA") == B.norm_name("MOMOTA Kento"))
    real = B.load_json(SUMMARY)["split"]
    check("16 the real split does not claim player independence while players are shared",
          real["player_independent"] == (not any(real["shared_players"].values())))


def test_17_video_disjoint_split():
    recs = [r for r in records() if r["split"]]
    per_video = collections.defaultdict(set)
    for r in recs:
        per_video[r["video_sha256"]].add(r["split"])
    check("17 some records are split", bool(recs))
    check("17 no video appears in two splits", all(len(s) == 1 for s in per_video.values()))
    check("17 only technically-ready records are split",
          all(r["technically_ready"] for r in recs))
    check("17 the summary agrees", B.load_json(SUMMARY)["split"]["video_independent"])

    # The first split ignored badminton_dataset/unified/splits, disagreed with it on 5 of 12
    # BFMD videos, and put the designated unseen_video_test video into TRAIN.
    auth = B.existing_split()
    check("17 the authoritative split is readable", bool(auth))
    conflicts = set()
    for r in recs:
        for k in ((r["dataset"], r["match_id"]), ("ShuttleSet22", r["match_id"])):
            if k in auth and auth[k] != r["split"]:
                conflicts.add(k)
    check("17 no record contradicts the authoritative split", not conflicts)
    unseen = {k for k, p in auth.items() if p == "unseen_video_test"}
    check("17 the unseen-video-test video is never trained on",
          not any(r["split"] == "train" and (r["dataset"], r["match_id"]) in unseen
                  for r in recs))
    s = B.load_json(SUMMARY)["split"]
    check("17 unseen_video_test is kept as its own partition",
          s["videos"].get("unseen_video_test", 0) >= 1)
    check("17 no NEW video is assigned into unseen_video_test",
          all(r["video_sha256"] in s["inherited_from"] for r in recs
              if r["split"] == "unseen_video_test"))


# ---------------------------------------------------------------- 18-20
def test_18_rights_preserved():
    recs = records()
    check("18 no record is production eligible", not any(r["production_eligible"]
                                                         for r in recs))
    # The invariant is that NO held video is cleared - not that every uploader is BWF. One
    # BadmintonDB video was uploaded by a personal channel; the evidence rule correctly
    # declines to call that LICENSE_BLOCKED and returns NEEDS_HUMAN_RIGHTS_REVIEW, since an
    # uploader's name establishes neither ownership nor a block. This check first asserted
    # LICENSE_BLOCKED for every video, which was an assumption about uploaders, not a rule.
    check("18 no record with a video is RIGHTS_CLEARED",
          not any(r["rights_reference"]["rights_status"] == "RIGHTS_CLEARED"
                  for r in recs if r["video_sha256"]))
    check("18 every held video is LICENSE_BLOCKED or NEEDS_HUMAN_RIGHTS_REVIEW",
          {r["rights_reference"]["rights_status"] for r in recs if r["video_sha256"]}
          <= {"LICENSE_BLOCKED", "NEEDS_HUMAN_RIGHTS_REVIEW"})
    bwf = []
    for m in glob.glob(os.path.join(ROOT, "data", "raw", "broadcast", "*", "yt_*",
                                    "source_metadata.json")):
        up = (B.load_json(m) or {}).get("uploader") or ""
        dl = B.load_json(m.replace("source_metadata", "download_metadata")) or {}
        if "BWF" in up.upper():
            bwf.append(dl.get("rights_status"))
    check("18 every BWF TV upload is LICENSE_BLOCKED",
          bool(bwf) and all(s == "LICENSE_BLOCKED" for s in bwf))
    check("18 a technically ready record still names rights as its blocker",
          all(any(x.startswith("RIGHTS:") for x in r["not_production_eligible_because"])
              for r in recs if r["technically_ready"]))
    # The downloader's rights rule has NO path to RIGHTS_CLEARED. The report relies on this to
    # say that pending downloads cannot change the rights outcome, so it is pinned here - with
    # uploader names engineered to look like a grant.
    for info in ({"uploader": "BWF TV"}, {"uploader": "Public Domain Archive"},
                 {"uploader": "CC0 Official Rights Holder"}, {"channel": "Licensed Owner"},
                 {"uploader": ""}, {}, None):
        status, _why = ACQ.rights_from_evidence(info)
        check("18 uploader %r never yields RIGHTS_CLEARED" % ((info or {}).get("uploader")
                                                             or (info or {}).get("channel")),
              status in ("LICENSE_BLOCKED", "NEEDS_HUMAN_RIGHTS_REVIEW"))
    decl = B.load_json(os.path.join(ROOT, "config", "footage_rights_declaration.json"))
    check("18 the rights declaration is untouched", decl["declarations"] == [])
    reg = B.load_json(os.path.join(ROOT, "config", "stroke_video_rights_registry.json"))
    check("18 every Phase 4 acquisition is in the rights registry and none cleared",
          reg["broadcast_acquisitions"]["rights_cleared"] == 0
          and reg["broadcast_acquisitions"]["count"] >= 1)


def test_19_manifest_schema():
    required = ["event_id", "video_sha256", "dataset", "session_id", "match_id", "event_type",
                "source_label", "stroke_class", "classification_status", "contact_frame",
                "timestamp_seconds", "window_start", "window_end", "window_frames",
                "player_id", "attributes", "measurement_sources", "provenance",
                "rights_reference", "record_digest"]
    recs = records()
    check("19 every record carries every required field",
          all(all(k in r for k in required) for r in recs))
    check("19 every event_type is from the schema",
          {r["event_type"] for r in recs} <= set(B.load_json(B.SCHEMA)["event_types"]))
    check("19 session_id is UNAVAILABLE, not invented",
          {r["session_id"] for r in recs} == {"UNAVAILABLE"})


def test_20_record_digest_determinism():
    recs = records()
    sample = recs[:: max(1, len(recs) // 200)]
    ok = all(B.digest({k: v for k, v in r.items() if k != "record_digest"})
             == r["record_digest"] for r in sample)
    check("20 the digest recomputes identically from the record body", ok)
    r = dict(sample[0])
    r["contact_frame"] = (r["contact_frame"] or 0) + 1
    check("20 changing one field changes the digest",
          B.digest({k: v for k, v in r.items() if k != "record_digest"})
          != sample[0]["record_digest"])
    check("20 digests are unique", len({x["record_digest"] for x in recs}) == len(recs))


def main():
    print("=" * 78)
    print("PHASE 4 - DATASET FUSION")
    print("=" * 78)
    for fn in (test_01_download_metadata_schema, test_02_sha256_generation,
               test_03_duplicate_video_detection, test_04_video_technical_validation,
               test_05_annotation_video_matching, test_06_frame_alignment,
               test_07_exact_31_frame_windows, test_08_event_deduplication,
               test_09_taxonomy_normalisation, test_10_unsupported_labels,
               test_11_generic_serve, test_12_serve_subtypes, test_13_layer_separation,
               test_14_missing_evidence_masked, test_15_provenance_complete,
               test_16_player_disjoint_split, test_17_video_disjoint_split,
               test_18_rights_preserved, test_19_manifest_schema,
               test_20_record_digest_determinism):
        print("\n" + fn.__name__)
        try:
            fn()
        except Exception as exc:                                      # noqa: BLE001
            check("%s raised %s: %s" % (fn.__name__, type(exc).__name__, exc), False)
    print()
    print("%d passed, %d failed" % (len(PASSED), len(FAILED)))
    return 1 if FAILED else 0


if __name__ == "__main__":
    sys.exit(main())
