"""
The contact evaluation scope: hitter attribution, landing estimation and the coach dashboard's outputs
and overlay switched on for EVALUATION in one process, with production unchanged.

    python tests/test_contact_evaluation_scope.py      (or pytest)

Covers streamlit_app/services/contact_evaluation_scope.py, its entry point
(streamlit_app/dashboard/evaluation_app.py) and command (scripts/evaluation_scope.py), and what the
scope reaches: the layer switch (trajectory_layers.install_scope), the dashboard route
(contact_analysis_router.install_scope), the rights service's process use, the panel's court and
scope content, and the overlay's frame checks. SYNTHETIC ONLY: the rallies are generated, the contact
detector is a labelled stub, a clip is generated into a new temporary folder and named as generated
for one block, and no footage, stored analysis or dataset is read.
"""
from __future__ import annotations

import ast
import contextlib
import copy
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import production_flags as PF                      # noqa: E402
from src.contact_events import rollout as RO                               # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402
from streamlit_app.services import contact_analysis_router as CAR          # noqa: E402
from streamlit_app.services import contact_evaluation_scope as ESS         # noqa: E402
from streamlit_app.services import contact_stroke_service as CSS           # noqa: E402
from streamlit_app.services import courtside_overlay_service as COS        # noqa: E402
from streamlit_app.services import trajectory_evidence_service as TES      # noqa: E402
from streamlit_app.services import video_eligibility_service as VE         # noqa: E402

# These tests exercise the rights-records gate itself; the owner's video analysis policy
# (config/video_analysis_policy.json, UNRESTRICTED since 2026-11-03) is pinned to RECORDS here
# and tested on its own in tests/test_video_eligibility.py.
VE.override_policy_for_tests(VE.POLICY_RECORDS)

_PASSED, _FAILED = [], []
ALL = {f: True for f in ESS.FEATURES}
LAYERS_ONLY = {ESS.HITTER: True, ESS.LANDING: True}
SINGLES = dict(contacts=((12, 2), (36, 1), (60, 2), (84, 1)), landing_m=(4.6, 11.6))
LAYER_KEYS = {"trajectory_layers", "side_first_attribution", "landing_estimate", "hitter_stroke"}
CONFIGS = ("config/contact_trajectory_layers.json", "config/contact_dashboard_integration.json",
           "config/contact_production_flags.json", "config/court_identity_alignment.json")
NOT_CLEARED = os.path.join(tempfile.gettempdir(), "ab" * 16 + ".mp4")


def _bytes(rel):
    p = os.path.join(ROOT, rel)
    return open(p, "rb").read() if os.path.exists(p) else None


@contextlib.contextmanager
def _scope(features=None, label="test-scope", require=()):
    s = ESS.activate(ESS.build(label, ALL if features is None else features), require)
    try:
        yield s
    finally:
        ESS.deactivate()


def _clip(wh=SR.FRAME_WH, n=4):
    """A generated clip in a new temporary folder."""
    import cv2
    import numpy as np
    path = os.path.join(tempfile.mkdtemp(), "generated.mp4")
    out = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"mp4v"), 30.0, tuple(wh))
    for _ in range(n):
        out.write(np.zeros((wh[1], wh[0], 3), np.uint8))
    out.release()
    return path


def _bundle(world):
    b = CSS.ModelBundle()
    b.contact = SR.StubContactDetector(world["contacts"])
    b.contact_describe = b.contact.describe()
    return b


def _run(world, video=None, generated=True, decision=None):
    """The dashboard's route (CAR.run) on a world in whatever scope is active. `video` is the
    analysis's file; `generated` names it as a generated clip for the call only."""
    an = {**SR.analysis(world), "video": video} if video else SR.analysis(world)
    recs = copy.deepcopy(world["records"])
    with (VE.register_synthetic_scoped(video) if video and generated else
          contextlib.nullcontext()):
        out = CAR.run(_bundle(world), recs, an, {}, decision or CAR.decide())
    return out, recs, an


def _by_frame(block):
    return {r.get("frame", r.get("contact_frame")): r for r in (block or {}).get("records") or []}


def _nothing_switched():
    assert ESS.current() is None and VE.process_use() is None
    assert CAR.current().status != CAR.STATUS_SCOPED and CAR.decide()["route"] == CAR.LEGACY
    assert TRL.current().status != TRL.STATUS_SCOPED and not TRL.current().any_enabled


# ==================================================================== no scope
def test_01_without_a_scope_everything_is_production_exactly():
    _nothing_switched()
    assert VE.check({"video": NOT_CLEARED})["use"] == VE.USE
    old = os.environ.get(VE.ENV_USE)
    os.environ[VE.ENV_USE] = "evaluation"
    try:
        assert VE.check({"video": NOT_CLEARED})["use"] == VE.USE, "check never reads the environment"
    finally:
        if old is None:
            os.environ.pop(VE.ENV_USE, None)
        else:
            os.environ[VE.ENV_USE] = old
    assert RO.state()["state"] == "LEGACY_ALL_OFF" and PF.current().is_default
    assert not os.path.exists(os.path.join(ROOT, "config", "contact_trajectory_layers.json"))
    assert CAR.load().route == CAR.LEGACY


