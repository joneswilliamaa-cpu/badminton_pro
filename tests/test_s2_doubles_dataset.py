"""
S² Doubles Dataset adapter (src/stroke_doubles/s2_dataset.py): parsing, name removal, label
handling, timestamp alignment, missing labels, side derivation, identity mapping, leakage-safe
splits and the use gate.

    python tests/test_s2_doubles_dataset.py      (or pytest)

Every test except test_12 builds a SYNTHETIC dataset in the S² file format in a temporary folder
(invented people, invented numbers). test_12 reads the real clone only if it exists outside the
repository at the pinned commit, and is skipped otherwise. Nothing is downloaded.
"""
from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import s2_dataset as S2                          # noqa: E402

_PASSED, _FAILED = [], []
NAMES = {"A": "Avery Testperson", "B": "Blake Testperson", "C": "Casey Sample",
         "D": "Drew Sample"}
H_ID = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]   # video px == court-image px


def _write(path, header, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header)
        w.writeheader()
        for r in rows:
            w.writerow(r)


LABEL_COLS = ["rally", "ball_round", "time", "start_frame", "end_frame", "roundscore_AB",
              "roundscore_CD", "player", "server", "ball_type", "backhand", "hit_height", "hit_x",
              "hit_y", "return_height", "return_x", "return_y", "player_A_x", "player_A_y",
              "player_B_x", "player_B_y", "player_C_x", "player_C_y", "player_D_x", "player_D_y",
              "lose_reason", "fault_player", "score_reason", "score_team", "flaw", "db"]
# court image: x 27..339, y 100..784 (net at y 442); AB on the DOWN (near) half in rally 1
FEET = {"A": (120, 600), "B": (250, 650), "C": (120, 250), "D": (250, 200)}


