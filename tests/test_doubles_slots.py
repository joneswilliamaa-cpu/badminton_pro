"""
Doubles: four canonical player slots (src/doubles_slots) and the dashboard's slot view
(streamlit_app/services/doubles_slot_service).

    python tests/test_doubles_slots.py      (or pytest)

Synthetic frame records with known positions, plus read-only checks on the stored doubles and
singles analyses when they are present (upload_fbc41c248c is the Overview five-player screenshot). No model is run, no
stored analysis is written; slot documents go to a temporary folder.
"""
from __future__ import annotations

import json
import math
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.doubles_slots import assign as AS                                 # noqa: E402
from src.doubles_slots import roles as RO                                  # noqa: E402
from src.doubles_slots import run as DR                                    # noqa: E402
from streamlit_app.services import doubles_slot_service as DSS             # noqa: E402

_PASSED, _FAILED = [], []
FPS = 30.0
PX = 50.0                       # image pixels per court metre in the synthetic camera


# ============================================================ synthetic records
def _player(tid, x, y, h=120.0, is_player=True):
    fx, fy = x * PX, y * PX
    return {"local_track_id": tid, "court_position": {"x": x, "y": y},
            "bbox": [fx - h / 4, fy - h, fx + h / 4, fy], "foot_image_xy": [fx, fy],
            "is_player": is_player, "provenance": "detected", "confidence": 0.9,
            "confirmed": True, "court_half": "far" if y < AS.NET_Y else "near"}


def _record(f, players, valid=True):
    H = [[1 / PX, 0, 0], [0, 1 / PX, 0], [0, 0, 1]]
    return {"frame_index": f, "timestamp_seconds": f / FPS, "video_id": "synthetic_doubles",
            "court": {"valid": valid, "homography_image_to_court": H if valid else None},
            "shot": {"shot_id": 0}, "players": players}


def _four(f, tids=(1, 2, 3, 4), drift=0.0):
    """Two far players (y 2-5) and two near (y 8-11), moving slowly."""
    a, b, c, d = tids
    s = 0.01 * f + drift
    return [_player(a, 1.5 + s, 2.5), _player(b, 4.5 - s, 4.5),
            _player(c, 1.5 + s, 9.0), _player(d, 4.5 - s, 11.0)]


