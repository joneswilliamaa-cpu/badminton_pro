"""
The explainable rule-based doubles stroke classifier (src/doubles_stroke/rules.py, rule_features.py):
whose evidence it reads, each rule, conflicts, abstentions, settings, the dashboard rows, the switch
and the evaluation path.

Everything here runs on generated rallies (src/contact_events/synthetic_rally.py), whose hitters,
positions and contact heights are KNOWN. They show the rules read the right evidence and decide as
documented; they say nothing about accuracy on real footage, and no figure here is one.
"""
from __future__ import annotations

import ast
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.doubles_stroke import inference as DI                             # noqa: E402
from src.doubles_stroke import rule_features as RF                         # noqa: E402
from src.doubles_stroke import rules as RS                                 # noqa: E402

GEOM = {"width": 1280, "height": 720, "status": "VALID", "source": "SYNTHETIC_DECLARED"}
FEET = dict(SR.DOUBLES_FEET_M)
PARTNER = {1: 3, 3: 1, 2: 4, 4: 2}
NET_M = 6.7
# the feet are the ankle midpoint, a little above the box's bottom edge the generator places on the
# floor point, so a depth reads within this of the generated one
DEPTH_TOL_M = 0.15

# a world per rule; the contact under test is frame 36 (the serve's is 100)
SCEN = {
    "smash": dict(contacts=((12, 2), (36, 1), (54, 2), (80, 1)), feet={1: (1.6, 1.5)}),
    "clear": dict(contacts=((12, 2), (36, 1), (72, 2), (96, 1)), feet={2: (1.6, 12.0)}),
    "drop": dict(contacts=((12, 2), (36, 1), (63, 2), (90, 1)), feet={2: (1.6, 8.0)}),
    "drive": dict(contacts=((12, 2), (36, 1), (54, 2), (80, 1)), heights={36: 0.25}),
    # two front-court players leave the shuttle's image path flat, so the side-first attribution
    # refuses them (as it would on real footage): the attribution records are given here
    "net_shot": dict(contacts=((12, 2), (36, 1), (66, 2), (100, 1)),
                     feet={1: (1.6, 4.9), 2: (1.6, 8.5)}, heights={36: 0.65},
                     force={36: 1, 66: 2}),
    "lift": dict(contacts=((12, 2), (36, 1), (72, 2), (96, 1)),
                 feet={1: (1.6, 5.5), 2: (1.6, 12.0)}, heights={36: 0.65}),
    # the side-first rule needs shuttle points before a contact, so a serve is never attributed by
    # it: the serve's attribution record is given
    "serve": dict(contacts=((100, 2), (130, 1), (160, 2)), heights={100: 0.65}, force={100: 2}),
}
FRAME = {k: (100 if k == "serve" else 36) for k in SCEN}


def _world(contacts, feet=None, heights=None, rallies=None, **kw):
    w = SR.rally(contacts=contacts, doubles=True, landing_m=kw.pop("landing_m", None),
                 feet_m={**FEET, **(feet or {})}, contact_heights=heights, **kw)
    events = [{"frame": c["frame"], "side": c["side"]} for c in w["contacts"]]
    result = {"contact": {"events": events}, "rally": {"rallies": rallies or []},
              "discipline": {"state": "DOUBLES"}}
    return PL.Context(w["records"], SR.analysis(w), result, None, GEOM), result, w


def _attribution(ctx, force=None, unknown=(), side=None):
    att = HA.layer(ctx)
    for r in att["records"]:
        if force and r["frame"] in force:
            t = force[r["frame"]]
            r.update(attribution=HA.TRACK, track_id=t, reasons=[], abstention_reason=None,
                     side=(side or {}).get(r["frame"], SR.side_of_track(t)), confidence=0.5)
        if r["frame"] in unknown:
            r.update(attribution=HA.UNKNOWN, track_id=None, reasons=[HA.U_SIDE_UNRESOLVED],
                     abstention_reason=HA.U_SIDE_UNRESOLVED)
    return att


def _run(contacts, feet=None, heights=None, force=None, unknown=(), side=None, settings=None,
         tax=None, edit=None, rallies=None, landing=False, **kw):
    ctx, result, w = _world(contacts, feet, heights, rallies, **kw)
    if edit:
        edit(ctx)
    if landing:
        result["landing_estimate"] = LE.layer(ctx, result)
    att = _attribution(ctx, force, unknown, side)
    block = RS.layer(ctx, att, result, settings=settings, tax=tax)
    return {r["frame"]: r for r in block["records"]}, block, ctx, att


def _scen(name, **over):
    kw = {**SCEN[name], **over}
    recs, block, ctx, att = _run(**kw)
    return recs[FRAME[name]], block, ctx, att


def _rows_of(ctx, track, frames):
    for g in frames:
        for row in (ctx.by_frame.get(g) or {}).get("players") or []:
            if row.get("local_track_id") == track:
                yield g, row


