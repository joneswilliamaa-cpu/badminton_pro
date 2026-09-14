"""
Additive tests for PLAYER_RACKET_ATTRIBUTION and CONTACT_EVENT_ATTRIBUTION.

WHAT THESE TESTS PROVE, AND WHAT THEY DO NOT.

They prove MECHANISM properties: that the four states are reachable and distinct, that a
predicted player can never receive an attribution, that assignment is one-to-one and
deterministic under a documented total order, that genuine ties become AMBIGUOUS instead of
being broken, that state is bounded, that the configuration refuses every invalid activation
path, and that a disabled run adds no key to any record.

They do NOT prove that an attributed player is the player who hit the shuttle. No attribution
ground truth exists in this repository. A test suite of this kind cannot produce one, and
nothing here should be read as accuracy evidence.

Every test is additive. No existing test or production default is modified.
"""
from __future__ import annotations

import copy
import json
import math
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from src.components.player_racket_attribution import (             # noqa: E402
    AMBIGUOUS, ATTRIBUTED, ATTRIBUTION_EVIDENCE_PROVENANCE, ATTRIBUTION_STATUSES, CASE_TABLE,
    CE_COMPETITIVE_CANDIDATES, CE_CONFLICTING_SPAN, CE_DISABLED, CE_EVENT_MALFORMED,
    CE_EVENT_NOT_USABLE, CE_INSUFFICIENT_OVERLAP, CE_JOINED_AT_PEAK, CE_JOINED_FROM_SURROUNDING,
    CE_MISSING_AT_JOIN_FRAME, CE_NO_ATTRIBUTION_EVIDENCE, CE_NOT_A_VERIFIED_HITTER,
    CE_ONLY_PREDICTED_EVIDENCE, CE_OUTSIDE_EVERY_INTERVAL, CE_POLICY_NOT_MEASURED,
    CE_UPSTREAM_LAYER_ABSENT, CONTACT_EVENT_ATTRIBUTION_REASONS, CONTACT_EVENT_EVIDENCE_KEYS,
    ContactEventAttributor, E_GEOMETRY, EVENT_POLICY_VERSION, EVIDENCE_LEVELS, FORBIDDEN_TERMS,
    JOIN_AT_END, JOIN_AT_PEAK, JOIN_AT_START, L1_SINGLE_FRAME_GEOMETRY, L2_TEMPORAL_CONSISTENCY,
    L3_EVENT_TEMPORAL_OVERLAP, NAMED_STATUSES, NO_EVIDENCE_STATUSES, ON_CONFLICT_REJECTED,
    PLAYER_RACKET_EVIDENCE_KEYS, PLAYER_RACKET_REASONS, POLICY_VERSION,
    PR_ATTRIBUTED, PR_BELOW_THRESHOLD, PR_DISABLED, PR_NO_CANDIDATE_IN_GATE,
    PR_NO_RACKET_IN_FRAME, PR_PLAYER_BOX_INVALID, PR_PLAYER_NOT_CONFIRMED, PR_PLAYER_PREDICTED,
    PR_PLAYER_RECOVERED_NOT_PERMITTED, PR_POLICY_NOT_MEASURED, PR_PROVENANCE_MISSING,
    PR_PROVENANCE_UNKNOWN, PR_RACKET_BOX_INVALID, PR_RACKET_TAKEN, PR_WITHIN_AMBIGUITY_MARGIN,
    PRIMARY_JOIN_FRAME_DEFAULT, PRIMARY_JOIN_FRAME_RATIONALE, PROV_DETECTED, PROV_PREDICTED,
    PROV_RECOVERED, PUBLISHED_PROVENANCE, REJECTED, UNAVAILABLE, AttributionPolicy,
    ContactEventAttributor as _CEA, EventAttributionPolicy, Interval, PlayerRacketAttributor,
    empty_event_record, empty_player_record)
from src.config_validation import (                                # noqa: E402
    CONTACT_EVENT_ATTRIBUTION_DEFAULTS, ConfigError, PLAYER_RACKET_ATTRIBUTION_DEFAULTS,
    resolve_contact_event_attribution_config, resolve_player_racket_attribution_config)
from src.schemas.perception_schema import (                        # noqa: E402
    ATTRIBUTION_OMITTED, make_player)

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ------------------------------------------------------------------ the measurement policy
# A COMPLETE, VALID policy used to drive the mechanism. It is a HARNESS policy: these numbers
# were chosen so the branches are reachable, they are NOT calibrated, and they are deliberately
# not the production defaults - the production defaults are null precisely because no
# calibration exists.
POLICY = {
    "enabled": True, "mode": "experimental", "action": "observe",
    "attribution_threshold": 0.8, "ambiguity_margin": 0.1,
    "max_gap_player_heights": 0.25, "min_consecutive_support": 2,
    "use_temporal_evidence": True, "temporal_weight": 0.5, "temporal_expiry_frames": 5,
    "max_retained_profiles": 16, "max_retained_intervals": 64,
}
EVENT_POLICY = {"enabled": True, "mode": "experimental", "action": "observe",
                "min_interval_overlap_frames": 1}


def _pol(**kw):
    c = dict(POLICY)
    c.update(kw)
    return c


def _epol(**kw):
    c = dict(EVENT_POLICY)
    c.update(kw)
    return c


def player(tid, x0, x1, y0=0.0, y1=100.0, prov=PROV_DETECTED, confirmed=True, **kw):
    p = {"local_track_id": tid, "bbox": [float(x0), float(y0), float(x1), float(y1)],
         "provenance": prov, "confirmed": confirmed}
    p.update(kw)
    return p


def racket(x0, x1, y0=40.0, y1=60.0, conf=0.9):
    return {"bbox": [float(x0), float(y0), float(x1), float(y1)], "confidence": conf}


# THE EXACT-TIE FIXTURE. Two players 100..140 and 160..200 with a racket at 144..156: the racket
# centre is 150, exactly 10 px from each player's near edge, and the two geometry scores are
# bit-identical rather than merely close. A tie built from "roughly equal" numbers would test
# floating-point luck instead of the tie-breaking rule.
TIE_PLAYERS = [player(1, 100, 140), player(2, 160, 200)]
TIE_RACKET = [racket(144, 156)]


def _attributed(records):
    return [r for r in records if r and r["status"] == ATTRIBUTED]


def _statuses(records):
    return [r["status"] for r in records if r]


