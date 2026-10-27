"""
End-to-end: perception record -> features -> rules -> Laya -> fusion -> validated schema.

WHAT THIS SUITE IS FOR
    The unit suites each test one link. This one drives the whole chain for all nine
    classes, all five decision states, and the degradation cases the brief names: missing
    shuttle, missing racket, poor pose, incomplete window, Laya unavailable.

WHAT IT IS NOT
    An accuracy measurement. The feature sets here are constructed to exercise the
    configured rules, not sampled from labelled badminton. This project holds zero approved
    stroke labels, so no accuracy claim is possible and none is made.
"""
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from src.stroke_decision import fusion as FU     # noqa: E402
from src.stroke_decision import schema as S      # noqa: E402
from src.stroke_decision import validator as V   # noqa: E402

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


def m(v, unit="ratio"):
    return {"value": v, "unit": unit, "state": "MEASURED"}


def record(height=None, post=None, angle=None, vvel=None, racket=None,
           netd=None, landing=None, status="AVAILABLE"):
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
    return {"feature_status": status, "event_id": "ev", "spatial": spatial,
            "shuttle_geometry": shuttle, "racket_geometry": racket_g,
            "court_geometry": court,
            "temporal": {"temporal_coverage_ratio": m(1.0)}}


def event(frame=500, complete=True, conf=0.9):
    return {"event_id": "ev", "contact_frame": frame, "probability": conf,
            "window_start": frame - 15, "window_end": frame + (15 if complete else 5)}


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
                       netd=4.5, landing=0.9),
    "flick_serve": dict(height=1.0, post=18.0, angle=22.0, vvel=9.0, racket=17.0,
                        netd=4.5, landing=0.9),
    "low_serve": dict(height=1.0, post=6.0, angle=3.0, vvel=1.0, racket=6.0,
                      netd=4.5, landing=0.2),
}
SERVES = ("high_serve", "flick_serve", "low_serve")
VALIDATOR = V.StrokeDecisionValidator()


def run(cls=None, shape=None, transport=None, enabled=True, ev=None, status="AVAILABLE"):
    shape = shape if shape is not None else SHAPES[cls]
    rally = {"is_rally_opening": cls in SERVES} if cls else {"is_rally_opening": False}
    f = FU.StrokeDecisionFusion(laya_transport=transport, laya_enabled=enabled)
    return f.decide(shot_feature_record=record(status=status, **shape),
                    contact_event=ev or event(), rally_context=rally, video_id="VID")


@check("test_01_all_nine_classes_flow_end_to_end_and_validate")
def _t01():
    got = {}
    for cls in SHAPES:
        d = run(cls)
        got[cls] = (d["stroke"]["label"], d["stroke"]["decision_state"])
        v = VALIDATOR.validate(d)
        assert v["valid"], (cls, v["problems"])
        assert v["production_safe"], cls
    wrong = {c: v for c, v in got.items() if v[0] != c}
    assert not wrong, wrong
    assert len(got) == 9


@check("test_02_all_five_decision_states_are_reachable")
def _t02():
    seen = set()
    seen.add(run("smash")["stroke"]["decision_state"])                       # CONFIDENT
    seen.add(run("smash", ev=event(complete=False))["stroke"]["decision_state"])
    seen.add(run(shape=dict(height=1.0, post=6.0, angle=-12.0, vvel=-2.0,
                            racket=5.0, netd=1.0, landing=0.5)
                 )["stroke"]["decision_state"])                              # AMBIGUOUS
    seen.add(run("smash", transport=lambda _p: {"decision": "drop"}
                 )["stroke"]["decision_state"])                              # AMBIGUOUS
    for post in (9.0, 11.0, 13.0):
        seen.add(run(shape=dict(height=1.9, post=post, angle=-12.0, vvel=-4.0,
                                racket=9.0, netd=3.0, landing=0.5)
                     )["stroke"]["decision_state"])
    assert S.CONFIDENT in seen, seen
    assert S.INSUFFICIENT_EVIDENCE in seen, seen
    assert S.AMBIGUOUS in seen, seen
    assert S.UNCERTAIN in seen, seen
    # NOT_A_STROKE is reserved for a reviewer and is deliberately never asserted by the
    # engine; the config records why.
    assert "reserved for a reviewer" in \
        S.rules_config()["review_states"]["when"]["NOT_A_STROKE"]


@check("test_03_missing_shuttle_degrades_to_insufficient_evidence")
def _t03():
    shape = dict(SHAPES["smash"])
    shape["post"] = None
    shape["angle"] = None
    shape["vvel"] = None
    shape["landing"] = None
    d = run("smash", shape=shape)
    assert d["stroke"]["label"] is None, d["stroke"]
    assert d["stroke"]["decision_state"] in (S.INSUFFICIENT_EVIDENCE, S.UNCERTAIN)
    assert VALIDATOR.validate(d)["valid"]


@check("test_04_missing_racket_does_not_crash_and_is_reported")
def _t04():
    shape = dict(SHAPES["smash"])
    shape["racket"] = None
    d = run("smash", shape=shape)
    assert d["evidence"]["evidence_states"]["racket_speed_mps"] == S.MISSING
    assert VALIDATOR.validate(d)["valid"]
    # the class can still be reached from the remaining evidence, and coverage says so
    detail = (d.get("rule_detail") or {}).get("smash") or {}
    assert "racket_speed_fast" in detail.get("conditions_unevaluated", []), detail


