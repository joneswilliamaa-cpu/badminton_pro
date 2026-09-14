"""
CROSS-SHOT STABLE PLAYER IDENTITY - tests.

    .venv313\\Scripts\\python.exe src/tests/test_cross_shot_identity.py

These are NEW tests. No existing test is modified and no existing assertion is weakened;
the one existing test that this work broke - the schema/evidence vocabulary equality
pin - was fixed by making the invariant true again (evidence.py owns the vocabulary and
cross_shot.py imports it) rather than by relaxing the assertion.

The heavy lifting is done on SYNTHETIC input, deliberately. The production policy ships
disabled with null thresholds, so on real footage it refuses every pair and a test that
only ran real data would prove nothing about the matching logic. Each test that needs a
live policy constructs one explicitly with declared numbers, which also keeps the
"a configured policy cannot come into existence by accident" property visible.
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, HERE)

import json                                                       # noqa: E402

from src.config_validation import ConfigError, resolve_identity_config   # noqa: E402
from src.identity import cross_shot as X                          # noqa: E402
from src.identity import evidence as EV                           # noqa: E402
from src.identity.cross_shot import (CourtProfile, CrossShotPolicy,      # noqa: E402
                                     GapEvidence, describe_gap,
                                     profile_distance)
from src.identity.manager import IdentityModel, StableIdentityManager    # noqa: E402
from src.schemas import perception_schema as S                    # noqa: E402
from src.tests._runner import run_module                          # noqa: E402

MEASURED = {"enabled": True, "max_gap_frames": 90,
            "court_distance_threshold_m": 2.0, "ambiguity_margin": 0.05}


# ------------------------------------------------------------------ tiny track double
class T:
    """The minimum a track needs to look like to the identity manager."""

    class _St:
        def __init__(self, v):
            self.value = v

    def __init__(self, tid, bbox, court_xy=None, confirmed=True,
                 source="high_confidence"):
        self.track_id = tid
        self.bbox = bbox
        self.court_xy = court_xy
        self.state = T._St("confirmed" if confirmed else "tentative")
        self.detection_source = source

    def velocity_mps(self, _fps):
        return None


def manager(cross=None, same_shot=True, **kw):
    cfg = {
        "enabled": True, "profile_history": 16, "max_retained_identities": 32,
        "reliability": {"allow_recovered": True, "allow_tentative": False,
                        "min_box_height_px": 40.0, "min_reliable_observations": 3,
                        "quality_saturation_observations": 10},
        "candidates": {"min_profile_quality": 0.0},
        "across_shot_boundary": {"enabled": False},
        "same_shot": {"enabled": same_shot},
        "cross_shot": dict(cross or {}),
        "global_identity": {"enabled": False},
    }
    cfg.update(kw)
    model = IdentityModel.load(os.path.join(HERE, "identity_model.json"))
    return StableIdentityManager(cfg, video_id="v", fps=30.0, model=model)


def box(cx, cy, h=120.0):
    return [cx - h / 4, cy - h / 2, cx + h / 4, cy + h / 2]


def feed(mgr, frames, tracks_by_frame, court_valid=True, shot_id=0,
         boundary_at=None, dissolve_at=None):
    """Run `frames` frames, returning the last identity record dict."""
    out = {}
    for f in frames:
        tr = tracks_by_frame(f)
        out = mgr.update(f, tr, court_valid if not callable(court_valid)
                         else court_valid(f),
                         shot_id if not callable(shot_id) else shot_id(f),
                         is_shot_boundary=(f == boundary_at),
                         is_dissolve=(f == dissolve_at))
    return out


# ====================================================== 1. same-shot behaviour unchanged
def test_same_shot_behaviour_is_unchanged_when_cross_shot_is_absent():
    """The strongest form of STEP 2: identical inputs, one manager configured with no
    cross_shot key at all and one with the shipped disabled block, must agree exactly."""
    def run(cross):
        m = manager(cross)
        recs = []
        for f in range(12):
            r = m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
            recs.append(json.dumps(r, sort_keys=True))
        return recs, json.dumps(m.stats()["assignment_outcomes"], sort_keys=True)

    a_recs, a_out = run(None)
    b_recs, b_out = run({"enabled": False, "max_gap_frames": None,
                         "court_distance_threshold_m": None,
                         "ambiguity_margin": None})
    assert a_recs == b_recs, "the shipped disabled cross_shot block changed the output"
    assert a_out == b_out


def test_a_disabled_policy_never_matches_and_reports_why():
    p = CrossShotPolicy({"enabled": False})
    d = p.evaluate_pair(CourtProfile.from_positions([(1, 1)] * 5),
                        CourtProfile.from_positions([(1, 1)] * 5),
                        describe_gap(10, 20, [15], []))
    assert d.accepted is False and d.reason == X.XR_DISABLED
    assert d.score is None


# ================================================ 2. cross-shot disabled by default
def test_cross_shot_is_disabled_by_default_and_every_threshold_is_null():
    d = resolve_identity_config({})["cross_shot"]
    assert d["enabled"] is False
    for k in ("max_gap_frames", "court_distance_threshold_m", "ambiguity_margin"):
        assert d[k] is None, f"{k} shipped with a value that was never measured"


def test_the_shipped_production_config_has_cross_shot_off_and_unmeasured():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    xs = resolve_identity_config(cfg)["cross_shot"]
    assert xs["enabled"] is False
    assert xs["max_gap_frames"] is None
    assert xs["court_distance_threshold_m"] is None
    assert xs["ambiguity_margin"] is None
    assert resolve_identity_config(cfg)["same_shot"]["enabled"] is True


def test_enabling_cross_shot_without_measured_thresholds_is_a_hard_error():
    try:
        resolve_identity_config({"identity": {"cross_shot": {"enabled": True}}})
    except ConfigError as e:
        assert "null" in str(e) and "zero confirmed SAME_PLAYER" in str(e)
    else:
        raise AssertionError("an unmeasured cross-shot policy was allowed to be enabled")


def test_an_enabled_but_unmeasured_policy_refuses_every_pair():
    """NOT_MEASURED is a real state, not a synonym for disabled: it is reachable by
    constructing the policy directly, and it must refuse loudly rather than default."""
    p = CrossShotPolicy({"enabled": True})
    assert p.state == "NOT_MEASURED" and p.usable is False
    d = p.evaluate_pair(CourtProfile.from_positions([(1, 1)] * 5),
                        CourtProfile.from_positions([(1, 1)] * 5),
                        describe_gap(10, 20, [15], []))
    assert d.reason == X.XR_NOT_MEASURED


def test_the_two_cross_boundary_policies_cannot_both_be_enabled():
    try:
        resolve_identity_config({"identity": {
            "cross_shot": dict(MEASURED),
            "across_shot_boundary": {"enabled": True}}})
    except ConfigError as e:
        assert "both true" in str(e)
    else:
        raise AssertionError("two policies were allowed to own the same decision")


def test_cross_shot_requires_same_shot():
    try:
        resolve_identity_config({"identity": {"cross_shot": dict(MEASURED),
                                              "same_shot": {"enabled": False}}})
    except ConfigError as e:
        assert "requires identity.same_shot.enabled" in str(e)
    else:
        raise AssertionError("cross-shot was allowed to run without the path it extends")


# ================================================= 3. cross-shot candidate generation
def test_absence_of_a_candidate_is_not_reported_as_a_rejection():
    """
    Regression. On a clip with NO camera cuts the cross-shot path has nothing to say
    about a new track, so its source must stay NEW_IDENTITY. Publishing
    CROSS_SHOT_REJECTED there claims a refusal that never happened, and "absence and
    rejection must be distinguishable" is the whole point of the reason vocabulary.

    The A/B caught this on `edwin_720p`, which contains zero boundaries and still
    reported three CROSS_SHOT_REJECTED records.
    """
    m = manager(MEASURED)
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    for f in range(6, 16):                      # new track, no boundary anywhere
        m.update(f, [T(2, box(900, 500), (8.0, 9.0))], True, 0)
    ev = [e for e in m.events if e["new_track_id"] == 2]
    assert ev, "the new track never produced an assignment event"
    assert ev[0]["identity_source"] == "NEW_IDENTITY", (
        f"a track on a cut-free clip reported {ev[0]['identity_source']!r} - absence of "
        f"a candidate was published as a rejection")
    # `cross_shot_events` is a BOUNDED DEQUE, not a list - comparing it to [] is always
    # False. Assert on the counter, which is also the number `stats()` publishes.
    assert m.cross_shot_pairs_considered == 0


def test_a_real_cross_shot_refusal_is_reported_as_one():
    """The other half of the pair above: when a candidate WAS evaluated and refused, the
    source must say so rather than silently reading as an ordinary new identity."""
    m = manager({**MEASURED, "allow_dissolve": False})
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    m.update(6, [], True, 0, is_shot_boundary=True, is_dissolve=True)
    for f in range(7, 16):
        m.update(f, [T(2, box(505, 500), (3.1, 4.0))], True, 1)
    ev = [e for e in m.events if e["new_track_id"] == 2]
    assert ev and ev[0]["identity_source"] == "CROSS_SHOT_REJECTED"
    assert ev[0]["path"] == "cross_shot"
    assert any(e["reason"] == X.XR_BOUNDARY_TYPE for e in m.cross_shot_events)


def test_a_candidate_pair_is_generated_only_across_a_boundary():
    """A new track born in the same shot with no transition in the gap is the SAME-shot
    path's business and must never reach the cross-shot candidate generator."""
    m = manager(MEASURED)
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    for f in range(6, 12):
        m.update(f, [T(2, box(505, 500), (3.1, 4.0))], True, 0)
    assert m.cross_shot_pairs_considered == 0, \
        "a same-shot birth was offered to the cross-shot generator"


