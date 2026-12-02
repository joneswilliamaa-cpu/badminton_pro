"""
Hitter attribution in the downstream figures (BADMINTON-PRODUCTION-READINESS-004, workstream C).

Every case runs the REAL hitter layer (`hitter_evidence_service.apply`) on a synthetic result,
then checks the one split every consumer now reads (`contact_attribution_service`): CONFIRMED in
confirmed figures, INFERRED apart, UNCERTAIN and HITTER_UNKNOWN for no player, the legacy
`player_id` unchanged. The last tests check the real report, pages, Coach and export on the
synthetic analysis. Evidence: SYNTHETIC_ONLY. Real-world accuracy is not measured.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_attribution_service as CAS    # noqa: E402
from streamlit_app.services import hitter_evidence_service as HES        # noqa: E402

HALF = {"top": "PLAYER_01", "bottom": "PLAYER_02"}


def _contact(frame, side, geometric="same", confidence=0.9, player="auto"):
    geometric = side if geometric == "same" else geometric
    return {"frame": frame, "clock": "0:00", "side": side, "side_geometric": geometric,
            "player_confidence": confidence, "confidence": 0.95,
            "player_id": HALF.get(side) if player == "auto" else player}


def _result(contacts, strokes=None, fps=30.0):
    strokes = strokes or {}
    events = [{"frame_id": c["frame"], "player_id": c["player_id"], "contact": True,
               "rally_id": 1, "stroke_label": "smash" if c["frame"] in strokes else None,
               "stroke": strokes.get(c["frame"], "Unknown")} for c in contacts]
    sequence = [{"order": i + 1, "frame": c["frame"], "player_id": c["player_id"]}
                for i, c in enumerate(contacts)]
    return {"fps": fps, "contact": {"events": contacts},
            "stroke": {"events": [{"frame": c["frame"]} for c in contacts]}, "events": events,
            "rally": {"available": True, "rallies": [{"number": 1, "sequence": sequence}]}}


def _split(contacts, strokes=None, doubt=None):
    out = HES.apply(_result(contacts, strokes), doubt)
    return out, CAS.player_split(out)


def _player(split, pid):
    return next((p for p in split["players"] if p["player_id"] == pid), None)


# ---------------------------------------------------------------- the ten cases
def test_01_a_correct_confirmed_attribution_counts_for_the_player():
    out, split = _split([_contact(30, "bottom"), _contact(60, "top")], {30: "Smash"})
    p2 = _player(split, "PLAYER_02")
    assert p2["CONFIRMED"]["contacts"] == 1 and p2["CONFIRMED"]["by_stroke"] == {"Smash": 1}
    assert p2["INFERRED"]["contacts"] == 0 and split["counts"]["CONFIRMED"] == 2


def test_02_an_incorrect_attribution_is_uncertain_and_counted_for_nobody():
    """The decoder says top, the court position says bottom: the decoder may be wrong."""
    out, split = _split([_contact(30, "top", geometric="bottom")], {30: "Smash"})
    assert split["players"] == []
    assert split["not_attributed"]["UNCERTAIN"] == {"contacts": 1, "by_stroke": {"Smash": 1}}
    # owner decision 2 (round 006, P03): no player for an uncertain hitter, not even the
    # legacy field; the decoder's guess stays in decoder_player_id for audit
    assert out["events"][0]["player_id"] is None
    assert out["events"][0]["decoder_player_id"] == "PLAYER_01"


def test_03_a_missing_player_is_unknown():
    out, split = _split([_contact(30, "bottom", player=None)])
    assert split["players"] == [] and split["not_attributed"]["HITTER_UNKNOWN"]["contacts"] == 1


def test_04_multiple_possible_hitters_keep_both_candidates_and_name_none():
    out, _ = _split([_contact(30, "top", geometric="bottom")])
    record = CAS.canonical_contacts(out, "s1")[0]
    assert record["player_id"] is None and record["attribution_status"] == "UNCERTAIN"
    assert record["attribution_evidence"]["candidates"] == ["bottom", "top"]
    assert record["legacy_player_id"] == "PLAYER_01"
    assert "not hitter attribution" in record["legacy_player_id_meaning"]


def test_05_an_occluded_shuttle_is_inferred_and_kept_apart_from_confirmed():
    out, split = _split([_contact(30, "bottom"), _contact(60, "top", geometric=None)],
                        {60: "Smash"})
    p1 = _player(split, "PLAYER_01")
    assert p1["CONFIRMED"]["contacts"] == 0 and p1["INFERRED"]["contacts"] == 1
    assert p1["INFERRED"]["by_stroke"] == {"Smash": 1} and p1["CONFIRMED"]["by_stroke"] == {}


def test_06_overlapping_players_make_the_hitter_uncertain():
    doubt = lambda frame, ref: "PARTNER_OVERLAP" if ref == "D1" else None  # noqa: E731
    out, split = _split([_contact(30, "bottom", player="D1"), _contact(60, "top", player="D3")],
                        doubt=doubt)
    assert _player(split, "D1") is None and _player(split, "D3")["CONFIRMED"]["contacts"] == 1
    assert split["not_attributed"]["UNCERTAIN"]["contacts"] == 1


def test_07_a_missed_contact_never_gives_the_next_one_a_hitter():
    out, split = _split([_contact(30, "bottom"), _contact(100, "top", geometric=None)])
    assert _player(split, "PLAYER_01") is None, "the sequence alone names nobody after a gap"
    assert split["not_attributed"]["HITTER_UNKNOWN"]["contacts"] == 1
    record = CAS.canonical_contacts(out)[1]
    assert record["attribution_evidence"]["probable_missed_contact_before"] is True
    assert record["uncertainty_reason"] == "ONLY_SEQUENCE_CUE_AFTER_PROBABLE_MISSED_CONTACT"


def test_08_an_uncertain_contact_is_never_counted_as_confirmed():
    out, split = _split([_contact(30, "bottom", geometric=None, confidence=0.41)], {30: "Smash"})
    assert split["counts"]["UNCERTAIN"] == 1 and split["players"] == []
    assert split["attributed"] == 0 and split["unattributed"] == 1


def test_09_an_unknown_hitter_keeps_its_event():
    out, split = _split([_contact(30, None, geometric=None, player=None)])
    assert len(CAS.canonical_contacts(out)) == 1 and split["counts"]["HITTER_UNKNOWN"] == 1


def test_10_a_legacy_record_without_hitter_states_is_not_evaluated_not_zero():
    legacy = _result([_contact(30, "bottom")])
    split = CAS.player_split(legacy)
    assert split["available"] is False and split["state"] == CAS.NOT_EVALUATED
    record = CAS.canonical_contacts(legacy)[0]
    assert record["attribution_status"] == CAS.NOT_EVALUATED and record["player_id"] is None
    assert record["legacy_player_id"] == "PLAYER_02"
    assert CAS.player_split({})["state"] == CAS.NOT_EVALUATED


# ---------------------------------------------------------------- the record itself
def test_11_the_canonical_contact_record_has_the_schema_and_no_invented_confidence():
    out, _ = _split([_contact(30, "bottom"), _contact(60, "top")])
    records = CAS.canonical_contacts(out, "sess")
    assert [r["contact_id"] for r in records] == ["sess:c0000030", "sess:c0000060"]
    for r in records:
        assert r["schema_version"] == CAS.SCHEMA_VERSION and r["rally_id"] == 1
        assert r["attribution_confidence"] is None and r["attribution_confidence_calibrated"] is False
        assert r["uncertainty_reason"] is None and r["player_id"] in HALF.values()


def test_12_counts_balance_and_inferred_is_never_added_to_confirmed():
    contacts = [_contact(30, "bottom"), _contact(60, "top", geometric=None),
                _contact(130, "bottom", geometric=None), _contact(160, "top", geometric="bottom")]
    out, split = _split(contacts)
    assert sum(split["counts"].values()) == len(contacts)
    named = sum(p["CONFIRMED"]["contacts"] + p["INFERRED"]["contacts"] for p in split["players"])
    not_named = sum(b["contacts"] for b in split["not_attributed"].values())
    assert named == split["attributed"] and not_named == split["unattributed"]
    assert named + not_named == len(contacts)
    rows = CAS.rows_for_table(split)
    assert any(r["Player"].startswith("Not attributed") for r in rows)


# ---------------------------------------------------------------- the real consumers
_STATE = {}


def _setup():
    if not _STATE:
        from evaluation.benchmarks import ai_coach as ACB
        from streamlit_app.dashboard.views import contact_stroke as VIEW
        analysis, _truth, ctx = ACB._setup(tempfile.mkdtemp(prefix="attrib_"))
        _STATE.update(analysis=analysis, ctx=ctx, result=VIEW.result_for(ctx))
    return _STATE


def test_13_the_report_follows_owner_decisions_1a_and_2():
    """Decision 1a rejected (round 006, P09): the event report has no hitter section.
    Decision 2 (P03): an UNCERTAIN or HITTER_UNKNOWN contact is never counted for a player:
    the report's per-player table counts it as unattributed."""
    from streamlit_app.services import event_report_service as ERS
    s = _setup()
    report = ERS.build(s["result"], s["analysis"])
    assert "hitter_attribution" not in report
    assert "## Hitter attribution" not in ERS.markdown(report)
    rows = s["result"]["events"]
    not_named = [r for r in rows if r.get("hitter_state") in ("UNCERTAIN", "HITTER_UNKNOWN")]
    assert not_named, "the synthetic analysis has uncertain contacts"
    assert all(r.get("player_id") is None for r in not_named)
    per_player = report["contact_analysis"]["contacts_per_player"]
    assert per_player.get("unattributed", 0) == sum(1 for r in rows if not r.get("player_id"))
    assert per_player.get("unattributed", 0) >= len(not_named)