# ==================================================================== the scope record
def test_02_a_scope_is_validated_whole_and_a_refusal_switches_nothing():
    for label, feats, why in (
            ("x", ALL, ESS.R_LABEL), ("Bad Label!", ALL, ESS.R_LABEL), (None, ALL, ESS.R_LABEL),
            ("ok-label", [ESS.HITTER], ESS.R_FEATURES),
            ("ok-label", {**ALL, "hitter_stroke_rules": True}, ESS.R_UNKNOWN + "hitter_stroke_rules"),
            ("ok-label", {ESS.HITTER: "true"}, ESS.R_NOT_BOOL + ESS.HITTER),
            ("ok-label", {ESS.OUTPUTS: True, ESS.OVERLAY: True}, ESS.R_NO_LAYER),
            ("ok-label", {ESS.CONSENSUS: True}, ESS.R_NO_LAYER),
            ("ok-label", {}, ESS.R_NO_LAYER)):
        s = ESS.build(label, feats)
        assert not s.active and why in s.errors, (label, feats, s.errors)
        try:
            ESS.activate(s)
            raise AssertionError("an invalid scope activated")
        except ESS.ScopeRefused as exc:
            assert why in exc.errors
        _nothing_switched()
    # a required feature that is not enabled refuses the whole scope
    try:
        ESS.activate(ESS.build("ok-label", LAYERS_ONLY), require=(ESS.OUTPUTS,))
        raise AssertionError("activated without a required feature")
    except ESS.ScopeRefused as exc:
        assert exc.errors == [ESS.R_REQUIRED + ESS.OUTPUTS]
    _nothing_switched()


def test_03_a_scope_record_is_read_only_from_its_folder_and_its_decisions_are_recomputed():
    d = tempfile.mkdtemp()
    s = ESS.build("record-test", ALL)
    path = ESS.write_record(s, d)
    assert path == os.path.join(d, "record-test", ESS.RECORD_NAME)
    assert ESS.write_record(s, d) == path, "the same features reuse the record"
    try:
        ESS.write_record(ESS.build("record-test", LAYERS_ONLY), d)
        raise AssertionError("a label changed meaning")
    except ESS.ScopeRefused as exc:
        assert exc.errors == [ESS.R_LABEL_TAKEN]
    try:
        ESS.write_record(ESS.build("x", ALL), d)
        raise AssertionError("an invalid scope was recorded")
    except ESS.ScopeRefused:
        pass
    good = ESS.load(path, d)
    assert good.active and good.fingerprint == s.fingerprint
    # a forged decision in the file is never trusted
    doc = json.load(open(path, encoding="utf-8"))
    doc["decisions_when_written"][ESS.CONSENSUS]["decision"] = ESS.ENABLED
    forged = os.path.join(d, "forged", ESS.RECORD_NAME)
    os.makedirs(os.path.dirname(forged))
    json.dump({**doc, "label": "forged"}, open(forged, "w", encoding="utf-8"))
    assert ESS.load(forged, d).decisions[ESS.CONSENSUS]["decision"] == ESS.BLOCKED
    outside = os.path.join(tempfile.mkdtemp(), ESS.RECORD_NAME)
    json.dump(doc, open(outside, "w", encoding="utf-8"))
    bad_schema = os.path.join(d, "bad", ESS.RECORD_NAME)
    os.makedirs(os.path.dirname(bad_schema))
    json.dump({**doc, "schema": "other/1"}, open(bad_schema, "w", encoding="utf-8"))
    unreadable = os.path.join(d, "unreadable", ESS.RECORD_NAME)
    os.makedirs(os.path.dirname(unreadable))
    open(unreadable, "w", encoding="utf-8").write("{not json")
    for p, why in ((None, ESS.R_NO_RECORD), ("", ESS.R_NO_RECORD), (outside, ESS.R_OUTSIDE),
                   (d, ESS.R_OUTSIDE), (bad_schema, ESS.R_SCHEMA),
                   (unreadable, ESS.R_UNREADABLE)):
        assert ESS.load(p, d).errors == [why], (p, ESS.load(p, d).errors)
    # the default folder is the scope folder under outputs/, so a record elsewhere is refused
    assert ESS.load(path).errors == [ESS.R_OUTSIDE]


# ==================================================================== the decisions
def test_04_feature_dependencies():
    g = ESS.gate({ESS.OUTPUTS: True, ESS.OVERLAY: True})
    assert g[ESS.OUTPUTS]["decision"] == ESS.BLOCKED
    assert g[ESS.OUTPUTS]["reasons"] == [ESS.R_DEPENDENCY + ESS.HITTER + "|" + ESS.LANDING]
    assert g[ESS.OVERLAY]["decision"] == ESS.BLOCKED
    assert g[ESS.OVERLAY]["reasons"] == [ESS.R_DEPENDENCY + ESS.OUTPUTS,
                                         ESS.R_DEPENDENCY + ESS.HITTER]
    g = ESS.gate({ESS.LANDING: True, ESS.OUTPUTS: True, ESS.OVERLAY: True})
    assert g[ESS.OUTPUTS]["decision"] == ESS.ENABLED
    assert g[ESS.OVERLAY]["decision"] == ESS.BLOCKED
    assert g[ESS.OVERLAY]["reasons"] == [ESS.R_DEPENDENCY + ESS.HITTER]
    g = ESS.gate({ESS.HITTER: True, ESS.OVERLAY: True})
    assert g[ESS.OVERLAY]["reasons"] == [ESS.R_DEPENDENCY + ESS.OUTPUTS]
    g = ESS.gate(ALL)
    assert [f for f in ESS.FEATURES if g[f]["decision"] == ESS.ENABLED] == [
        ESS.HITTER, ESS.LANDING, ESS.OUTPUTS, ESS.OVERLAY]
    none = ESS.gate({})
    assert set(none) == set(ESS.FEATURES)
    assert all(none[f]["decision"] == ESS.NOT_REQUESTED for f in none), none
    # every decision says what production decides for the matching feature: blocked
    prod = RO.gate()["features"]
    for f in ESS.FEATURES:
        p = prod[ESS.PRODUCTION_FEATURE[f]]
        assert g[f]["production_decision"] == p["decision"] == RO.BLOCK
        assert g[f]["production_reasons"] == p["reasons"] and p["reasons"]
    s = ESS.build("dep-test", {ESS.LANDING: True})
    assert s.layer_values() == {"side_first_attribution": False, "landing_estimate": True,
                                "hitter_stroke_rules": False}