def test_a_boundary_in_the_gap_produces_a_candidate_pair_with_its_context():
    m = manager(MEASURED)
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    m.update(6, [], True, 0, is_shot_boundary=True)
    for f in range(7, 14):
        m.update(f, [T(2, box(505, 500), (3.2, 4.1))], True, 1)
    ev = m.cross_shot_events
    assert ev, "a cross-shot pair was never considered"
    e = ev[0]
    for k in ("boundary_type", "gap_frames", "new_track_id", "old_stable_player_id",
              "court_distance_m", "reason", "accepted"):
        assert k in e, f"the candidate record is missing {k!r}"
    assert e["boundary_type"] == X.BOUNDARY_HARD_CUT


# ============================================================ 4/5/6/7 boundary types
def test_hard_cut_is_permitted_and_dissolve_is_not_by_default():
    p = CrossShotPolicy(MEASURED)
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    cut = p.evaluate_pair(near, near, describe_gap(10, 20, [15], []))
    dis = p.evaluate_pair(near, near, describe_gap(10, 20, [15], [15]))
    assert cut.accepted is True
    assert dis.accepted is False and dis.reason == X.XR_BOUNDARY_TYPE


def test_a_dissolve_outranks_a_hard_cut_in_the_same_gap():
    """The detector's least certain transition wins, because a graphic wipe into
    unrelated footage is the failure that matters."""
    ev = describe_gap(10, 30, [15, 25], [25])
    assert ev.boundary_type == X.BOUNDARY_DISSOLVE
    assert ev.n_boundaries == 2


