"""
The side-first attribution and landing layers as INTEGRATED: their switch, the integration point
(`trajectory_layers.attach` on the project's own analysis result), the rollout gate, and the
guarantee that with the switch off nothing changes.

    python tests/test_trajectory_layers.py      (or pytest)

Covers src/contact_events/trajectory_layers.py, the two features in src/contact_events/rollout.py,
and the coach dashboard's wiring in streamlit_app/services/contact_analysis_router.py (flagged
route only; tests 11-16). The result the layers attach to is made by the project's own chain
(contact_stroke_service.analyse, then contact_identity_service.apply) - the chain the gated viewer
path runs. SYNTHETIC ONLY: the rally is generated (src/contact_events/synthetic_rally.py), the
contact detector is a labelled stub that returns the known contacts, no stroke model is loaded,
and no video, stored analysis or dataset is read.
"""
from __future__ import annotations

import ast
import copy
import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact_events import court_policy as CP                          # noqa: E402
from src.contact_events import hitter_attribution as HA                    # noqa: E402
from src.contact_events import landing_estimate as LE                      # noqa: E402
from src.contact_events import production_flags as PF                      # noqa: E402
from src.contact_events import production_layers as PL                     # noqa: E402
from src.contact_events import rollout as RO                               # noqa: E402
from src.contact_events import synthetic_rally as SR                       # noqa: E402
from src.contact_events import trajectory_layers as TRL                    # noqa: E402
from src.schemas import perception_schema as S                             # noqa: E402
from streamlit_app.services import contact_analysis_router as CAR          # noqa: E402
from streamlit_app.services import contact_identity_service as CID         # noqa: E402
from streamlit_app.services import contact_stroke_service as CSS           # noqa: E402
from streamlit_app.services import video_eligibility_service as VE         # noqa: E402

# These tests exercise the rights-records gate on the live records; the owner's video analysis
# policy (config/video_analysis_policy.json, UNRESTRICTED since 2026-11-03) is pinned to RECORDS
# here and tested on its own in tests/test_video_eligibility.py.
VE.override_policy_for_tests(VE.POLICY_RECORDS)

_PASSED, _FAILED = [], []
NEW_KEYS = {"side_first_attribution", "landing_estimate", "trajectory_layers", "hitter_stroke"}
BOTH = {"side_first_attribution": True, "landing_estimate": True}
WORLD = SR.rally(contacts=((12, 2), (36, 1), (60, 2), (84, 1)), landing_m=(4.6, 11.6))
NEW_MODULES = ("src/contact_events/hitter_attribution.py", "src/contact_events/landing_estimate.py",
               "src/contact_events/trajectory_layers.py", "src/contact_events/synthetic_rally.py")


def _switch(values=None):
    return TRL.Switch({**TRL.DEFAULTS, **(values or {})}, "<test>", TRL.STATUS_LOADED)


def _chain(analysis=None):
    """The project's own analysis chain on the world, with a stub detector (counted)."""
    b = CSS.ModelBundle()
    b.contact = SR.StubContactDetector(WORLD["contacts"])
    b.contact_describe = b.contact.describe()
    recs = copy.deepcopy(WORLD["records"])
    an = analysis if analysis is not None else SR.analysis(WORLD)
    return CID.apply(CSS.analyse(b, recs, an, {}), recs, an), recs, an, b


def _without(result, keys):
    return {k: v for k, v in result.items() if k not in keys}


def _same(a, b):
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


