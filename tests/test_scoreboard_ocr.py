"""
Scoreboard OCR (src/scoreboard) and the match pages' data (match_visuals_service).

    python tests/test_scoreboard_ocr.py      (or pytest)

GENERATED FOOTAGE ONLY: scoreboards drawn by src/scoreboard/synthetic.py with known scores, read
through stand-in readers; every record goes to a temporary folder. No real video is opened.
"""
from __future__ import annotations

import json
import os
import random
import sys
import tempfile
import types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import cv2                                                                 # noqa: E402

from src.scoreboard import ocr as OCR                                      # noqa: E402
from src.scoreboard import score_state as SS                               # noqa: E402
from src.scoreboard import store as SB                                     # noqa: E402
from src.scoreboard import synthetic as SYN                                # noqa: E402
from streamlit_app.services import match_visuals_service as MV              # noqa: E402

_PASSED, _FAILED = [], []
FONT_TPL = OCR.font_templates()


def _boards(font, n, seed, **style):
    rng = random.Random(seed)
    for i in range(n):
        k = rng.randint(1, 3)
        top = [rng.randint(0, 30) for _ in range(k)]
        bot = [rng.randint(0, 30) for _ in range(k)]
        img, cal = SYN.frame(top, bot, font=font, seed=seed * 1000 + i, **style)
        yield img, cal, top, bot


def _score(tpl, font, n=120, seed=1, **style):
    out = {"ok": 0, "wrong": 0, OCR.UNCERTAIN: 0, OCR.UNREADABLE: 0}
    for img, cal, top, bot in _boards(font, n, seed, **style):
        r = OCR.read_frame(img, cal, tpl)
        if r["state"] == OCR.READ:
            got = (r["rows"]["top"]["numbers"], r["rows"]["bot"]["numbers"])
            out["ok" if got == (top, bot) else "wrong"] += 1
        else:
            out[r["state"]] += 1
    return out


# =========================================================================== reading
def test_01_known_frames_are_read_and_no_reading_is_confidently_wrong():
    hard = (("clean", {}), ("noisy", dict(noise=10, blur=3, jpeg=60)),
            ("small", dict(digit_scale=0.7, noise=6, jpeg=70)))
    for font in (cv2.FONT_HERSHEY_SIMPLEX, cv2.FONT_HERSHEY_DUPLEX, cv2.FONT_HERSHEY_TRIPLEX):
        for name, style in hard:
            got = _score(FONT_TPL, font, **style)
            assert got["wrong"] == 0, (font, name, got)          # flagged, never accepted wrong
        assert _score(FONT_TPL, font)["ok"] >= 0.6 * 120, font   # clean boards mostly read


def test_02_templates_from_labelled_frames_read_this_boards_digits():
    """The owner's labelled frames (a different set of frames from the test frames)."""
    for font, style, floor in ((cv2.FONT_HERSHEY_DUPLEX, dict(digit_scale=0.7, noise=6, jpeg=70),
                                0.9),
                               (cv2.FONT_HERSHEY_TRIPLEX, dict(noise=10, blur=3, jpeg=60), 0.8)):
        labelled = [(img, {"top": top, "bot": bot}) for img, _, top, bot in
                    _boards(font, 30, 7, **style)]
        cal = next(_boards(font, 1, 7, **style))[1]
        own = OCR.harvest_templates(labelled, cal)
        assert own["rows_used"] >= 50 and not own["missing"], own["rows_used"]
        got = _score(own, font, **style)
        assert got["wrong"] == 0 and got["ok"] >= floor * 120, (font, got)
        assert got["ok"] > _score(FONT_TPL, font, **style)["ok"], "harvest must help"


def test_03_damaged_and_hidden_digits_are_not_read():
    img, cal = SYN.frame([21, 7], [19, 9], corrupt="smear")
    assert OCR.read_frame(img, cal, FONT_TPL)["state"] != OCR.READ
    img, cal = SYN.frame([21, 7], [19, 9], corrupt="cover")
    r = OCR.read_frame(img, cal, FONT_TPL)
    assert r["state"] == OCR.UNREADABLE and "CELL_COUNT_MISMATCH" in r["reasons"], r
    img, cal = SYN.frame([3], [4], visible=False)
    assert OCR.read_frame(img, cal, FONT_TPL)["state"] == OCR.UNREADABLE
    # a box outside the frame is said so; every reading carries its confidence and margin
    bad = json.loads(json.dumps(cal))
    bad["rows"]["top"] = [5000, 10, 50, 20]
    assert OCR.read_frame(img, bad, FONT_TPL)["reasons"] == ["ROW_OUT_OF_FRAME:top"]
    img, cal = SYN.frame([5], [11])
    r = OCR.read_frame(img, cal, FONT_TPL)
    assert r["state"] == OCR.READ and r["confidence"] >= OCR.ACCEPT_SCORE
    assert all("score" in d and "margin" in d for row in r["rows"].values()
               for num in row["digits"] for d in num)