def test_14_the_synthetic_counts_are_reported_separately():
    s = _setup()
    split = CAS.player_split(s["result"])
    assert split["counts"] == s["result"]["hitter_attribution"]["counts"]
    print(json.dumps({"synthetic_counts": split["counts"]}))


def test_15_the_coach_states_the_split_when_contacts_are_not_attributed():
    from streamlit_app.services.ai_coach import event_facts as EF
    s = _setup()
    facts = EF._per_player(s["result"])
    texts = [f["text"] for f in facts]
    split = CAS.player_split(s["result"])
    if split["unattributed"]:
        assert any(t.startswith("Hitter evidence:") and "counted for no player" in t
                   for t in texts), texts
    for f in facts:
        for value in f["values"]:
            assert value in f["text"]


def test_16_the_pages_show_the_split():
    from evaluation.benchmarks import dashboard_views as DV
    from streamlit_app.dashboard.components import navigation as NAV
    s = _setup()
    assert {"events", "performance"} <= set(NAV.KEYS)
    for key in ("events", "performance"):                 # Contact & Stroke, Performance
        rendered = DV._render(key, s["analysis"])
        assert not rendered["exceptions"], (key, rendered["exceptions"])
        assert "By hitter evidence" in rendered["text"], key
        assert "counted for no player" in rendered["text"], key


