"""
Shot and serve classification on the dashboard: the taxonomy read, never written.

THE THREE STATES A SINGLE "UNAVAILABLE" WOULD BLUR

    INACTIVE       the label is in the taxonomy and is not activated
    NOT_DECLARED   the label is not in the taxonomy at all
    SHOT_CANDIDATE events exist, and they are not strokes

    The middle one is the finding this module was written around. An earlier pass
    hardcoded HIGH_SERVE, LOW_SERVE and FLICK_SERVE and displayed them as INACTIVE.
    INACTIVE means "declared, awaiting activation"; those three have never been in the
    vocabulary, which is a weaker and different state. Showing them as INACTIVE told a
    reader the system was one approval away from counting flick serves.

THE DASHBOARD CLASSIFIES NOTHING
    No mapping from a candidate to a stroke name, no arithmetic on a count, no serve
    inferred from a contact. Asserted structurally, because a mapping that currently
    produces nothing still produces something the first time the data changes.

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

from streamlit_app.services import coach_question_router as ROUTE           # noqa: E402
from streamlit_app.services import intent_specificity as IS                 # noqa: E402
from streamlit_app.services import player_display_service as PDS            # noqa: E402
from streamlit_app.services import player_performance_service as PPS        # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR         # noqa: E402
from streamlit_app.services import pipeline_service as PS                   # noqa: E402
from streamlit_app.services import stroke_service as STK                    # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV            # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
DASH = os.path.join(APP_DIR, "dashboard")
APP = os.path.join(DASH, "app.py")
SERVICES = os.path.join(APP_DIR, "services")
VIEWS = os.path.join(DASH, "views")
VIEW = os.path.join(VIEWS, "shots.py")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")

CLIP = "ssss4444"
VIDEO_A = {"session_id": "sv_a", "video": f"C:/clips/{CLIP}.mp4", "players": []}
VIDEO_B = {"session_id": "sv_b", "video": "C:/clips/tttt5555.mp4", "players": []}
TRACKS = ["track_1", "track_2", "track_3", "track_4"]

STROKE_NAMES = ("SMASH", "DROP", "CLEAR", "DRIVE", "LIFT", "NET_SHOT")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _code_only(path):
    text = _src(path)
    spans = []
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) \
                and isinstance(node.value.value, str):
            spans.append((node.lineno, node.end_lineno))
    keep = [line for number, line in enumerate(text.splitlines(), 1)
            if not any(start <= number <= end for start, end in spans)]
    return "\n".join(line for line in keep if not line.strip().startswith("#"))


def _taxonomy():
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        return json.load(handle)


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _frames():
    analysis = _analysis()
    return PS.frame_records(analysis.get("session_id")) if analysis else []


def _clean(analysis, tracks=TRACKS):
    for track in tracks:
        PDS.clear_name(analysis, track)


def _name(analysis, track, name):
    result = PDS.assign_name(analysis, track, name)
    assert result["saved"], result
    return result


def _labels(analysis=None, tracks=TRACKS):
    return PDS.resolve_all(analysis or VIDEO_A, tracks)


def _apptest(section="shots", state=None):
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(APP, default_timeout=900)
    at.session_state[NAV.STATE_KEY] = section
    for key, value in (state or {}).items():
        at.session_state[key] = value
    at.run()
    return at


def _md(at):
    return [m.value for m in at.markdown
            if isinstance(m.value, str) and "dashboard.css" not in m.value]


def _all(at):
    return " ".join(_md(at) + [c.value for c in at.caption
                               if isinstance(c.value, str)])


# ============================================================ 1. THE TAXONOMY IS READ
def test_01_the_label_list_comes_from_the_taxonomy_file():
    """
    Not from a tuple in the service. A hardcoded list drifts from the file, and the drift
    is invisible: both look like a list of stroke names.
    """
    declared = set(_taxonomy()["labels"])
    assert set(STK.STROKE_TAXONOMY) <= declared, \
        sorted(set(STK.STROKE_TAXONOMY) - declared)


def test_02_the_shot_labels_are_the_taxonomys_level_three():
    level_three = set(_taxonomy()["levels"]["level_3"]["labels"])
    assert set(STK.SHOT_LABELS) | set(STK.SERVE_LABELS) == level_three


def test_03_serves_are_separated_from_rally_strokes():
    """SMASH and SERVE are not alternatives to each other and never share a table."""
    assert "SERVE" in STK.SERVE_LABELS
    for name in STROKE_NAMES:
        assert name not in STK.SERVE_LABELS, name


def test_04_the_three_serve_subtypes_are_not_declared_anywhere():
    """
    The finding this module exists around. HIGH_SERVE, LOW_SERVE and FLICK_SERVE are not
    in the taxonomy, so they are NOT_DECLARED — a different and weaker state than
    INACTIVE, which would imply one approval away from counting them.
    """
    declared = set(_taxonomy()["labels"])
    for name in STK.UNDECLARED_SERVE_SUBTYPES:
        assert name not in declared, name
    rows = {r["label"]: r for r in STK.serve_rows(_frames())}
    for name in STK.UNDECLARED_SERVE_SUBTYPES:
        assert rows[name]["status"] == STK.NOT_DECLARED, name


def test_05_the_active_label_set_holds_one_label():
    assert _taxonomy()["active_label_set"]["labels"] == ["SHOT_CANDIDATE"]
    assert STK.active_labels() == [STK.SHOT_CANDIDATE]


def test_06_every_declared_stroke_name_is_inactive():
    rows = STK.shot_rows(_frames())
    assert rows
    for row in rows:
        assert row["status"] == STK.INACTIVE, row


# ============================================================ 2. NO INVENTED COUNTS
def test_07_no_label_carries_a_count():
    for row in STK.shot_rows(_frames()) + STK.serve_rows(_frames()):
        assert row["count"] is None, row
        assert row["measured"] is False


def test_08_an_absent_count_is_a_dash_never_a_zero():
    """A zero would say the classifier looked and found none. None has looked."""
    for row in STK.shot_rows(_frames()) + STK.serve_rows(_frames()):
        assert row["count_display"] == "—", row
        assert "0" not in row["count_display"]


def test_09_the_rendered_page_shows_no_zero_against_a_stroke_name():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("shots", {"analysis": analysis})
    assert not at.exception
    text = _all(at)
    for name in STROKE_NAMES:
        display = name.replace("_", " ").title()
        assert f"{display} 0" not in text, name
        assert f"{display}: 0" not in text, name


def test_10_every_row_states_why_there_is_no_count():
    for row in STK.shot_rows(_frames()) + STK.serve_rows(_frames()):
        assert row["reason"], row


# ============================================================ 3. SHOT CANDIDATES
def test_11_a_candidate_is_never_renamed_to_a_stroke():
    result = STK.candidates_by_player(_frames())
    assert "not a smash" in result["is_not_a_stroke"]
    for name in STROKE_NAMES:
        assert name not in json.dumps(result.get("rows") or []), name


def test_12_candidates_are_counted_but_not_categorised():
    result = STK.candidates_by_player(_frames())
    assert isinstance(result["total"], int)
    # There is no per-category breakdown, because a candidate has no category.
    assert "by_category" not in result
    # The IS_NOT_A_STROKE sentence names the stroke labels IN ORDER TO REFUSE THEM, so it
    # is excluded before the scan and separately asserted to still be there.
    assert "not a smash" in result["is_not_a_stroke"]
    body = {k: v for k, v in result.items() if k != "is_not_a_stroke"}
    assert "smash" not in json.dumps(body).lower()


def test_13_no_module_maps_a_candidate_into_a_stroke_category():
    """
    A mapping that currently produces nothing still produces something the first time the
    data changes, so its absence is asserted structurally.
    """
    for path in (os.path.join(SERVICES, "stroke_service.py"), VIEW):
        code = _code_only(path)
        for mapping in ("SHOT_CANDIDATE:", "candidate_to_", "as_smash", "as_stroke",
                        "CANDIDATE_MAP"):
            assert mapping not in code, (os.path.basename(path), mapping)


# ============================================================ 4. ATTRIBUTION
def test_14_attribution_is_read_from_the_pipelines_own_status():
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    block = code.split("def attribution_state(")[1].split("\ndef ")[0]
    assert "contact_event_attribution" in block
    assert 'block.get("status")' in block


def test_15_attribution_is_unavailable_on_the_current_analysis():
    state = STK.attribution_state(_frames())
    assert state["available"] is False
    assert state["status"] in (STK.ATTRIBUTION_UNAVAILABLE, STK.ATTRIBUTION_AMBIGUOUS)


def test_16_no_shot_event_is_assigned_to_a_player_without_attribution():
    result = STK.candidates_by_player(_frames(), {"track_1": "Aarav"})
    if result["attributed"]:
        return
    assert result["rows"] == []
    assert "not available" in result["message"].lower()


def test_17_the_refusal_names_what_it_will_never_infer_from():
    state = STK.attribution_state(_frames())
    for signal in ("nearest player", "last player to move", "racket was closest"):
        assert signal in state["never_named"], signal


def test_18_the_page_never_says_a_player_hit_a_stroke():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("shots", {"analysis": analysis})).lower()
    for claim in ("hit a smash", "played a smash", "hit a drop", "served a"):
        assert claim not in text, claim


# ============================================================ 5. MATCH DISTRIBUTION
def test_19_no_match_total_is_calculated_in_the_dashboard():
    distribution = STK.match_distribution(_frames(), {"track_1": "Aarav"})
    assert distribution["total_available"] is False
    for row in distribution["rows"]:
        assert row["total"] is None
        assert row["total_display"] == "—"
    assert "Match total not available" in distribution["total_message"]


def test_20_the_dashboard_adds_no_player_counts_together():
    for path in (os.path.join(SERVICES, "stroke_service.py"), VIEW):
        code = _code_only(path)
        for adding in ("+ counts", "sum(counts", "player_1 +", "a + b"):
            assert adding not in code, (os.path.basename(path), adding)


def test_21_a_match_cell_carries_the_categorys_own_state():
    """
    A per-player 0 would imply the classifier ran for that player and found none. Every
    cell carries the category's state instead.
    """
    distribution = STK.match_distribution(_frames(), {"track_1": "Aarav",
                                                      "track_2": "Veer"})
    for row in distribution["rows"]:
        for cell in row["players"].values():
            assert cell["count"] is None
            assert cell["display"] == "—"
            assert cell["status"] == row["status"]


def test_22_the_serve_distribution_uses_the_serve_labels_only():
    distribution = STK.match_distribution(_frames(), {"track_1": "Aarav"},
                                          labels=STK.SERVE_LABELS)
    assert [row["label"] for row in distribution["rows"]] == list(STK.SERVE_LABELS)


# ============================================================ 6. NO CLASSIFICATION HERE
def test_23_the_view_classifies_nothing():
    code = _code_only(VIEW)
    for classifying in ("if pose", "if racket", "if shuttle", "proximity",
                        "classify", "predict"):
        assert classifying not in code.lower(), classifying


def test_24_the_view_does_no_arithmetic():
    #  builds a column-width list for Streamlit. It is layout, not
    # arithmetic on a measurement, so a list operand is excluded — the ban is on doing
    # sums to evidence, not on constructing a row.
    tree = ast.parse(_src(VIEW))
    for node in ast.walk(tree):
        if not isinstance(node, ast.BinOp):
            continue
        if not isinstance(node.op, (ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod)):
            continue
        if any(isinstance(side, (ast.List, ast.Tuple)) for side in
               (node.left, node.right)):
            continue
        raise AssertionError(f"arithmetic at line {node.lineno}")


def test_25_the_view_imports_no_pipeline_component():
    code = _src(VIEW)
    for banned in ("from src.components", "shot_classification", "cv2", "torch"):
        assert banned not in code, banned


def test_26_no_stroke_name_is_written_into_the_view():
    """The names come from the taxonomy through the service, never from the page."""
    code = _code_only(VIEW)
    for name in STROKE_NAMES + ("HIGH_SERVE", "LOW_SERVE", "FLICK_SERVE"):
        assert f'"{name}"' not in code, name


# ============================================================ 7. CHARTS
def test_27_no_chart_is_rendered_when_every_category_is_inactive():
    code = _code_only(VIEW)
    for chart in ("bar_chart", "Histogram", "st.altair", "plotly_chart"):
        assert chart not in code, chart
    assert "counts are not available" in _src(VIEW)


def test_28_the_empty_state_explains_the_policy_not_a_detection_failure():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("shots", {"analysis": analysis})).lower()
    # The wording moved from "not active" to the per-category gate reason "declared but
    # currently inactive" when the six gates landed. Either phrasing satisfies the
    # guarantee: the empty state must explain the POLICY.
    assert ("not active" in text) or ("inactive" in text)
    for blame in ("poor detection", "detection failed", "low quality video"):
        assert blame not in text, blame


# ============================================================ 8. AI COACH
def test_29_each_question_shape_routes_to_its_intent():
    cases = {
        "Show Aarav's shots": IS.STROKE,
        "Show Aarav's serve analysis": IS.SERVE,
        "Show serve distribution": IS.SERVE,
        "How many shot candidates were detected?": IS.SHOT_CANDIDATE,
        "How many smashes did Aarav hit?": IS.STROKE,
    }
    for question, expected in cases.items():
        assert IS.classify(question)["intent"] == expected, question


def test_30_a_smash_count_question_is_not_answered_with_zero():
    lines = ROUTE.event_answer(IS.STROKE, _frames(), "How many smashes did Aarav hit?")
    joined = " ".join(lines or [])
    assert "inactive" in joined.lower()
    for zero in ("0 smashes", "0 smash", "zero smashes"):
        assert zero not in joined.lower(), zero


def test_31_a_serve_question_distinguishes_declared_from_undeclared():
    lines = ROUTE.event_answer(IS.SERVE, _frames(), "Show serve distribution")
    joined = " ".join(lines or [])
    assert "not active" in joined.lower()
    assert "not declared in the shot taxonomy" in joined.lower()


def test_32_a_candidate_question_gives_a_real_count_and_says_what_it_is_not():
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, _frames(),
                               "How many shot candidates were detected?")
    joined = " ".join(lines or [])
    assert "shot candidate" in joined.lower()
    assert "not a smash" in joined.lower()


def test_33_ability_questions_about_shots_are_refused_before_the_model():
    for question in ("Who has the better smash?", "Who is the best server?",
                     "Who has better technique?"):
        routed = ROUTE.route(question, VIDEO_A, _labels(VIDEO_A), [], frames=_frames())
        assert routed["reaches_model"] is False, question
        assert routed["sentences"], question


# ============================================================ 9. RESOLUTION
def test_34_the_shot_layer_resolves_no_player():
    for path in (os.path.join(SERVICES, "stroke_service.py"), VIEW):
        code = _code_only(path)
        for bypass in ("resolve_player_reference", "PRR.resolve(", "VD.resolve("):
            assert bypass not in code, (os.path.basename(path), bypass)


def test_35_duplicate_names_stay_ambiguous():
    analysis = _analysis()
    if not analysis:
        return
    tracks = [(b.get("name") or {}).get("track_id") for b in PPS.all_bundles(analysis)]
    _clean(analysis, tracks)
    try:
        _name(analysis, tracks[0], "Aarav")
        _name(analysis, tracks[2], "Aarav")
        out = PRR.resolve("Show Aarav's shots", analysis,
                          player_labels=PDS.resolve_all(analysis, tracks))
        assert out["status"] == PRR.AMBIGUOUS
        assert out["player_ids"] == []
    finally:
        _clean(analysis, tracks)


def test_36_a_name_does_not_cross_videos():
    _clean(VIDEO_A)
    _clean(VIDEO_B)
    try:
        _name(VIDEO_A, "track_1", "Aarav")
        out = PRR.resolve("Show Aarav's shots", VIDEO_B,
                          player_labels=_labels(VIDEO_B))
        assert out["status"] != PRR.RESOLVED
    finally:
        _clean(VIDEO_A)
        _clean(VIDEO_B)


# ============================================================ 10. DASHBOARD
def test_37_the_shots_section_is_in_one_registry():
    from streamlit_app.dashboard import app as APP_MODULE

    assert "shots" in NAV.KEYS
    assert "shots" in APP_MODULE.VIEWS
    assert set(NAV.KEYS) == set(APP_MODULE.VIEWS)


def test_38_every_section_still_renders():
    analysis = _analysis()
    if not analysis:
        return
    for key in NAV.KEYS:
        at = _apptest(key, {"analysis": analysis})
        assert not at.exception, (key, [str(e.value)[:200] for e in at.exception])


def test_39_the_page_shows_the_sections_the_brief_names():
    analysis = _analysis()
    if not analysis:
        return
    text = _all(_apptest("shots", {"analysis": analysis}))
    for section in ("Shot classification", "Serve analysis", "Shot event detection",
                    "Match shot distribution", "Match serve distribution",
                    "Classification inputs", "Classification limitations"):
        assert section in text, section


def test_40_the_earlier_sections_are_not_removed():
    analysis = _analysis()
    if not analysis:
        return
    blob = " ".join(_md(_apptest("overview", {"analysis": analysis})))
    for section in ("Match summary", "Match story", "Player journey",
                    "Smart review suggestions", "Available measurements",
                    "Court movement heatmap",
                    "What this system does not measure"):
        assert section in blob, section


def test_41_no_track_id_leaks_onto_the_shots_page():
    analysis = _analysis()
    if not analysis:
        return
    at = _apptest("shots", {"analysis": analysis})
    leaked = [t for t in _md(at) + [c.value for c in at.caption
                                    if isinstance(c.value, str)]
              if "track_" in t.lower() and not t.startswith("Track ID:")]
    assert not leaked, leaked


def test_42_rendering_changes_no_measurement():
    analysis = _analysis()
    if not analysis:
        return
    before = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
              for b in PPS.all_bundles(analysis)]
    _apptest("shots", {"analysis": analysis})
    after = [{k: dict(v) for k, v in (b.get("cells") or {}).items()}
             for b in PPS.all_bundles(analysis)]
    assert before == after


# ============================================================ 11. THE SIX GATES
def test_43_the_six_gates_are_declared_and_distinct():
    """
    They are not synonyms and do not share a remedy. A reader told only "not available"
    cannot tell a label nobody has written down from one an authority has not approved
    from one whose events exist but cannot be attributed.
    """
    # SUPERSEDED: the single INPUT_UNAVAILABLE gate was split into three by the dynamic
    # brief, because "an input is missing" does not say which, and the three have
    # different fixes. The ordering guarantee is unchanged and the list is longer.
    assert STK.GATES == (STK.NOT_DECLARED_STATE, STK.DECLARED_INACTIVE,
                         STK.TRAJECTORY_UNAVAILABLE, STK.CONTACT_UNAVAILABLE,
                         STK.FEATURE_UNAVAILABLE,
                         STK.PLAYER_ATTRIBUTION_UNAVAILABLE,
                         STK.NOT_VALIDATED_GATE, STK.DECLARED_ACTIVE)
    assert len(set(STK.GATES)) == len(STK.GATES)


def test_44_each_gate_has_its_own_reason():
    reasons = {gate: STK.GATE_REASON[gate] for gate in STK.GATES}
    stated = [r for gate, r in reasons.items() if gate != STK.DECLARED_ACTIVE]
    assert len(set(stated)) == len(stated), "two gates share a reason"


def test_45_an_undeclared_label_stops_at_the_first_gate():
    out = STK.evaluate("HIGH_SERVE", _frames())
    assert out["gate"] == STK.NOT_DECLARED_STATE
    assert out["usable"] is False
    assert "not declared" in out["reason"].lower()


def test_46_a_declared_inactive_label_stops_at_the_second():
    out = STK.evaluate("SMASH", _frames())
    assert out["gate"] == STK.DECLARED_INACTIVE
    # The wording gained "in the taxonomy" and "active classification category" when the
    # gates were split. The guarantee is that the reason names the INACTIVITY.
    reason = out["reason"].lower()
    assert "declared" in reason and "not currently an active" in reason


def test_47_attribution_blocks_a_player_level_category_but_not_a_match_level_one():
    """
    The distinction §3 turns on. SHOT_CANDIDATE is ACTIVE and its events exist, so a
    MATCH count is honest; a PLAYER count is not, because nobody can say whose they were.
    """
    match_level = STK.evaluate("SHOT_CANDIDATE", _frames(), per_player=False)
    player_level = STK.evaluate("SHOT_CANDIDATE", _frames(), per_player=True)
    if not match_level["usable"]:
        return
    assert player_level["gate"] == STK.PLAYER_ATTRIBUTION_UNAVAILABLE
    assert player_level["usable"] is False
    # The reason now states the positive half — a match count IS available — rather than
    # only that the player one is not.
    assert "match-level count is still available" in player_level["reason"]


def test_48_a_gate_is_never_collapsed_into_not_available():
    for row in STK.shot_rows(_frames()) + STK.serve_rows(_frames()):
        assert row["gate"] in STK.GATES, row
        assert row["reason"], row


def test_49_the_gate_and_the_taxonomy_status_are_separate_fields():
    """They differ for an active category blocked by inputs or attribution."""
    for row in STK.shot_rows(_frames(), per_player=True):
        assert "gate" in row and "status" in row


# ============================================================ 12. COMPARISON
def test_50_an_inactive_category_is_not_compared():
    out = STK.compare_category("SMASH", "Aarav", "Veer", _frames())
    assert out["comparable"] is False
    assert out["status"] == STK.CATEGORY_UNAVAILABLE
    assert out["counts"]["Aarav"] is None and out["counts"]["Veer"] is None


def test_51_an_inactive_comparison_never_renders_zero_versus_zero():
    """"0 versus 0" reads as two players who never smashed."""
    out = STK.compare_category("SMASH", "Aarav", "Veer", _frames())
    joined = " ".join(out["sentences"])
    assert " 0 " not in joined
    assert out["difference"] is None


def test_52_a_comparison_does_not_rank_unless_asked():
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    block = code.split("def compare_category(")[1].split(chr(10) + "def ")[0]
    assert "if ranked" in block
    assert "ranked: bool = False" in code


def test_53_a_ranked_comparison_still_denies_the_ability_claim():
    reason = STK.NO_RANKING_UNASKED
    assert "ranks only when a reader asks" in reason
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    assert "does not establish overall playing ability" in code


def test_54_no_comparison_says_a_player_is_better():
    out = STK.compare_category("SHOT_CANDIDATE", "Aarav", "Veer", _frames(),
                               ranked=True)
    joined = " ".join(out["sentences"]).lower()
    for claim in ("better", "stronger", "superior", "served better"):
        assert claim not in joined, claim


# ============================================================ 13. NO ZERO FALLBACK
def test_55_no_or_zero_fallback_for_a_missing_measurement():
    """
     turns an absent measurement into a real-looking zero, and the two are
    indistinguishable once rendered.
    """
    for name in ("stroke_service.py",):
        code = _code_only(os.path.join(SERVICES, name))
        for fallback in ("or 0", "get(\"count\", 0)", "default=0"):
            assert fallback not in code, (name, fallback)


def test_56_the_view_has_no_zero_fallback_either():
    code = _code_only(VIEW)
    for fallback in ("or 0", "default=0"):
        assert fallback not in code, fallback


# ============================================================ 14. DYNAMIC TAXONOMY
def _patched_taxonomy(mutate):
    """
    Run a check against a temporarily mutated taxonomy file.

    The file is restored in a `finally`, so a failing assertion cannot leave the
    repository holding an activated stroke label.
    """
    import contextlib

    @contextlib.contextmanager
    def patched():
        original = _src(TAXONOMY)
        try:
            document = json.loads(original)
            mutate(document)
            io.open(TAXONOMY, "w", encoding="utf-8").write(json.dumps(document, indent=2))
            yield
        finally:
            io.open(TAXONOMY, "w", encoding="utf-8").write(original)

    return patched()


def test_57_activating_a_label_changes_the_dashboard_with_no_code_change():
    """
    The §24 fixture. SMASH -> ACTIVE must move it off DECLARED_INACTIVE by itself.

    If this needed a code change, the taxonomy would not be the source of truth — it
    would be a second copy of a list that lives somewhere else.
    """
    before = STK.evaluate("SMASH", _frames())["gate"]
    assert before == STK.DECLARED_INACTIVE

    def activate(document):
        document["labels"]["SMASH"]["status"] = "ACTIVE"

    with _patched_taxonomy(activate):
        after = STK.evaluate("SMASH", _frames())["gate"]
    assert after != STK.DECLARED_INACTIVE, "the taxonomy is not being re-read"
    assert after in STK.GATES

    # And it is restored.
    assert STK.evaluate("SMASH", _frames())["gate"] == STK.DECLARED_INACTIVE


def test_58_adding_a_label_makes_it_appear_with_no_restart():
    """
    The label LIST must be live too, not only the statuses. A tuple built at import time
    would leave a new label invisible until somebody restarted the process, with nothing
    on screen saying the list was stale.
    """
    def add(document):
        document["levels"]["level_3"]["labels"].append("TEST_ONLY_LABEL")
        document["labels"]["TEST_ONLY_LABEL"] = {"level": 3, "status": "INACTIVE"}

    assert "TEST_ONLY_LABEL" not in tuple(STK.SHOT_LABELS)
    with _patched_taxonomy(add):
        assert "TEST_ONLY_LABEL" in tuple(STK.SHOT_LABELS)
        assert "TEST_ONLY_LABEL" in [r["label"] for r in STK.shot_rows(_frames())]
    assert "TEST_ONLY_LABEL" not in tuple(STK.SHOT_LABELS)


def test_59_removing_a_label_removes_its_row():
    def remove(document):
        document["levels"]["level_3"]["labels"].remove("DEFENCE")

    assert "DEFENCE" in tuple(STK.SHOT_LABELS)
    with _patched_taxonomy(remove):
        assert "DEFENCE" not in tuple(STK.SHOT_LABELS)
    assert "DEFENCE" in tuple(STK.SHOT_LABELS)


# ============================================================ 15. GRANULAR INPUT GATES
def test_60_the_input_gate_names_which_input_is_missing():
    """
    One "INPUT_UNAVAILABLE" would send a reader looking without saying what for. The
    three have different fixes.
    """
    assert set(STK.INPUT_GATES) == {STK.TRAJECTORY_UNAVAILABLE,
                                    STK.CONTACT_UNAVAILABLE,
                                    STK.FEATURE_UNAVAILABLE}
    for gate in STK.INPUT_GATES:
        assert gate in STK.GATES
        assert STK.GATE_REASON[gate]


def test_61_an_active_category_with_no_events_reports_the_missing_input():
    """With no frames at all, the trajectory gate is the first that fails."""
    out = STK.evaluate(STK.SHOT_CANDIDATE, [])
    assert out["gate"] in STK.INPUT_GATES
    assert "trajectory" in out["reason"].lower() or "contact" in out["reason"].lower() \
        or "feature contract" in out["reason"].lower()


def test_62_every_gate_reason_is_distinct():
    stated = [STK.GATE_REASON[g] for g in STK.GATES if g != STK.DECLARED_ACTIVE]
    assert len(set(stated)) == len(stated), "two gates share a reason"


# ============================================================ 16. SCOPE
def test_63_the_scope_vocabulary_is_declared():
    assert STK.SCOPES == (STK.MATCH, STK.PLAYER)


def test_64_evaluate_category_takes_a_scope():
    match_level = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH, _frames())
    player_level = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.PLAYER, _frames())
    assert match_level["scope"] == STK.MATCH
    assert player_level["scope"] == STK.PLAYER


def test_65_a_category_can_be_usable_for_the_match_and_not_for_a_player():
    """
    §17's asymmetry. The system knows an event happened; it does not know whose it was.
    Hiding the match count because of that would lose a real measurement to a limitation
    of a different layer.
    """
    frames = _frames()
    if not frames:
        return
    match_level = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH, frames)
    if not match_level["usable"]:
        return
    player_level = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.PLAYER, frames)
    assert player_level["gate"] == STK.PLAYER_ATTRIBUTION_UNAVAILABLE
    assert STK.match_count(STK.SHOT_CANDIDATE, frames) is not None


def test_66_every_evaluation_carries_the_evidence_it_used():
    out = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH, _frames())
    # SUPERSEDED: `trajectory_frames` counted frames carrying `shuttle.temporal_support`
    # and was named as though it counted a trajectory. It is now `temporal_support_frames`
    # — what it actually counts — and the real per-event trajectory is reported beside it.
    # The guarantee is unchanged: every evaluation carries the evidence it used.
    for field in ("temporal_support_frames", "trajectory_events_available",
                  "contact_frames", "shuttle_frames",
                  "frames_total", "events", "attribution"):
        assert field in out["evidence"], field


# ============================================================ 17. MATCH COUNTS
def test_67_a_match_count_is_read_never_summed_from_players():
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    block = code.split("def match_count(")[1].split(chr(10) + "def ")[0]
    for summing in ("sum(", "+ player", "player_counts"):
        assert summing not in block, summing


def test_68_an_unusable_category_has_no_match_count():
    assert STK.match_count("SMASH", _frames()) is None
    assert STK.match_count("HIGH_SERVE", _frames()) is None


def test_69_a_usable_category_has_a_read_count():
    frames = _frames()
    if not frames:
        return
    if not STK.evaluate(STK.SHOT_CANDIDATE, frames)["usable"]:
        return
    count = STK.match_count(STK.SHOT_CANDIDATE, frames)
    assert count == len(STK.events(frames))


# ============================================================ 18. THREE ZERO STATES
def test_70_measured_zero_missing_and_unavailable_stay_distinct():
    """
    A measured 0 is a result. MISSING and UNAVAILABLE are not, and rendering either as 0
    invents one.
    """
    nothing = STK.candidates_by_player([])
    assert nothing["detection"] == "UNAVAILABLE"
    assert nothing["total"] is None, "an absence is not a zero"

    live = STK.candidates_by_player(_frames())
    if live["detection"] == "MEASURED":
        assert isinstance(live["total"], int)


def test_71_the_match_count_survives_an_attribution_failure():
    frames = _frames()
    if not frames:
        return
    result = STK.candidates_by_player(frames)
    if result["detection"] != "MEASURED":
        return
    assert result["attributed"] is False
    assert result["total"] is not None, "the events happened; only the owner is unknown"
    assert result["rows"] == []


# ============================================================ 19. DYNAMIC VALUES
def test_72_the_capability_values_come_from_the_analysis():
    """Different frames must give different counts, or the panel is a decoration."""
    frames = _frames()
    if not frames:
        return
    full = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH,
                                 frames)["evidence"]
    half = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH,
                                 frames[:len(frames) // 2])["evidence"]
    assert full["frames_total"] != half["frames_total"]


def test_73_the_attribution_breakdown_is_read_per_status():
    breakdown = STK.attribution_state(_frames()).get("breakdown") or {}
    if not breakdown:
        return
    assert sum(breakdown.values()) == STK.attribution_state(_frames())["frames_seen"]


def test_74_no_capability_number_is_written_into_the_view():
    code = _code_only(VIEW)
    for hardcoded in ("115", "300", "298", "296", " 3 candidates", "2 shot"):
        assert hardcoded not in code, hardcoded


def test_75_no_label_list_is_written_into_the_view():
    code = _code_only(VIEW)
    assert "STK.SHOT_LABELS" in code or "STK.shot_rows" in code
    for written in ("[\"CLEAR\"", "(\"CLEAR\"", "SHOT_TYPES = "):
        assert written not in code, written


# ============================================================ 20. THE LEGEND
def test_76_the_state_legend_covers_every_gate_and_invents_none():
    """
    A hand-copied legend drifts. This one had: it named an INPUT_UNAVAILABLE state that
    the service had already split into three, so it described a state no row could show
    and omitted the three that could.
    """
    from streamlit_app.dashboard.views import shots as VIEW_MOD
    legend = dict(VIEW_MOD._state_meanings())
    assert tuple(legend) == STK.GATES, "the legend and the gates have drifted apart"
    for gate, meaning in legend.items():
        assert meaning.strip(), gate


def test_77_the_legend_is_not_written_into_the_view():
    code = _code_only(VIEW)
    assert "STATE_MEANING = {" not in code, "the legend is hardcoded again"
    assert "STK.GATE_REASON" in code
    # And no gate name is spelled out as a dictionary key in the page.
    for gate in STK.GATES:
        assert '"%s":' % gate not in code, gate


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "shot_serve_dashboard")
