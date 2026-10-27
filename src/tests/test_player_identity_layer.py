"""
The PERSISTENT PLAYER IDENTITY layer (src/identity/player_identity.py). No GPU.

The 20 regression cases of the brief, on synthetic tracks whose truth is known by
construction, plus the contracts around them (config, scene cuts, the downstream event
contract, analytics aggregation, the dashboard read side) and one end-to-end check on a real
held-out clip. Nothing here relaxes an existing test; every change it guards is additive.
"""
from __future__ import annotations

import copy
import json
import math
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from _runner import main                                           # noqa: E402

FPS = 30.0
KIT = {"A": np.array([1, 0, 0, 0], float), "B": np.array([0, 1, 0, 0], float),
       "C": np.array([0, 0, 1, 0], float), "D": np.array([0, 0, 0, 1], float)}


# ======================================================================= synthetic world
def box_at(x, y):
    """A deterministic court(x, y) -> image box. Near court (large y) is lower and bigger."""
    h = 60 + 8 * y
    cx = 200 + 120 * x
    foot = 100 + 40 * y
    return [cx - h / 4, foot - h, cx + h / 4, foot]


class World:
    """Frames of synthetic players: track id, court (x, y), kit, flags."""

    def __init__(self, n_frames):
        self.n = n_frames
        self.rows = {f: [] for f in range(n_frames)}
        self.bounds, self.dissolves = set(), set()
        self.court_valid = {f: True for f in range(n_frames)}

    def walk(self, tid, f0, f1, p0, p1, kit="A", is_player=True, real=True, kit_after=None,
             switch_at=None):
        for f in range(f0, f1 + 1):
            a = (f - f0) / max(1, f1 - f0)
            x, y = p0[0] + a * (p1[0] - p0[0]), p0[1] + a * (p1[1] - p0[1])
            k = kit_after if (switch_at is not None and f >= switch_at) else kit
            self.rows[f].append({"track_id": tid, "x": x, "y": y, "kit": k,
                                 "is_player": is_player, "real": real})
        return self

    def still(self, tid, f0, f1, p, **kw):
        return self.walk(tid, f0, f1, p, p, **kw)

    def manager(self, cfg=None, appearance=True, mode=None):
        base = {"appearance": appearance, "purity": {"detect_scene_cuts_in_pixels": False}}
        if cfg:
            for k, v in cfg.items():
                base[k] = ({**base.get(k, {}), **v} if isinstance(v, dict) else v)
        m = PI.PlayerIdentityManager(base, video_id="synthetic", fps=FPS, match_mode=mode)
        for f in range(self.n):
            players = [{"track_id": r["track_id"], "bbox": box_at(r["x"], r["y"]),
                        "confidence": 0.9, "real": r["real"], "is_player": r["is_player"],
                        "court_position": (r["x"], r["y"])} for r in self.rows[f]]
            m.ingest_frame(f, f / FPS, players, self.court_valid[f], None, None,
                           f in self.bounds, f in self.dissolves)
        if appearance:
            emb = {}
            for f in range(self.n):
                for r in self.rows[f]:
                    if r["real"] and f % 6 == 0:
                        emb[(f, r["track_id"])] = KIT[r["kit"]] + 0.01
            m.attach_appearance(emb)
        return m


def pid_of(doc, track, frame):
    return PI.Resolution(doc).player_id(track, frame, participants_only=False)


def entry(doc, track, frame):
    return PI.Resolution(doc).entry(track, frame)


# ======================================================================= the 20 cases
def test_01_track_id_is_never_player_id():
    w = World(200).walk(7, 0, 199, (1, 10), (2, 11))
    doc = w.manager().finalize()
    pid = pid_of(doc, 7, 100)
    assert pid is not None and pid.startswith("P") and pid != "7" and pid != 7
    assert all(m["track_id"] == 7 and m["player_id"] != m["track_id"] for m in doc["track_map"])
    assert "track_id is never a player_id" in doc["contract"]