# ==================================================================== whose evidence
def test_01_each_of_the_four_players_is_read_from_its_own_track():
    contacts = ((12, 2), (36, 1), (60, 4), (84, 3), (108, 2), (132, 1))

    def stable(ctx):
        for g in ctx.by_frame:
            for row in ctx.by_frame[g].get("players") or []:
                row["identity"] = {"stable_player_id": "P%d" % row["local_track_id"],
                                   "identity_status": "MATCHED"}
    recs, block, ctx, att = _run(contacts, edit=stable)
    attributed = {r["frame"]: r["track_id"] for r in att["records"] if r["attribution"] == HA.TRACK}
    assert set(attributed.values()) == {1, 2, 3, 4}, attributed
    for frame, track in attributed.items():
        r = recs[frame]
        assert r["hitter_track_id"] == track and r["hitter_stable_player_id"] == "P%d" % track
        assert r["hitter_attribution_status"] == HA.TRACK
        sig = r["evidence"]["signals"]
        assert abs(sig["hitter.depth_m"]["value"] - abs(FEET[track][1] - NET_M)) < DEPTH_TOL_M,             (frame, sig["hitter.depth_m"]["value"])
        assert sig["pair.depth_vs_partner_m"]["partner_track_id"] == PARTNER[track]
        assert set(sig["pair.depth_vs_partner_m"]["roles"]) == {"partner", "opponent_front",
                                                                 "opponent_rear"}
        assert r["classifier_mode"] == RS.MODE and r["is_trained_model"] is False
    assert block["summary"]["contacts"] == len(att["records"])


def test_02_an_unknown_hitter_gets_no_stroke_and_no_one_stands_in():
    recs, block, ctx, att = _run(((12, 2), (36, 1), (54, 2), (80, 1)), unknown=(36,))
    for frame in (12, 36):              # 12: the side-first rule's own UNKNOWN; 36: given UNKNOWN
        r = recs[frame]
        assert r["stroke"] == RS.UNKNOWN and r["status"] == RS.ABSTAINED
        assert r["abstention_reason"] == RS.A_HITTER and HA.U_SIDE_UNRESOLVED in r["reasons"]
        assert r["hitter_track_id"] is None and r["evidence"] is None and r["rule_id"] is None
    # a wrong attribution is not corrected: the named track's own evidence is read
    recs, *_ = _run(((12, 2), (36, 1), (54, 2), (80, 1)), feet={1: (1.6, 1.5)}, force={36: 3})
    sig = recs[36]["evidence"]["signals"]
    assert recs[36]["hitter_track_id"] == 3
    assert abs(sig["hitter.depth_m"]["value"] - abs(FEET[3][1] - NET_M)) < DEPTH_TOL_M
    assert sig["pair.depth_vs_partner_m"]["partner_track_id"] == 1


def test_03_an_unsettled_track_or_identity_abstains():
    def jump(ctx):
        for g, row in _rows_of(ctx, 1, [30]):
            row["bbox"] = [b + 300.0 if i % 2 == 0 else b for i, b in enumerate(row["bbox"])]
    r, *_ = _scen("smash", edit=jump)
    assert r["abstention_reason"] == RF.R_JUMP and r["stroke"] == RS.UNKNOWN
    assert r["evidence"]["window"]["track_continuous"] is False

    def ambiguous(ctx):
        for g, row in _rows_of(ctx, 1, [36]):
            row["identity"] = {"stable_player_id": "P1", "identity_status": "AMBIGUOUS"}
    r, *_ = _scen("smash", edit=ambiguous)
    assert r["abstention_reason"] == RS.A_IDENTITY and r["evidence"] is None
    r, *_ = _scen("smash", absent={1: (35, 37)}, force={36: 1})
    assert r["abstention_reason"] == RF.R_NO_ROW


# ==================================================================== the rules
def test_04_each_rule_names_its_stroke_on_a_world_built_for_it():
    for name in SCEN:
        r, block, *_ = _scen(name)
        assert r["stroke"] == name and r["status"] == RS.CLASSIFIED, (name, r["reasons"])
        assert r["rule_id"] == RS.RULES[name][0] and r["abstention_reason"] is None
        assert 0.0 < r["confidence"] <= 1.0
        assert r["candidates"] == [name] and r["not_ruled_out"] == []
        assert r["rule_agreement"] == {"candidates": 1, "undecided": 0, "complete": True}
        conds = r["rules"][name]["conditions"]
        assert all(c["state"] == "SATISFIED" for c in conds if c["kind"] == RS.REQUIRED), name
        others = [l for l in RS.RULES if l != name]
        assert all(r["rules"][l]["verdict"] in ("EXCLUDED", "NOT_SCORED") for l in others), name
        assert block["summary"]["by_rule"].get(RS.RULES[name][0]) == 1
        assert r["taxonomy_status"] == RS.T_PROPOSED     # no approved taxonomy exists
        # the higher wrist: raised for an overhead stroke, below the shoulders for an underhand one
        if name in ("smash", "clear", "drop"):
            assert r["bands"]["arm"]["band"] == "RAISED", name
        if name in ("net_shot", "lift", "serve"):
            assert r["bands"]["arm"]["band"] == "LOWERED", name