def _shot(rally, rnd, frame, player, ball, server="2", **over):
    r = {"rally": rally, "ball_round": rnd, "time": "00:%02d:%02d" % divmod(frame // 30, 60),
         "start_frame": frame, "end_frame": frame + 20, "roundscore_AB": 1, "roundscore_CD": 0,
         "player": player, "server": server, "ball_type": ball, "backhand": 0, "hit_height": 1,
         "hit_x": 100, "hit_y": 300, "return_height": 2, "return_x": 1, "return_y": 1,
         "lose_reason": "", "fault_player": "", "score_reason": "", "score_team": "",
         "flaw": 0, "db": 0}
    for p, (x, y) in FEET.items():
        r["player_%s_x" % p], r["player_%s_y" % p] = x, y
    r.update(over)
    return r


def make_dataset(d, matches=(1, 2), shared=False, shots=None, seg=None):
    rows = []
    for i in matches:
        names = dict(NAMES)
        if i == 2 and not shared:
            names = {k: v.replace("Testperson", "Other").replace("Sample", "Another")
                     for k, v in names.items()}
        rows.append({"id": i, "name": "match name with %s" % names["A"], "tournament": "T",
                     "event": "Men's Doubles", "round": "Final", "year": 2026, "month": 1,
                     "day": 1, "set": 1, "duration": 30, "win_A": names["A"],
                     "win_B": names["B"], "lose_C": names["C"], "lose_D": names["D"],
                     "downcourt": 0, "homography_matrix": json.dumps(H_ID),
                     "upleft_x": 0, "upright_x": 0, "downright_x": 0, "downleft_x": 0,
                     "upleft_y": 0, "upright_y": 0, "downright_y": 0, "downleft_y": 0})
        folder = os.path.join(d, "Match %03d" % i)
        _write(os.path.join(folder, "RallySeg.csv"), ["Score", "UpCourt", "DownCourt", "Start",
                                                      "End", "Comment"],
               seg or [{"Score": "1_01_00", "UpCourt": "%s, %s" % (names["C"], names["D"]),
                        "DownCourt": "%s, %s" % (names["A"], names["B"]), "Start": 290,
                        "End": 420, "Comment": 0}])
        _write(os.path.join(folder, "label", "set1.csv"), LABEL_COLS,
               shots or [_shot(1, 1, 300, "A", "發短球", server="1"),
                         _shot(1, 2, 330, "C", "挑球"),
                         _shot(1, 3, 360, "B", "殺球"),
                         _shot(1, 4, 390, "D", "網前小球", server="3", lose_reason="x",
                               fault_player="D", score_reason="y", score_team="AB")])
        _write(os.path.join(folder, "tracknet", "1_01_00.csv"), ["index", "x", "y"],
               [{"index": k, "x": 600, "y": 300} for k in range(0, 131, 2)])
    _write(os.path.join(d, "Match.csv"), list(rows[0].keys()), rows)
    return d


def with_tmp(fn):
    def run():
        d = tempfile.mkdtemp(prefix="s2_test_")
        try:
            fn(d)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    run.__name__ = fn.__name__
    return run


# ==================================================================== parsing and names
@with_tmp
def test_01_parsing_and_names_never_leave_the_module(d):
    ds = S2.load(make_dataset(d))
    rep, ev = S2.validate(ds), S2.to_events(ds)
    assert rep["totals"] == {"matches": 2, "shots": 8, "rallies": 2}
    assert [m["match_ref"] for m in ds["matches"]] == ["s2_m001", "s2_m002"]
    text = json.dumps(ds, ensure_ascii=False) + json.dumps(rep, ensure_ascii=False) + \
        json.dumps(ev, ensure_ascii=False)
    for n in NAMES.values():
        for part in n.split():
            assert part not in text, part
    assert all(k.startswith("pl_") for m in ds["matches"] for k in m["players"].values())
    e = ev[0]
    assert (e["schema"], e["dataset_player"], e["team"], e["track_id"]) == \
        ("s2_doubles_event/1", "A", "AB", None)
    assert e["track_mapping_status"] == "UNMAPPED_NO_VIDEO"
    assert e["frame_index"] == 300 and e["timestamp_s"] == 10.0 and e["fps_declared"] == 30.0


# ==================================================================== labels
@with_tmp
def test_02_stroke_labels_are_kept_verbatim_and_never_mapped(d):
    ds = S2.load(make_dataset(d))
    ev = S2.to_events(ds)
    assert [e["stroke_source_label"] for e in ev[:4]] == ["發短球", "挑球", "殺球", "網前小球"]
    assert ev[1]["stroke_gloss"] == "lift" and ev[3]["stroke_gloss"] == "net_shot (S² term)"
    assert all(e["stroke_production_label"] is None and e["production_mapping"] == "NOT_MAPPED"
               for e in ev)
    comp = S2.bst_label_compatibility(["殺球", "網前小球", "推撲球", "後場抽平球"])
    assert comp["殺球"] == {"gloss": "smash", "in_bst_shuttleset_35": True,
                           "in_bst_shuttleset_merged_25": True}
    assert comp["網前小球"]["in_bst_shuttleset_35"] is False
    assert comp["推撲球"]["in_bst_shuttleset_merged_25"] is False
    assert comp["後場抽平球"] == {"gloss": "rear_court_drive", "in_bst_shuttleset_35": True,
                             "in_bst_shuttleset_merged_25": False}
    assert ev[0]["shot_kind"] == "SERVE" and ev[3]["rally_end"] is True


# ==================================================================== timestamps
@with_tmp
def test_03_timestamp_alignment_problems_are_counted(d):
    bad = [_shot(1, 1, 300, "A", "發短球", server="1"),
           _shot(1, 2, 330, "C", "挑球", time="00:00:13"),           # 11 s vs 13 s
           _shot(1, 3, 320, "B", "殺球"),                            # earlier than the previous
           _shot(1, 4, 500, "D", "平球", server="3", end_frame=480)]  # end < start, outside span
    ds = S2.load(make_dataset(d, matches=(1,), shots=bad))
    tp = S2.validate(ds)["matches"][0]["timestamp_problems"]
    assert tp == {"time_disagrees_with_frame_by_1s_or_more": 1, "not_monotonic_in_rally": 1,
                  "end_before_start": 1, "outside_rallyseg_span": 1}, tp
    ok = S2.validate(S2.load(make_dataset(tempfile.mkdtemp(dir=d), matches=(1,))))
    assert ok["matches"][0]["timestamp_problems"] == {}


# ==================================================================== missing labels
@with_tmp
def test_04_missing_and_invalid_labels_are_reported_not_repaired(d):
    bad = [_shot(1, 1, 300, "", "發短球", server="1"),                 # no hitter
           _shot(1, 2, 330, "C", "", return_height=0),               # no stroke, invalid code
           _shot(1, 3, 360, "B", "殺球", return_height="", db=1)]      # no dead-ball row
    ds = S2.load(make_dataset(d, matches=(1,), shots=bad))
    m = S2.validate(ds)["matches"][0]
    assert m["empty_fields"]["player"] == 1 and m["empty_fields"]["ball_type"] == 1
    assert m["empty_fields"]["return_height"] == 1
    assert m["invalid_codes"] == {"player": 1, "return_height=0": 1, "ball_type_unknown": 1,
                                  "db_nonzero": 1}, m["invalid_codes"]
    assert m["rallies_without_dead_ball_row"] == 1
    ev = S2.to_events(ds)
    assert ev[0]["dataset_player"] is None and ev[0]["team"] is None and ev[0]["side"] is None
    assert ev[1]["stroke_source_label"] is None and ev[1]["stroke_gloss"] is None


# ==================================================================== sides and geometry
@with_tmp
def test_05_side_comes_from_the_court_team_and_is_cross_checked(d):
    ds = S2.load(make_dataset(d, matches=(1,)))
    ev = S2.to_events(ds)
    assert [(e["dataset_player"], e["side"]) for e in ev] == \
        [("A", "NEAR"), ("C", "FAR"), ("B", "NEAR"), ("D", "FAR")]
    m = S2.validate(ds)["matches"][0]
    assert m["hitter_side_checked"] == 4 and m["hitter_side_team_vs_position_mismatch"] == 0
    assert ev[0]["feet_court_m"]["A"] == [round((120 - 27) / 312 * 6.10, 3),
                                          round((600 - 100) / 684 * 13.40, 3)]
    swapped = [{"Score": "1_01_00", "UpCourt": "%s, %s" % (NAMES["A"], NAMES["B"]),
                "DownCourt": "%s, %s" % (NAMES["C"], NAMES["D"]), "Start": 290, "End": 420,
                "Comment": 1}]
    ds2 = S2.load(make_dataset(tempfile.mkdtemp(dir=d), matches=(1,), seg=swapped))
    m2 = S2.validate(ds2)["matches"][0]
    assert m2["hitter_side_team_vs_position_mismatch"] == 4, "labels contradict positions"
    assert m2["rallies_flagged_video_problem"] == 1
    assert "RALLY_VIDEO_PROBLEM_FLAG" in S2.to_events(ds2)[0]["uncertainty_flags"]
    unknown = [{"Score": "1_01_00", "UpCourt": "nobody", "DownCourt": "nobody", "Start": 290,
                "End": 420, "Comment": 0}]
    ds3 = S2.load(make_dataset(tempfile.mkdtemp(dir=d), matches=(1,), seg=unknown))
    assert all(e["side"] is None for e in S2.to_events(ds3))
    assert S2.validate(ds3)["matches"][0]["rallies_with_unresolved_court_team"] == 1


# ==================================================================== leakage
@with_tmp
def test_06_splits_are_by_match_and_never_split_a_shared_player(d):
    ds = S2.load(make_dataset(d, shared=True))
    assert S2.player_groups(ds)["groups"] == [["s2_m001", "s2_m002"]]
    bad = S2.split_by_match(ds, {"s2_m001": "TRAIN", "s2_m002": "HELDOUT"})
    assert not bad["ok"] and bad["problems"] == ["PLAYER_SHARED_ACROSS_PARTITIONS:"
                                                  "s2_m001+s2_m002"]
    ok = S2.split_by_match(ds, {"s2_m001": "TRAIN", "s2_m002": "TRAIN"})
    assert ok["ok"] and ok["partitions"] == {"TRAIN": {"matches": 2, "shots": 8}}
    ds2 = S2.load(make_dataset(tempfile.mkdtemp(dir=d), shared=False))
    assert S2.player_groups(ds2)["groups"] == [["s2_m001"], ["s2_m002"]]
    assert S2.split_by_match(ds2, {"s2_m001": "TRAIN", "s2_m002": "HELDOUT"})["ok"]
    miss = S2.split_by_match(ds2, {"s2_m001": "TRAIN"})
    assert miss["problems"] == ["MATCH_NOT_ASSIGNED:s2_m002"]
    assert not hasattr(S2, "split_by_frame") and not hasattr(S2, "split_by_shot"), \
        "no API splits below the match"


# ==================================================================== identity mapping
def _rec(frame, players):
    return {"frame_index": frame, "players": [
        {"local_track_id": t, "foot_image_xy": list(fp), "bbox": [fp[0] - 20, fp[1] - 100,
                                                                  fp[0] + 20, fp[1]]}
        for t, fp in players]}


@with_tmp
def test_07_track_ids_attach_only_when_verified(d):
    ds = S2.load(make_dataset(d, matches=(1,)))
    ev = S2.to_events(ds)
    tracks = [(11, FEET["A"]), (12, FEET["B"]), (13, FEET["C"]), (14, FEET["D"])]
    recs = {f: _rec(f, tracks) for f in (300, 330, 360, 390)}
    out = S2.map_slots_to_tracks(ev, recs)
    assert [(e["track_id"], e["track_mapping_status"]) for e in out] == \
        [(11, "VERIFIED"), (13, "VERIFIED"), (12, "VERIFIED"), (14, "VERIFIED")]
    assert ev[0]["track_id"] is None, "the input events are not modified"
    near = {f: _rec(f, [(11, FEET["A"]), (15, (FEET["A"][0] + 4, FEET["A"][1]))]
                    + tracks[1:]) for f in (300, 330, 360, 390)}
    assert S2.map_slots_to_tracks(ev, near)[0]["track_mapping_status"] == "AMBIGUOUS"
    far = {f: _rec(f, [(11, (900, 900))] + tracks[1:]) for f in (300, 330, 360, 390)}
    assert S2.map_slots_to_tracks(ev, far)[0]["track_mapping_status"] == \
        "NO_TRACK_NEAR_LABELLED_FEET"
    assert S2.map_slots_to_tracks(ev, {})[0]["track_mapping_status"] == "NO_RUNTIME_RECORD"
    # the same track would serve two dataset players in one rally: both refused
    swap = {300: _rec(300, tracks), 330: _rec(330, [(11, FEET["C"])] + tracks[1:2] + tracks[3:]),
            360: _rec(360, tracks), 390: _rec(390, tracks)}
    out = S2.map_slots_to_tracks(ev, swap)
    assert out[0]["track_mapping_status"] == "CONFLICT_IN_RALLY" and out[0]["track_id"] is None
    assert out[1]["track_mapping_status"] == "CONFLICT_IN_RALLY"


# ==================================================================== the use gate
def test_08_only_inspection_and_local_preparation_are_allowed():
    S2.require_use("inspect")
    S2.require_use("local_prepare")
    for use in ("train", "evaluate", "distribute", "production", "anything"):
        try:
            S2.require_use(use)
            raise AssertionError("%s must be blocked" % use)
        except S2.UsageBlocked as exc:
            if use != "anything":
                assert "LICENCE_NOT_DECLARED_AT_PINNED_COMMIT" in str(exc)
                assert "SOURCE_VIDEO_IS_BWF_BROADCAST_RIGHTS_REVIEW_REQUIRED" in str(exc)
    try:
        S2.require_use("production")
    except S2.UsageBlocked as exc:
        assert "PRODUCTION_REQUIRES_SEPARATE_OWNER_APPROVAL" in str(exc)
    assert S2.SOURCE["code_or_data_licence"].startswith("NONE_DECLARED")
    assert S2.SOURCE["source_video_rights"].startswith("RIGHTS_REVIEW_REQUIRED")


# ==================================================================== source verification
@with_tmp
def test_09_the_source_must_be_the_pinned_commit_outside_the_repository(d):
    v = S2.verify_source(make_dataset(d))
    assert not v["ok"] and any(p.startswith("COMMIT_NOT_PINNED") for p in v["problems"])
    inside = S2.verify_source(os.path.join(ROOT, "outputs"))
    assert "SOURCE_INSIDE_THE_REPOSITORY" in inside["problems"]
    assert S2.verify_source(os.path.join(d, "absent"))["problems"][-1] == "MATCH_CSV_MISSING"
    r = subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "s2_doubles_inspect.py"),
                        "--source", d], capture_output=True, text=True, cwd=ROOT,
                       env={**os.environ, "PYTHONIOENCODING": "utf-8"})
    assert r.returncode == 2, (r.returncode, r.stdout[-300:], r.stderr[-300:])
    assert '"ok": false' in r.stdout