# ============================================================== the switch
def test_01_the_switch_is_off_unless_a_valid_file_says_a_literal_true():
    with tempfile.TemporaryDirectory() as d:
        missing = TRL.load(os.path.join(d, "absent.json"))
        assert missing.status == TRL.STATUS_FAIL_SAFE and not missing.any_enabled
        p = os.path.join(d, "layers.json")

        def put(doc):
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(doc, fh)
            return TRL.load(p)
        ok = put({"schema": TRL.CONFIG_VERSION, "layers": {"landing_estimate": True}})
        assert ok.status == TRL.STATUS_LOADED and ok.landing_estimate is True
        assert ok.side_first_attribution is False and ok.any_enabled
        for bad in ({"schema": TRL.CONFIG_VERSION, "layers": {"landing_estimate": "true"}},
                    {"schema": TRL.CONFIG_VERSION, "layers": {"landing_estimate": 1}},
                    {"schema": TRL.CONFIG_VERSION, "layers": {"everything": True}},
                    {"schema": "contact_trajectory_layers/2", "layers": {}},
                    {"schema": TRL.CONFIG_VERSION, "layers": {}, "extra": 1}, ["not", "a", "dict"]):
            s = put(bad)
            assert s.status == TRL.STATUS_FAIL_SAFE and not s.any_enabled and s.errors, bad
        with open(p, "w", encoding="utf-8") as fh:
            fh.write("{not json")
        assert TRL.load(p).status == TRL.STATUS_FAIL_SAFE
        assert os.path.sep not in json.dumps(ok.describe())          # no path, a file name
    assert TRL.load().is_default, "the shipped configuration must leave every layer off"
    s = TRL.override_for_tests({"side_first_attribution": True})
    try:
        assert TRL.current() is s and s.side_first_attribution
    finally:
        TRL.override_for_tests(None)
    assert TRL.current().is_default
    try:
        TRL.current().values = {}
        raise AssertionError("the switch must be immutable")
    except AttributeError:
        pass


# ============================================================== disabled = unchanged
def test_02_with_the_switch_off_nothing_changes():
    result, recs, an, _ = _chain()
    snap = json.dumps(result, sort_keys=True, default=str)
    out = TRL.attach(result, recs, an, _switch())
    assert out is result and json.dumps(result, sort_keys=True, default=str) == snap
    assert not NEW_KEYS & set(result)
    # with a configuration error the switch is off too, and so is attach
    bad = TRL.Switch(TRL.DEFAULTS, "<test>", TRL.STATUS_FAIL_SAFE, ["x"])
    assert TRL.attach(result, recs, an, bad) is result and not NEW_KEYS & set(result)


# ============================================================== enabled = additive
def test_03_with_the_switch_on_only_the_new_keys_are_added():
    result, recs, an, _ = _chain()
    before = copy.deepcopy(result)
    recs_before = json.dumps(recs, sort_keys=True)
    out = TRL.attach(result, recs, an, _switch(BOTH))
    assert set(out) - set(before) == NEW_KEYS, set(out) - set(before)
    assert _same(_without(out, NEW_KEYS), before), "an existing key changed"
    for k in ("contact", "stroke", "rally", "events", "discipline", "models"):
        assert _same(out[k], before[k]), k
    assert json.dumps(recs, sort_keys=True) == recs_before, "the records were mutated"
    att = {r["frame"]: r for r in out["side_first_attribution"]["records"]}
    # the serve has no shuttle before it, so its side is not decided: UNKNOWN, never a guess
    assert [att[f]["track_id"] for f in (12, 36, 60, 84)] == [None, 1, 2, 1]
    assert att[12]["reasons"] == [HA.U_SIDE_UNRESOLVED]
    land = {r["contact_frame"]: r for r in out["landing_estimate"]["records"]}
    assert land[84]["status"] == LE.ESTIMATED and land[84]["line_call"]["call"] == "IN"
    assert out["trajectory_layers"]["values"] == {**TRL.DEFAULTS, **BOTH}
    assert out["trajectory_layers"]["frame_geometry"]["source"] == "DECLARED_BY_ANALYSIS"
    one, recs, an, _ = _chain()
    TRL.attach(one, recs, an, _switch({"landing_estimate": True}))
    assert "landing_estimate" in one and "side_first_attribution" not in one


def test_04_each_stage_runs_once():
    counts = {"context": 0, "attribution": 0, "landing": 0}
    orig = (PL.Context.__init__, HA.layer, LE.layer)

    def ctx_init(self, *a, **k):
        counts["context"] += 1
        return orig[0](self, *a, **k)

    def ha(*a, **k):
        counts["attribution"] += 1
        return orig[1](*a, **k)

    def le(*a, **k):
        counts["landing"] += 1
        return orig[2](*a, **k)
    result, recs, an, bundle = _chain()
    PL.Context.__init__, HA.layer, LE.layer = ctx_init, ha, le
    try:
        TRL.attach(result, recs, an, _switch(BOTH))
    finally:
        PL.Context.__init__, HA.layer, LE.layer = orig
    assert bundle.contact.calls == 1, "the contact detector ran more than once"
    assert counts == {"context": 1, "attribution": 1, "landing": 1}, counts


