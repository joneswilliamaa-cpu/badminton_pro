"""
The badminton court heatmap: real geometry, the whole court, and nothing invented on it.

THE FAILURE THIS REPLACES
    A generic `density_heatmap` whose axes were computed from the observations. Four
    positions in one corner filled the frame; the court was invisible; there was no net,
    no service line and no way to tell where on a badminton court any of it happened. A
    reader could not misread it, because there was nothing to read.

WHAT A COURT CHART CAN GET WRONG INSTEAD
    Three things, and each is worse than the chart it replaces because it looks
    authoritative:
      · cropping to the data, so the scale silently changes between players;
      · smoothing or padding the density, so sparse tracking looks like thorough
        coverage;
      · clamping off-court positions onto the boundary, which invents a position the
        tracker never reported.

    Every one of those is asserted against here.

Additive. No existing test or assertion is modified.
"""
from __future__ import annotations

import glob
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from streamlit_app.services import pipeline_service as PS                  # noqa: E402
from streamlit_app.services import player_performance_service as PPS       # noqa: E402
from streamlit_app.services import report_service as RS                    # noqa: E402
from streamlit_app.services import visual_descriptor as VD                 # noqa: E402
from streamlit_app.ui import badminton_court as BC                         # noqa: E402
from streamlit_app.ui import interactive_charts as IC                      # noqa: E402

UI = os.path.join(ROOT, "streamlit_app", "ui")
COURT_MODULE = os.path.join(UI, "badminton_court.py")


def _src(path):
    with io.open(path, encoding="utf-8") as handle:
        return handle.read()


def _analysis():
    best = None
    for path in sorted(glob.glob(os.path.join(ROOT, "outputs", "analysis", "*.json"))):
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        if data.get("declared_sport") == "badminton" and data.get("players"):
            best = data
    return best


def _real_court():
    analysis = _analysis()
    if not analysis:
        return None, None
    frames = PS.frame_records(analysis["session_id"])
    bundles = PPS.all_bundles(analysis)
    return analysis, RS.court_points(frames, bundles)


def _points(*pairs, player="Track 1"):
    return [{"player": player, "x": x, "y": y, "timestamp": i * 0.1}
            for i, (x, y) in enumerate(pairs)]


def _shapes(figure):
    return list(figure.layout.shapes or [])


def _lines(figure):
    return [s for s in _shapes(figure) if s.type == "line"]


def _has_line(figure, *, x=None, y=None, tol=0.01):
    """A line at a given constant x (vertical) or y (horizontal)."""
    for shape in _lines(figure):
        if x is not None and abs(shape.x0 - x) < tol and abs(shape.x1 - x) < tol:
            return True
        if y is not None and abs(shape.y0 - y) < tol and abs(shape.y1 - y) < tol:
            return True
    return False


# ==================================================== 1. geometry
def test_01_the_court_is_the_official_size():
    geometry = BC.get_court_geometry()
    assert round(geometry["width"], 2) == 6.10
    assert round(geometry["length"], 2) == 13.40


def test_02_the_net_is_at_the_middle_of_the_court():
    assert round(BC.get_court_geometry()["net_y"], 2) == 6.70


def test_03_the_singles_court_is_the_official_width():
    assert BC.SINGLES_WIDTH == 5.18
    geometry = BC.get_court_geometry()
    assert round(geometry["singles_left"], 2) == 0.46
    assert round(geometry["singles_right"], 2) == 5.64


def test_04_the_service_lines_are_derived_from_the_official_distances():
    geometry = BC.get_court_geometry()
    assert round(geometry["short_service_near"], 2) == 4.72
    assert round(geometry["short_service_far"], 2) == 8.68
    assert round(geometry["long_service_near"], 2) == 0.76
    assert round(geometry["long_service_far"], 2) == 12.64