def test_05_court_consensus_is_blocked_with_its_own_gates_exact_reasons_and_never_applied():
    live = RO.gate()["features"]["court_policy_shot_consensus"]["reasons"]
    assert live == ["NO_OWNER_AUTHORISATION",
                    "NO_PASSING_INDEPENDENT_EVALUATION:court_policy_shot_consensus"], live
    g = ESS.gate(ALL)[ESS.CONSENSUS]
    assert g["decision"] == ESS.BLOCKED and g["reasons"] == live + [ESS.R_CONSENSUS]
    # even when its own gate would allow it, the scope never switches it
    ev = {"evaluations_passed": ["court_policy_shot_consensus"],
          "features_authorised": sorted(RO.FEATURES), "human_review_for_unknown_hitters": True,
          "evaluation_file_present": True}
    g = ESS.gate(ALL, ev)[ESS.CONSENSUS]
    assert g["decision"] == ESS.BLOCKED and g["reasons"] == [ESS.R_CONSENSUS]
    assert g["production_decision"] == RO.ALLOW
    with _scope():
        d = CAR.decide()
        assert d["route"] == CAR.FLAGGED and d["flags"].court_policy == PF.COURT_PRODUCTION
        assert d["flags"].is_default and PF.current().is_default
        out, _, _ = _run(SR.rally(**SINGLES), _clip())
        assert "contact_flags" not in out, "the contacts came from the production court"


# ==================================================================== activation
def test_06_activation_is_in_memory_and_production_stays_off():
    before = {c: _bytes(c) for c in CONFIGS}
    listing = sorted(os.listdir(os.path.join(ROOT, "config")))
    with _scope(label="activation-test") as s:
        d = CAR.decide()
        assert d["route"] == CAR.FLAGGED and d["reason"] == "ROUTED_BY_EVALUATION_SCOPE"
        sw = TRL.current()
        assert sw.status == TRL.STATUS_SCOPED and sw.source == "evaluation_scope:activation-test"
        assert sw.values == {"side_first_attribution": True, "landing_estimate": True,
                             "hitter_stroke_rules": False}
        rec = sw.describe()["scope"]
        assert rec["label"] == "activation-test" and rec["rights_use"] == "evaluation"
        assert rec["production_enabled"] is False and rec["evaluated_on_real_footage"] is False
        assert rec["confidence_calibrated"] is False and rec["fingerprint"] == s.fingerprint
        assert rec["production_state"] == "LEGACY_ALL_OFF"
        assert TRL.cache_key_part()["scope"] == s.fingerprint
        assert VE.process_use() == "evaluation"
        # what production reads is unchanged
        assert CAR.load().route == CAR.LEGACY and not TRL.load().any_enabled
        assert RO.state()["state"] == "LEGACY_ALL_OFF" and not RO.state()["violations"]
        assert PF.current().is_default
        # one scope per process; the same one again is the same scope
        assert ESS.activate(ESS.build("activation-test", ALL)) is s
        try:
            ESS.activate(ESS.build("another-scope", ALL))
            raise AssertionError("a second scope replaced the first")
        except ESS.ScopeRefused as exc:
            assert exc.errors == [ESS.R_OTHER_SCOPE]
        assert ESS.current() is s
    _nothing_switched()
    assert {c: _bytes(c) for c in CONFIGS} == before
    assert sorted(os.listdir(os.path.join(ROOT, "config"))) == listing
    # an invalid scope switch installs every layer off, with its errors
    try:
        bad = TRL.install_scope({"side_first_attribution": "yes", "landing_estimate": True},
                                "evaluation_scope:bad", {"label": "bad"})
        assert bad.status == TRL.STATUS_FAIL_SAFE and not bad.any_enabled and bad.errors
    finally:
        TRL.reload()
    _nothing_switched()