# ============================================================== rollout and governance
def test_05_the_rollout_gate_sees_both_layers_and_blocks_them():
    cfg = RO.current_config()
    assert cfg["side_first_attribution"] is False and cfg["landing_estimate"] is False
    assert RO.state()["state"] == "LEGACY_ALL_OFF"
    g = RO.gate()
    for k in ("side_first_attribution", "landing_estimate"):
        assert g["features"][k]["decision"] == RO.BLOCK
        assert "NO_OWNER_AUTHORISATION" in g["features"][k]["reasons"]
        assert "NO_PASSING_INDEPENDENT_EVALUATION:%s" % k in g["features"][k]["reasons"]
    assert "NO_HUMAN_REVIEW_WORKFLOW_FOR_UNKNOWN_HITTERS" in \
        g["features"]["side_first_attribution"]["reasons"]
    with tempfile.TemporaryDirectory() as d:
        p = os.path.join(d, "layers.json")
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"schema": TRL.CONFIG_VERSION, "layers": BOTH}, fh)
        old = os.environ.get(TRL.ENV)
        os.environ[TRL.ENV] = p
        try:
            st = RO.state()
            assert st["state"] == "EXPERIMENTAL_ON"
            assert {"side_first_attribution", "landing_estimate"} <= set(st["violations"])
        finally:
            if old is None:
                os.environ.pop(TRL.ENV, None)
            else:
                os.environ[TRL.ENV] = old
    assert RO.state()["state"] == "LEGACY_ALL_OFF"


def test_06_the_cache_key_part_changes_with_the_switch():
    off = TRL.cache_key_part(_switch())
    on = TRL.cache_key_part(_switch({"side_first_attribution": True}))
    assert off["fingerprint"] != on["fingerprint"] and off != on
    assert on["attribution"] == HA.SCHEMA and on["landing"] == LE.SCHEMA


# ============================================================== failure and geometry
def test_07_a_failing_layer_is_contained():
    orig = HA.layer

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    result, recs, an, _ = _chain()
    before = copy.deepcopy(result)
    HA.layer = boom
    try:
        TRL.attach(result, recs, an, _switch(BOTH))
    finally:
        HA.layer = orig
    assert result["side_first_attribution"]["state"] == "LAYER_FAILED"
    assert result["landing_estimate"]["state"] == "OK"
    assert _same(_without(result, NEW_KEYS), before)
    orig_ctx = PL.Context.__init__

    def bad_ctx(self, *a, **k):
        raise ValueError("no context")
    result, recs, an, _ = _chain()
    PL.Context.__init__ = bad_ctx
    try:
        TRL.attach(result, recs, an, _switch(BOTH))
    finally:
        PL.Context.__init__ = orig_ctx
    assert result["side_first_attribution"]["state"] == result["landing_estimate"]["state"] == \
        "LAYER_FAILED"


def test_08_without_a_frame_size_no_court_is_assumed():
    an = {"video_id": WORLD["video_id"], "fps": WORLD["fps"]}           # no width / height
    result, recs, an, _ = _chain(an)
    TRL.attach(result, recs, an, _switch(BOTH))
    assert result["trajectory_layers"]["frame_geometry"]["status"] == "UNAVAILABLE"
    assert all(HA.U_COURT in r["reasons"] for r in result["side_first_attribution"]["records"])
    finals = [r for r in result["landing_estimate"]["records"] if r["status"] != LE.NOT_APPLICABLE]
    assert finals and all(r["status"] == LE.ABSTAINED and LE.A_COURT in r["reasons"]
                          for r in finals)
    # a declared size that the detections exceed is not trusted either
    an = {**SR.analysis(WORLD), "width": 640, "height": 360}
    result, recs, an, _ = _chain(an)
    TRL.attach(result, recs, an, _switch(BOTH))
    assert result["trajectory_layers"]["frame_geometry"]["status"] == "INCONSISTENT_WITH_RECORDS"
    assert all(HA.U_COURT in r["reasons"] for r in result["side_first_attribution"]["records"])


