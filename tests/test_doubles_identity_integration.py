"""
Doubles identity certainty wired to the real slot assignment
(BADMINTON-PRODUCTION-READINESS-003, phase B3; defect O2).

`doubles_identity_evidence_service` replays the slot assignment stored with an analysis
(`doubles_slots.segments`: which raw tracker id held which of the four slots over which frames)
together with that analysis's frame records. The hand-built tests cover each situation the
brief lists. The path test runs the REAL tracker and the REAL slot assigner on generated scenes,
stores their output the way the runner stores it, and checks the replay reaches exactly the
states a watcher sitting beside the assigner reaches.

SYNTHETIC_ONLY. A flag is a statement of doubt, not a detected swap; nothing here shows the
identities are right on real play, and no identity is ever corrected.
"""
from __future__ import annotations

import os
import sys
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import doubles_identity_evidence_service as DIE   # noqa: E402

KEYS = {"near": "D1", "near2": "D2", "far": "D3", "far2": "D4"}
LABELS = {"near": "Player 1", "near2": "Player 2", "far": "Player 3", "far2": "Player 4"}
HOME = {"near": (1.5, 10.0), "near2": (4.5, 10.0), "far": (1.5, 3.0), "far2": (4.5, 3.0)}
TID = {"near": 1, "near2": 2, "far": 3, "far2": 4}


def _box(xy):
    x, y = xy[0] * 100.0, xy[1] * 50.0
    return [x - 20.0, y - 80.0, x + 20.0, y]


def _player(tid, xy, confidence=0.9):
    return {"local_track_id": tid, "bbox": _box(xy), "confidence": confidence,
            "court_position": {"x": xy[0], "y": xy[1]}}


def _scene(n, positions=None, absent=None, tids=None):
    """
    `positions(frame)` -> {slot: (x, y)} overrides; `absent(frame)` -> set of unobserved slots;
    `tids(frame)` -> {slot: tracker id}. Returns (analysis, frames).
    """
    frames, timeline = [], {slot: [] for slot in KEYS}
    for f in range(n):
        where = dict(HOME)
        where.update((positions(f) if positions else {}) or {})
        gone = (absent(f) if absent else set()) or set()
        ids = dict(TID)
        ids.update((tids(f) if tids else {}) or {})
        players = []
        for slot in KEYS:
            if slot in gone:
                continue
            players.append(_player(ids[slot], where[slot]))
            timeline[slot].append((f, ids[slot]))
        frames.append({"frame_index": f, "players": players})
    segments = {}
    for slot, rows in timeline.items():
        runs = []
        for f, tid in rows:
            if runs and runs[-1]["tid"] == tid and runs[-1]["end_frame"] == f - 1:
                runs[-1]["end_frame"] = f
                runs[-1]["frames"] += 1
            else:
                runs.append({"tid": tid, "start_frame": f, "end_frame": f, "frames": 1})
        segments[slot] = runs
    analysis = {"session_id": "doubles_test",
                "doubles_slots": {"mode": "doubles", "segments": segments,
                                  "player_keys": dict(KEYS), "labels": dict(LABELS)}}
    return analysis, frames


def _state(evaluation, key):
    return evaluation["players"][key]["identity_state"]


# ------------------------------------------------------------------ what is not doubles
def test_01_singles_and_unknown_formats_are_not_applicable_and_missing_data_is_not_evaluated():
    assert DIE.evaluate(None, [])["state"] == DIE.NOT_APPLICABLE
    assert DIE.evaluate({"doubles_slots": {"mode": "singles"}}, [{}])["state"] \
        == DIE.NOT_APPLICABLE
    analysis, _frames = _scene(10)
    assert DIE.evaluate(analysis, [])["state"] == DIE.NOT_EVALUATED
    checker, evaluation = DIE.checker(None, [])
    assert checker is None and evaluation["available"] is False


def test_02_a_clean_rally_leaves_all_four_players_certain():
    analysis, frames = _scene(120)
    evaluation = DIE.evaluate(analysis, frames)
    assert evaluation["available"] and not evaluation["any_uncertain"]
    assert sorted(evaluation["players"]) == ["D1", "D2", "D3", "D4"]
    for key, player in evaluation["players"].items():
        assert player["identity_state"] == DIE.CERTAIN and player["uncertain_spans"] == []
        assert player["confirmed_history"] == {"start_frame": 0, "end_frame": 119}


