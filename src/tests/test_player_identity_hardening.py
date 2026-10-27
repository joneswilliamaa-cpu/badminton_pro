"""
Identity + analytics HARDENING (v3): the regression cases the hardening brief adds (section
28) beyond src/tests/test_player_identity_layer.py, plus the contracts the hardening created.

  modes        legacy reproduces BASELINE v1 exactly; production is refused without a READY
               readiness record; legacy forces every v3 switch off
  identity     teammate swap resolved from lower-body evidence; an unmeasurable crossing is
               left uncertain, never merged; a cross-team crossing continues on court side; a
               kinematic jump splits a raw track and blocks the geometric re-join; drift and
               gallery contamination are refused; lower body / ReID UNAVAILABLE is null
  kinematics   invalid speed, tracker jump, homography jump, timestamp, camera cut; one bad
               court fit costs one sample; published analytics exclude invalid steps
  downstream   rally participation by persistent player; dashboard timeline / heatmap skip
               invalid positions; the AI Coach context states identity status and validity
No GPU. Synthetic worlds whose truth is known by construction; two checks read stored data.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
import sys
import tempfile

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.identity import player_identity as PI                    # noqa: E402
from src.identity import player_identity_io as IO                 # noqa: E402
from src.components import kinematic_validity as KV               # noqa: E402
from _runner import main                                           # noqa: E402
import test_player_identity_layer as L                             # noqa: E402

BENCH_DIR = os.path.join(ROOT, "outputs", "player_identity_benchmark")
# These cases test the V3 hardening. When V4 took over the name `candidate`, V3 kept its
# exact behaviour under `v3_rejected`; only this constant moved, no assertion changed
# (V4 has its own cases in test_player_identity_v4.py).
CAND = {"mode": "v3_rejected"}
LEG = {"mode": "legacy"}


def low_of(m, track_person):
    """Attach lower-body embeddings: `track_person(track, frame) -> 'C'|'D'|None`."""
    for tid, obs in m.tracks.items():
        for o in obs:
            k = track_person(tid, o.frame)
            if k is not None and o.real and o.frame % 6 == 0:
                o.low = {"shorts": L.KIT[k] + 0.01, "shoes": L.KIT[k] + 0.01}


# ======================================================================= modes
def test_h01_legacy_mode_reproduces_baseline_v1_exactly():
    a_path = os.path.join(ROOT, "outputs", "analysis", "upload_85833c4c32.json")
    base_path = os.path.join(BENCH_DIR, "BASELINE_V1_FROZEN",
                             "upload_85833c4c32_production_resolution.json")
    if not (os.path.exists(a_path) and os.path.exists(base_path)):
        return
    a = json.load(open(a_path, encoding="utf-8"))
    if not os.path.exists(a.get("video") or "") or not os.path.exists(a.get("jsonl") or ""):
        return
    m = PI.PlayerIdentityManager({"appearance": True}, video_id="x",
                                 fps=IO.cap_fps(a["video"]))
    for rec in IO.iter_jsonl(a["jsonl"]):
        m.update(rec)
    IO.add_appearance(m, a["video"])
    from src.config_validation import resolve_player_identity_config
    cfg = {k: v for k, v in resolve_player_identity_config({}).items() if k != "enabled"}
    cfg["mode"] = "legacy"
    doc = m.fork(cfg).finalize()
    base = json.load(open(base_path, encoding="utf-8"))

    def key(d):
        return [(e["segment_id"], e["player_id"], e["identity_state"],
                 e["association_method"], e["start_frame"], e["end_frame"],
                 e["association_confidence"]) for e in d["track_map"]]
    assert key(doc) == key(base), "legacy mode no longer reproduces BASELINE v1"


def test_h02_production_mode_is_refused_without_a_ready_record():
    from src.config_validation import (ConfigError, resolve_player_identity_config,
                                       player_identity_production_allowed)
    try:
        resolve_player_identity_config({"player_identity": {"mode": "production"}})
        refused = False
    except ConfigError as exc:
        refused = "production is refused" in str(exc)
    ok, _why = player_identity_production_allowed()
    assert refused or ok, "production mode must not be reachable without a READY record"
    with tempfile.TemporaryDirectory() as root:
        p = os.path.join(root, "outputs", "player_identity_benchmark")
        os.makedirs(p)
        rec = {"final_status": "PRODUCTION_READY",
               "gates": {"G1": {"status": "PASS"}, "G4": {"status": "FAIL"}}}
        json.dump(rec, open(os.path.join(p, "PRODUCTION_READINESS.json"), "w"))
        assert player_identity_production_allowed(root)[0] is False
        rec["gates"]["G4"]["status"] = "PASS"
        json.dump(rec, open(os.path.join(p, "PRODUCTION_READINESS.json"), "w"))
        assert player_identity_production_allowed(root)[0] is True
        rec["final_status"] = "NOT_READY_FOR_PRODUCTION"
        json.dump(rec, open(os.path.join(p, "PRODUCTION_READINESS.json"), "w"))
        assert player_identity_production_allowed(root)[0] is False


def test_h03_legacy_forces_every_v3_switch_off():
    c = PI.merge_config({"mode": "legacy", "swap": {"enabled": True},
                         "temporal": {"enabled": True}, "lower_body": True,
                         "purity": {"kinematic_split": True}})
    assert not c["swap"]["enabled"] and not c["temporal"]["enabled"]
    assert not c["lower_body"] and not c["purity"]["kinematic_split"]
    assert c["gallery"]["drift_action"] == "flag"
    try:
        PI.merge_config({"mode": "shadow"})
        raise AssertionError("an unknown mode was accepted")
    except PI.PlayerIdentityError:
        pass


def test_h04_shipped_default_is_legacy():
    from src.config_validation import resolve_player_identity_config
    assert PI.DEFAULTS["mode"] == "legacy"
    assert resolve_player_identity_config({})["mode"] == "legacy"


def test_h05_canonical_vocabulary_and_null_public_ids():
    w = L.World(400).walk(1, 0, 399, (1, 10), (2, 11)).walk(2, 0, 399, (4, 3), (4, 2),
                                                            kit="B")
    w.still(3, 100, 112, (3, 6), kit="C")                  # too short to be anybody
    for mode in (CAND, LEG):
        doc = w.manager(mode).finalize()
        parts = {p["player_id"] for p in doc["players"] if p["participant"]}
        for e in doc["track_map"]:
            assert e["canonical_state"] in PI.CANONICAL_STATES, e["canonical_state"]
            assert e["public_player_id"] == (e["player_id"] if e["player_id"] in parts
                                             else None)
        res = PI.Resolution(doc)
        assert res.canonical_state(1, 200) == PI.CONFIRMED_PLAYER
        assert res.canonical_state(3, 105) in (PI.TRACK_CANDIDATE, PI.NEW_TRACK_CANDIDATE,
                                               PI.UNASSIGNED)
        assert set(res.event_identity(1, 200)) == {"track_id", "player_id",
                                                   "player_identity_confidence",
                                                   "identity_state"}


# ======================================================================= identity
def crossing_world(swap: bool):
    """Two same-shirt teammates (kit A) on one half cross at f150. If `swap`, the tracker
    hands track 1 to the other person at the crossing. Person X wears lower-body C, Y wears D."""
    w = L.World(300)
    # X walks left->right, Y right->left; they meet at x=3 around f150
    w.walk(1, 0, 149, (1.0, 10.0), (3.0, 10.0)).walk(2, 0, 149, (5.0, 10.0), (3.0, 10.0))
    if swap:
        w.walk(1, 150, 299, (3.0, 10.0), (1.0, 10.0)).walk(2, 150, 299, (3.0, 10.0), (5.0, 10.0))
    else:
        w.walk(1, 150, 299, (3.0, 10.0), (5.0, 10.0)).walk(2, 150, 299, (3.0, 10.0), (1.0, 10.0))

    def person(tid, f):
        x_on_1 = f < 150 or not swap
        return ("C" if x_on_1 else "D") if tid == 1 else ("D" if x_on_1 else "C")
    return w, person


def test_h06_teammate_swap_is_resolved_from_lower_body_evidence():
    w, person = crossing_world(swap=True)
    m = w.manager(CAND)
    low_of(m, person)
    doc = m.finalize()
    d = doc["stats"]["encounter_decisions"]
    assert d.get("SWAP") or d.get("UNRESOLVED"), d
    pid_x_before = L.pid_of(doc, 1, 60)
    # never the v1 false merge: track 1 after the swap is NOT the identity of X
    assert L.pid_of(doc, 1, 250) != pid_x_before
    if d.get("SWAP"):
        assert L.pid_of(doc, 2, 250) == pid_x_before        # X continued on track 2
    leg = L.World.manager(w, LEG)
    low_of(leg, person)
    ldoc = leg.finalize()
    # the documented v1 failure this guards against: legacy follows the tracker
    assert L.pid_of(ldoc, 1, 250) == L.pid_of(ldoc, 1, 60)


def test_h07_a_genuine_crossing_with_evidence_continues():
    w, person = crossing_world(swap=False)
    m = w.manager(CAND)
    low_of(m, person)
    doc = m.finalize()
    assert doc["stats"]["encounter_decisions"].get("CONTINUE"), doc["stats"]
    assert L.pid_of(doc, 1, 250) == L.pid_of(doc, 1, 60)
    assert L.pid_of(doc, 2, 250) == L.pid_of(doc, 2, 60)


def test_h08_an_unmeasurable_crossing_is_uncertain_never_merged():
    w, _p = crossing_world(swap=True)
    m = w.manager(CAND, appearance=False)                 # no shirt, no lower body at all
    doc = m.finalize()
    assert doc["stats"]["encounter_decisions"].get("UNRESOLVED"), doc["stats"]
    assert L.pid_of(doc, 1, 250) != L.pid_of(doc, 1, 60)
    e = L.entry(doc, 1, 250)
    assert e["public_player_id"] is None and e["canonical_state"] in (
        PI.IDENTITY_UNCERTAIN, PI.RECOVERY_PENDING)


def test_h09_cross_team_crossing_continues_on_court_side():
    w = L.World(300)
    w.walk(1, 0, 299, (0.5, 5.6), (5.5, 5.6))                       # far half
    w.walk(2, 0, 299, (5.5, 7.8), (0.5, 7.8), kit="B")              # near half
    doc = w.manager(CAND).finalize()
    tested = [r for g in doc["encounters"] for r in (g.get("pairs_tested") or {}).values()]
    assert tested and all(r["verdict"] == "CONTINUE" for r in tested), tested
    assert any(r["why"] == "COURT_SIDE" for r in tested)
    assert L.pid_of(doc, 1, 280) == L.pid_of(doc, 1, 20)
    assert L.pid_of(doc, 2, 280) == L.pid_of(doc, 2, 20)


def test_h10_kinematic_jump_splits_and_blocks_the_geometric_rejoin():
    w = L.World(300)
    w.walk(10, 0, 80, (2.4, 10.0), (2.4, 10.0))           # Y, tracked by T10, then lost
    w.walk(9, 0, 100, (1.0, 10.0), (1.0, 10.0))           # X on T9 ...
    w.walk(9, 101, 299, (2.4, 10.0), (2.4, 10.0))         # ... T9 jumps onto Y (1.2 box h)
    cand = w.manager(CAND).finalize()
    assert cand["stats"]["kinematic_jumps"] >= 1
    assert L.pid_of(cand, 9, 200) != L.pid_of(cand, 9, 50)
    assert L.pid_of(cand, 9, 200) == L.pid_of(cand, 10, 40)
    leg = w.manager(LEG).finalize()
    assert L.pid_of(leg, 9, 200) == L.pid_of(leg, 9, 50), "v1 behaviour changed"


def test_h11_drift_is_refused_in_candidate_and_flagged_in_legacy():
    w = L.World(260).walk(1, 0, 120, (2, 10), (2.5, 10)).walk(2, 123, 259, (2.5, 10), (3, 10))
    drift = np.array([0.36, 0.933, 0.0, 0.0])             # cos 0.36 -> similarity 0.68
    for mode, expect in ((LEG, PI.IDENTITY_REVIEW_REQUIRED), (CAND, PI.IDENTITY_CONFLICT)):
        m = w.manager(mode)
        emb = {}
        for tid, obs in m.tracks.items():
            for o in obs:
                if o.frame % 6 == 0:
                    emb[(o.frame, tid)] = (L.KIT["A"] if tid == 1 else drift) + 0.0
        m.attach_appearance(emb)
        doc = m.finalize()
        e = L.entry(doc, 2, 200)
        assert e["identity_state"] == expect, (mode, e["identity_state"], e["association_reason"])
        if mode is CAND:
            assert L.pid_of(doc, 2, 200) != L.pid_of(doc, 1, 60)


def test_h12_gallery_refuses_a_sample_closer_to_another_live_identity():
    w = L.World(300).walk(1, 0, 299, (1, 10), (1.5, 10)).walk(2, 0, 299, (4, 10), (4.5, 10),
                                                              kit="B")
    m = w.manager(CAND)
    m.finalize()
    p1 = next(i for i in m.identities if i.tracklets[0].track_id == 1)
    t = copy.copy(next(t for t in m.tracklets if t.track_id == 2))
    t.state, t.confidence, t.cls = PI.CONFIRMED, 1.0, PI.CONFIRMED_PLAYER
    before = len(p1.gallery)
    m._absorb(p1, t, update_gallery=True)
    assert t.trusted is False and len(p1.gallery) == before
    assert p1.gallery_rejected["CLOSER_TO_ANOTHER_LIVE_IDENTITY"] == 1


def test_h13_lower_body_and_reid_unavailable_are_null_never_zero():
    img = np.zeros((200, 200, 3), np.uint8)
    cfg = PI.DEFAULTS["lower_body_encoder"]
    legs = ((10, 10), (20, 10), (10, 20), (20, 20), (10, 30), (20, 30))
    assert IO.lower_body_patches(img, (0, 0, 20, 40), legs, cfg) == {}     # box too small
    assert IO.lower_body_patches(img, (0, 0, 120, 190), None, cfg) == {}   # no keypoints
    enc = IO.PlayerAppearanceEncoder()
    if enc.available:
        assert enc.encode_lower(img, [(0, 0, 20, 40)], [legs], cfg) == [{}]
    r = IO.make_reid_provider("none")
    assert not r.available and r.embed(img, [(0, 0, 10, 10)]) == [None]
    assert r.meta()["is_a_trained_person_reid_model"] is False
    assert not IO.make_reid_provider("osnet_unapproved").available
    w = L.World(200).walk(1, 0, 199, (1, 10), (2, 10))
    doc = w.manager({"mode": "candidate", "reid": True}).finalize()
    for e in doc["track_map"]:
        for k in ("lower_body", "reid"):
            assert (e["components"] or {}).get(k) is None


def test_h14_a_scene_transition_is_not_a_teammate_swap():
    w = L.World(300)
    w.walk(1, 0, 149, (1.0, 10.0), (3.0, 10.0), kit="A", kit_after="C", switch_at=150)
    w.walk(1, 150, 299, (3.0, 10.0), (5.0, 10.0), kit="C")
    w.walk(2, 0, 149, (5.0, 10.0), (3.0, 10.0), kit="B")
    w.walk(2, 150, 299, (3.0, 10.0), (1.0, 10.0), kit="D")
    doc = w.manager(CAND).finalize()
    decisions = doc["stats"]["encounter_decisions"]
    assert "SCENE_TRANSITION" in decisions or "NO_PRIOR_IDENTITY" in decisions, decisions


# ======================================================================= kinematics
def obs(f, x, y, foot=(100.0, 300.0), h=100.0, H=None, shot=0, tid=1, fps=30.0):
    return {"frame": f, "t": f / fps, "court": (x, y), "foot_img": foot, "box_h": h,
            "H": H, "shot": shot, "track_id": tid}


def test_h15_invalid_speed_is_withheld_and_the_raw_value_kept():
    r = KV.classify_step(obs(0, 1.0, 5.0), obs(1, 2.0, 5.0), fps=30.0)   # 30 m/s
    assert r["validity_state"] == KV.INVALID and r["invalid_reason"] == KV.K_ABOVE_HUMAN
    assert r["speed_mps"] is None and r["distance_m"] is None
    assert abs(r["raw_speed_mps"] - 30.0) < 1e-6
    ok = KV.classify_step(obs(0, 1.0, 5.0), obs(1, 1.1, 5.0), fps=30.0)  # 3 m/s
    assert ok["validity_state"] == KV.VALID and abs(ok["speed_mps"] - 3.0) < 1e-6


def test_h16_tracker_jump_homography_jump_timestamp_and_cut():
    r = KV.classify_step(obs(0, 1, 5, foot=(100, 300)), obs(1, 1.01, 5, foot=(220, 300)),
                         fps=30.0)
    assert r["invalid_reason"] == KV.K_TRACK_JUMP
    H0 = [[0.01, 0, 0], [0, 0.01, 0], [0, 0, 1]]
    H1 = [[0.01, 0, 5.0], [0, 0.01, 0], [0, 0, 1]]           # the fit moved 5 m
    r = KV.classify_step(obs(0, 1, 3, H=H0), obs(1, 6, 3, H=H1), fps=30.0)
    assert r["invalid_reason"] == KV.K_HOMOGRAPHY_JUMP
    bad_t = obs(1, 1.01, 5)
    bad_t["t"] = 0.0
    assert KV.classify_step(obs(0, 1, 5), bad_t, fps=30.0)["invalid_reason"] == \
        KV.K_TIMESTAMP
    assert KV.classify_step(obs(0, 1, 5), obs(1, 1.01, 5, shot=1), fps=30.0)[
        "invalid_reason"] == KV.K_CAMERA_CUT
    assert KV.classify_step(obs(0, 1, 5), obs(1, 1.01, 5, tid=2), fps=30.0)[
        "validity_state"] == KV.UNCERTAIN
    assert KV.classify_step(obs(0, 1, 5), obs(1, 9.0, 30.0), fps=30.0)[
        "validity_state"] == KV.INVALID


def test_h17_one_bad_court_fit_costs_one_sample():
    kv = KV.KinematicValidator(30.0)
    pts = [obs(f, 1.0 + 0.05 * f, 5.0) for f in range(10)]
    pts[5] = obs(5, -11.8, -0.2)                             # the f1073 flip, off court
    states = [kv.step(p) for p in pts]
    assert states[0] is None
    bad = [s for s in states[1:] if s["validity_state"] != KV.VALID]
    assert len(bad) == 1, [s and s["invalid_reason"] for s in states]
    assert kv.summary()["raw_peak_speed_mps"] > KV.HUMAN_SPEED_LIMIT_MPS


def test_h18_validated_analytics_exclude_invalid_steps():
    import test_player_performance_analytics as T
    from src.components import player_performance as PPA
    from src.schemas import perception_schema as S

    def run(validated):
        lay = T.layer(kinematic_validation=validated)
        for i in range(30):
            y = -40.0 if i == 15 else i * 0.05               # one flipped court position
            lay.observe(T.frame(i, players_=[T.player(0, i, y=y)]))
        return lay.finalize()[0]
    raw, val = run(False), run(True)
    assert raw["movement"]["peak_court_speed_mps"]["value"] > PPA.HUMAN_SPRINT_RECORD_M_PER_S
    assert "kinematic_validity" not in raw                   # per-track default unchanged
    assert val["movement"]["peak_court_speed_mps"]["value"] <= KV.HUMAN_SPEED_LIMIT_MPS
    assert val["movement"]["cumulative_court_distance_m"]["value"] < \
        raw["movement"]["cumulative_court_distance_m"]["value"]
    kv = val["kinematic_validity"]
    assert kv["enabled"] and kv["steps"]["INVALID"] >= 1
    assert kv["raw_peak_speed_mps"] > PPA.HUMAN_SPRINT_RECORD_M_PER_S
    assert val["movement"]["court_steps_invalid"]["value"] >= 1
    S.validate_player_performance_record(val)


def test_h19_published_records_are_validated():
    for s in ("upload_85833c4c32", "upload_acde4ff912", "upload_0e46ae10d1"):
        p = os.path.join(ROOT, "outputs", "analysis", f"{s}.json")
        if not os.path.exists(p):
            continue
        a = json.load(open(p, encoding="utf-8"))
        if "player_identity" not in a:
            continue
        for r in a["players"]:
            assert (r.get("kinematic_validity") or {}).get("enabled"), (s, r["analytics_player_id"])
            pk = r["movement"]["peak_court_speed_mps"]["value"]
            assert pk is None or pk <= KV.HUMAN_SPEED_LIMIT_MPS, (s, pk)


# ======================================================================= downstream
def records_with_flip():
    recs = []
    for f in range(20):
        y = -40.0 if f == 10 else 5.0 + 0.02 * f
        recs.append({"frame_index": f, "timestamp_seconds": f / 30.0,
                     "court": {"valid": True}, "shot": {"shot_id": 0},
                     "players": [{"local_track_id": 7, "player_id": "P2",
                                  "bbox": [90, 200, 130, 300], "foot_image_xy": [110, 300],
                                  "court_position": {"x": 2.0, "y": y}}]})
    return recs


def test_h20_dashboard_timeline_and_heatmap_skip_invalid_positions():
    from streamlit_app.services import player_performance_service as PPS
    from streamlit_app.services.report_service import legacy as RL
    t = PPS.movement_timeline(records_with_flip(), "clip:player_P2")
    flipped = [s for s in t["samples"] if s["frame_index"] == 10][0]
    assert flipped["status"] == "INVALID"
    assert all(sp["speed_mps"] is None or sp["speed_mps"] <= KV.HUMAN_SPEED_LIMIT_MPS
               for sp in t["speeds"])
    assert any(sp["speed_mps"] is None and sp["raw_speed_mps"] for sp in t["speeds"])
    pts = RL.court_points(records_with_flip(), [{"player_id": "clip:player_P2",
                                                 "name": {"display": "Player 2"}}])
    assert pts["count"] == 19 and all(p["y"] > 0 for p in pts["points"])


def test_h21_rally_participation_uses_the_persistent_player_id():
    from streamlit_app.services import rally_service as RLY
    recs = records_with_flip()
    orig = RLY.segments
    RLY.segments = lambda records=None: [{"number": 1, "start_frame": 0, "end_frame": 19}]
    try:
        assert RLY.participation(recs, "P2")["rallies_present"] == [1]
        assert RLY.participation(recs, "clip:player_P2")["rallies_present"] == [1]
        # the raw tracker id of the same box is NOT the persistent player
        assert RLY.participation(recs, "P7")["rallies_present"] == []
    finally:
        RLY.segments = orig


def test_h22_coach_context_states_identity_status_and_validity():
    from streamlit_app.services.ai_coach import coach_context as CC
    persistent = {"identity": {"identity_scope": "PERSISTENT_PLAYER"}, "cells": {},
                  "kinematic_validity": {"enabled": True,
                                         "steps": {"VALID": 10, "INVALID": 3, "UNCERTAIN": 1}}}
    raw = {"identity": {"identity_scope": "LOCAL_TRACK"}, "cells": {}}
    ctx = CC.build("how fast?", "summary", players=[{"label": "Player 1"}, {"label": "T7"}],
                   bundles=[persistent, raw])
    a, b = ctx["players"]
    assert a["identity_status"].startswith("CONFIRMED_PERSISTENT_PLAYER")
    assert "4 physically impossible" in a["measurement_validity"]
    assert b["identity_status"].startswith("RAW_TRACK_ONLY")
    assert "RAW" in b["measurement_validity"]
    blob = json.dumps(ctx)
    for k in CC.FORBIDDEN_KEYS:
        assert f'"{k}"' not in blob, k


def test_h23_preregistration_and_amendments_are_consistent():
    p = os.path.join(BENCH_DIR, "V3_PREREGISTRATION.json")
    if not os.path.exists(p):
        return
    reg = json.load(open(p, encoding="utf-8"))
    allowed = {f: {h} for f, h in reg["hashes"].items()}
    for am in reg.get("amendments") or []:
        assert am.get("change") and am.get("why") and am.get("to_sha256")
        allowed.setdefault(am["file"], set()).add(am["to_sha256"])
    for f in ("src/identity/player_identity.py", "src/identity/player_identity_io.py",
              "config/player_identity.yaml"):
        h = hashlib.sha256(open(os.path.join(ROOT, f), "rb").read()).hexdigest()
        assert h in allowed[f], f"{f} changed without a documented amendment"


def test_h24_frozen_artifacts_untouched():
    # the pins test_player_identity_layer::test_30 guards, plus the new held-out freeze
    p = os.path.join(BENCH_DIR, "ground_truth", "FROZEN_V3_HELDOUT.json")
    if os.path.exists(p):
        fz = json.load(open(p, encoding="utf-8"))
        for f, h in fz["files"].items():
            got = hashlib.sha256(open(os.path.join(BENCH_DIR, "ground_truth", f), "rb")
                                 .read()).hexdigest()
            assert got == h, f"held-out ground truth {f} changed after it was frozen"


if __name__ == "__main__":
    main(globals())