# ============================================================== isolation
def test_09_the_new_code_is_isolated():
    for rel in NEW_MODULES:
        src = open(os.path.join(ROOT, rel), encoding="utf-8").read()
        tree = ast.parse(src)
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
            if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "open":
                modes = [a.value for a in node.args[1:2] if isinstance(a, ast.Constant)]
                assert not any("w" in m or "a" in m for m in modes), (rel, "writes a file")
        assert not names & {"ultralytics", "torch", "cv2", "subprocess", "requests"}, (rel, names)
    for rec in WORLD["records"]:
        S.validate(copy.deepcopy(rec))
    assert ".mp4" not in json.dumps(WORLD, default=str)
    for rel in NEW_MODULES:
        for manifest in ("outputs/court_side_attribution/validation/freeze_manifest.json",
                         "models/frozen_external_validation/model_manifest.json"):
            p = os.path.join(ROOT, manifest)
            if os.path.exists(p):
                assert rel not in open(p, encoding="utf-8").read(), (rel, manifest)
    assert RO.state()["state"] == "LEGACY_ALL_OFF" and PF.current().is_default


def test_11_the_layers_run_only_on_the_gated_viewer_path_and_the_dashboards_flagged_route():
    """Production modules may run the layers in exactly TWO places.
    1. The viewer's orchestrator, after the rights gate and the byte check, before the diagnostics.
    2. The coach dashboard's FLAGGED route (owner-approved wiring, 2026-11-01): after the legacy
       route has returned, after identity, only when the layer switch enables one AND the rights
       records clear the video. The rights check comes before the frame decode.
    On top of that the route is legacy and the switch is absent, and the rollout gate blocks both
    features (test 05). This test pins that the live configuration is still off."""
    callers = {}
    # every top-level Python package of the repository (discovered, so a new one is covered and
    # an isolated package is scanned without being named here), plus scripts/
    tops = sorted(d for d in os.listdir(ROOT) if os.path.isfile(os.path.join(ROOT, d,
                                                                             "__init__.py")))
    assert {"src", "streamlit_app", "courtside_viz"} <= set(tops), tops
    for top in tops + ["scripts"]:
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [x for x in dn if x not in ("__pycache__", "tests")]
            for f in fn:
                if not f.endswith(".py"):
                    continue
                p = os.path.join(dp, f)
                tree = ast.parse(open(p, encoding="utf-8").read())
                aliases = set()
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom) and node.module == "src.contact_events":
                        aliases |= {a.asname or a.name for a in node.names
                                    if a.name == "trajectory_layers"}
                    if isinstance(node, ast.Import):
                        aliases |= {a.asname or a.name for a in node.names
                                    if a.name == "src.contact_events.trajectory_layers"}
                for node in ast.walk(tree):
                    if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and \
                            node.func.attr == "attach" and \
                            isinstance(node.func.value, ast.Name) and node.func.value.id in aliases:
                        callers.setdefault(os.path.relpath(p, ROOT).replace("\\", "/"),
                                           []).append(node.lineno)
    router_rel = "streamlit_app/services/contact_analysis_router.py"
    assert {k: len(v) for k, v in callers.items()} == {"courtside_viz/orchestrator.py": 1,
                                                       router_rel: 1}, callers
    src = open(os.path.join(ROOT, "courtside_viz", "orchestrator.py"), encoding="utf-8").read()
    body = src[src.index("def run("):]
    order = [body.index(s) for s in ("gate.check(", "R.fingerprint(", "perceive(video_path",
                                     "analyse(records, analysis)", "TRL.attach(",
                                     "SRD.diagnose(", "AD.build(", "RN.render_video(")]
    assert order == sorted(order), order
    # the router: the call sits in run(), directly under `if cleared:`, after the legacy route's
    # return and after both identity branches; the rights check comes before the frame decode
    tree = ast.parse(open(os.path.join(ROOT, router_rel), encoding="utf-8").read())
    run = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "run")
    guards = [n for n in ast.walk(run) if isinstance(n, ast.If) and any(
        isinstance(c, ast.Call) and getattr(c.func, "attr", None) == "attach"
        for s in n.body for c in ast.walk(s))]
    assert len(guards) == 1 and ast.unparse(guards[0].test) == "cleared", \
        [ast.unparse(g.test) for g in guards]
    rsrc = ast.get_source_segment(open(os.path.join(ROOT, router_rel), encoding="utf-8").read(),
                                  run)
    order = [rsrc.index(s) for s in ('if decision["route"] != FLAGGED:',
                                     "return CID.apply(CSS.analyse(", "layers = TRL.current()",
                                     "rights = VE.check(analysis)", "decoded_frame_geometry(analysis)",
                                     "out = IAL.apply(", "out = CID.apply(result",
                                     "if cleared:", "out = TRL.attach(")]
    assert order == sorted(order), order
    # and the live configuration keeps the dashboard path off
    assert CAR.load().route == CAR.LEGACY and not TRL.load().any_enabled