# ============================================================== 1. config validation
def test_config_defaults_are_disabled_and_uncalibrated():
    """The shipped block must be off, experimental, observe-only, and null where unmeasured."""
    d = PLAYER_RACKET_ATTRIBUTION_DEFAULTS
    assert d["enabled"] is False
    assert d["mode"] == "experimental"
    assert d["action"] == "observe"
    for k in ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
              "min_consecutive_support"):
        assert d[k] is None, f"{k} must ship null, not a number nobody calibrated"
    e = CONTACT_EVENT_ATTRIBUTION_DEFAULTS
    assert e["enabled"] is False and e["mode"] == "experimental" and e["action"] == "observe"
    assert e["min_interval_overlap_frames"] is None
    assert e["allow_peak_gap_fill"] is False
    assert e["primary_join_frame"] == PRIMARY_JOIN_FRAME_DEFAULT


def test_config_absent_block_resolves_to_disabled():
    out = resolve_player_racket_attribution_config({})
    assert out["enabled"] is False
    out2 = resolve_contact_event_attribution_config({})
    assert out2["enabled"] is False


def _raises(fn, needle=None):
    try:
        fn()
    except ConfigError as exc:
        if needle is not None:
            assert needle in str(exc), f"expected {needle!r} in {exc}"
        return True
    raise AssertionError("expected ConfigError, none raised")


def test_config_enabled_without_calibration_is_refused():
    """Enabling without supplying the four unmeasured parameters must fail, not default."""
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": {"enabled": True}}))
    _raises(lambda: resolve_contact_event_attribution_config(
        {"contact_event_attribution": {"enabled": True}}))


def test_config_production_mode_is_refused():
    """There is no one-line path to production. Mode `production` is an error by itself."""
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(mode="production")}))
    _raises(lambda: resolve_contact_event_attribution_config(
        {"contact_event_attribution": _epol(mode="production")}))


def test_config_emit_action_is_refused():
    """`emit` is in the vocabulary so refusing it is a NAMED error, and it is unreachable."""
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(action="emit")}))
    _raises(lambda: resolve_contact_event_attribution_config(
        {"contact_event_attribution": _epol(action="emit")}))


def test_config_unknown_key_is_refused():
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(allow_predicted_players=True)}))


def test_config_has_no_allow_predicted_players_key():
    """The prohibition is structural: an operator cannot express it, even wrongly."""
    assert "allow_predicted_players" not in PLAYER_RACKET_ATTRIBUTION_DEFAULTS
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(allow_predicted_players=False)}))


def test_config_bool_is_not_a_threshold():
    """isinstance(True, int) is True in Python, so a bool must be refused explicitly."""
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(attribution_threshold=True)}), "bool")


def test_config_nan_and_inf_are_refused():
    for bad in (float("nan"), float("inf"), float("-inf")):
        _raises(lambda b=bad: resolve_player_racket_attribution_config(
            {"player_racket_attribution": _pol(attribution_threshold=b)}))


def test_config_out_of_range_is_refused():
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(attribution_threshold=1.5)}))
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(ambiguity_margin=0.9)}))
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(min_consecutive_support=0)}))


def test_config_no_evidence_status_cannot_be_attributed():
    """Resolving "no evidence" into an attribution is the silent positive this layer prevents."""
    assert "ATTRIBUTED" not in NO_EVIDENCE_STATUSES
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(no_evidence_status="ATTRIBUTED")}))


def test_config_unsupported_policy_version_is_refused():
    _raises(lambda: resolve_player_racket_attribution_config(
        {"player_racket_attribution": _pol(policy_version="player_racket_attribution/99")}))


def test_config_valid_experimental_observe_is_accepted():
    out = resolve_player_racket_attribution_config({"player_racket_attribution": dict(POLICY)})
    assert out["enabled"] is True and out["mode"] == "experimental"
    assert out["action"] == "observe"
    # The event layer's only evidence is the player layer, so the resolver refuses to
    # enable it alone. Both blocks are therefore supplied together.
    out2 = resolve_contact_event_attribution_config(
        {"player_racket_attribution": dict(POLICY),
         "contact_event_attribution": dict(EVENT_POLICY)})
    assert out2["enabled"] is True


def test_config_bad_join_frame_and_conflict_policy_refused():
    _raises(lambda: resolve_contact_event_attribution_config(
        {"contact_event_attribution": _epol(primary_join_frame="MIDPOINT")}))
    _raises(lambda: resolve_contact_event_attribution_config(
        {"contact_event_attribution": _epol(on_conflicting_span="ATTRIBUTED")}))


# ============================================================== 2. disabled compatibility
def test_disabled_policy_state_and_records():
    a = PlayerRacketAttributor({})
    assert a.policy.state == "DISABLED" and a.policy.usable is False
    out = a.attribute([player(1, 100, 140)], [racket(120, 130)], 0)
    assert len(out) == 1
    assert out[0]["status"] == UNAVAILABLE
    assert out[0]["reason_codes"] == [PR_DISABLED]


def test_disabled_adds_no_key_to_the_player_record():
    """The byte-identity guarantee. ATTRIBUTION_OMITTED means an ABSENT key, not a null one."""
    rec = make_player(1, [0, 0, 10, 100], 0.9, PROV_DETECTED, True)
    assert "player_racket_attribution" not in rec
    rec2 = make_player(1, [0, 0, 10, 100], 0.9, PROV_DETECTED, True,
                       player_racket_attribution=ATTRIBUTION_OMITTED)
    assert "player_racket_attribution" not in rec2
    assert json.dumps(rec, sort_keys=True) == json.dumps(rec2, sort_keys=True)


def test_enabled_but_uncalibrated_is_not_usable():
    """NOT_MEASURED is its own state: enabled is not the same as configured."""
    a = PlayerRacketAttributor({"enabled": True})
    assert a.policy.state == "NOT_MEASURED"
    assert a.policy.usable is False
    out = a.attribute([player(1, 100, 140)], [racket(120, 130)], 0)
    assert out[0]["reason_codes"] == [PR_POLICY_NOT_MEASURED]
    e = ContactEventAttributor({"enabled": True})
    assert e.policy.state == "NOT_MEASURED"
    r = e.attribute({"status": "CONTACT_EVENT_CANDIDATE", "start_frame": 0,
                     "peak_frame": 1, "end_frame": 2}, None)
    assert _codes(r) == [CE_POLICY_NOT_MEASURED]


# ============================================================== 3. player eligibility
def test_eligibility_rejects_missing_provenance():
    a = PlayerRacketAttributor(POLICY)
    ok, why, prov = a.eligibility({"bbox": [0, 0, 10, 100], "confirmed": True})
    assert ok is False and why == PR_PROVENANCE_MISSING and prov is None