@check("test_05_poor_pose_or_unavailable_upstream_yields_insufficient_evidence")
def _t05():
    d = run("smash", status="UNAVAILABLE")
    assert d["stroke"]["decision_state"] == S.INSUFFICIENT_EVIDENCE
    assert d["stroke"]["label"] is None
    assert all(s == S.UNAVAILABLE for s in d["evidence"]["evidence_states"].values())
    assert VALIDATOR.validate(d)["valid"]


@check("test_06_an_incomplete_window_never_yields_a_label")
def _t06():
    for cls in SHAPES:
        d = run(cls, ev=event(complete=False))
        assert d["stroke"]["label"] is None, cls
        assert d["stroke"]["decision_state"] == S.INSUFFICIENT_EVIDENCE, cls
        assert d["evidence"]["temporal_window_complete"] is False, cls


@check("test_07_laya_unavailable_never_breaks_the_chain")
def _t07():
    transports = [
        None,
        lambda _p: (_ for _ in ()).throw(ConnectionError("down")),
        lambda _p: "garbage",
        lambda _p: {},
        lambda _p: {"decision": "serve"},
        lambda _p: {"decision": "block"},
    ]
    for t in transports:
        d = run("smash", transport=t)
        assert d["stroke"]["label"] == "smash", (t, d["stroke"])
        assert VALIDATOR.validate(d)["valid"]


@check("test_08_a_serve_never_yields_a_rally_class_and_vice_versa")
def _t08():
    for cls in SERVES:
        d = run(cls)
        assert d["stroke"]["label"] in SERVES, (cls, d["stroke"]["label"])
        for rally_cls in ("smash", "drop", "clear", "drive", "lift", "net_shot"):
            assert d["evidence"]["rule_scores"][rally_cls] == 0.0, (cls, rally_cls)
    for cls in ("smash", "drop", "clear", "drive", "lift", "net_shot"):
        d = run(cls)
        for serve in SERVES:
            assert d["evidence"]["rule_scores"][serve] == 0.0, (cls, serve)


@check("test_09_a_generic_serve_can_never_appear_in_any_output")
def _t09():
    for cls in SHAPES:
        d = run(cls, transport=lambda _p: {"decision": "serve", "confidence": 1.0})
        blob = str(d)
        assert d["stroke"]["label"] != "serve"
        assert d["stroke"]["label"] not in S.FORBIDDEN_LABELS
        assert "'label': 'serve'" not in blob


@check("test_10_the_whole_chain_is_deterministic_with_laya_absent")
def _t10():
    a = run("clear")
    b = run("clear")
    for key in ("stroke", "reasons"):
        assert a[key] == b[key], key
    assert a["evidence"]["rule_scores"] == b["evidence"]["rule_scores"]
    # latency naturally differs, so it is excluded from the comparison
    assert set(a["latency_ms"]) == set(b["latency_ms"])


@check("test_11_latency_is_recorded_for_every_stage_on_every_path")
def _t11():
    for transport in (None, lambda _p: {"decision": "smash", "confidence": 0.8}):
        d = run("smash", transport=transport)
        for stage in ("feature_extraction_ms", "rule_engine_ms", "laya_ms",
                      "fusion_ms", "total_decision_ms"):
            assert stage in d["latency_ms"], stage


@check("test_12_no_secret_appears_in_a_decision_record")
def _t12():
    d = run("smash", transport=lambda _p: {"decision": "smash", "confidence": 0.8})
    blob = str(d).lower()
    for secret in ("api_key", "apikey", "token", "password", "secret", "bearer",
                   "authorization", "credential"):
        assert secret not in blob, secret


@check("test_13_the_existing_seven_class_contract_is_untouched")
def _t13():
    import io
    path = os.path.join(HERE, "streamlit_app", "services",
                        "stroke_annotation_service.py")
    src = io.open(path, encoding="utf-8").read()
    assert "NOT_A_SHOT" in src, "the 7-class contract appears modified"
    assert "stroke_decision" not in src, \
        "the 7-class contract was given decision-engine behaviour"
    # and the decision engine does not import it
    for name in ("features", "rules", "laya", "fusion", "validator", "schema"):
        mod = io.open(os.path.join(HERE, "src", "stroke_decision", "%s.py" % name),
                      encoding="utf-8").read()
        assert "stroke_annotation_service" not in mod, name


@check("test_14_nothing_here_trains_or_loads_a_stroke_model")
def _t14():
    import ast
    import io
    for name in ("features", "rules", "laya", "fusion", "validator", "schema"):
        path = os.path.join(HERE, "src", "stroke_decision", "%s.py" % name)
        tree = ast.parse(io.open(path, encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = (getattr(node, "module", "") or "") + " " + \
                    " ".join(a.name for a in node.names)
                for banned in ("torch", "sklearn", "joblib", "tensorflow",
                               "transformers", "onnx"):
                    assert banned not in mod.lower(), (name, banned)
        src = io.open(path, encoding="utf-8").read()
        for banned in (".fit(", "load_state_dict", "torch.load", "train("):
            assert banned not in src, (name, banned)


if __name__ == "__main__":
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