# ==================================================================== tracknet
@with_tmp
def test_10_tracknet_frames_are_rally_relative_and_checked(d):
    ds = S2.load(make_dataset(d, matches=(1,)))
    t = S2.validate(ds)["matches"][0]["tracknet"]
    assert t == {"files": 1, "rallies_without_file": 0, "files_without_rally": 0,
                 "median_detected_frame_fraction": round(66 / 131, 3),
                 "indices_outside_rally_span": 0}, t


# ==================================================================== isolation
def test_11_no_runtime_module_reads_s2():
    """Only this test and the inspection script may import the adapter."""
    import re
    use = re.compile(r"\bs2_dataset\b")
    allowed = {os.path.normpath(p) for p in ("scripts/s2_doubles_inspect.py",
                                             "scripts/doubles_dataset_inspect.py",
                                             # round 6: reads S2 counts for the readiness decision
                                             "scripts/four_player_training_readiness.py",
                                             "tests/test_s2_doubles_dataset.py",
                                             # names the module in its own isolation allow-list
                                             "tests/test_bst_stroke_classifier.py")}
    hits = []
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "tests"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x != "__pycache__"]
            for f in fn:
                rel = os.path.normpath(os.path.relpath(os.path.join(dp, f), ROOT))
                if f.endswith(".py") and rel not in allowed and \
                        rel != os.path.normpath("src/stroke_doubles/s2_dataset.py") and \
                        use.search(open(os.path.join(dp, f), encoding="utf-8",
                                        errors="ignore").read()):
                    hits.append(rel)
    assert hits == [], hits
    # the adapter reads a pinned clone OUTSIDE the working copy. (An unpinned copy of the same
    # files has existed at badminton_dataset/raw/s2_doubles since 2026-09-17, from earlier work;
    # verify_source refuses it because it is inside the repository and not a pinned clone.)
    root = os.path.normcase(os.path.abspath(ROOT))
    assert not os.path.normcase(os.path.abspath(S2.default_path())).startswith(root + os.sep)
    legacy = os.path.join(ROOT, "badminton_dataset", "raw", "s2_doubles", "S2DoublesDataset")
    if os.path.isdir(legacy):
        assert "SOURCE_INSIDE_THE_REPOSITORY" in S2.verify_source(legacy)["problems"]


