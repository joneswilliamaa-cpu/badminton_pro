"""
The coach dashboard's hitter and landing panel: its content
(streamlit_app/services/trajectory_evidence_service.py) and how it renders
(streamlit_app/dashboard/views/trajectory_evidence.py), including that the default route shows
nothing new and that refusals and failures are printed, not hidden.

    python tests/test_trajectory_evidence_panel.py      (or pytest)

SYNTHETIC ONLY: results are generated or written here, no video, stored analysis or model is used.
"""
from __future__ import annotations

import ast
import copy
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import production_flags as PF                      # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402
from streamlit_app.services import contact_analysis_router as CAR          # noqa: E402
from streamlit_app.services import contact_stroke_service as CSS           # noqa: E402
from streamlit_app.services import trajectory_evidence_service as TES      # noqa: E402
from streamlit_app.services import video_eligibility_service as VE         # noqa: E402

# These tests exercise the rights-records gate on the live records; the owner's video analysis
# policy (config/video_analysis_policy.json, UNRESTRICTED since 2026-11-03) is pinned to RECORDS
# here and tested on its own in tests/test_video_eligibility.py.
VE.override_policy_for_tests(VE.POLICY_RECORDS)

_PASSED, _FAILED = [], []
BOTH = {"side_first_attribution": True, "landing_estimate": True}
GEOM = {"status": "VALID", "width": 1280, "height": 720, "source": "DECODED_FIRST_FRAME",
        "geometry_version": "frame_geometry/1"}
CLEARED = {"version": VE.VERSION, "use": VE.USE, "state": VE.CLEARED, "reasons": [],
           "sha256_prefix": "0" * 12, "gate_verdict": "PASS"}
REFUSAL = {**CLEARED, "state": VE.REFUSED, "reasons": ["NO_RIGHTS_DECLARATION"],
           "gate_verdict": "BLOCKED"}


def _real_result(rights=CLEARED, discipline=None):
    """The flagged route on a synthetic rally, the frame decoder and rights answer stood in for."""
    w = SR.rally(contacts=((12, 2), (36, 1), (60, 2), (84, 1)), landing_m=(4.6, 11.6))
    b = CSS.ModelBundle()
    b.contact = SR.StubContactDetector(w["contacts"])
    b.contact_describe = b.contact.describe()
    decision = {"route": CAR.FLAGGED, "reason": "TEST",
                "flags": PF.Flags(PF.DEFAULTS, "<test>", PF.STATUS_LOADED)}
    orig = (CAR.decoded_frame_geometry, VE.check)
    CAR.decoded_frame_geometry = lambda a: dict(GEOM)
    VE.check = lambda a, *r, **k: rights
    TRL.override_for_tests(BOTH)
    try:
        out = CAR.run(b, copy.deepcopy(w["records"]), SR.analysis(w), {}, decision)
    finally:
        CAR.decoded_frame_geometry, VE.check = orig
        TRL.override_for_tests(None)
    if discipline:
        out["discipline"] = {"state": discipline}
    return out


def test_01_a_result_without_the_layers_has_no_panel():
    for r in (None, {}, {"events": []}, {"trajectory_layers": None}):
        assert TES.evidence(r) == {"schema": TES.SCHEMA, "present": False}, r


def test_02_the_panel_shows_hitter_landing_and_court_from_the_real_layers():
    ev = TES.evidence(_real_result(discipline="SINGLES"))
    assert ev["present"] and ev["rights"]["state"] == VE.CLEARED
    assert ev["court"] == {"shots_with_court": 1, "shots_without_court": 0}
    assert ev["frame_geometry"] == "VALID"
    rows = {r["frame"]: r for r in ev["contacts"]}
    assert rows[36]["hitter"] == "Track 1" and rows[60]["hitter"] == "Track 2"
    assert rows[36]["side"] == "top" and rows[36]["hitter_confidence"] is not None
    assert rows[36]["hitter_reasons"] == [] and rows[36]["court_validated"] is True
    # the serve: UNKNOWN, with its reason, and no number
    assert rows[12]["hitter"] == TES.UNKNOWN and rows[12]["hitter_confidence"] is None
    assert rows[12]["hitter_reasons"] == ["SIDE_UNRESOLVED"]
    land = {r["frame"]: r for r in ev["landings"]}
    assert set(land) == {84}, "a mid-rally flight has no landing row"
    assert land[84]["status"] == "ESTIMATED" and land[84]["line_call"] == "IN"
    assert land[84]["court_xy_m"] and land[84]["uncertainty_m"] > 0 and land[84]["reasons"] == []