def test_07_every_rights_question_in_the_scope_asks_about_evaluation():
    with _scope():
        a = VE.check({"video": NOT_CLEARED})
        assert a["use"] == "evaluation" and a["state"] == VE.REFUSED
        assert VE.check_path(NOT_CLEARED)["use"] == "evaluation"
        st = VE.processing_status()
        assert st["use"] == "evaluation" and st["state"] == VE.BLOCKED
        assert VE.check({"video": NOT_CLEARED}, use="product")["use"] == "product"
    for bad in ("product", "anything", ""):
        try:
            VE.set_process_use(bad)
            raise AssertionError("set %r as the process use" % bad)
        except ValueError:
            pass
        assert VE.process_use() is None
    # only the scope sets the process use or installs a scoped switch or route
    callers = {}
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "courtside_viz"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x not in ("__pycache__", "tests")]
            for f in fn:
                if f.endswith(".py"):
                    p = os.path.join(dp, f)
                    tree = ast.parse(open(p, encoding="utf-8").read())
                    for n in ast.walk(tree):
                        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and \
                                n.func.attr in ("set_process_use", "install_scope"):
                            callers.setdefault(n.func.attr, set()).add(
                                os.path.relpath(p, ROOT).replace("\\", "/"))
    only = {"streamlit_app/services/contact_evaluation_scope.py"}
    # the local analysis dashboard (owner decision, 2026-11-03) sets the `local` use and nothing
    # else: it installs no scope
    assert callers == {"set_process_use": only | {"streamlit_app/dashboard/local_app.py"},
                       "install_scope": only}, callers


# ==================================================================== the gate before the video
def test_08_a_video_the_records_do_not_clear_is_never_opened_in_the_scope():
    import cv2
    real = cv2.VideoCapture

    def refuse(*a, **k):
        raise AssertionError("a video was opened")
    with _scope():
        cv2.VideoCapture = refuse
        try:
            out, recs, an = _run(SR.rally(**SINGLES), NOT_CLEARED, generated=False)
            frame = COS.annotated_frame(an, recs, COS.view_for(out, recs, an), 36)
        finally:
            cv2.VideoCapture = real
    for k in ("side_first_attribution", "landing_estimate"):
        assert out[k]["state"] == TRL.STATE_REFUSED and VE.R_NO_RECORD in out[k]["reasons"], out[k]
    tl = out["trajectory_layers"]
    assert tl["rights"]["use"] == "evaluation" and tl["rights"]["state"] == VE.REFUSED
    assert tl["scope"]["label"] == "test-scope" and "court_plan" not in tl
    ev = TES.evidence(out)
    assert ev["present"] and ev["scope"]["label"] == "test-scope" and not ev["contacts"]
    assert frame["image"] is None and frame["reason"].startswith("VIDEO_NOT_ELIGIBLE")


def test_09_a_cleared_generated_clip_runs_attribution_and_landing_and_changes_nothing_else():
    w = SR.rally(**SINGLES)
    clip = _clip()
    legacy, _, _ = _run(w, clip, decision={"route": CAR.LEGACY})
    with _scope():
        out, _, _ = _run(w, clip)
    tl = out["trajectory_layers"]
    assert tl["status"] == TRL.STATUS_SCOPED and tl["scope"]["label"] == "test-scope"
    assert tl["rights"]["state"] == VE.CLEARED and tl["rights"]["use"] == "evaluation"
    assert tl["frame_geometry"]["status"] == "VALID"
    assert tl["frame_geometry"]["frame_wh"] == list(SR.FRAME_WH)
    assert out["side_first_attribution"]["state"] == "OK"
    assert out["landing_estimate"]["state"] == "OK"
    assert "hitter_stroke_rules" not in out and out["hitter_stroke"]["state"] == "OK"
    truth = {c["frame"]: c["track"] for c in w["contacts"]}
    for f, r in _by_frame(out["side_first_attribution"]).items():
        if r["attribution"] == HA.TRACK:
            assert r["track_id"] == truth[f], (f, r)
        else:
            assert r["track_id"] is None and r["reasons"], r
    # only the layers' own keys were added: the dashboard's other data is the legacy result's
    strip = lambda r: {k: v for k, v in r.items()                         # noqa: E731
                       if k not in LAYER_KEYS | {"generated_at"}}
    assert json.dumps(strip(out), sort_keys=True, default=str) == \
        json.dumps(strip(legacy), sort_keys=True, default=str)
    assert not LAYER_KEYS & set(legacy)


def test_10_an_unknown_or_ambiguous_hitter_stays_unknown_and_nobody_is_substituted():
    clip = _clip()
    with _scope():
        hidden, _, _ = _run(SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True,
                                     landing_m=(4.0, 2.5), hidden_wrist_tracks=(1,)), clip)
        gone, _, _ = _run(SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True,
                                   landing_m=(4.0, 2.5), absent={3: (34, 38)}), clip)
    r = _by_frame(hidden["side_first_attribution"])
    assert r[36]["attribution"] == HA.UNKNOWN and r[36]["track_id"] is None
    assert HA.U_PARTNER_WRIST in r[36]["reasons"] and r[36]["confidence"] is None
    assert r[60]["attribution"] == HA.TRACK and r[60]["track_id"] == 4
    r = _by_frame(gone["side_first_attribution"])
    assert r[36]["attribution"] == HA.UNKNOWN and r[36]["track_id"] is None, \
        "the partner on the same side is never named in the missing hitter's place"
    assert HA.U_MISSING in r[36]["reasons"]
    rows = {x["frame"]: x for x in TES.evidence(hidden)["contacts"]}
    assert rows[36]["hitter"] == TES.UNKNOWN and rows[36]["hitter_confidence"] is None
    assert rows[36]["hitter_reasons"] and rows[60]["hitter"] == "Track 4"
    # an attributed track with no identity resolution stays a track, never a guessed person
    assert all(x.get("persistent_player_id") is None
               for x in hidden["side_first_attribution"]["records"])