def test_02_tracklet_stitching_T7_T13_T21_become_one_player():
    w = World(400)
    w.walk(7, 0, 120, (1.0, 10.0), (2.0, 10.5))
    w.walk(13, 126, 250, (2.05, 10.5), (3.0, 11.0))
    w.walk(21, 256, 399, (3.05, 11.0), (2.0, 12.0))
    doc = w.manager().finalize()
    ids = {pid_of(doc, 7, 60), pid_of(doc, 13, 200), pid_of(doc, 21, 300)}
    assert len(ids) == 1 and None not in ids, ids
    p = PI.Resolution(doc).players[ids.pop()]
    assert p["track_ids"] == [7, 13, 21] and p["reassociation_count"] == 2


def test_03_player_initialization_needs_multi_frame_evidence():
    w = World(300)
    w.walk(1, 0, 7, (1, 10), (1.05, 10))                   # 8 frames
    w.walk(3, 0, 15, (5, 11), (5.1, 11), kit="C")          # 16 frames
    w.walk(2, 100, 299, (4, 3), (4.5, 3.2), kit="B")       # 200 frames
    doc = w.manager().finalize()
    res = PI.Resolution(doc)
    tiny = entry(doc, 1, 5)
    assert tiny["tracklet_class"] == PI.TRACK_CANDIDATE and tiny["player_id"] is None
    short = entry(doc, 3, 5)
    assert short["tracklet_class"] == PI.PLAYER_CANDIDATE
    assert res.player_id(3, 5) is None, "a 0.5 s track must not become a match participant"
    assert res.player_id(2, 200) is not None              # 200 frames -> a participant


def test_04_court_coordinate_association_picks_the_nearer_identity():
    w = World(300)
    w.walk(1, 0, 150, (1.0, 11.0), (1.0, 11.0))
    w.walk(2, 0, 150, (5.0, 11.0), (5.0, 11.0), kit="B")
    w.walk(3, 155, 299, (1.1, 11.0), (1.2, 11.2))        # continues player 1
    doc = w.manager().finalize()
    assert pid_of(doc, 3, 200) == pid_of(doc, 1, 100) != pid_of(doc, 2, 100)


def test_05_detector_dropout_predicted_frames_then_reborn():
    w = World(300)
    w.walk(1, 0, 120, (2, 10), (2.5, 10))
    w.walk(1, 121, 135, (2.5, 10), (2.6, 10), real=False)  # Kalman coast
    w.walk(4, 140, 299, (2.65, 10), (3, 10.5))
    doc = w.manager().finalize()
    assert pid_of(doc, 4, 200) == pid_of(doc, 1, 60)


def test_06_occlusion_edges_are_not_evidence():
    w = World(300)
    w.still(1, 0, 150, (2.0, 10.0))
    w.walk(1, 151, 189, (2.0, 10.0), (3.45, 10.5))        # walks behind player 2 ...
    w.still(1, 190, 200, (3.5, 10.55))                    # ... and dies hidden there
    w.still(2, 0, 299, (3.5, 10.6), kit="B")              # in front, slightly larger box
    doc = w.manager().finalize()
    tail = entry(doc, 1, 200)
    assert tail["split_reason"] == "OCCLUDED_TAIL" and tail["player_id"] is None
    assert tail["identity_state"] == PI.IDENTITY_UNCERTAIN


def test_07_player_crossing_never_merges_the_wrong_players():
    w = World(400)
    w.walk(1, 0, 150, (1.0, 10.0), (2.4, 10.0))           # A moving right
    w.walk(2, 0, 150, (4.0, 10.2), (2.6, 10.2))           # B moving left, same kit
    w.walk(3, 156, 399, (2.8, 10.0), (4.0, 10.0))         # A continues right
    w.walk(4, 156, 399, (2.2, 10.2), (1.0, 10.2))         # B continues left
    doc = w.manager().finalize()
    a, b = pid_of(doc, 1, 50), pid_of(doc, 2, 50)
    for tid, truth in ((3, a), (4, b)):
        got = pid_of(doc, tid, 300)
        assert got in (truth, None) or entry(doc, tid, 300)["identity_state"] in (
            PI.IDENTITY_UNCERTAIN, PI.IDENTITY_CONFLICT), (tid, got, truth)
        assert got != (b if truth == a else a), "crossing merged the wrong players"


