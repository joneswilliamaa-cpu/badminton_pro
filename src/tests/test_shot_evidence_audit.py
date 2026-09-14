"""
Shot event evidence traceability: every displayed result traced to what produced it.

WHAT THIS MODULE GUARDS
    The audit is a PROJECTION over the canonical event records. Its whole value is that
    it repeats the pipeline exactly — so the tests here are mostly identity assertions:
    the ratio the feature layer published is the ratio the audit shows, the word the
    attribution layer emitted is the word the audit shows, the rule identifier is one the
    classifier actually publishes.

A CORRECTION THIS MODULE PINS
    The brief asked that the complete event on `upload_1855839a44` keep
    `feature_completeness_ratio = 1.0` and `feature count = 65`. The ratio is 1.0. The
    count is **74**, and always has been. 65 belongs to a DIFFERENT event —
    `ce_778c0b53f8c8dc0b` on `upload_5f3b8c2ce1`, which is PARTIAL with ratio 0.8784 and
    COURT_INVALID. The 65 reached the brief through my own previous report, where I
    pasted one event's feature count into another event's example block. Both values are
    asserted below against the records on disk, because the instruction that matters more
    is "do not improve the numbers".

Additive. No existing test or assertion is modified by this module.
"""
from __future__ import annotations

import ast
import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import coach_question_router as ROUTE            # noqa: E402
from streamlit_app.services import intent_specificity as IS                  # noqa: E402
from streamlit_app.services import shot_audit_service as AUD                 # noqa: E402
from streamlit_app.services import shot_event_service as SE                  # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
AUDIT = os.path.join(SERVICES, "shot_audit_service.py")
JOIN = os.path.join(SERVICES, "shot_event_service.py")
ROUTER = os.path.join(SERVICES, "coach_question_router.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
VIEWS = os.path.join(APP_DIR, "dashboard", "views")
ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
CONFIG = os.path.join(ROOT, "config", "unified_pipeline.yaml")

# The two events the brief names, and the values the records on disk actually carry.
COMPLETE_ANALYSIS = "upload_1855839a44"
COMPLETE_EVENT = "ce_4f83bbc81f40e888"
COMPLETE_RATIO = 1.0
COMPLETE_FEATURES = 74

SIXTY_FIVE_ANALYSIS = "upload_5f3b8c2ce1"
SIXTY_FIVE_EVENT = "ce_778c0b53f8c8dc0b"
SIXTY_FIVE_FEATURES = 65

STROKE_NAMES = ("CLEAR", "DROP", "SMASH", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
SERVE_SUBTYPES = ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    """Source with docstrings and comments removed, so a scan cannot match prose."""
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _records(session_id):
    path = os.path.join(ANALYSIS_DIR, f"{session_id}.jsonl")
    if not os.path.exists(path):
        return []
    with io.open(path, encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _sessions():
    return sorted(os.path.basename(p)[:-6]
                  for p in glob.glob(os.path.join(ANALYSIS_DIR, "*.jsonl")))


def _raw_blocks(session_id, event_id):
    """The pipeline's own blocks for one event, read directly. The audit's source."""
    out = {}
    for frame in _records(session_id):
        node = frame.get("experimental_analytics") or {}
        for name in ("contact_event", "contact_event_attribution", "shot_features",
                     "shot_classification"):
            block = node.get(name) or {}
            if block.get("event_id") == event_id and name not in out:
                out[name] = block
    return out


def _audit_of(session_id, event_id, names=None):
    for row in AUD.audit(_records(session_id), session_id, names):
        if row["event_id"] == event_id:
            return row
    return None


def _with(predicate):
    for session in _sessions():
        records = _records(session)
        if records and predicate(SE.chain(records)):
            return records, session
    return [], None


# ============================================================ 1. ONE EVENT MODEL
def test_01_the_audit_defines_no_second_event_model():
    """
    §1. There is one canonical event record. The audit consumes it and reads no raw
    frame block of its own — a second reader is a second model that starts disagreeing
    the first time either is edited.
    """
    code = _code_only(AUDIT)
    assert "SE.shot_events(" in code
    # THE BAN IS ON READING, NOT ON NAMING. An audit must name its sources to BE an
    # audit — `"source": "contact_event_attribution.status"` tells a reader which layer
    # produced the verdict, and is a value, never an access. So the scan targets the
    # access idioms instead: the block-reader helpers and the raw namespace lookup.
    for access in ("_block(", "_experimental(", '.get("experimental_analytics")',
                   '["experimental_analytics"]', "frame_records("):
        assert access not in code, f"the audit reads frames itself: {access}"
    # And structurally: every mention of a raw block name is a plain string constant,
    # never something being subscripted or fetched.
    tree = ast.parse(_src(AUDIT))
    blocks = ("contact_event", "contact_event_attribution", "shot_features",
              "shot_classification")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) \
                and node.func.attr == "get" and node.args:
            first = node.args[0]
            if isinstance(first, ast.Constant):
                assert first.value not in blocks, ast.unparse(node)


def test_02_the_audit_answers_all_twelve_questions():
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    assert row is not None
    for field in ("event_id", "analysis_id", "player", "attribution_status",
                  "attribution_evidence_level", "trajectory_status",
                  "contact_evidence_status", "feature_status",
                  "feature_completeness_ratio", "label", "blocking_gate", "scope"):
        assert field in row, field


def test_03_the_audit_reaches_no_model():
    code = _code_only(AUDIT).lower()
    for forbidden in ("llm", "qwen", "ollama", "generate(", "openai"):
        assert forbidden not in code, forbidden


# ============================================================ 2. ATTRIBUTION VOCABULARY
def test_04_attributed_is_recognised():
    """§13.A."""
    records, session = _with(lambda chain: chain["attributed"] > 0)
    assert records
    rows = [r for r in AUD.audit(records, session) if r["attribution_status"] ==
            "ATTRIBUTED"]
    assert rows
    for row in rows:
        assert row["track_id"] is not None
        assert row["scope"] in (AUD.PLAYER_ATTRIBUTED, AUD.NOT_CLASSIFIED)


def test_05_available_is_not_treated_as_canonical():
    """
    §13.B. The exact defect the previous phase found: "AVAILABLE" is not a status the
    attribution layer emits, and an audit that accepted it would resurrect the bug.
    """
    assert "AVAILABLE" not in SE.ATTRIBUTION_STATUSES
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            assert row["attribution_status"] in (None,) + tuple(SE.ATTRIBUTION_STATUSES), (
                session, row["attribution_status"])
            assert row["attribution_status"] not in AUD.NON_CANONICAL_ATTRIBUTION


def test_06_the_audit_never_renames_an_attribution_state():
    """The audit's word must be the layer's word, character for character."""
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            raw = _raw_blocks(session, row["event_id"]).get(
                "contact_event_attribution") or {}
            if raw:
                assert row["attribution_status"] == raw.get("status"), row["event_id"]


def test_07_ambiguous_stays_ambiguous_and_names_nobody():
    """§13.C."""
    records, session = _with(lambda c: c["attribution"].get("AMBIGUOUS", 0) > 0)
    assert records
    rows = [r for r in AUD.audit(records, session)
            if r["attribution_status"] == "AMBIGUOUS"]
    assert rows
    for row in rows:
        assert row["player"] is None
        assert row["track_id"] is None
        if row["label"]:
            assert row["scope"] == AUD.MATCH_ONLY


def test_08_unavailable_stays_unavailable():
    """§13.D."""
    records, session = _with(lambda c: c["attribution"].get("UNAVAILABLE", 0) > 0)
    assert records
    rows = [r for r in AUD.audit(records, session)
            if r["attribution_status"] == "UNAVAILABLE"]
    assert rows
    for row in rows:
        assert row["player"] is None
        assert row["attribution_evidence_level"] in (None, "L0_NO_EVIDENCE")


def test_09_rejected_stays_rejected():
    """
    §13.E. No stored analysis produces REJECTED, so this is asserted on a synthetic
    record — the handling must exist before the data does, or the first REJECTED event
    ever produced would be handled by whatever branch happened to catch it.
    """
    assert "REJECTED" in SE.ATTRIBUTION_STATUSES
    synthetic = {"event_id": "ce_synthetic", "contact_status": "CONTACT_EVENT_CANDIDATE",
                 "attribution_status": "REJECTED", "track_id": None, "attributed": False,
                 "label": "SHOT_CANDIDATE", "feature_status": "AVAILABLE",
                 "feature_contract_status": "SATISFIED",
                 "trajectory": {"status": "AVAILABLE", "reason": "", "evidence": {}}}
    row = AUD.audit_event(synthetic, "synthetic")
    assert row["attribution_status"] == "REJECTED"
    assert row["player"] is None
    assert row["scope"] == AUD.MATCH_ONLY
    assert row["blocking_gate"]["gate"] == "PLAYER_ATTRIBUTION_REJECTED"


def test_10_the_evidence_level_is_the_layers_own():
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            raw = _raw_blocks(session, row["event_id"]).get(
                "contact_event_attribution") or {}
            if raw:
                assert row["attribution_evidence_level"] == (
                    raw.get("evidence") or {}).get("evidence_level")


# ============================================================ 3. FEATURE EVIDENCE
def test_11_the_complete_event_keeps_its_completeness_ratio():
    """§13.F."""
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    assert row is not None
    assert row["feature_completeness_ratio"] == COMPLETE_RATIO
    raw = _raw_blocks(COMPLETE_ANALYSIS, COMPLETE_EVENT)["shot_features"]
    assert row["feature_completeness_ratio"] == (
        raw["quality"]["feature_completeness_ratio"])


def test_12_the_complete_events_feature_count_is_74_not_65():
    """
    §13.G, corrected. The brief asks for 65 on this event; the record says 74, and has
    since it was written. The audit copies what the classifier published.
    """
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    raw = _raw_blocks(COMPLETE_ANALYSIS, COMPLETE_EVENT)["shot_classification"]
    assert raw["diagnostics"]["features_measured"] == COMPLETE_FEATURES
    assert row["features_measured"] == COMPLETE_FEATURES
    assert row["feature_counts"]["MEASURED"] == COMPLETE_FEATURES


def test_13_sixty_five_belongs_to_a_different_and_partial_event():
    """Where the 65 actually comes from, pinned so the confusion cannot recur silently."""
    row = _audit_of(SIXTY_FIVE_ANALYSIS, SIXTY_FIVE_EVENT)
    assert row is not None
    assert row["features_measured"] == SIXTY_FIVE_FEATURES
    assert row["feature_status"] == "PARTIAL"
    assert row["feature_completeness_ratio"] != 1.0
    assert row["court_status"] == "COURT_INVALID"


def test_14_no_feature_value_is_rounded_or_recomputed():
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            raw = _raw_blocks(session, row["event_id"]).get("shot_features") or {}
            if not raw:
                continue
            for name, entry in row["features"].items():
                block, field = name.split(".", 1)
                assert entry == (raw.get(block) or {}).get(field), name


def test_15_an_unpublished_feature_is_absent_not_null():
    """A key holding None reads as "measured nothing". The layer's states say otherwise."""
    records, session = _with(lambda c: c["events"] > 0)
    for row in AUD.audit(records, session):
        for name, entry in row["features"].items():
            assert isinstance(entry, dict), name
            assert "state" in entry, name


def test_16_the_audit_computes_no_feature_of_its_own():
    tree = ast.parse(_src(AUDIT))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("atan2", "hypot", "degrees", "sqrt", "round",
                                          "cos", "sin"), ast.unparse(node)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            raise AssertionError(f"a ratio is derived here: {ast.unparse(node)}")


# ============================================================ 4. TRAJECTORY SEMANTICS
def test_17_the_disabled_filter_is_not_required_for_valid_evidence():
    """
    §13.H. The complete event has a measured trajectory while `shuttle.temporal_support`
    is null on every frame of its analysis.
    """
    records = _records(COMPLETE_ANALYSIS)
    support = [f for f in records
               if (f.get("shuttle") or {}).get("temporal_support") is not None]
    assert support == [], "temporal_support is populated; this test's premise is stale"
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    assert row["trajectory_status"] == SE.TRAJ_AVAILABLE
    assert row["label"] == "SHOT_CANDIDATE"


def test_18_the_shuttle_temporal_filter_is_still_disabled():
    """§14. A behavioural check, not a substring one: the resolved value must be False."""
    text = _src(CONFIG)
    block = text.split("shuttle_temporal_filter:")[1].split("\n\n")[0]
    enabled = [line for line in block.splitlines()
               if line.strip().startswith("enabled:")]
    assert enabled and enabled[0].split(":")[1].strip() == "false", enabled


def test_19_the_audit_does_not_use_temporal_support_as_evidence():
    code = _code_only(AUDIT) + _code_only(VIEW)
    assert "temporal_support" not in code


def test_20_the_trajectory_state_is_reported_but_never_the_blocker():
    """
    Measured across all nine analyses: no trajectory state has blocked a classification
    on this build. Reporting it as the cause would send a reader to fix the footage for a
    decision taken in a taxonomy file.
    """
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            assert not row["blocking_gate"]["gate"].startswith("TRAJECTORY"), (
                session, row["event_id"])
            assert row["trajectory_status"] is not None


# ============================================================ 5. CLASSIFICATION TRACE
def test_21_shot_candidate_is_the_active_decision():
    """§13.I."""
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    records, session = _with(lambda c: c["labelled"] > 0)
    labelled = [r for r in AUD.audit(records, session) if r["label"]]
    assert labelled
    for row in labelled:
        assert row["label"] == "SHOT_CANDIDATE"
        assert "NOT_VALIDATED" in str(row["decision"])


def test_22_every_declared_stroke_is_inactive():
    """§13.J, §13.K."""
    rows = {r["label"]: r for r in AUD.taxonomy_audit(_records(COMPLETE_ANALYSIS))}
    for name in STROKE_NAMES:
        assert name in rows, name
        assert rows[name]["taxonomy_status"] == "INACTIVE", name
        assert rows[name]["gate"] == STK.DECLARED_INACTIVE, name
        assert rows[name]["active"] is False, name


def test_23_serve_is_declared_and_inactive():
    """§13.L."""
    rows = {r["label"]: r for r in AUD.taxonomy_audit(_records(COMPLETE_ANALYSIS))}
    assert rows["SERVE"]["declared"] is True
    assert rows["SERVE"]["taxonomy_status"] == "INACTIVE"
    assert rows["SERVE"]["gate"] == STK.DECLARED_INACTIVE


def test_24_the_serve_subtypes_are_not_declared():
    """§13.M."""
    rows = {r["label"]: r for r in AUD.taxonomy_audit(_records(COMPLETE_ANALYSIS))}
    for name in SERVE_SUBTYPES:
        assert rows[name]["declared"] is False, name
        assert rows[name]["taxonomy_status"] == STK.NOT_DECLARED, name
        assert rows[name]["gate"] == STK.NOT_DECLARED_STATE, name


def test_25_the_decision_rule_identifiers_are_the_classifiers_own():
    """
    §6. Every identifier shown must appear in the classifier's own record. Inventing one
    for a rule that does not exist would be the most convincing possible way to imply
    one does.
    """
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    raw = _raw_blocks(COMPLETE_ANALYSIS, COMPLETE_EVENT)["shot_classification"]
    assert row["decision_rule"]
    for key, value in row["decision_rule"].items():
        assert raw.get(key) == value, key


def test_26_an_event_with_no_classifier_record_states_the_absence():
    synthetic = {"event_id": "ce_none", "contact_status": "CONTACT_EVENT_CANDIDATE",
                 "attribution_status": "UNAVAILABLE", "attributed": False,
                 "label": None, "feature_status": "UNAVAILABLE",
                 "trajectory": {"status": "NOT_GENERATED", "reason": "", "evidence": {}}}
    row = AUD.audit_event(synthetic, "synthetic")
    assert row["decision_rule"] == {}
    assert row["decision_rule_note"] == AUD.NO_DECISION_RULE
    assert row["scope"] == AUD.NOT_CLASSIFIED


def test_27_the_label_set_is_the_last_gate_and_it_is_reached():
    """
    The finding worth surfacing: seven events across two analyses clear every upstream
    link and stop only at the active label set.
    """
    total = 0
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            if row["blocking_gate"]["gate"] == "LABEL_SET":
                total += 1
                assert row["scope"] == AUD.PLAYER_ATTRIBUTED
                assert row["feature_contract_status"] == "SATISFIED"
    assert total > 0, "no event reaches the label gate; the premise is stale"


# ============================================================ 6. MATCH VS PLAYER
def test_28_the_match_total_is_read_from_match_events():
    """§13.N."""
    for session in _sessions():
        records = _records(session)
        split = AUD.match_vs_player(records)
        labelled = [e for e in SE.shot_events(records) if e["label"]]
        assert split["match_events"] == len(labelled), session


def test_29_the_player_total_is_read_from_attributed_events():
    """§13.O."""
    for session in _sessions():
        records = _records(session)
        split = AUD.match_vs_player(records)
        attributed = [e for e in SE.shot_events(records)
                      if e["label"] and e["attributed"]]
        assert split["player_attributed"] == len(attributed), session


def test_30_ambiguous_events_are_never_dropped_from_the_match_total():
    """§13.P. The partition must be exact: attributed + unassigned == match."""
    for session in _sessions():
        split = AUD.match_vs_player(_records(session))
        assert split["player_attributed"] + split["unassigned"] == split["match_events"], \
            session


def test_31_the_match_total_is_not_summed_from_player_rows():
    code = _code_only(AUDIT)
    block = code.split("def match_vs_player(")[1].split("\ndef ")[0]
    for summing in ("player_rows", "counts[track]", "+ player_attributed"):
        assert summing not in block.split("counts = ")[0], summing
    # And behaviourally: on the analysis where they differ, they differ.
    records = _records(SIXTY_FIVE_ANALYSIS)
    split = AUD.match_vs_player(records)
    rows = SE.player_shot_counts(records)["rows"]
    assert split["match_events"] != sum(r["count"] for r in rows)


def test_32_the_view_presents_the_three_figures_separately():
    code = _code_only(VIEW)
    assert "AUD.match_vs_player(" in code
    assert "Match events" in code and "Player-attributed" in code \
        and "Unassigned" in code


# ============================================================ 7. PLAYER LABELS
def test_33_the_audit_resolves_no_player_of_its_own():
    """§13.T."""
    code = _code_only(AUDIT)
    for forbidden in ("PRR.resolve", "VD.resolve", "APS.search", "player_display_service",
                      "resolve_all"):
        assert forbidden not in code, forbidden


def test_34_the_audit_names_a_player_only_from_the_supplied_map():
    records = _records(COMPLETE_ANALYSIS)
    plain = AUD.audit(records, COMPLETE_ANALYSIS)
    named = AUD.audit(records, COMPLETE_ANALYSIS, {"track_2": "Aarav"})
    assert all(r["player"] is None for r in plain)
    assert any(r["player"] == "Aarav" for r in named)


def test_35_track_ids_appear_only_in_the_audit_expander():
    """
    §8. `track_2` on a coach's screen is an internal identifier presented as a person.
    The audit is Advanced Details by construction — it lives inside an expander.
    """
    code = _code_only(VIEW)
    assert 'st.expander("🔍 Evidence & Decision Audit"' in code
    body = code.split("def _audit(ctx)")[1]
    assert "track_id" not in code.split("def _audit(ctx)")[0], (
        "a track id is rendered outside the audit expander")
    assert "track_id" in body


# ============================================================ 8. CROSS-VIDEO
def test_36_audit_rows_carry_the_analysis_they_came_from():
    """§9, §13.S."""
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            assert row["analysis_id"] == session, row["event_id"]


def test_37_the_same_track_id_in_two_analyses_never_merges():
    sessions = [s for s in _sessions() if SE.chain(_records(s))["attributed"] > 0]
    assert len(sessions) >= 2
    first, second = sessions[0], sessions[1]
    a = AUD.audit(_records(first), first, {"track_2": "Aarav"})
    b = AUD.audit(_records(second), second, {"track_2": "Aarav"})
    ids_a = {r["event_id"] for r in a}
    ids_b = {r["event_id"] for r in b}
    assert not (ids_a & ids_b)
    assert {r["analysis_id"] for r in a} == {first}
    assert {r["analysis_id"] for r in b} == {second}
    # A track_2 in each analysis is two different players; nothing joins them.
    assert {r["video_id"] for r in a}.isdisjoint({r["video_id"] for r in b})


def test_38_the_audit_holds_no_state_between_calls():
    records = _records(COMPLETE_ANALYSIS)
    once = AUD.audit(records, COMPLETE_ANALYSIS)
    AUD.audit(_records(SIXTY_FIVE_ANALYSIS), SIXTY_FIVE_ANALYSIS)
    twice = AUD.audit(records, COMPLETE_ANALYSIS)
    assert once == twice


# ============================================================ 9. ZERO AND MISSING
def test_39_missing_is_never_rendered_as_zero():
    """§13.Q."""
    empty = AUD.audit_summary([], "none")
    assert empty["events"] == 0
    assert empty["complete_feature_bundles"] == 0
    synthetic = {"event_id": "ce_x", "contact_status": "CONTACT_EVENT_CANDIDATE",
                 "attribution_status": "UNAVAILABLE", "attributed": False,
                 "label": None, "feature_status": None,
                 "trajectory": {"status": "NOT_GENERATED", "reason": "", "evidence": {}}}
    row = AUD.audit_event(synthetic, "synthetic")
    assert row["feature_completeness_ratio"] is None
    assert row["features_measured"] is None
    assert row["feature_completeness_ratio"] != 0


def test_40_a_measured_zero_stays_zero():
    """§13.R. A completeness ratio of 0.0 is a measurement; it must survive as 0.0."""
    found = False
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            if row["feature_completeness_ratio"] == 0.0:
                found = True
                assert row["feature_completeness_ratio"] is not None
                assert row["features_measured"] == 0
    assert found, "no measured-zero completeness ratio in the corpus"


def test_41_the_view_renders_an_absence_as_a_dash():
    code = _code_only(VIEW)
    block = code.split("def _audit_pair(")[1].split("\ndef ")[0]
    assert "—" in block
    assert "or 0" not in block and "else 0" not in block


# ============================================================ 10. STATIC SAFETY
def test_42_no_second_player_resolver_was_introduced():
    """§14."""
    for path in glob.glob(os.path.join(VIEWS, "*.py")) + [AUDIT, JOIN]:
        code = _code_only(path)
        for forbidden in ("VD.resolve(", "PR.resolve(", "APS.search("):
            assert forbidden not in code, (path, forbidden)


def test_43_no_heuristic_stroke_classifier_was_introduced():
    """§13.U, §14. AST, not substrings: a comparison against a measurement is the shape."""
    for path in (AUDIT, JOIN):
        tree = ast.parse(_src(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Compare):
                continue
            source = ast.unparse(node)
            for name in ("angle", "speed", "velocity", "height", "shuttle_y",
                         "displacement", "curvature", "direction_change"):
                assert name not in source, (path, source)


def test_44_no_stroke_name_is_written_into_the_audit_or_the_view():
    # NOT uppercased. A stroke label is UPPERCASE wherever it is written in this
    # repository, so comparing against the source as-written catches every real label
    # literal — and stops a lowercase dict key like `gate["defence"]` from looking like
    # one. Uppercasing the file destroyed exactly that distinction, which is the whole
    # signal the scan relies on.
    for path in (AUDIT, VIEW):
        code = _code_only(path)
        for name in STROKE_NAMES:
            assert f'"{name}"' not in code, (path, name)
            assert f"'{name}'" not in code, (path, name)


def test_45_no_fallback_model_was_introduced():
    code = _code_only(AUDIT) + _code_only(JOIN)
    for forbidden in ("fallback", "gpt", "openai", "anthropic", "transformers"):
        assert forbidden not in code.lower(), forbidden


def test_46_the_view_performs_no_analytics_calculation():
    tree = ast.parse(_src(VIEW))
    for node in ast.walk(tree):
        if isinstance(node, ast.BinOp) and isinstance(
                node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            if any(isinstance(side, (ast.List, ast.Tuple))
                   for side in (node.left, node.right)):
                continue     # a column-width list is layout, not arithmetic
            raise AssertionError(f"arithmetic at line {node.lineno}")


def test_47_no_undeclared_label_was_activated():
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        document = json.load(handle)
    assert tuple(document["active_label_set"]["labels"]) == ("SHOT_CANDIDATE",)
    for name in SERVE_SUBTYPES:
        assert name not in (document.get("labels") or {}), name


def test_48_no_inactive_label_was_activated():
    declared = STK.declared_labels()
    for name in STROKE_NAMES + ("SERVE",):
        assert declared.get(name) == "INACTIVE", name


# ============================================================ 11. THE COACH
def test_49_the_coach_may_state_the_partition():
    """§12's allowed statement."""
    records = _records(SIXTY_FIVE_ANALYSIS)
    names = {"track_9": "Aarav", "track_17": "Veer"}
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, records, "How many shot events?",
                               names=names)
    joined = " ".join(lines)
    split = AUD.match_vs_player(records, names)
    assert str(split["match_events"]) in joined
    assert str(split["unassigned"]) in joined
    assert "unassigned" in joined.lower() or "ambiguous" in joined.lower()


def test_50_the_coach_cannot_produce_an_unsupported_stroke_claim():
    """§13.V. The prohibited statement, attempted directly."""
    records = _records(SIXTY_FIVE_ANALYSIS)
    names = {"track_9": "Aarav", "track_17": "Veer"}
    for question in ("Who hit more smashes?", "How many smashes did Aarav hit?",
                     "Did Aarav play more drops than Veer?"):
        lines = ROUTE.event_answer(IS.STROKE, records, question,
                                   tracks=["track_9"], names=names)
        joined = " ".join(lines or [])
        assert "hit more" not in joined.lower()
        assert "played more" not in joined.lower()
        for claim in ("Aarav recorded 3 Smash", "Smash 3", "more smashes"):
            assert claim not in joined, (question, claim)


def test_51_the_coach_answer_carries_no_validation_claim():
    records = _records(COMPLETE_ANALYSIS)
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, records, "How many shot events?")
    upper = " ".join(lines).upper()
    for claim in ("IS VALIDATED", "HAS BEEN VALIDATED", "CONFIRMED"):
        assert claim not in upper, claim


# ============================================================ 12. NOT VALIDATED
def test_52_every_audit_row_carries_the_not_validated_note():
    for session in _sessions():
        for row in AUD.audit(_records(session), session):
            # The note reads "None of it has been validated against independent
            # ground truth" — a claim shape carrying its own negator, which is the
            # repository's established pattern for saying this safely.
            assert "None of it has been validated" in row["not_validated"]
            if row["validation_state"] is not None:
                assert row["validation_state"] == "NOT_VALIDATED"


def test_53_the_summary_reports_not_validated():
    summary = AUD.audit_summary(_records(COMPLETE_ANALYSIS), COMPLETE_ANALYSIS)
    assert summary["validation_state"] == "NOT_VALIDATED"


def test_54_the_audit_runs_on_every_stored_analysis():
    """No analysis may raise, including the two with no events at all."""
    for session in _sessions():
        rows = AUD.audit(_records(session), session)
        summary = AUD.audit_summary(_records(session), session)
        split = AUD.match_vs_player(_records(session))
        assert summary["events"] == len(rows), session
        assert split["match_events"] <= summary["events"], session


# ============================================================ 13. THE SILENT NULL
def test_55_the_contact_event_fields_are_read_from_where_they_live():
    """
    A defect this module caught while the report examples were being checked.

    `peak_frame` was read as `contact_event.evidence.peak_frame_index` — a key the record
    does not have. It lives at the TOP LEVEL of `contact_event`, so the audit field was
    silently null on every event in the repository. An audit field that is always null is
    worse than an absent one: a reader takes it as "no peak was found".
    """
    row = _audit_of(COMPLETE_ANALYSIS, COMPLETE_EVENT)
    raw = _raw_blocks(COMPLETE_ANALYSIS, COMPLETE_EVENT)["contact_event"]
    assert row["peak_frame"] == raw["peak_frame"]
    assert row["peak_frame"] is not None
    assert row["duration_frames"] == raw["duration_frames"]
    assert row["support_count"] == raw["support_count"]
    assert row["start_frame"] <= row["peak_frame"] <= row["end_frame"]


def test_56_no_audit_field_is_null_on_every_event_in_the_corpus():
    """
    The general form of the same bug. A field that is null everywhere is either dead or
    misread, and both are worth failing on. Fields legitimately null everywhere are
    listed with the reason they are.
    """
    always_empty = {
        # Empty precisely BECAUSE every event in this corpus carries a classifier record
        # with a decision_policy_version. The note is the fallback text for an event that
        # has none, and test_26 exercises it on a synthetic record.
        "decision_rule_note",
    }
    seen = {}
    for session in _sessions():
        # Names supplied, so `player` is exercised rather than null by omission.
        names = {f"track_{n}": f"Player {n}" for n in range(1, 40)}
        for row in AUD.audit(_records(session), session, names):
            for key, value in row.items():
                if value not in (None, "", {}, [], ()):
                    seen[key] = True
                seen.setdefault(key, False)
    dead = sorted(k for k, ok in seen.items() if not ok and k not in always_empty)
    assert not dead, f"audit fields null on every event: {dead}"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "shot_evidence_audit")
