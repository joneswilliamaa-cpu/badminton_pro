"""
Evidence-aware hitter-side attribution (defect O1, BADMINTON-PRODUCTION-HARDENING-002, B2).

Rules are tested on hand-built events. The recorded benchmark (synthetic rallies, the served
contact model) is checked for the facts the report quotes. SYNTHETIC_ONLY: no real-contact
accuracy is claimed, and the policy is not wired into the product.
"""
from __future__ import annotations

import copy
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.contact import side_evidence as SE                              # noqa: E402


def _e(frame, side, geometric, confidence=0.95):
    return {"frame": frame, "side": side, "side_geometric": geometric,
            "player_confidence": confidence}


def _states(events, **kw):
    return [(c["hitter_state"], c["hitter_side"], c["reason"])
            for c in SE.attribute(events, 30.0, **kw)["contacts"]]


def test_01_agreeing_cues_attribute_the_hitter():
    out = _states([_e(10, "top", "top"), _e(40, "bottom", "bottom")])
    assert out == [(SE.HITTER_ATTRIBUTED, "top", None), (SE.HITTER_ATTRIBUTED, "bottom", None)]


def test_02_disagreeing_cues_give_unknown_with_both_candidates_kept():
    result = SE.attribute([_e(10, "top", "bottom")], 30.0)
    row = result["contacts"][0]
    assert row["hitter_state"] == SE.HITTER_UNKNOWN and row["hitter_side"] is None
    assert row["reason"] == SE.REASON_DISAGREE and row["candidates"] == ["bottom", "top"]


def test_03_after_a_probable_missed_contact_the_sequence_cue_alone_is_not_enough():
    """The phase may be inverted; with no position cue there is nothing to check it against."""
    events = [_e(10, "top", "top"), _e(10 + 70, "bottom", None), _e(10 + 100, "top", None)]
    out = _states(events)
    assert out[0][0] == SE.HITTER_ATTRIBUTED
    assert out[1] == (SE.HITTER_UNKNOWN, None, SE.REASON_SEQUENCE_AFTER_MISS)
    assert out[2] == (SE.HITTER_UNKNOWN, None, SE.REASON_SEQUENCE_AFTER_MISS), \
        "the doubt carries downstream until two cues agree again"


def test_04_two_agreeing_cues_re_anchor_the_rally_after_a_miss():
    events = [_e(10, "top", "top"), _e(80, "bottom", None), _e(110, "top", "top"),
              _e(140, "bottom", None)]
    out = _states(events)
    assert out[1][0] == SE.HITTER_UNKNOWN and out[2][0] == SE.HITTER_ATTRIBUTED
    assert out[3] == (SE.HITTER_ATTRIBUTED, "bottom", None)


def test_05_the_previous_hitter_is_never_copied_forward():
    events = [_e(10, "top", "top"), _e(80, None, None), _e(110, "top", "bottom")]
    out = SE.attribute(events, 30.0)["contacts"]
    assert out[1]["hitter_side"] is None and out[1]["reason"] == SE.REASON_NO_SIDE
    assert out[2]["hitter_side"] is None
    assert all(c["hitter_side"] in (None, c["sequence_side"]) for c in out)


def test_06_a_probable_missed_contact_is_reported_as_inferred_with_no_hitter():
    result = SE.attribute([_e(10, "top", "top"), _e(90, "top", "top")], 30.0)
    assert len(result["inferred_gaps"]) == 1
    gap = result["inferred_gaps"][0]
    assert gap["contact_state"] == SE.CONTACT_INFERRED and gap["hitter_side"] is None
    assert gap["hitter_state"] == SE.HITTER_UNKNOWN and gap["between_frames"] == [10, 90]
    assert result["contacts"][1]["probable_missed_contact_before"] is True
    assert all(c["contact_state"] == SE.CONTACT_OBSERVED for c in result["contacts"])


def test_07_a_normal_exchange_gap_infers_nothing_and_a_rally_break_resets_the_doubt():
    normal = SE.attribute([_e(10, "top", "top"), _e(40, "bottom", "bottom")], 30.0)
    assert normal["inferred_gaps"] == []
    events = [_e(10, "top", "top"), _e(80, "bottom", None),            # doubt
              _e(80 + 7 * 30, "top", None)]                             # 7 s later: new rally
    out = SE.attribute(events, 30.0)
    assert len(out["inferred_gaps"]) == 1, "the 7 s silence is a rally break, not a miss"
    assert out["contacts"][2]["hitter_state"] == SE.HITTER_ATTRIBUTED
    assert out["contacts"][2]["missed_contact_upstream"] is False