def test_11_landing_with_a_valid_an_invalid_and_an_uncertain_court():
    clip = _clip()
    with _scope():
        valid, _, _ = _run(SR.rally(**SINGLES), clip)
        flipped, _, _ = _run(SR.rally(**SINGLES, record_quad=SR.FLIPPED_QUAD), clip)
        unseen, _, _ = _run(SR.rally(contacts=SINGLES["contacts"], landing_m=None), clip)
        no_size, _, _ = _run(SR.rally(**SINGLES), os.path.join(tempfile.mkdtemp(), "none.mp4"))
    land = _by_frame(valid["landing_estimate"])[84]
    assert land["status"] == LE.ESTIMATED and land["court_xy_m"] and land["uncertainty_m"] > 0
    assert land["line_call"]["call"] == "IN" and land["evidence"]["basis"]
    row = TES.evidence(valid)["landings"][0]
    assert row["status"] == LE.ESTIMATED and row["frame"] == 84
    # an invalid court: no shot has one, nothing is estimated or attributed, and the plan says why
    for r in flipped["landing_estimate"]["records"]:
        assert r["status"] in (LE.ABSTAINED, LE.NOT_APPLICABLE) and r.get("court_xy_m") is None
    assert any(LE.A_COURT in r["reasons"] for r in flipped["landing_estimate"]["records"])
    assert all(r["attribution"] == HA.UNKNOWN and HA.U_COURT in r["reasons"]
               for r in flipped["side_first_attribution"]["records"])
    shot = flipped["trajectory_layers"]["court_plan"]["shots"][0]
    assert shot["status"] == "COURT_UNAVAILABLE" and shot["accepted"] == 0
    assert "ALL_CANDIDATES_REJECTED" in shot["reasons"] and shot["rejected"].get("FLIPPED")
    assert TES.evidence(flipped)["court_shots"][0]["status"] == "COURT_UNAVAILABLE"
    # an uncertain flight: never seen to land, so no point
    final = [r for r in unseen["landing_estimate"]["records"] if r["status"] != LE.NOT_APPLICABLE]
    assert final and all(r["status"] == LE.ABSTAINED and r["court_xy_m"] is None and r["reasons"]
                         for r in final)
    # no frame size (the file is not there): no court, so no confident estimate anywhere
    assert no_size["trajectory_layers"]["frame_geometry"]["status"] != "VALID"
    assert all(r.get("court_xy_m") is None for r in no_size["landing_estimate"]["records"])
    assert all(r["attribution"] == HA.UNKNOWN for r in no_size["side_first_attribution"]["records"])


def test_12_conflicting_court_candidates_are_rejected_reported_and_never_replace_production():
    w = SR.rally(**SINGLES, first_valid_frame=6, first_valid_quad=SR.FLIPPED_QUAD)
    clip = _clip()
    legacy, _, _ = _run(w, clip, decision={"route": CAR.LEGACY})
    with _scope():
        out, _, _ = _run(w, clip)
    shot = out["trajectory_layers"]["court_plan"]["shots"][0]
    assert shot["status"] == "COURT_AVAILABLE" and shot["rejected"].get("FLIPPED") == 1
    assert 0 < shot["accepted"] < shot["valid_flagged"] and shot["quad"]
    assert out["trajectory_layers"]["court_plan"]["policy"] == "shot_consensus"
    truth = {c["frame"]: c["track"] for c in w["contacts"]}
    r = _by_frame(out["side_first_attribution"])
    assert r[36]["attribution"] == HA.TRACK and r[36]["track_id"] == truth[36]
    # the contacts and everything else came from production's own court, unchanged
    assert out["contact"] == legacy["contact"] and out["events"] == legacy["events"]
    rows = TES.evidence(out)["court_shots"]
    assert rows[0]["rejected"] == shot["rejected"] and rows[0]["status"] == "COURT_AVAILABLE"
    assert TES.evidence(out)["contact_court_policy"] is None


# ==================================================================== the dashboard
def _at(result, features=None):
    """The panel in Streamlit's test runner, in a scope, its result and route stood in for."""
    from streamlit.testing.v1 import AppTest
    from streamlit_app.dashboard.views import contact_stroke as CS

    def script():
        from streamlit_app.dashboard.views import trajectory_evidence as V
        V.render({"analysis": {"session_id": "s"}})
    orig = (CS.result_for, CAR.decide)
    CS.result_for, CAR.decide = (lambda ctx: result), (lambda: {"route": CAR.FLAGGED})
    try:
        return AppTest.from_function(script, default_timeout=300).run()
    finally:
        CS.result_for, CAR.decide = orig


def _text(at):
    return " ".join(e.value for kind in ("markdown", "caption", "warning", "error", "info")
                    for e in getattr(at, kind))