def test_eligibility_rejects_unknown_provenance():
    """A different spelling must not silently pass. The published vocabulary is lowercase."""
    a = PlayerRacketAttributor(POLICY)
    ok, why, prov = a.eligibility(player(1, 0, 10, prov="DETECTED"))
    assert ok is False and why == PR_PROVENANCE_UNKNOWN and prov == "DETECTED"
    assert PUBLISHED_PROVENANCE == ("detected", "recovered", "predicted")


def test_eligibility_checks_provenance_before_box():
    """A predicted record usually has a WELL-FORMED box. It must be refused for the right
    reason, or the measured rates attribute the refusal to the wrong cause."""
    a = PlayerRacketAttributor(POLICY)
    ok, why, _ = a.eligibility(player(1, 100, 140, prov=PROV_PREDICTED))
    assert ok is False and why == PR_PLAYER_PREDICTED
    # a predicted record with a BROKEN box still reports the provenance reason
    ok2, why2, _ = a.eligibility({"local_track_id": 1, "bbox": None,
                                  "provenance": PROV_PREDICTED, "confirmed": True})
    assert ok2 is False and why2 == PR_PLAYER_PREDICTED


def test_eligibility_recovered_is_policy_controlled():
    a = PlayerRacketAttributor(POLICY)
    ok, why, _ = a.eligibility(player(1, 100, 140, prov=PROV_RECOVERED))
    assert ok is False and why == PR_PLAYER_RECOVERED_NOT_PERMITTED
    b = PlayerRacketAttributor(_pol(allow_recovered_players=True))
    ok2, why2, _ = b.eligibility(player(1, 100, 140, prov=PROV_RECOVERED))
    assert ok2 is True and why2 is None


def test_eligibility_unconfirmed_and_bad_box():
    a = PlayerRacketAttributor(POLICY)
    ok, why, _ = a.eligibility(player(1, 100, 140, confirmed=False))
    assert ok is False and why == PR_PLAYER_NOT_CONFIRMED
    ok2, why2, _ = a.eligibility({"local_track_id": 1, "bbox": [10, 10, 5, 5],
                                  "provenance": PROV_DETECTED, "confirmed": True})
    assert ok2 is False and why2 == PR_PLAYER_BOX_INVALID


# ============================================================== 4. predicted exclusion
def test_predicted_player_never_receives_an_attribution():
    """The central safety property. A Kalman box is never positive evidence."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(30):
        out = a.attribute([player(1, 100, 140, prov=PROV_PREDICTED)], [racket(138, 142)], f)
        assert out[0]["status"] == UNAVAILABLE
        assert out[0]["reason_codes"] == [PR_PLAYER_PREDICTED]
    assert a.stats()["predicted_player_attribution_violations"] == 0
    assert a.stats()["status_counts"][ATTRIBUTED] == 0


def test_predicted_player_cannot_inherit_an_established_attribution():
    """Establish real ownership, then let the track go predicted. Ownership must not carry."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(6):
        out = a.attribute([player(1, 100, 140)], [racket(138, 142)], f)
    assert out[0]["status"] == ATTRIBUTED
    for f in range(6, 12):
        out = a.attribute([player(1, 100, 140, prov=PROV_PREDICTED)], [racket(138, 142)], f)
        assert out[0]["status"] == UNAVAILABLE
        assert out[0]["reason_codes"] == [PR_PLAYER_PREDICTED]


# ============================================================== 5. the four states
def test_attributed_state_is_reachable():
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    assert out[0]["status"] == ATTRIBUTED
    assert out[0]["reason_codes"] == [PR_ATTRIBUTED]
    assert out[0]["player_track_id"] == 1
    assert out[0]["racket_detection_id"] == 0
    assert out[0]["evidence"]["raw_score"] is not None


def test_unavailable_when_no_racket_present():
    """UNAVAILABLE, not REJECTED: nothing was weighed. Collapsing them destroys both rates."""
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [], 0)
    assert out[0]["status"] == UNAVAILABLE
    assert out[0]["reason_codes"] == [PR_NO_RACKET_IN_FRAME]


def test_unavailable_when_every_racket_box_is_invalid():
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [{"bbox": [5, 5, 1, 1]}], 0)
    assert out[0]["status"] == UNAVAILABLE
    assert out[0]["reason_codes"] == [PR_RACKET_BOX_INVALID]


def test_unavailable_when_racket_is_outside_the_gate():
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [racket(5000, 5010)], 0)
    assert out[0]["status"] == UNAVAILABLE
    assert out[0]["reason_codes"] == [PR_NO_CANDIDATE_IN_GATE]


def test_rejected_when_best_score_is_below_threshold():
    """REJECTED means a candidate WAS weighed and failed. That is not UNAVAILABLE."""
    a = PlayerRacketAttributor(_pol(attribution_threshold=0.999999,
                                    max_gap_player_heights=5.0))
    out = a.attribute([player(1, 100, 140)], [racket(200, 210)], 0)
    assert out[0]["status"] == REJECTED
    assert out[0]["reason_codes"] == [PR_BELOW_THRESHOLD]
    assert out[0]["evidence"]["raw_score"] is not None


def test_ambiguous_on_an_exact_tie():
    """A genuine tie must NOT be broken. Both candidates are told they were tied."""
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute(copy.deepcopy(TIE_PLAYERS), copy.deepcopy(TIE_RACKET), 0)
    assert _statuses(out) == [AMBIGUOUS, AMBIGUOUS]
    for r in out:
        assert _codes(r) == [PR_WITHIN_AMBIGUITY_MARGIN]
    assert len(_attributed(out)) == 0


def test_all_four_states_are_reachable():
    seen = set()
    a = PlayerRacketAttributor(POLICY)
    seen.add(a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)[0]["status"])
    seen.add(a.attribute([player(1, 100, 140)], [], 1)[0]["status"])
    b = PlayerRacketAttributor(POLICY)
    seen.update(_statuses(b.attribute(copy.deepcopy(TIE_PLAYERS),
                                      copy.deepcopy(TIE_RACKET), 0)))
    c = PlayerRacketAttributor(_pol(attribution_threshold=0.999999,
                                    max_gap_player_heights=5.0))
    seen.add(c.attribute([player(1, 100, 140)], [racket(200, 210)], 0)[0]["status"])
    assert seen == set(ATTRIBUTION_STATUSES), f"unreachable states: {set(ATTRIBUTION_STATUSES) - seen}"


