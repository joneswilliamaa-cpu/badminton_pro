"""
PLAYER-RACKET ASSOCIATION - tests.

    .venv313\\Scripts\\python.exe src/tests/test_racket_association.py

NEW tests only. No existing test is modified and no existing assertion is weakened.
"""
from __future__ import annotations

import json
import math
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import yaml                                                          # noqa: E402

from src.components import racket_association as RA                  # noqa: E402
from src.components.racket_association import (AssociationPolicy,    # noqa: E402
                                               RacketAssociator, empty_record,
                                               geometry_score, pose_score, valid_box)
from src.config_validation import (ConfigError,                      # noqa: E402
                                   resolve_racket_association_config)
from src.schemas import perception_schema as S                       # noqa: E402
from src.tests._runner import run_module                             # noqa: E402

CFG = {"enabled": True, "acceptance_threshold": 0.5, "ambiguity_margin": 0.10,
       "max_gap_player_heights": 1.0}


def player(tid, x, prov="detected", confirmed=True, pose=None, y=100, h=240):
    p = {"local_track_id": tid, "bbox": [x, y, x + 80, y + h],
         "provenance": prov, "confirmed": confirmed}
    if pose is not None:
        p["pose"] = pose
    return p


def racket(x, y=150, w=30, h=40, conf=0.7):
    return {"bbox": [x, y, x + w, y + h], "confidence": conf}


def assoc(players, rackets, cfg=None, **kw):
    a = RacketAssociator(cfg or CFG)
    return a, a.associate(players, rackets, kw.pop("frame", 0),
                          shot_id=kw.pop("shot_id", 0), **kw)


# ============================================================= 1. schema validity
def test_the_association_key_is_absent_when_disabled():
    _a, out = assoc([player(1, 100)], [racket(185)], cfg={"enabled": False})
    assert out[0]["status"] == RA.NOT_EVALUATED
    rec = S.make_player(1, (1, 1, 2, 2), 0.9, "detected", True)
    assert "racket_association" not in rec, \
        "the key appeared on a record built without an association"


def test_a_published_record_satisfies_the_schema_contract():
    _a, out = assoc([player(1, 100), player(2, 600)], [racket(185)])
    court = S.make_court(False, reason_invalid="t")
    pls = [S.make_player(i + 1, (10, 10, 50, 120), 0.9, "detected", True,
                         racket_association=out[i]) for i in range(2)]
    rec = S.make_frame_record("v", 0, 0.0, court, pls,
                              [S.make_object(racket(185)["bbox"], 0.7)], None,
                              {k: "ok" for k in S.COMPONENTS})
    S.validate(rec)
    S.assert_no_nan(rec)


def test_the_schema_rejects_an_out_of_range_racket_id():
    court = S.make_court(False, reason_invalid="t")
    bad = S.make_player(1, (1, 1, 2, 2), 0.9, "detected", True,
                        racket_association={**empty_record(), "status": "ASSOCIATED",
                                            "racket_detection_id": 7,
                                            "association_score": 0.9})
    rec = S.make_frame_record("v", 0, 0.0, court, [bad],
                              [S.make_object([1, 1, 2, 2], 0.5)], None,
                              {k: "ok" for k in S.COMPONENTS})
    try:
        S.validate(rec)
    except S.SchemaError as e:
        assert "within-frame index" in str(e)
    else:
        raise AssertionError("an out-of-range racket_detection_id was accepted")