def test_08_singles():
    w = World(300).walk(1, 0, 299, (3, 11), (2, 12)).walk(2, 0, 299, (3, 2), (4, 2), kit="B")
    doc = w.manager().finalize()
    assert doc["match_mode"]["inferred"] == PI.SINGLES
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    assert doc["player_count"]["participants"] == 2


def test_09_doubles():
    w = World(300)
    for tid, (x, y), k in ((1, (1.5, 11), "A"), (2, (4.5, 11), "A"), (3, (1.5, 2), "B"),
                           (4, (4.5, 2), "B")):
        w.still(tid, 0, 299, (x, y), kit=k)
    doc = w.manager().finalize()
    assert doc["match_mode"]["inferred"] == PI.DOUBLES
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    assert doc["player_count"]["participants"] == 4


def test_10_background_person_is_never_a_player():
    w = World(300).walk(1, 0, 299, (3, 11), (2, 12)).still(9, 0, 299, (-4.0, 7.0), kit="C")
    doc = w.manager().finalize()
    bg = entry(doc, 9, 100)
    assert bg["tracklet_class"] == PI.OFF_COURT_PERSON and bg["player_id"] is None
    assert PI.Resolution(doc).player_id(9, 100) is None


def test_11_line_judge_fragmented_into_many_tracks_is_never_a_player():
    w = World(400).walk(1, 0, 399, (3, 11), (2, 12))
    for i, (f0, f1) in enumerate(((0, 60), (70, 140), (150, 220), (230, 300), (310, 399))):
        w.still(20 + i, f0, f1, (6.6, 6.0), kit="C", is_player=False)
    doc = w.manager().finalize()
    res = PI.Resolution(doc)
    assert all(res.player_id(20 + i, f) is None for i, f in
               enumerate((30, 100, 180, 260, 350)))
    assert doc["player_count"]["participants"] == 1


def test_12_short_track_is_kept_and_can_be_stitched():
    w = World(300)
    w.walk(1, 0, 120, (2, 10), (2.5, 10))
    w.walk(5, 125, 135, (2.55, 10), (2.6, 10))           # 11 frames during an occlusion
    w.walk(6, 140, 299, (2.65, 10), (3, 10.2))
    doc = w.manager().finalize()
    short = entry(doc, 5, 130)
    assert short is not None, "a short track must not be deleted"
    assert short["player_id"] == pid_of(doc, 1, 60) == pid_of(doc, 6, 200)


def test_13_long_gap_is_never_matched_indefinitely():
    w = World(3000)
    w.walk(1, 0, 150, (2, 10), (2, 10))
    w.walk(2, 150 + int(70 * FPS), 2999, (2, 10), (2.1, 10)) if 150 + int(70 * FPS) < 3000 \
        else None
    w.walk(3, 2900, 2999, (2, 10), (2.1, 10))
    doc = w.manager().finalize()
    assert pid_of(doc, 3, 2950) != pid_of(doc, 1, 100), "a 91 s gap must not be bridged"


def test_14_identity_conflict_is_not_merged():
    w = World(300)
    w.walk(1, 0, 150, (2, 10), (2.2, 10), kit="A")
    w.walk(2, 154, 299, (2.25, 10), (2.5, 10), kit="D")   # same place, different kit
    doc = w.manager().finalize()
    e = entry(doc, 2, 200)
    assert e["player_id"] != pid_of(doc, 1, 100)
    assert e["identity_state"] in (PI.IDENTITY_CONFLICT, PI.CONFIRMED) and \
        (e["identity_state"] == PI.IDENTITY_CONFLICT or e["association_method"] == "INITIALISED")