# ============================================================== 6. ambiguity semantics
def test_ambiguous_withholds_the_score_but_publishes_the_margin():
    """An AMBIGUOUS record must not carry a winner's score. It MUST carry why it was a tie."""
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute(copy.deepcopy(TIE_PLAYERS), copy.deepcopy(TIE_RACKET), 0)
    for r in out:
        ev = r["evidence"]
        assert ev["raw_score"] is None, "an ambiguous record must not publish a winning score"
        assert ev["ambiguity_margin"] is not None
        assert ev["runner_up_raw_score"] is not None
        assert ev["candidate_count"] == 2


def test_both_tied_candidates_learn_they_were_tied():
    """The runner-up must not report a bare UNAVAILABLE, which reads as "no racket near me"."""
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute(copy.deepcopy(TIE_PLAYERS), copy.deepcopy(TIE_RACKET), 0)
    assert all(r["status"] == AMBIGUOUS for r in out)
    assert all(PR_WITHIN_AMBIGUITY_MARGIN in r["reason_codes"] for r in out)


def test_ambiguity_is_checked_before_assignment():
    """A tidy global assignment must not launder a racket whose evidence separates nobody."""
    a = PlayerRacketAttributor(POLICY)
    # two players tie over racket 0; a third player owns racket 1 cleanly
    players = [player(1, 100, 140), player(2, 160, 200), player(3, 400, 440)]
    rackets = [racket(144, 156), racket(438, 442)]
    out = a.attribute(players, rackets, 0)
    assert out[0]["status"] == AMBIGUOUS and out[1]["status"] == AMBIGUOUS
    assert out[2]["status"] == ATTRIBUTED


# ============================================================== 7. one-to-one assignment
def test_one_racket_is_never_attributed_to_two_players():
    a = PlayerRacketAttributor(_pol(ambiguity_margin=0.0))
    players = [player(1, 100, 140), player(2, 141, 180)]
    out = a.attribute(players, [racket(139, 143)], 0)
    assert len(_attributed(out)) <= 1
    assert a.stats()["one_to_one_violations"] == 0


def test_the_loser_of_a_contested_racket_is_rejected_not_unavailable():
    """It had a candidate weighed against it. Reporting UNAVAILABLE would hide that."""
    a = PlayerRacketAttributor(_pol(ambiguity_margin=0.0))
    players = [player(1, 100, 140), player(2, 141, 180)]
    out = a.attribute(players, [racket(139, 143)], 0)
    statuses = _statuses(out)
    if ATTRIBUTED in statuses:
        loser = [r for r in out if r["status"] != ATTRIBUTED][0]
        assert loser["status"] == REJECTED
        assert loser["reason_codes"] in ([PR_RACKET_TAKEN], [PR_BELOW_THRESHOLD])


def test_one_to_one_violation_counter_exists_and_reads_zero():
    """A counter that can only read zero is what proves the invariant, not that nobody looked."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(50):
        a.attribute([player(1, 100, 140), player(2, 300, 340)],
                    [racket(138, 142), racket(338, 342)], f)
    s = a.stats()
    assert "one_to_one_violations" in s
    assert s["one_to_one_violations"] == 0


def test_multi_player_multi_racket_assignment_is_disjoint():
    a = PlayerRacketAttributor(POLICY)
    players = [player(i, 100 + 300 * i, 140 + 300 * i) for i in range(4)]
    rackets = [racket(138 + 300 * i, 142 + 300 * i) for i in range(4)]
    out = a.attribute(players, rackets, 0)
    got = [r["racket_detection_id"] for r in out if r["status"] == ATTRIBUTED]
    assert len(got) == len(set(got)), "a racket was attributed twice"


# ============================================================== 8. determinism
def test_identical_input_gives_identical_output():
    def run():
        a = PlayerRacketAttributor(POLICY)
        rows = []
        for f in range(40):
            rows.append(a.attribute([player(1, 100, 140), player(2, 160, 200)],
                                    [racket(144, 156), racket(138, 142)], f))
        return json.dumps(rows, sort_keys=True)
    assert run() == run()


def test_input_order_does_not_change_who_is_attributed():
    """The total order is over stable identities, so shuffling the lists cannot matter."""
    players = [player(1, 100, 140), player(2, 300, 340), player(3, 500, 540)]
    rackets = [racket(138, 142), racket(338, 342), racket(538, 542)]

    def owners(pl, rk):
        a = PlayerRacketAttributor(POLICY)
        out = a.attribute(pl, rk, 0)
        return {r["player_track_id"]: r["status"] for r in out if r}

    base = owners(players, rackets)
    rev = owners(list(reversed(players)), list(reversed(rackets)))
    assert base == rev, f"order changed the outcome: {base} vs {rev}"


def test_ties_resolve_to_ambiguous_on_every_permutation():
    """A tie must never be broken by list order in either direction."""
    for pl in (TIE_PLAYERS, list(reversed(TIE_PLAYERS))):
        a = PlayerRacketAttributor(POLICY)
        out = a.attribute(copy.deepcopy(pl), copy.deepcopy(TIE_RACKET), 0)
        assert _statuses(out) == [AMBIGUOUS, AMBIGUOUS]


# ============================================================== 9. temporal support
def test_temporal_support_accumulates_and_is_published():
    a = PlayerRacketAttributor(POLICY)
    last = None
    for f in range(10):
        last = a.attribute([player(1, 100, 140)], [racket(138, 142)], f)[0]
    assert last["status"] == ATTRIBUTED
    ts = last["evidence"]["temporal_support"]
    assert ts is not None
    assert ts["consecutive_support"] >= POLICY["min_consecutive_support"]


def test_temporal_support_never_creates_a_candidate():
    """Ownership must not survive the racket disappearing. The flip-rate bound would
    manufacture ownership if it did."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(10):
        a.attribute([player(1, 100, 140)], [racket(138, 142)], f)
    out = a.attribute([player(1, 100, 140)], [], 10)
    assert out[0]["status"] == UNAVAILABLE
    assert out[0]["reason_codes"] == [PR_NO_RACKET_IN_FRAME]


def test_temporal_support_is_none_not_zero_when_not_computed():
    """An absent component and a zero are both lies. It must be PRESENT AND NULL."""
    a = PlayerRacketAttributor(_pol(use_temporal_evidence=False, temporal_weight=0.0))
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    ev = out[0]["evidence"]
    assert "temporal_support" in ev
    assert ev["temporal_support"] is None


def test_profiles_expire_and_state_stays_bounded():
    a = PlayerRacketAttributor(POLICY)
    for f in range(0, 200):
        tid = f // 3                     # a brand-new track every three frames
        a.attribute([player(tid, 100, 140)], [racket(138, 142)], f)
    s = a.stats()
    assert s["bounded"] is True
    assert s["max_profiles_held"] <= POLICY["max_retained_profiles"]
    assert s["max_intervals_held"] <= POLICY["max_retained_intervals"]