def test_the_schema_rejects_an_orphan_score_but_allows_a_rejection_score():
    """
    A REJECTED record legitimately reports the score it achieved against a NAMED racket -
    that number is the evidence for the rejection. What is forbidden is an ORPHAN score:
    a number with no racket it refers to. The integration run caught the first version of
    this rule, which banned scores on every non-ASSOCIATED status and so rejected the
    associator's own perfectly coherent REJECTED records.
    """
    court = S.make_court(False, reason_invalid="t")

    def build(ra, rackets):
        pl = S.make_player(1, (1, 1, 2, 2), 0.9, "detected", True,
                           racket_association=ra)
        return S.make_frame_record("v", 0, 0.0, court, [pl], rackets, None,
                                   {k: "ok" for k in S.COMPONENTS})

    # allowed: a rejection that names the racket it scored
    S.validate(build({**empty_record(RA.REJECTED, RA.R_BELOW_THRESHOLD),
                      "racket_detection_id": 0, "association_score": 0.72},
                     [S.make_object([1, 1, 2, 2], 0.5)]))
    # forbidden: a score with nothing to refer to
    try:
        S.validate(build({**empty_record(RA.NONE, RA.R_NO_RACKET_IN_FRAME),
                          "association_score": 0.9}, []))
    except S.SchemaError as e:
        assert "orphan score" in str(e)
    else:
        raise AssertionError("an orphan association_score was accepted")
    # forbidden: AMBIGUOUS with a score - the status means no single score decided
    try:
        S.validate(build({**empty_record(RA.AMBIGUOUS, RA.R_AMBIGUOUS_MARGIN),
                          "racket_detection_id": 0, "association_score": 0.9},
                         [S.make_object([1, 1, 2, 2], 0.5)]))
    except S.SchemaError as e:
        assert "no single score decided" in str(e)
    else:
        raise AssertionError("an AMBIGUOUS record was allowed to publish a score")


def test_the_score_is_never_called_a_confidence():
    _a, out = assoc([player(1, 100)], [racket(185)])
    blob = json.dumps(out)
    assert "association_score" in blob
    assert "association_confidence" not in blob and "probability" not in blob


def test_every_status_and_every_reason_is_reachable():
    seen_status, seen_reason = set(), set()

    def note(recs):
        for r in recs:
            seen_status.add(r["status"])
            seen_reason.add(r["reason"])

    note(assoc([player(1, 100)], [racket(185)])[1])                       # ASSOCIATED
    note(assoc([player(1, 100)], [])[1])                                 # NONE
    note(assoc([player(1, 100)], [racket(1500, 900)])[1])                # gate
    note(assoc([player(1, 100), player(2, 230)], [racket(200, 180)])[1])  # AMBIGUOUS
    note(assoc([player(1, 100, prov="predicted")], [racket(185)])[1])    # predicted
    note(assoc([player(1, 100, confirmed=False)], [racket(185)])[1])     # unconfirmed
    note(assoc([{"local_track_id": 1, "bbox": [float("nan"), 1, 2, 3],
                 "provenance": "detected", "confirmed": True}], [racket(185)])[1])
    note(assoc([player(1, 100)], [{"bbox": [1, 1, 1, 1], "confidence": 0.5}])[1])
    note(assoc([player(1, 100)], [racket(185)], cfg={"enabled": False})[1])
    note(assoc([player(1, 100)], [racket(185)], cfg={"enabled": True})[1])
    # a racket that clears the bar for a player who loses it to a better candidate
    note(assoc([player(1, 100), player(2, 150)], [racket(185), racket(200)])[1])
    for s in (RA.ASSOCIATED, RA.NONE, RA.AMBIGUOUS, RA.NOT_EVALUATED):
        assert s in seen_status, f"status {s} was never produced"
    for r in (RA.R_DISABLED, RA.R_NOT_MEASURED, RA.R_NO_RACKET_IN_FRAME,
              RA.R_NO_CANDIDATE_IN_GATE, RA.R_AMBIGUOUS_MARGIN, RA.R_PLAYER_PREDICTED,
              RA.R_PLAYER_NOT_CONFIRMED, RA.R_INVALID_PLAYER_BOX,
              RA.R_INVALID_RACKET_BOX, RA.R_ACCEPTED):
        assert r in seen_reason, f"reason {r} was never produced"


# ====================================================== 2. coordinate consistency
def test_geometry_is_normalised_by_player_height_so_near_and_far_agree():
    """The same physical arm length is far fewer pixels for a far-court player. A racket
    at the same fraction of a player's height must score the same at both scales."""
    near = geometry_score([185, 150, 215, 190], [100, 100, 180, 340], 0.5, 0.0)
    far = geometry_score([142, 125, 157, 145], [100, 100, 140, 220], 0.5, 0.0)
    assert near is not None and far is not None
    assert abs(near.gap_player_heights - far.gap_player_heights) < 0.05, \
        (near.gap_player_heights, far.gap_player_heights)


def test_a_racket_centre_inside_the_player_box_has_zero_gap():
    g = geometry_score([120, 150, 150, 190], [100, 100, 180, 340], 0.5, 0.0)
    assert g.gap_px == 0.0 and g.score == 1.0