# ==================================================================== the real clone
def test_12_the_real_clone_when_present():
    path = S2.default_path()
    if not os.path.isfile(os.path.join(path, "Match.csv")):
        print("    (no local S² clone at the default path: skipped)")
        return
    v = S2.verify_source(path)
    assert v["ok"], v
    ds = S2.load(path)
    rep = S2.validate(ds)
    assert rep["totals"] == {"matches": 3, "shots": 1907, "rallies": 207}, rep["totals"]
    assert rep["hitter_distribution"] == {"A": 485, "B": 473, "C": 477, "D": 472}
    assert all(m["timestamp_problems"] == {} for m in rep["matches"])
    assert sum(m["hitter_side_team_vs_position_mismatch"] for m in rep["matches"]) == 0
    assert rep["player_overlap"]["groups"] == [["s2_m001", "s2_m002"], ["s2_m003"]]
    assert len(rep["class_distribution"]) == 15
    print("    real clone: %s" % rep["totals"])


# ==================================================================== eligibility (2026-10-26)
def _el():
    from src.stroke_doubles import s2_eligibility as EL
    return EL


CLEARED = {"annotations": "CLEARED_FOR_TRAINING", "video": "CLEARED_FOR_TRAINING"}
UNRESOLVED = {"annotations": "UNRESOLVED", "video": "UNRESOLVED"}