def test_03_an_abstained_landing_shows_its_reasons_and_no_point():
    r = {"trajectory_layers": {}, "landing_estimate": {"state": "OK", "records": [
        {"contact_frame": 9, "status": "ABSTAINED", "reasons": ["SHUTTLE_LEFT_THE_FRAME"],
         "court_xy_m": None, "uncertainty_m": None, "line_call": None}]}}
    row = TES.evidence(r)["landings"][0]
    assert row["reasons"] == ["SHUTTLE_LEFT_THE_FRAME"]
    assert row["court_xy_m"] is None and row["line_call"] is None


def test_04_a_stroke_is_shown_beside_a_hitter_only_on_singles():
    """On any other format the served model read another partner's pose, so the label would
    describe somebody else."""
    block = {"state": "OK", "records": [{"frame": 5, "attribution": "TRACK", "track_id": 3,
                                         "confidence": 0.7, "reasons": [], "side": "top",
                                         "court": {"available": True}}]}
    named = {"frame_id": 5, "stroke_label": "smash", "stroke": "Smash", "stroke_confidence": 0.9,
             "classification": {"reason_short": "Named"}}
    declined = {"frame_id": 5, "stroke_label": None, "stroke": "Unknown",
                "stroke_confidence": 0.3, "classification": {"reason_short": "Below threshold"}}

    def row(event, state):
        return TES.evidence({"trajectory_layers": {}, "side_first_attribution": block,
                             "events": [event] if event else [],
                             "discipline": {"state": state}})["contacts"][0]
    s = row(named, "SINGLES")
    assert (s["stroke"], s["stroke_confidence"], s["stroke_reason"]) == ("Smash", 0.9, "Named")
    assert s["hitter"] == "Track 3"
    d = row(declined, "SINGLES")
    assert d["stroke"] == TES.UNKNOWN and d["stroke_confidence"] is None
    assert d["stroke_reason"] == "Below threshold"
    assert row(None, "SINGLES")["stroke_reason"] == "NO_STROKE_RECORD"
    for state in ("DOUBLES", "DISCIPLINE_UNKNOWN", None):
        o = row(named, state)
        assert (o["stroke"], o["stroke_confidence"], o["stroke_reason"]) == (
            TES.UNKNOWN, None, TES.R_STROKE_FORMAT), state
        assert o["hitter"] == "Track 3", "the hitter does not depend on the stroke"


def test_05_a_resolved_player_is_named_and_an_unresolved_track_stays_a_track():
    rec = {"frame": 5, "attribution": "TRACK", "track_id": 3, "persistent_player_id": "PLAYER_B"}
    assert TES._hitter(rec) == "PLAYER_B"
    assert TES._hitter({**rec, "persistent_player_id": None}) == "Track 3"
    assert TES._hitter({"attribution": "UNKNOWN", "track_id": None}) is None


def test_06_refused_and_failed_layers_are_visible():
    ev = TES.evidence(_real_result(REFUSAL))
    assert ev["rights"]["state"] == VE.REFUSED and not ev["contacts"] and not ev["landings"]
    for k in BOTH:
        assert ev["layers"][k] == {"state": TRL.STATE_REFUSED,
                                   "reasons": ["NO_RIGHTS_DECLARATION"], "message": None}
    ev = TES.evidence({"trajectory_layers": {}, "landing_estimate": {
        "available": False, "state": "LAYER_FAILED", "message": "ValueError: x"}})
    assert ev["layers"]["landing_estimate"]["state"] == "LAYER_FAILED"
    assert ev["layers"]["landing_estimate"]["message"] == "ValueError: x"