def test_13_the_dashboard_outputs_in_the_scope():
    clip = _clip()
    with _scope():
        out, _, _ = _run(SR.rally(**SINGLES), clip)
        at = _at(out)
    ev = TES.evidence(out)
    assert ev["scope"]["label"] == "test-scope" and ev["court_plan_version"]
    assert ev["court_shots"][0]["status"] == "COURT_AVAILABLE"
    assert ev["court"] == {"shots_with_court": 1, "shots_without_court": 0}
    assert not at.exception, at.exception
    text = _text(at)
    assert "Evaluation scope 'test-scope'" in text and "evaluation use" in text
    assert "Court consensus for contact detection is BLOCKED" in text
    assert "NO_OWNER_AUTHORISATION" in text and "first-valid court" in text
    assert "Unverified estimates" in text and "uncalibrated" in text
    assert len(at.dataframe) == 3, "court, hitters, landings"
    assert list(at.dataframe[0].value["Court"]) == ["validated consensus"]
    hitters = at.dataframe[1].value
    assert "Unknown" in list(hitters["Hitter"]) and "Track 1" in list(hitters["Hitter"])
    assert "Trajectory and stroke overlay" in text
    # the same result outside a scope: the production panel exactly as before
    prod = dict(out)
    prod["trajectory_layers"] = {k: v for k, v in out["trajectory_layers"].items() if k != "scope"}
    at = _at(prod)
    assert not at.exception and len(at.dataframe) == 2 and "Evaluation scope" not in _text(at)


def test_14_outputs_or_overlay_not_enabled_are_said_and_not_shown():
    clip = _clip()
    with _scope({ESS.HITTER: True, ESS.LANDING: True, ESS.OUTPUTS: True}):
        out, _, _ = _run(SR.rally(**SINGLES), clip)
        at = _at(out)
    assert not at.exception and "The overlay is not enabled in this evaluation scope" in _text(at)
    assert "Trajectory and stroke overlay" not in _text(at)
    with _scope(LAYERS_ONLY):
        out, _, _ = _run(SR.rally(**SINGLES), clip)
        at = _at(out)
    assert not at.exception and not at.dataframe
    assert "Dashboard outputs are not enabled in this evaluation scope" in _text(at)


def test_15_the_overlay_draws_only_the_frame_asked_for_on_a_court_checked_with_its_size():
    import cv2
    w = SR.rally(**SINGLES)
    clip = _clip(n=20)
    with _scope():
        out, recs, an = _run(w, clip)
        view = COS.view_for(out, recs, an)
        assert view["frame_wh"] == list(SR.FRAME_WH)
        assert COS.consistency(TES.evidence(out), view) == []
        with VE.register_synthetic_scoped(clip):
            good = COS.annotated_frame(an, recs, view, 12)
            no_record = COS.annotated_frame(an, recs, view, 10 ** 6)
            past_end = COS.annotated_frame(an, recs, view, 30)
            small = _clip(wh=(640, 360), n=20)
            with VE.register_synthetic_scoped(small):
                wrong_size = COS.annotated_frame({**an, "video": small}, recs, view, 12)
            real = cv2.VideoCapture

            class Lagging:
                """A decoder that stays one frame behind the frame asked for."""

                def __init__(self, *a):
                    self.cap = real(*a)

                def set(self, *a):
                    return self.cap.set(*a)

                def read(self):
                    return self.cap.read()

                def get(self, prop):
                    return self.cap.get(prop) - (1 if prop == cv2.CAP_PROP_POS_FRAMES else 0)

                def release(self):
                    self.cap.release()
            cv2.VideoCapture = Lagging
            try:
                lagging = COS.annotated_frame(an, recs, view, 12)
            finally:
                cv2.VideoCapture = real
    assert good["image"] is not None and good["image"].shape[:2] == (720, 1280)
    assert no_record == {"image": None, "reason": COS.R_NO_RECORD}
    assert past_end["image"] is None and past_end["reason"] == "FRAME_NOT_DECODABLE"
    assert wrong_size == {"image": None, "reason": COS.R_SIZE}
    assert lagging == {"image": None, "reason": COS.R_POSITION}
    # no recorded frame size: the overlay is not drawn
    bare = {k: v for k, v in out.items()}
    bare["trajectory_layers"] = {k: v for k, v in out["trajectory_layers"].items()
                                 if k != "frame_geometry"}
    v2 = COS.view_for(bare, recs, an)
    assert v2["frame_wh"] is None and COS.R_NO_SIZE in COS.consistency(TES.evidence(bare), v2)
    with VE.register_synthetic_scoped(clip):
        assert COS.annotated_frame(an, recs, v2, 12) == {"image": None, "reason": COS.R_NO_SIZE}
    # only a VALID decoded size of two positive numbers is used
    geo = lambda g: {"trajectory_layers": {"frame_geometry": g}}              # noqa: E731
    assert COS.frame_wh(geo({"status": "VALID", "frame_wh": [1280, 720]})) == [1280, 720]
    for g in ({"status": "INCONSISTENT_WITH_RECORDS", "frame_wh": [1280, 720]},
              {"status": "UNAVAILABLE", "frame_wh": None}, {"status": "VALID", "frame_wh": [1280]},
              {"status": "VALID", "frame_wh": [0, 720]}, {"status": "VALID", "frame_wh": [-1, 720]},
              {"status": "VALID", "frame_wh": [True, 720]},
              {"status": "VALID", "frame_wh": ["1280", "720"]}, {}):
        assert COS.frame_wh(geo(g)) is None, g
    assert COS.frame_wh(None) is None and COS.frame_wh({}) is None
    # a court too small for the frame is not a sound court on the overlay
    tiny = [[600.0, 300.0], [680.0, 300.0], [700.0, 340.0], [580.0, 340.0]]
    tw = SR.rally(**SINGLES, record_quad=tiny)
    tv = COS.view_for(out, tw["records"], an)
    states = {f["court"]["state"] for f in tv["frames"].values()}
    assert states == {"COURT_FAILED_CHECK"}, states
    assert all("TOO_SMALL" in f["court"]["reasons"] for f in tv["frames"].values())