def test_05_rules_that_conflict_abstain_and_nothing_breaks_a_tie():
    # the clear world without the next hitter: clear is a candidate, drop is not ruled out
    r, *_ = _scen("clear", unknown=(72,))
    assert r["evidence"]["signals"]["flight.end_depth_m"]["reason"] == "NEXT_HITTER_UNKNOWN"
    assert r["stroke"] == RS.UNKNOWN and r["abstention_reason"] == RS.A_CONFLICT
    assert r["candidates"] == ["clear"] and r["not_ruled_out"] == ["drop"]
    assert "NOT_RULED_OUT:drop" in r["reasons"] and r["rule_id"] is None
    # two candidates at once (a hand-built table): no tie-break, whatever the strengths
    table = {l: {"rule_id": RS.RULES[l][0], "verdict": "EXCLUDED", "conditions": [],
                 "evidence_strength": 0.0} for l in RS.RULES}
    table["smash"].update(verdict="CANDIDATE", evidence_strength=0.9)
    table["drive"].update(verdict="CANDIDATE", evidence_strength=0.1)
    d = RS.decide(table, list(RS.RULES), "FALSE", RS.DEFAULTS)
    assert d["stroke"] == RS.UNKNOWN and d["reasons"][0] == RS.A_CONFLICT
    assert d["candidates"] == ["smash", "drive"] and d["confidence"] is None


def test_06_a_stroke_no_rule_covers_stays_unknown():
    # overhead, a 0.8 s flight to mid court: no rule matches, and nothing is named by resemblance
    r = _run(((12, 2), (36, 1), (60, 2), (84, 1)))[0][36]
    assert r["stroke"] == RS.UNKNOWN and r["reasons"] == [RS.A_NO_RULE,
                                                         "POSSIBLY_A_STROKE_OUTSIDE_THE_TAXONOMY"]
    # a push from the front court (mid height, fast): not a drive, not a net shot
    push, *_ = _scen("net_shot", contacts=((12, 2), (36, 1), (54, 2), (100, 1)),
                     heights={36: 0.25}, force={36: 1, 54: 2})
    assert push["bands"]["depth"]["band"] == "FRONT" and push["bands"]["flight"]["band"] == "FAST"
    assert push["stroke"] == RS.UNKNOWN and push["abstention_reason"] == RS.A_NO_RULE
    assert push["rules"]["drive"]["verdict"] == "EXCLUDED"
    # a kill from the front court (overhead, fast): not a smash
    kill, *_ = _scen("net_shot", contacts=((12, 2), (36, 1), (54, 2), (100, 1)), heights={},
                     feet={1: (1.6, 4.9)}, force={36: 1, 54: 2})
    assert kill["bands"]["height"]["band"] == "OVERHEAD" and kill["bands"]["depth"]["band"] == "FRONT"
    assert kill["stroke"] == RS.UNKNOWN and kill["rules"]["smash"]["verdict"] == "EXCLUDED"


def test_07_missing_pose_or_shuttle_abstains_and_the_wrist_never_stands_in():
    r, *_ = _scen("smash", no_pose_tracks=(1,), force={36: 1})
    assert r["abstention_reason"] == RF.R_FEW_POSE and r["stroke"] == RS.UNKNOWN
    r, *_ = _scen("smash", shuttle_gaps=((21, 51),), force={36: 1})
    assert RF.R_FEW_SHUTTLE in r["reasons"] and r["stroke"] == RS.UNKNOWN
    # the shuttle unseen only at the contact: no contact height, so no rule can decide
    r, *_ = _scen("smash", shuttle_gaps=((34, 38),), force={36: 1})
    sig = r["evidence"]["signals"]
    assert sig["contact.height_bh"]["state"] == RF.MISSING
    assert sig["contact.height_bh"]["reason"] == "NO_OBSERVED_SHUTTLE_AT_CONTACT"
    assert sig["hitter.arm_raised_bh"]["state"] == RF.MEASURED, "the wrist is there..."
    assert r["bands"]["height"]["band"] is None, "...and does not stand in for the shuttle"
    assert r["abstention_reason"] == RS.A_INSUFFICIENT
    assert "MISSING:contact.height_bh" in r["reasons"] and "smash" in r["not_ruled_out"]
    # wrists below the keypoint-confidence floor are not seen; the shoulders still are
    r, *_ = _scen("smash", hidden_wrist_tracks=(1,), force={36: 1})
    sig = r["evidence"]["signals"]
    assert sig["hitter.arm_raised_bh"]["state"] == RF.MISSING
    assert sig["contact.height_bh"]["state"] == RF.MEASURED and r["stroke"] == "smash"


def test_08_invalid_court_geometry_abstains():
    r, *_ = _scen("smash", record_quad=SR.FLIPPED_QUAD, force={36: 1})
    assert r["abstention_reason"] == RS.A_COURT and r["evidence"] is None
    shifted = [[x, y - 160.0] for x, y in SR.SOUND_QUAD]
    r, _, ctx, _ = _scen("smash", record_quad=shifted, force={36: 1})
    run = ctx.run_for(36)
    assert HA.court_placement(ctx.by_frame, run, ctx.court_for(run))["status"] == \
        HA.PLACEMENT_IMPLAUSIBLE, "precondition: this court cannot be where the players stand"
    assert RS.A_PLACEMENT in r["reasons"] and r["stroke"] == RS.UNKNOWN
    # the attributed side and the hitter's feet disagree
    r, *_ = _scen("smash", force={36: 1}, side={36: "bottom"})
    assert r["abstention_reason"] == RF.R_OTHER_HALF and r["stroke"] == RS.UNKNOWN
    # feet projected well outside the court lines
    r, *_ = _scen("smash", feet={1: (-1.0, 1.5)}, force={36: 1},
                  settings={"off_court_margin_m": 0.5})
    assert r["abstention_reason"] == RF.R_OFF_COURT and r["stroke"] == RS.UNKNOWN