def test_05_the_court_size_is_imported_from_the_analytics_not_restated():
    """
    A chart that declared its own 6.10 and 13.40 would keep drawing a court after the
    pipeline changed its mapping, and the positions would land in the wrong places on a
    picture that still looked correct.
    """
    assert BC.COURT_WIDTH == float(VD.COURT_WIDTH_M)
    assert BC.COURT_LENGTH == float(VD.COURT_LENGTH_M)
    src = _src(COURT_MODULE)
    assert "VD.COURT_WIDTH_M" in src and "VD.COURT_LENGTH_M" in src
    assert "COURT_WIDTH = 6.1" not in src and "COURT_LENGTH = 13.4" not in src


def test_06_every_derived_position_follows_from_the_constants():
    """One change to the court must not leave a stale line behind."""
    geometry = BC.get_court_geometry()
    assert geometry["net_y"] == BC.COURT_LENGTH / 2.0
    assert geometry["centre_x"] == BC.COURT_WIDTH / 2.0
    assert geometry["side_alley"] == (BC.COURT_WIDTH - BC.SINGLES_WIDTH) / 2.0
    assert geometry["short_service_near"] == geometry["net_y"] - BC.SHORT_SERVICE_FROM_NET
    assert geometry["long_service_far"] == (BC.COURT_LENGTH
                                            - BC.DOUBLES_LONG_SERVICE_FROM_BASELINE)


def test_07_the_geometry_lives_in_one_module():
    """`Do not duplicate court geometry across multiple files.`"""
    for name in ("interactive_charts.py",):
        src = _src(os.path.join(UI, name))
        assert "5.18" not in src, name
        assert "1.98" not in src, name
        assert "0.76" not in src, name


# ==================================================== 2. the lines are drawn
def test_08_the_figure_carries_the_outer_boundary():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    rects = [s for s in _shapes(figure) if s.type == "rect"]
    assert any(abs(r.x1 - BC.COURT_WIDTH) < .01 and abs(r.y1 - BC.COURT_LENGTH) < .01
               for r in rects), "the doubles boundary must be drawn"


def test_09_the_singles_sidelines_are_drawn():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    assert _has_line(figure, x=BC.SIDE_ALLEY)
    assert _has_line(figure, x=BC.COURT_WIDTH - BC.SIDE_ALLEY)


def test_10_the_net_is_drawn_and_labelled():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    assert _has_line(figure, y=BC.NET_Y)
    net = [s for s in _lines(figure) if abs(s.y0 - BC.NET_Y) < .01][0]
    assert net.line.width >= 3, "the net must be visually obvious"
    assert any("NET" in (a.text or "") for a in figure.layout.annotations)


def test_11_the_service_lines_are_drawn():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    for y in (BC.SHORT_SERVICE_NEAR, BC.SHORT_SERVICE_FAR,
              BC.LONG_SERVICE_NEAR, BC.LONG_SERVICE_FAR):
        assert _has_line(figure, y=y), y


def test_12_the_centre_lines_are_drawn_on_both_halves():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    centres = [s for s in _lines(figure)
               if abs(s.x0 - BC.CENTRE_X) < .01 and abs(s.x1 - BC.CENTRE_X) < .01]
    assert len(centres) >= 2
    assert any(s.y0 == 0 for s in centres)
    assert any(abs(s.y1 - BC.COURT_LENGTH) < .01 for s in centres)


def test_13_the_court_lines_are_drawn_above_the_density():
    """The heatmap must never hide the net or the court lines."""
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    for shape in _lines(figure):
        assert shape.layer == "above", shape


def test_14_the_background_is_drawn_below_everything():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    below = [s for s in _shapes(figure) if s.layer == "below"]
    assert below, "the court surface must sit under the density"
    assert below[0].fillcolor == BC.COURT_FILL


# ==================================================== 3. the whole court, always
def test_15_the_axes_are_pinned_to_the_court():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    assert tuple(figure.layout.xaxis.range) == (0, BC.COURT_WIDTH)
    assert tuple(figure.layout.yaxis.range) == (0, BC.COURT_LENGTH)