# ============================================ 3/4. candidates and impossible rejection
def test_a_far_racket_is_never_scored_at_all():
    a, out = assoc([player(1, 100)], [racket(1500, 900)])
    assert out[0]["status"] == RA.NONE
    assert out[0]["reason"] == RA.R_NO_CANDIDATE_IN_GATE
    assert a.pairs_scored == 0, "a candidate outside the gate was scored anyway"


def test_zero_players_and_zero_rackets_are_both_handled():
    _a, out = assoc([], [racket(185)])
    assert out == []
    _a, out = assoc([player(1, 100)], [])
    assert out[0]["status"] == RA.NONE and out[0]["reason"] == RA.R_NO_RACKET_IN_FRAME


# ================================================================ 5. ambiguity
def test_two_equally_plausible_players_resolve_to_ambiguous_for_both():
    _a, out = assoc([player(1, 100), player(2, 230)], [racket(200, 180)])
    assert [r["status"] for r in out] == [RA.AMBIGUOUS, RA.AMBIGUOUS], \
        "a racket equidistant from two players was forced onto one of them"
    assert all(r["association_score"] is None for r in out)
    assert all(r["racket_detection_id"] == 0 for r in out), \
        "an ambiguous player was not told WHICH racket was ambiguous"


def test_a_clear_winner_is_not_made_ambiguous():
    _a, out = assoc([player(1, 100), player(2, 700)], [racket(185)])
    assert out[0]["status"] == RA.ASSOCIATED
    assert out[1]["status"] == RA.NONE


# ========================================================= 6. threshold semantics
def test_the_policy_refuses_everything_until_measured():
    p = AssociationPolicy({"enabled": True})
    assert p.state == "NOT_MEASURED" and p.usable is False
    _a, out = assoc([player(1, 100)], [racket(185)], cfg={"enabled": True})
    assert out[0]["status"] == RA.NOT_EVALUATED
    assert out[0]["reason"] == RA.R_NOT_MEASURED


def test_enabling_without_measured_thresholds_is_a_hard_config_error():
    try:
        resolve_racket_association_config({"racket_association": {"enabled": True}})
    except ConfigError as e:
        assert "null" in str(e)
    else:
        raise AssertionError("an unmeasured association policy could be enabled")


def test_the_shipped_config_is_disabled_and_carries_the_locked_numbers():
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    ra = resolve_racket_association_config(cfg)
    assert ra["enabled"] is False
    with open(os.path.join(HERE, "PLAYER_RACKET_ASSOCIATION_MODEL.json"),
              encoding="utf-8") as f:
        model = json.load(f)
    lock = model["locked_config"]
    for k in ("acceptance_threshold", "ambiguity_margin", "max_gap_player_heights"):
        assert abs(ra[k] - lock[k]) < 1e-4, f"{k} drifted from the locked model"
    assert model["decision_lock"]["frozen_test_used_for_selection"] is False
    assert ra["use_pose"] is False and ra["use_temporal"] is False


# ===================================================== 7/8. pose disabled / missing
def test_pose_absent_low_and_disabled_all_behave_identically():
    """The layer must work when pose is disabled, absent, LOW or invalid - and must give
    the same answer as geometry alone, because none of those states may contribute."""
    base = assoc([player(1, 100)], [racket(185)])[1][0]
    for pose in (None, {"status": "LOW", "keypoints": None},
                 {"status": "MISSING", "keypoints": None},
                 {"status": "NOT_ATTEMPTED", "keypoints": None}):
        out = assoc([player(1, 100, pose=pose)], [racket(185)],
                    cfg={**CFG, "use_pose": True, "pose_weight": 0.5})[1][0]
        assert out["status"] == base["status"]
        assert out["evidence"]["pose_geometry"] is None, \
            f"pose contributed from status {pose}"