# ============================================================== the coach dashboard's route
def _answer(state=VE.CLEARED, reasons=()):
    return {"version": VE.VERSION, "use": VE.USE, "state": state, "reasons": list(reasons),
            "sha256_prefix": "0" * 12, "gate_verdict": "PASS" if state == VE.CLEARED else "BLOCKED"}


def _route(route, layers=None, decoded=None, analysis=None, rights=_answer()):
    """CAR.run on the synthetic world: `layers` installs the switch in memory, `decoded` replaces
    the frame decoder (counted), `rights` is the eligibility answer (None = the real check).
    Returns the result and the counts. Nothing is read from disk."""
    calls = {"decoded": 0, "attach": 0, "rights": 0}
    b = CSS.ModelBundle()
    b.contact = SR.StubContactDetector(WORLD["contacts"])
    b.contact_describe = b.contact.describe()
    recs = copy.deepcopy(WORLD["records"])
    an = analysis if analysis is not None else SR.analysis(WORLD)
    orig = (CAR.decoded_frame_geometry, TRL.attach, VE.check)

    def dec(a):
        calls["decoded"] += 1
        return (decoded or orig[0])(a)

    def att(*a, **k):
        calls["attach"] += 1
        return orig[1](*a, **k)

    def chk(a, *rest, **k):
        calls["rights"] += 1
        return rights if rights is not None else orig[2](a, *rest, **k)
    decision = {"route": route, "reason": "TEST",
                "flags": PF.Flags(PF.DEFAULTS, "<test>", PF.STATUS_LOADED)}
    CAR.decoded_frame_geometry, TRL.attach, VE.check = dec, att, chk
    TRL.override_for_tests(layers or {})
    try:
        out = CAR.run(b, recs, an, {}, decision)
    finally:
        CAR.decoded_frame_geometry, TRL.attach, VE.check = orig
        TRL.override_for_tests(None)
    return out, calls


def _decoded_size(_analysis):
    w, h = WORLD["frame_wh"]
    return {"geometry_version": CP.GEOMETRY_VERSION, "source": "DECODED_FIRST_FRAME",
            "status": CP.GEOM_VALID, "width": w, "height": h}