def test_16_a_player_in_one_corner_still_sees_the_whole_court():
    """
    The mandatory case from the brief: positions between 9 m and 13 m must still be
    drawn on a court showing 0 m to 13.40 m.
    """
    corner = _points((5.0, 9.2), (5.1, 11.0), (5.2, 12.8))
    figure = BC.create_court_heatmap(corner)
    assert tuple(figure.layout.yaxis.range) == (0, BC.COURT_LENGTH)
    assert tuple(figure.layout.xaxis.range) == (0, BC.COURT_WIDTH)


def test_17_the_court_keeps_its_real_proportions():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    assert figure.layout.yaxis.scaleanchor == "x"
    assert figure.layout.yaxis.scaleratio == 1


def test_18_the_axes_are_not_zoomable_into_a_different_court():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)))
    assert figure.layout.xaxis.fixedrange is True
    assert figure.layout.yaxis.fixedrange is True


# ==================================================== 4. the density
def test_19_the_bins_span_the_court_not_the_data():
    figure = BC.create_court_heatmap(_points((5.0, 9.2), (5.1, 11.0)))
    heat = figure.data[0]
    assert heat.xbins.start == 0 and abs(heat.xbins.end - BC.COURT_WIDTH) < .001
    assert heat.ybins.start == 0 and abs(heat.ybins.end - BC.COURT_LENGTH) < .001


def test_20_plotly_is_not_allowed_to_choose_the_bins():
    heat = BC.create_court_heatmap(_points((3.0, 3.0))).data[0]
    assert heat.autobinx is False
    assert heat.autobiny is False


def test_21_a_bin_never_extends_past_the_court():
    heat = BC.create_court_heatmap(_points((3.0, 3.0))).data[0]
    assert heat.xbins.end <= BC.COURT_WIDTH + 1e-9
    assert heat.ybins.end <= BC.COURT_LENGTH + 1e-9
    assert heat.xbins.size <= BC.COURT_WIDTH
    assert heat.ybins.size <= BC.COURT_LENGTH


def test_22_an_empty_bin_is_transparent_not_a_block_of_colour():
    """A filled zero bin reads as a measurement of none, rather than as no measurement."""
    assert BC.DENSITY_SCALE[0][0] == 0.0
    assert BC.DENSITY_SCALE[0][1].endswith("0.00)")


def test_23_the_density_layer_smooths_nothing():
    # The module docstring promises this in prose; the CODE has to keep the promise.
    code = _src(COURT_MODULE).split('"""', 2)[2].lower()
    for forbidden in ("gaussian", "smooth(", "kde", "interpolat", "zsmooth"):
        assert forbidden not in code, forbidden


def test_24_the_colour_legend_names_what_it_counts():
    assert "Tracked" in BC.COLORBAR_TITLE and "positions" in BC.COLORBAR_TITLE
    for claim in ("performance", "dominance", "control", "activity level"):
        assert claim not in BC.COLORBAR_TITLE.lower(), claim


def test_25_the_hover_uses_public_wording_only():
    for wanted in ("Court position", "Width", "Length", "Observed samples"):
        assert wanted in BC.HOVER, wanted
    for internal in ("evidence_id", "tracking_quality", "metric_name", "card_key"):
        assert internal not in BC.HOVER, internal


# ==================================================== 5. off-court positions
def test_26_positions_outside_the_court_are_counted_not_moved():
    """
    Clamping an off-court sample onto the boundary invents a position the tracker never
    reported, and it lands exactly where a real one would.
    """
    mixed = _points((3.0, 3.0), (6.9, 15.9), (-0.1, 2.0))
    split = BC.split_on_court(mixed)
    assert split["total"] == 3 and split["off_court"] == 2
    assert len(split["inside"]) == 1
    assert split["inside"][0]["x"] == 3.0
    for point in split["outside"]:
        assert point in mixed, "an excluded point must be untouched"


def test_27_the_off_court_count_is_stated_to_the_reader():
    note = BC.off_court_note(BC.split_on_court(_points((3.0, 3.0), (6.9, 15.9))))
    assert note and "1 of 2" in note
    assert "not plotted" in note