def test_04_calibration_is_validated_and_scales_with_the_frame():
    assert OCR.validate_calibration({"schema": "x"})
    img, cal = SYN.frame([12], [8])
    assert OCR.validate_calibration(cal) == []
    for bad in ({"rows": {"top": [0, 0, 0, 5], "bot": [0, 0, 5, 5]}},
                {"frame_size": [0, 720]}, {"polarity": "sideways"},
                {"initial_ends": {"top": "near", "bot": "near"}}):
        assert OCR.validate_calibration({**cal, **bad}), bad
    half = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2))
    r = OCR.read_frame(half, cal, FONT_TPL)              # boxes drawn on 1280x720, frame 640x360
    assert r["state"] in (OCR.READ, OCR.UNCERTAIN) and r["rows"]["top"]["numbers"] == [12], r


# ===================================================================== score logic
def _reading(frame, t, top, bot, state=OCR.READ):
    return {"frame": frame, "timestamp": t, "state": state,
            "rows": {"top": {"numbers": list(top)}, "bot": {"numbers": list(bot)}}}


def test_05_a_single_misread_never_becomes_a_score():
    rows = ("top", "bot")
    rs = [_reading(0, 0.0, [0], [0]), _reading(1, 1.0, [0], [0]),
          _reading(2, 2.0, [8], [0]),                                  # one-frame misread
          _reading(3, 3.0, [1], [0]), _reading(4, 4.0, [1], [0], OCR.UNCERTAIN),
          _reading(5, 5.0, [1], [0])]
    states = SS.accept(rs, rows)
    assert [s["key"] for s in states] == [((0,), (0,)), ((1,), (0,))], states
    assert states[1]["frame"] == 3 and states[1]["confirmed_by"] == [3, 5]
    # samples further apart than MAX_GAP_S do not confirm each other
    far = [_reading(0, 0.0, [2], [2]), _reading(1, 0.0 + SS.MAX_GAP_S + 1, [2], [2])]
    assert SS.accept(far, rows) == []


def test_06_points_jumps_and_corrections():
    rows = ("top", "bot")

    def st(f, top, bot):
        return {"frame": f, "timestamp": float(f), "key": (tuple(top), tuple(bot)),
                "cells": len(top), "confirmed_by": [f]}
    evs = SS.events([st(0, [3], [4]), st(1, [4], [4]), st(2, [4], [5]), st(3, [6], [5]),
                     st(4, [5], [5])], rows)
    assert [e["kind"] for e in evs] == [SS.POINT, SS.POINT, SS.SCORE_JUMP,
                                        SS.SCORE_CORRECTION]
    assert [e.get("winner") for e in evs[:2]] == ["top", "bot"]
    assert [w["winner"] for w in SS.rally_winners(evs)] == ["top", "bot"], "flags never count"


def test_07_game_ends_with_and_without_game_cells():
    rows = ("top", "bot")

    def st(f, top, bot):
        return {"frame": f, "timestamp": float(f), "key": (tuple(top), tuple(bot)),
                "cells": len(top), "confirmed_by": [f]}
    kept = SS.events([st(0, [20], [19]), st(1, [21, 0], [19, 0])], rows)
    assert kept[0]["kind"] == SS.GAME_END and kept[0]["final"] == [21, 19]
    assert kept[0]["last_rally_winner"] == "top" and kept[0]["game_winner"] == "top"
    straight = SS.events([st(0, [29], [28]), st(1, [30, 0], [28, 1])], rows)
    assert [e["kind"] for e in straight] == [SS.GAME_END, SS.POINT]
    assert straight[1]["winner"] == "bot" and straight[1]["game_no"] == 2
    reset = SS.events([st(0, [21], [15]), st(1, [0], [0]), st(2, [1], [0])], rows)
    assert [e["kind"] for e in reset] == [SS.GAME_END, SS.POINT]
    assert reset[0]["cells_kept"] is False and reset[1]["game_no"] == 2
    early = SS.events([st(0, [12], [10]), st(1, [0], [0])], rows)
    assert early[0]["kind"] == SS.INCONSISTENT
    unfinished = SS.events([st(0, [15], [10]), st(1, [16, 0], [10, 0])], rows)
    assert unfinished[0]["flag"] == "FINAL_SCORE_NOT_A_FINISHED_GAME"
    assert SS.game_over(21, 19) and SS.game_over(30, 29) and not SS.game_over(21, 20)
    assert SS.game_over(22, 20) and not SS.game_over(29, 28)