def _mapping(status="PROPOSED_NOT_APPROVED", unresolved=("推撲球",)):
    ent = [{"source_label": s, "proposed_target": t, "confidence": "DIRECT"}
           for s, t in (("發短球", "serve"), ("挑球", "lift"), ("殺球", "smash"),
                        ("網前小球", "net_shot"))]
    ent += [{"source_label": s, "proposed_target": None, "confidence": "UNRESOLVED"}
            for s in unresolved]
    return {"schema": "s2_label_mapping/1", "status": status, "entries": ent}


def _ev(i, match="s2_m001", player="A", label="殺球", start=None, end=None, **over):
    start = 100 + 30 * i if start is None else start
    e = {"match_ref": match, "set": 1, "rally_index": 1, "frame_index": start,
         "end_frame": start + 18 if end is None else end, "dataset_player": player, "team": "AB",
         "stroke_source_label": label, "stroke_gloss": None, "shot_kind": "RETURN",
         "frame_semantics": "shot start", "uncertainty_flags": []}
    e.update(over)
    return e


@with_tmp
def test_13_hitter_ids_are_parsed_and_anything_but_a_to_d_is_invalid(d):
    EL = _el()
    ev = S2.to_events(S2.load(make_dataset(d, matches=(1,))))
    assert [e["dataset_player"] for e in ev] == ["A", "C", "B", "D"]
    man = EL.build_manifest(ev, _mapping(), UNRESOLVED, {"s2_m001": False}, {"dataset": "T"})
    assert all("INVALID_ANNOTATION" not in r["rationale"] for r in man["records"])
    for bad in ("E", "", None, "a", "P1"):
        assert "INVALID_ANNOTATION" in EL.record_issues(_ev(0, player=bad), {}, CLEARED,
                                                        {"s2_m001": True}), bad
    assert "player_key" not in json.dumps(man) and NAMES["A"] not in json.dumps(man)