def test_28_nothing_is_said_when_every_position_is_on_court():
    assert BC.off_court_note(BC.split_on_court(_points((3.0, 3.0)))) is None


def test_29_the_real_analysis_has_off_court_positions_and_they_are_reported():
    """
    This is not hypothetical: the stored run has positions at x=6.92 and y=15.90 on a
    6.10 x 13.40 court. Pinning the view to the court necessarily leaves them out, so
    the count has to be visible.
    """
    analysis, court = _real_court()
    if not analysis or not court.get("points"):
        return
    split = BC.split_on_court(court["points"])
    if not split["off_court"]:
        return
    note = BC.off_court_note(split)
    assert note and str(split["off_court"]) in note
    assert str(split["total"]) in note


# ==================================================== 6. empty and missing
def test_30_no_positions_draws_no_density():
    figure = BC.create_court_heatmap([])
    assert len(figure.data) == 0, "an empty court must not carry an all-zero heatmap"
    assert _lines(figure), "the court itself is still drawn"


def test_31_the_empty_message_states_the_absence_without_a_zero():
    assert "No valid court positions" in BC.EMPTY_MESSAGE
    assert "not a measurement of zero" in BC.EMPTY_DETAIL
    assert "0" not in BC.EMPTY_MESSAGE


def test_32_the_chart_layer_says_so_rather_than_drawing_an_empty_grid():
    src = _src(os.path.join(UI, "interactive_charts.py"))
    block = src.split("def court_heatmap(")[1].split("def court_scatter(")[0]
    assert "Court positions are not available for this video." in block
    assert "BC.EMPTY_DETAIL" in block


def test_33_the_caption_explains_what_an_empty_area_means():
    assert "no tracked positions were recorded" in BC.DENSITY_CAPTION.lower()
    for wrong in ("avoided", "never went", "performed poorly"):
        assert wrong not in BC.DENSITY_CAPTION.lower(), wrong


# ==================================================== 7. labels and titles
def test_34_the_title_names_the_chart():
    assert BC.chart_title("Court Movement Heatmap") == "Court Movement Heatmap"


def test_35_a_player_label_is_prefixed_when_one_exists():
    assert BC.chart_title("Court Movement Heatmap", "Track 1") == \
        "Track 1 — Court Movement Heatmap"
    assert BC.chart_title("Court Movement Heatmap", "Yellow Shirt Player") == \
        "Yellow Shirt Player — Court Movement Heatmap"


def test_36_an_absent_label_does_not_leave_a_dangling_dash():
    for label in (None, "", "   "):
        assert BC.chart_title("Court Movement Heatmap", label) == \
            "Court Movement Heatmap"


def test_37_the_court_module_invents_no_identity():
    src = _src(COURT_MODULE)
    for claim in ("real name", "person", "identity"):
        assert claim not in src.lower().replace("identity mapping", ""), claim


# ==================================================== 8. optional markers
def test_38_markers_are_off_by_default():
    """The density is the primary reading; markers would obscure its sparseness."""
    figure = BC.create_court_heatmap(_points((3.0, 3.0), (3.1, 3.2)))
    assert [t.type for t in figure.data] == ["histogram2d"]


def test_39_markers_when_asked_for_are_faint():
    figure = BC.create_court_heatmap(_points((3.0, 3.0)), show_points=True)
    scatter = [t for t in figure.data if t.type == "scatter"]
    assert scatter
    assert scatter[0].marker.opacity <= 0.35


def test_40_the_per_player_view_colours_by_player_on_the_same_court():
    points = _points((3.0, 3.0), player="Track 1") + _points((4.0, 9.0),
                                                             player="Track 2")
    figure = BC.create_court_scatter(points)
    assert {t.name for t in figure.data} == {"Track 1", "Track 2"}
    assert tuple(figure.layout.yaxis.range) == (0, BC.COURT_LENGTH)
    assert _has_line(figure, y=BC.NET_Y), "the scatter view is a court too"