def test_09_unsupported_taxonomy_classes_are_never_output():
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "tax.json")
        json.dump({"status": "APPROVED", "owner_approval_reference": "test",
                   "labels": ["smash", "clear", "drive", "net_shot", "lift", "serve", "block"]},
                  open(p, "w"))
        tax = RS.taxonomy(approved_path=p)
        empty = os.path.join(d, "none.json")
        missing = RS.taxonomy(approved_path=empty, definitions_path=empty)
    assert tax["status"] == RS.T_APPROVED and tax["classes_without_rule"] == ["block"]
    assert tax["rules_not_in_taxonomy"] == ["drop"]
    r, *_ = _scen("drop", tax=tax)
    assert r["rules"]["drop"]["verdict"] == "NOT_IN_TAXONOMY"
    assert r["stroke"] == RS.UNKNOWN and r["abstention_reason"] == RS.A_NO_RULE, \
        "a drop is not moved to the nearest approved class"
    assert r["taxonomy_status"] == RS.T_APPROVED
    for name in ("smash", "clear"):
        assert _scen(name, tax=tax)[0]["stroke"] == name
    # with no approved taxonomy the proposed one is used, and every record says so
    live = RS.taxonomy()
    assert live["status"] == RS.T_PROPOSED and live["labels"] == list(RS.RULES)
    assert live["classes_without_rule"] == []
    # with neither, nothing is named
    assert missing["status"] == "UNAVAILABLE"
    r, *_ = _scen("smash", tax=missing)
    assert r["abstention_reason"] == RS.A_TAXONOMY and r["stroke"] == RS.UNKNOWN


# ==================================================================== settings, units, score
def test_10_every_threshold_has_a_unit_and_a_reason_and_bad_settings_refuse():
    assert set(RS.DEFAULTS) == set(RS.DOCS)
    assert all(unit and why for unit, why in RS.DOCS.values())
    assert set(RS.RATIONALE) == set(RS.RULES)
    for label, (rule_id, conds) in RS.RULES.items():
        assert rule_id.startswith("RB-") and any(k == RS.REQUIRED for _, _, k in conds), label
        assert all(band in RS.BAND_SIGNALS for band, _, _ in conds), label
    assert RS.settings_problems({}) == []
    assert RS.settings_problems({"made_up": 1}) == ["UNKNOWN_SETTING:made_up"]
    assert RS.settings_problems({"fast_max_flight_s": "0.7"}) == [
        "SETTING_NOT_A_NUMBER:fast_max_flight_s"]
    assert RS.settings_problems({"fast_max_flight_s": 2.0}) == ["SETTINGS_INCONSISTENT:flight_bands"]
    assert RS.settings_problems({"front_max_depth_m": 5.0}) == ["SETTINGS_INCONSISTENT:depth_bands"]
    assert RS.settings_problems({"rally_gap_s": -1}) == ["SETTING_NEGATIVE:rally_gap_s"]
    assert RS.settings_problems({"strength_scale": {"height": 0}}) == [
        "SETTING_INVALID:strength_scale"]
    # the band edges belong where the documentation says
    cfg = RS.DEFAULTS
    assert RS._band("height", 0.20, cfg) == "OVERHEAD" and RS._band("height", 0.19, cfg) == "MID"
    assert RS._band("height", -0.33, cfg) == "UNDERHAND"
    assert RS._band("flight", 0.70, cfg) == "FAST" and RS._band("flight", 1.10, cfg) == "SLOW"
    assert RS._band("depth", 2.2, cfg) == "FRONT" and RS._band("depth", 4.4, cfg) == "REAR"
    assert RS._band("motion", -0.5, cfg) == "TOWARD_NET" and RS._band("pair", 0.5, cfg) == "BEHIND"
    # a settings file: valid -> used; invalid -> the whole layer refuses, with no records
    with tempfile.TemporaryDirectory() as d:
        good, bad = os.path.join(d, "good.json"), os.path.join(d, "bad.json")
        json.dump({"schema": RS.SETTINGS_SCHEMA, "settings": {"fast_max_flight_s": 0.95}},
                  open(good, "w"))
        json.dump({"schema": RS.SETTINGS_SCHEMA, "settings": {"fast_max_flight_s": "x"}},
                  open(bad, "w"))
        loaded, refused = RS.load_settings(good), RS.load_settings(bad)
        assert RS.load_settings(os.path.join(d, "absent.json"))["status"] == "DEFAULTS"
    assert loaded["status"] == "LOADED" and refused["status"] == "CONFIG_INVALID"
    # the threshold decides: with FAST up to 0.95 s the 0.9 s drop world reads as a smash
    assert _scen("drop")[0]["stroke"] == "drop"
    moved = _scen("drop", settings=loaded["settings"])[0]
    assert moved["stroke"] == "smash" and moved["classifier_version"] != \
        _scen("drop")[0]["classifier_version"]
    ctx, result, _ = _world(**{k: v for k, v in SCEN["smash"].items()})
    block = RS.layer(ctx, HA.layer(ctx), result, settings={"fast_max_flight_s": "x"})
    assert block["state"] == "CONFIG_INVALID" and "records" not in block
    assert block["reasons"] == ["SETTING_NOT_A_NUMBER:fast_max_flight_s"]