def test_14_labels_map_only_through_an_approved_explicit_mapping():
    EL = _el()
    held = {"s2_m001": True}
    ok = dict(_ev(0, label="殺球"), contact_verified=True)
    # proposed (unapproved) mapping: unresolved, whatever the label
    assert EL.record_issues(ok, EL.mapping_index(_mapping()), CLEARED, held) == \
        ["LABEL_MAPPING_UNRESOLVED"]
    approved = EL.mapping_index(_mapping("APPROVED"))
    assert EL.record_issues(ok, approved, CLEARED, held) == []
    # an UNRESOLVED entry, or a label with no entry, stays unresolved even when approved
    for lab in ("推撲球", "擋小球", "unknown"):
        assert EL.record_issues(dict(ok, stroke_source_label=lab), approved, CLEARED,
                                held) == ["LABEL_MAPPING_UNRESOLVED"], lab
    # an entry marked UNRESOLVED stays unresolved even if someone filled in a target
    odd = _mapping("APPROVED")
    odd["entries"].append({"source_label": "擋小球", "proposed_target": "net_shot",
                           "confidence": "UNRESOLVED"})
    assert EL.record_issues(dict(ok, stroke_source_label="擋小球"), EL.mapping_index(odd),
                            CLEARED, held) == ["LABEL_MAPPING_UNRESOLVED"]
    dup = _mapping()
    dup["entries"].append({"source_label": "殺球", "proposed_target": "drive"})
    try:
        EL.mapping_index(dup)
        raise AssertionError("a label mapped twice was accepted")
    except ValueError:
        pass
    # the event itself is never changed: the source label stays verbatim
    man = EL.build_manifest([ok], _mapping("APPROVED"), CLEARED, held, {})
    assert man["records"][0]["source_label"] == "殺球" and man["records"][0]["proposed_target"] == "smash"


def test_15_frame_intervals_are_validated():
    EL = _el()
    for kw in ({"start": 100, "end": 100}, {"start": 120, "end": 100}, {"start": -5, "end": 10},
               {"start": None, "end": 10}, {"start": 10, "end": None}):
        e = _ev(0, **kw)
        if kw["start"] is None:
            e["frame_index"] = None
        if kw["end"] is None:
            e["end_frame"] = None
        assert "INVALID_ANNOTATION" in EL.record_issues(e, {}, CLEARED, {"s2_m001": True}), kw