def test_a_boundary_on_the_old_tracks_last_frame_is_not_in_the_gap():
    """Half-open on the left: that boundary belongs to the shot the track lived in."""
    assert describe_gap(10, 20, [10], []).boundary_type == X.BOUNDARY_NONE
    assert describe_gap(10, 20, [20], []).boundary_type == X.BOUNDARY_HARD_CUT


def test_replay_graphic_and_unrelated_scenes_are_rejected():
    p = CrossShotPolicy(MEASURED)
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    for scene in X.SCENE_REJECT_WITHOUT_EVIDENCE:
        ev = describe_gap(10, 20, [15], [])
        ev.scene = scene
        d = p.evaluate_pair(near, near, ev)
        assert d.accepted is False and d.reason == X.XR_SCENE_UNVERIFIED, \
            f"identity was carried through {scene}"


def test_production_never_claims_to_know_the_scene():
    """The detector emits two boundary kinds and classifies no content. A reason code
    that cannot be produced by the running system would be a lie in the schema."""
    ev = describe_gap(10, 20, [15], [])
    assert ev.scene == X.SCENE_UNKNOWN
    assert set(X.DETECTED_BOUNDARY_TYPES) == {
        X.BOUNDARY_NONE, X.BOUNDARY_HARD_CUT, X.BOUNDARY_DISSOLVE}
    assert X.SCENE_REPLAY in X.ANNOTATED_SCENE_TYPES
    assert X.SCENE_REPLAY not in X.DETECTED_BOUNDARY_TYPES


# ============================================================== 8/9. court geometry
def test_an_invalid_court_at_either_end_is_unknown_and_never_a_large_distance():
    assert profile_distance(CourtProfile(), CourtProfile.from_positions([(1, 1)])) is None
    assert profile_distance(CourtProfile.from_positions([(1, 1)]), CourtProfile()) is None


def test_missing_court_geometry_rejects_rather_than_guesses():
    p = CrossShotPolicy(MEASURED)
    good = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    d = p.evaluate_pair(good, CourtProfile(n_observations=5), describe_gap(10, 20, [15], []))
    assert d.accepted is False
    assert d.reason in (X.XR_COURT_INVALID, X.XR_COURT_UNKNOWN)
    assert d.court_distance_m is None, "a missing homography produced a distance"


def test_a_sticky_stale_court_position_never_enters_the_cross_shot_profile():
    """`Track.court_xy` keeps its last solved value when the homography stops
    validating. Padding a profile with that stale point would make its median look
    confident about a position nobody measured."""
    m = manager(MEASURED)
    for f in range(4):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    for f in range(4, 10):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], False, 0)   # court INVALID
    prof = m.profiles[1]
    assert len(prof.court_valid_positions) == 4, \
        "court-invalid frames leaked into the cross-shot position history"
    assert len(prof.court_position_history) == 10, \
        "the same-shot history was altered by the cross-shot addition"


# ==================================================================== 10. long gap
def test_a_gap_beyond_the_window_is_rejected_on_the_gap_not_the_distance():
    p = CrossShotPolicy(MEASURED)
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    d = p.evaluate_pair(near, near, describe_gap(0, 500, [10], []))
    assert d.accepted is False and d.reason == X.XR_GAP_TOO_LONG
    assert d.court_distance_m is None, \
        "a structural rejection quoted a distance as its cause"


# ============================================ 11/12. multiple players, one-to-one
def test_one_identity_can_never_be_given_to_two_new_tracks():
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    far = CourtProfile.from_positions([(9.0, 9.0)] * 5)
    # two new tracks, both closest to the SAME old identity
    dec = {
        (0, 0): p.evaluate_pair(near, near, ev),
        (1, 0): p.evaluate_pair(near, CourtProfile.from_positions([(1.5, 1.0)] * 5), ev),
        (1, 1): p.evaluate_pair(far, CourtProfile.from_positions([(9.2, 9.0)] * 5), ev),
    }
    out = p.assign(dec, n_new=2, n_old=2)
    taken = [j for j, st, _s in out.values() if st == X.XS_MATCHED]
    assert len(taken) == len(set(taken)), "one old identity was assigned twice"