def test_15_uncertain_identity_is_explicit_not_forced():
    w = World(600)
    # two teammates, same kit, both leave; after an edit cut ONE same-kit tracklet appears
    w.still(1, 0, 200, (1.5, 11), kit="A")
    w.still(2, 0, 200, (4.5, 11), kit="A")
    w.bounds.add(260)
    w.still(3, 260, 599, (3.0, 11), kit="A")
    doc = w.manager().finalize()
    e = entry(doc, 3, 400)
    assert e["identity_state"] == PI.IDENTITY_UNCERTAIN, e["identity_state"]
    assert set(e["possible_players"] or []) >= {pid_of(doc, 1, 100), pid_of(doc, 2, 100)}
    assert e["player_id"] not in (pid_of(doc, 1, 100), pid_of(doc, 2, 100))


def test_15b_two_teammates_reappearing_for_one_identity_are_both_uncertain():
    w = World(600)
    w.still(1, 0, 200, (1.5, 11), kit="A")                # one anchor in kit A ...
    w.bounds.add(260)
    w.still(3, 260, 599, (1.5, 11), kit="A")              # ... two same-kit tracklets
    w.still(4, 260, 599, (4.5, 11), kit="A")              # born together after the cut
    doc = w.manager().finalize()
    p1 = pid_of(doc, 1, 100)
    got = {pid_of(doc, 3, 400), pid_of(doc, 4, 400)}
    assert p1 not in got, "one of two equally-fitting teammates was forced onto P1"
    assert entry(doc, 3, 400)["identity_state"] == PI.IDENTITY_UNCERTAIN


def test_16_identity_drift_splits_an_impure_track():
    w = World(400)
    w.walk(8, 0, 399, (2, 10), (2.5, 10.5), kit="A", kit_after="B", switch_at=200)
    doc = w.manager().finalize()
    first, second = entry(doc, 8, 100), entry(doc, 8, 300)
    assert second["split_reason"] == "APPEARANCE_CHANGE", second["split_reason"]
    assert first["player_id"] != second["player_id"]


def _synthetic_resolution():
    w = World(300)
    for tid, (x, y), k in ((12, (1.5, 11), "A"), (13, (4.5, 11), "A"), (14, (1.5, 2), "B"),
                           (15, (4.5, 2), "B")):
        w.still(tid, 0, 299, (x, y), kit=k)
    return w.manager().finalize()


def test_17_downstream_stroke_ownership_uses_player_id():
    from streamlit_app.services import player_identity_service as PIDS
    index = {(100, 12): "P3", (100, 30): None}
    assert PIDS.owner_key({"track_id": 12, "peak_frame": 101}, index) == "P3"
    assert PIDS.owner_key({"track_id": 12, "start_frame": 99}, None) == "track_12"
    assert PIDS.owner_key({"track_id": 30, "peak_frame": 100}, index) is None, \
        "an event on a non-participant tracklet must be excluded, never given a raw track"
    # contact rows: the pinned contact service keeps its PLAYER_01/02 half reference; the
    # identity wrapper re-keys a COPY by the persistent player
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    doc = _synthetic_resolution()
    analysis = {"session_id": "synthetic", "player_identity": doc}
    pid = PI.Resolution(doc).player_id(12, 100)
    result = {"video_id": "v", "contact": {"events": [
        {"frame": 100, "player_id": "PLAYER_02", "side": "bottom",
         "association_method": "chain_viterbi"}]},
        "stroke": {"events": [{"frame": 100, "player_id": "PLAYER_02"}]},
        "events": [{"frame_id": 100, "player_id": "PLAYER_02"}],
        "rally": {"rallies": [{"sequence": [{"frame": 100, "player_id": "PLAYER_02"}]}]}}
    orig_track, orig_court = CID.track_at_contact, CSS.court_frame_for
    CID.track_at_contact = lambda row, court, poses, shuttle: 12
    CSS.court_frame_for = lambda video_id, frames: object()
    try:
        out = CID.apply(result, [], analysis)
    finally:
        CID.track_at_contact, CSS.court_frame_for = orig_track, orig_court
    row = out["contact"]["events"][0]
    assert row["persistent_player_id"] == pid and row["player_id"].startswith("Player ")
    assert row["positional_player_ref"] == "PLAYER_02" and row["track_id"] == 12
    assert out["stroke"]["events"][0]["persistent_player_id"] == pid
    assert out["events"][0]["persistent_player_id"] == pid
    assert result["contact"]["events"][0]["player_id"] == "PLAYER_02", "input not mutated"
    assert CID.apply(result, [], {"player_identity": None}) is result, \
        "an analysis without a resolution keeps the half references"


