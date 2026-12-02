"""
The canonical rally contract and its consumers (BADMINTON-PRODUCTION-READINESS-003, B1 / C2).

One rally record set is published per analysis. These tests show that every reader, including
the two coach services that still read the pipeline layer in the previous round, takes its
rallies from that set, and that the pipeline-layer reader is not consulted behind its back.

SYNTHETIC_ONLY: hand-built result blocks and the generated singles analysis. This shows the
readers agree with each other, not that the rallies are right on real play.
"""
from __future__ import annotations

import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import canonical_rally_service as CRS        # noqa: E402
from streamlit_app.services import rally_service as RLY                   # noqa: E402

ANALYSIS = {"session_id": "contract_s1"}


def _row(number, start, end, strokes=2, states=("CONFIRMED", "UNCERTAIN")):
    sequence = []
    for i in range(strokes):
        state = states[i % len(states)]
        sequence.append({"order": i + 1, "frame": int(start * 30) + i * 20, "clock": "0:00.0",
                         "player_id": "PLAYER_0%d" % (i % 2 + 1), "stroke_display": "Unknown",
                         "hitter_state": state,
                         "hitter_player_id": "PLAYER_0%d" % (i % 2 + 1)
                         if state in ("CONFIRMED", "INFERRED") else None})
    return {"rally_ref": "RALLY_%02d" % number, "number": number, "start_seconds": start,
            "end_seconds": end, "duration_seconds": None if end is None else end - start,
            "stroke_count": strokes, "sequence": sequence, "status": "MEASURED"}


def _result(rows, source=CRS.SOURCE_SEGMENTER):
    return {"fps": 30.0, "rally": {"available": bool(rows), "rallies": rows, "total": len(rows),
                                   "source": source, "source_note": "test", "message": None}}


def _frames(video, n=400):
    """Frames whose own (pipeline) rally layer is empty: only the canonical set has rallies."""
    return [{"video_id": video, "frame_index": i, "timestamp_seconds": i / 30.0,
             "players": [{"track_id": 1, "local_track_id": 1}]} for i in range(n)]


def _published(video, rows=None):
    frames = _frames(video)
    rows = rows if rows is not None else [_row(1, 1.0, 4.0), _row(2, 6.0, 9.5, strokes=3)]
    CRS.publish(frames, CRS.from_result(_result(rows), ANALYSIS))
    return frames


class _NoPipelineReads:
    """While active, the pipeline-layer readers raise if anything consults them."""

    NAMES = ("summary", "segments", "rally_details")

    def __enter__(self):
        self.saved = {name: getattr(RLY, name) for name in self.NAMES}
        self.saved["participation"] = RLY.participation

        def refuse(name):
            def _refused(*a, **k):
                raise AssertionError("rally_service.%s was consulted instead of the canonical "
                                     "rally set" % name)
            return _refused
        for name in self.NAMES:
            setattr(RLY, name, refuse(name))
        original = self.saved["participation"]

        def participation(records=None, track_id=None, found=None):
            assert found is not None, "participation was counted against the pipeline layer"
            return original(records, track_id, found=found)
        RLY.participation = participation
        return self

    def __exit__(self, *exc):
        for name, value in self.saved.items():
            setattr(RLY, name, value)


# ------------------------------------------------------------------ the contract
def test_01_every_record_carries_the_whole_contract_and_its_version():
    canonical = CRS.from_result(_result([_row(1, 1.0, 4.0)]), ANALYSIS)
    record = canonical["rallies"][0]
    for field in CRS.RECORD_FIELDS:
        assert field in record, field
    assert record["schema_version"] == CRS.SCHEMA_VERSION == "canonical_rally/2"
    assert record["analysis_id"] == "contract_s1" and record["winner_player_id"] is None
    assert record["confidence"] is None, "the segmenter publishes no confidence"
    assert record["status"] in CRS.STATES and record["provenance"] == CRS.SOURCE_SEGMENTER
    assert record["event_ids"] == ["contact_f30", "contact_f50"], "event ids are ordered"


def test_02_hitter_references_name_a_player_only_where_the_evidence_committed():
    record = CRS.from_result(_result([_row(1, 1.0, 4.0, strokes=4, states=(
        "CONFIRMED", "UNCERTAIN", "INFERRED", "HITTER_UNKNOWN"))]), ANALYSIS)["rallies"][0]
    refs = record["hitter_refs"]
    assert [r["hitter_state"] for r in refs] == ["CONFIRMED", "UNCERTAIN", "INFERRED",
                                                 "HITTER_UNKNOWN"]
    assert [r["player_id"] for r in refs] == ["PLAYER_01", None, "PLAYER_01", None]
    assert [r["event_id"] for r in refs] == record["event_ids"]


