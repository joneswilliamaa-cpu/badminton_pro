"""
The scoring functions for doubles evaluation (src/eval/trajectory_scoring.py), the synthetic run built
on them (scripts/trajectory_layers_evaluation.py), and the proposed taxonomy mapping's integrity
(config/courtside_taxonomy_mapping.proposed.json).

    python tests/test_trajectory_scoring.py      (or pytest)

Hand-worked rows with known answers, and generated rallies. No video or stored analysis is read and
nothing here is a production accuracy figure.
"""
from __future__ import annotations

import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
for p in (ROOT, os.path.join(ROOT, "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

from src.eval import trajectory_scoring as TS                              # noqa: E402

_PASSED, _FAILED = [], []
MAPPING = os.path.join(ROOT, "config", "courtside_taxonomy_mapping.proposed.json")


def test_01_hitter_metrics_keep_an_abstention_apart_from_a_mistake():
    m = TS.hitter_metrics([{"truth": 1, "pred": 1}, {"truth": 2, "pred": 2}, {"truth": 1, "pred": 2},
                           {"truth": 1, "pred": None}, {"truth": 2, "pred": "UNKNOWN"}])
    assert (m["contacts"], m["attributed"], m["abstained"]) == (5, 3, 2)
    assert (m["correct"], m["wrong"]) == (2, 1)
    assert m["abstention_rate"] == 0.4
    assert m["accuracy_when_attributed"] == 0.6667 and m["accuracy_overall"] == 0.4
    e = TS.hitter_metrics([])
    assert e["accuracy_when_attributed"] is None and e["abstention_rate"] is None


def test_02_stroke_metrics_worked_by_hand():
    rows = [{"truth": "smash", "pred": "smash"}, {"truth": "smash", "pred": "clear"},
            {"truth": "clear", "pred": "clear"}, {"truth": "clear", "pred": None}]
    m = TS.stroke_metrics(rows, ["smash", "clear", "drop"])
    assert m["per_class"]["smash"] == {"support": 2, "precision": 1.0, "recall": 0.5, "f1": 0.6667}
    # clear: tp 1, fp 1 (a smash), fn 1 (the abstention)
    assert m["per_class"]["clear"] == {"support": 2, "precision": 0.5, "recall": 0.5, "f1": 0.5}
    # drop has no support: undefined, and that makes the macro undefined rather than lower
    assert m["per_class"]["drop"] == {"support": 0, "precision": None, "recall": None, "f1": None}
    assert m["macro_f1"] is None
    assert m["confusion"]["clear"]["UNKNOWN"] == 1 and m["confusion"]["smash"]["clear"] == 1
    assert m["abstention_rate"] == 0.25 and m["accuracy_when_named"] == 0.6667
    assert m["confusion_columns"] == ["smash", "clear", "drop", "UNKNOWN"]
    assert abs(TS.stroke_metrics(rows, ["smash", "clear"])["macro_f1"] - (2 / 3 + 0.5) / 2) < 1e-3
    for bad in ([{"truth": "press", "pred": "smash"}], [{"truth": "smash", "pred": "press"}]):
        try:
            TS.stroke_metrics(bad, ["smash"])
            raise AssertionError("an undeclared label was scored")
        except ValueError:
            pass


def test_03_landing_metrics_worked_by_hand():
    rows = [
        {"truth_m": [0.0, 0.0], "pred_m": [3.0, 4.0], "uncertainty_m": 6.0, "truth_call": "IN",
         "pred_call": "IN"},
        {"truth_m": [0.0, 0.0], "pred_m": [0.0, 1.0], "uncertainty_m": 0.5, "truth_call": "IN",
         "pred_call": "OUT"},
        {"truth_m": [1.0, 1.0], "pred_m": None, "uncertainty_m": None, "truth_call": "OUT",
         "pred_call": None},
        {"truth_m": [1.0, 1.0], "pred_m": [1.0, 1.0], "uncertainty_m": 0.1, "truth_call": "OUT",
         "pred_call": "UNCERTAIN"},
        {"truth_m": None, "pred_m": [9.0, 9.0], "uncertainty_m": 0.1, "truth_call": None,
         "pred_call": "IN"}]
    m = TS.landing_metrics(rows)
    assert (m["observable_landings"], m["estimated"], m["abstained"]) == (4, 3, 1)
    assert m["error_m"]["median"] == 1.0 and m["error_m"]["max"] == 5.0
    assert m["within_stated_uncertainty"] == 0.6667
    c = m["line_calls"]
    assert (c["observable"], c["decided"], c["uncertain_or_none"]) == (4, 2, 2)
    assert (c["correct"], c["wrong"], c["accuracy_when_decided"]) == (1, 1, 0.5)
    e = TS.landing_metrics([])
    assert e["error_m"]["median"] is None and e["line_calls"]["accuracy_when_decided"] is None


def test_04_end_to_end_needs_the_contact_the_hitter_and_the_stroke():
    truth = [{"frame": 10, "hitter": 1, "stroke": "smash"}, {"frame": 40, "hitter": 2, "stroke": "lift"},
             {"frame": 70, "hitter": 1, "stroke": "drop"}, {"frame": 100, "hitter": 2, "stroke": "clear"}]
    pred = [{"frame": 11, "hitter": 1, "stroke": "smash"},       # right
            {"frame": 42, "hitter": 3, "stroke": "lift"},        # wrong hitter
            {"frame": 69, "hitter": None, "stroke": "drop"},     # abstained hitter
            {"frame": 300, "hitter": 2, "stroke": "clear"}]      # no such contact
    m = TS.end_to_end(truth, pred, 3)
    assert m["matched"] == 3 and m["false_contacts"] == 1 and m["missed_contacts"] == 1
    assert m["fully_correct_events"] == 1 and m["end_to_end_accuracy"] == 0.25
    assert m["contact_recall"] == 0.75 and m["contact_precision"] == 0.75
    # two unknowns are not an agreement
    assert TS.end_to_end([{"frame": 1, "hitter": "UNKNOWN", "stroke": "UNKNOWN"}],
                         [{"frame": 1, "hitter": "UNKNOWN", "stroke": "UNKNOWN"}],
                         0)["fully_correct_events"] == 0
    # one-to-one, nearest first: the far prediction may not also claim the contact
    assert TS.pair_contacts([{"frame": 10}], [{"frame": 12}, {"frame": 10}], 3) == [(0, 1)]


def test_05_synthetic_rows_can_never_read_as_production_accuracy():
    r = TS.report(TS.EVIDENCE_SYNTHETIC, overall={})
    assert r["production_accuracy"] is False and r["evidence_class"].startswith("SYNTHETIC")
    assert TS.report(TS.EVIDENCE_REAL)["production_accuracy"] is True
    for bad in (None, "", "ACCURATE"):
        try:
            TS.report(bad)
            raise AssertionError("an undeclared evidence class was accepted")
        except ValueError:
            pass


def test_06_the_synthetic_run_names_no_wrong_hitter_and_miscalls_only_on_a_displaced_court():
    """A displaced court passes every quad check, so a line call on it can be wrong: the known limit
    of the landing layer, named in its record (`uncertainty_excludes`). Nothing else may be wrong."""
    import trajectory_layers_evaluation as EV
    doc = EV.evaluate(seeds=12)
    assert doc["production_accuracy"] is False
    assert doc["stroke"].startswith("NOT_SCORED")
    bad = [w for w in doc["wrong_answers"]
           if w["layer"] == "hitter" or w["scenario"] != "court_displaced"]
    assert bad == [], bad[:5]
    over = doc["per_scenario"]
    assert over["clean/DOUBLES"]["hitter"]["attributed"] > 0
    assert over["clean/SINGLES"]["landing"]["estimated"] > 0
    assert over["clean/SINGLES"]["landing"]["error_m"]["max"] < 0.1
    for name in ("court_rotated", "court_mirrored"):
        for disc in ("SINGLES", "DOUBLES"):
            assert over["%s/%s" % (name, disc)]["hitter"]["attributed"] == 0, name
            assert over["%s/%s" % (name, disc)]["landing"]["estimated"] == 0, name
    assert over["shuttle_leaves_frame/SINGLES"]["landing"]["estimated"] == 0


def _mapping():
    with open(MAPPING, encoding="utf-8") as fh:
        return json.load(fh)


# BST's 12 merged types, written out: this file may not import the BST package (BST's isolation
# test forbids it), and BST's own test 01 holds these against upstream.
BST_MERGED_12 = ["放小球", "擋小球", "殺球", "挑球", "長球", "平球", "切球", "推球", "撲球", "勾球",
                 "發短球", "發長球"]


def test_07_the_mapping_covers_every_source_class_once_and_invents_nothing():
    doc = _mapping()
    assert doc["status"] == "PROPOSED_NOT_APPROVED_NOT_WIRED"
    targets = set(doc["targets"])
    assert targets == {"smash", "clear", "drop", "drive", "net_shot", "lift", "serve"}
    canon = {"short service", "long service", "clear", "drive", "drop", "lob", "net shot", "smash",
             "push/rush", "defensive shot"}
    assert [r["source"] for r in doc["canonical_10"]] and \
        {r["source"] for r in doc["canonical_10"]} == canon and len(doc["canonical_10"]) == 10
    assert [r["source"] for r in doc["bst_merged_12"]] == BST_MERGED_12, "BST's 12, in its order"
    rows = doc["canonical_10"] + doc["bst_merged_12"] + doc["other_labels"]
    for r in rows:
        assert r["match"] in ("EXACT", "APPROXIMATE", "UNSUPPORTED"), r
        assert r["rationale"], r
        if r["match"] == "UNSUPPORTED":
            assert r["target"] == "UNKNOWN", r
        else:
            assert r["target"] in targets, r
    by = {r["source"]: r for r in rows}
    # the classes whose definitions do not match stay unknown, whatever their names suggest
    for s in ("push/rush", "defensive shot", "擋小球", "推球", "撲球", "press", "未知球種"):
        assert by[s]["target"] == "UNKNOWN", s
    # serves are never split into types the model does not have
    assert by["short service"]["target"] == by["long service"]["target"] == "serve"
    assert not {r["target"] for r in rows} & {"high_serve", "low_serve", "flick_serve"}


def test_08_nothing_in_production_reads_the_mapping():
    name = os.path.basename(MAPPING)
    for top in ("src", "streamlit_app"):
        for dp, dn, fn in os.walk(os.path.join(ROOT, top)):
            dn[:] = [d for d in dn if d not in ("__pycache__", "tests")]
            for f in fn:
                if f.endswith(".py"):
                    text = open(os.path.join(dp, f), encoding="utf-8", errors="ignore").read()
                    assert name not in text, os.path.join(dp, f)


def test_09_the_regression_runner_lists_this_module():
    runner = open(os.path.join(ROOT, "scripts", "contact_stroke_tests.py"), encoding="utf-8").read()
    assert '"tests/test_trajectory_scoring.py"' in runner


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