def test_the_assignment_is_global_not_greedy():
    """A greedy sweep gives new-0 its best candidate and leaves new-1 unmatched; the
    globally consistent solution matches both."""
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])

    def prof(x):
        return CourtProfile.from_positions([(x, 0.0)] * 5)

    dec = {
        (0, 0): p.evaluate_pair(prof(0.0), prof(0.1), ev),    # very close
        (0, 1): p.evaluate_pair(prof(1.0), prof(0.1), ev),    # close
        (1, 1): p.evaluate_pair(prof(1.0), prof(1.1), ev),    # very close
    }
    out = p.assign(dec, n_new=2, n_old=2)
    assert out[0][1] == X.XS_MATCHED and out[0][0] == 0
    assert out[1][1] == X.XS_MATCHED and out[1][0] == 1


def test_an_unmatched_new_track_is_a_first_class_outcome():
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    far = p.evaluate_pair(CourtProfile.from_positions([(0.0, 0.0)] * 5),
                          CourtProfile.from_positions([(9.0, 9.0)] * 5), ev)
    out = p.assign({(0, 0): far}, n_new=1, n_old=1)
    assert out[0][1] == X.XS_NEW and out[0][0] is None


def test_player_count_can_only_reject_never_select():
    """STEP 9. Singles allows 2; a third accepted match is refused. Under `auto` there
    is no cap, because a broadcast frame legitimately contains officials and background
    players and guessing the format from the track count is exactly the inference this
    refuses to make."""
    ev = describe_gap(10, 20, [15], [])

    def board(p):
        def prof(x):
            return CourtProfile.from_positions([(x, 0.0)] * 5)
        return {(k, k): p.evaluate_pair(prof(k), prof(k + 0.1), ev) for k in range(3)}

    singles = CrossShotPolicy({**MEASURED, "player_format": "singles"})
    assert singles.max_players() == 2
    out = singles.assign(board(singles), n_new=3, n_old=3)
    assert sum(1 for _j, st, _s in out.values() if st == X.XS_MATCHED) == 2
    assert sum(1 for _j, st, _s in out.values() if st == X.XS_NEW) == 1

    auto = CrossShotPolicy(MEASURED)
    assert auto.max_players() is None
    out = auto.assign(board(auto), n_new=3, n_old=3)
    assert sum(1 for _j, st, _s in out.values() if st == X.XS_MATCHED) == 3

    doubles = CrossShotPolicy({**MEASURED, "player_format": "doubles"})
    assert doubles.max_players() == 4
    out = doubles.assign(board(doubles), n_new=3, n_old=3)
    assert sum(1 for _j, st, _s in out.values() if st == X.XS_MATCHED) == 3


def test_a_decision_outside_the_declared_board_is_an_error_not_a_silent_drop():
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    d = p.evaluate_pair(near, near, ev)
    try:
        p.assign({(0, 5): d}, n_new=1, n_old=1)
    except ValueError as e:
        assert "outside the declared" in str(e)
    else:
        raise AssertionError("an out-of-range candidate index was silently ignored")


# ============================================================ 13. ambiguity rejection
def test_two_near_tied_candidates_resolve_to_ambiguous_not_to_the_best_one():
    """The real measured failure mode: the top two candidates for a new track are the
    two players on the same side of the net, 0.02 m apart in court distance."""
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    new = CourtProfile.from_positions([(0.0, 0.0)] * 5)
    a = p.evaluate_pair(CourtProfile.from_positions([(0.500, 0.0)] * 5), new, ev)
    b = p.evaluate_pair(CourtProfile.from_positions([(0.523, 0.0)] * 5), new, ev)
    assert a.accepted and b.accepted
    assert abs(a.score - b.score) < MEASURED["ambiguity_margin"]
    out = p.assign({(0, 0): a, (0, 1): b}, n_new=1, n_old=2)
    assert out[0][1] == X.XS_AMBIGUOUS and out[0][0] is None, \
        "a near-tie was forced onto its best candidate"


def test_a_clear_winner_is_not_made_ambiguous():
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    new = CourtProfile.from_positions([(0.0, 0.0)] * 5)
    a = p.evaluate_pair(CourtProfile.from_positions([(0.1, 0.0)] * 5), new, ev)
    b = p.evaluate_pair(CourtProfile.from_positions([(1.9, 0.0)] * 5), new, ev)
    out = p.assign({(0, 0): a, (0, 1): b}, n_new=1, n_old=2)
    assert out[0][1] == X.XS_MATCHED and out[0][0] == 0


# ================================= 14/15. tentative and predicted-only observations
def test_a_tentative_track_never_creates_a_cross_shot_match():
    m = manager(MEASURED)
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    m.update(6, [], True, 0, is_shot_boundary=True)
    for f in range(7, 16):
        m.update(f, [T(2, box(505, 500), (3.1, 4.0), confirmed=False)], True, 1)
    assert m.by_track.get(2) is None, "a tentative track was given a stable identity"
    assert all(e["new_track_id"] != 2 for e in m.cross_shot_events)