def test_18_rally_ownership_carries_hitter_player_id():
    from streamlit_app.services import contact_identity_service as CID
    from streamlit_app.services import contact_stroke_service as CSS
    doc = _synthetic_resolution()
    pid = PI.Resolution(doc).player_id(12, 100)
    result = {"video_id": "v", "contact": {"events": [
        {"frame": 100, "player_id": "PLAYER_02", "side": "bottom",
         "association_method": "chain_viterbi"}]},
        "rally": {"rallies": [{"sequence": [{"frame": 100, "player_id": "PLAYER_02"}]}]}}
    orig_track, orig_court = CID.track_at_contact, CSS.court_frame_for
    CID.track_at_contact = lambda row, court, poses, shuttle: 12
    CSS.court_frame_for = lambda video_id, frames: object()
    try:
        out = CID.apply(result, [], {"session_id": "s", "player_identity": doc})
    finally:
        CID.track_at_contact, CSS.court_frame_for = orig_track, orig_court
    step = out["rally"]["rallies"][0]["sequence"][0]
    assert step["hitter_player_id"] == pid and step["hitter_track_id"] == 12


def test_19_player_analytics_aggregate_by_player_not_track():
    from src.components.player_performance import PlayerPerformanceAnalytics
    from src.schemas import perception_schema as S
    recs = []
    for f in range(200):
        tid = 7 if f < 100 else 13
        x = 1.0 + f * 0.01
        recs.append({"frame_index": f, "timestamp_seconds": f / FPS, "video_id": "v",
                     "court": {"valid": True}, "shot": {"shot_id": 0},
                     "players": [{"local_track_id": tid, "bbox": box_at(x, 10),
                                  "provenance": "detected", "confirmed": True,
                                  "is_player": True, "foot_image_xy": [0, 0],
                                  "court_position": {"x": x, "y": 10.0}}]})
    cfg = {"enabled": True, "domain_declaration": "BADMINTON"}
    pp = PlayerPerformanceAnalytics(cfg, video_id="v", fps=FPS,
                                    identity_resolver=lambda f, t: "P1")
    for r in recs:
        pp.observe(r)
    out = pp.finalize()
    assert len(out) == 1, [o["analytics_player_id"] for o in out]
    rec = S.validate_player_performance_record(out[0])
    assert rec["analytics_player_id"] == "v:player_P1"
    assert rec["identity"]["identity_scope"] == "PERSISTENT_PLAYER"
    assert rec["identity"]["track_ids"] == [7, 13]
    assert rec["observation"]["frames_observed"]["value"] == 200
    legacy = PlayerPerformanceAnalytics(cfg, video_id="v", fps=FPS)
    for r in recs:
        legacy.observe(r)
    assert sorted(o["analytics_player_id"] for o in legacy.finalize()) == \
        ["v:track_13", "v:track_7"], "the per-track default must be unchanged"