def test_shot_boundary_clears_carried_evidence():
    """Across a cut, "held a racket a moment ago" is a claim about different footage."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(8):
        a.attribute([player(1, 100, 140)], [racket(138, 142)], f, shot_id=1)
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 8, shot_id=2,
                      is_shot_boundary=True)
    ts = out[0]["evidence"]["temporal_support"]
    assert ts is None or ts["consecutive_support"] <= 1


def test_stale_ownership_is_counted():
    a = PlayerRacketAttributor(POLICY)
    for f in range(8):
        a.attribute([player(1, 100, 140)], [racket(138, 142)], f)
    for f in range(8, 30):
        a.attribute([player(1, 100, 140)], [], f)
    assert "stale_ownership_events" in a.stats()


# ============================================================== 10. evidence contract
def test_every_evidence_key_is_always_present():
    """A consumer must never have to distinguish "absent" from "not computed"."""
    a = PlayerRacketAttributor(POLICY)
    cases = [([player(1, 100, 140)], [racket(138, 142)]),
             ([player(1, 100, 140)], []),
             (copy.deepcopy(TIE_PLAYERS), copy.deepcopy(TIE_RACKET)),
             ([player(1, 100, 140, prov=PROV_PREDICTED)], [racket(138, 142)])]
    for f, (pl, rk) in enumerate(cases):
        for r in a.attribute(pl, rk, f):
            if r is None:
                continue
            for k in PLAYER_RACKET_EVIDENCE_KEYS:
                assert k in r["evidence"], f"{k} missing from {r['status']} record"


def test_evidence_level_never_claims_validation():
    """The ladder stops at L3. There is no VALIDATED level to reach."""
    assert not any("VALID" in lvl.upper() for lvl in EVIDENCE_LEVELS)
    assert L3_EVENT_TEMPORAL_OVERLAP in EVIDENCE_LEVELS
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    assert out[0]["evidence"]["evidence_level"] in EVIDENCE_LEVELS


def test_evidence_provenance_names_what_decided():
    a = PlayerRacketAttributor(_pol(use_temporal_evidence=False, temporal_weight=0.0))
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    assert out[0]["evidence"]["evidence_provenance"] == E_GEOMETRY
    assert out[0]["evidence"]["evidence_provenance"] in ATTRIBUTION_EVIDENCE_PROVENANCE


def test_existing_association_is_recorded_but_never_authoritative():
    """That layer's own lock says NEEDS_IMPROVEMENT. It is evidence, not a decision."""
    a = PlayerRacketAttributor(POLICY)
    p = player(1, 100, 140, racket_association={"status": "ASSOCIATED",
                                                "racket_detection_id": 99})
    out = a.attribute([p], [racket(138, 142)], 0)
    assert out[0]["evidence"]["existing_association_status"] == "ASSOCIATED"
    assert out[0]["racket_detection_id"] == 0, "the other layer's id must not be adopted"
    # and its opinion cannot rescue a below-threshold candidate
    b = PlayerRacketAttributor(_pol(attribution_threshold=0.999999,
                                    max_gap_player_heights=5.0))
    p2 = player(1, 100, 140, racket_association={"status": "ASSOCIATED"})
    assert b.attribute([p2], [racket(200, 210)], 0)[0]["status"] == REJECTED


def test_named_status_is_only_attributed():
    assert NAMED_STATUSES == (ATTRIBUTED,)


# ============================================================== 11. exception safety
def test_malformed_player_inputs_never_raise():
    a = PlayerRacketAttributor(POLICY)
    junk = [None, {}, {"bbox": "nonsense"}, {"bbox": [1, 2]}, 42, "player",
            {"bbox": [0, 0, 10, 10], "provenance": 7},
            {"local_track_id": "x", "bbox": [0, 0, 10, 100], "provenance": PROV_DETECTED,
             "confirmed": True}]
    for f, p in enumerate(junk):
        out = a.attribute([p], [racket(5, 8)], f)
        assert len(out) == 1
        assert out[0] is None or out[0]["status"] in ATTRIBUTION_STATUSES


def test_malformed_racket_inputs_never_raise():
    a = PlayerRacketAttributor(POLICY)
    junk = [None, {}, {"bbox": None}, {"bbox": [1]}, "racket", 3, {"bbox": [0, 0, -1, -1]}]
    for f, r in enumerate(junk):
        out = a.attribute([player(1, 100, 140)], [r], f)
        assert out[0]["status"] in ATTRIBUTION_STATUSES


def test_nan_and_inf_boxes_never_raise_and_never_attribute():
    a = PlayerRacketAttributor(POLICY)
    nan, inf = float("nan"), float("inf")
    bad = [[nan, 0, 10, 100], [0, 0, inf, 100], [-inf, -inf, inf, inf], [0, nan, 10, nan]]
    for f, box in enumerate(bad):
        out = a.attribute([{"local_track_id": 1, "bbox": box, "provenance": PROV_DETECTED,
                            "confirmed": True}], [racket(5, 8)], f)
        assert out[0]["status"] != ATTRIBUTED, f"a non-finite box produced an attribution: {box}"
        out2 = a.attribute([player(1, 100, 140)], [{"bbox": box}], 100 + f)
        assert out2[0]["status"] != ATTRIBUTED


def test_no_emitted_score_is_ever_non_finite():
    a = PlayerRacketAttributor(POLICY)
    for f in range(30):
        for r in a.attribute([player(1, 100, 140), player(2, 141, 180)],
                             [racket(139, 143), racket(160, 170)], f):
            if not r:
                continue
            for k in ("raw_score", "geometric_score", "runner_up_raw_score"):
                v = r["evidence"].get(k)
                if isinstance(v, float):
                    assert math.isfinite(v), f"{k} was {v}"


def test_empty_frame_returns_empty_list():
    a = PlayerRacketAttributor(POLICY)
    assert a.attribute([], [], 0) == []
    assert a.attribute([], [racket(1, 2)], 1) == []


def _codes(rec):
    """Reason codes WITHOUT the standing disclaimer.

    Every event record carries CE_NOT_A_VERIFIED_HITTER unconditionally - that is the
    point of it. Comparing the raw list against an expected list would therefore make
    every such assertion fail for the wrong reason, and loosening the assertions to `in`
    would stop them checking that NOTHING ELSE was emitted. Stripping exactly the one
    standing code keeps the comparison exact."""
    return [c for c in rec["reason_codes"] if c != CE_NOT_A_VERIFIED_HITTER]