def _match_doc(seed=3, initial=True, **kw):
    pts = SYN.match(seed=seed, p_top=0.55)
    items = SYN.match_frames(pts, frames_per_rally=6, update_lag=2, replay_every=7,
                             glitch_every=5)
    cal = dict(items[0]["calibration"])
    if initial:
        cal["initial_ends"] = {"top": "near", "bot": "far"}
    other = SYN.match_frames(SYN.match(seed=seed + 100), frames_per_rally=6)[::15]
    tpl = OCR.harvest_templates([(it["image"], {"top": list(it["truth"][0]),
                                                "bot": list(it["truth"][1])})
                                 for it in other if it["truth"]], cal, base=FONT_TPL)
    fps = 5.0
    calls = []

    class Reader:
        def __init__(self, path, start_sec=0.0, seconds=0.0, stride=1):
            self.fps, self.start, self.seconds, self.stride = fps, start_sec, seconds, stride
            self.cap = types.SimpleNamespace(release=lambda: None)
            calls.append(start_sec)

        def __iter__(self):
            first = int(round(self.start * fps))
            for i in range(first, len(items), self.stride):
                if kw.get("stop_at") is not None and i >= kw["stop_at"]:
                    raise KeyboardInterrupt
                yield types.SimpleNamespace(index=i, timestamp=i / fps, image=items[i]["image"])
    an = {"session_id": "synthetic_match", "video": "generated.mp4",
          "session_entry": {"metadata": {"start": 0.0, "seconds": 0.0}}}
    return pts, items, cal, tpl, Reader, an, calls


def test_08_a_whole_match_gives_every_winner_every_game_and_the_ends():
    pts, items, cal, tpl, Reader, an, _ = _match_doc()
    with tempfile.TemporaryDirectory() as d:
        doc = SB.run(an, cal, tpl, step_s=0.2, reader_factory=Reader, cache_dir=d)
    assert [w["winner"] for w in doc["rally_winners"]] == [p["winner"] for p in pts]
    truth = [(p["top"], p["bot"]) for p in pts if SS.game_over(p["top"], p["bot"])]
    assert [tuple(g["score"]) for g in doc["games"]["completed"]] == truth
    assert all(g["valid_by_rules"] for g in doc["games"]["completed"])
    won = {"top": sum(a > b for a, b in truth), "bot": sum(b > a for a, b in truth)}
    assert doc["games"]["games_won"] == won
    assert doc["games"]["match_winner"] == ("top" if won["top"] == 2 else "bot")
    reasons = [c["reason"] for c in doc["ends"]["changes"]]
    assert reasons[:len(truth) - 1] == ["END_OF_GAME_%d" % i for i in range(1, len(truth))]
    if len(truth) == 3:
        assert reasons[-1] == "DECIDING_GAME_REACHED_11"
        mid = doc["ends"]["changes"][-1]
        assert mid["ends_after"] == {"top": "far", "bot": "near"}       # swapped twice, then once
    assert doc["readings"].get(OCR.UNCERTAIN, 0) + doc["readings"].get(OCR.UNREADABLE, 0) > 0
    assert doc["flagged_events"] == [] and doc["schema"] == SB.SCHEMA


def test_09_ends_without_a_calibrated_start_are_relative():
    pts, items, cal, tpl, Reader, an, _ = _match_doc(initial=False)
    with tempfile.TemporaryDirectory() as d:
        doc = SB.run(an, cal, tpl, step_s=0.2, reader_factory=Reader, cache_dir=d)
    assert doc["ends"]["absolute"] is False and doc["ends"]["note"]
    assert doc["ends"]["changes"][0]["ends_after"] == {"top": "swapped", "bot": "swapped"}


