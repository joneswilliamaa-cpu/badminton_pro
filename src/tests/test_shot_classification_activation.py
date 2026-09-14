"""
The classification chain, end to end: contact -> trajectory -> attribution -> features ->
classification -> player statistics.

THE FINDING THIS MODULE WAS WRITTEN AROUND
    The pipeline was already capable. Two presentation-layer defects hid it:

    1. `stroke_service.ATTRIBUTION_AVAILABLE` was the string "AVAILABLE". The attribution
       layer's vocabulary is ("ATTRIBUTED", "AMBIGUOUS", "REJECTED", "UNAVAILABLE") — so
       the available branch was unreachable, and seven genuinely ATTRIBUTED events across
       two stored analyses were discarded while the page reported attribution
       unavailable for everything.

    2. The trajectory gate read `shuttle.temporal_support`, which is written only by
       `shuttle_temporal_filter`. That filter ships `enabled: false` on measured evidence
       and NO consumer in the classification chain reads it, so the gate reported
       TRAJECTORY_UNAVAILABLE on analyses whose events carry fully measured shuttle
       motion in `shot_features.motion`.

    Both are vocabulary and plumbing, not measurement. Neither fix made the system able
    to name a stroke, and this module asserts that it still cannot.

WHAT MUST REMAIN TRUE
    No stroke label is emitted. `shot_classification.ACTIVE_LABELS` is ("SHOT_CANDIDATE",)
    and the taxonomy loader REFUSES a label set that activates a label the code has no
    decision rule for. Writing such a rule is what this module's source scans forbid.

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

from streamlit_app.services import analysis_capability as CAP                # noqa: E402
from streamlit_app.services import coach_question_router as ROUTE            # noqa: E402
from streamlit_app.services import intent_specificity as IS                  # noqa: E402
from streamlit_app.services import pipeline_service as PS                    # noqa: E402
from streamlit_app.services import shot_event_service as SE                  # noqa: E402
from streamlit_app.services import stroke_service as STK                     # noqa: E402
from streamlit_app.services import trajectory_quality_service as TQ          # noqa: E402

APP_DIR = os.path.join(ROOT, "streamlit_app")
SERVICES = os.path.join(APP_DIR, "services")
SERVICE = os.path.join(SERVICES, "shot_event_service.py")
VIEW = os.path.join(APP_DIR, "dashboard", "views", "shots.py")
TAXONOMY = os.path.join(ROOT, "SHOT_LABEL_TAXONOMY.json")
ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")

STROKE_NAMES = ("SMASH", "DROP", "CLEAR", "DRIVE", "LIFT", "NET_SHOT", "DEFENCE")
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


def _with(predicate):
    """The first stored analysis whose chain satisfies `predicate`, or ([], None)."""
    for session in _sessions():
        records = _records(session)
        if records and predicate(SE.chain(records)):
            return records, session
    return [], None


def _attributed():
    return _with(lambda chain: chain["attributed"] > 0)


def _unattributed():
    """
    An analysis whose classifier LABELLED events but attributed none of them.

    `events > 0` is not enough: an analysis holding only rejected contact records has
    events and no labels, and it correctly stops at an earlier gate than attribution.
    """
    return _with(lambda chain: chain["labelled"] > 0 and chain["attributed"] == 0)


def _no_events():
    return _with(lambda chain: chain["events"] == 0)


# ============================================================ 1. THE CHAIN EXISTS
def test_01_the_repository_contains_an_analysis_with_attributed_events():
    """
    The premise of everything below. If this fails, the rest is untestable rather than
    passing — so it is asserted first and loudly.
    """
    records, session = _attributed()
    assert records, ("no stored analysis carries an ATTRIBUTED contact event; the "
                     "attribution assertions below would pass vacuously")
    assert SE.chain(records)["attributed"] > 0, session


def test_02_the_chain_reports_every_link_separately():
    records, _ = _attributed()
    chain = SE.chain(records)
    for field in ("events", "attribution", "trajectory", "features", "labels",
                  "attributed", "trajectory_available"):
        assert field in chain, field


def test_03_the_attribution_vocabulary_is_the_pipelines_own():
    """
    The defect this module exists for. "AVAILABLE" is not a status the attribution layer
    emits, so a service that compares against it can never see an attributed event.
    """
    assert STK.ATTRIBUTION_AVAILABLE == "ATTRIBUTED"
    assert STK.ATTRIBUTION_AVAILABLE in SE.ATTRIBUTION_STATUSES
    assert set(SE.ATTRIBUTION_STATUSES) == {"ATTRIBUTED", "AMBIGUOUS", "REJECTED",
                                            "UNAVAILABLE"}


def test_04_the_vocabulary_is_imported_not_retyped():
    """A re-typed vocabulary is a vocabulary that can drift. This one is imported."""
    code = _code_only(SERVICE)
    assert "from src.schemas.perception_schema import" in code
    assert "ATTRIBUTION_STATUSES" in code


# ============================================================ 2. TRAJECTORY
def test_05_the_trajectory_states_are_declared_and_distinct():
    assert set(SE.TRAJECTORY_STATES) == {"AVAILABLE", "NOT_GENERATED",
                                         "MISSING_SHUTTLE_TRACK", "INSUFFICIENT_POINTS",
                                         "INVALID_GEOMETRY"}
    reasons = [SE.TRAJECTORY_REASON[s] for s in SE.TRAJECTORY_STATES]
    assert len(set(reasons)) == len(reasons), "two trajectory states share a reason"


def test_06_trajectory_available_when_motion_was_measured_both_sides():
    records, _ = _with(lambda chain: chain["trajectory_available"] > 0)
    assert records, "no stored analysis has a measured event trajectory"
    events = [e for e in SE.shot_events(records)
              if e["trajectory"]["status"] == SE.TRAJ_AVAILABLE]
    assert events
    for event in events:
        assert event["trajectory"]["evidence"]["pre"] == "MEASURED"
        assert event["trajectory"]["evidence"]["post"] == "MEASURED"


def test_07_trajectory_unavailable_is_never_a_fake_trajectory():
    """
    Every non-AVAILABLE state must carry a reason and no coordinates. A trajectory that
    was not measured is not a trajectory with default values.
    """
    for session in _sessions():
        for event in SE.shot_events(_records(session)):
            trajectory = event["trajectory"]
            if trajectory["status"] == SE.TRAJ_AVAILABLE:
                continue
            assert trajectory["reason"], (session, event["event_id"])
            # INVALID_GEOMETRY is the one non-AVAILABLE state where image-space motion
            # WAS measured on both sides: what is missing is the court homography, so
            # there are no court metres. Every other state must lack a measured side.
            if trajectory["status"] != SE.TRAJ_INVALID_GEOMETRY:
                assert trajectory["evidence"]["pre"] != "MEASURED" \
                    or trajectory["evidence"]["post"] != "MEASURED", (
                        session, event["event_id"], trajectory["status"])
            else:
                assert trajectory["evidence"]["court"] != "COURT_VALID"


def test_08_a_partial_trajectory_is_its_own_state():
    """
    INSUFFICIENT_POINTS and MISSING_SHUTTLE_TRACK are different: one had no shuttle at
    all, the other had a shuttle on only one side of the contact. Collapsing them would
    send a reader to fix the detector when the window was the problem.
    """
    assert SE.TRAJ_INSUFFICIENT_POINTS != SE.TRAJ_MISSING_SHUTTLE_TRACK
    assert "both sides" in SE.TRAJECTORY_REASON[SE.TRAJ_INSUFFICIENT_POINTS]
    assert "no shuttle detection" in SE.TRAJECTORY_REASON[SE.TRAJ_MISSING_SHUTTLE_TRACK] \
        or "no path" in SE.TRAJECTORY_REASON[SE.TRAJ_MISSING_SHUTTLE_TRACK]


def test_09_no_feature_record_means_not_generated_not_zero():
    out = SE.trajectory_status(None)
    assert out["status"] == SE.TRAJ_NOT_GENERATED
    assert "no shuttle motion" in out["reason"].lower()


def test_10_the_temporal_support_row_says_what_it_counts():
    """
    It is not the trajectory. A row labelled "Shuttle Trajectory" reading 0/810 told a
    reader no shuttle path existed, on analyses whose events carry measured motion.
    """
    entry = CAP.inputs(_records(_sessions()[0]))["trajectory"]
    assert "Temporal Support" in entry["name"]
    assert "disabled" in entry["detail"].lower()


def test_11_the_quality_panel_carries_an_event_trajectory_row():
    records, _ = _with(lambda chain: chain["trajectory_available"] > 0)
    panel = TQ.panel(records)
    names = [row["name"] for row in panel["rows"]]
    assert "Event Trajectory" in names
    row = [r for r in panel["rows"] if r["name"] == "Event Trajectory"][0]
    assert "events" in row["value"]
    assert panel["trajectory_available"] > 0


def test_12_strokes_are_not_blamed_on_the_trajectory():
    """
    Strokes are blocked by the LABEL POLICY. Saying otherwise points a reader at footage
    quality for a decision taken in a taxonomy file.
    """
    records, _ = _with(lambda chain: chain["trajectory_available"] > 0)
    assert TQ.panel(records)["blocks_strokes"] is False
    first = TQ.why_strokes_unavailable(records)[0].lower()
    assert "taxonomy" in first and "inactive" in first


# ============================================================ 3. ATTRIBUTION
def test_13_an_attributed_event_names_a_track():
    records, _ = _attributed()
    attributed = [e for e in SE.shot_events(records) if e["attributed"]]
    assert attributed
    for event in attributed:
        assert event["attribution_status"] == "ATTRIBUTED"
        assert event["track_id"] is not None


def test_14_an_ambiguous_event_names_nobody():
    """
    §6. Two equally plausible players is not a reason to pick one, and an ambiguous event
    must not increase either player's count.
    """
    records, _ = _with(lambda chain: chain["attribution"].get("AMBIGUOUS", 0) > 0)
    assert records, "no stored analysis has an AMBIGUOUS attribution"
    ambiguous = [e for e in SE.shot_events(records)
                 if e["attribution_status"] == "AMBIGUOUS"]
    assert ambiguous
    for event in ambiguous:
        assert event["track_id"] is None, "an ambiguous event named a player"
        assert event["attributed"] is False
    counts = SE.player_shot_counts(records)
    assert counts["excluded"]["AMBIGUOUS"] >= len(ambiguous)


def test_15_an_ambiguous_event_still_counts_for_the_match():
    """It is a real event. Only the question of whose it was is unanswerable."""
    records, _ = _with(lambda chain: chain["attribution"].get("AMBIGUOUS", 0) > 0)
    events = SE.shot_events(records)
    ambiguous = [e for e in events if e["attribution_status"] == "AMBIGUOUS" and e["label"]]
    if not ambiguous:
        return
    match = SE.match_shot_counts(records)
    player = SE.player_shot_counts(records)
    assert match["labelled_events"] > sum(
        sum(rows.values()) for rows in player["counts"].values())


def test_16_only_an_attributed_record_may_name_a_track():
    """Enforced here as well as in the schema: a slipped record cannot name a player."""
    code = _code_only(SERVICE)
    assert "ATTRIBUTION_NAMED_STATUSES" in code
    for session in _sessions():
        for event in SE.shot_events(_records(session)):
            if event["attribution_status"] != "ATTRIBUTED":
                assert event["track_id"] is None, (session, event["event_id"])


def test_17_attribution_is_never_the_nearest_player():
    banned = ("nearest", "closest", "last_moving", "largest_box", "previous_player",
              "min(", "max(")
    code = _code_only(SERVICE)
    for word in banned:
        assert word not in code, word


def test_18_the_attribution_state_reports_per_event_as_well_as_per_frame():
    """
    The frame breakdown is dominated by the ~800 frames carrying no event at all. The
    event breakdown is the one that answers "can any player be given a count".
    """
    records, _ = _attributed()
    state = STK.attribution_state(records)
    assert state["available"] is True
    assert state["events"], state
    assert state["events_attributed"] > 0
    assert sum(state["breakdown"].values()) == state["frames_seen"]


def test_19_an_unattributed_analysis_still_reports_its_match_count():
    records, _ = _unattributed()
    if not records:
        return
    result = STK.candidates_by_player(records)
    assert result["attributed"] is False
    assert result["rows"] == []
    assert result["total"] is not None, "the events happened; only the owner is unknown"


# ============================================================ 4. CLASSIFICATION GATES
def test_20_an_inactive_label_stops_at_the_taxonomy_gate():
    records, _ = _attributed()
    for name in STROKE_NAMES:
        out = STK.evaluate(name, records)
        assert out["gate"] == STK.DECLARED_INACTIVE, (name, out["gate"])
        assert out["usable"] is False


def test_21_an_active_label_with_valid_inputs_reaches_declared_active():
    """
    §19's "ACTIVE + valid inputs -> MEASURED". The one active label is SHOT_CANDIDATE,
    and on an analysis with attributed events it reaches the player scope too.
    """
    records, _ = _attributed()
    match = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.MATCH, records)
    player = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.PLAYER, records)
    assert match["gate"] == STK.DECLARED_ACTIVE
    assert player["gate"] == STK.DECLARED_ACTIVE, (
        "an analysis with attributed events must reach the player scope")
    assert STK.match_count(STK.SHOT_CANDIDATE, records) is not None


def test_22_missing_attribution_stops_at_the_attribution_gate():
    records, _ = _unattributed()
    if not records:
        return
    player = STK.evaluate_category(None, STK.SHOT_CANDIDATE, STK.PLAYER, records)
    assert player["gate"] == STK.PLAYER_ATTRIBUTION_UNAVAILABLE
    assert STK.match_count(STK.SHOT_CANDIDATE, records) is not None


def test_23_no_shuttle_at_all_stops_at_the_trajectory_gate():
    records, _ = _with(lambda chain: chain["events"] == 0)
    for session in _sessions():
        rows = _records(session)
        if not rows:
            continue
        if any((f.get("shuttle") or {}).get("bbox") for f in rows):
            continue
        out = STK.evaluate(STK.SHOT_CANDIDATE, rows)
        assert out["gate"] == STK.TRAJECTORY_UNAVAILABLE, session
        return


def test_24_the_gate_no_longer_reads_the_disabled_filter():
    """
    The exact defect. `inputs["trajectory"]` is `shuttle.temporal_support`, which is 0 on
    every analysis here because the filter that writes it ships disabled — so using it as
    the trajectory gate refused every analysis in the repository.
    """
    code = _code_only(os.path.join(SERVICES, "stroke_service.py"))
    block = code.split("def evaluate(")[1].split("\ndef ")[0]
    # The GATE DECISION only. The same count still appears in the evidence block below
    # it, where it is reported as what it is rather than used to refuse an analysis.
    decision = block.split("if label not in declared")[1].split('"evidence"')[0]
    assert 'inputs["trajectory"]' not in decision, (
        "the trajectory gate is reading the disabled temporal filter again")
    assert "chain_state" in decision


def test_25_the_gate_evidence_names_both_trajectory_measures():
    records, _ = _attributed()
    evidence = STK.evaluate(STK.SHOT_CANDIDATE, records)["evidence"]
    for field in ("temporal_support_frames", "trajectory_events_available",
                  "trajectory_states", "contact_events", "attribution_events"):
        assert field in evidence, field


# ============================================================ 5. PLAYER STATISTICS
def test_26_player_counts_come_from_attributed_events_only():
    records, _ = _attributed()
    counts = SE.player_shot_counts(records)
    assert counts["rows"], "an analysis with attributed events produced no player row"
    total = sum(sum(rows.values()) for rows in counts["counts"].values())
    assert total == counts["attributed_events"]


def test_27_player_counts_are_keyed_by_track_and_named_by_the_resolver():
    """
    §12. Analytics stays keyed by track_id; the display name comes from the map the
    caller passes, which is the central resolver's output.
    """
    records, _ = _attributed()
    plain = SE.player_shot_counts(records)
    named = SE.player_shot_counts(records, {r["track_id"]: "Aarav"
                                            for r in plain["rows"]})
    assert all(r["track_id"].startswith("track_") for r in plain["rows"])
    assert all(r["player"] is None for r in plain["rows"])
    assert all(r["player"] == "Aarav" for r in named["rows"])


def test_28_a_match_total_is_read_never_summed_from_players():
    code = _code_only(SERVICE)
    block = code.split("def match_shot_counts(")[1].split("\ndef ")[0]
    for summing in ("player_shot_counts", "counts[track]", "+ player"):
        assert summing not in block, summing


def test_29_the_match_total_is_at_least_the_sum_of_the_player_totals():
    """
    Never less. If it were, the match would be missing events it can see; if the two are
    equal, every event happened to be attributable.
    """
    for session in _sessions():
        records = _records(session)
        match = SE.match_shot_counts(records)["labelled_events"]
        player = sum(sum(rows.values())
                     for rows in SE.player_shot_counts(records)["counts"].values())
        assert match >= player, session


def test_30_an_unnamed_track_is_never_shown_as_a_track_id():
    records, _ = _attributed()
    for row in STK.candidates_by_player(records)["rows"]:
        assert row["player"] is None or not str(row["player"]).startswith("track_")
    code = _code_only(VIEW)
    assert "Unnamed player track" in code or "row['player']" in code


# ============================================================ 6. SERVE
def test_31_serve_respects_the_taxonomy_and_is_not_activated_by_this_work():
    declared = STK.declared_labels()
    assert declared.get("SERVE") == "INACTIVE", (
        "SERVE was activated; activation requires a decision rule and a policy")
    assert STK.evaluate("SERVE", _records(_sessions()[0]))["gate"] == \
        STK.DECLARED_INACTIVE


def test_32_the_serve_subtypes_are_still_not_declared():
    declared = STK.declared_labels()
    records, _ = _attributed()
    for name in SERVE_SUBTYPES:
        assert name not in declared, f"{name} was added to the taxonomy"
        out = STK.evaluate(name, records)
        assert out["gate"] == STK.NOT_DECLARED_STATE
        assert out["taxonomy_status"] == STK.NOT_DECLARED


def test_33_a_serve_question_reports_the_taxonomy_state_not_a_count():
    records, _ = _attributed()
    lines = ROUTE.event_answer(IS.SERVE, records, "How many serves did Veer make?")
    joined = " ".join(lines).lower()
    assert "not declared" in joined or "not active" in joined
    assert " 0 " not in f" {joined} ", "a serve count was rendered as zero"


# ============================================================ 7. CROSS-VIDEO
def test_34_events_never_cross_between_analyses():
    """
    Structural, not incidental: the join holds no state between calls and every event id
    comes from the frames the caller passed.
    """
    sessions = [s for s in _sessions() if SE.shot_events(_records(s))]
    assert len(sessions) >= 2, "need two analyses with events to test isolation"
    first, second = _records(sessions[0]), _records(sessions[1])
    ids_a = {e["event_id"] for e in SE.shot_events(first)}
    ids_b = {e["event_id"] for e in SE.shot_events(second)}
    assert ids_a and ids_b
    assert not (ids_a & ids_b), "an event id appeared in two analyses"
    # And re-reading the first gives the first's events, not a union.
    assert {e["event_id"] for e in SE.shot_events(first)} == ids_a


def test_35_a_player_count_is_scoped_to_the_analysis_that_produced_it():
    sessions = [s for s in _sessions() if SE.chain(_records(s))["attributed"] > 0]
    if len(sessions) < 2:
        return
    a = SE.player_shot_counts(_records(sessions[0]))["counts"]
    b = SE.player_shot_counts(_records(sessions[1]))["counts"]
    assert a != b or not a, "two analyses produced identical player counts"


# ============================================================ 8. ZERO AND MISSING
def test_36_a_measured_zero_stays_zero():
    """
    An analysis whose classifier ran and produced no labelled event has a measured zero
    for that label — not a missing value.
    """
    records, _ = _with(lambda chain: chain["events"] > 0
                       and not [k for k in chain["labels"] if k != "None"])
    if not records:
        return
    counts = SE.match_shot_counts(records)
    assert counts["labelled_events"] == 0
    assert counts["counts"] == {}


def test_37_missing_never_becomes_zero():
    for name in STROKE_NAMES + SERVE_SUBTYPES:
        assert STK.match_count(name, _records(_sessions()[0])) is None, name
    assert SE.match_shot_counts([])["counts"] == {}
    assert SE.player_shot_counts([])["rows"] == []
    assert STK.candidates_by_player([])["total"] is None


def test_38_an_inactive_category_never_reports_a_number():
    records, _ = _attributed()
    for row in STK.shot_rows(records):
        if row["gate"] != STK.DECLARED_ACTIVE:
            assert row["count"] is None, row
            assert "0" != row["count_display"], row


# ============================================================ 9. NO HEURISTICS
def test_39_the_join_names_no_stroke():
    code = _code_only(SERVICE).upper()
    body = code.split("FORBIDDEN", 1)[0]
    for name in STROKE_NAMES:
        assert f'"{name}"' not in body, name
        assert f"'{name}'" not in body, name


def test_40_the_join_contains_no_classification_rule():
    """
    §11. A plausible heuristic is still an unsupported classification, and it is easiest
    to add exactly here — where the geometry and the label sit in one record.
    """
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        source = ast.unparse(node)
        for name in ("angle", "speed", "velocity", "height", "shuttle_y",
                     "displacement", "curvature"):
            assert name not in source, f"a threshold on {name}: {source}"


def test_41_the_join_computes_no_geometry():
    tree = ast.parse(_src(SERVICE))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            assert node.func.attr not in ("atan2", "hypot", "degrees", "sqrt", "cos",
                                          "sin"), ast.unparse(node)


def test_42_the_active_label_set_is_still_one_label():
    from src.components import shot_classification as SC
    assert SC.ACTIVE_LABELS == ("SHOT_CANDIDATE",)
    for name in STROKE_NAMES:
        if name == "DEFENCE":
            continue
        assert name in SC.FORBIDDEN_SHOT_LABELS, name


def test_43_the_taxonomy_refuses_to_activate_a_label_with_no_rule():
    """
    The load-bearing refusal. Adding SMASH to the active set must raise, because the code
    has no decision rule for it — which is precisely why this phase did not activate one.
    """
    from src.components import shot_classification as SC
    with io.open(TAXONOMY, encoding="utf-8") as handle:
        document = json.load(handle)
    document["active_label_set"]["labels"] = ["SHOT_CANDIDATE", "SMASH"]
    document["labels"]["SMASH"]["status"] = "ACTIVE"
    try:
        SC.Taxonomy.from_dict(document)
    except SC.TaxonomyError as error:
        assert "SMASH" in str(error)
        return
    raise AssertionError("the taxonomy accepted a label the classifier cannot decide")


# ============================================================ 10. THE COACH
def test_44_a_player_question_is_answered_about_that_player():
    records, _ = _attributed()
    rows = SE.player_shot_counts(records)["rows"]
    track = rows[0]["track_id"]
    names = {track: "Aarav"}
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, records,
                               "How many shot events did Aarav record?",
                               tracks=[track], names=names)
    joined = " ".join(lines)
    assert "Aarav" in joined
    assert str(rows[0]["count"]) in joined


def test_45_a_player_with_no_attributed_event_is_not_reported_as_zero():
    records, _ = _attributed()
    known = {r["track_id"] for r in SE.player_shot_counts(records)["rows"]}
    other = next((f"track_{n}" for n in range(1, 40)
                  if f"track_{n}" not in known), None)
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, records, "How many did Veer record?",
                               tracks=[other], names={other: "Veer"})
    joined = " ".join(lines)
    assert "no measured count is available" in joined.lower()
    assert "Veer recorded 0" not in joined


def test_46_a_comparison_with_one_side_missing_is_refused_as_incomplete():
    """§17. Not decided in favour of the side that happens to have a number."""
    records, _ = _attributed()
    rows = SE.player_shot_counts(records)["rows"]
    known = rows[0]["track_id"]
    other = next((f"track_{n}" for n in range(1, 40)
                  if f"track_{n}" not in {r["track_id"] for r in rows}), None)
    lines = ROUTE.event_answer(IS.SHOT_CANDIDATE, records, "Compare Aarav and Veer",
                               tracks=[known, other],
                               names={known: "Aarav", other: "Veer"})
    joined = " ".join(lines).lower()
    assert "complete comparison cannot be made" in joined
    assert "not a zero" in joined


def test_47_a_stroke_question_naming_a_player_refuses_the_category():
    records, _ = _attributed()
    track = SE.player_shot_counts(records)["rows"][0]["track_id"]
    lines = ROUTE.event_answer(IS.STROKE, records, "How many smashes did Aarav hit?",
                               tracks=[track], names={track: "Aarav"})
    joined = " ".join(lines)
    assert "Aarav" in joined
    assert "not a zero" in joined.lower()
    assert "Aarav recorded 0" not in joined
    assert "Smash 3" not in joined


def test_48_the_coach_answer_reaches_no_model():
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def _player_event_lines(")[1].split("\ndef ")[0]
    for forbidden in ("llm", "generate", "qwen", "ollama", "model"):
        assert forbidden not in block.lower(), forbidden


def test_49_the_router_resolves_no_player_of_its_own():
    """A second resolver is exactly what the resolution phase removed."""
    code = _code_only(os.path.join(SERVICES, "coach_question_router.py"))
    block = code.split("def _player_event_lines(")[1].split("\ndef ")[0]
    for forbidden in ("PRR.resolve", "VD.resolve", "APS.search"):
        assert forbidden not in block, forbidden


# ============================================================ 11. THE VIEW
def test_50_the_view_computes_no_statistic():
    """
    §13. The match total is read from the analytics layer, never assembled in Streamlit.
    """
    code = _code_only(VIEW)
    for forbidden in ("sum(", "len([", "+= 1"):
        assert forbidden not in code, forbidden


def test_51_the_timeline_shows_only_real_events():
    records, _ = _attributed()
    rows = SE.timeline(records)
    events = {e["event_id"] for e in SE.shot_events(records) if e["label"]}
    assert rows
    assert {r["event_id"] for r in rows} == events
    for row in rows:
        assert row["label"], "a timeline row carried no label"


def test_52_the_timeline_names_nobody_on_an_unattributed_event():
    records, _ = _with(lambda chain: chain["attribution"].get("AMBIGUOUS", 0) > 0)
    for row in SE.timeline(records, {"track_2": "Aarav"}):
        if row["attribution_status"] != "ATTRIBUTED":
            assert row["player"] is None, row


def test_53_the_view_renders_the_chain_from_the_service():
    code = _code_only(VIEW)
    assert "SE.chain(" in code
    assert "SE.timeline(" in code


# ============================================================ 12. NOT VALIDATED
def test_54_nothing_here_claims_validation():
    records, _ = _attributed()
    text = " ".join(
        [STK.NOT_VALIDATED]
        + [e["decision"] or "" for e in SE.shot_events(records)]
        + TQ.why_strokes_unavailable(records))
    assert "NOT_VALIDATED" in text or "not been validated" in text
    # CLAIM SHAPES WITH A NEGATOR, not the bare word. "has not been validated against
    # independent ground truth" is the honest sentence and contains two of the shapes;
    # banning the token outright would forbid the system from stating its own limit.
    upper = text.upper()
    for claim in ("IS VALIDATED", "HAS BEEN VALIDATED", "VALIDATED AGAINST"):
        start = 0
        while True:
            at = upper.find(claim, start)
            if at < 0:
                break
            clause = upper[max(0, at - 90):at]
            assert any(word in clause for word in
                       ("NOT", "NO ", "NEVER", "NOTHING", "WITHOUT", "CANNOT")), (
                claim, upper[max(0, at - 90):at + len(claim)])
            start = at + len(claim)


def test_55_every_classified_event_carries_the_engines_own_decision():
    records, _ = _attributed()
    for event in SE.shot_events(records):
        if not event["label"]:
            continue
        assert event["label"] == "SHOT_CANDIDATE"
        assert "NOT_VALIDATED" in str(event["decision"])
        assert event["score_kind"] == "MODEL_SCORE_UNCALIBRATED"


if __name__ == "__main__":
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from _runner import main
    main(dict(globals()), "shot_classification_activation")