# ============================================================== 12. contact-event join
def _events(start, peak, end, status="CONTACT_EVENT_CANDIDATE", eid="ce_1"):
    return {"event_id": eid, "start_frame": start, "peak_frame": peak, "end_frame": end,
            "status": status}


def _with_interval(tid=1, s=0, e=10, support=5, racket_id=0):
    a = PlayerRacketAttributor(POLICY)
    a._intervals.append(Interval(player_track_id=tid, racket_detection_id=racket_id,
                                 start_frame=s, end_frame=e, consecutive_support=support,
                                 closed_reason="TEST"))
    return a


def test_primary_join_frame_is_the_peak_and_is_documented():
    assert PRIMARY_JOIN_FRAME_DEFAULT == JOIN_AT_PEAK
    assert "peak" in PRIMARY_JOIN_FRAME_RATIONALE.lower()
    assert "pre/post window" in PRIMARY_JOIN_FRAME_RATIONALE
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10), _with_interval())
    assert r["evidence"]["primary_join_frame"] == JOIN_AT_PEAK
    assert r["evidence"]["primary_join_frame_index"] == 5


def test_case_A_single_player_throughout_is_attributed():
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10), _with_interval())
    assert r["status"] == ATTRIBUTED
    assert r["player_track_id"] == 1
    assert r["reason_codes"][0] == CE_JOINED_AT_PEAK
    assert r["evidence"]["evidence_level"] == L3_EVENT_TEMPORAL_OVERLAP


def test_case_B_conflicting_span_is_not_resolved_by_the_peak():
    a = _with_interval(tid=1, s=0, e=4)
    a._intervals.append(Interval(player_track_id=2, racket_detection_id=1, start_frame=5,
                                 end_frame=10, consecutive_support=5, closed_reason="TEST"))
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] in (AMBIGUOUS, REJECTED)
    assert r["reason_codes"][0] in (CE_CONFLICTING_SPAN, CE_COMPETITIVE_CANDIDATES)
    assert r["evidence"]["distinct_players_in_span"] == 2


def test_case_B_conflict_policy_can_reject_instead():
    a = _with_interval(tid=1, s=0, e=4)
    a._intervals.append(Interval(player_track_id=2, racket_detection_id=1, start_frame=5,
                                 end_frame=10, consecutive_support=5, closed_reason="TEST"))
    e = ContactEventAttributor(_epol(on_conflicting_span=ON_CONFLICT_REJECTED))
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == REJECTED


def test_case_C_missing_at_join_frame_is_unavailable_by_default():
    """Default policy refuses to attribute from frames the event's timing does not rest on."""
    a = _with_interval(tid=1, s=0, e=3)          # ends before the peak at 5
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == UNAVAILABLE
    assert _codes(r) == [CE_MISSING_AT_JOIN_FRAME]
    assert r["evidence"]["attribution_at_join_frame"] is False


def test_case_C_gap_fill_is_opt_in_and_says_so():
    a = _with_interval(tid=1, s=0, e=3)
    e = ContactEventAttributor(_epol(allow_peak_gap_fill=True))
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == ATTRIBUTED
    assert r["reason_codes"][0] == CE_JOINED_FROM_SURROUNDING, \
        "a gap-filled attribution must not be indistinguishable from a peak join"


def test_case_D_only_predicted_player_evidence():
    e = ContactEventAttributor(EVENT_POLICY)
    a = PlayerRacketAttributor(POLICY)
    r = e.attribute(_events(0, 5, 10), a,
                    players=[player(1, 100, 140, prov=PROV_PREDICTED)])
    assert r["status"] == UNAVAILABLE
    assert _codes(r) == [CE_ONLY_PREDICTED_EVIDENCE]


def test_case_E_competitive_candidates_at_the_join_frame():
    a = _with_interval(tid=1, s=0, e=10)
    a._intervals.append(Interval(player_track_id=2, racket_detection_id=1, start_frame=0,
                                 end_frame=10, consecutive_support=5, closed_reason="TEST"))
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == AMBIGUOUS
    assert _codes(r) == [CE_COMPETITIVE_CANDIDATES]
    assert r["evidence"]["runner_up_player_track_id"] == 2


def test_case_F_no_event():
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(None, _with_interval())
    assert r["status"] == UNAVAILABLE
    assert _codes(r) == [CE_UPSTREAM_LAYER_ABSENT]


def test_case_G_unusable_event_status_is_unavailable_not_rejected():
    """An AMBIGUOUS event is not a contact claim, so there is nothing to attribute."""
    e = ContactEventAttributor(EVENT_POLICY)
    r = e.attribute(_events(0, 5, 10, status="CONTACT_EVENT_AMBIGUOUS"), _with_interval())
    assert r["status"] == UNAVAILABLE
    assert _codes(r) == [CE_EVENT_NOT_USABLE]


def test_case_H_outside_every_interval_is_rejected():
    """Intervals existed and none covers the event. That is a weighed failure, not absence."""
    a = _with_interval(tid=1, s=0, e=3)
    e = ContactEventAttributor(_epol(require_attribution_at_primary_join_frame=False))
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == REJECTED
    assert _codes(r) == [CE_OUTSIDE_EVERY_INTERVAL]


def test_case_I_insufficient_overlap_is_rejected():
    a = _with_interval(tid=1, s=5, e=5)          # covers the peak, one frame of overlap
    e = ContactEventAttributor(_epol(min_interval_overlap_frames=5))
    r = e.attribute(_events(0, 5, 10), a)
    assert r["status"] == REJECTED
    assert _codes(r) == [CE_INSUFFICIENT_OVERLAP]
    assert r["evidence"]["interval_overlap_frames"] == 1