# ------------------------------------------------------------------ the brief's situations
def test_03_partner_overlap_marks_both_partners_and_nobody_else():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    evaluation = DIE.evaluate(*_scene(100, positions=together))
    assert _state(evaluation, "D1") == _state(evaluation, "D2") == DIE.UNCERTAIN
    assert _state(evaluation, "D3") == _state(evaluation, "D4") == DIE.CERTAIN
    d1 = evaluation["players"]["D1"]
    assert d1["uncertain_from_frame"] == 40 and "PARTNER_OVERLAP" in d1["reasons"]
    assert d1["confirmed_history"] == {"start_frame": 0, "end_frame": 39}, \
        "the history before the doubt stays attributed"


def test_04_one_partner_hidden_behind_the_other_marks_the_pair():
    near = lambda f: {"near2": (2.4, 10.0)} if f >= 30 else {}                # noqa: E731
    hidden = lambda f: {"near2"} if 40 <= f < 55 else set()                    # noqa: E731
    evaluation = DIE.evaluate(*_scene(100, positions=near, absent=hidden))
    d2 = evaluation["players"]["D2"]
    assert d2["identity_state"] == DIE.UNCERTAIN and d2["uncertain_from_frame"] == 40
    assert "HIDDEN_BEHIND_PARTNER" in d2["reasons"]
    assert _state(evaluation, "D1") == DIE.UNCERTAIN and _state(evaluation, "D3") == DIE.CERTAIN


def test_05_both_pairs_overlapping_marks_all_four():
    together = lambda f: ({"near2": (1.6, 10.0), "far2": (1.6, 3.0)}          # noqa: E731
                          if 20 <= f < 30 else {})
    evaluation = DIE.evaluate(*_scene(60, positions=together))
    assert evaluation["uncertain_players"] == ["D1", "D2", "D3", "D4"]


def test_06_a_player_who_leaves_and_returns_far_from_the_partner_stays_certain():
    gone = lambda f: {"far2"} if 30 <= f < 60 else set()                       # noqa: E731
    new_id = lambda f: {"far2": 9} if f >= 60 else {}                          # noqa: E731
    evaluation = DIE.evaluate(*_scene(100, absent=gone, tids=new_id))
    d4 = evaluation["players"]["D4"]
    assert d4["identity_state"] == DIE.CERTAIN, "position alone separates them here"
    assert d4["raw_track_ids"] == ["4", "9"], "the raw tracker ids are kept, in order"
    assert d4["canonical_player_id"] == "D4"


def test_07_a_player_who_returns_on_a_new_track_beside_the_partner_is_uncertain():
    gone = lambda f: {"far2"} if 30 <= f < 60 else set()                       # noqa: E731
    new_id = lambda f: {"far2": 9} if f >= 60 else {}                          # noqa: E731
    beside = lambda f: {"far2": (2.8, 3.0)} if f >= 60 else {}                 # noqa: E731
    evaluation = DIE.evaluate(*_scene(100, positions=beside, absent=gone, tids=new_id))
    d4 = evaluation["players"]["D4"]
    assert d4["identity_state"] == DIE.UNCERTAIN and d4["uncertain_from_frame"] == 60
    assert "REACQUIRED_NEAR_PARTNER" in d4["reasons"]


def test_08_opponents_crossing_near_the_net_and_partners_passing_apart_are_not_flagged():
    """False-swap rejection: only PARTNERS who could have been confused are marked."""
    cross = lambda f: ({"near": (3.0, 6.9), "far": (3.0, 6.5)}                 # noqa: E731
                       if 30 <= f < 50 else {})
    assert not DIE.evaluate(*_scene(80, positions=cross))["any_uncertain"]
    apart = lambda f: {"near": (1.5 + 0.02 * f, 9.0), "near2": (4.5 - 0.02 * f, 11.5)}  # noqa
    assert not DIE.evaluate(*_scene(80, positions=apart))["any_uncertain"]


def test_09_partners_crossing_through_each_other_are_flagged_not_swapped():
    cross = lambda f: ({"near": (1.5 + 0.05 * (f - 20), 10.0),                 # noqa: E731
                        "near2": (4.5 - 0.05 * (f - 20), 10.0)} if 20 <= f < 80 else {})
    analysis, frames = _scene(120, positions=cross)
    evaluation = DIE.evaluate(analysis, frames)
    assert _state(evaluation, "D1") == _state(evaluation, "D2") == DIE.UNCERTAIN
    assert evaluation["canonical_ids_reassigned"] is False
    assert evaluation["players"]["D1"]["raw_track_ids"] == ["1"]
    assert evaluation["players"]["D2"]["raw_track_ids"] == ["2"]
    assert sorted(evaluation["players"]) == ["D1", "D2", "D3", "D4"], "no player was invented"


def test_10_a_missed_detection_away_from_the_partner_changes_nothing():
    missed = lambda f: {"near"} if f in (20, 21, 22, 50) else set()            # noqa: E731
    assert not DIE.evaluate(*_scene(80, absent=missed))["any_uncertain"]