def test_03_without_the_hitter_layer_no_hitter_is_named():
    row = _row(1, 1.0, 4.0)
    for step in row["sequence"]:
        step.pop("hitter_state"), step.pop("hitter_player_id")
    refs = CRS.from_result(_result([row]), ANALYSIS)["rallies"][0]["hitter_refs"]
    assert all(r["hitter_state"] == CRS.NOT_EVALUATED and r["player_id"] is None for r in refs)


def test_04_missing_is_never_zero_and_a_measured_zero_stays_zero():
    assert CRS.from_result(None, ANALYSIS)["total"] is None
    unavailable = CRS.from_result({"rally": {"available": False, "rallies": [],
                                             "source": "x", "message": "m"}}, ANALYSIS)
    assert unavailable["status"] == CRS.UNAVAILABLE and unavailable["total"] is None
    zero = CRS.from_result(_result([]), ANALYSIS)
    assert zero["status"] == CRS.AVAILABLE and zero["total"] == 0
    frames = _frames("contract_none")
    assert CRS.summary(frames)["total"] is None and CRS.segments(frames) == []
    assert CRS.table(frames)["total"] is None


def test_05_segments_and_details_come_from_the_published_set():
    frames = _published("contract_seg")
    with _NoPipelineReads():
        segments = CRS.segments(frames)
        assert [s["number"] for s in segments] == [1, 2]
        assert segments[0]["start_seconds"] == 1.0 and segments[0]["duration_seconds"] == 3.0
        assert segments[0]["duration_status"] == "MEASURED"
        detail = CRS.details(frames, 2)
        assert detail["available"] and detail["contact_count"] == 3
        assert [c["hitter_state"] for c in detail["contacts"]] == ["CONFIRMED", "UNCERTAIN",
                                                                  "CONFIRMED"]
        assert CRS.details(frames, 9)["available"] is False


def test_06_with_no_published_set_the_pipeline_layers_own_reader_supplies_the_detail():
    frames = _frames("contract_unpublished")
    assert CRS.for_frames(frames)["source"] == CRS.SOURCE_PIPELINE_ONLY
    assert CRS.details(frames, 1) == RLY.rally_details(frames, 1)


def test_07_the_winner_is_always_the_refusal():
    frames = _published("contract_win")
    refusal = CRS.winner(frames)
    assert refusal["winner"] is None and refusal["never_inferred_from"]
    assert all(r["winner_player_id"] is None for r in CRS.for_frames(frames)["rallies"])


# ------------------------------------------------------------------ the coach services
def test_08_the_coach_match_summary_counts_the_canonical_rallies():
    from streamlit_app.services import coach_intelligence as CINT
    frames = _published("contract_cint")
    with _NoPipelineReads():
        summary = CINT.match_summary({"session_id": "contract_s1"}, [], frames, {})
    assert summary["rallies_detected"] == 2, summary["rallies_detected"]
    assert CINT.match_summary(None, [], [], {})["rallies_detected"] is None


def test_09_the_coach_recommendation_evidence_reads_the_canonical_rallies():
    from streamlit_app.services import coach_recommendations as CREC
    frames = _published("contract_crec")
    with _NoPipelineReads():
        evidence = CREC.available_evidence({}, {}, frames)
    assert evidence["rally_duration"] is True
    assert CREC.available_evidence({}, {}, _frames("contract_crec_none"))["rally_duration"] \
        is False


def test_10_the_two_coach_services_still_make_the_call_their_tests_pin_on_the_canonical_owner():
    """
    `test_coach_phase2` test 05 and `test_coach_intelligence_phase` test 26 assert the call
    `RLY.summary(`: the service asks the rally OWNER and decides nothing itself. The owner is
    now the canonical service, and the call is unchanged.
    """
    for name, function in (("coach_intelligence", "match_summary"),
                           ("coach_recommendations", "available_evidence")):
        source = open(os.path.join(ROOT, "streamlit_app", "services", name + ".py"),
                      encoding="utf-8").read()
        block = source.split("def %s(" % function)[1].split("\ndef ")[0]
        assert "RLY.summary(" in block
        assert "import canonical_rally_service as RLY" in block, name
        assert "import rally_service" not in block, name


def test_11_the_coach_router_answers_rally_questions_from_the_canonical_set():
    from streamlit_app.services import coach_question_router as ROUTER
    from streamlit_app.services import intent_specificity as IS
    frames = _published("contract_router")
    with _NoPipelineReads():
        count = ROUTER.event_answer(IS.RALLY, frames, "how many rallies were there")
        assert count and "2 rally events" in count[0], count
        detail = ROUTER.event_answer(IS.RALLY, frames, "what happened in rally 2")
        assert detail and "Rally 2 lasted" in detail[0], detail
        assert any("3 contact events" in line for line in detail), detail
        winner = ROUTER.event_answer(IS.RALLY, frames, "who won rally 1")
        assert winner and "does not measure" in winner[0]
        missing = ROUTER.event_answer(IS.RALLY, frames, "what happened in rally 7")
        assert "not present" in missing[0] and "2 rallies were detected" in missing[0]