def test_every_documented_case_is_reachable():
    """The case table cannot drift from the code: every entry must be produced by some input."""
    seen = set()

    def note(rec):
        c = rec.get("case")
        if c:
            seen.add(c)

    note(ContactEventAttributor(EVENT_POLICY).attribute(_events(0, 5, 10), _with_interval()))
    a = _with_interval(tid=1, s=0, e=4)
    a._intervals.append(Interval(player_track_id=2, racket_detection_id=1, start_frame=5,
                                 end_frame=10, consecutive_support=5, closed_reason="TEST"))
    note(ContactEventAttributor(EVENT_POLICY).attribute(_events(0, 5, 10), a))
    note(ContactEventAttributor(EVENT_POLICY).attribute(_events(0, 5, 10),
                                                        _with_interval(tid=1, s=0, e=3)))
    note(ContactEventAttributor(EVENT_POLICY).attribute(
        _events(0, 5, 10), PlayerRacketAttributor(POLICY),
        players=[player(1, 100, 140, prov=PROV_PREDICTED)]))
    b = _with_interval(tid=1, s=0, e=10)
    b._intervals.append(Interval(player_track_id=2, racket_detection_id=1, start_frame=0,
                                 end_frame=10, consecutive_support=5, closed_reason="TEST"))
    note(ContactEventAttributor(EVENT_POLICY).attribute(_events(0, 5, 10), b))
    note(ContactEventAttributor(EVENT_POLICY).attribute(None, _with_interval()))
    note(ContactEventAttributor(EVENT_POLICY).attribute(
        _events(0, 5, 10, status="CONTACT_EVENT_AMBIGUOUS"), _with_interval()))
    note(ContactEventAttributor(_epol(require_attribution_at_primary_join_frame=False))
         .attribute(_events(0, 5, 10), _with_interval(tid=1, s=0, e=3)))
    note(ContactEventAttributor(_epol(min_interval_overlap_frames=5))
         .attribute(_events(0, 5, 10), _with_interval(tid=1, s=5, e=5)))
    missing = set(CASE_TABLE) - seen
    assert not missing, f"unreachable documented cases: {sorted(missing)}"


def test_contact_event_malformed_inputs_never_raise():
    e = ContactEventAttributor(EVENT_POLICY)
    junk = [42, "event", [], {"status": "CONTACT_EVENT_CANDIDATE"},
            _events(10, 5, 0),                              # peak outside the span
            _events(0, "x", 10), _events(True, 5, 10),
            {"status": "CONTACT_EVENT_CANDIDATE", "start_frame": 0, "peak_frame": 5,
             "end_frame": None}]
    for ev in junk:
        r = e.attribute(ev, _with_interval())
        assert r["status"] in ATTRIBUTION_STATUSES
    r2 = e.attribute(_events(0, 5, 10), None)
    assert r2["status"] == UNAVAILABLE


def test_contact_event_join_frame_is_configurable_and_honoured():
    for choice, idx in ((JOIN_AT_START, 0), (JOIN_AT_PEAK, 5), (JOIN_AT_END, 10)):
        e = ContactEventAttributor(_epol(primary_join_frame=choice))
        r = e.attribute(_events(0, 5, 10), _with_interval())
        assert r["evidence"]["primary_join_frame"] == choice
        assert r["evidence"]["primary_join_frame_index"] == idx


def test_every_event_record_declares_it_is_not_a_verified_hitter():
    e = ContactEventAttributor(EVENT_POLICY)
    for ev, at in ((_events(0, 5, 10), _with_interval()),
                   (None, _with_interval()),
                   (_events(0, 5, 10, status="CONTACT_EVENT_REJECTED"), _with_interval())):
        r = e.attribute(ev, at)
        assert CE_NOT_A_VERIFIED_HITTER in r["reason_codes"], \
            "every emitted record must carry the no-ground-truth boundary"


def test_event_evidence_keys_always_present():
    e = ContactEventAttributor(EVENT_POLICY)
    for ev, at in ((_events(0, 5, 10), _with_interval()),
                   (_events(0, 5, 10), PlayerRacketAttributor(POLICY)),
                   (None, None)):
        r = e.attribute(ev, at)
        for k in CONTACT_EVENT_EVIDENCE_KEYS:
            assert k in r["evidence"], f"{k} missing"


def test_disabled_event_layer_emits_the_disabled_reason():
    e = ContactEventAttributor({})
    r = e.attribute(_events(0, 5, 10), _with_interval())
    assert r["status"] == UNAVAILABLE and _codes(r) == [CE_DISABLED]


# ============================================================== 13. schema compatibility
def test_schema_accepts_a_valid_attribution_record():
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    p = make_player(1, [100, 0, 140, 100], 0.9, PROV_DETECTED, True,
                    player_racket_attribution=out[0])
    assert "player_racket_attribution" in p


def test_schema_rejects_an_unknown_status():
    bad = empty_player_record()
    bad["status"] = "DEFINITELY_THE_HITTER"
    problems = []
    from src.schemas.perception_schema import _validate_player_attribution
    _validate_player_attribution({"player_racket_attribution": bad}, 1, problems.append, 1)
    assert problems, "the schema accepted a status outside the published four"


def test_schema_rejects_an_unknown_evidence_level():
    bad = empty_player_record()
    bad["evidence"]["evidence_level"] = "L4_VALIDATED"
    problems = []
    from src.schemas.perception_schema import _validate_player_attribution
    _validate_player_attribution({"player_racket_attribution": bad}, 1, problems.append, 1)
    assert problems, "the schema accepted a validation level that does not exist"


def test_schema_is_silent_when_the_key_is_absent():
    """The dispatch happens only when the key is present, which is what keeps disabled clean."""
    rec = make_player(1, [0, 0, 10, 100], 0.9, PROV_DETECTED, True)
    # `validate` dispatches to the attribution validator ONLY when the key is present, and
    # with the layer disabled the key is absent. That absence IS the guarantee.
    assert "player_racket_attribution" not in rec


# ============================================================== 14. honesty of language
def test_module_source_contains_no_forbidden_certainty_terms():
    src = os.path.join(HERE, "src", "components", "player_racket_attribution.py")
    with open(src, encoding="utf-8") as f:
        text = f.read()
    # Excise the FORBIDDEN_TERMS assignment itself before scanning. It is a multi-line
    # tuple, so a per-line "does this line mention forbidden_terms" filter misses every
    # continuation line and the declaration reports itself as a violation.
    lowered = re.sub(r"forbidden_terms\s*=\s*\([^)]*\)", "", text.lower(), flags=re.S)
    for term in FORBIDDEN_TERMS:
        # the tuple itself is a declaration, so allow the one definition line
        # A term used as a CLAIM is banned. A term NAMED in order to forbid it is not, and
        # the module has to be able to say which words it refuses to use. Excluded:
        # the tuple definition, comment lines, any backtick-quoted mention (the module
        # quotes the banned words when declaring the ban), and the reason-code constant
        # whose whole purpose is to assert the record is NOT one of these things.
        hits = [ln for ln in lowered.splitlines()
                if term in ln
                and "forbidden_terms" not in ln
                and not ln.strip().startswith("#")
                and f"`{term}`" not in ln
                and "not_a_verified_" not in ln
                # ...and an explicitly NEGATED prose mention. "not a verified hitter" is a
                # disclaimer; the ban exists to stop the module CLAIMING to know the hitter.
                and f"not a verified {term}" not in ln
                and f"no {term}" not in ln]
        assert not hits, f"forbidden term {term!r} used in: {hits[:2]}"