def test_16_the_tcn_and_the_rules_stay_separate_and_the_rules_stay_off():
    clip = _clip()
    with _scope() as s:
        assert s.layer_values()["hitter_stroke_rules"] is False
        out, _, _ = _run(SR.rally(contacts=((12, 2), (36, 3), (60, 4)), doubles=True,
                                  landing_m=(4.0, 2.5)), clip)
    assert "hitter_stroke_rules" not in out and out["hitter_stroke"]["state"] == "OK"
    ev = TES.evidence(out)
    assert ev["rule_strokes"] == [] and ev["rule_layer"] is None
    assert all(r["stroke"] == TES.UNKNOWN for r in ev["contacts"]), \
        "no model is approved, so no doubles stroke is named"
    assert "hitter_stroke_rules" in ESS.build("rules", {"hitter_stroke_rules": True}).errors[0]


# ==================================================================== the entry point and command
def test_17_the_evaluation_dashboard_refuses_without_a_scope_and_says_so_with_one():
    from streamlit.testing.v1 import AppTest
    app = os.path.join(ROOT, "streamlit_app", "dashboard", "evaluation_app.py")
    old = os.environ.pop(ESS.ENV, None)
    try:
        at = AppTest.from_file(app, default_timeout=600).run()
        assert not at.exception and len(at.error) == 1
        assert ESS.R_NO_RECORD in at.error[0].value and not at.warning
        _nothing_switched()
        d = tempfile.mkdtemp()
        path = ESS.write_record(ESS.build("entry-test", ALL), d)
        orig = ESS.RECORDS_DIR
        ESS.RECORDS_DIR = d
        os.environ[ESS.ENV] = path
        try:
            at = AppTest.from_file(app, default_timeout=600).run()
            assert not at.exception, at.exception
            assert at.warning and "EVALUATION SCOPE 'entry-test'" in at.warning[0].value
            assert "Court consensus for contact detection: BLOCKED" in at.warning[0].value
            assert ESS.current() is not None and CAR.decide()["route"] == CAR.FLAGGED
            assert len(at.markdown) > 3, "the coach dashboard ran under the banner"
        finally:
            ESS.RECORDS_DIR = orig
            ESS.deactivate()
    finally:
        os.environ.pop(ESS.ENV, None)
        if old is not None:
            os.environ[ESS.ENV] = old
    _nothing_switched()
    src = open(app, encoding="utf-8").read()
    assert src.index("activate_from_env(") < src.index("runpy.run_path(")
    assert "require=(ESS.OUTPUTS,)" in src and "st.stop()" in src