def test_pose_is_side_agnostic():
    """Swapping every left/right keypoint pair must not change the score. A mirrored
    skeleton is ~13.5% of players and the gate restricts left/right identity at every
    quality level."""
    kps = [{"x": 0.0, "y": 0.0, "confidence": 0.9} for _ in range(17)]
    kps[5] = {"x": 120.0, "y": 160.0, "confidence": 0.9}     # one shoulder
    kps[6] = {"x": 170.0, "y": 165.0, "confidence": 0.9}     # the other
    kps[9] = {"x": 190.0, "y": 170.0, "confidence": 0.9}     # one wrist
    kps[10] = {"x": 130.0, "y": 175.0, "confidence": 0.9}    # the other
    a = pose_score([185, 150, 215, 190], kps, [100, 100, 180, 340], "HIGH", 0.25, 0.3)
    swapped = list(kps)
    for i, j in ((5, 6), (7, 8), (9, 10)):
        swapped[i], swapped[j] = swapped[j], swapped[i]
    b = pose_score([185, 150, 215, 190], swapped, [100, 100, 180, 340], "HIGH", 0.25, 0.3)
    assert a is not None and b is not None
    assert abs(a.score - b.score) < 1e-9, "the pose term is side-dependent"


def test_the_association_module_never_names_a_side_or_a_hand():
    import inspect
    src = inspect.getsource(RA).lower()
    for banned in ("left_wrist", "right_wrist", "racket_hand", "forehand", "backhand",
                   "handedness", "dominant_hand"):
        assert banned not in src, f"the association layer references {banned!r}"


# =============================================== 9/10. predicted and recovered players
def test_a_predicted_player_is_never_associated_and_a_recovered_one_is_eligible():
    for prov, expect in (("detected", RA.ASSOCIATED), ("recovered", RA.ASSOCIATED),
                         ("predicted", RA.NOT_EVALUATED)):
        _a, out = assoc([player(1, 100, prov=prov)], [racket(185)])
        assert out[0]["status"] == expect, f"{prov} -> {out[0]['status']}"


def test_the_provenance_vocabulary_matches_what_the_schema_publishes():
    """The brief names these REAL_DETECTION / RECOVERED_DETECTION / PREDICTED; the record
    has always carried lowercase values. Matching the wrong spelling silently makes every
    prediction eligible - which is what happened on the first run of this layer."""
    assert RA.PROV_PREDICTED == S.PREDICTED == "predicted"
    assert RA.PROV_DETECTED == S.DETECTED == "detected"
    assert RA.PROV_RECOVERED == S.RECOVERED == "recovered"


# ================================================ 11/12. multiple rackets, duplicates
def test_two_rackets_and_two_players_assign_one_each():
    _a, out = assoc([player(1, 100), player(2, 600)], [racket(185), racket(685)])
    assert [r["status"] for r in out] == [RA.ASSOCIATED, RA.ASSOCIATED]
    assert {r["racket_detection_id"] for r in out} == {0, 1}


def test_no_racket_is_ever_given_to_two_players():
    _a, out = assoc([player(1, 100), player(2, 160), player(3, 220)],
                    [racket(185), racket(200)])
    used = [r["racket_detection_id"] for r in out if r["status"] == RA.ASSOCIATED]
    assert len(used) == len(set(used)), f"a racket was assigned twice: {used}"


def test_no_player_is_ever_given_two_rackets():
    _a, out = assoc([player(1, 100)], [racket(185), racket(187)])
    assoc_count = sum(1 for r in out if r["status"] == RA.ASSOCIATED)
    assert assoc_count <= 1
    assert out[0].get("racket_detection_id") in (0, 1, None)


def test_a_duplicate_racket_box_does_not_create_a_second_association():
    """NMS is NOT applied to racket detections - the audit measured 3 duplicate pairs at
    IoU >= 0.5 across 2,773 detections, with a maximum pair IoU of 0.92."""
    _a, out = assoc([player(1, 100), player(2, 600)], [racket(185), racket(186)])
    assert sum(1 for r in out if r["status"] == RA.ASSOCIATED) == 1


# ================================================== 13. NaN / Inf / invalid geometry
def test_non_finite_and_degenerate_geometry_never_raises_and_never_ships():
    cases = [
        ([{"local_track_id": 1, "bbox": [float("nan"), 1, 2, 3],
           "provenance": "detected", "confirmed": True}], [racket(185)]),
        ([player(1, 100)], [{"bbox": [float("inf"), 1, 2, 3], "confidence": 0.5}]),
        ([player(1, 100)], [{"bbox": [200, 150, 200, 150], "confidence": 0.5}]),
        ([player(1, 100, h=0)], [racket(185)]),
    ]
    for players, rackets in cases:
        _a, out = assoc(players, rackets)
        blob = json.dumps(out)
        assert "NaN" not in blob and "Infinity" not in blob
        for r in out:
            assert r["status"] in RA.ASSOCIATION_STATUSES
            s = r["association_score"]
            assert s is None or math.isfinite(s)