def test_12_the_story_and_the_journey_take_their_rally_windows_from_the_canonical_set():
    from streamlit_app.services import match_story as STORY
    from streamlit_app.services import player_journey as JOURNEY
    frames = _published("contract_story")
    with _NoPipelineReads():
        STORY._movement_events(frames, [])
        rows = JOURNEY.timeline(frames, "1", "Player 1")
        text = " ".join(str(r.get("text")) for r in (rows if isinstance(rows, list)
                                                     else rows.get("events") or []))
        assert "Rally 1 started" in text and "Rally 2 started" in text, text[:300]
        presence = CRS.participation(frames, "1")
        assert presence["total"] == 2 and presence["rallies_present"] == [1, 2]


def test_13_no_reader_outside_the_canonical_service_calls_the_pipeline_layer():
    """Every `X.summary( / .segments( / .rally_details( / .participation(` on a name bound to
    rally_service, anywhere in the dashboard and its services."""
    import ast
    allowed = {"streamlit_app/services/canonical_rally_service.py",
               "streamlit_app/services/rally_service.py",
               # hash-pinned: it is the producer the canonical set is built FROM
               "streamlit_app/services/contact_stroke_service.py"}
    readers = {"summary", "segments", "rally_details", "participation"}
    offenders = []
    base = os.path.join(ROOT, "streamlit_app")
    for folder, _dirs, files in os.walk(base):
        if "_retired" in folder or "__pycache__" in folder:
            continue
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            rel = os.path.relpath(path, ROOT).replace(os.sep, "/")
            if rel in allowed:
                continue
            tree = ast.parse(open(path, encoding="utf-8").read())

            def visit(node, bound):
                bound = dict(bound)
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, ast.ImportFrom):
                        for alias in child.names:
                            target = alias.asname or alias.name
                            if alias.name == "rally_service":
                                bound[target] = True
                            elif target in bound:
                                bound[target] = False
                for child in ast.iter_child_nodes(node):
                    if isinstance(child, ast.Call) and isinstance(child.func, ast.Attribute) \
                            and isinstance(child.func.value, ast.Name) \
                            and bound.get(child.func.value.id) and child.func.attr in readers:
                        offenders.append("%s:%d %s.%s" % (rel, child.lineno, child.func.value.id,
                                                          child.func.attr))
                    visit(child, bound)
            visit(tree, {})
    assert not offenders, "pipeline-layer rally readers still in use:\n" + "\n".join(offenders)


def test_14_rally_ids_are_stable_and_unique():
    rows = [_row(1, 1.0, 4.0), _row(2, 6.0, 9.5)]
    first = CRS.from_result(_result(rows), ANALYSIS)
    again = CRS.from_result(_result(rows), ANALYSIS)
    ids = [r["rally_id"] for r in first["rallies"]]
    assert ids == [r["rally_id"] for r in again["rallies"]] and len(set(ids)) == 2
    other = CRS.from_result(_result(rows), {"session_id": "another"})
    assert not set(ids) & {r["rally_id"] for r in other["rallies"]}


# ------------------------------------------------------------------ the real path
def test_15_on_the_generated_analysis_every_consumer_reports_the_same_rallies():
    import tempfile
    from evaluation.benchmarks import ai_coach as ACB
    from streamlit_app.dashboard.views import contact_stroke as VIEW
    from streamlit_app.services import coach_intelligence as CINT
    from streamlit_app.services import coach_recommendations as CREC
    from streamlit_app.services import video_analysis_service as VA
    analysis, _truth, ctx = ACB._setup(tempfile.mkdtemp(prefix="rally_contract_"))
    result = VIEW.result_for(ctx)
    frames = ctx["frames"]
    canonical = CRS.for_frames(frames)
    assert canonical["status"] == CRS.AVAILABLE
    expected = canonical["total"]
    assert expected == len((result.get("rally") or {}).get("rallies") or []) == 8
    assert CRS.summary(frames)["total"] == expected
    assert len(CRS.segments(frames)) == expected
    assert VA.rally_rows(frames)["total"] == expected
    assert CINT.match_summary(analysis, ctx["bundles"], frames, ctx["positions"])[
        "rallies_detected"] == expected
    assert CREC.available_evidence(ctx["bundles"][0], None, frames)["rally_duration"] is True
    states = [ref["hitter_state"] for record in canonical["rallies"]
              for ref in record["hitter_refs"]]
    assert states and CRS.NOT_EVALUATED not in states, "the hitter layer did not reach the set"