def test_20_dashboard_player_count_uses_persistent_players():
    from streamlit_app.services import player_display_service as PDS
    from streamlit_app.services import player_identity_service as PIDS
    from streamlit_app.services import player_performance_service as PPS
    w = World(300)
    for tid, (x, y), k in ((1, (1.5, 11), "A"), (2, (4.5, 11), "A"), (3, (1.5, 2), "B"),
                           (4, (4.5, 2), "B")):
        w.still(tid, 0, 299, (x, y), kit=k)
    w.still(30, 0, 299, (-4, 6), kit="C", is_player=False)
    doc = w.manager().finalize()
    parts = PI.Resolution(doc).participants()
    analysis = {"session_id": "synthetic", "player_identity": doc,
                "players": [{"analytics_player_id": f"synthetic:player_{p['player_id']}",
                             "identity": {"player_id": p["player_id"]}} for p in parts]}
    bundles = PPS.all_bundles(analysis)
    assert len(bundles) == 4
    assert [b["name"]["display"] for b in bundles] == ["Player 1", "Player 2", "Player 3",
                                                        "Player 4"]
    assert PIDS.banner(analysis) is None                   # consistent: no warning
    assert sorted(["P10", "P2", "P1"], key=PDS.track_order) == ["P1", "P2", "P10"]
    anomalous = copy.deepcopy(analysis)
    anomalous["player_identity"]["player_count"] = {"status": PI.PLAYER_IDENTITY_ANOMALY,
                                                    "reason": "x", "expected": 4,
                                                    "participants": 6}
    assert PIDS.banner(anomalous)["status"] == PI.PLAYER_IDENTITY_ANOMALY
    assert PIDS.banner({"players": []})["status"] == "PERSISTENT_IDENTITY_NOT_RESOLVED"


# ======================================================================= contracts
def test_21_event_contract_fields():
    w = World(200).walk(7, 0, 199, (1, 10), (2, 11))
    res = PI.Resolution(w.manager().finalize())
    ev = res.event_identity(7, 100)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence", "identity_state"}
    assert ev["track_id"] == 7 and ev["player_id"].startswith("P")
    assert res.event_identity(None, 100)["player_id"] is None


def test_22_cross_scene_link_requires_appearance():
    w = World(400)
    w.still(1, 0, 150, (2, 10))
    w.bounds.add(160)
    w.still(2, 160, 399, (2, 10))
    no_app = w.manager(appearance=False).finalize()
    assert pid_of(no_app, 2, 300) != pid_of(no_app, 1, 100)
    with_app = w.manager(appearance=True).finalize()
    assert pid_of(with_app, 2, 300) == pid_of(with_app, 1, 100)


def test_23_provisional_identities_are_never_participants():
    w = World(600)
    w.still(1, 0, 200, (1.5, 11), kit="A")
    w.still(2, 0, 200, (4.5, 11), kit="A")
    w.bounds.add(260)
    w.still(3, 260, 599, (3.0, 11), kit="A")
    doc = w.manager().finalize()
    prov = [p for p in doc["players"] if p["identity_kind"] == PI.PROVISIONAL_KIND]
    assert prov and not any(p["participant"] for p in prov)


def test_24_teleport_splits_a_track():
    w = World(300)
    w.walk(5, 0, 149, (1.0, 11.0), (1.0, 11.0))
    w.walk(5, 150, 299, (5.0, 3.0), (5.0, 3.0), kit="B")
    doc = w.manager(appearance=False).finalize()
    assert entry(doc, 5, 200)["split_reason"] == "TELEPORT"
    assert pid_of(doc, 5, 200) != pid_of(doc, 5, 50)


def test_25_config_refuses_typos_and_unwired_signals():
    from src.config_validation import ConfigError, resolve_player_identity_config
    import yaml
    unified = yaml.safe_load(open(os.path.join(ROOT, "config", "unified_pipeline.yaml"),
                                  encoding="utf-8"))
    # identity config must never move the pinned pipeline config (its sha256 is a regression
    # test and part of the pipeline fingerprint the frozen stroke model is verified against)
    assert "player_identity" not in unified
    shipped = resolve_player_identity_config(unified)        # -> config/player_identity.yaml
    assert shipped["enabled"] and shipped["appearance"] and not shipped["ocr"]
    for bad in ({"apperance": True}, {"decision": {"min_identity_confidence": -1}},
                {"ocr": True}, {"appearance_encoder": {"backend": "resnet50_imagenet"}},
                {"stitching": {"motion_space": "sideways"}}, {"match_mode": "triples"}):
        try:
            resolve_player_identity_config({"player_identity": bad})
        except ConfigError:
            continue
        raise AssertionError(f"not refused: {bad}")