# ==================================================== 9. filtering and isolation
def test_41_only_the_supplied_positions_are_plotted():
    """
    The chart plots what it is given; it never reaches for more.

    Asserted against what the module CALLS, not what its prose mentions: a comment
    explaining where the caller's points came from is documentation, not a dependency.
    """
    import ast as _ast
    called = set()
    for node in _ast.walk(_ast.parse(_src(COURT_MODULE))):
        if isinstance(node, _ast.Call):
            target = node.func
            name = getattr(target, "id", None) or getattr(target, "attr", None)
            if name:
                called.add(name)
    for reach in ("frame_records", "all_bundles", "load_analysis", "court_points"):
        assert reach not in called, reach


def test_42_an_individual_player_selection_carries_only_that_player():
    analysis, court = _real_court()
    if not analysis or not court.get("points"):
        return
    frames = PS.frame_records(analysis["session_id"])
    bundles = PPS.all_bundles(analysis)
    one = RS.court_points(frames, [bundles[0]])
    assert {p["player"] for p in one["points"]} <= {RS.player_name(bundles[0])}


def test_43_positions_from_another_video_never_reach_the_court():
    """
    `court_points` is fed the frames of ONE analysis. The chart adds nothing to that
    set, so cross-video isolation is a property of the call, and this asserts the chart
    cannot widen it.
    """
    analysis, court = _real_court()
    if not analysis:
        return
    frames = PS.frame_records(analysis["session_id"])
    bundles = PPS.all_bundles(analysis)
    expected = {RS.player_name(b) for b in bundles}
    plotted = {p["player"] for p in RS.court_points(frames, bundles)["points"]}
    assert plotted <= expected, plotted - expected
    assert plotted, "the stored run does have plottable positions"


# ==================================================== 10. nothing else changed
def test_44_the_court_module_computes_no_analytic():
    src = _src(COURT_MODULE)
    for forbidden in ("mean(", "sum(", "np.", "statistics.", "/ len("):
        assert forbidden not in src, forbidden


def test_45_the_court_module_touches_no_pipeline():
    src = _src(COURT_MODULE)
    for forbidden in ("from src.components", "import torch", "cv2.", "YOLO(",
                      "RFDETR("):
        assert forbidden not in src, forbidden


def test_46_the_positions_plotted_are_the_services_own():
    analysis, court = _real_court()
    if not analysis or not court.get("points"):
        return
    split = BC.split_on_court(court["points"])
    for point in split["inside"]:
        assert point in court["points"], "a plotted point must be an original one"


def test_47_the_evidence_values_are_untouched_by_drawing_a_court():
    """A regression guard: rendering must not mutate the bundles it was handed."""
    analysis, court = _real_court()
    if not analysis:
        return
    frames = PS.frame_records(analysis["session_id"])
    bundles = PPS.all_bundles(analysis)
    before = json.dumps([b.get("cells") for b in bundles], sort_keys=True, default=str)
    BC.create_court_heatmap(BC.split_on_court(
        RS.court_points(frames, bundles)["points"])["inside"])
    after = json.dumps([b.get("cells") for b in bundles], sort_keys=True, default=str)
    assert before == after


def test_48_the_chart_wrapper_still_exposes_the_same_entry_points():
    """Both dashboards call these; the redesign must not move them."""
    for name in ("court_heatmap", "court_scatter", "bar", "timeline", "status_donut"):
        assert hasattr(IC, name), name


def test_49_the_quality_language_is_not_reinvented_on_the_chart():
    src = _src(COURT_MODULE)
    for grade in ("HIGH QUALITY", "MEDIUM QUALITY", "LOW QUALITY", "VALIDATED"):
        assert grade not in src, grade


def test_50_a_measured_zero_is_not_the_same_as_no_positions():
    """An empty court and a court with a measured zero are different states."""
    assert BC.split_on_court([])["total"] == 0
    assert BC.split_on_court(_points((0.0, 0.0)))["total"] == 1
    assert BC.on_court({"x": 0.0, "y": 0.0}) is True


if __name__ == "__main__":
    from src.tests._runner import main
    main(dict(globals()), "badminton_court")