def test_a_predicted_only_track_never_creates_a_cross_shot_match():
    m = manager(MEASURED)
    for f in range(6):
        m.update(f, [T(1, box(500, 500), (3.0, 4.0))], True, 0)
    m.update(6, [], True, 0, is_shot_boundary=True)
    for f in range(7, 16):
        m.update(f, [T(2, box(505, 500), (3.1, 4.0), source="predicted")], True, 1)
    assert m.by_track.get(2) is None, \
        "a track the detector never saw was given a stable identity"


def test_an_unconfirmed_track_is_refused_at_the_policy_boundary_too():
    """The manager already filters to confirmed births, so this guard cannot fire from
    production. It exists because the policy is also called directly by offline
    evaluation, and it is tested so it is exercised code rather than a reason code that
    can never occur."""
    p = CrossShotPolicy(MEASURED)
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    d = p.evaluate_pair(near, near, describe_gap(10, 20, [15], []),
                        new_track_confirmed=False)
    assert d.accepted is False and d.reason == X.XR_NOT_CONFIRMED


def test_every_declared_rejection_code_is_reachable():
    """STEP: do not create reason codes that cannot actually occur. Each code below is
    produced by an input constructed here; the two configuration codes come from the
    policy's own states."""
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    near = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    far = CourtProfile.from_positions([(9.0, 9.0)] * 5)
    thin = CourtProfile.from_positions([(1.0, 1.0)])
    scene_ev = describe_gap(10, 20, [15], [])
    scene_ev.scene = X.SCENE_REPLAY
    seen = {
        CrossShotPolicy({"enabled": False}).evaluate_pair(near, near, ev).reason,
        CrossShotPolicy({"enabled": True}).evaluate_pair(near, near, ev).reason,
        p.evaluate_pair(near, near, describe_gap(10, 20, [], [])).reason,
        p.evaluate_pair(near, near, describe_gap(0, 500, [10], [])).reason,
        p.evaluate_pair(near, near, describe_gap(10, 20, [15], [15])).reason,
        p.evaluate_pair(near, near, scene_ev).reason,
        p.evaluate_pair(near, CourtProfile(n_observations=5), ev).reason,
        p.evaluate_pair(thin, near, ev).reason,
        p.evaluate_pair(near, thin, ev).reason,
        p.evaluate_pair(near, near, ev, new_track_confirmed=False).reason,
        p.evaluate_pair(near, far, ev).reason,
    }
    seen.discard(None)
    unreachable = set(X.CROSS_SHOT_REJECTIONS) - seen - {
        X.XR_AMBIGUOUS, X.XR_PLAYER_COUNT, X.XR_NO_CANDIDATE, X.XR_COURT_UNKNOWN}
    assert not unreachable, f"declared but unreachable rejection codes: {unreachable}"
    # the four excluded above are produced by the ASSIGNMENT stage, not by a single
    # pair, and are covered by the ambiguity, player-count and no-candidate tests.


def test_too_few_observations_rejects_on_each_side_distinctly():
    p = CrossShotPolicy(MEASURED)
    ev = describe_gap(10, 20, [15], [])
    ok = CourtProfile.from_positions([(1.0, 1.0)] * 5)
    thin = CourtProfile.from_positions([(1.0, 1.0)])
    assert p.evaluate_pair(thin, ok, ev).reason == X.XR_TOO_FEW_OBS_OLD
    assert p.evaluate_pair(ok, thin, ev).reason == X.XR_TOO_FEW_OBS_NEW


# ============================================================ 16. bounded memory
def test_dead_track_bookkeeping_is_bounded_over_a_long_run():
    """
    REGRESSION for the defect the 54,000-frame soak found.

    `_retire` used to drop a profile only when its track was absent from `by_track`, but
    a track that was ever given a stable id stays there for as long as its identity
    lives. On footage where a few identities absorb thousands of successive tracks,
    nothing was ever dropped: the soak measured 2,344 retained profiles and +10.4 MB of
    identity-layer allocation over the second half alone.

    The four A/B clips are 150-180 frames and could not have shown it, which is why this
    test drives 3,000 frames of constant track churn across cuts.
    """
    m = manager(MEASURED)
    nid, shot = 100, 0
    for f in range(3000):
        cut = f % 150 == 0 and f > 0
        if cut:
            shot += 1
        if f % 90 == 0 and f > 0:
            nid += 2
        tracks = [T(nid, box(400, 500), (3.0, 4.0)),
                  T(nid + 1, box(900, 500), (8.0, 9.0))]
        m.update(f, tracks, True, shot, is_shot_boundary=cut)
    assert len(m.profiles) <= 16, f"profiles grew to {len(m.profiles)}"
    assert len(m.by_track) <= 16, f"by_track grew to {len(m.by_track)}"
    assert len(m.identities) <= m.max_retained
    # the diagnostic logs are bounded too, and the TRUE totals stay available
    assert len(m.events) <= m.event_log_capacity
    assert len(m.cross_shot_events) <= m.event_log_capacity
    assert m.events_recorded >= len(m.events), \
        "the true assignment total was lost when the log was capped"
    assert m.stats()["events"] == m.events_recorded


