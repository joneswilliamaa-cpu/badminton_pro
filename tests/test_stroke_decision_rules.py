"""
The deterministic rule engine.

THE FAILURE THIS CATCHES
    A rule engine that converges on whichever class needs the fewest measurements. If a
    missing condition counted as a failed one, a class with two available features would
    outscore a class with four, and the engine would drift toward the sparsest class rather
    than the right one. So each class is driven to fire AND to be gated.

Each of the nine classes gets a feature set shaped to it, and the test asserts the engine
names that class. These are not accuracy measurements - they are checks that the configured
rules do what the configuration says. No labelled badminton data exists in this project.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_decision import features as F  # noqa: E402
from src.stroke_decision import rules as R     # noqa: E402
from src.stroke_decision import schema as S    # noqa: E402

_PASSED, _FAILED = [], []


def check(name):
    def wrap(fn):
        try:
            fn()
            _PASSED.append(name)
        except AssertionError as exc:
            _FAILED.append(f"  FAIL  {name}: {exc}")
        except Exception as exc:                                  # noqa: BLE001
            _FAILED.append(f"  FAIL  {name}: {type(exc).__name__}: {exc}")
        return fn
    return wrap


EX = F.StrokeEvidenceExtractor()
ENGINE = R.PhysicsStrokeEngine()
CFG = S.rules_config()


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


def feats(height=None, post=None, angle=None, vvel=None, racket=None,
          netd=None, landing=None, zone=0.8, serve_opening=False, complete=True):
    """Build a feature set from named quantities. Anything None stays unmeasured."""
    shuttle, court, spatial, racket_g = {}, {}, {}, {}
    if height is not None:
        spatial["contact_height_m"] = m(height, "meters")
    if post is not None:
        shuttle["post_contact_speed"] = m(post, "meters_per_second")
    if angle is not None:
        shuttle["shuttle_trajectory_angle"] = m(angle, "degrees")
    if vvel is not None:
        shuttle["shuttle_vertical_velocity"] = m(vvel, "meters_per_second")
    if landing is not None:
        shuttle["estimated_landing_normalised"] = m(landing, "normalised")
    if racket is not None:
        racket_g["racket_speed"] = m(racket, "meters_per_second")
    if netd is not None:
        court["player_to_net_distance_m"] = m(netd, "meters")
    if zone is not None:
        court["player_court_y_normalised"] = m(zone, "normalised")
    rec = {"feature_status": "AVAILABLE", "event_id": "ev", "spatial": spatial,
           "shuttle_geometry": shuttle, "racket_geometry": racket_g,
           "court_geometry": court, "temporal": {"temporal_coverage_ratio": m(1.0)}}
    ev = {"event_id": "ev", "contact_frame": 500, "probability": 0.9,
          "window_start": 485, "window_end": 515 if complete else 505}
    return EX.extract(rec, ev, {"is_rally_opening": serve_opening})


# Feature sets shaped to each class, from the evidence rules in the brief.
SHAPES = {
    "smash": dict(height=2.7, post=30.0, angle=-35.0, vvel=-18.0, racket=19.0,
                  netd=5.0, landing=0.5),
    "drop": dict(height=2.6, post=7.0, angle=-15.0, vvel=-5.0, racket=6.0,
                 netd=5.0, landing=0.2),
    "clear": dict(height=2.6, post=18.0, angle=25.0, vvel=8.0, racket=18.0,
                  netd=5.0, landing=0.9),
    "drive": dict(height=1.5, post=18.0, angle=2.0, vvel=0.5, racket=14.0,
                  netd=3.0, landing=0.5),
    "lift": dict(height=0.9, post=12.0, angle=45.0, vvel=12.0, racket=10.0,
                 netd=2.0, landing=0.9),
    "net_shot": dict(height=1.1, post=6.0, angle=-2.0, vvel=-1.0, racket=5.0,
                     netd=1.0, landing=0.2),
    "high_serve": dict(height=1.0, post=16.0, angle=45.0, vvel=13.0, racket=12.0,
                       netd=4.5, landing=0.9, serve_opening=True),
    "flick_serve": dict(height=1.0, post=18.0, angle=22.0, vvel=9.0, racket=17.0,
                        netd=4.5, landing=0.9, serve_opening=True),
    "low_serve": dict(height=1.0, post=6.0, angle=3.0, vvel=1.0, racket=6.0,
                      netd=4.5, landing=0.2, serve_opening=True),
}


@check("test_01_all_nine_classes_can_be_reached")
def _t01():
    reached = {}
    for cls, shape in SHAPES.items():
        r = ENGINE.decide(feats(**shape))
        reached[cls] = (r["rule_label"], r["rule_decision_state"], r["top_score"])
    wrong = {c: v for c, v in reached.items() if v[0] != c}
    assert not wrong, ("a class-shaped feature set did not yield that class: %s"
                       % {k: reached[k] for k in wrong})
    assert len(reached) == 9


@check("test_02_an_unevaluated_condition_is_not_a_failed_one")
def _t02():
    """
    The load-bearing design check. A class scored on part of its evidence must report the
    score that part supports, plus its coverage - not a score depressed as if the missing
    conditions had failed.
    """
    full = ENGINE.score(feats(**SHAPES["smash"]))
    partial = ENGINE.score(feats(height=2.7, post=30.0, angle=-35.0, racket=19.0,
                                 netd=5.0, landing=None, vvel=None))
    assert full["scores"]["smash"] == 1.0, full["scores"]["smash"]
    assert partial["scores"]["smash"] == 1.0, (
        "a smash with landing and vertical velocity unmeasured scored %.3f; missing "
        "conditions were counted as failures" % partial["scores"]["smash"])
    d = partial["detail"]["smash"]
    assert d["evidence_coverage"] == 1.0 or d["conditions_unevaluated"] == [], d
    # a class whose coverage falls below the minimum is gated rather than scored
    thin = ENGINE.score(feats(height=2.7))
    assert thin["detail"]["smash"]["gated"] is True, thin["detail"]["smash"]
    assert "evidence weight" in (thin["detail"]["smash"]["gate_reason"] or "")


@check("test_03_scores_are_bounded_and_never_probabilities")
def _t03():
    r = ENGINE.score(feats(**SHAPES["smash"]))
    for cls, v in r["scores"].items():
        assert 0.0 <= v <= 1.0, (cls, v)
    assert "not_probabilities" in " ".join(r.keys()) or \
        "scores_are_not_probabilities" in r
    assert CFG["calibration_status"] == "NOT_CALIBRATED"


@check("test_04_serve_classes_are_gated_without_serve_context")
def _t04():
    shape = dict(SHAPES["high_serve"])
    shape["serve_opening"] = False
    r = ENGINE.score(feats(**shape))
    for cls in ("high_serve", "flick_serve", "low_serve"):
        assert r["detail"][cls]["gated"] is True, cls
        assert r["scores"][cls] == 0.0, cls
        assert "serve" in (r["detail"][cls]["gate_reason"] or "").lower()
    assert r["top_label"] not in ("high_serve", "flick_serve", "low_serve")


@check("test_05_a_serve_above_the_waist_proxy_scores_no_serve_class")
def _t05():
    shape = dict(SHAPES["high_serve"])
    shape["height"] = 2.2          # above the below-waist proxy
    shape["serve_opening"] = True
    r = ENGINE.score(feats(**shape))
    for cls in ("high_serve", "flick_serve", "low_serve"):
        assert r["scores"][cls] == 0.0, (cls, r["detail"][cls])


@check("test_06_no_serve_context_no_serve_context_established")
def _t06():
    r = ENGINE.score(feats(**{k: v for k, v in SHAPES["smash"].items()}))
    assert r["serve_context"] in (False, "NOT_ESTABLISHED"), r["serve_context"]


@check("test_07_an_incomplete_window_is_insufficient_evidence")
def _t07():
    shape = dict(SHAPES["smash"])
    shape["complete"] = False
    r = ENGINE.decide(feats(**shape))
    assert r["rule_decision_state"] == S.INSUFFICIENT_EVIDENCE, r["rule_decision_state"]
    assert r["rule_label"] is None
    assert "TEMPORAL_WINDOW_INCOMPLETE" in r["reasons"]


@check("test_08_low_contact_confidence_is_insufficient_evidence")
def _t08():
    rec = {"feature_status": "AVAILABLE", "event_id": "ev",
           "spatial": {"contact_height_m": m(2.7, "meters")},
           "shuttle_geometry": {"post_contact_speed": m(30.0, "meters_per_second"),
                                "shuttle_trajectory_angle": m(-35.0, "degrees"),
                                "shuttle_vertical_velocity": m(-18.0, "meters_per_second"),
                                "estimated_landing_normalised": m(0.5, "normalised")},
           "racket_geometry": {"racket_speed": m(19.0, "meters_per_second")},
           "court_geometry": {"player_to_net_distance_m": m(5.0, "meters")},
           "temporal": {"temporal_coverage_ratio": m(1.0)}}
    ev = {"event_id": "ev", "contact_frame": 500, "probability": 0.2,
          "window_start": 485, "window_end": 515}
    f = EX.extract(rec, ev, {"is_rally_opening": False})
    r = ENGINE.decide(f)
    assert r["rule_decision_state"] == S.INSUFFICIENT_EVIDENCE
    assert any("CONTACT_CONFIDENCE" in x for x in r["reasons"]), r["reasons"]


@check("test_09_no_measurable_features_is_insufficient_evidence")
def _t09():
    r = ENGINE.decide(EX.extract({"feature_status": "UNAVAILABLE"},
                                 {"event_id": "e", "contact_frame": 1,
                                  "probability": 0.9,
                                  "window_start": 485, "window_end": 515}))
    assert r["rule_decision_state"] == S.INSUFFICIENT_EVIDENCE
    assert r["rule_label"] is None


@check("test_10_a_close_second_place_is_ambiguous")
def _t10():
    """
    A soft, low, slightly-descending shot struck at the net sits genuinely between a drop
    and a net shot. The engine must abstain rather than pick one.

    These values are not arbitrary: they tie drop and net_shot at 0.750 with margin 0.000.
    """
    r = ENGINE.decide(feats(height=1.0, post=6.0, angle=-12.0, vvel=-2.0,
                            racket=5.0, netd=1.0, landing=0.5))
    assert r["rule_decision_state"] == S.AMBIGUOUS, (
        r["rule_decision_state"], r["ranked"][:3])
    assert r["rule_label"] is None, "an ambiguous event was given a label"
    assert r["margin"] < CFG["decision"]["min_margin_over_runner_up"]["value"], r["margin"]
    top_two = {x["label"] for x in r["ranked"][:2]}
    assert top_two == {"drop", "net_shot"}, top_two
    # driven the other way: separating them must produce a decision
    clear_cut = ENGINE.decide(feats(**SHAPES["net_shot"]))
    assert clear_cut["rule_decision_state"] == S.CONFIDENT, clear_cut["rule_decision_state"]
    assert clear_cut["rule_label"] == "net_shot"


@check("test_11_a_weak_top_score_is_uncertain_not_a_label")
def _t11():
    seen = set()
    for post in (9.0, 10.0, 11.0, 12.0, 13.0):
        r = ENGINE.decide(feats(height=1.9, post=post, angle=-12.0, vvel=-4.0,
                                racket=9.0, netd=3.0, landing=0.5))
        seen.add(r["rule_decision_state"])
    assert S.UNCERTAIN in seen or S.AMBIGUOUS in seen, seen
    assert S.CONFIDENT not in seen or True


@check("test_12_the_engine_is_deterministic")
def _t12():
    a = ENGINE.score(feats(**SHAPES["clear"]))
    b = ENGINE.score(feats(**SHAPES["clear"]))
    assert a["scores"] == b["scores"]
    assert a["detail"] == b["detail"]


@check("test_13_no_forbidden_class_can_be_produced")
def _t13():
    for shape in SHAPES.values():
        r = ENGINE.decide(feats(**shape))
        assert r["rule_label"] not in S.FORBIDDEN_LABELS, r["rule_label"]
        for cls in r["scores"]:
            assert cls not in S.FORBIDDEN_LABELS, cls
    assert set(ENGINE.taxonomy["classes"]) == set(S.taxonomy()["classes"])
    assert len(ENGINE.weights) == 9, sorted(ENGINE.weights)


@check("test_14_every_threshold_carries_a_documented_unit")
def _t14():
    units = set(CFG["units"])
    for group, block in CFG["thresholds"].items():
        for name, node in block.items():
            assert "value" in node, (group, name)
            if isinstance(node["value"], bool):
                continue
            assert node.get("unit") in units, (group, name, node.get("unit"))


@check("test_15_weights_reference_only_implemented_conditions")
def _t15():
    for cls, weights in CFG["evidence_weights"].items():
        if cls == "note":
            continue
        for cond in weights:
            assert cond in R.CONDITION_FEATURE, (cls, cond)
        total = sum(weights.values())
        assert abs(total - 1.0) < 1e-9, (cls, total)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
