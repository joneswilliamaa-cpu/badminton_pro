"""
Interactive dashboard tests: cards, selectors, charts, drawers, cache, narration.

WHAT THIS MODULE IS DEFENDING
    The dashboard was rewritten from an evidence-first dump into a reading view. Every
    change in that rewrite is a chance to make a number easier to read and easier to
    misread at the same time. So these tests check the two properties that survive
    restyling: a value only appears when its status permits one, and the number on a card
    is the same number in the chart, the drawer and the prompt.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import cache_service as CS                    # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.services import llm_service as LS                      # noqa: E402
from streamlit_app.services import match_analytics_service as MAS         # noqa: E402
from streamlit_app.services import pipeline_service as PS                 # noqa: E402
from streamlit_app.services import player_performance_service as PPS      # noqa: E402

PAGES = os.path.join(ROOT, "streamlit_app", "pages")
UI = os.path.join(ROOT, "streamlit_app", "ui")


def _analysis():
    best = None
    for f in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        if d.get("declared_sport") == "badminton" and d.get("players"):
            best = d
    return best


def _src(path):
    with io.open(path, encoding="utf-8") as f:
        return f.read()


def _calls(src, marker):
    """Every complete `marker(...)` call in src, parentheses balanced across newlines."""
    out, at = [], src.find(marker)
    while at >= 0:
        i = at + len(marker) - 1
        depth, end = 0, None
        while i < len(src):
            if src[i] == "(":
                depth += 1
            elif src[i] == ")":
                depth -= 1
                if depth == 0:
                    end = i + 1
                    break
            i += 1
        out.append(src[at:end] if end else src[at:at + 200])
        at = src.find(marker, at + len(marker))
    return out


def _flat(path):
    """Source with runs of whitespace collapsed, so a phrase wrapped across two lines
    still matches. Asserting on wrapped prose otherwise tests the line width."""
    return re.sub(r"\s+", " ", _src(path))


def _cells():
    return [
        {"metric_name": "mean_court_speed_mps", "label": "Average Court Speed",
         "value": 2.206, "unit": "meters_per_second", "evidence_status": "MEASURED",
         "evidence_id": "ev_avg"},
        {"metric_name": "peak_court_speed_mps", "label": "Maximum Measured Speed",
         "value": 20.1151, "unit": "meters_per_second", "evidence_status": "MEASURED",
         "evidence_id": "ev_max"},
        {"metric_name": "cumulative_court_distance_m", "label": "Movement Distance",
         "value": 30.361, "unit": "meters", "evidence_status": "MEASURED",
         "evidence_id": "ev_dist"},
        {"metric_name": "coverage_fraction", "label": "Court Coverage",
         "value": 0.1111, "unit": "fraction", "evidence_status": "MEASURED",
         "evidence_id": "ev_cov"},
        {"metric_name": "racket_association_frames", "label": "Racket Availability",
         "value": None, "unit": "frames", "evidence_status": "UNAVAILABLE",
         "evidence_id": "ev_rk"},
    ]


# ==================================================== 1. reading form
def test_01_a_measured_value_is_rounded_for_reading():
    assert DS.display_value(_cells()[0]) == "2.21 m/s"
    assert DS.display_value(_cells()[2]) == "30.36 m"


def test_02_a_fraction_is_shown_as_a_percentage():
    """0.1111 and 11.11% are the same measurement; only one of them reads correctly."""
    assert DS.display_value(_cells()[3]) == "11.11%"


def test_03_the_exact_value_is_never_lost_only_relocated():
    c = _cells()[2]
    assert DS.exact_value(c) == EV.render_value(c["value"], "MEASURED", "meters")
    assert "30.361" in DS.exact_value(c)


def test_04_rounding_cannot_turn_an_unavailable_into_a_number():
    c = _cells()[4]
    assert DS.display_value(c) == "UNAVAILABLE"
    assert not DS.is_showable(c)


def test_05_display_never_emits_zero_for_a_missing_measurement():
    for status in ("UNAVAILABLE", "NOT_MEASURED", "NOT_VALIDATED", "AMBIGUOUS",
                   "REJECTED", "DATA_UNAVAILABLE"):
        out = DS.display_value({"value": None, "evidence_status": status,
                                "unit": "meters"})
        assert out == status
        assert out not in ("0", "0.0", "0.00 m", "", "-", "unknown")


def test_06_a_count_of_one_is_singular():
    assert DS.display_value({"value": 1, "unit": "count", "evidence_status": "MEASURED",
                             "metric_name": "track_fragments"}) == "1 fragment"


def test_07_the_three_absences_read_differently():
    """Wait, enable something, or stop asking - three answers, three sentences."""
    a = DS.empty_state("UNAVAILABLE")
    b = DS.empty_state("NOT_VALIDATED")
    c = DS.empty_state("AMBIGUOUS")
    assert a != b and b != c and a != c
    assert "not validated" in b.lower()


# ==================================================== 2. summary card
def test_08_the_summary_says_highest_measured_never_best():
    bundles = PPS.all_bundles(_analysis()) if _analysis() else []
    if not bundles:
        return
    s = DS.performance_summary(bundles)
    assert s["claim_wording"] == "HIGHEST MEASURED"
    # Scan the LABELS - what a reader sees as a claim - not `wording_rule`, which is the
    # sentence explaining why the claim is not made. A blanket scan flagged that.
    claims = " ".join(str(l.get("label")) for l in s["leaders"]).lower()
    for banned in ("best player", "better player", "worst", "superior"):
        assert banned not in claims, banned
    for lead in s["leaders"]:
        assert "highest measured" in lead["label"].lower()


def test_09_the_summary_explains_why_a_superlative_is_not_a_verdict():
    s = DS.performance_summary(PPS.all_bundles(_analysis()) if _analysis() else [])
    assert "judgement" in s["wording_rule"] or "never a player" in s["wording_rule"]


def test_10_a_metric_nobody_measured_produces_no_leader():
    s = DS.performance_summary([])
    for lead in s["leaders"]:
        assert lead["player"] is None
        assert lead["status"] == "DATA_UNAVAILABLE"


# ==================================================== 3. cards and drawer
def test_11_the_card_face_shows_no_evidence_ids():
    """A wall of hex teaches a reader to skip the panel, and a skipped panel audits
    nothing. The ids move into the drawer; they are not deleted."""
    src = _src(os.path.join(UI, "player_view.py"))
    face = src.split("def player_card")[1].split("def card_grid")[0]
    assert "evidence_id" not in face


def test_12_the_drawer_carries_the_full_audit_trail():
    src = _src(os.path.join(UI, "player_view.py"))
    drawer = src.split("def evidence_drawer")[1].split("def quality_note")[0]
    for field in ("Evidence ID", "Exact value", "Status", "Track", "Source frames",
                  "Source", "Validated"):
        assert field in drawer, field


def test_13_the_card_renders_status_for_every_face_metric():
    src = _src(os.path.join(UI, "player_view.py"))
    face = src.split("def player_card")[1].split("def card_grid")[0]
    assert "status_meta" in face and "evidence_status" in face


def test_14_the_raw_evidence_page_still_shows_every_id():
    src = _src(os.path.join(PAGES, "10_🔬_Advanced_Evidence.py"))
    assert "Evidence ID" in src and "exact_value" in src
    assert "developer" in src.lower()


# ==================================================== 4. charts
def test_15_a_chart_never_plots_a_non_measured_value():
    a = _analysis()
    if not a:
        return
    for s in PPS.all_chart_series(PPS.all_bundles(a)):
        for p in s["points"]:
            assert p["status"] in EV.VALUE_BEARING


def test_16_an_excluded_player_is_named_not_zeroed():
    bundles = PPS.all_bundles(_analysis()) if _analysis() else []
    if not bundles:
        return
    s = PPS.chart_series(bundles, "racket_availability")
    assert not s["points"]
    assert s["excluded"]
    assert "never plotted at zero" in s["exclusion_rule"]


def test_17_charts_are_interactive_with_hover_values():
    src = _src(os.path.join(UI, "interactive_charts.py"))
    assert "hovertemplate" in src
    assert "plotly_chart" in src


def test_18_every_chart_key_is_parameterised():
    """
    A fixed Streamlit key crashes the page the second time the same chart is drawn, and
    it is invisible until a reader opens the view that draws it twice. Two of these
    shipped and were only caught by driving the selectors.
    """
    src = _src(os.path.join(UI, "interactive_charts.py"))
    for line in src.splitlines():
        if "key=" not in line:
            continue
        # A key is safe when it varies: an f-string placeholder or a built string.
        assert ("{" in line or "+" in line or "key_suffix" in line), line.strip()


def test_19_metrics_with_different_units_are_never_grouped_on_one_axis():
    src = _src(os.path.join(UI, "interactive_charts.py"))
    assert "do not share a unit" in src


def test_20_the_chart_layer_computes_nothing():
    """Every plotted id must exist in the bundle the model also reads."""
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a)
    ids = {c["evidence_id"] for b in bundles for c in b["cells"].values()}
    for s in PPS.all_chart_series(bundles):
        for p in s["points"]:
            assert p["evidence_id"] in ids


# ==================================================== 5. timeline
def test_21_the_timeline_does_not_interpolate():
    flat = _flat(os.path.join(UI, "interactive_charts.py"))
    assert "connectgaps=False" in flat
    assert "invents motion that nothing observed" in flat


def test_22_a_timeline_with_no_samples_says_so():
    t = PPS.movement_timeline([], "x:track_1")
    assert t["status"] == "DATA_UNAVAILABLE"
    assert DS.empty_state(t["status"]) == "Not available from the current pipeline."


# ==================================================== 6. cache
def test_23_the_cache_key_contains_all_four_components():
    k = CS.cache_key(_analysis())
    for part in ("video_digest", "pipeline_version", "config_digest", "model_digest"):
        assert part in k["parts"], part


def test_24_an_unknown_component_is_recorded_not_dropped():
    """A key missing an input that can change the answer serves a stale result that
    looks exactly like a fresh one."""
    k = CS.cache_key(None)
    assert k["parts"]["video_digest"].startswith("UNKNOWN:")
    assert "video_digest" in k["unknown_components"]
    assert k["complete"] is False


def test_25_ui_interactions_never_invalidate_the_cache():
    for change in CS.INTERACTION_ONLY:
        assert CS.invalidates(change) is False, change


def test_26_the_four_key_components_do_invalidate():
    for change in ("video_digest", "pipeline_version", "config_digest", "model_digest"):
        assert CS.invalidates(change) is True, change


def test_27_the_key_is_deterministic():
    a = _analysis()
    assert CS.cache_key(a)["key"] == CS.cache_key(a)["key"]


def test_28_the_video_digest_comes_from_content_not_a_filename():
    a = _analysis()
    if not a:
        return
    d = CS.video_digest(a)
    assert not d.startswith("UNKNOWN:")
    assert len(d) >= 16 and all(ch in "0123456789abcdef" for ch in d)


# ==================================================== 7. identity
def test_29_identity_records_are_scoped_to_their_own_footage():
    """
    The outputs directory holds runs from several videos. Matching on the bare track
    suffix would put one match's jersey number on another match's player - the number is
    real, it was measured, and it belongs to someone else.
    """
    a = _analysis()
    if not a:
        return
    scoped = PS.identity_records(a)
    for rec in scoped:
        prefix = str(rec.get("scoped_track_id", "")).rsplit(":", 1)[0].lower()
        haystack = (str(a.get("session_id")) + str(a.get("video"))).lower()
        assert prefix in haystack


def test_30_an_unscoped_load_is_a_deliberately_different_call():
    assert isinstance(PS.identity_records(None), list)


def test_31_an_ambiguous_identity_is_never_given_a_number():
    src = _src(os.path.join(UI, "player_view.py"))
    assert "IDENTITY_AMBIGUOUS" in src
    assert "No name or number is invented" in src


def test_32_each_appearance_attribute_keeps_its_own_status():
    flat = _flat(os.path.join(UI, "player_view.py"))
    assert "never given a single shared status" in flat
    appearance = _src(os.path.join(UI, "player_view.py")).split(
        "_appearance_section")[-1]
    assert 'a.get("status")' in appearance


# ==================================================== 8. narration
def test_33_only_the_declared_model_is_used():
    v = LS.verify_instruct_model()
    assert v["identity"] == "Qwen2.5-1.5B-Instruct"


def test_34_the_prompt_leads_with_measurements_and_carries_no_ids():
    """
    Strengthened, not relaxed. Ids were first demoted to a PROVENANCE block labelled
    "do not quote"; the model quoted one anyway ("as measured by the dataset with the
    identifier ev_468a3bd16999") and its hex digits were then read as numeric claims.
    The block is gone, and reciting an id is now itself a refusable claim - the
    validator traces ids on its own, which never depended on the model carrying them.
    """
    src = _src(os.path.join(ROOT, "streamlit_app", "services", "llm_service.py"))
    assert "MEASUREMENTS:" in src
    assert "PROVENANCE (metadata, do not quote)" not in src
    assert "Evidence ids are deliberately absent" in src
    assert "spends the model's attention on tokens that carry no meaning" in src
    assert LS.forbidden_narration_hits("speed 2.10 m/s per ev_468a3bd16999")


def test_35_a_display_rounded_value_grounds():
    """The UI shows 30.36 m; the model must be able to say 30.36 m."""
    g = LS.ground_numbers("The player covered 30.36 meters.", _cells())
    assert g["ok"], g["ungrounded"]


def test_36_a_wrongly_rounded_value_does_not_ground():
    g = LS.ground_numbers("The player covered 30.3 meters.", _cells())
    assert not g["ok"]


def test_37_a_maximum_speed_quoted_as_an_average_is_rejected():
    """
    The live bug. Both are m/s, so no unit check can see it, and the number is real and
    present in the evidence - which is what makes the sentence convincing.
    """
    g = LS.ground_numbers("Player 2's average speed was measured at 20.12 m/s.",
                          _cells())
    assert not g["ok"]
    m = g["misattributed"][0]
    assert m["numeral"] == "20.12"
    assert "average speed" in m["named_metric"]
    assert "peak" in str(m["belongs_to"])


def test_38_the_mirror_error_is_also_rejected():
    g = LS.ground_numbers("The maximum speed was 2.21 m/s.", _cells())
    assert not g["ok"]


def test_39_correctly_attributed_metrics_pass():
    for text in ("Player 2's average speed was 2.21 m/s.",
                 "The maximum speed was 20.12 m/s.",
                 "Movement distance was 30.36 meters.",
                 "Court coverage was 11.11%."):
        assert LS.ground_numbers(text, _cells())["ok"], text


def test_40_the_grounding_rule_names_all_three_checks():
    rule = LS.ground_numbers("30.36 meters", _cells())["rule"]
    assert "unit" in rule and "METRIC" in rule


def test_41_unsupported_judgements_are_still_rejected():
    for text in ("Player 1 performed well.", "Player 2 is better.",
                 "Movement was consistent.", "The score was 21-19."):
        assert LS.forbidden_narration_hits(text), text


def test_42_a_plain_measurement_sentence_survives_every_gate():
    text = ("Track 3 recorded a movement distance of 30.36 m and an average speed of "
            "2.21 m/s.")
    assert not LS.forbidden_narration_hits(text)
    g = LS.ground_numbers(text, _cells())
    assert g["ok"], g["ungrounded"]
    # The 3 in "Track 3" is a name, exempted as an identifier rather than grounded.
    ident = [x for x in g["grounded"] if x.get("why") == "identifier, not a measurement"]
    assert [x["numeral"] for x in ident] == ["3"]


def test_43_the_llm_payload_is_the_same_evidence_the_ui_shows():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a)
    payload = DS.llm_summary(bundles)
    ids = {c["evidence_id"] for b in bundles for c in b["cells"].values()}
    for p in payload["players"]:
        for m in p["metrics"]:
            assert m["evidence_id"] in ids
            assert m["status"] in EV.VALUE_BEARING


def test_44_the_payload_lists_what_was_not_measured():
    a = _analysis()
    if not a:
        return
    payload = DS.llm_summary(PPS.all_bundles(a))
    for p in payload["players"]:
        assert "not_measured" in p
        for nm in p["not_measured"]:
            assert nm["status"] not in EV.VALUE_BEARING
    # A metric that is genuinely unavailable must land in not_measured, never in metrics.
    synthetic = [{"player_id": "p", "name": {"display": "Track 1"},
                  "cells": {"movement_distance": {
                      "metric_name": "m", "label": "Movement Distance", "value": None,
                      "unit": "meters", "evidence_status": "UNAVAILABLE",
                      "evidence_id": "e"}}}]
    out = DS.llm_summary(synthetic, ["movement_distance"])
    assert out["players"][0]["metrics"] == []
    assert out["players"][0]["not_measured"][0]["status"] == "UNAVAILABLE"


# ==================================================== 9. synchronisation
def test_45_the_player_page_and_match_page_read_the_same_bundles():
    a = _analysis()
    if not a:
        return
    records = PS.frame_records(a["session_id"])
    from_player = PPS.all_bundles(a, PS.identity_records(a))
    from_match = MAS.match_bundle(a, records, PS.identity_records(a))["players"]
    assert [b["bundle_digest"] for b in from_player] == \
           [b["bundle_digest"] for b in from_match]


def test_46_a_card_value_and_its_chart_point_are_the_same_number():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a)
    for key, _label, _u in PPS.CHART_METRICS:
        series = PPS.chart_series(bundles, key)
        for point in series["points"]:
            b = next(x for x in bundles
                     if (x.get("name") or {}).get("display") == point["player"])
            assert b["cells"][key]["value"] == point["value"]


def test_47_a_card_value_and_the_prompt_value_agree():
    a = _analysis()
    if not a:
        return
    bundles = PPS.all_bundles(a)
    payload = DS.llm_summary(bundles)
    for p, b in zip(payload["players"], bundles):
        for m in p["metrics"]:
            cell = next(c for c in b["cells"].values()
                        if c["evidence_id"] == m["evidence_id"])
            assert m["display"] == DS.display_value(cell)


# ==================================================== 10. pages
def test_48_no_page_computes_an_analytics_number():
    """Pages orchestrate. Arithmetic on a measurement belongs in a service."""
    # Counting rows or cells for a display badge is bookkeeping, not analytics. What is
    # forbidden is deriving a MEASUREMENT: dividing, averaging, or rescaling a value.
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py",
                 "10_🔬_Advanced_Evidence.py"):
        src = _src(os.path.join(PAGES, page))
        for forbidden in ("/ len(", "* 100", "mean(", "np.", "statistics."):
            assert forbidden not in src, f"{page}: {forbidden}"


def test_49_the_pages_use_the_display_rule_not_their_own_formatting():
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py"):
        src = _src(os.path.join(PAGES, page))
        # Extract each COMPLETE `.metric(...)` call by balancing parentheses. A wrapped
        # call puts the formatter on the next line, and both a per-line scan and a
        # regex line-split reported a compliant call as a violation - the check has to
        # see the whole call or it is testing the line width.
        for call in _calls(src, ".metric("):
            if "render" in call or "display_value" in call:
                continue
            # A count of cells or statuses is display bookkeeping and may be formatted
            # inline; a measurement may not.
            assert ("summary[" in call or "len(" in call or "counts" in call), \
                f"{page}: {' '.join(call.split())[:90]}"


def test_50_every_required_capability_still_exists():
    """
    The page moved from a view-selector layout to a report layout by request. The
    CAPABILITIES are asserted rather than the old widget labels: overview, comparison,
    movement timeline and evidence all still have to be reachable, and each was checked
    to still be present after the redesign rather than assumed.
    """
    src = _src(os.path.join(PAGES, "04_📊_Movement_Analysis.py"))
    for capability in ("Player Overview", "Player Comparison", "Movement Timeline",
                       "Advanced Evidence", "Performance Metrics"):
        assert capability in src, capability
    assert "movement_timeline(" in src
    for control in ("Player", "Metric"):
        assert f'"{control}"' in src, control


def test_51_every_required_match_section_exists():
    """Tabs became report sections; every section still has to be there."""
    src = _src(os.path.join(PAGES, "09_📈_Match_Insights.py"))
    for section in ("Match Overview", "Player Movement Summary", "Court Activity",
                    "Rally Analysis", "Shot Analysis", "Match Insights",
                    "Advanced Evidence"):
        assert section in src, section


def test_52_the_match_page_shows_the_unobservable_as_unavailable():
    """
    Naming what cannot be seen is part of the report. A match dashboard that simply
    lacks a score reads as one that has not finished loading.
    """
    src = _src(os.path.join(PAGES, "09_📈_Match_Insights.py"))
    assert "NOT_OBSERVED" in src
    assert "never zero" in src
    assert "What this system does not measure" in src


# ==================================================== 11. negative control
def test_53_a_football_declaration_produces_no_measured_badminton_metric():
    ctl = os.path.join(ROOT, "PRODUCTION_FULL_STACK_NEGATIVE_CONTROL.json")
    if not os.path.isfile(ctl):
        return
    with io.open(ctl, encoding="utf-8") as f:
        doc = json.load(f)
    assert doc.get("validated_records_found") == 0


def test_54_an_empty_analysis_renders_no_numbers_at_all():
    empty = {"session_id": "empty", "frames": 0, "declared_sport": "badminton",
             "players": []}
    assert PPS.all_bundles(empty) == []
    s = DS.performance_summary([])
    assert all(l["player"] is None for l in s["leaders"])
    ov = MAS.overview(empty, [])
    for name in MAS.NOT_OBSERVED:
        assert ov["cells"][name]["value"] is None


def test_55_nothing_in_the_reading_layer_is_validated():
    a = _analysis()
    if not a:
        return
    for b in PPS.all_bundles(a):
        for c in b["cells"].values():
            assert c["evidence_status"] != "VALIDATED"


# ==================================================== 12. service shapes the pages assume
def test_56_shot_distribution_is_a_list_of_predicted_counts():
    """
    The page read this as a dict with a `rows` key. That only worked while the list was
    empty and `or {}` swallowed it, so the bug was invisible until a clip produced a
    shot candidate. A page must take its shape from the service, not from memory.
    """
    from streamlit_app.services import analytics_service as AS
    out = AS.shot_distribution([{"predicted_label": "SMASH"},
                                {"predicted_label": "SMASH"},
                                {"predicted_label": "CLEAR"}])
    assert isinstance(out, list)
    assert out[0]["label"] == "SMASH" and out[0]["predicted_count"] == 2
    assert out[0]["evidence_status"] == "NOT_VALIDATED"
    assert "rows" not in str(out)


def test_57_rally_durations_returns_points_not_durations():
    d = MAS.rally_durations([])
    assert "points" in d and "durations" not in d
    assert d["status"] == "DATA_UNAVAILABLE"


def test_58_the_match_page_uses_those_exact_keys():
    src = _src(os.path.join(PAGES, "09_📈_Match_Insights.py"))
    assert "predicted_count" in src
    assert 'durations.get("points")' in src
    for invented in ('dist.get("rows")', 'durations["durations"]', 'r.get("count")'):
        assert invented not in src, invented


def test_59_shot_bars_are_labelled_as_predictions_not_shots():
    """A bar chart of classifier output is a count of predictions. Saying otherwise
    turns an unvalidated model's guesses into events that happened."""
    src = _src(os.path.join(PAGES, "09_📈_Match_Insights.py"))
    assert "counts of PREDICTIONS, not counts of shots" in src


def test_60_identity_loading_lives_in_a_module_of_its_own():
    """
    Adding a function to an already-imported module is invisible to a running Streamlit
    server, because it re-runs the page script but does not re-import services. The
    loader moved to a new module so a running dashboard picks it up without a restart
    that would discard the operator's uploaded video.
    """
    from streamlit_app.services import identity_service as IDS
    assert hasattr(IDS, "identity_records")
    for page in ("04_📊_Movement_Analysis.py", "09_📈_Match_Insights.py",
                 "10_🔬_Advanced_Evidence.py"):
        src = _src(os.path.join(PAGES, page))
        assert "identity_service" in src, page
        assert "PS.identity_records" not in src, page


def test_61_the_pipeline_alias_still_answers_identically():
    a = _analysis()
    from streamlit_app.services import identity_service as IDS
    assert PS.identity_records(a) == IDS.identity_records(a)


# ==================================================== 13. recovering an analysis
def test_62_completed_analyses_can_be_listed_from_disk():
    """
    Restarting the server discarded the loaded analysis, and the only way back was to
    re-run inference over the video - while the finished result sat in outputs/analysis/
    the whole time.
    """
    rows = PS.list_analyses()
    assert isinstance(rows, list)
    for r in rows:
        assert r["session_id"] and os.path.isfile(r["path"])
        assert "declared_sport" in r and "players" in r


def test_63_listing_is_newest_first():
    rows = PS.list_analyses()
    times = [r["mtime"] for r in rows]
    assert times == sorted(times, reverse=True)


def test_64_loading_returns_the_stored_result_unchanged():
    """No inference re-run, no metric recomputed: the JSON the run wrote, statuses and
    all. A 'reload' that recomputed would quietly answer a different question."""
    rows = PS.list_analyses()
    if not rows:
        return
    loaded = PS.load_analysis(rows[0]["session_id"])
    with io.open(rows[0]["path"], encoding="utf-8") as f:
        on_disk = json.load(f)
    assert loaded == on_disk


def test_65_an_unknown_session_id_returns_none_not_a_guess():
    assert PS.load_analysis("no_such_session_id") is None


def test_66_the_sidebar_offers_the_loader_and_says_it_recomputes_nothing():
    src = _src(os.path.join(ROOT, "streamlit_app", "app.py"))
    assert "Load a previous analysis" in src
    assert "No inference is re-run" in src
    assert "PS.load_analysis(" in src


def test_67_every_service_attribute_the_app_uses_exists():
    """
    Three separate crashes came from a page calling a function that existed on disk but
    not in the running process. This checks the on-disk half of that: an attribute the
    app references but no module defines is a crash waiting for the right click.
    """
    import ast as _ast
    import importlib
    missing = []
    for path in sorted(glob.glob(os.path.join(ROOT, "streamlit_app", "**", "*.py"),
                                 recursive=True)):
        tree = _ast.parse(_src(path))
        alias = {}
        for node in _ast.walk(tree):
            if isinstance(node, _ast.ImportFrom) and node.module and (
                    "streamlit_app" in node.module or node.module.startswith("src")):
                for n in node.names:
                    alias[n.asname or n.name] = f"{node.module}.{n.name}"
        for node in _ast.walk(tree):
            if (isinstance(node, _ast.Attribute)
                    and isinstance(node.value, _ast.Name)
                    and node.value.id in alias):
                mod = importlib.import_module(alias[node.value.id])
                if not hasattr(mod, node.attr):
                    missing.append(f"{os.path.basename(path)}: "
                                   f"{node.value.id}.{node.attr}")
    assert not missing, missing


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "interactive_dashboard")