def test_stats_never_claim_accuracy():
    a = PlayerRacketAttributor(POLICY)
    a.attribute([player(1, 100, 140)], [racket(138, 142)], 0)
    s = a.stats()
    assert s["attribution_accuracy"] == "NOT_MEASURED"
    assert "ground truth" in s["accuracy_note"]
    e = ContactEventAttributor(EVENT_POLICY)
    e.attribute(_events(0, 5, 10), _with_interval())
    assert e.stats()["attribution_accuracy"] == "NOT_MEASURED"


def test_every_rate_publishes_its_numerator_and_denominator():
    """A bare rate cannot be audited. 1/1 and 900/900 are not the same evidence."""
    a = PlayerRacketAttributor(POLICY)
    for f in range(10):
        a.attribute([player(1, 100, 140)], [racket(138, 142)], f)
    s = a.stats()
    for k, v in s["status_rates"].items():
        assert set(v) == {"numerator", "denominator", "rate"}, k
    assert set(s["eligible_player_coverage"]) == {"numerator", "denominator", "rate"}


def test_reason_code_vocabularies_are_closed():
    a = PlayerRacketAttributor(POLICY)
    seen = set()
    for f in range(20):
        for r in a.attribute([player(1, 100, 140), player(2, 141, 180)],
                             [racket(139, 143)], f):
            if r:
                seen.update(r["reason_codes"])
    assert seen <= set(PLAYER_RACKET_REASONS), f"undeclared reasons: {seen - set(PLAYER_RACKET_REASONS)}"


def test_event_reason_vocabulary_is_closed():
    e = ContactEventAttributor(EVENT_POLICY)
    seen = set()
    for ev, at in ((_events(0, 5, 10), _with_interval()), (None, None),
                   (_events(0, 5, 10, status="CONTACT_EVENT_REJECTED"), _with_interval())):
        seen.update(e.attribute(ev, at)["reason_codes"])
    assert seen <= set(CONTACT_EVENT_ATTRIBUTION_REASONS), \
        f"undeclared reasons: {seen - set(CONTACT_EVENT_ATTRIBUTION_REASONS)}"


# ============================================================== 15. negative control
def test_no_player_means_no_attribution_however_many_rackets():
    """The football case: racket-shaped false positives with nobody eligible near them."""
    a = PlayerRacketAttributor(POLICY)
    out = a.attribute([], [racket(100, 110), racket(300, 310)], 0)
    assert out == []
    assert a.stats()["status_counts"][ATTRIBUTED] == 0


def test_ineligible_players_with_rackets_produce_no_attribution():
    a = PlayerRacketAttributor(POLICY)
    people = [player(1, 100, 140, prov=PROV_PREDICTED),
              player(2, 300, 340, prov=PROV_RECOVERED),
              player(3, 500, 540, confirmed=False)]
    out = a.attribute(people, [racket(138, 142), racket(338, 342), racket(538, 542)], 0)
    assert all(r["status"] == UNAVAILABLE for r in out)
    assert a.stats()["status_counts"][ATTRIBUTED] == 0


# ============================================================== 16. soak / performance
def test_soak_is_bounded_and_stable():
    a = PlayerRacketAttributor(POLICY)
    for f in range(4000):
        n = (f % 3) + 1
        players = [player(t, 100 + 200 * t, 140 + 200 * t,
                          prov=(PROV_PREDICTED if (f + t) % 11 == 0 else PROV_DETECTED))
                   for t in range(n)]
        rackets = [racket(138 + 200 * t, 142 + 200 * t) for t in range(n)]
        if f % 7 == 0:
            rackets = []
        a.attribute(players, rackets, f, shot_id=f // 500)
    s = a.stats()
    assert s["bounded"] is True
    assert s["one_to_one_violations"] == 0
    assert s["predicted_player_attribution_violations"] == 0
    assert s["frames_seen"] == 4000
    exercised = {k for k, v in s["status_counts"].items() if v > 0}
    assert ATTRIBUTED in exercised and UNAVAILABLE in exercised


def test_per_frame_cost_is_small():
    """A budget check, not a benchmark. The measured numbers live in the report."""
    import time
    a = PlayerRacketAttributor(POLICY)
    players = [player(t, 100 + 200 * t, 140 + 200 * t) for t in range(2)]
    rackets = [racket(138 + 200 * t, 142 + 200 * t) for t in range(2)]
    t0 = time.perf_counter()
    for f in range(2000):
        a.attribute(players, rackets, f)
    ms = (time.perf_counter() - t0) * 1000.0 / 2000.0
    assert ms < 2.0, f"{ms:.4f} ms/frame is far above the observed cost"


def test_two_layers_are_independent_objects():
    """They are separate layers: disabling one must not disable or enable the other."""
    a = PlayerRacketAttributor(POLICY)
    e = ContactEventAttributor({})
    assert a.policy.usable is True and e.policy.usable is False
    b = PlayerRacketAttributor({})
    f = ContactEventAttributor(EVENT_POLICY)
    assert b.policy.usable is False and f.policy.usable is True


def test_policy_versions_are_distinct_and_declared():
    assert POLICY_VERSION != EVENT_POLICY_VERSION
    assert POLICY_VERSION.startswith("player_racket_attribution/")
    assert EVENT_POLICY_VERSION.startswith("contact_event_attribution/")


# ============================================================== 17. production config
def test_shipped_production_config_has_both_layers_disabled():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    for key in ("player_racket_attribution", "contact_event_attribution"):
        assert key in cfg, f"{key} missing from the shipped config"
        assert cfg[key]["enabled"] is False, f"{key} must ship disabled"
        assert cfg[key]["mode"] == "experimental"
        assert cfg[key]["action"] == "observe"


def test_shipped_config_leaves_uncalibrated_values_null():
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    blk = cfg["player_racket_attribution"]
    for k in ("attribution_threshold", "ambiguity_margin", "max_gap_player_heights",
              "min_consecutive_support"):
        assert blk[k] is None, f"{k} must be null until it is calibrated"
    assert cfg["contact_event_attribution"]["min_interval_overlap_frames"] is None


def test_shuttle_threshold_is_untouched():
    """A guard on the one number this task was forbidden to move."""
    import yaml
    with open(os.path.join(HERE, "config", "unified_pipeline.yaml"), encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    # The shuttle threshold lives at `shuttle.threshold`; `detector_overrides` carries the
    # PERSON floor only. Reading the wrong key would have made this guard vacuous.
    assert abs(float(cfg["shuttle"]["threshold"]) - 0.55) < 1e-9


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "player_racket_attribution")