def test_16_one_primary_status_by_precedence_and_rights_block_eligibility():
    EL = _el()
    mp = EL.mapping_index(_mapping("APPROVED"))
    held = {"s2_m001": True}
    clean = dict(_ev(0), contact_verified=True)
    assert EL.record_issues(clean, mp, CLEARED, held) == []           # the only eligible path
    assert EL.record_issues(clean, mp, UNRESOLVED, held) == ["RIGHTS_UNRESOLVED"]
    # annotation rights and video rights are separate: either one unresolved blocks
    for half in ({"annotations": "CLEARED_FOR_TRAINING", "video": "UNRESOLVED"},
                 {"annotations": "UNRESOLVED", "video": "CLEARED_FOR_TRAINING"}):
        assert EL.record_issues(clean, mp, half, held) == ["RIGHTS_UNRESOLVED"], half
    assert EL.record_issues(clean, mp, CLEARED, {"s2_m001": False}) == ["VIDEO_MISSING"]
    assert EL.record_issues(_ev(0), mp, CLEARED, held) == ["CONTACT_TIMING_UNVERIFIED"]
    worst = _ev(2, player="X", label="推撲球", uncertainty_flags=["RALLY_VIDEO_PROBLEM_FLAG"])
    issues = EL.record_issues(worst, mp, UNRESOLVED, {})
    assert issues == list(EL.PRECEDENCE)                              # every issue, in order
    man = EL.build_manifest([clean, worst, dict(_ev(1), contact_verified=True)], _mapping("APPROVED"),
                            CLEARED, held, {})
    st = [r["primary_status"] for r in man["records"]]
    assert st == [EL.ELIGIBLE, "EXCLUDED", EL.ELIGIBLE]
    assert man["records"][1]["secondary_flags"] == ["INVALID_ANNOTATION", "LABEL_MAPPING_UNRESOLVED",
                                                    "CONTACT_TIMING_UNVERIFIED"]
    assert sum(man["counts"]["by_primary_status"].values()) == 3
    try:
        EL.build_manifest([clean, clean], _mapping(), CLEARED, held, {})
        raise AssertionError("duplicate event ids accepted")
    except ValueError:
        pass
    # the adapter's own gate still refuses training and evaluation
    for use in ("train", "evaluate"):
        try:
            S2.require_use(use)
            raise AssertionError("%s allowed" % use)
        except PermissionError:
            pass


def _eligible_world(matches, per_class):
    EL = _el()
    ev, i = [], 0
    for m in matches:
        for lab, n in per_class.items():
            for _ in range(n):
                ev.append(dict(_ev(i, match=m, label=lab), contact_verified=True))
                i += 1
    held = {m: True for m in matches}
    return EL.build_manifest(ev, _mapping("APPROVED"), CLEARED, held, {})


def test_17_match_level_splits_never_split_a_group_and_enforce_the_minimums():
    EL = _el()
    labels = {"殺球": 12, "挑球": 12}
    man = _eligible_world(("m1", "m2", "m3"), labels)
    two = EL.split_plan(man, [["m1", "m2"], ["m3"]])                 # m1 and m2 share players
    assert two["status"] == EL.BLOCKED_SPLIT and "ONLY_2_INDEPENDENT_GROUPS_OF_3_REQUIRED" in two["reasons"]
    three = EL.split_plan(man, [["m1"], ["m2"], ["m3"]])
    assert three["status"] == EL.SPLIT_OK and three["classes_below_minimum"] == []
    assert three["events_per_group"] == {"m1": 24, "m2": 24, "m3": 24}
    small = EL.split_plan(_eligible_world(("m1", "m2", "m3"), {"殺球": 12, "挑球": 5}),
                          [["m1"], ["m2"], ["m3"]])
    assert small["classes_below_minimum"] == ["lift"]
    for bad in ([["m1", "m2"], ["m2", "m3"]], [["m1"], ["m2"]]):
        try:
            EL.split_plan(man, bad)
            raise AssertionError("a bad grouping was accepted: %s" % bad)
        except ValueError:
            pass


def test_18_manifests_are_reproducible_write_once_and_read_nothing():
    EL = _el()
    opened, armed = [], [True]

    def hook(event, args):
        if armed[0] and event == "open" and args and isinstance(args[0], (str, os.PathLike)):
            opened.append(os.fsdecode(args[0]))
    sys.addaudithook(hook)
    try:
        a = _eligible_world(("m1", "m2", "m3"), {"殺球": 3})
        b = _eligible_world(("m1", "m2", "m3"), {"殺球": 3})
    finally:
        armed[0] = False
    assert a["content_sha256"] == b["content_sha256"] and json.dumps(a) == json.dumps(b)
    assert not [p for p in opened if not p.endswith((".py", ".pyc")) and "__pycache__" not in p], opened[:3]
    d = tempfile.mkdtemp(prefix="s2_manifest_")
    try:
        p = os.path.join(d, "m.json")
        EL.write_manifest(a, p)
        try:
            EL.write_manifest(b, p)
            raise AssertionError("a manifest was overwritten")
        except FileExistsError:
            pass
    finally:
        shutil.rmtree(d, ignore_errors=True)
    src = open(EL.__file__, encoding="utf-8").read()
    for banned in ("cv2", "import av", "torch", "subprocess"):
        assert banned not in src, banned


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