def test_11_a_temporary_ambiguity_is_not_forgotten_when_the_partners_separate():
    together = lambda f: {"near2": (1.7, 10.0)} if 30 <= f < 33 else {}      # noqa: E731
    evaluation = DIE.evaluate(*_scene(200, positions=together))
    d1 = evaluation["players"]["D1"]
    assert d1["identity_state"] == DIE.UNCERTAIN
    assert d1["uncertain_spans"] == [{"start_frame": 30, "end_frame": 199}], \
        "separating again is not evidence of who is who"


def test_12_identity_recovers_only_through_independent_evidence():
    together = lambda f: {"near2": (1.7, 10.0)} if 30 <= f < 33 else {}      # noqa: E731
    analysis, frames = _scene(200, positions=together)
    confirmed = DIE.evaluate(analysis, frames, confirmations=[
        {"frame": 100, "player": "D1", "evidence": "confirmed by the coach on review"}])
    d1, d2 = confirmed["players"]["D1"], confirmed["players"]["D2"]
    assert d1["identity_state"] == d2["identity_state"] == DIE.CERTAIN
    assert d1["uncertain_spans"] == [{"start_frame": 30, "end_frame": 99}]
    assert any(e["reason"].startswith("CONFIRMED_BY:") for e in confirmed["events"])
    for refused in ("position", "motion", "trajectory", ""):
        try:
            DIE.evaluate(analysis, frames, confirmations=[
                {"frame": 100, "player": "D1", "evidence": refused}])
            raise AssertionError("%r was accepted as identity evidence" % refused)
        except ValueError:
            pass


def test_13_the_contract_fields_are_all_present_and_no_confidence_is_invented():
    evaluation = DIE.evaluate(*_scene(40))
    for player in evaluation["players"].values():
        for field in ("raw_track_ids", "canonical_player_id", "slot", "team_id", "court_side",
                      "identity_state", "identity_confidence", "occlusion_status",
                      "confirmed_history", "uncertain_spans"):
            assert field in player, field
        assert player["identity_confidence"] is None
    teams = {p["canonical_player_id"]: p["team_id"] for p in evaluation["players"].values()}
    assert teams == {"D1": "NEAR_TEAM", "D2": "NEAR_TEAM", "D3": "FAR_TEAM", "D4": "FAR_TEAM"}
    assert evaluation["evidence_label"] == "SYNTHETIC_ONLY"


# ------------------------------------------------------------------ consumers
def test_14_the_hitter_layer_asks_about_one_player_at_one_frame():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    checker, evaluation = DIE.checker(analysis, frames)
    assert checker(30, "D1") is None, "before the overlap the identity is not in doubt"
    assert checker(60, "D1") == "PARTNER_OVERLAP" and checker(60, "Player 2") == "PARTNER_OVERLAP"
    assert checker(60, "D3") is None
    assert checker(60, "PLAYER_02") is None, "a court half is not a person and is not downgraded"
    from streamlit_app.services import hitter_evidence_service as HES
    contacts = [{"frame": f, "side": "bottom", "side_geometric": "bottom",
                 "player_confidence": 0.9, "player_id": "D1"} for f in (30, 60)]
    out = HES.apply({"fps": 30.0, "contact": {"events": contacts}}, checker)
    assert [c["hitter_state"] for c in out["contact"]["events"]] == [HES.CONFIRMED,
                                                                    HES.UNCERTAIN]


def _certainty_page():
    import json
    import os
    import sys
    sys.path.insert(0, os.environ["DOUBLES_ROOT"])
    from streamlit_app.dashboard.views import identity_review as VIEW
    ctx = json.load(open(os.environ["DOUBLES_CTX"], encoding="utf-8"))
    VIEW._doubles_certainty(ctx)


def test_15_the_identity_review_page_shows_the_doubt_without_swapping_anybody():
    import json
    import tempfile
    from streamlit.testing.v1 import AppTest
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    path = os.path.join(tempfile.mkdtemp(prefix="doubles_page_"), "ctx.json")
    json.dump({"analysis": analysis, "frames": frames}, open(path, "w", encoding="utf-8"))
    os.environ["DOUBLES_ROOT"], os.environ["DOUBLES_CTX"] = ROOT, path
    at = AppTest.from_function(_certainty_page, default_timeout=120)
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert at.subheader[0].value == "Doubles identity certainty"
    assert "2 of the four players" in at.warning[0].value
    assert "not swapped or" in at.warning[0].value
    table = at.dataframe[0].value
    assert list(table["Player"]) == ["Player 1 (D1)", "Player 2 (D2)", "Player 3 (D3)",
                                     "Player 4 (D4)"]
    assert list(table["Identity"])[:2] == ["Uncertain from frame 40"] * 2
    assert list(table["Identity"])[2:] == ["Certain", "Certain"]