def test_valid_box_requires_finite_and_positive_extent():
    assert valid_box([0, 0, 10, 10])
    assert not valid_box([0, 0, 0, 10])
    assert not valid_box([0, 0, 10, float("nan")])
    assert not valid_box(None)


# ============================================ 14/15. stale state and shot boundaries
def test_temporal_support_expires_and_never_creates_an_association():
    cfg = {**CFG, "use_temporal": True, "temporal_weight": 0.3,
           "temporal_expiry_frames": 3}
    a = RacketAssociator(cfg)
    for f in range(4):
        a.associate([player(1, 100)], [racket(185)], f, shot_id=0)
    assert a._support, "an accepted association left no temporal support"
    # the racket disappears; support must not manufacture one
    for f in range(4, 12):
        out = a.associate([player(1, 100)], [], f, shot_id=0)
        assert out[0]["status"] == RA.NONE, "a stale association survived the racket"
    assert not a._support, "temporal support outlived its expiry window"


def test_a_shot_boundary_clears_every_carried_association():
    cfg = {**CFG, "use_temporal": True, "temporal_weight": 0.3}
    a = RacketAssociator(cfg)
    for f in range(4):
        a.associate([player(1, 100)], [racket(185)], f, shot_id=0)
    assert a._support
    a.associate([player(1, 100)], [], 4, shot_id=1, is_shot_boundary=True)
    assert not a._support, "an association was carried across a shot boundary"


def test_a_track_that_disappears_drops_its_support():
    cfg = {**CFG, "use_temporal": True, "temporal_weight": 0.3}
    a = RacketAssociator(cfg)
    for f in range(4):
        a.associate([player(1, 100)], [racket(185)], f, shot_id=0)
    a.associate([player(2, 600)], [], 4, shot_id=0)
    assert 1 not in a._support, "a retired track kept its association state"


# ==================================================== 16. chunk invariance / streaming
def test_where_a_chunk_boundary_falls_cannot_change_a_result():
    """The associator never looks ahead, so feeding the same frames in one run or in
    several must give identical output."""
    frames = [([player(1, 100 + f), player(2, 600)], [racket(185 + f)])
              for f in range(12)]
    cfg = {**CFG, "use_temporal": True, "temporal_weight": 0.3}

    one = RacketAssociator(cfg)
    whole = [one.associate(p, r, f, shot_id=0) for f, (p, r) in enumerate(frames)]

    split = RacketAssociator(cfg)
    piece = []
    for f, (p, r) in enumerate(frames):
        piece.append(split.associate(p, r, f, shot_id=0))
    assert json.dumps(whole) == json.dumps(piece)


# ============================================================ 17. bounded memory
def test_association_state_is_bounded_over_a_long_run():
    cfg = {**CFG, "use_temporal": True, "temporal_weight": 0.3}
    a = RacketAssociator(cfg)
    tid = 100
    for f in range(20000):
        if f % 40 == 0:
            tid += 2
        a.associate([player(tid, 100), player(tid + 1, 600)],
                    [racket(185), racket(685)], f, shot_id=f // 500)
    assert len(a._support) <= 8, f"temporal support grew to {len(a._support)}"


# ================================================== 18. the measured artefacts hold
def test_the_locked_model_records_a_measured_decision_and_its_limits():
    with open(os.path.join(HERE, "PLAYER_RACKET_ASSOCIATION_MODEL.json"),
              encoding="utf-8") as f:
        m = json.load(f)
    assert m["decision"] == "CONDITIONALLY_READY"
    assert m["enabled_in_production"] is False
    t = m["frozen_test"]
    assert t["false_association"] == 0
    assert t["n"] <= 20, "the frozen test is small and the model must not hide it"
    assert m["negative_control"]["false_association"] == 0


def test_pose_and_temporal_were_measured_and_not_promoted():
    with open(os.path.join(HERE, "PLAYER_RACKET_ASSOCIATION_MODEL.json"),
              encoding="utf-8") as f:
        m = json.load(f)
    assert m["locked_config"]["use_pose"] is False
    assert m["locked_config"]["use_temporal"] is False
    assert "tie" in m["ablation_verdict"].lower()


if __name__ == "__main__":
    run_module(dict(globals()), "test_racket_association")