def test_10_an_interrupted_run_resumes_and_a_new_calibration_starts_afresh():
    pts, items, cal, tpl, Reader, an, calls = _match_doc(stop_at=300)
    with tempfile.TemporaryDirectory() as d:
        try:
            SB.run(an, cal, tpl, step_s=0.2, reader_factory=Reader, cache_dir=d)
            raise AssertionError("the stand-in reader should have stopped the run")
        except KeyboardInterrupt:
            pass
        folder = [os.path.join(dp) for dp, dn, fn in os.walk(d) if "readings.jsonl" in fn][0]
        partial = len(open(os.path.join(folder, "readings.jsonl")).read().splitlines())
        assert partial == 300
        _, _, _, _, Full, _, calls2 = _match_doc()
        doc = SB.run(an, cal, tpl, step_s=0.2, reader_factory=Full, cache_dir=d)
        assert doc["resumed"] and doc["complete"] and calls2[-1] > 0, calls2
        assert doc["readings"]["total"] == len(items)
        assert [w["winner"] for w in doc["rally_winners"]] == [p["winner"] for p in pts]
        assert SB.load("synthetic_match", d)["cache_key"] == doc["cache_key"]
        moved = json.loads(json.dumps(cal))
        moved["rows"]["top"][0] += 1
        fresh = SB.run(an, moved, tpl, step_s=0.2, reader_factory=Full, cache_dir=d)
        assert fresh["cache_key"] != doc["cache_key"] and not fresh["resumed"]


# ===================================================================== page data
def test_11_points_align_to_rallies_and_state_what_is_unsupported():
    pts, items, cal, tpl, Reader, an, _ = _match_doc()
    with tempfile.TemporaryDirectory() as d:
        doc = SB.run(an, cal, tpl, step_s=0.2, reader_factory=Reader, cache_dir=d)
    fps, per = 5.0, 6
    rallies = [{"rally_ref": "R%03d" % i, "start_s": (i * per + 1) / fps,
                "end_s": (i * per + 1.5) / fps, "duration_s": (3.0 if i % 2 else 12.0)}
               for i in range(len(pts))]
    data = MV.points(doc, rallies)
    assert data["available"] and data["aligned_rallies"] == len(pts)
    assert sum(data["points_won"].values()) == len(pts)
    first = data["rally_winners"][0]
    assert first["rally_ref"] == "R000" and first["board_lag_s"] >= 0
    assert all(w["timestamp"] >= w["rally_end_s"] for w in data["rally_winners"])
    played = sum(v["played"] for v in data["rally_length"]["top"].values())
    assert played == len(pts)
    for key in ("winners_and_errors_by_shot", "serve_and_receive"):
        assert data[key]["state"] == MV.UNSUPPORTED and data[key]["reason"]
    assert MV.points(None, rallies)["available"] is False
    assert MV.score_line(doc).count("-") == len(doc["games"]["completed"])
    csv_text = MV.points_csv(data)
    assert len(csv_text.strip().splitlines()) == len(pts) + 1


def test_12_court_film_patterns_and_lab_contracts():
    frames = []
    for i in range(50):
        frames.append({"frame_index": 100 + i, "timestamp_seconds": (100 + i) / 25.0,
                       "players": [{"local_track_id": 1, "court_position": {"x": 1.0 + i * 0.02,
                                                                             "y": 2.0}},
                                   {"local_track_id": 2, "court_position": {"x": 3.0, "y": 11.0}},
                                   {"local_track_id": 3, "court_position": {"x": 30.0, "y": 2.0}},
                                   {"local_track_id": 4, "is_player": False,
                                    "court_position": {"x": 2.0, "y": 2.0}}],
                       "court": {"valid": True}, "shuttle": None})
    court = MV.court(frames)
    assert set(court["players"]) == {"track_1", "track_2"}, "off-court and non-players excluded"
    assert court["players"]["track_1"]["distance_m"] == round(49 * 0.02, 1)
    assert court["landing_map"]["state"] == MV.UNSUPPORTED
    assert MV.fps_of(frames) == 25.0
    rallies = [{"rally_ref": "R001", "start_s": 4.0, "end_s": 5.0, "duration_s": 1.0}]
    events = [{"frame_id": 110, "timestamp_seconds": 4.4, "player_id": "P1", "stroke": "Smash",
               "stroke_confidence": 0.7, "rally_id": "R001"},
              {"frame_id": 115, "timestamp_seconds": 4.6, "player_id": "P2", "stroke": "Lift",
               "stroke_confidence": 0.6, "rally_id": "R001"},
              {"frame_id": 140, "timestamp_seconds": 5.6, "player_id": "P1",
               "stroke": "Unknown", "rally_id": None}]
    film = MV.film(rallies, [], events, 25.0)
    r = film["rallies"][0]
    assert r["start_frame"] == 100 and r["end_frame"] == 125, "one clock: seconds x fps"
    assert [s["stroke"] for s in r["shots"]] == ["Smash", "Lift"]
    pat = MV.patterns(events)
    assert pat["available"] and pat["basis"] == MV.NOT_VALIDATED
    i, j = pat["labels"].index("Smash"), pat["labels"].index("Lift")
    assert pat["response_matrix"][i][j] == 1 and pat["openings"][0]["first"] == "Smash"
    assert MV.patterns([{"stroke": "Unknown", "rally_id": "R1"}])["available"] is False
    lab = MV.lab({"stage_timing": {"pose": 16.0}}, frames, None)
    assert lab["frames"] == 50 and lab["distinct_tracks"] == 4
    assert lab["accuracy"]["state"] == MV.UNSUPPORTED and lab["ocr"] is None