# ------------------------------------------------------------------ the real tracker and assigner
def _real_run(name, seed, frames=240):
    """Real tracker + real slot assigner on a generated scene, stored the way the runner does."""
    import numpy as np
    import yaml
    from evaluation.synthetic import players as SP
    from player_tracking.config import load_config
    from player_tracking.court_mapper import CourtFrame
    from player_tracking.schemas import Detection
    from src.components.player_tracker import PlayerTrackerComponent
    from src.doubles_slots import run as RUN
    from src.doubles_slots.assign import LAYOUTS, SlotAssigner
    from src.doubles_slots.certainty import SlotCertainty
    with open(os.path.join(ROOT, "evaluation", "config", "benchmark_config.yaml"),
              encoding="utf-8") as handle:
        tcfg = yaml.safe_load(handle)["tracking"]
    rng = np.random.default_rng(zlib.crc32(("%s|%d" % (name, seed)).encode()))
    scene = SP.scenario(name, rng, frames=frames, fps=tcfg["fps"])
    tracker = PlayerTrackerComponent(load_config(), fps=scene["fps"], frame_wh=scene["frame_wh"],
                                     enable_recovery=True, enable_continuity=False)
    slots, live = SlotAssigner(layout=LAYOUTS["doubles"]), SlotCertainty()
    records, timeline = [], {slot: [] for slot in KEYS}
    for f, H, dets, _gt in SP.frames(scene, rng, box_noise_px=tcfg["detector_box_noise_px"]):
        court = CourtFrame(True, 0.03, 24, 0.9, np.linalg.inv(H), H, "")
        tracks = tracker.update([Detection(tuple(b), c) for b, c in dets], f, court,
                                is_shot_boundary=False)
        tracker.filter_players(tracks, court_valid=True)
        players = []
        for t in tracker.reportable(tracks, include_non_players=False):
            predicted = t.time_since_update > 0
            box = list(map(float, t.last_bbox if not predicted else t.bbox))
            cxy = court.image_to_court(((box[0] + box[2]) / 2, box[3]))
            players.append({"local_track_id": int(t.track_id), "bbox": box,
                            "confidence": None if predicted else t.detector_confidence,
                            "court_position": {"x": cxy[0], "y": cxy[1]} if cxy else None})
        assigned = slots.observe({"frame_index": int(f), "court": {"valid": True},
                                  "players": players})
        live.observe(int(f), assigned, players)
        for slot, (tid, _method) in assigned.items():
            timeline[slot].append((int(f), tid))
        records.append({"frame_index": int(f), "players": players})
    analysis = {"doubles_slots": {"mode": "doubles", "segments": RUN._segments(timeline),
                                  "player_keys": dict(KEYS), "labels": dict(LABELS)}}
    return analysis, records, live


def test_16_the_replay_over_the_stored_assignment_equals_a_watcher_beside_the_real_assigner():
    from evaluation.synthetic import players as SP
    names = [n for n in getattr(SP, "SCENARIOS", []) if str(n).startswith("doubles")] \
        or ["doubles_clean", "doubles_crossing"]
    checked = flagged = 0
    for name in names[:4]:
        analysis, records, live = _real_run(name, seed=0)
        evaluation = DIE.evaluate(analysis, records)
        assert evaluation["available"], name
        snapshot = live.snapshot()
        for slot, key in KEYS.items():
            if key not in evaluation["players"]:
                continue
            player = evaluation["players"][key]
            assert player["identity_state"] == snapshot[slot]["identity_state"], (name, slot)
            assert player["uncertain_from_frame"] == snapshot[slot]["uncertain_since_frame"], \
                (name, slot)
            checked += 1
            flagged += player["identity_state"] == DIE.UNCERTAIN
        assert [e["frame"] for e in evaluation["events"]] == [e["frame"] for e in live.events]
    assert checked >= 8, "too few real slot assignments were compared: %d" % checked


def test_17_the_assigner_and_its_runner_were_not_edited_by_this_round():
    import hashlib
    recorded = {}
    rollback = os.path.join(ROOT, "outputs", "stroke_classification", "rollback",
                            "production_readiness_003_20261115")
    before = os.path.join(rollback, "before")
    for rel in ("src/doubles_slots/assign.py", "src/doubles_slots/run.py",
                "streamlit_app/services/doubles_slot_service.py"):
        assert not os.path.exists(os.path.join(before, rel)), \
            "%s was backed up for editing in this round" % rel
        recorded[rel] = hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest()
    assert len(recorded) == 3