def test_12_the_dashboard_attaches_the_layers_on_the_flagged_route_only_when_switched_on():
    stamp = {"generated_at"}                                   # the one volatile key of a result
    legacy, _, _, _ = _chain()
    # the legacy route never runs them, even with the switch on
    out, calls = _route(CAR.LEGACY, BOTH, _decoded_size)
    assert not NEW_KEYS & set(out) and calls == {"decoded": 0, "attach": 0, "rights": 0}, calls
    assert _same(_without(out, stamp), _without(legacy, stamp))
    # the flagged route with the switch off: no key, no decode, no call, the same result
    off, calls = _route(CAR.FLAGGED, None, _decoded_size)
    assert not NEW_KEYS & set(off) and calls == {"decoded": 0, "attach": 0, "rights": 0}, calls
    assert _same(_without(off, stamp), _without(legacy, stamp))
    # switched on, video cleared: checked once, decoded once, attached once, only the new keys
    on, calls = _route(CAR.FLAGGED, BOTH, _decoded_size)
    assert calls == {"decoded": 1, "attach": 1, "rights": 1}, calls
    assert set(on) - set(off) == NEW_KEYS
    assert on["trajectory_layers"]["rights"]["state"] == VE.CLEARED
    assert _same(_without(on, NEW_KEYS | stamp), _without(off, stamp))
    assert on["trajectory_layers"]["frame_geometry"]["source"] == "DECODED_FIRST_FRAME"
    att = {r["frame"]: r for r in on["side_first_attribution"]["records"]}
    assert [att[f]["track_id"] for f in (12, 36, 60, 84)] == [None, 1, 2, 1]
    land = {r["contact_frame"]: r for r in on["landing_estimate"]["records"]}
    assert land[84]["status"] == LE.ESTIMATED and land[84]["line_call"]["call"] == "IN"
    assert CAR.failure_reason(on) is None
    # a video that cannot be decoded is never replaced by the declared size: every court refused
    nov, calls = _route(CAR.FLAGGED, BOTH, None)
    assert calls == {"decoded": 1, "attach": 1, "rights": 1}, calls
    fg =nov["trajectory_layers"]["frame_geometry"]
    assert fg["status"] == CP.GEOM_UNAVAILABLE and fg["reasons"] == ["VIDEO_NOT_AVAILABLE"], fg
    assert all(HA.U_COURT in r["reasons"] and r["track_id"] is None
               for r in nov["side_first_attribution"]["records"])
    finals = [r for r in nov["landing_estimate"]["records"] if r["status"] != LE.NOT_APPLICABLE]
    assert finals and all(r["status"] == LE.ABSTAINED and LE.A_COURT in r["reasons"]
                          for r in finals)
    # the cache key carries the switch and the layers' versions, and changes with the switch
    ctx = {"analysis": {"session_id": "s"}, "key": "k"}
    decision = {"route": CAR.FLAGGED, "flags": PF.Flags(PF.DEFAULTS, "<test>", PF.STATUS_LOADED)}
    keys = []
    for layers in (None, BOTH):
        TRL.override_for_tests(layers or {})
        try:
            parts = CAR.key_parts(ctx, CSS.ModelBundle(), decision)
            want = TRL.cache_key_part()
            if layers:
                want["rights"] = VE.key(VE.check(ctx["analysis"]))
            assert parts["trajectory_layers"] == want
            keys.append(CAR.config_key(ctx, CSS.ModelBundle(), decision))
        finally:
            TRL.override_for_tests(None)
    assert keys[0] != keys[1]


def test_14_a_video_the_records_do_not_clear_is_neither_decoded_nor_analysed():
    stamp = {"generated_at"}
    off, _ = _route(CAR.FLAGGED, None, _decoded_size)
    # the REAL check, on the live records: this synthetic analysis has no digest on record
    out, calls = _route(CAR.FLAGGED, BOTH, _decoded_size, rights=None)
    assert calls == {"decoded": 0, "attach": 0, "rights": 1}, calls
    assert set(out) - set(off) == NEW_KEYS - {"hitter_stroke"}, "no stroke layer on a refusal"
    assert _same(_without(out, NEW_KEYS | stamp), _without(off, stamp))
    assert out["trajectory_layers"]["rights"]["state"] == VE.REFUSED
    for k in ("side_first_attribution", "landing_estimate"):
        assert out[k] == {"available": False, "state": TRL.STATE_REFUSED,
                          "reasons": [VE.R_NO_DIGEST]}, out[k]
    # a refusal is a real answer, so it may be cached: the answer is part of the key
    assert CAR.failure_reason(out) is None
    # only the layers that were switched on are reported
    one, _ = _route(CAR.FLAGGED, {"landing_estimate": True}, _decoded_size, rights=None)
    assert "landing_estimate" in one and "side_first_attribution" not in one
    # a failed check is a refusal too, and it is never cached
    bad, calls = _route(CAR.FLAGGED, BOTH, _decoded_size,
                        rights=_answer(VE.CHECK_FAILED, ["RIGHTS_CHECK_ERROR:OSError"]))
    assert calls == {"decoded": 0, "attach": 0, "rights": 1}, calls
    assert bad["landing_estimate"]["state"] == TRL.STATE_RIGHTS_CHECK_FAILED
    assert CAR.failure_reason(bad) == "RIGHTS_CHECK_FAILED:side_first_attribution"
    # the flags' own need for the frame size is unchanged by a refusal
    assert TRL.refused({"a": 1}, _switch(), _answer(VE.REFUSED)) == {"a": 1}