def test_11_the_score_is_evidence_strength_and_never_a_probability():
    r, *_ = _scen("smash")
    assert r["confidence_meaning"] == RS.CONFIDENCE_MEANING and r["calibrated"] is False
    assert r["is_trained_model"] is False
    conds = r["rules"]["smash"]["conditions"]
    assert abs(r["confidence"] - sum(c["strength"] for c in conds) / len(conds)) < 1e-3
    racket = next(c for c in conds if c["band"] == "racket")
    assert racket["state"] == "NOT_EVALUABLE" and racket["strength"] == 0.0, \
        "missing support lowers the score"
    # at a band's edge a condition scores 0; a full scale inside, 1
    cfg = RS.DEFAULTS
    assert RS.strength("flight", 0.70, ("FAST",), cfg) == 0.0
    assert RS.strength("flight", 0.40, ("FAST",), cfg) == 1.0
    assert RS.strength("depth", 3.3, ("MID", "REAR"), cfg) == 1.0
    assert 0.0 < RS.strength("height", 0.25, ("OVERHEAD",), cfg) < 1.0
    # a floor turns a weak classification into an abstention, with the score shown
    low = _scen("smash", settings={"min_confidence": 0.99})[0]
    assert low["stroke"] == RS.UNKNOWN and low["abstention_reason"] == RS.A_LOW
    assert low["confidence"] == r["confidence"]
    # every measured signal states its unit (the serve context is categorical)
    for name, s in r["evidence"]["signals"].items():
        if s["state"] == RF.MEASURED and name != "rally.serve_context":
            assert s["unit"], name


# ==================================================================== motion, racket, rally
def _approach(track, frames, dy):
    """Move a track's rows by dy pixels per frame up the image, ending where it stands."""
    def edit(ctx):
        end = frames[-1]
        for g, row in _rows_of(ctx, track, frames):
            off = dy * (end - g)
            row["bbox"] = [v + off if i % 2 else v for i, v in enumerate(row["bbox"])]
            if row.get("foot_image_xy"):
                row["foot_image_xy"] = [row["foot_image_xy"][0], row["foot_image_xy"][1] + off]
            for k in (row.get("pose") or {}).get("keypoints") or []:
                k["y"] += off
    return edit


def test_12_a_moving_server_is_not_a_serve():
    still, *_ = _scen("serve")
    assert still["bands"]["feet"]["band"] == "STATIONARY"
    r, *_ = _scen("serve", edit=_approach(2, list(range(85, 101)), 3.0))
    sig = r["evidence"]["signals"]
    assert sig["hitter.depth_velocity_mps"]["value"] < 0, "moving toward the net"
    assert r["bands"]["motion"]["band"] == "TOWARD_NET" and r["bands"]["feet"]["band"] == "MOVING"
    assert r["stroke"] == RS.UNKNOWN and r["reasons"] == [
        RS.A_NO_RULE, "SERVE_CONTEXT_TRUE_BUT_THE_SERVE_RULE_FAILED"]


def test_13_racket_evidence_only_from_the_association_layer():
    base, *_ = _scen("smash")
    assert base["evidence"]["signals"]["racket.offset_from_wrist_bh"]["state"] == RF.UNAVAILABLE

    def racket(status):
        def edit(ctx):
            for g, row in _rows_of(ctx, 1, range(34, 39)):
                x0, y0, x1, y1 = row["bbox"]
                h = y1 - y0
                cx, cy = (x0 + x1) / 2.0 + 0.3 * (x1 - x0), y0 - 0.35 * h
                ctx.by_frame[g]["rackets"] = [{"bbox": [cx - 10, cy - 10, cx + 10, cy + 10],
                                               "confidence": 0.7}]
                row["racket_association"] = {"status": status, "racket_detection_id": 0,
                                             "association_score": 0.8, "reason": "test",
                                             "evidence": {}}
        return edit
    r, *_ = _scen("smash", edit=racket("ASSOCIATED"))
    sig = r["evidence"]["signals"]["racket.offset_from_wrist_bh"]
    assert sig["state"] == RF.MEASURED and sig["value"] < 0 and r["bands"]["racket"]["band"] == "ABOVE"
    assert r["stroke"] == "smash" and r["confidence"] > base["confidence"]
    r, *_ = _scen("smash", edit=racket("NONE"))
    assert r["evidence"]["signals"]["racket.offset_from_wrist_bh"]["reason"] == \
        "NO_RACKET_ASSOCIATED_WITH_THE_HITTER"


def test_14_serve_context_from_rally_records_else_the_contact_gap():
    rallies = [{"sequence": [{"frame": 36}, {"frame": 54}]}]
    recs, *_ = _run(((12, 2), (36, 1), (54, 2), (80, 1), (104, 2)), rallies=rallies)
    ctx_sig = lambda f: recs[f]["evidence"]["signals"]["rally.serve_context"]   # noqa: E731
    assert ctx_sig(36)["value"] == RF.TRUE and ctx_sig(36)["source"] == "rally records"
    assert ctx_sig(54)["value"] == RF.FALSE
    assert ctx_sig(80)["source"] == "contact gap" and ctx_sig(80)["value"] == RF.FALSE
    assert _scen("serve")[0]["evidence"]["signals"]["rally.serve_context"]["value"] == RF.TRUE
    # near the start of the camera shot the rally may have begun earlier: UNKNOWN, and serve stays
    # undecided rather than asserted or excluded
    r = _run(((40, 2), (70, 1), (100, 2)), heights={40: 0.65}, force={40: 2})[0][40]
    assert r["evidence"]["signals"]["rally.serve_context"]["value"] == RF.UNKNOWN
    assert r["rules"]["serve"]["verdict"] == "UNDECIDED"
    assert r["stroke"] == RS.UNKNOWN and "MISSING:rally.serve_context" in r["reasons"]
    # a serve at mid height with a fast flight is never also scored as a drive
    r = _run(((100, 2), (118, 1), (150, 2)), heights={100: 0.25}, force={100: 2})[0][100]
    assert r["bands"]["height"]["band"] == "MID" and r["bands"]["flight"]["band"] == "FAST"
    assert r["stroke"] == "serve" and r["rules"]["drive"]["verdict"] == "NOT_SCORED"