# ==================================================================== the view
def _at(route, result):
    """The panel in Streamlit's test runner, its two inputs stood in for."""
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.views import contact_stroke as CS

    def script():
        from streamlit_app.dashboard.views import trajectory_evidence as V
        V.render({"analysis": {"session_id": "s"}})
    calls = []

    def accessor(ctx):
        calls.append("result_for")
        return result
    orig = (CS.result_for, CAR.decide)
    CS.result_for, CAR.decide = accessor, lambda: {"route": route}
    try:
        at = AppTest.from_function(script, default_timeout=120).run()
    finally:
        CS.result_for, CAR.decide = orig
    at.calls = calls
    return at


def _text(at):
    return " ".join(e.value for kind in ("markdown", "caption", "warning", "error")
                    for e in getattr(at, kind))


def test_07_the_default_route_shows_nothing_and_reads_nothing():
    at = _at(CAR.LEGACY, _real_result())
    assert not at.exception, at.exception
    assert not at.calls, "the result was fetched on the legacy route"
    assert not at.dataframe and not _text(at)
    # routed, with no layer requested: still nothing
    at = _at(CAR.FLAGGED, {"events": []})
    assert not at.exception and not at.dataframe and not _text(at)
    assert at.calls == ["result_for"]


def test_08_the_view_renders_each_state():
    at = _at(CAR.FLAGGED, _real_result(discipline="SINGLES"))
    assert not at.exception, at.exception
    assert len(at.dataframe) == 2, "one table for hitters, one for landings"
    assert not at.error
    # the embedded overlay refuses this frame, because the live records clear no video
    assert [w.value for w in at.warning if "VIDEO_NOT_ELIGIBLE" not in w.value] == []
    text = _text(at)
    assert "Hitter and landing evidence" in text and "Unverified estimates" in text
    assert "1 camera shot(s) with a validated court, 0 without" in text
    hitters = at.dataframe[0].value
    assert "Track 1" in list(hitters["Hitter"]) and "Unknown" in list(hitters["Hitter"])
    assert "SIDE_UNRESOLVED" in list(hitters["Why no hitter"])
    assert list(at.dataframe[1].value["Line call"]) == ["IN"]
    # refused: said, with the reason, and no table
    at = _at(CAR.FLAGGED, _real_result(REFUSAL))
    assert not at.exception and not at.dataframe and len(at.warning) == 2
    assert "NO_RIGHTS_DECLARATION" in at.warning[0].value
    # failed: an error, not an empty section
    at = _at(CAR.FLAGGED, {"trajectory_layers": {}, "side_first_attribution": {
        "available": False, "state": "LAYER_FAILED", "message": "RuntimeError: boom"}})
    assert not at.exception and len(at.error) == 1 and "RuntimeError: boom" in at.error[0].value
    # a failed rights check reads as a failure
    at = _at(CAR.FLAGGED, _real_result({**REFUSAL, "state": VE.CHECK_FAILED,
                                        "reasons": ["RIGHTS_CHECK_ERROR:OSError"]}))
    assert not at.exception and len(at.error) == 2 and not at.warning