def test_18_the_command_line():
    from scripts import evaluation_scope as CLI
    d = tempfile.mkdtemp()

    def never(cmd, cwd, env):
        # A dry run or a refused scope must never start a process. Without this stub a mutant
        # that drops a refusal would start a real dashboard and hold the test's output open.
        raise AssertionError("the dashboard was started: %s" % cmd)
    out = CLI.dashboard("cli-test", CLI.features_from(None), dry_run=True, records_dir=d,
                        launcher=never)
    assert out["exit"] == 0 and out["dry_run"] and not os.listdir(d)
    assert out["command"][out["command"].index("--server.address") + 1] == "127.0.0.1"
    assert CLI.dashboard("cli-test", CLI.features_from("hitter_attribution"), records_dir=d,
                         launcher=never)["errors"] == [ESS.R_REQUIRED + ESS.OUTPUTS]
    assert CLI.dashboard("X", CLI.features_from(None), records_dir=d,
                         launcher=never)["exit"] == 2
    seen = {}

    def launcher(cmd, cwd, env):
        seen.update(cmd=cmd, cwd=cwd, env=env)
        return 0
    out = CLI.dashboard("cli-test", CLI.features_from(None), port=8599, records_dir=d,
                        launcher=launcher)
    assert out["exit"] == 0 and os.path.isfile(out["scope_record"])
    assert seen["env"][ESS.ENV] == out["scope_record"] and seen["cwd"] == ROOT
    assert seen["cmd"][seen["cmd"].index("run") + 1].endswith("evaluation_app.py")
    assert "8599" in seen["cmd"] and seen["env"]["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] == "1"
    _nothing_switched()
    # run: a refused analysis is recorded with its reasons, and nothing else of it is read
    w = SR.rally(**SINGLES)
    touched = []

    def frames_of(session):
        touched.append(session)
        return copy.deepcopy(w["records"])
    analyses = {"refused-one": {**SR.analysis(w), "video": NOT_CLEARED}}
    try:
        out = CLI.run("run-test", ["refused-one", "missing-one", "../escape"],
                      CLI.features_from(None), d, analyses.get, frames_of, bundle=_bundle(w))
        assert out["exit"] == 3 and not touched, out
        states = {r["session_id"]: r["state"] for r in out["sessions"]}
        assert states == {"refused-one": CLI.REFUSED, "missing-one": CLI.NOT_FOUND,
                          "../escape": CLI.BAD_SESSION}
        saved = json.load(open(os.path.join(d, "run-test", "results", "refused-one.json"),
                               encoding="utf-8"))
        assert saved["rights"]["use"] == "evaluation" and saved["rights"]["state"] == VE.REFUSED
        assert saved["scope"]["label"] == "run-test" and "layers" not in saved
        assert not os.path.exists(os.path.join(d, "run-test", "escape.json"))
        # a cleared, generated clip is processed: layers, panel content and the overlay check
        clip = _clip()
        analyses["cleared-one"] = {**SR.analysis(w), "video": clip}
        with VE.register_synthetic_scoped(clip):
            out = CLI.run("run-test", ["cleared-one", "refused-one"], CLI.features_from(None), d,
                          analyses.get, frames_of, bundle=_bundle(w))
        states = {r["session_id"]: r["state"] for r in out["sessions"]}
        assert states == {"cleared-one": CLI.PROCESSED, "refused-one": CLI.ALREADY_RECORDED}
        assert touched == ["cleared-one"] and out["exit"] == 3
        saved = json.load(open(os.path.join(d, "run-test", "results", "cleared-one.json"),
                               encoding="utf-8"))
        assert saved["layers"]["side_first_attribution"]["state"] == "OK"
        assert saved["dashboard_outputs"]["scope"]["label"] == "run-test"
        assert saved["overlay"] == {"consistency": [], "frame_wh": list(SR.FRAME_WH)}
        # off the flagged route (a broken flags file routes to legacy) nothing is analysed
        analyses["legacy-one"] = {**SR.analysis(w), "video": clip}
        orig = CAR.decide
        CAR.decide = lambda: {"route": CAR.LEGACY, "reason": "EXPERIMENTAL_CONFIG_INVALID"}
        try:
            with VE.register_synthetic_scoped(clip):
                out = CLI.run("run-test", ["legacy-one"], CLI.features_from(None), d,
                              analyses.get, frames_of, bundle=_bundle(w))
        finally:
            CAR.decide = orig
        assert out["sessions"][0]["state"] == CLI.ROUTE_NOT_FLAGGED and out["exit"] == 3
        assert touched == ["cleared-one"]
    finally:
        ESS.deactivate()
    _nothing_switched()
    assert CLI.main(["status"]) == 0
    assert CLI.main(["run", "--label", "no-session"]) == 2


# ==================================================================== isolation
def _imports(path):
    out = set()
    for n in ast.walk(ast.parse(open(path, encoding="utf-8").read())):
        if isinstance(n, ast.Import):
            out |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
            out |= {n.module} | {"%s.%s" % (n.module, a.name) for a in n.names}
    return out


def test_19_the_production_entry_points_never_reach_the_scope():
    roots = ["streamlit_app/dashboard/app.py", "scripts/analyse_video.py", "run_coach_dashboard.py",
             "scripts/run_unified_pipeline.py", "run_dashboard.py"]
    seen, todo, reached = set(), [os.path.join(ROOT, r) for r in roots
                                  if os.path.exists(os.path.join(ROOT, r))], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        for m in _imports(p):
            reached.add(m)
            base = os.path.join(ROOT, *m.split("."))
            for f in (base + ".py", os.path.join(base, "__init__.py")):
                if os.path.exists(f) and f not in seen:
                    todo.append(f)
    assert len(seen) > 50
    assert "streamlit_app.services.contact_evaluation_scope" not in reached
    # only its entry point, its command and the service itself name it, outside tests
    named = set()
    for top in ("src", "streamlit_app", "scripts", "player_tracking", "courtside_viz", "config"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x not in ("__pycache__", "tests")]
            for f in fn:
                if f.endswith((".py", ".json", ".yaml", ".yml")):
                    p = os.path.join(dp, f)
                    if "contact_evaluation_scope" in open(p, encoding="utf-8",
                                                          errors="ignore").read():
                        named.add(os.path.relpath(p, ROOT).replace("\\", "/"))
    assert named <= {"streamlit_app/services/contact_evaluation_scope.py",
                     "streamlit_app/dashboard/evaluation_app.py", "scripts/evaluation_scope.py",
                     "scripts/contact_stroke_tests.py",                  # lists this test module

                     "streamlit_app/services/video_eligibility_service.py",
                     "streamlit_app/services/contact_analysis_router.py",
                     "src/contact_events/trajectory_layers.py",
                     "streamlit_app/services/trajectory_evidence_service.py"}, named
    for p in ("streamlit_app/services/video_eligibility_service.py",
              "streamlit_app/services/contact_analysis_router.py",
              "src/contact_events/trajectory_layers.py",
              "streamlit_app/services/trajectory_evidence_service.py"):
        assert "contact_evaluation_scope" not in _imports(os.path.join(ROOT, p)) and not [
            m for m in _imports(os.path.join(ROOT, p)) if "contact_evaluation_scope" in m], p


def test_20_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"), encoding="utf-8").read()
    assert '"tests/test_contact_evaluation_scope.py"' in runner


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
        finally:
            ESS.deactivate()
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    raise SystemExit(1 if _FAILED else 0)