# ==================================================================== dashboard and switch
def _panel_result():
    r, block, ctx, att = _scen("smash")
    return {"trajectory_layers": {}, "side_first_attribution": att,
            "hitter_stroke": DI.layer(ctx, att), "hitter_stroke_rules": block,
            "discipline": {"state": "DOUBLES"}}, block


def test_15_the_panel_shows_the_rules_apart_from_the_model():
    from streamlit_app.services import trajectory_evidence_service as TES
    result, block = _panel_result()
    ev = TES.evidence(result)
    rows = {r["frame"]: r for r in ev["rule_strokes"]}
    assert rows[36]["stroke"] == "smash" and rows[36]["rule_id"] == "RB-SMASH-1"
    assert rows[36]["classifier_mode"] == "RULE_BASED" and rows[36]["is_trained_model"] is False
    want = next(r for r in block["records"] if r["frame"] == 36)["confidence"]
    assert want is not None and rows[36]["rule_confidence"] == want
    assert "height OVERHEAD" in rows[36]["evidence_summary"]
    assert rows[12]["stroke"] == TES.UNKNOWN and rows[12]["abstention_reason"] == RS.A_HITTER
    assert rows[12]["rule_confidence"] is None and rows[12]["rule_id"] is None
    assert rows[36]["hitter_stable_player_id"] is None, "no identity layer ran: no stable id"
    weak = _scen("smash", settings={"min_confidence": 0.99})[1]
    row = next(r for r in TES.evidence({**result, "hitter_stroke_rules": weak})["rule_strokes"]
               if r["frame"] == 36)
    assert row["abstention_reason"] == RS.A_LOW and row["rule_confidence"] is None
    assert row["stroke"] == TES.UNKNOWN
    assert ev["rule_layer"]["taxonomy_status"] == RS.T_PROPOSED
    # the model's column is untouched by the rules: no approved model, so Unknown there
    contacts = {r["frame"]: r for r in ev["contacts"]}
    assert contacts[36]["stroke"] == TES.UNKNOWN and contacts[36]["stroke_status"] == DI.S_NO_MODEL
    # a failed or refused rule layer is reported, not hidden
    ev = TES.evidence({"trajectory_layers": {}, "hitter_stroke_rules": {
        "available": False, "state": "CONFIG_INVALID", "reasons": ["UNKNOWN_SETTING:x"]}})
    assert ev["layers"]["hitter_stroke_rules"]["state"] == "CONFIG_INVALID"
    assert ev["rule_strokes"] == []


def test_16_the_view_renders_a_separate_rule_based_table():
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.views import contact_stroke as CS
    from streamlit_app.services import contact_analysis_router as CAR
    result, _ = _panel_result()

    def script():
        from streamlit_app.dashboard.views import trajectory_evidence as V
        V.render({"analysis": {"session_id": "s"}})
    orig = (CS.result_for, CAR.decide)
    CS.result_for, CAR.decide = (lambda ctx: result), (lambda: {"route": CAR.FLAGGED})
    try:
        at = AppTest.from_function(script, default_timeout=120).run()
    finally:
        CS.result_for, CAR.decide = orig
    assert not at.exception, at.exception
    tables = [t.value for t in at.dataframe if "Rule" in list(t.value.columns)]
    assert len(tables) == 1, "one rule-based table"
    rules = tables[0]
    assert set(rules["Mode"]) == {"RULE_BASED"} and "RB-SMASH-1" in list(rules["Rule"])
    assert "smash" in list(rules["Stroke"]) and "HITTER_UNKNOWN" in list(rules["Why unknown"])
    model = [t.value for t in at.dataframe if "Stroke model" in list(t.value.columns)]
    assert model and "smash" not in list(model[0]["Stroke"]), "the model's column is its own"
    text = " ".join(c.value for c in at.caption)
    assert "not a trained model" in text and "not a probability" in text
    assert "proposed, not approved" in text


