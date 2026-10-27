"""
Doubles-suitability inspection of BFMD and FineBadminton-20K (src/stroke_doubles/doubles_datasets.py).

    python tests/test_doubles_dataset_inspection.py      (or pytest)

Tests 01-06 use SYNTHETIC files in the two datasets' formats, in temporary folders (invented
people). Test 07 reads the real local copies when present and is skipped otherwise. No video is
decoded (container metadata at most); nothing is downloaded or written into the repository.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.stroke_doubles import doubles_datasets as DD                    # noqa: E402

_PASSED, _FAILED = [], []
MATCH = "Some-Open-2026-Avery-Blake-ABC-3-vs.-Casey-Drew-DEF-SF"
MATCH2 = "Other-Open-2026-Casey-Drew-DEF-vs.-Erin-Frankie-GHI-2-F"


def _tl(items):
    return {"id": 1, "data": {"video": "x"}, "predictions": [], "annotations": [{
        "result": [{"value": {"ranges": [{"start": s, "end": e}], "timelinelabels": [lab]},
                    "type": "timelinelabels"} for lab, s, e in items]}]}


def make_bfmd(d, name=MATCH, items=None):
    hd = os.path.join(d, "annotations", "hits_doubles")
    os.makedirs(hd, exist_ok=True)
    items = items if items is not None else [
        ("Rally", 100, 200), ("hit", 110, 110), ("hit", 140, 140), ("bounce", 190, 190),
        ("Rally", 300, 400), ("hit", 310, 310), ("hit", 312, 312), ("hit", 312, 312),
        ("hit", 500, 500), ("replay", 450, 520), ("hit", 520, 520)]
    json.dump(_tl(items), open(os.path.join(hd, name + ".json"), "w", encoding="utf-8"))
    return d


def make_fb(d, vid="0001", players=("Avery Blake", "Casey Drew"), hits=None):
    a = os.path.join(d, "annotations")
    os.makedirs(a, exist_ok=True)
    hits = hits if hits is not None else [
        {"start_frame": 110, "end_frame": 120, "player": players[0],
         "Foundational Actions Level": {"hit type": "serve", "hitter": "bottom"}},
        {"start_frame": 150, "end_frame": 140, "player": players[1],
         "Foundational Actions Level": {"hit type": "clear", "hitter": "top"}},
        {"start_frame": 130, "end_frame": 160, "player": "Not On Roster",
         "Foundational Actions Level": {"hit type": "", "hitter": "bottom"}},
        {"start_frame": 900, "end_frame": 910, "player": None,
         "Foundational Actions Level": {"hit type": "smash", "hitter": "top"}}]
    rally = {"video": vid + ".mp4", "fps": 30.0, "start_frame": 100, "end_frame": 300,
             "hitting": hits, "playerList": [{"name": n, "role": r}
                                             for n, r in zip(players, ("server", "receiver",
                                                                       "x", "y"))]}
    json.dump([rally], open(os.path.join(a, vid + "_updated.json"), "w", encoding="utf-8"))
    return d


def with_tmp(fn):
    def run():
        d = tempfile.mkdtemp(prefix="dd_test_")
        try:
            fn(d)
        finally:
            shutil.rmtree(d, ignore_errors=True)
    run.__name__ = fn.__name__
    return run


@with_tmp
def test_01_bfmd_doubles_counts_and_defects(d):
    r = DD.bfmd_doubles(make_bfmd(d), probe_video=False)
    m = r["matches"][0]
    assert (m["rallies"], m["hits"]) == (2, 7)
    assert m["duplicate_hit_frames"] == 1 and m["hits_within_5_frames_of_the_previous"] == 1
    assert m["hits_outside_any_rally"] == 2 and m["hits_inside_a_replay_interval"] == 2
    assert m["hitter_identity_labels"] == 0 and m["stroke_labels"] == 0
    assert r["totals"]["events_with_both"] == 0 and m["video"] == {"present": False}
    assert m["annotation_layers_present"] == {"hits_doubles": True}
    bad = DD.bfmd_doubles(make_bfmd(tempfile.mkdtemp(dir=d), items=[("hit", 50, 40)]),
                          probe_video=False)
    assert bad["matches"][0]["ranges_invalid"] == 1


@with_tmp
def test_02_finebadminton_counts_defects_and_format(d):
    r = DD.finebadminton(make_fb(d), probe_video=False)
    v = r["videos"][0]
    assert v["format"] == "SINGLES" and v["distinct_players"] == 2
    assert (v["rallies"], v["hits"]) == (1, 4)
    assert v["hit_end_before_start"] == 1 and v["hits_not_monotonic"] == 1
    assert v["hit_outside_its_rally"] == 1
    assert v["hits_with_a_named_player_in_the_roster"] == 2
    assert v["hits_with_a_player_not_in_the_roster"] == 1 and v["hits_without_a_player"] == 1
    assert v["hits_with_a_hit_type"] == 3
    assert r["hitter_field_values"] == {"bottom": 2, "top": 2}
    assert r["totals"]["events_with_four_player_hitter_identity"] == 0
    four = DD.finebadminton(make_fb(tempfile.mkdtemp(dir=d),
                                    players=("Avery", "Blake", "Casey", "Drew")),
                            probe_video=False)
    assert four["videos"][0]["format"] == "DOUBLES"
    assert four["totals"]["events_with_four_player_hitter_identity"] is None, \
        "a doubles video would need its hitter field examined, not assumed"


@with_tmp
def test_03_no_names_or_paths_in_the_output(d):
    out = json.dumps(DD.bfmd_doubles(make_bfmd(d), probe_video=False)) + \
        json.dumps(DD.finebadminton(make_fb(d), probe_video=False)) + \
        json.dumps(DD.bfmd_doubles_groups(d)) + json.dumps(DD.fb_player_groups(d))
    for word in ("Avery", "Blake", "Casey", "Drew", "Some-Open", d):
        assert word not in out, word


@with_tmp
def test_04_player_groups_join_matches_that_share_a_team(d):
    make_bfmd(d, MATCH)
    make_bfmd(d, MATCH2)
    make_bfmd(d, "Third-Open-2026-Gale-Hayden-JKL-vs.-Indy-Jules-MNO-QF")
    g = DD.bfmd_doubles_groups(d)
    assert g["matches"] == 3 and g["teams"] == 5
    assert sorted(len(x) for x in g["groups"]) == [1, 2]
    assert DD.bfmd_team_keys(MATCH)[1] == DD.bfmd_team_keys(MATCH2)[0], \
        "seed, country code and round do not change a team key"
    make_fb(d, "0001", ("Avery Blake", "Casey Drew"))
    make_fb(d, "0002", ("Casey Drew", "Erin Frankie"))
    make_fb(d, "0003", ("Gale Hayden", "Indy Jules"))
    fg = DD.fb_player_groups(d)
    assert fg == {"groups": 2, "largest_group_videos": 2, "videos": 3, "players": 5}


@with_tmp
def test_05_video_metadata_never_decodes_and_reports_absence(d):
    assert DD.video_meta(os.path.join(d, "none.mp4")) == {"present": False}
    open(os.path.join(d, "fake.mp4"), "wb").write(b"\x00" * 64)
    m = DD.video_meta(os.path.join(d, "fake.mp4"))
    assert m["present"] is True and m["bytes"] == 64 and not m.get("frames")


@with_tmp
def test_06_missing_inputs_are_reported_not_invented(d):
    assert DD.bfmd_doubles(d, probe_video=False) == {"available": False,
                                                     "reason": "NO_HITS_DOUBLES_FOLDER"}
    assert DD.finebadminton(d, probe_video=False) == {"available": False,
                                                      "reason": "NO_ANNOTATION_FILES"}


def test_07_the_real_local_copies_when_present():
    if not os.path.isdir(os.path.join(DD.BFMD_DIR, "annotations", "hits_doubles")):
        print("    (no local BFMD: skipped)")
    else:
        b = DD.bfmd_doubles(probe_video=False)["totals"]
        assert (b["doubles_matches"], b["rallies"], b["hits"]) == (7, 634, 5450), b
        assert b["events_with_four_player_hitter_identity"] == 0 and b["events_with_both"] == 0
        assert [len(g) for g in DD.bfmd_doubles_groups()["groups"]] in ([5, 2], [2, 5])
        s = DD.bfmd_singles_summary()
        assert (s["singles_matches_with_hit_inferred"], s["hits"]) == (12, 11301)
        print("    BFMD doubles: %s" % {k: b[k] for k in ("doubles_matches", "rallies", "hits")})
    if not os.path.isdir(os.path.join(DD.FB_DIR, "annotations")):
        print("    (no local FineBadminton-20K: skipped)")
    else:
        f = DD.finebadminton(probe_video=False)
        t = f["totals"]
        assert (t["annotation_files"], t["rallies"], t["hits"]) == (70, 2066, 20757), t
        assert t["formats"] == {"SINGLES": 70}
        assert set(f["roster_sizes_per_rally"]) <= {0, 2}
        print("    FineBadminton-20K: %s" % {k: t[k] for k in ("annotation_files", "rallies",
                                                              "hits", "formats")})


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
