"""
Singles, doubles, and what each one permits the dashboard to say.

THE FAILURE THIS WHOLE MODULE EXISTS TO CATCH
    "PLAYER_01: 6 contacts" on doubles footage. Two people share that half, so the number
    is two people's work presented as one person's - and nothing on the page looks wrong.
    It is a correct count under an incorrect noun, which is the hardest kind of error to
    notice and the easiest to act on.

DRIVEN ON REAL FOOTAGE OF BOTH FORMATS
    Four stored analyses measure as DOUBLES and several as SINGLES, so every assertion
    below runs against footage the pipeline actually produced. Nothing is synthesised: a
    fabricated doubles result would prove that the presentation layer can be fooled, not
    that the detector works.

WHY SINGLES IS ASSERTED AS LOUDLY AS DOUBLES
    The brief says singles must not change. A format switch that hedges everything is as
    wrong as one that hedges nothing - it just fails in the direction that looks careful.
    Every doubles test here has a singles counterpart that requires the person-level
    vocabulary to survive.
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from streamlit_app.services import contact_stroke_service as CSS
from streamlit_app.services import match_format_service as MF
from streamlit_app.services import match_report_service as MR
from streamlit_app.services import pipeline_service as PS
from streamlit_app.services.ai_coach import event_facts as EF

_PASSED = []
_FAILED = []

VIEWS = os.path.join(HERE, "streamlit_app", "dashboard", "views")
# Pages the brief requires the notice on.
WARNED_PAGES = ("overview.py", "players.py", "performance.py", "contact_stroke.py",
                "reports.py")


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


_CACHE = {}


def _analysed(want):
    """A real stored analysis whose measured format is `want`, with events."""
    key = "fmt_%s" % want
    if key in _CACHE:
        return _CACHE[key]
    bundle = CSS.load_models()
    found = None
    for row in PS.list_analyses():
        session = row["session_id"]
        analysis = PS.load_analysis(session)
        frames = PS.frame_records(session) if analysis else []
        if not frames:
            continue
        try:
            result = CSS.analyse(bundle, frames, analysis, {})
        except Exception:                                        # noqa: BLE001
            continue
        if not result.get("events"):
            continue
        if MF.format_of(result)["format"] == want:
            found = {"session": session, "analysis": analysis, "result": result}
            break
    _CACHE[key] = found
    return found


def _src(name):
    with io.open(os.path.join(VIEWS, name), encoding="utf-8") as handle:
        return handle.read()


# ------------------------------------------------------------ 1-2 detection
@check("test_01_the_format_is_measured_and_never_defaulted")
def _t01():
    """
    SINGLES requires positive evidence. It used to be whatever was returned when doubles
    was not proven: one stored clip resolved 85 frames of which NOT ONE held a
    one-per-half or two-per-half shape, and it was reported SINGLES.
    """
    assert CSS.SINGLES_FRAME_SHARE > CSS.DOUBLES_FRAME_SHARE, (
        "singles must need MORE evidence than doubles; the two errors are not symmetric")
    for want in (MF.SINGLES, MF.DOUBLES):
        found = _analysed(want)
        assert found, "no stored analysis measures as %s" % want
        measured = MF.format_of(found["result"])["measured"]
        assert measured["state"], want
        assert measured["resolvable_frames"], want

    # BEHAVIOUR, not just the constants. Asserting the two thresholds' order passes with
    # the evidence requirement deleted, because the constant is still there and unused.
    # Driven through the real detector on footage that resolves frames but establishes
    # neither shape - the case that used to come back SINGLES.
    class _FlatCourt:
        """Every foot lands in-court on the top half: resolvable, but never a shape."""
        net_y = 0.5

        def to_court(self, *_args):
            return (0.5, 0.2)

    # `_feet` falls back to the bbox when it has no ankle keypoints, which is the
    # smallest valid pose row for this purpose. Anything less resolves zero frames and the
    # test would assert nothing - the first version of this block did exactly that.
    poses = {index: [{"bbox": [10.0, 10.0, 20.0, 40.0]}] for index in range(40)}
    measured = CSS.discipline(_FlatCourt(), poses)
    assert measured["resolvable_frames"] > 0, measured
    assert measured["state"] == CSS.DISCIPLINE_UNKNOWN, (
        "footage that establishes neither one-per-half nor two-per-half was reported "
        "%r; singles must require positive evidence" % measured["state"])


@check("test_02_an_undetermined_format_is_not_reported_as_singles")
def _t02():
    """Fails closed: unknown is treated exactly like doubles, never like singles."""
    fmt = MF.format_of({"discipline": {"state": "DISCIPLINE_UNKNOWN"}})
    assert fmt["format"] == MF.UNKNOWN_FORMAT
    assert fmt["person_level_valid"] is False
    assert fmt["aggregation_level"] == MF.COURT_HALF
    # a missing discipline block is also not singles
    for empty in ({}, None, {"discipline": {}}):
        assert MF.format_of(empty)["person_level_valid"] is False, empty


# ------------------------------------------------------------ 3-4 singles unchanged
@check("test_03_singles_player_statistics")
def _t03():
    found = _analysed(MF.SINGLES)
    if not found:
        return
    fmt = MF.format_of(found["result"])
    assert fmt["format"] == MF.SINGLES
    assert fmt["aggregation_level"] == MF.PERSON
    assert fmt["person_level_valid"] is True
    assert fmt["warning_body"] is None, "singles must show no doubles limitation"
    assert fmt["section_title"] == "Player performance"

    block = CSS.player_performance(found["result"])
    for row in block["players"]:
        # the existing court-side reference is kept verbatim on singles
        assert MF.label_for(row["player_id"], fmt) == row["player_id"]
    assert "HALF" not in json.dumps(block["players"])


@check("test_04_singles_identity_note_still_speaks_of_a_player")
def _t04():
    found = _analysed(MF.SINGLES)
    if not found:
        return
    note = CSS.player_performance(found["result"])["identity_note"]
    assert "is the player on the far" in note, note


# ------------------------------------------------------------ 5-7 doubles halves
@check("test_05_doubles_half_statistics")
def _t05():
    found = _analysed(MF.DOUBLES)
    assert found, "no stored analysis measures as DOUBLES"
    fmt = MF.format_of(found["result"])
    assert fmt["aggregation_level"] == MF.COURT_HALF
    assert fmt["person_level_valid"] is False
    assert fmt["section_title"] == "Doubles court-half performance"

    block = CSS.player_performance(found["result"])
    labels = [MF.label_for(r["player_id"], fmt) for r in block["players"]]
    assert labels, "doubles footage produced no half totals"
    for label in labels:
        assert "HALF" in label, label
        # and the raw side token travels with it, so the half is identifiable
        assert ("top" in label) or ("bottom" in label), label


@check("test_06_doubles_no_person_claim")
def _t06():
    """
    No per-person total is fabricated, in EITHER direction: the counts are not split
    into two invented halves-of-a-half, and they are not presented as one person's.
    """
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    fmt = MF.format_of(found["result"])
    block = CSS.player_performance(found["result"])
    described = MF.describe_rows(block["players"], fmt)
    for row, original in zip(described, block["players"]):
        assert row["is_person"] is False, row
        assert row["aggregation_level"] == MF.COURT_HALF
        # THE NUMBERS ARE UNTOUCHED. Re-attributing them would be the invention.
        assert row["contacts"] == original["contacts"]
        assert row["display_label"] != row["player_id"]
    note = block["identity_note"]
    assert "is the player on the far" not in note, (
        "the identity note still calls a doubles half one person: %s" % note)
    assert "HALF" in note, note


@check("test_07_doubles_warning_is_the_briefs_wording")
def _t07():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    fmt = MF.format_of(found["result"])
    assert fmt["warning_heading"] == "⚠️ DOUBLES ANALYSIS LIMITATION"
    for phrase in ("per-half totals, not per-person",
                   "Two players share each half",
                   "validated on singles footage",
                   "not validated"):
        assert phrase in fmt["warning_body"], phrase


@check("test_08_doubles_warning_appears_on_every_required_page_once")
def _t08():
    """
    Present on the five pages the brief names, and ONCE on each. A warning repeated per
    row is furniture, and a reader stops seeing it exactly when it starts mattering.
    """
    for name in WARNED_PAGES:
        source = _src(name)
        assert "FN.banner(" in source, "%s shows no format notice" % name
        assert source.count("FN.banner(") <= 2, (
            "%s calls the notice %d times; it belongs once per page"
            % (name, source.count("FN.banner(")))

    # RENDERED, not just called. Emptying `FN.banner` so it draws nothing left every one
    # of the assertions above green: the call sites were all still there.
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    from streamlit.testing.v1 import AppTest
    app = os.path.join(HERE, "streamlit_app", "dashboard", "app.py")
    for key in ("overview", "players", "performance", "events", "reports"):
        at = AppTest.from_file(app, default_timeout=900)
        at.session_state["bd_section"] = key
        at.session_state["analysis"] = found["analysis"]
        at.run()
        shown = " ".join([w.value for w in at.warning if isinstance(w.value, str)]
                         + [e.value for e in at.error if isinstance(e.value, str)])
        assert "DOUBLES ANALYSIS LIMITATION" in shown, (
            "%s rendered no doubles limitation" % key)
        assert "per-half totals, not per-person" in shown, key
        # once, not once per row
        assert shown.count("DOUBLES ANALYSIS LIMITATION") <= 2, (
            "%s printed the limitation %d times"
            % (key, shown.count("DOUBLES ANALYSIS LIMITATION")))


# ------------------------------------------------------------ 9-10 performance page
@check("test_09_doubles_performance_is_titled_and_labelled_by_half")
def _t09():
    source = _src("performance.py")
    assert 'fmt["section_title"]' in source, (
        "the performance heading must come from the format, not be hardcoded")
    assert "MF.label_for(" in source, "row labels must come from the format service"
    assert '"<div class=\'bd-section\'>Player performance</div>"' not in source, (
        "the heading is still hardcoded to the singles wording")


@check("test_10_doubles_performance_numbers_equal_the_canonical_half_totals")
def _t10():
    """The presentation changed; the measurement did not."""
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    from streamlit_app.services import performance_summary_service as PFS
    canonical = CSS.player_performance(found["result"])
    shown = PFS.player_performance(found["result"])
    assert shown["available"], shown
    by_ref = {r["player_id"]: r for r in canonical["players"]}
    for row in shown["players"]:
        assert row["player"] in by_ref, row["player"]
        assert row["contacts"] == by_ref[row["player"]]["contacts"]


# ------------------------------------------------------------ 11-13 reports
@check("test_11_doubles_reports_identify_the_aggregation_level")
def _t11():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    report = MR.build(found["result"], found["analysis"])
    assert report["match_format"] == "doubles", report["match_format"]
    assert report["aggregation_level"] == "court_half", report["aggregation_level"]
    assert report["person_level_validated"] is False
    half = report["per_half"]
    assert half["match_format"] == "doubles"
    assert "far_half" in half and "near_half" in half, sorted(half)
    # and NOT the misleading key the brief calls out
    for key in half:
        assert not key.startswith("player_1"), key
        assert not key.startswith("player_2"), key


@check("test_12_doubles_json_identifies_the_aggregation_level")
def _t12():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    payload = json.loads(MR.json_bytes(MR.build(found["result"],
                                                found["analysis"])).decode("utf-8"))
    assert payload["match_format"] == "doubles"
    assert payload["aggregation_level"] == "court_half"
    assert payload["per_half"]["aggregation_level"] == "court_half"
    for row in payload["players"]:
        assert "player_1_strokes" not in row


@check("test_13_doubles_csv_identifies_the_aggregation_level")
def _t13():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    lines = MR.csv_text(found["result"]).strip().splitlines()
    header = lines[0].split(",")
    assert "match_format" in header and "aggregation_level" in header, header
    for line in lines[1:]:
        cells = dict(zip(header, next(__import__("csv").reader([line]))))
        assert cells["match_format"] == "doubles", line
        assert cells["aggregation_level"] == "court_half", line
        assert "HALF" in cells["player"], (
            "the CSV still names a person where it means a half: %s" % line)


@check("test_14_singles_reports_stay_person_level")
def _t14():
    found = _analysed(MF.SINGLES)
    if not found:
        return
    report = MR.build(found["result"], found["analysis"])
    assert report["match_format"] == "singles"
    assert report["aggregation_level"] == "person"
    assert report["person_level_validated"] is True
    lines = MR.csv_text(found["result"]).strip().splitlines()
    assert "singles" in lines[1] and "person" in lines[1], lines[1]
    assert "HALF" not in MR.csv_text(found["result"])


# ------------------------------------------------------------ 15-18 AI coach
@check("test_15_doubles_ai_coach_refuses_a_person_level_question")
def _t15():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    for question in ("How many strokes did Player 1 make?",
                     "How many smashes did Player 1 play?",
                     "What strokes did Player 1 perform?"):
        text = EF.build(question, found["result"])["text"]
        assert EF.PERSON_LEVEL_REFUSAL in text, (question, text[:160])
        assert text.startswith(EF.PERSON_LEVEL_REFUSAL), (
            "the refusal must come first; after the numbers it is a footnote to an "
            "answer the reader has already taken: %s" % text[:160])


@check("test_16_doubles_ai_coach_answers_a_side_question_from_half_totals")
def _t16():
    """The other direction. A format switch that refuses everything is not honest."""
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    text = EF.build("How many strokes occurred on the left side?",
                    found["result"])["text"]
    assert EF.PERSON_LEVEL_REFUSAL not in text, text[:200]
    assert "HALF" in text, text[:200]
    # left/right is not a thing this pipeline measures, and it says so
    assert "does not measure left against right" in text, text[:300]


@check("test_17_doubles_ai_coach_compares_halves_not_people")
def _t17():
    found = _analysed(MF.DOUBLES)
    if not found:
        return
    text = EF.build("Which side had more strokes?", found["result"])["text"]
    assert EF.PERSON_LEVEL_REFUSAL not in text
    assert text.count("HALF") >= 2, text[:200]
    assert "PLAYER_01" not in text.split("PLAYER_01 is the far")[0], text[:200]


@check("test_18_singles_ai_coach_still_answers_person_questions")
def _t18():
    found = _analysed(MF.SINGLES)
    if not found:
        return
    text = EF.build("How many smashes did Player 1 play?", found["result"])["text"]
    assert EF.PERSON_LEVEL_REFUSAL not in text, text[:200]
    assert "PLAYER_01" in text, text[:200]


# ------------------------------------------------------------ 19-20 event tables
@check("test_19_the_event_tables_label_the_column_for_the_format")
def _t19():
    source = _src("contact_stroke.py")
    assert "MF.label_for(" in source, "the event tables must ask the format service"
    assert '"Player": row["player_id"]' not in source, (
        "an event table still prints the raw reference under a Player heading")


@check("test_20_a_track_is_never_called_a_person_on_doubles")
def _t20():
    """A TRACK_n reference is not a person and not a half; it says so."""
    fmt = MF.format_of({"discipline": {"state": "DOUBLES"}})
    assert "track" in MF.label_for("TRACK_03", fmt).lower()
    assert MF.NOT_VALIDATED_NOTE in _src("players.py") or \
        "NOT_VALIDATED_NOTE" in _src("players.py"), (
        "the players page must state that individual tracks are not validated people")


if __name__ == "__main__":
    for want in (MF.SINGLES, MF.DOUBLES):
        found = _analysed(want)
        print("%-8s -> %s" % (want, found["session"] if found else "NONE FOUND"))
    for line in _FAILED:
        print(line)
    print(f"\n{len(_PASSED)} passed, {len(_FAILED)} failed")
    print("NOTE: this runner has no skip state; a skipped count cannot be measured.")