def test_13_align_takes_the_latest_rally_that_ended_before_the_board_changed():
    winners = [{"timestamp": 10.0, "winner": "top", "game_no": 1, "score_after": [1, 0],
                "frame": 1}, {"timestamp": 30.0, "winner": "bot", "game_no": 1,
                              "score_after": [1, 1], "frame": 2}]
    rallies = [{"rally_ref": "R1", "start_s": 1, "end_s": 5}, {"rally_ref": "R2", "start_s": 6,
                                                               "end_s": 8},
               {"rally_ref": "R3", "start_s": 20, "end_s": 25}]
    got = SS.align_rallies(winners, rallies)
    assert [g["rally_ref"] for g in got] == ["R2", "R3"]
    assert SS.align_rallies(winners[:1], [{"rally_ref": "R9", "start_s": 11, "end_s": 12}]
                            )[0]["rally_ref"] is None


# =========================================================================== pages
_PAGE = '''
import streamlit as st
from streamlit_app.dashboard.views import {module} as V
V.render(st.session_state["ctx"])
'''


def test_14_the_pages_render_the_match_from_the_stored_record():
    from streamlit.testing.v1 import AppTest
    pts, items, cal, tpl, Reader, an, _ = _match_doc()
    with tempfile.TemporaryDirectory() as d:
        saved = SB.CACHE_DIR
        SB.CACHE_DIR = d
        try:
            cal["row_labels"] = {"top": "Player A", "bot": "Player B"}
            SB.run(an, cal, tpl, step_s=0.2, reader_factory=Reader)
            ctx = {"analysis": an, "frames": [], "labels": {}, "player_labels": {}}
            for module, must in (("points", "Match winner"), ("ai_lab", None)):
                at = AppTest.from_string(_PAGE.format(module=module), default_timeout=120)
                at.session_state["ctx"] = ctx
                at.run()
                assert not at.exception, (module, at.exception)
                if must:
                    assert any(must in m.value for m in at.markdown), module
            at = AppTest.from_string(_PAGE.format(module="points"), default_timeout=120)
            at.session_state["ctx"] = ctx
            at.run()
            assert len(at.get("plotly_chart")) == 3, "one score worm per game"
            assert any("Player A" in m.value for m in at.markdown)
        finally:
            SB.CACHE_DIR = saved


def test_15_nothing_here_writes_outside_its_folder_or_names_the_coach_dashboard_switches():
    srcs = [os.path.join(ROOT, "src", "scoreboard", f) for f in os.listdir(
        os.path.join(ROOT, "src", "scoreboard")) if f.endswith(".py")]
    srcs.append(os.path.join(ROOT, "streamlit_app", "services", "match_visuals_service.py"))
    for p in srcs:
        text = open(p, encoding="utf-8").read()
        for word in ("production_flags", "contact_trajectory_layers", "set_process_use",
                     "register_synthetic", "courtside_viz", "ultralytics"):
            assert word not in text, (p, word)
    assert SB.CACHE_DIR.endswith(os.path.join("outputs", "scoreboard"))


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