def test_the_cross_shot_profile_memory_is_bounded():
    m = manager(MEASURED, profile_history=8)
    for f in range(400):
        m.update(f, [T(1, box(500 + (f % 30), 500), (3.0 + (f % 7) * 0.1, 4.0))],
                 True, 0)
    prof = m.profiles[1]
    assert len(prof.court_valid_positions) <= 8
    assert len(prof.court_valid_frames) == len(prof.court_valid_positions)
    assert len(prof.representative_boxes) <= 8


def test_a_court_profile_reports_its_spread_rather_than_hiding_it():
    still = CourtProfile.from_positions([(1.0, 1.0)] * 6)
    moving = CourtProfile.from_positions([(0.0, 0.0), (2.0, 0.0), (4.0, 0.0),
                                          (6.0, 0.0)])
    assert still.spread_m == 0.0
    assert moving.spread_m > 1.0, \
        "a profile covering four metres reported no spread"


# ==================================== 17/18/19. ids, track mutation, schema contract
def test_no_duplicate_stable_ids_are_live_in_one_frame():
    m = manager(MEASURED)
    for f in range(8):
        m.update(f, [T(1, box(400, 500), (3.0, 4.0)),
                     T(2, box(900, 500), (7.0, 9.0))], True, 0)
    m.update(8, [], True, 0, is_shot_boundary=True)
    recs = {}
    for f in range(9, 20):
        recs = m.update(f, [T(3, box(405, 500), (3.1, 4.0)),
                            T(4, box(905, 500), (7.1, 9.0))], True, 1)
    ids = [r["stable_player_id"] for r in recs.values()
           if r["stable_player_id"] is not None]
    assert len(ids) == len(set(ids)), f"a stable id was live on two players: {ids}"


def test_the_identity_layer_never_mutates_a_track_id():
    m = manager(MEASURED)
    seen = []
    for f in range(8):
        tr = [T(1, box(400, 500), (3.0, 4.0))]
        r = m.update(f, tr, True, 0)
        seen.append((tr[0].track_id, sorted(r)))
    assert all(t == 1 and k == [1] for t, k in seen)


def test_the_new_vocabulary_is_additive_and_agrees_across_the_three_modules():
    """Every previously legal value stays legal, and the schema, evidence.py and
    cross_shot.py cannot drift apart."""
    for v in ("NEW", "ACTIVE", "LOST", "CANDIDATE_FOR_CONTINUATION", "MATCHED",
              "AMBIGUOUS", "CLOSED"):
        assert v in S.IDENTITY_STATES
    for v in ("TRACK_CONTINUITY", "TEMPORAL_SPATIAL_MATCH", "APPEARANCE_MATCH",
              "MULTI_EVIDENCE_MATCH", "NEW_IDENTITY", "AMBIGUOUS", "UNKNOWN"):
        assert v in S.IDENTITY_SOURCES
    assert set(S.IDENTITY_STATES) == set(EV.IDENTITY_STATES)
    assert set(S.IDENTITY_SOURCES) == set(EV.IDENTITY_SOURCES)
    assert X.XS_CANDIDATE in S.IDENTITY_STATES
    assert X.SRC_CROSS_SHOT_COURT_MATCH in S.IDENTITY_SOURCES
    assert X.SRC_CROSS_SHOT_REJECTED in S.IDENTITY_SOURCES


def test_a_cross_shot_record_still_satisfies_the_identity_contract():
    m = manager(MEASURED)
    for f in range(8):
        m.update(f, [T(1, box(400, 500), (3.0, 4.0))], True, 0)
    m.update(8, [], True, 0, is_shot_boundary=True)
    recs = {}
    for f in range(9, 18):
        recs = m.update(f, [T(2, box(405, 500), (3.1, 4.0))], True, 1)
    assert recs, "the run produced no identity records to validate"
    for r in recs.values():
        court = S.make_court(False, reason_invalid="test")
        pl = S.make_player(2, (10, 10, 50, 120), 0.9, "detected", True, identity=r)
        rec = S.make_frame_record("v", 0, 0.0, court, [pl], [], None,
                                  {k: "ok" for k in S.COMPONENTS})
        S.validate(rec)
        assert r["global_player_id"] is None


def test_the_score_is_not_called_a_probability_and_is_bounded():
    p = CrossShotPolicy(MEASURED)
    for d in (0.0, 0.5, 2.0, 10.0, 1000.0):
        s = p.score_from_distance(d)
        assert 0.0 < s <= 1.0
    assert p.score_from_distance(2.0) == 0.5, \
        "the score is documented as exactly 0.5 at the threshold"
    assert p.score_from_distance(None) is None
    assert "identity_confidence" not in json.dumps(p.to_dict())


# ============================ STEP 11/12: no ReID and no pose in the cross-shot path
def test_the_cross_shot_path_uses_no_appearance_and_no_pose():
    """STEP 11 and 12 are structural here, not configuration: the cross-shot module
    imports neither the embedder nor anything pose-related, and its decision function
    takes only court profiles and gap evidence. Asserted on the source so that adding
    such a dependency later fails this test rather than passing review."""
    import inspect
    src = inspect.getsource(X)
    for banned in ("appearance", "embedder", "cosine", "reid",
                   "keypoint", "wrist", "racket_hand", "forehand", "backhand"):
        assert banned not in src.lower().replace("no appearance", "").replace(
            "appearance/reid", ""), \
            f"the cross-shot policy references {banned!r}"
    params = inspect.signature(X.CrossShotPolicy.evaluate_pair).parameters
    assert set(params) - {"self"} == {"old_profile", "new_profile", "gap",
                                      "new_track_confirmed"}