def test_17_off_by_default_and_needing_the_attribution_layer():
    from src.contact_events import rollout as RO
    from src.contact_events import trajectory_layers as TRL
    assert TRL.DEFAULTS["hitter_stroke_rules"] is False
    assert TRL.load().hitter_stroke_rules is False, "the project's own switch is off"
    assert not os.path.exists(RS.SETTINGS_PATH), "no settings override is installed"
    ctx, result, w = _world(**SCEN["smash"])
    before = json.dumps(result, sort_keys=True)
    TRL.attach(result, w["records"], SR.analysis(w),
               TRL.Switch(TRL.DEFAULTS, "<test>", TRL.STATUS_NO_FILE), frame_geometry=GEOM)
    assert json.dumps(result, sort_keys=True) == before
    alone = TRL.attach(dict(result), w["records"], SR.analysis(w),
                       TRL.Switch({**TRL.DEFAULTS, "hitter_stroke_rules": True}, "<test>",
                                  TRL.STATUS_LOADED), frame_geometry=GEOM)
    assert alone["hitter_stroke_rules"] == {"available": False,
                                            "state": TRL.STATE_NEEDS_ATTRIBUTION,
                                            "reasons": ["SIDE_FIRST_ATTRIBUTION_OFF"]}
    both = TRL.attach(dict(result), w["records"], SR.analysis(w),
                      TRL.Switch({**TRL.DEFAULTS, "side_first_attribution": True,
                                  "hitter_stroke_rules": True}, "<test>", TRL.STATUS_LOADED),
                      frame_geometry=GEOM)
    assert both["hitter_stroke_rules"]["state"] == "OK"
    assert next(r for r in both["hitter_stroke_rules"]["records"] if r["frame"] == 36)[
        "stroke"] == "smash"
    # a refused video: the rule layer says so in its own key
    sw = TRL.Switch({**TRL.DEFAULTS, "hitter_stroke_rules": True}, "<test>", TRL.STATUS_LOADED)
    out = TRL.refused({}, sw, {"state": "REFUSED", "reasons": ["NO_RIGHTS_DECLARATION"]})
    assert out["hitter_stroke_rules"]["state"] == TRL.STATE_REFUSED
    # the rollout gate knows the feature and blocks it
    assert RO.current_config()["hitter_stroke_rules"] is False
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    g = RO.gate()["features"]["hitter_stroke_rules"]
    assert g["decision"] == RO.BLOCK and "NO_OWNER_AUTHORISATION" in g["reasons"]
    assert "NO_PASSING_INDEPENDENT_EVALUATION:hitter_stroke_rules" in g["reasons"]
    alone_gate = RO.gate({"hitter_stroke_rules": True})["features"]["hitter_stroke_rules"]
    assert "DEPENDENCY_OFF:side_first_attribution" in alone_gate["reasons"]
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "layers.json")
        json.dump({"schema": TRL.CONFIG_VERSION, "layers": {"hitter_stroke_rules": True}},
                  open(p, "w"))
        old = os.environ.get(TRL.ENV)
        os.environ[TRL.ENV] = p
        try:
            st = RO.state()
            assert st["state"] == "EXPERIMENTAL_ON" and "hitter_stroke_rules" in st["violations"]
        finally:
            if old is None:
                os.environ.pop(TRL.ENV, None)
            else:
                os.environ[TRL.ENV] = old
    assert RO.state()["state"] == "LEGACY_ALL_OFF"


def test_18_the_rules_change_nothing_else_in_the_result():
    from src.contact_events import trajectory_layers as TRL
    ctx, result, w = _world(**SCEN["smash"])
    on = {"side_first_attribution": True, "landing_estimate": True}
    a = TRL.attach(json.loads(json.dumps(result)), w["records"], SR.analysis(w),
                   TRL.Switch({**TRL.DEFAULTS, **on}, "<t>", TRL.STATUS_LOADED),
                   frame_geometry=GEOM)
    b = TRL.attach(json.loads(json.dumps(result)), w["records"], SR.analysis(w),
                   TRL.Switch({**TRL.DEFAULTS, **on, "hitter_stroke_rules": True}, "<t>",
                              TRL.STATUS_LOADED), frame_geometry=GEOM)
    assert set(b) - set(a) == {"hitter_stroke_rules"}
    for k in a:
        if k != "trajectory_layers":
            assert a[k] == b[k], k
    assert a["trajectory_layers"]["values"]["hitter_stroke_rules"] is False
    # the generator's default rally is what it was before contact heights existed
    assert json.dumps(SR.rally(doubles=True), sort_keys=True) == \
        json.dumps(SR.rally(doubles=True, contact_heights={}), sort_keys=True)
    key = TRL.cache_key_part(TRL.Switch({**TRL.DEFAULTS, "hitter_stroke_rules": True}, "<t>",
                                        TRL.STATUS_LOADED))
    assert key["stroke_rules"] == RS.VERSION
    assert key["stroke_rules_settings"]["version"] == RS.classifier_version(RS.DEFAULTS)