def test_17_the_rally_summary_names_a_player_only_for_committed_hitters():
    from streamlit_app.dashboard.views import rallies as RV
    assert RV._hitter_text({"hitter_state": "CONFIRMED", "hitter_player_id": "P"}) \
        == "hitter confirmed: P"
    assert RV._hitter_text({"hitter_state": "INFERRED", "hitter_player_id": "P"}) \
        == "hitter inferred: P"
    for state in ("UNCERTAIN", "HITTER_UNKNOWN"):
        text = RV._hitter_text({"hitter_state": state, "hitter_player_id": "P",
                                "player_id": "P"})
        assert "P" not in text.replace("player", "") and "no player" in text
    assert RV._hitter_text({}) == "hitter not evaluated"


def test_18_the_export_carries_the_canonical_records():
    s = _setup()
    source = open(os.path.join(ROOT, "streamlit_app", "dashboard", "views", "contact_stroke.py"),
                  encoding="utf-8").read()
    exports = source.split("def _exports(")[1].split("\ndef ")[0]
    assert '"canonical_contacts": CAS.canonical_contacts(' in exports
    assert '"per_player_by_hitter_state": CAS.player_split(' in exports
    json.dumps(CAS.canonical_contacts(s["result"]), default=str)      # serialisable


def test_19_the_legacy_player_id_follows_owner_decision_2():
    """Round 006, P03: the legacy field keeps the decoder's answer for committed hitters only;
    for UNCERTAIN / HITTER_UNKNOWN it is blank, and the answer stays in decoder_player_id."""
    s = _setup()
    for contact in s["result"]["contact"]["events"]:
        if contact.get("hitter_state") in ("UNCERTAIN", "HITTER_UNKNOWN"):
            assert contact["player_id"] is None
        else:
            assert contact["player_id"] == contact["decoder_player_id"]
    by_frame = {c.get("frame"): c for c in s["result"]["contact"]["events"]}
    for record in CAS.canonical_contacts(s["result"]):
        assert record["legacy_player_id"] == by_frame[record["frame"]]["decoder_player_id"]
    for record in CAS.canonical_contacts(s["result"]):
        if record["attribution_status"] not in CAS.COUNTED_FOR_PLAYER:
            assert record["player_id"] is None