def test_08_the_gap_test_scales_with_frame_rate():
    events = [_e(10, "top", "top"), _e(10 + 70, "bottom", None)]
    assert SE.attribute(events, 30.0)["contacts"][1]["probable_missed_contact_before"]
    assert not SE.attribute(events, 60.0)["contacts"][1]["probable_missed_contact_before"]
    assert abs(SE.MISSED_CONTACT_GAP_SECONDS - 55.0 / 30.0) < 1e-9


def test_09_low_confidence_with_only_the_sequence_cue_is_unknown():
    out = _states([_e(10, "top", None, 0.55)])
    assert out == [(SE.HITTER_UNKNOWN, None, SE.REASON_LOW_CONFIDENCE)]
    assert _states([_e(10, "top", None, 0.90)])[0][0] == SE.HITTER_ATTRIBUTED
    assert _states([_e(10, "top", None, None)])[0][0] == SE.HITTER_ATTRIBUTED


def test_10_events_are_not_modified_and_order_does_not_matter():
    events = [_e(110, "top", "top"), _e(10, "top", "top"), _e(80, "bottom", None)]
    before = copy.deepcopy(events)
    result = SE.attribute(events, 30.0)
    assert events == before
    assert [c["frame"] for c in result["contacts"]] == [10, 80, 110]
    assert result["contacts"][0]["confidence_calibrated"] is False


def test_11_the_summary_counts_add_up_and_empty_input_is_empty():
    events = [_e(10, "top", "top"), _e(40, "top", "bottom"), _e(120, "top", None)]
    summary = SE.attribute(events, 30.0)["summary"]
    assert summary["observed_contacts"] == 3
    assert summary["attributed"] + summary["unknown"] == 3
    assert sum(summary["unknown_reasons"].values()) == summary["unknown"]
    assert summary["inferred_missed_contacts"] == 1
    empty = SE.attribute([], 30.0)
    assert empty["contacts"] == [] and empty["summary"]["coverage"] is None


def test_12_side_labels_are_compared_case_insensitively():
    assert _states([_e(10, "TOP", "top")])[0] == (SE.HITTER_ATTRIBUTED, "top", None)


# ------------------------------------------------------------------ the recorded benchmark
def _record():
    with open(os.path.join(ROOT, "evaluation", "results", "side_evidence.json"),
              encoding="utf-8") as handle:
        return json.load(handle)


def test_13_the_record_reproduces_the_defect_in_the_decoder():
    record = _record()
    assert record["label"] == "SYNTHETIC_ONLY"
    assert record["policy"]["tuned_on_this_benchmark"] is False
    miss, hit = record["after_missed_contact"], record["after_detected_contact"]
    assert miss["decoder_accuracy"] < 0.75 < hit["decoder_accuracy"]
    assert miss["position_cue_accuracy_where_present"] > miss["decoder_accuracy"]


def test_14_after_a_miss_the_policy_attributes_fewer_but_far_more_correctly():
    miss = _record()["after_missed_contact"]
    assert miss["evidence_aware_accuracy_when_attributed"] >= 0.90
    assert miss["evidence_aware_wrong_attributions"] * 3 < miss["decoder_wrong_attributions"]
    assert 0.5 < miss["evidence_aware_coverage"] < 1.0, "coverage is reported, not hidden"
    # the contacts it declined are ones the decoder mostly got wrong
    assert miss["decoder_accuracy_on_declined"] < 0.5


def test_15_the_policy_does_not_cost_accuracy_where_the_decoder_was_already_right():
    hit = _record()["after_detected_contact"]
    assert hit["evidence_aware_accuracy_when_attributed"] >= hit["decoder_accuracy"] - 0.01


def test_16_the_module_is_not_wired_and_the_pinned_decoder_is_untouched():
    import hashlib
    baseline = json.load(open(os.path.join(ROOT, "outputs", "contact_stroke",
                                           "production_baseline.json"), encoding="utf-8"))
    text = json.dumps(baseline)
    for name in ("src/contact/association.py", "src/contact/detect.py"):
        digest = hashlib.sha256(open(os.path.join(ROOT, name), "rb").read()).hexdigest()
        assert digest in text, "%s no longer matches its pinned hash" % name
    service = open(os.path.join(ROOT, "streamlit_app", "services",
                                "contact_stroke_service.py"), encoding="utf-8").read()
    assert "side_evidence" not in service