def test_19_the_layer_reads_records_never_the_video():
    import cv2
    opened = []
    real = cv2.VideoCapture
    cv2.VideoCapture = lambda *a, **k: opened.append(a) or real(*a, **k)
    try:
        for name in SCEN:
            _scen(name)
    finally:
        cv2.VideoCapture = real
    assert opened == []
    banned = {"torch", "cv2", "streamlit", "src.stroke.model", "src.stroke.stroke_inference"}
    for f in ("rules.py", "rule_features.py"):
        tree = ast.parse(open(os.path.join(ROOT, "src", "doubles_stroke", f),
                              encoding="utf-8").read())
        names = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names} | \
            {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        assert not names & banned, (f, names & banned)


# ==================================================================== evaluation
def test_20_the_evaluation_scores_rules_separately_and_refuses_without_real_labels():
    from scripts import doubles_evaluation as EV
    classes = list(RS.RULES)
    truth = [{"event_id": "e1", "hitter": 1, "stroke": "smash", "match_id": "m1", "camera_view": "v"},
             {"event_id": "e2", "hitter": 2, "stroke": "drop", "match_id": "m1", "camera_view": "v"},
             {"event_id": "e3", "hitter": 3, "stroke": "clear", "match_id": "m2", "camera_view": "v"},
             {"event_id": "e4", "hitter": 4, "stroke": "block", "match_id": "m2", "camera_view": "v"},
             {"event_id": "e5", "hitter": 1, "stroke": "lift", "match_id": "m2", "camera_view": "v"}]
    pred = [{"event_id": "e1", "hitter": 1, "stroke": "smash", "rule_id": "RB-SMASH-1"},
            {"event_id": "e2", "hitter": 4, "stroke": "drop", "rule_id": "RB-DROP-1"},
            {"event_id": "e3", "hitter": 3, "stroke": "UNKNOWN", "rule_id": None,
             "abstention_reason": "NO_RULE_MATCHED"},
            {"event_id": "e4", "hitter": 4, "stroke": "smash", "rule_id": "RB-SMASH-1"},
            {"event_id": "e5", "hitter": 1, "stroke": "clear", "rule_id": "RB-CLEAR-1"}]
    cov = EV.rule_coverage(truth, pred, classes)
    assert cov["labelled_events"] == 4 and cov["named_by_a_rule"] == 3 and cov["coverage"] == 0.75
    assert cov["by_rule"]["RB-SMASH-1"] == {"fired": 1, "true_labels": {"smash": 1},
                                            "right_on_correct_hitter": 1, "on_wrong_hitter": 0,
                                            "precision_on_correct_hitter": 1.0}
    assert cov["by_rule"]["RB-DROP-1"]["on_wrong_hitter"] == 1
    assert cov["by_rule"]["RB-DROP-1"]["precision_on_correct_hitter"] is None
    assert cov["by_rule"]["RB-CLEAR-1"]["precision_on_correct_hitter"] == 0.0
    assert cov["abstention_reasons"] == {"NO_RULE_MATCHED": 1}
    doc = EV.score(truth, pred, classes)
    assert doc["rule_coverage"] == cov
    assert doc["stroke_on_wrong_hitter"]["named"] == 1
    assert doc["stroke_truth_outside_taxonomy"] == {"events": 1, "named_by_model": 1,
                                                    "true_labels": ["block"]}
    assert {"match_id", "player"} <= set(doc["by_group"]["stroke"])
    assert EV.rule_coverage(truth, [{k: v for k, v in p.items() if k != "rule_id"} for p in pred],
                            classes) is None
    # the rule layer's block becomes prediction rows; abstentions keep their reason
    _, block, *_ = _scen("smash")
    rows = {r["event_id"]: r for r in EV.rule_predictions(block)}
    named = [r for r in rows.values() if r["rule_id"]]
    assert named and all(r["classifier_mode"] == RS.MODE for r in rows.values())
    assert all(r["stroke"] == RS.UNKNOWN and r["abstention_reason"] for r in rows.values()
               if not r["rule_id"])
    # no real labels: refused; synthetic rows: refused
    assert EV.main([]) == 3
    with tempfile.TemporaryDirectory() as d:
        t, p = os.path.join(d, "t.jsonl"), os.path.join(d, "p.jsonl")
        open(t, "w").write(json.dumps({**truth[0], "synthetic": True}) + "\n")
        open(p, "w").write(json.dumps(pred[0]) + "\n")
        assert EV.main(["--truth", t, "--pred", p, "--classes", ",".join(classes),
                        "--out", os.path.join(d, "o.json")]) == 3
        assert not os.path.exists(os.path.join(d, "o.json"))


def test_22_a_flight_is_one_crossing_of_the_net_or_nothing():
    # the next contact on the same side: a contact was missed between them
    r, *_ = _scen("smash", force={36: 1, 54: 3})
    sig = r["evidence"]["signals"]["flight.time_to_next_s"]
    assert sig["state"] == RF.AMBIGUOUS and sig["reason"] == "NEXT_CONTACT_ON_THE_SAME_SIDE"
    assert r["stroke"] == RS.UNKNOWN and "smash" in r["not_ruled_out"]
    # the next contact four seconds later is not the end of this flight
    r = _run(((12, 2), (36, 1), (156, 2), (180, 1)), feet={1: (1.6, 1.5)},
             force={36: 1, 156: 2})[0][36]
    sig = r["evidence"]["signals"]["flight.time_to_next_s"]
    assert sig["state"] == RF.MISSING and sig["reason"] == "NO_NEXT_CONTACT_IN_THIS_FLIGHT"
    # a rally's last flight ends where the landing layer estimated it
    recs, *_ = _run(((12, 2), (36, 1), (60, 2)), landing_m=(1.0, 1.0), landing=True)
    end = recs[60]["evidence"]["signals"]["flight.end_depth_m"]
    assert end["state"] == RF.MEASURED and end["source"] == "landing estimate"
    assert abs(end["value"] - (NET_M - 1.0)) < 0.3
    assert recs[60]["evidence"]["signals"]["flight.time_to_next_s"]["state"] == RF.MISSING


def test_21_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"), encoding="utf-8").read()
    assert '"tests/test_doubles_stroke_rules.py"' in runner


TESTS = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]


def main() -> int:
    failed = 0
    for t in TESTS:
        try:
            t()
            print("  PASS", t.__name__)
        except Exception as exc:                                          # noqa: BLE001
            failed += 1
            print("  FAIL %s: %s: %s" % (t.__name__, type(exc).__name__, str(exc)[:400]))
    print("\n%d passed, %d failed" % (len(TESTS) - failed, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