def test_12_end_to_end_the_real_page_route_and_rights_check_refuse_an_uncleared_video():
    """The Contact & Stroke page and the panel together, as `app._events` runs them: the real
    router decision, the real cached accessor and the real rights check on the live records. Only
    the models are a stub and the rally is generated. Then the same with everything off."""
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.views import contact_stroke as CS

    def script():
        import copy
        import streamlit as st
        from src.contact_events import synthetic_rally as SR
        from streamlit_app.dashboard.views import contact_stroke as CS
        from streamlit_app.dashboard.views import trajectory_evidence as V
        w = SR.rally(contacts=((12, 2), (36, 1), (60, 2), (84, 1)), landing_m=(4.6, 11.6))
        ctx = {"analysis": SR.analysis(w), "frames": copy.deepcopy(w["records"]), "labels": {},
               "key": "synthetic"}
        CS.render(ctx)
        st.session_state["page_rendered"] = True
        V.render(ctx)

    world = SR.rally(contacts=((12, 2), (36, 1), (60, 2), (84, 1)), landing_m=(4.6, 11.6))
    bundle = CSS.ModelBundle()
    bundle.contact = SR.StubContactDetector(world["contacts"])
    bundle.contact_describe = bundle.contact.describe()

    def page(route, layers):
        orig = CS._models
        CS._models = lambda: bundle
        CAR.override_for_tests(route)
        TRL.override_for_tests(layers)
        try:
            return AppTest.from_function(script, default_timeout=300).run()
        finally:
            CS._models = orig
            CAR.override_for_tests(None)
            TRL.override_for_tests(None)
    on = page(CAR.FLAGGED, BOTH)
    assert not on.exception, [e.value for e in on.exception]
    assert on.session_state["page_rendered"]
    text = _text(on)
    assert "Hitter and landing evidence" in text
    refused = [w.value for w in on.warning if "did not run on this video" in w.value]
    assert len(refused) == 2 and all(VE.R_NO_DIGEST in w for w in refused), refused
    off = page(CAR.LEGACY, BOTH)
    assert not off.exception, [e.value for e in off.exception]
    assert off.session_state["page_rendered"]
    assert "Hitter and landing evidence" not in _text(off)
    assert not [w for w in off.warning if "did not run on this video" in w.value]
    # with the panel's section removed, the page has the same sections either way (headings only:
    # the page's report preview carries the time it was generated)
    heads = lambda at: [m.value for m in at.markdown if "bd-section" in m.value  # noqa: E731
                        and "Hitter and landing" not in m.value]
    assert heads(on) == heads(off) and len(heads(off)) >= 5, (heads(on), heads(off))


def test_09_the_panel_hangs_off_the_contact_page_without_touching_it():
    src = open(os.path.join(ROOT, "streamlit_app", "dashboard", "app.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    guards = [n for n in tree.body if isinstance(n, ast.If) and "V_LAYERS" in ast.unparse(n)]
    assert len(guards) == 1 and ast.unparse(guards[0].test) == "active == 'events'", \
        [ast.unparse(g.test) for g in guards]
    assert src.index("VIEWS[active](") < src.index("V_LAYERS.render(")
    view =open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", "contact_stroke.py"),
                encoding="utf-8").read()
    assert "trajectory_evidence" not in view, "the protected page must not know about the panel"


def test_10_the_view_presents_and_the_service_only_reads():
    view = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views",
                             "trajectory_evidence.py"), encoding="utf-8").read()
    mods = {n.module for n in ast.walk(ast.parse(view)) if isinstance(n, ast.ImportFrom)}
    assert not any(m and m.startswith("src") for m in mods), mods
    svc = open(os.path.join(ROOT, "streamlit_app", "services", "trajectory_evidence_service.py"),
               encoding="utf-8").read()
    tree = ast.parse(svc)
    assert not [n for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))
                and "typing" not in ast.unparse(n) and "__future__" not in ast.unparse(n)]
    assert not [n for n in ast.walk(tree) if isinstance(n, ast.BinOp)
                and not isinstance(n.op, ast.Mod)], "no arithmetic on a measurement"


def test_11_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"), encoding="utf-8").read()
    assert '"tests/test_trajectory_evidence_panel.py"' in runner


# ==================================================================== runner
def _all():
    return sorted((k, v) for k, v in globals().items()
                  if k.startswith("test_") and callable(v))


if __name__ == "__main__":
    for name, fn in _all():
        try:
            fn()
            _PASSED.append(name)
            print(f"  PASS {name}")
        except Exception as exc:                                          # noqa: BLE001
            _FAILED.append(name)
            print(f"  FAIL {name}: {type(exc).__name__}: {exc}")
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