def test_appearance_stays_experimental_and_disabled_in_production():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"),
              encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    ident = resolve_identity_config(cfg)
    assert ident["appearance"]["mode"] == "disabled"
    assert ident["global_identity"]["enabled"] is False
    with open(os.path.join(HERE, "CROSS_SHOT_IDENTITY_MODEL.json"),
              encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["related"]["same_shot_model"] == "identity_model.json"


# ============================================================ 20. failure isolation
def test_a_cross_shot_failure_degrades_identity_only_and_loses_no_frame():
    """
    STEP 23. A raise inside the cross-shot path must reach the pipeline's guard, which
    nulls the identity field for that frame and lets perception continue.

    The failure is injected on the CLASS, not on an instance. `run()` constructs the
    manager itself, so an instance patch applied beforehand is silently discarded and the
    injected failure never fires - a trap that made an earlier isolation check pass for
    the wrong reason. `injected_failure_actually_fired` is asserted so that cannot recur.
    """
    import copy
    import src.unified_pipeline as UP
    from player_tracking.config import load_config
    from src.tests.test_identity import FakeCourt, FakeNone, FakePerson, synth_video

    conf = {
        "runtime": {"chunk": 5, "fp16": False, "device": "cpu", "stride": 1,
                    "isolate_component_failures": True},
        "video": {"start_sec": 0.0, "seconds": 0.0},
        "court": {"enabled": True, "emit_keypoints": False},
        "players": {"include_non_players": False, "enable_recovery": True,
                    "enable_continuity_lifecycle": True},
        "racket": {"enabled": False}, "shuttle": {"enabled": False,
                                                  "keep_best_only": True},
        "output": {}, "benchmark": {"enabled": False, "cuda_sync": False},
        "identity": copy.deepcopy({
            "enabled": True, "model_file": "identity_model.json",
            "same_shot": {"enabled": True}, "cross_shot": dict(MEASURED),
            "across_shot_boundary": {"enabled": False},
        }),
    }
    orig = (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
            UP.ShuttleComponent)
    UP.CourtComponent = lambda *a, **k: FakeCourt(valid=True)
    UP.PersonComponent = lambda *a, **k: FakePerson()
    UP.RacketComponent = lambda *a, **k: FakeNone()
    UP.ShuttleComponent = lambda *a, **k: FakeNone()
    fired = {"n": 0}
    real_assign = StableIdentityManager._cross_shot_assignment
    real_cands = StableIdentityManager._cross_shot_candidates

    def boom(*_a, **_k):
        fired["n"] += 1
        raise RuntimeError("cross-shot exploded")

    try:
        pipe = UP.UnifiedPerceptionPipeline(conf, load_config())
        recs = []
        StableIdentityManager._cross_shot_assignment = boom
        # Force the cross-shot path to be reached on every birth, so the injected
        # failure does not depend on the synthetic clip happening to contain a cut.
        StableIdentityManager._cross_shot_candidates = lambda *a, **k: [None]
        try:
            meta = pipe.run(synth_video(), on_record=recs.append)
        finally:
            StableIdentityManager._cross_shot_assignment = real_assign
            StableIdentityManager._cross_shot_candidates = real_cands
    finally:
        (UP.CourtComponent, UP.PersonComponent, UP.RacketComponent,
         UP.ShuttleComponent) = orig

    assert fired["n"] > 0, \
        "injected_failure_actually_fired is FALSE - the test proves nothing"
    assert recs, "the run produced no frames at all"
    # THE INVARIANT: no frame and no player is lost, and the frames the failure touched
    # publish an explicit null rather than a stale or invented identity.
    assert all("players" in r for r in recs)
    assert any(p["identity"] is None
               for r in recs for p in r["players"]), \
        "the failure fired but no record degraded to a null identity"
    for r in recs:
        for p in r["players"]:
            assert "identity" in p, "a failing identity layer removed the field entirely"
    assert meta["component_failures"]["failure_counts"].get("identity", 0) > 0
    assert "cross-shot exploded" in \
        meta["component_failures"]["first_error_per_component"]["identity"]


def test_court_failure_yields_a_refusal_rather_than_a_dropped_player():
    m = manager(MEASURED)
    recs = {}
    for f in range(10):
        recs = m.update(f, [T(1, box(400, 500), None)], False, 0)
    assert 1 in recs, "a court failure removed the player from the output"
    assert recs[1]["stable_player_id"] is None or isinstance(
        recs[1]["stable_player_id"], str)


# ================================================ 21. unseen video / real corpus run
def test_the_mined_cross_shot_corpus_is_single_video_and_has_no_positives():
    """The two facts the production decision rests on, pinned so a future change to the
    miner cannot quietly alter them without this failing."""
    base = os.path.join(HERE, "outputs", "cross_shot")
    with open(os.path.join(base, "candidates", "feasibility.json"),
              encoding="utf-8") as f:
        feas = json.load(f)
    with open(os.path.join(base, "labels", "pass1.json"), encoding="utf-8") as f:
        labels = json.load(f)
    videos = {k for k, v in feas["candidates_by_video"].items() if v}
    assert videos == {"video1"}, f"the corpus is no longer single-video: {videos}"
    assert feas["split_requirement"][
        "video_disjoint_three_way_split_possible"] is False
    assert labels["counts"].get("SAME_PLAYER", 0) == 0
    assert labels["blind"] is False, \
        "the labelling pass claims a blindness it did not have"


def test_the_model_artefact_records_not_measured_rather_than_a_guess():
    with open(os.path.join(HERE, "CROSS_SHOT_IDENTITY_MODEL.json"),
              encoding="utf-8") as f:
        doc = json.load(f)
    assert doc["status"] == "NOT_MEASURED"
    assert doc["decision"] == "DO_NOT_SHIP"
    assert doc["enabled"] is False
    for k in ("max_gap_frames", "court_distance_threshold_m", "ambiguity_margin"):
        assert doc["parameters"][k] is None
    assert doc["which_parameters_are_calibrated"]["calibrated"] == []


# ====================================================== 22. the blind-label guard
def test_the_blind_guard_rejects_every_forbidden_field():
    from player_tracking.cross_shot_groundtruth import (BANNED_IN_PACKET,
                                                        CrossShotEpisode, assert_blind)
    ep = CrossShotEpisode(
        episode_id="xs_test", video_id="v", segment_id="s",
        old_track_id=1, new_track_id=2, old_track_start=0, old_track_end=10,
        new_track_start=20, new_track_end=40, gap_frames=10,
        shot_id_old=0, shot_id_new=1,
        boundary={"boundary_type": "HARD_CUT"},
        court={"profile_court_distance_m": 0.4},
        strata={"gap": "short"})
    assert_blind(ep.blind())                      # the real packet must pass
    for field in ("court_distance_m", "identity_score", "boundary_type",
                  "strata", "prediction", "stable_player_id"):
        leaky = dict(ep.blind())
        leaky["debug"] = {"nested": {field: 1}}   # nested, to prove depth is covered
        try:
            assert_blind(leaky)
        except AssertionError:
            pass
        else:
            raise AssertionError(f"the blind guard let {field!r} through")
    assert "matched" in BANNED_IN_PACKET and "match" not in BANNED_IN_PACKET, \
        ("a bare 'match' ban rejects the legitimate MATCH_PLAY scene option - the guard "
         "caught exactly this on its first run")


def test_the_scene_question_the_packet_asks_is_not_an_answer_it_supplies():
    from player_tracking.cross_shot_groundtruth import CrossShotEpisode
    ep = CrossShotEpisode(
        episode_id="e", video_id="v", segment_id="s", old_track_id=1, new_track_id=2,
        old_track_start=0, old_track_end=10, new_track_start=20, new_track_end=40,
        gap_frames=10, shot_id_old=0, shot_id_new=1)
    b = ep.blind()
    assert b["also_record_intervening_scene"] == list(X.ANNOTATED_SCENE_TYPES)
    assert "scene" not in b, "the packet told the annotator what the scene was"


# =============================== 23/24. frozen-test lock and threshold provenance
def test_the_mining_window_is_declared_and_wider_than_any_shippable_policy():
    from player_tracking.cross_shot_groundtruth import MINING_RULE
    w = MINING_RULE["windows"]
    assert w["max_total_gap_frames"] == 300
    assert "why_these_windows" in MINING_RULE
    assert "must be narrower than 300" in MINING_RULE["why_these_windows"]["principle"]


def test_no_threshold_was_selected_on_any_test_split():
    """There is nothing to protect a frozen test from here, and the artefact says so
    rather than asserting a discipline that was never exercised."""
    with open(os.path.join(HERE, "CROSS_SHOT_IDENTITY_MODEL.json"),
              encoding="utf-8") as f:
        doc = json.load(f)
    lock = doc["decision_lock"]
    assert lock["locked"] is True
    assert lock["frozen_test_used_for_selection"] is False
    assert "no selection to protect" in lock["note"].lower()
    assert doc["promotion_criteria"]["declared_before_evaluation"] is True


def test_the_promotion_criteria_actually_fail():
    """A promotion rule that nothing can fail is decoration. These four fail, and the
    verdict follows from them rather than from a preference."""
    with open(os.path.join(HERE, "CROSS_SHOT_IDENTITY_MODEL.json"),
              encoding="utf-8") as f:
        crit = json.load(f)["promotion_criteria"]
    failed = [k for k, v in crit.items()
              if isinstance(v, dict) and v.get("pass") is False]
    assert set(failed) >= {"C1_sufficient_cross_shot_ground_truth",
                           "C2_validation_and_frozen_test_are_video_disjoint"}
    assert "stays false" in crit["verdict"]


if __name__ == "__main__":
    run_module(dict(globals()), "test_cross_shot_identity")
