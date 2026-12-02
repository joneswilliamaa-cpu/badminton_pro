"""
Canonical player slots and suspected-swap warnings (BADMINTON-PRODUCTION-READINESS-004, D).

Scenes are synthetic doubles rallies replayed through the REAL certainty layer
(`doubles_identity_evidence_service`, round 003) and turned into warnings by
`identity_warning_service`. Checked: exactly four slots in doubles and two in singles, no
duplicate players, no tracker id as an identity, every unresolved swap marked, and nothing
ever swapped or described as corrected. Evidence: SYNTHETIC_ONLY.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import identity_warning_service as IWS       # noqa: E402

KEYS = {"near": "D1", "near2": "D2", "far": "D3", "far2": "D4"}
LABELS = {"near": "Player 1", "near2": "Player 2", "far": "Player 3", "far2": "Player 4"}
HOME = {"near": (1.5, 10.0), "near2": (4.5, 10.0), "far": (1.5, 3.0), "far2": (4.5, 3.0)}
TID = {"near": 1, "near2": 2, "far": 3, "far2": 4}


def _player(tid, xy):
    x, y = xy[0] * 100.0, xy[1] * 50.0
    return {"local_track_id": tid, "bbox": [x - 20.0, y - 80.0, x + 20.0, y],
            "confidence": 0.9, "court_position": {"x": xy[0], "y": xy[1]}}


def _scene(n, positions=None, absent=None, tids=None, keys=None):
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
            else:
                runs.append({"tid": tid, "start_frame": f, "end_frame": f})
        segments[slot] = runs
    analysis = {"session_id": "doubles_w_%d" % id(frames), "fps": 30.0,
                "doubles_slots": {"mode": "doubles", "segments": segments,
                                  "player_keys": dict(keys or KEYS), "labels": dict(LABELS)}}
    return analysis, frames


def _ids(result):
    return [sorted(a["canonical_player_id"] for a in w["affected"]) for w in result["warnings"]]


# ---------------------------------------------------------------- the ten scenes
def test_01_four_distinct_players_give_four_slots_and_no_warning():
    analysis, frames = _scene(80)
    slots = IWS.canonical_slots(analysis)
    assert slots["state"] == "EXACT" and slots["count"] == 4 and slots["mode"] == "doubles"
    assert [s["canonical_player_id"] for s in slots["slots"]] == ["D1", "D2", "D3", "D4"]
    result = IWS.warnings(analysis, frames)
    assert result["available"] and result["warnings"] == [] and IWS.banner(analysis, frames) is None


def test_02_two_partners_crossing_are_a_suspected_unresolved_swap():
    cross = lambda f: ({"near": (1.5 + 0.05 * (f - 20), 10.0),                 # noqa: E731
                        "near2": (4.5 - 0.05 * (f - 20), 10.0)} if 20 <= f < 80 else {})
    analysis, frames = _scene(120, positions=cross)
    result = IWS.warnings(analysis, frames)
    assert result["unresolved"] >= 1 and ["D1", "D2"] in _ids(result)
    w = result["warnings"][0]
    assert w["status"] == IWS.UNRESOLVED and w["identity_unresolved"] is True
    assert w["identity_changed"] is False and result["identity_changed"] is False
    assert w["time_seconds"] == round(w["frame"] / 30.0, 2)


def test_03_same_side_overlap_is_flagged_with_frame_and_evidence():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    result = IWS.warnings(analysis, frames)
    w = result["warnings"][0]
    assert w["frame"] == 40 and w["evidence"] == "PARTNER_OVERLAP"
    assert [a["label"] for a in w["affected"]] == ["Player 1", "Player 2"]


def test_04_opponents_overlapping_are_not_a_swap():
    cross = lambda f: ({"near": (3.0, 6.9), "far": (3.0, 6.5)} if 30 <= f < 50 else {})  # noqa
    analysis, frames = _scene(80, positions=cross)
    assert IWS.warnings(analysis, frames)["warnings"] == []


def test_05_a_tracker_id_change_beside_the_partner_is_flagged_and_ids_stay_evidence():
    gone = lambda f: {"far2"} if 30 <= f < 60 else set()                       # noqa: E731
    new_id = lambda f: {"far2": 9} if f >= 60 else {}                          # noqa: E731
    beside = lambda f: {"far2": (2.8, 3.0)} if f >= 60 else {}                 # noqa: E731
    analysis, frames = _scene(100, positions=beside, absent=gone, tids=new_id)
    result = IWS.warnings(analysis, frames)
    assert any("D4" in ids for ids in _ids(result))
    slots = IWS.canonical_slots(analysis)
    d4 = next(s for s in slots["slots"] if s["canonical_player_id"] == "D4")
    assert d4["raw_track_ids"] == ["4", "9"] and d4["raw_track_ids_are_evidence_only"]
    assert slots["count"] == 4, "a new tracker id never becomes a fifth player"


def test_06_missing_detections_away_from_the_partner_are_not_a_swap():
    gone = lambda f: {"far"} if 20 <= f < 40 else set()                        # noqa: E731
    analysis, frames = _scene(80, absent=gone)
    assert IWS.warnings(analysis, frames)["warnings"] == []


def test_07_a_re_entry_far_from_the_partner_is_not_a_swap():
    gone = lambda f: {"near2"} if 30 <= f < 60 else set()                      # noqa: E731
    analysis, frames = _scene(100, absent=gone)
    assert IWS.warnings(analysis, frames)["warnings"] == []


def test_08_doubles_to_singles_gives_two_slots_and_no_doubles_warning():
    singles = {"session_id": "s", "player_identity_summary": {"match_mode": "singles"},
               "players": [{"player_id": "S1"}, {"player_id": "S2"}]}
    slots = IWS.canonical_slots(singles)
    assert slots["mode"] == "singles" and slots["expected"] == 2 and slots["state"] == "EXACT"
    result = IWS.warnings(singles, [{"frame_index": 0, "players": []}])
    assert result["available"] is False and result["warnings"] == []
    three = dict(singles, players=singles["players"] + [{"player_id": "S3"}])
    assert IWS.canonical_slots(three)["state"] == IWS.SLOT_COUNT_MISMATCH


def test_09_duplicate_or_missing_slots_are_a_mismatch_not_a_card():
    dup = dict(KEYS, near2="D1")
    analysis, _frames = _scene(10, keys=dup)
    slots = IWS.canonical_slots(analysis)
    assert slots["state"] == IWS.SLOT_COUNT_MISMATCH and slots["duplicates"] == ["D1"]
    three = {k: v for k, v in KEYS.items() if k != "far2"}
    analysis, _frames = _scene(10, keys=three)
    assert IWS.canonical_slots(analysis)["state"] == IWS.SLOT_COUNT_MISMATCH


def test_10_an_unresolved_swap_stays_marked_until_a_person_confirms():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    assert IWS.banner(analysis, frames).startswith("⚠️ 1 suspected identity swap unresolved")
    confirmed = IWS.warnings(analysis, frames, confirmations=[
        {"frame": 60, "player": "D1", "evidence": "coach"},
        {"frame": 60, "player": "D2", "evidence": "coach"}])
    assert confirmed["unresolved"] == 0
    assert confirmed["warnings"][0]["status"] == IWS.CONFIRMED_BY_PERSON


# ---------------------------------------------------------------- wording and surfaces
def test_11_a_warning_is_never_described_as_a_correction():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    for w in IWS.warnings(analysis, frames)["warnings"]:
        text = IWS.sentence(w).lower()
        assert "suspected" in text and "were not changed" in text
        for banned in ("corrected to", "swapped to", "reassigned", "fixed"):
            assert banned not in text


def _page(kind):
    import json as _json
    import os as _os
    import sys as _sys
    _sys.path.insert(0, _os.environ["IW_ROOT"])
    ctx = _json.load(open(_os.environ["IW_CTX"], encoding="utf-8"))
    from streamlit_app.dashboard.components import identity_warnings as IW
    IW.show(ctx, detail=True)


def test_12_the_shared_component_marks_every_unresolved_swap():
    from streamlit.testing.v1 import AppTest
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    path = os.path.join(tempfile.mkdtemp(prefix="iw_page_"), "ctx.json")
    json.dump({"analysis": analysis, "frames": frames}, open(path, "w", encoding="utf-8"))
    os.environ["IW_ROOT"], os.environ["IW_CTX"] = ROOT, path
    at = AppTest.from_function(_page, args=("players",), default_timeout=120)
    at.run()
    assert not at.exception, [str(e.value) for e in at.exception]
    assert "1 suspected identity swap unresolved" in at.warning[0].value
    lines = " ".join(m.value for m in at.markdown)
    assert "Suspected identity swap between Player 1 and Player 2" in lines


def test_13_the_warning_appears_where_the_owner_kept_it():
    """Decisions 1b and 1f rejected (round 006, P09): Players and Overview no longer draw the
    warning. The diagnostics page and the rally timeline still do."""
    views = os.path.join(ROOT, "streamlit_app", "dashboard", "views")
    for name, needle in (("identity_review.py", "IW.show(ctx, detail=True)"),
                         ("rallies.py", "IWS.in_window(")):
        assert needle in open(os.path.join(views, name), encoding="utf-8").read(), name
    for name in ("players.py", "overview.py"):
        assert "IW.show(" not in open(os.path.join(views, name), encoding="utf-8").read(), name


def test_14_the_coach_context_carries_the_warnings():
    from streamlit_app.services.ai_coach import canonical_context as CC
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    context = CC.build({"analysis": analysis, "frames": frames, "bundles": []})
    block = context["doubles_identity"]
    assert block["unresolved_swaps"] == 1 and block["identity_changed"] is False
    assert block["canonical_slot_count"] == 4 and block["canonical_slot_state"] == "EXACT"
    assert block["suspected_swaps"][0]["evidence"] == "PARTNER_OVERLAP"


def test_15_the_rally_window_keeps_an_unresolved_swap_in_force():
    together = lambda f: {"near2": (1.7, 10.0)} if 40 <= f < 50 else {}      # noqa: E731
    analysis, frames = _scene(100, positions=together)
    result = IWS.warnings(analysis, frames)
    assert IWS.in_window(result, 0, 30) == []
    assert len(IWS.in_window(result, 45, 90)) == 1 and len(IWS.in_window(result, 80, 99)) == 1
    assert IWS.in_window(result, 0, None) == []