def test_26_scene_cut_spikes_collapse_into_one_transition():
    diffs = [(i, 0.5) for i in range(1, 300)]
    diffs[99] = (100, 40.0)
    for i in range(200, 210):
        diffs[i - 1] = (i, 30.0)
    cuts = IO.scene_cuts(diffs, fps=30.0)
    assert 100 in cuts and 200 in cuts and 210 in cuts and len(cuts) == 3, cuts


def test_27_missing_evidence_is_null_not_zero():
    w = World(300)
    w.still(1, 0, 150, (2, 10))
    w.still(2, 155, 299, (2.1, 10))
    doc = w.manager(appearance=False).finalize()
    comps = entry(doc, 2, 200)["components"]
    assert comps["appearance"] is None and comps["pose"] is None and comps["ocr"] is None


def test_28_real_held_out_clip_end_to_end():
    """upload_0e46ae10d1: one seated line judge split into six tracks, two players."""
    path = os.path.join(ROOT, "outputs", "analysis", "upload_0e46ae10d1.json")
    if not os.path.exists(path):
        print("    (skipped: analysis not present)")
        return
    a = json.load(open(path, encoding="utf-8"))
    src = os.path.join(ROOT, "outputs", "analysis_pre_identity", "upload_0e46ae10d1.json")
    base = json.load(open(src, encoding="utf-8")) if os.path.exists(src) else a
    if not os.path.exists(base.get("jsonl", "")) or not os.path.exists(base.get("video", "")):
        print("    (skipped: records or video not present)")
        return
    cfg = PI.merge_config(None)
    doc = IO.resolve(IO.iter_jsonl(base["jsonl"]), cfg, "v", IO.cap_fps(base["video"]),
                     video_path=base["video"])
    assert doc["player_count"]["participants"] == 2, doc["player_count"]
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    assert len(base["players"]) == 8, "the raw analysis showed 8 'players'"


def test_30_frozen_stroke_model_and_pinned_files_are_untouched():
    """The identity layer must not move the frozen stroke model's pipeline fingerprint (it
    hashes config/unified_pipeline.yaml and contact_stroke_service.py, among others) nor the
    production files the contact-detector study pins."""
    import hashlib
    pinned = {"config/unified_pipeline.yaml": "26c3bd09a88c1bf1",
              "streamlit_app/services/shot_event_service.py": "77ab3298ffa5b375",
              "streamlit_app/services/contact_stroke_service.py": "6aa2a68c0745b745"}
    for rel, prefix in pinned.items():
        got = hashlib.sha256(open(os.path.join(ROOT, rel), "rb").read()).hexdigest()
        assert got.startswith(prefix), f"{rel} changed ({got[:16]})"
    from src.external_validation import common as K
    if not os.path.exists(K.MANIFEST):
        print("    (skipped manifest check: no frozen manifest)")
        return
    from src.external_validation import manifest as MF
    MF.verify(json.load(open(K.MANIFEST, encoding="utf-8")))     # raises on any drift


def test_29_frozen_benchmark_ground_truth_is_hash_checked():
    import hashlib
    d = os.path.join(ROOT, "outputs", "player_identity_benchmark", "ground_truth")
    fz = os.path.join(d, "FROZEN.json")
    if not os.path.exists(fz):
        print("    (skipped: no frozen ground truth)")
        return
    frozen = json.load(open(fz))
    for f, h in frozen["files"].items():
        got = hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest()
        assert got == h, f"{f} changed after it was frozen"
    for f in frozen["files"]:
        g = json.load(open(os.path.join(d, f), encoding="utf-8"))
        assert "NOT a human reviewer" in g["annotator"], "provenance must be explicit"


if __name__ == "__main__":
    main(globals(), "player_identity_layer")
