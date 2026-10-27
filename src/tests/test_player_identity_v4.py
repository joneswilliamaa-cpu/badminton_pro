"""
Identity V4 (mode: candidate): the tracker-preserving, temporally-aware layer. The regression
cases of the V4 brief (section 30) that test_player_identity_layer.py (v1) and
test_player_identity_hardening.py (V3, now mode v3_rejected) do not already pin for V4.

  modes        legacy stays the default and is untouched by the v4 section; candidate runs V4
               and says so; invalid V4 configuration is refused
  crossings    tracker-consistent -> preserved; ambiguous -> preserved with an uncertainty
               interval (V3 nulled it); genuine swap -> reassociated; one-channel same-kit
               swap -> preserved UNCERTAIN, never confirmed; temporal reassociation over the
               long window; multi-member conflict -> IDENTITY_CONFLICT
  tracklets    short tracklet of an existing player vs a possible new player; stitching;
               dropout; occlusion; camera change; dissolve
  context      singles / doubles / count anomaly / official / line judge / background
  gallery      interval frames never enter a gallery; contamination refused; drift flagged
  kinematics   invalid speed, homography flip, fit-dominated steps, sustained peak
  downstream   event ownership inside an uncertainty interval; dashboard count
No GPU. Synthetic worlds whose truth is known by construction.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
import sys

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from src.components import kinematic_validity as KV               # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_layer as L                             # noqa: E402
import test_player_identity_hardening as H                         # noqa: E402

BENCH_DIR = os.path.join(ROOT, "outputs", "player_identity_benchmark")
V4 = {"mode": "candidate"}
V3 = {"mode": "v3_rejected"}
LEG = {"mode": "legacy"}
K = L.KIT


def shirts(m, fn):
    """Replace the shirt embeddings: `fn(track, frame) -> vector | None`."""
    emb = {}
    for tid, obs in m.tracks.items():
        for o in obs:
            v = fn(tid, o.frame)
            if v is not None and o.real and o.frame % 6 == 0:
                emb[(o.frame, tid)] = v + 0.01
    m.attach_appearance(emb)


def lower(m, fn):
    for tid, obs in m.tracks.items():
        for o in obs:
            v = fn(tid, o.frame)
            if v is not None and o.real and o.frame % 6 == 0:
                o.low = {"shorts": v + 0.01, "shoes": v + 0.01}


def crossing(doc, gid="E1"):
    return next(g for g in doc["v4_crossings"] if g["id"] == gid)


def swap_world(mix_after=None, cfg=None):
    """Teammates in DIFFERENT shirts (X: A / lower C, Y: B / lower D) cross at f150 and the
    tracker swaps them. `mix_after` blends the first 45 frames after the crossing towards what
    a continue would look like (a partly occluded, ambiguous short window)."""
    w, person = H.crossing_world(swap=True)
    m = w.manager(dict(V4, **(cfg or {})))

    def look(t, f, kit_of):
        true = kit_of[person(t, f)]
        if mix_after is None or f < 150 or f > 195:
            return true
        tracker = kit_of["C" if t == 1 else "D"]
        v = mix_after * true + (1 - mix_after) * tracker
        return v / np.linalg.norm(v)
    shirts(m, lambda t, f: look(t, f, {"C": K["A"], "D": K["B"]}))
    lower(m, lambda t, f: look(t, f, {"C": K["C"], "D": K["D"]}))
    return m


# ======================================================================= modes
def test_v01_modes_versions_and_the_shipped_default():
    from src.config_validation import resolve_player_identity_config
    assert PI.DEFAULTS["mode"] == PI.MODE_LEGACY
    assert resolve_player_identity_config({})["mode"] == PI.MODE_LEGACY, \
        "V4 must never be auto-enabled"
    w = L.World(120).walk(1, 0, 119, (1, 10), (2, 10))
    for mode, version in ((LEG, "v1"), (V3, "v3"), (V4, "v4")):
        m = w.manager(mode)
        assert m.version == version
        # no silent fallback: the resolution says which version produced it
        assert m.finalize()["identity_version"] == version


def test_v02_invalid_v4_configuration_is_refused():
    for bad in ({"v4": {"strong_contradiction_threshold": 0.05}},   # below contradiction
                {"v4": {"drift_action": "ignore"}},
                {"v4": {"contradiction_treshold": 0.1}}):           # a typo
        try:
            PI.merge_config(dict(V4, **bad))
            raise AssertionError(f"accepted {bad}")
        except PI.PlayerIdentityError:
            pass


def test_v03_legacy_is_untouched_by_the_v4_section():
    w, person = H.crossing_world(swap=True)

    def key(doc):
        return [(e["segment_id"], e["player_id"], e["identity_state"], e["start_frame"],
                 e["end_frame"], e["association_confidence"]) for e in doc["track_map"]]
    docs = []
    for v4 in ({}, {"strong_contradiction_threshold": 0.9, "context_frames": 5,
                    "drift_action": "refuse", "tracker_consistency": False}):
        m = w.manager(dict(LEG, v4=v4))
        H.low_of(m, person)
        docs.append(m.finalize())
    assert key(docs[0]) == key(docs[1])
    assert docs[0]["v4_crossings"] == [] and docs[0]["identity_version"] == "v1"
    for e in docs[0]["track_map"]:
        assert not {"tracker_state", "intervals", "tracklet_role"} & set(e), \
            "V4-only fields leaked into a legacy resolution"


# ======================================================================= crossings
def test_v04_tracker_consistent_crossing_is_preserved_without_a_cut():
    w, person = H.crossing_world(swap=False)
    m = w.manager(V4)
    H.low_of(m, person)
    doc = m.finalize()
    g = crossing(doc)
    assert g["v4_decision"] == PI.V4_PRESERVED and g["cut_tracks"] == []
    assert g["v4_pairs"]["1-2"]["verdict"] == PI.TRACKER_CONSISTENT
    res = PI.Resolution(doc)
    for t in (1, 2):
        rows = [e for e in doc["track_map"] if e["track_id"] == t]
        assert len(rows) == 1, "a consistent crossing must not split the track"
        assert rows[0]["tracker_state"] == PI.TRACKER_CONSISTENT
        assert res.canonical_state(t, 150) == PI.CONFIRMED_PLAYER
    assert L.pid_of(doc, 1, 250) == L.pid_of(doc, 1, 60)


def test_v05_ambiguous_crossing_keeps_the_identity_and_lowers_certainty():
    w, _p = H.crossing_world(swap=True)
    doc = w.manager(V4, appearance=False).finalize()      # nothing to measure
    g = crossing(doc)
    assert g["v4_decision"] == PI.V4_PRESERVED_UNCERTAIN
    assert g["v4_pairs"]["1-2"]["why"] == "NO_MEASURABLE_EVIDENCE"
    res = PI.Resolution(doc)
    pid = res.player_id(1, 60)
    assert pid is not None and res.player_id(1, 250) == pid, \
        "an unmeasurable crossing must not destroy a good identity"
    iv = L.entry(doc, 1, 150)["intervals"][0]
    assert res.canonical_state(1, (iv["start_frame"] + iv["end_frame"]) // 2) == \
        PI.IDENTITY_UNCERTAIN
    assert res.canonical_state(1, iv["end_frame"] + 20) == PI.CONFIRMED_PLAYER
    # the V3 collapse this replaces: the same world nulls the identity after the crossing
    v3 = w.manager(V3, appearance=False).finalize()
    assert PI.Resolution(v3).player_id(1, 250) is None


def test_v06_genuine_swap_is_reassociated_on_two_independent_channels():
    m = swap_world()
    doc = m.finalize()
    g = crossing(doc)
    assert g["v4_decision"] == PI.V4_REASSOCIATED_SWAP, g["v4_decision"]
    r = g["v4_pairs"]["1-2"]
    assert r["verdict"] == PI.TRACKER_CONFLICT
    assert {"appearance", "lower_body"} <= set(r["disagreeing_channels"])
    x, y = L.pid_of(doc, 1, 60), L.pid_of(doc, 2, 60)
    assert L.pid_of(doc, 2, 250) == x and L.pid_of(doc, 1, 250) == y
    assert L.entry(doc, 1, 250)["tracker_state"] == PI.TRACKER_CONFLICT
    # per-candidate component scores (brief section 11) are recorded for both hypotheses
    hyp = r["hypotheses"]
    assert hyp["continue"]["tracker_continuity"] == 1.0 and hyp["swap"]["tracker_continuity"] == 0
    for h in hyp.values():
        assert {"appearance", "lower_body", "total"} <= set(h)


def test_v07_one_channel_same_kit_swap_is_uncertain_never_confirmed():
    """The documented V4 limit: identical shirts leave lower body as the only disagreeing
    channel, and one channel never overrules the tracker. The identity is kept but marked
    IDENTITY_UNCERTAIN across the crossing - never asserted with confidence."""
    w, person = H.crossing_world(swap=True)
    m = w.manager(V4)
    H.low_of(m, person)
    doc = m.finalize()
    g = crossing(doc)
    r = g["v4_pairs"]["1-2"]
    assert r["verdict"] == PI.TRACKER_CONSISTENT and r["delta"] < -0.234
    assert r["why"] == "CONTRADICTION_NOT_STRONG"         # one channel: never strong
    assert g["v4_decision"] == PI.V4_PRESERVED_UNCERTAIN
    assert PI.Resolution(doc).canonical_state(1, 170) == PI.IDENTITY_UNCERTAIN


def test_v08_temporal_reassociation_confirms_over_the_long_window():
    # shipped OFF (the simplest-arm selection); the mechanism itself is tested switched on
    m = swap_world(mix_after=0.4, cfg={"v4": {"temporal_reassociation": True}})
    doc = m.finalize()
    r = crossing(doc)["v4_pairs"]["1-2"]
    assert -0.234 < r["delta"] < -0.10, r["delta"]          # the short window only doubts
    assert r["why"] == "CONTRADICTION_CONFIRMED_OVER_WINDOW"
    assert r["investigation"]["delta"] <= -0.234
    assert L.pid_of(doc, 2, 250) == L.pid_of(doc, 1, 60)
    off = swap_world(mix_after=0.4).finalize()                # the shipped default
    g = crossing(off)
    assert g["v4_decision"] == PI.V4_PRESERVED_UNCERTAIN
    assert g["v4_pairs"]["1-2"]["why"] == "CONTRADICTION_NOT_STRONG"


def test_v09_multi_member_conflict_is_an_identity_conflict_not_a_guess():
    w = L.World(300)
    w.walk(1, 0, 149, (1.0, 10.0), (3.0, 10.0)).walk(2, 0, 149, (5.0, 10.0), (3.0, 10.0))
    w.walk(3, 0, 149, (3.0, 12.0), (3.0, 10.0))
    w.walk(1, 150, 299, (3.0, 10.0), (1.0, 10.0)).walk(2, 150, 299, (3.0, 10.0), (5.0, 10.0))
    w.walk(3, 150, 299, (3.0, 10.0), (3.0, 12.0))
    m = w.manager(V4)
    before, after = {1: "A", 2: "B", 3: "C"}, {1: "B", 2: "C", 3: "A"}   # a 3-way rotation
    shirts(m, lambda t, f: K[before[t] if f < 150 else after[t]])
    low = {"A": K["C"], "B": K["D"], "C": K["A"]}
    lower(m, lambda t, f: low[before[t] if f < 150 else after[t]])
    doc = m.finalize()
    assert crossing(doc)["v4_decision"] == PI.V4_CONFLICT_UNRESOLVED
    res = PI.Resolution(doc)
    for t in (1, 2, 3):
        assert res.player_id(t, 60) is not None
        assert res.player_id(t, 250) is None
        assert res.canonical_state(t, 250) == PI.IDENTITY_CONFLICT


def test_v10_cross_team_crossing_is_consistent_on_court_side():
    w = L.World(300)
    w.walk(1, 0, 299, (0.5, 5.6), (5.5, 5.6))
    w.walk(2, 0, 299, (5.5, 7.8), (0.5, 7.8), kit="B")
    doc = w.manager(V4).finalize()
    g = crossing(doc)
    assert g["v4_pairs"]["1-2"]["why"] == "COURT_SIDE_CONSISTENT"
    assert g["v4_decision"] == PI.V4_PRESERVED and g["cut_tracks"] == []
    assert L.pid_of(doc, 1, 280) == L.pid_of(doc, 1, 20)


# ======================================================================= tracklets
def test_v11_short_tracklet_of_an_existing_player_attaches():
    w = L.World(300)
    w.walk(1, 0, 120, (2, 10), (2.5, 10))
    w.walk(5, 125, 135, (2.55, 10), (2.6, 10))           # 11 frames during an occlusion
    w.walk(6, 140, 299, (2.65, 10), (3, 10.2))
    doc = w.manager(V4).finalize()
    e = L.entry(doc, 5, 130)
    assert e["tracklet_role"] == PI.EXISTING_PLAYER_TRACKLET
    assert e["player_id"] == L.pid_of(doc, 1, 60) == L.pid_of(doc, 6, 200)
    off = w.manager(dict(V4, v4={"short_track_existing_player_attach": False})).finalize()
    e = L.entry(off, 5, 130)
    assert e["player_id"] is None and e["association_reason"] == \
        "SHORT_TRACKLET_ATTACHMENT_DISABLED"


def test_v12_short_tracklet_of_a_new_person_is_not_attached():
    w = L.World(300)
    w.still(1, 0, 299, (1.5, 11)).still(2, 0, 299, (1.5, 2), kit="B")
    w.still(5, 200, 212, (4.5, 2.5), kit="C")            # someone else, briefly
    doc = w.manager(V4).finalize()
    e = L.entry(doc, 5, 205)
    assert e["tracklet_role"] == PI.NEW_PLAYER_CANDIDATE
    assert e["player_id"] not in (L.pid_of(doc, 1, 100), L.pid_of(doc, 2, 100))
    assert PI.Resolution(doc).player_id(5, 205) is None


def test_v13_stitching_and_dropout():
    w = L.World(400)
    w.walk(7, 0, 120, (1.0, 10.0), (2.0, 10.5))
    w.walk(13, 126, 250, (2.05, 10.5), (3.0, 11.0))
    w.walk(21, 256, 399, (3.05, 11.0), (2.0, 12.0))
    doc = w.manager(V4).finalize()
    ids = {L.pid_of(doc, 7, 60), L.pid_of(doc, 13, 200), L.pid_of(doc, 21, 300)}
    assert len(ids) == 1 and None not in ids, ids
    w = L.World(300)
    w.walk(1, 0, 120, (2, 10), (2.5, 10))
    w.walk(1, 121, 135, (2.5, 10), (2.6, 10), real=False)   # detector dropout (coasting)
    w.walk(4, 140, 299, (2.65, 10), (3, 10.5))
    doc = w.manager(V4).finalize()
    assert L.pid_of(doc, 4, 200) == L.pid_of(doc, 1, 60)


def test_v14_camera_change_and_dissolve_are_not_swaps():
    w = L.World(600)
    w.still(1, 0, 200, (1.5, 11), kit="A").still(2, 0, 200, (4.5, 11), kit="A")
    w.bounds.add(260)                                     # an edit cut
    w.still(3, 260, 599, (3.0, 11), kit="A")              # one same-kit teammate returns
    doc = w.manager(V4).finalize()
    e = L.entry(doc, 3, 400)
    assert e["identity_state"] == PI.IDENTITY_UNCERTAIN, "the return must not be forced"
    w = L.World(300)
    w.walk(1, 0, 149, (1.0, 10.0), (3.0, 10.0), kit="A", kit_after="C", switch_at=150)
    w.walk(1, 150, 299, (3.0, 10.0), (5.0, 10.0), kit="C")
    w.walk(2, 0, 149, (5.0, 10.0), (3.0, 10.0), kit="B")
    w.walk(2, 150, 299, (3.0, 10.0), (1.0, 10.0), kit="D")
    w.dissolves.add(150)
    doc = w.manager(V4).finalize()
    assert not any(g["v4_decision"] in (PI.V4_REASSOCIATED_SWAP, PI.V4_REASSOCIATED_TAKEOVER)
                   for g in doc["v4_crossings"])
    assert all(e["tracker_state"] != PI.TRACKER_CONFLICT for e in doc["track_map"])


def test_v29_occlusion_edges_are_not_evidence_under_v4():
    w = L.World(300)
    w.still(1, 0, 150, (2.0, 10.0))
    w.walk(1, 151, 189, (2.0, 10.0), (3.45, 10.5))        # walks behind player 2 ...
    w.still(1, 190, 200, (3.5, 10.55))                    # ... and dies hidden there
    w.still(2, 0, 299, (3.5, 10.6), kit="B")              # in front, slightly larger box
    doc = w.manager(V4).finalize()
    tail = L.entry(doc, 1, 200)
    assert tail["split_reason"] == "OCCLUDED_TAIL" and tail["player_id"] is None
    assert L.pid_of(doc, 2, 250) == L.pid_of(doc, 2, 20), "the occluder keeps its identity"
    assert all(e["tracker_state"] != PI.TRACKER_CONFLICT for e in doc["track_map"])


# ======================================================================= context
def test_v15_singles_doubles_and_count_anomaly():
    w = L.World(300).walk(1, 0, 299, (3, 11), (2, 12)).walk(2, 0, 299, (3, 2), (4, 2), kit="B")
    doc = w.manager(V4).finalize()
    assert doc["match_mode"]["inferred"] == PI.SINGLES
    assert doc["player_count"]["status"] == PI.PLAYER_COUNT_CONSISTENT
    spots = ((1, (1.5, 11), "A"), (2, (4.5, 11), "A"), (3, (1.5, 2), "B"), (4, (4.5, 2), "B"))
    w = L.World(300)
    for tid, p, k in spots:
        w.still(tid, 0, 299, p, kit=k)
    doc = w.manager(V4).finalize()
    assert doc["match_mode"]["inferred"] == PI.DOUBLES
    assert doc["player_count"] == {**doc["player_count"],
                                   "status": PI.PLAYER_COUNT_CONSISTENT, "participants": 4}
    w.still(5, 0, 299, (3.0, 9), kit="C").still(6, 0, 299, (3.0, 4), kit="D")
    doc = w.manager(V4).finalize()
    assert doc["player_count"]["status"] == PI.PLAYER_IDENTITY_ANOMALY


def test_v16_official_line_judge_and_background_are_never_players():
    w = L.World(400).walk(1, 0, 399, (3, 11), (2, 12))
    w.still(9, 0, 399, (-4.0, 7.0), kit="C")                         # background
    for i, (f0, f1) in enumerate(((0, 60), (70, 140), (150, 220), (230, 300), (310, 399))):
        w.still(20 + i, f0, f1, (6.6, 6.0), kit="C", is_player=False)  # line judge
    doc = w.manager(V4).finalize()
    res = PI.Resolution(doc)
    assert res.player_id(9, 100) is None
    assert all(res.player_id(20 + i, f) is None for i, f in
               enumerate((30, 100, 180, 260, 350)))
    assert doc["player_count"]["participants"] == 1


# ======================================================================= gallery
def test_v17_uncertain_interval_frames_never_enter_the_gallery():
    w, _p = H.crossing_world(swap=True)
    m = w.manager(V4)
    m.finalize()
    t = next(t for t in m.tracklets if t.track_id == 1)
    assert t.intervals, "the preserved crossing must carry an uncertainty interval"
    iv = t.intervals[0]
    kept = m._gallery_obs(t)
    assert len(kept) < len(t.obs)
    assert not any(iv["start_frame"] <= o.frame <= iv["end_frame"] for o in kept)


def test_v18_gallery_contamination_is_refused():
    w = L.World(300).walk(1, 0, 299, (1, 10), (1.5, 10)).walk(2, 0, 299, (4, 10), (4.5, 10),
                                                              kit="B")
    m = w.manager(V4)
    m.finalize()
    p1 = next(i for i in m.identities if i.tracklets[0].track_id == 1)
    t = copy.copy(next(t for t in m.tracklets if t.track_id == 2))
    t.state, t.confidence, t.cls = PI.CONFIRMED, 1.0, PI.CONFIRMED_PLAYER
    before = len(p1.gallery)
    m._absorb(p1, t, update_gallery=True)
    assert t.trusted is False and len(p1.gallery) == before
    # an uncertain / conflicting tracklet never updates a gallery at all
    for state in (PI.IDENTITY_UNCERTAIN, PI.IDENTITY_CONFLICT):
        u = copy.copy(next(t for t in m.tracklets if t.track_id == 1))
        u.state = state
        n = len(p1.gallery)
        m._absorb(p1, u, update_gallery=True)
        assert len(p1.gallery) == n and u.trusted is False


def test_v19_gallery_drift_is_flagged_by_default_and_refusable():
    w = L.World(260).walk(1, 0, 120, (2, 10), (2.5, 10)).walk(2, 123, 259, (2.5, 10), (3, 10))
    drift = np.array([0.36, 0.933, 0.0, 0.0])             # cos 0.36 -> similarity 0.68
    for cfg, state in ((V4, PI.IDENTITY_REVIEW_REQUIRED),
                       (dict(V4, v4={"drift_action": "refuse"}), PI.IDENTITY_CONFLICT)):
        m = w.manager(cfg)
        shirts(m, lambda t, f: K["A"] - 0.01 if t == 1 else drift - 0.01)
        doc = m.finalize()
        assert L.entry(doc, 2, 200)["identity_state"] == state
        same = L.pid_of(doc, 2, 200) == L.pid_of(doc, 1, 60)
        assert same is (state == PI.IDENTITY_REVIEW_REQUIRED)


# ======================================================================= kinematics
def kobs(f, x, y, foot, H, fps=30.0):
    return {"frame": f, "t": f / fps, "court": (x, y), "foot_img": foot, "box_h": 100.0,
            "H": H, "shot": 0, "track_id": 1}


def test_v20_invalid_speed_flip_and_fit_dominated_steps():
    Hs = [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]]
    r = KV.classify_step(kobs(0, 1.0, 5.0, (100, 500), Hs), kobs(1, 2.0, 5.0, (200, 500), Hs),
                         fps=30.0)
    assert r["validity_state"] == KV.INVALID and r["speed_mps"] is None   # 30 m/s
    Hflip = [[0.01, 0, 0], [0, -0.01, 0], [0, 0, 1]]                     # a flipped fit
    r = KV.classify_step(kobs(0, 1.0, 5.0, (100, 500), Hs),
                         kobs(1, 1.0, -5.0, (100, 500), Hflip), fps=30.0)
    assert r["validity_state"] == KV.INVALID
    # the fit moved 0.2 m under a still foot: a VALID step that measures the fit, not the player
    Hjit = [[0.01, 0, 0.2], [0, 0.01, 0], [0, 0, 1]]
    r = KV.classify_step(kobs(0, 1.0, 5.0, (100, 500), Hs),
                         kobs(1, 1.2, 5.0, (100, 500), Hjit), fps=30.0)
    assert r["validity_state"] == KV.VALID and r["fit_dominated"] is True


def test_v21_sustained_peak_ignores_a_single_fit_spike():
    Hs = [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]]
    kv = KV.KinematicValidator(30.0)
    x, foot = 1.0, 100.0
    for f in range(12):
        if f == 6:                                        # one fit jump: 0.35 m in 1/30 s
            kv.step(kobs(f, x + 0.35, 5.0, (foot, 500),
                         [[0.01, 0, 0.35], [0, 0.01, 0], [0, 0, 1]]))
            continue
        x, foot = x + 0.1, foot + 10.0                    # the player: 3 m/s
        kv.step(kobs(f, x, 5.0, (foot, 500), Hs))
    s = kv.summary()
    assert s["single_step_valid_peak_mps"] > 6.0
    assert s["sustained_peak_mps"] is not None and s["sustained_peak_mps"] < 4.0
    assert s["fit_dominated_steps"] >= 1


def test_v27_isolated_spikes_cannot_put_a_quantile_above_the_peak():
    """The defect re-resolving the published clips found: a sustained peak next to
    single-step quantiles gave p95 8.75 > peak 3.76. Every validated speed statistic now
    comes from the one sustained series."""
    import test_player_performance_analytics as T
    from src.schemas import perception_schema as S
    lay = T.layer(kinematic_validation=True)
    y = 0.0
    for i in range(40):
        y += 0.25 if i % 2 else 0.01                     # 7.5 m/s, 0.3 m/s, alternating
        lay.observe(T.frame(i, players_=[T.player(0, i, y=y)]))
    rec = lay.finalize()[0]
    S.validate_player_performance_record(rec)
    mv, kv = rec["movement"], rec["kinematic_validity"]
    assert kv["single_step_valid_peak_mps"] > 7.0
    peak = mv["peak_court_speed_mps"]["value"]
    assert peak == kv["sustained_peak_mps"] and peak < 1.0
    assert mv["median_court_speed_mps"]["value"] <= mv["p95_court_speed_mps"]["value"] <= peak
    assert mv["mean_court_speed_mps"]["value"] <= peak
    assert mv["court_speed_samples_sustained"]["value"] > 0


def test_v28_identity_mode_flag_is_explicit():
    from src.components import player_identity as CPI
    from src.config_validation import resolve_player_identity_config as R
    assert R(CPI.with_identity_mode({}, None))["mode"] == PI.MODE_LEGACY
    assert R(CPI.with_identity_mode({}, "candidate"))["mode"] == PI.MODE_CANDIDATE
    for bad in ("production", "v3_rejected", "v4"):
        try:
            CPI.with_identity_mode({}, bad)
            raise AssertionError(f"--identity-mode accepted {bad}")
        except ValueError:
            pass


# ======================================================================= downstream
def test_v22_event_ownership_inside_an_uncertainty_interval():
    w, _p = H.crossing_world(swap=True)
    doc = w.manager(V4, appearance=False).finalize()
    res = PI.Resolution(doc)
    iv = L.entry(doc, 1, 150)["intervals"][0]
    f = (iv["start_frame"] + iv["end_frame"]) // 2
    ev = res.event_identity(1, f)
    assert set(ev) == {"track_id", "player_id", "player_identity_confidence",
                       "identity_state"}, "the 4-key event contract changed"
    assert ev["player_id"] == res.player_id(1, 60)        # the preserved owner
    assert res.canonical_state(1, f) == PI.IDENTITY_UNCERTAIN
    assert res.tracker_state(1, f) == PI.TRACKER_CONSISTENT


def test_v23_dashboard_player_count_under_v4():
    from streamlit_app.services import player_performance_service as PPS
    w = L.World(300)
    for tid, p, k in ((1, (1.5, 11), "A"), (2, (4.5, 11), "A"), (3, (1.5, 2), "B"),
                      (4, (4.5, 2), "B")):
        w.still(tid, 0, 299, p, kit=k)
    w.still(30, 0, 299, (-4, 6), kit="C", is_player=False)
    doc = w.manager(V4).finalize()
    parts = PI.Resolution(doc).participants()
    analysis = {"session_id": "synthetic", "player_identity": doc,
                "players": [{"analytics_player_id": f"synthetic:player_{p['player_id']}",
                             "identity": {"player_id": p["player_id"]}} for p in parts]}
    assert len(PPS.all_bundles(analysis)) == 4


# ======================================================================= weights / ReID
def test_v24_component_weights_are_configurable():
    a = crossing(swap_world().finalize())["v4_pairs"]["1-2"]["hypotheses"]
    b = crossing(swap_world(cfg={"v4": {"tracker_continuity_weight": 3.0}}).finalize())[
        "v4_pairs"]["1-2"]["hypotheses"]
    assert b["continue"]["total"] > a["continue"]["total"]
    assert b["swap"]["total"] < a["swap"]["total"]


def test_v25_reid_stays_unavailable_without_an_approved_model():
    r = IO.make_reid_provider("none")
    assert not r.available and r.meta()["is_a_trained_person_reid_model"] is False
    assert not IO.make_reid_provider("osnet_unapproved").available
    w = L.World(200).walk(1, 0, 199, (1, 10), (2, 10))
    doc = w.manager(dict(V4, reid=True)).finalize()
    for e in doc["track_map"]:
        assert (e["components"] or {}).get("reid") is None


# ======================================================================= frozen artifacts
def test_v26_v4_preregistration_and_frozen_ground_truth():
    p = os.path.join(BENCH_DIR, "V4_PREREGISTRATION.json")
    if os.path.exists(p):
        reg = json.load(open(p, encoding="utf-8"))
        allowed = {f: {h} for f, h in reg["hashes"].items()}
        for am in reg.get("amendments") or []:
            assert am.get("change") and am.get("why") and am.get("to_sha256")
            allowed.setdefault(am["file"], set()).add(am["to_sha256"])
        for f in reg["hashes"]:
            h = hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest()
            assert h in allowed[f], f"{f} changed after V4 was frozen, without an amendment"
    for fz in ("FROZEN.json", "FROZEN_V3_HELDOUT.json"):
        q = os.path.join(BENCH_DIR, "ground_truth", fz)
        if not os.path.exists(q):
            continue
        for f, h in json.load(open(q, encoding="utf-8"))["files"].items():
            got = hashlib.sha256(open(os.path.join(BENCH_DIR, "ground_truth", f), "rb")
                                 .read()).hexdigest()
            assert got == h, f"frozen ground truth {f} changed"


if __name__ == "__main__":
    main(globals())