def test_15_a_rights_change_misses_the_cache():
    ctx = {"analysis": {"session_id": "s"}, "key": "k"}
    decision = {"route": CAR.FLAGGED, "flags": PF.Flags(PF.DEFAULTS, "<test>", PF.STATUS_LOADED)}
    orig = VE.check
    keys = {}
    TRL.override_for_tests(BOTH)
    try:
        for name, ans in (("cleared", _answer()), ("refused", _answer(VE.REFUSED, ["WITHDRAWN"]))):
            VE.check = lambda a, *r, **k: ans
            keys[name] = CAR.config_key(ctx, CSS.ModelBundle(), decision)
    finally:
        VE.check = orig
        TRL.override_for_tests(None)
    assert keys["cleared"] != keys["refused"]


class _Resolution:
    """A stand-in for the identity resolution: track 1 is a known player, track 2 is not."""

    def event_contract(self, track_id, frame):
        return ({"player_id": "PLAYER_A", "identity_state": "RESOLVED"} if track_id == 1
                else {"player_id": None, "identity_state": "UNRESOLVED"})


def test_16_an_attributed_track_is_named_only_through_the_identity_resolution():
    from streamlit_app.services import player_identity_service as PIDS
    orig = PIDS.resolution
    out, _ = _route(CAR.FLAGGED, BOTH, _decoded_size)
    rows = {r["frame"]: r for r in out["side_first_attribution"]["records"]}
    assert rows[36]["persistent_player_id"] is None
    assert rows[36]["persistent_identity_state"] == "NO_IDENTITY_RESOLUTION"
    PIDS.resolution = lambda a: _Resolution()
    try:
        CAR._persistent_ids_on(out["side_first_attribution"], {})
    finally:
        PIDS.resolution = orig
    rows = {r["frame"]: r for r in out["side_first_attribution"]["records"]}
    assert rows[36]["track_id"] == 1 and rows[36]["persistent_player_id"] == "PLAYER_A"
    assert rows[60]["track_id"] == 2 and rows[60]["persistent_player_id"] is None
    assert rows[60]["persistent_identity_state"] == "UNRESOLVED"
    # an UNKNOWN stays unnamed: the serve at 12 has no track to name
    assert rows[12]["track_id"] is None and rows[12]["persistent_player_id"] is None
    assert rows[12]["persistent_identity_state"] == "NOT_ATTRIBUTED"


def test_13_a_failed_layer_on_the_dashboard_route_is_never_cached():
    orig = HA.layer

    def boom(*a, **k):
        raise RuntimeError("synthetic failure")
    HA.layer = boom
    try:
        out, _ = _route(CAR.FLAGGED, BOTH, _decoded_size)
    finally:
        HA.layer = orig
    assert out["side_first_attribution"]["state"] == "LAYER_FAILED"
    assert CAR.failure_reason(out) == "LAYER_FAILED:side_first_attribution"
    try:
        CAR.cacheable(out)
        raise AssertionError("a failed layer was cacheable")
    except CAR.Uncacheable as exc:
        assert exc.why == "LAYER_FAILED:side_first_attribution"
    # with or without the flagged entry point's `contact_flags` (present when a flag is on)
    for k in ("side_first_attribution", "landing_estimate"):
        for base in ({}, {"contact_flags": {"entry_version": "x"}}):
            assert CAR.failure_reason({**base, k: {"available": False,
                                                   "state": "LAYER_FAILED"}}) == \
                "LAYER_FAILED:" + k, (k, base)
            assert CAR.failure_reason({**base, k: {"state": "OK"}}) is None


def test_10_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"),
                  encoding="utf-8").read()
    for m in ("tests/test_hitter_attribution.py", "tests/test_landing_estimate.py",
              "tests/test_trajectory_layers.py"):
        assert '"%s"' % m in runner, m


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