def _write(records, folder):
    p = os.path.join(folder, "rec.jsonl")
    with open(p, "w", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")
    return p


_CFG = []


def _cfg():
    """The project's production analytics configuration (court metrics need the declared
    badminton domain), read once - the same one the dashboard service uses."""
    if not _CFG:
        _CFG.append(DSS._analytics_cfg())
    return _CFG[0]


def _assign(records):
    A, out = AS.SlotAssigner(), []
    for r in records:
        out.append(A.observe(r))
    return A, out


# ============================================================ assignment
def test_01_four_players_give_four_slots_two_per_half():
    A, out = _assign([_record(f, _four(f)) for f in range(60)])
    assert all(len(o) == 4 for o in out)
    last = out[-1]
    assert {last["far"][0], last["far2"][0]} == {1, 2}
    assert {last["near"][0], last["near2"][0]} == {3, 4}
    assert not A.rejected and not A.events


def test_02_five_detections_produce_at_most_four_assignments():
    recs = []
    for f in range(40):
        ps = _four(f)
        if f >= 10:     # a fifth person (umpire / coach) standing in the near half
            ps.append(_player(9, 3.0, 12.5, h=60.0))
        recs.append(_record(f, ps))
    A, out = _assign(recs)
    for o in out:
        assert len(o) <= 4
        assert sum(1 for s in o if s.startswith("near")) <= 2
        assert 9 not in {t for t, _ in o.values()}
    assert {r["reason"] for r in A.rejected} == {AS.THIRD_IN_HALF}
    assert sum(1 for r in A.rejected if r["tid"] == 9) == 30


def test_03_a_bigger_newcomer_does_not_displace_a_slot_holder():
    # the real failure: a passer-by close to the camera (box ~4x a player's) in the near half
    recs = [_record(f, _four(f) + ([_player(20, 3.2, 13.2, h=480.0)] if f >= 20 else []))
            for f in range(50)]
    A, out = _assign(recs)
    for o in out[20:]:
        assert {o["near"][0], o["near2"][0]} == {3, 4}
    assert not [e for e in A.events if e["kind"] == "SLOT_HANDOVER"]


def test_04_occlusion_is_recovered_by_velocity_reid():
    recs = []
    for f in range(80):
        ps = _four(f)
        if 30 <= f < 38:                       # near player 3 occluded for 8 frames
            ps = [p for p in ps if p["local_track_id"] != 3]
        elif f >= 38:                          # ...and comes back under a new tracker id
            ps = [(_player(13, p["court_position"]["x"], p["court_position"]["y"])
                   if p["local_track_id"] == 3 else p) for p in ps]
        recs.append(_record(f, ps))
    A, out = _assign(recs)
    slot = next(s for s, (t, _) in out[29].items() if t == 3)
    assert out[40][slot][0] == 13
    ev = [e for e in A.events if e["kind"] == "SLOT_HANDOVER"]
    assert len(ev) == 1 and ev[0]["method"] == AS.REID and ev[0]["from_tid"] == 3


def test_05_a_bytetrack_id_switch_keeps_the_slot():
    recs = [_record(f, _four(f, tids=(1, 2, 3, 4) if f < 25 else (1, 2, 33, 4)))
            for f in range(50)]
    A, out = _assign(recs)
    slot = next(s for s, (t, _) in out[24].items() if t == 3)
    assert out[25][slot] == (33, AS.REID)
    assert all(len(o) == 4 for o in out)


def test_06_duplicate_identities_are_refused():
    rec = _record(0, _four(0) + [_player(3, 5.0, 12.0)])           # tid 3 twice
    dets, rej = AS.detections(rec)
    assert [r["reason"] for r in rej] == [AS.DUPLICATE_TRACK]
    assert len(dets) == 4
    A, out = _assign([_record(f, _four(f)) for f in range(5)])
    held = [t for t, _ in out[-1].values()]
    assert len(held) == len(set(held))                             # one id, one slot
    assert len(set(A.slot_of_tid.values())) == len(A.slot_of_tid)  # one slot, one id


def test_07_out_of_court_and_non_players_are_rejected_with_a_reason():
    ps = _four(0) + [_player(7, -2.0, 6.0), _player(8, 3.0, 9.5, is_player=False),
                     {"local_track_id": 9, "court_position": {"x": None, "y": None},
                      "bbox": [0, 0, 1, 1], "is_player": True}]
    dets, rej = AS.detections(_record(0, ps))
    assert {(r["tid"], r["reason"]) for r in rej} == {
        (7, AS.OUT_OF_COURT), (8, AS.NOT_A_PLAYER), (9, AS.NO_COURT_POSITION)}
    assert len(dets) == 4


def test_08_blind_frames_hold_the_slots_and_admit_nobody():
    recs = [_record(f, _four(f) + ([_player(50, 3.0, 12.0)] if 20 <= f < 40 else []),
                    valid=not (20 <= f < 40)) for f in range(60)]
    A, out = _assign(recs)
    for o in out[20:40]:
        assert len(o) == 4 and all(m == AS.HELD_BLIND for _, m in o.values())
        assert 50 not in {t for t, _ in o.values()}
    assert A.blind_frames == 20
    assert all(m == AS.PERSISTENCE for _, m in out[45].values())


def test_09_a_cross_half_flip_needs_consecutive_frames():
    A = AS.SlotAssigner()
    for f in range(10):
        A.observe(_record(f, _four(f)))
    # one noisy frame projects player 3 across the net: it keeps its half and its slot
    ps = _four(10)
    ps[2] = _player(3, 1.6, 6.0)
    o = A.observe(_record(10, ps))
    assert 3 in {t for s, (t, _) in o.items() if s.startswith("near")}
    assert not [e for e in A.events if e["kind"] == "HALF_FLIP"]


# ============================================================ roles
def test_10_front_back_roles_change_with_hysteresis():
    R = RO.RoleTracker()
    seq = []
    for f in range(40):
        # near pair: A at the net first, then they rotate; tiny wobble around the switch
        ya = 8.0 if f < 20 else 11.5
        yb = 11.5 if f < 20 else 8.0
        wobble = 0.2 if f % 2 else -0.2
        seq.append(R.update({"near": (2.0, ya + wobble), "near2": (4.0, yb)})["near"]["front"])
    assert seq[:20] == ["near"] * 20 and seq[20:] == ["near2"] * 20
    assert R.summary()["sides"]["near"]["front_swaps"] == 1
    R2 = RO.RoleTracker()
    flicker = [R2.update({"far": (2.0, 4.0 + (0.1 if f % 2 else -0.1)), "far2": (4.0, 4.0)})
               ["far"]["front"] for f in range(20)]
    assert len(set(flicker)) == 1                                  # inside the band: no flicker


# ============================================================ statistics
def test_11_movement_and_speed_aggregate_per_slot_without_id_switch_inflation():
    with tempfile.TemporaryDirectory() as d:
        recs = []
        for f in range(90):
            # near player walks 1 m/s along x; its tracker id switches at frame 45
            tid = 3 if f < 45 else 33
            ps = [_player(1, 2.0, 3.0), _player(2, 4.0, 4.5),
                  _player(tid, 1.0 + f / FPS, 9.0), _player(4, 4.0, 11.0)]
            recs.append(_record(f, ps))
        doc = DR.resolve(_write(recs, d), _cfg())
        assert doc["analytics"]["failed_frames"] == 0
        assert len(doc["player_records"]) == 4
        walker = next(r for r in doc["player_records"]
                      if set(r["identity"]["doubles_slot"]["track_ids"]) == {3, 33})
        dist = walker["movement"]["cumulative_court_distance_m"]["value"]
        # 89 steps of 1/30 m; the id switch itself contributes no step
        assert abs(dist - 88 / FPS) < 0.05 or abs(dist - 89 / FPS) < 0.05, dist
        speed = walker["movement"]["mean_court_speed_mps"]["value"]
        assert abs(speed - 1.0) < 0.05, speed
        still = [r for r in doc["player_records"] if r is not walker]
        for r in still:
            assert r["movement"]["cumulative_court_distance_m"]["value"] < 1e-6


def test_12_an_identity_jump_never_becomes_distance():
    with tempfile.TemporaryDirectory() as d:
        recs = []
        for f in range(60):
            # the tracker swaps to a new id 1.2 m away (inside the re-ID radius): one slot,
            # but the 1.2 m hand-over is not a step anybody ran
            ps = [_player(1, 2.0, 3.0), _player(2, 4.0, 4.5), _player(4, 4.5, 11.0)]
            ps.append(_player(3, 2.0, 9.0) if f < 30 else _player(33, 2.0, 10.2))
            recs.append(_record(f, ps))
        doc = DR.resolve(_write(recs, d), _cfg())
        r = next(r for r in doc["player_records"]
                 if set(r["identity"]["doubles_slot"]["track_ids"]) == {3, 33})
        assert r["movement"]["cumulative_court_distance_m"]["value"] < 0.05


def test_13_rejected_detections_contribute_to_nobody_and_are_counted():
    with tempfile.TemporaryDirectory() as d:
        recs = [_record(f, _four(f) + [_player(9, 3.0, 12.6, h=60.0), _player(7, -3.0, 5.0)])
                for f in range(30)]
        doc = DR.resolve(_write(recs, d), _cfg())
        assert doc["detections"]["rejected_by_reason"] == {AS.THIRD_IN_HALF: 30,
                                                           AS.OUT_OF_COURT: 30}
        assert doc["analytics"]["unassigned_observations"] == 60
        ids = {t for r in doc["player_records"]
               for t in r["identity"]["doubles_slot"]["track_ids"]}
        assert ids == {1, 2, 3, 4}


# ============================================================ the dashboard view
def _analysis(folder, recs, mode="doubles"):
    jsonl = _write(recs, folder)
    return {"session_id": "synthetic_doubles", "jsonl": jsonl, "video": None,
            "players": [{"analytics_player_id": f"synthetic_doubles:player_P{i}"}
                        for i in range(1, 6)],
            "player_identity_summary": {"match_mode": mode, "participants": 5,
                                        "player_count_status": "PLAYER_IDENTITY_ANOMALY"},
            "player_identity": {"schema": "player_identity/1", "match_mode": mode,
                                "players": [], "track_map": []}}


def _view(a, d):
    DSS._CACHE.clear()
    orig = DSS._analytics_cfg
    DSS._analytics_cfg = _cfg
    try:
        return DSS.view(a, out_dir=d)
    finally:
        DSS._analytics_cfg = orig


def test_14_the_view_gives_four_cards_and_keeps_the_identity_layer_as_diagnostics():
    from streamlit_app.services import player_display_service as PDS
    from streamlit_app.services import player_identity_service as PIDS
    from streamlit_app.services import player_performance_service as PPS
    with tempfile.TemporaryDirectory() as d:
        a = _analysis(d, [_record(f, _four(f)) for f in range(60)])
        v = _view(a, d)
        assert "doubles_slots_error" not in v, v.get("doubles_slots_error")
        bundles = PPS.all_bundles(v)
        keys = [b["name"]["track_id"] for b in bundles]
        assert keys == ["D1", "D2", "D3", "D4"]
        labels = {k: e["label"] for k, e in PDS.resolve_all(v, keys).items()}
        # the dashboard's default "Player N", near pair first; the side is its own column
        assert labels == {"D1": "Player 1", "D2": "Player 2", "D3": "Player 3", "D4": "Player 4"}
        assert [r["side"] for r in DSS.slot_rows(v)] == ["near", "near", "far", "far"]
        assert PIDS.banner(v) is None
        assert len(v["persistent_players"]) == 5                    # kept, not deleted
        assert v["player_identity_summary_persistent"]["player_count_status"] == \
            "PLAYER_IDENTITY_ANOMALY"
        note = DSS.notice(v)
        assert "reported 5 participant identities" in note["text"] and len(note["rows"]) == 4
        assert a["players"][0]["analytics_player_id"].endswith("P1")   # input untouched
        assert os.path.exists(os.path.join(d, "synthetic_doubles.json"))


def test_15_a_slot_never_shares_a_number_with_a_persistent_player():
    from streamlit_app.services import player_identity_service as PIDS
    assert set(DR.PLAYER_KEYS.values()) == {"D1", "D2", "D3", "D4"}
    assert PIDS.player_key_of("clip:player_D3") == "D3"
    assert PIDS.player_key_of("clip:player_P3") == "P3"


def test_16_unknown_format_is_left_as_stored_and_failed_views_are_never_silent():
    # 2026-11-05: singles now gets two slots (test_21); an analysis with no match mode (made
    # before the identity layer) is the one left exactly as stored
    with tempfile.TemporaryDirectory() as d:
        a = _analysis(d, [_record(f, _four(f)) for f in range(10)], mode=None)
        assert _view(a, d) is a
        assert DSS.player_counts(a)["source"] == "STORED_PLAYERS"
        b = _analysis(d, [_record(f, _four(f)) for f in range(10)])
        b["jsonl"] = os.path.join(d, "missing.jsonl")
        v = _view(b, d)
        assert v["players"] == b["players"] and v.get("doubles_slots_error")
        assert DSS.notice(v)["status"] == "DOUBLES_SLOTS_UNAVAILABLE"


def test_17_the_slot_document_is_reused_only_for_the_same_records():
    with tempfile.TemporaryDirectory() as d:
        recs = [_record(f, _four(f)) for f in range(30)]
        a = _analysis(d, recs)
        DR.load_or_resolve(a, _cfg, d)
        p = DR.cache_path("synthetic_doubles", d)
        stamp = os.path.getmtime(p)
        DR.load_or_resolve(a, _cfg, d)
        assert os.path.getmtime(p) == stamp
        _write(recs[:20], d)
        doc = DR.load_or_resolve(a, _cfg, d)
        assert doc["frames"] == 20
        # a document made by other code (an older version of this layer) is rebuilt
        stale = dict(doc, code_digest="older", frames=-1)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(stale, fh)
        assert DR.load_or_resolve(a, _cfg, d)["frames"] == 20


# ============================================================ the stored analyses
STORED = os.path.join(ROOT, "outputs", "analysis")
SHOT_JSON = os.path.join(STORED, "upload_fbc41c248c.json")     # the screenshot's analysis


def _stored_canonical():
    import glob
    for p in sorted(glob.glob(os.path.join(STORED, "*.json"))):
        try:
            doc = json.load(open(p, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if DSS.canonical_mode(doc) and os.path.exists(doc.get("jsonl") or ""):
            yield p, doc


def test_18_every_stored_doubles_and_singles_analysis_shows_its_canonical_count():
    """Existing stored analyses stay compatible: each doubles one shows 4 players and each
    singles one 2 (or fewer, reported, when a slot never filled), never more per frame or per
    half, and no stored file is written."""
    from streamlit_app.services import player_identity_service as PIDS
    seen = 0
    with tempfile.TemporaryDirectory() as d:
        for path, raw in _stored_canonical():
            before = os.path.getmtime(path)
            DSS._CACHE.clear()
            v = DSS.view(raw, out_dir=d)
            sid = raw.get("session_id")
            assert "doubles_slots_error" not in v, (sid, v.get("doubles_slots_error"))
            mode = DSS.canonical_mode(raw)
            expected = DSS.EXPECTED_BY_MODE[mode]
            assert 1 <= len(v["players"]) <= expected, (sid, len(v["players"]))
            assert v["player_identity"]["player_count"]["expected"] == expected
            # raw diagnostics stay reachable beside the canonical players
            c = DSS.player_counts(v)
            assert c["source"] == "CANONICAL_SLOTS" and c["players"] == len(v["players"])
            assert v["persistent_players"] == raw["players"]
            res = PIDS.resolution(v)
            capacity = 2 if mode == "doubles" else 1
            with open(raw["jsonl"], encoding="utf-8") as fh:
                for line in fh:
                    rec = json.loads(line)
                    for p in rec.get("players") or []:
                        p.pop("player_id", None)
                    PIDS.annotate_frames([rec], res)
                    ids = [p["player_id"] for p in rec["players"] if p.get("player_id")]
                    assert len(ids) == len(set(ids)) and len(ids) <= expected, (sid, rec["frame_index"])
                    near = [k for k in ids if k in ("D1", "D2", "S1")]
                    assert len(near) <= capacity and len(ids) - len(near) <= capacity
            assert os.path.getmtime(path) == before, sid
            seen += 1
    print("    (%d stored doubles/singles analyses checked)" % seen)


def test_19_the_screenshot_analysis_shows_four_players_on_every_page():
    """upload_fbc41c248c (1,281 frames): Overview said 5. Five identity-layer participants -
    the fifth (P6, trackers 13 + 17) a person standing at the far-right corner outside the
    court - from 11 raw tracker ids."""
    if not os.path.exists(SHOT_JSON):
        print("    (skipped: the screenshot's analysis is not on this machine)")
        return
    from streamlit_app.services import match_visuals_service as MV
    from streamlit_app.services import player_identity_service as PIDS
    from streamlit_app.services import player_performance_service as PPS
    raw = json.load(open(SHOT_JSON, encoding="utf-8"))
    if raw.get("frames") != 1281:
        print("    (skipped: upload_fbc41c248c was re-analysed; the pinned facts no longer apply)")
        return
    assert len(raw["players"]) == 5                                # what the Overview counted
    with tempfile.TemporaryDirectory() as d:
        DSS._CACHE.clear()
        v = DSS.view(raw, out_dir=d)
        c = DSS.player_counts(v)
        assert (c["players"], c["expected"], c["raw_tracker_ids"], c["identity_participants"]) \
            == (4, 4, 11, 5)
        assert c["rejected"] == sum(c["rejected_by_reason"].values()) > 0
        keys = [b["name"]["track_id"] for b in PPS.all_bundles(v)]
        assert keys == ["D1", "D2", "D3", "D4"]
        held = {t for segs in v["doubles_slots"]["segments"].values() for g in segs
                for t in [g["tid"]]}
        assert not held & {6, 9, 13, 17}                           # the corner person
        res = PIDS.resolution(v)
        frames = [json.loads(line) for line in open(raw["jsonl"], encoding="utf-8")]
        PIDS.annotate_frames(frames, res)
        court = MV.court(frames)
        assert set(court["players"]) <= {"D1", "D2", "D3", "D4"}, set(court["players"])


# ============================================================ the dashboard's entry points
def test_20_a_finished_runs_result_gets_the_canonical_view():
    """The bug: a fresh run's result went into the session straight from the analysis script,
    so Overview counted the identity layer's participants until the analysis was reloaded."""
    from streamlit_app.services import pipeline_service as PS
    with tempfile.TemporaryDirectory() as d:
        a = _analysis(d, [_record(f, _four(f)) for f in range(40)])
        run = object.__new__(PS.AnalysisRun)
        run.result, run.error, run.log = a, None, []
        run.analysis_id, run.video_id, run.started = "synthetic_doubles", "v", 0.0
        DSS._CACHE.clear()
        orig = DSS._analytics_cfg
        DSS._analytics_cfg = _cfg
        orig_dir = DR.OUT_DIR
        DR.OUT_DIR = d
        try:
            out = run._finish()
        finally:
            DSS._analytics_cfg, DR.OUT_DIR = orig, orig_dir
        assert out["ok"] and DSS.is_view(out["result"])
        assert [p["identity"]["player_id"] for p in out["result"]["players"]] == \
            ["D1", "D2", "D3", "D4"]
        assert len(out["result"]["persistent_players"]) == 5


def test_21_singles_with_extra_false_positive_identities_shows_two_players():
    with tempfile.TemporaryDirectory() as d:
        recs = []
        for f in range(60):
            ps = [_player(1, 3.0, 2.5), _player(2, 3.0, 10.5)]
            ps.append(_player(7, 0.3, 6.0, h=80.0))                # an umpire by the net post
            if f >= 20:
                ps.append(_player(8, 5.5, 12.8, h=70.0))           # a coach in the near half
            recs.append(_record(f, ps))
        a = _analysis(d, recs, mode="singles")
        a["player_identity_summary"]["participants"] = 4
        v = _view(a, d)
        assert "doubles_slots_error" not in v, v.get("doubles_slots_error")
        assert [p["identity"]["player_id"] for p in v["players"]] == ["S1", "S2"]
        assert v["player_identity"]["player_count"]["status"] == "PLAYER_COUNT_CONSISTENT"
        det = v["doubles_slots"]["detections"]
        assert det["rejected_by_reason"].get(AS.SECOND_IN_HALF, 0) > 0
        held = {g["tid"] for segs in v["doubles_slots"]["segments"].values() for g in segs}
        assert held == {1, 2}
        c = DSS.player_counts(v)
        assert (c["players"], c["expected"], c["mode"]) == (2, 2, "singles")
        from streamlit_app.services import player_display_service as PDS
        labels = {k: e["label"] for k, e in PDS.resolve_all(v, ["S1", "S2"]).items()}
        assert labels == {"S1": "Player 1", "S2": "Player 2"}
        assert [r["side"] for r in DSS.slot_rows(v)] == ["near", "far"]


def test_22_every_page_reads_the_same_canonical_players():
    """Overview, Players, Court, Reports and the performance summary from ONE analysis."""
    from streamlit_app.services import match_report_service as MR
    from streamlit_app.services import match_visuals_service as MV
    from streamlit_app.services import performance_summary_service as PF
    from streamlit_app.services import player_identity_service as PIDS
    from streamlit_app.services import player_performance_service as PPS
    with tempfile.TemporaryDirectory() as d:
        recs = [_record(f, _four(f) + [_player(9, 6.5, 0.1, h=60.0)]) for f in range(60)]
        a = _analysis(d, recs)
        v = _view(a, d)
        DSS._CACHE.clear()
        orig = DSS._analytics_cfg
        DSS._analytics_cfg = _cfg
        orig_dir = DR.OUT_DIR
        DR.OUT_DIR = d
        try:
            canon = ["D1", "D2", "D3", "D4"]
            assert [b["name"]["track_id"] for b in PPS.all_bundles(a)] == canon   # raw in
            assert [b["name"]["track_id"] for b in PPS.all_bundles(v)] == canon   # view in
            assert DSS.player_counts(a)["players"] == DSS.player_counts(v)["players"] == 4
            frames = json.loads(json.dumps(recs))
            PIDS.annotate_frames(frames, PIDS.resolution(v))
            assert set(MV.court(frames)["players"]) == set(canon)   # rejected #9 not a player
            result = {"events": [{"player_id": "PLAYER_01", "timestamp_seconds": 1.0,
                                  "stroke": "Unknown"}], "rallies": []}
            rep = MR.build(result, a)
            assert rep["overview"]["players_detected"] == 4
            assert rep["overview"]["players_with_attributed_contacts"] == 1
            summ = PF.match_summary(result, a)
            assert summ["players_detected"] == 4 and summ["players_with_attributed_contacts"] == 1
        finally:
            DSS._analytics_cfg, DR.OUT_DIR = orig, orig_dir


def test_23_an_analysis_without_canonical_slots_keeps_its_old_counts():
    from streamlit_app.services import match_report_service as MR
    with tempfile.TemporaryDirectory() as d:
        a = _analysis(d, [_record(f, _four(f)) for f in range(10)], mode=None)
        result = {"events": [{"player_id": "PLAYER_01", "timestamp_seconds": 1.0,
                              "stroke": "Unknown"}], "rallies": []}
        rep = MR.build(result, a)
        assert rep["overview"]["players_detected"] == 1            # unchanged meaning
        assert rep["overview"]["players_source"] == "ATTRIBUTED_CONTACTS"
        assert DSS.player_counts(a)["players"] == 5


def test_24_nothing_here_writes_a_stored_analysis_or_names_a_switch():
    srcs = [os.path.join(ROOT, "src", "doubles_slots", f)
            for f in os.listdir(os.path.join(ROOT, "src", "doubles_slots")) if f.endswith(".py")]
    srcs.append(os.path.join(ROOT, "streamlit_app", "services", "doubles_slot_service.py"))
    for p in srcs:
        text = open(p, encoding="utf-8").read()
        for word in ("production_flags", "contact_trajectory_layers", "courtside_viz",
                     "ultralytics", "outputs/analysis", "torch"):
            assert word not in text, (p, word)
    assert DR.OUT_DIR.endswith(os.path.join("outputs", "doubles_slots"))


# =========================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items() if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print("  PASS %s" % name)
        except Exception as exc:                                         # noqa: BLE001
            _FAILED.append(name)
            print("  FAIL %s: %s: %s" % (name, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(_PASSED), len(_FAILED)))
    raise SystemExit(1 if _FAILED else 0)
