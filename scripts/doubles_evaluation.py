"""
Score hitter, stroke and landing predictions on independently labelled doubles footage.

    python -X utf8 scripts/doubles_evaluation.py --truth truth.jsonl --pred pred.jsonl --out out.json

Refuses (exit 3) unless the rights records clear every video named in the truth file for
`evaluation`. Today no such file or video exists, so with no arguments it prints the blocker. It
never creates ground truth, and a synthetic row is refused, so its figures can only be real ones.

A TRUTH ROW   {"event_id", "video_sha256", "match_id", "camera_view", "condition", "frame",
               "hitter", "stroke", "landing_m": [x, y] or null, "line_call": IN/OUT or null}
A PRED ROW    {"event_id", "hitter", "stroke", "landing_m", "uncertainty_m", "line_call"}

STROKE, THREE WAYS (fixed before any real result exists)
    stroke                       the label shown against the true label, whoever it was read from
    stroke_given_correct_hitter  only the events whose hitter was attributed correctly: what the
                                 classifier does when it is given the right player
    stroke_on_wrong_hitter       events where a stroke was named for a player who did not hit:
                                 counted apart, never scored as a correct stroke of the true hitter
    A true label outside the classes (UNKNOWN, or a stroke the taxonomy does not cover, such as a
    block) is not scored as any class: `stroke_truth_outside_taxonomy` says how often the model
    named a class there anyway. Every figure is also grouped by the true hitter (`player`).

RULE-BASED PREDICTIONS (src/doubles_stroke/rules.py)
    A pred row may carry `rule_id` and `classifier_mode`; `rule_predictions(block)` turns the
    `hitter_stroke_rules` block into such rows. When any row has a `rule_id` key the report adds
    `rule_coverage`: how many labelled events a rule named a stroke for, and for each rule how
    often it fired, on which true labels, and how often it was right on the correct hitter. The
    rules and the TCN are scored by the same function, from separate pred files, so the two can be
    compared on the same truth.

ROWS THAT WOULD BE SCORED WRONGLY ARE REFUSED (2026-11-02)
    A repeated event id, a truth row without `hitter` or `stroke`, hitter ids from two different
    spaces (the annotation's slots A-D against the pipeline's track numbers), or predictions that
    share no event id with the truth (the detector's ids against the annotation's) raise
    ValueError. A truth hitter that is UNKNOWN, UNRESOLVED or null was not annotated: it is never
    counted as a wrong attribution, and `truth_hitter_not_annotated` counts such events. A truth
    row's `player_key` (match and slot), when given, is the per-player group, so slot A in two
    matches is two players. This scorer joins rows by event id; pairing the annotation's contacts
    with detected ones, and the strict real-footage figures (a stroke on a wrong hitter is never
    credited), are src/doubles_stroke/footage_evaluation.py's.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.eval import trajectory_scoring as TS                              # noqa: E402

GROUPS = ("match_id", "camera_view", "condition", "player")
NOT_ANNOTATED = (None, TS.UNKNOWN, "UNRESOLVED")


def _lines(path: str) -> List[Dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return [json.loads(x) for x in fh if x.strip()]


def refused_videos(truth: Sequence[Dict[str, Any]], check=None) -> List[str]:
    """The sha256 prefixes the records do not clear for evaluation. Reads no video."""
    if check is None:
        from streamlit_app.services import video_eligibility_service as VE
        check = lambda sha: VE.records_clear(sha, "evaluation")          # noqa: E731
    shas = sorted({str(r.get("video_sha256") or "") for r in truth})
    return [s[:12] or "NO_SHA256" for s in shas if not s or not check(s)]


def rule_predictions(block: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The rule layer's records as pred rows. The hitter is the attributed TRACK: mapping tracks to
    annotated players is the truth file's job, never guessed here."""
    rows = []
    for rec in (block or {}).get("records") or []:
        named = rec.get("status") == "CLASSIFIED"
        track = rec.get("hitter_track_id")
        rows.append({"event_id": rec.get("event_id"),
                     "hitter": track if isinstance(track, int) else None,
                     "stroke": rec.get("stroke") if named else TS.UNKNOWN,
                     "rule_id": rec.get("rule_id") if named else None,
                     "abstention_reason": None if named else rec.get("abstention_reason"),
                     "classifier_mode": rec.get("classifier_mode"),
                     "classifier_version": rec.get("classifier_version")})
    return rows


def rule_coverage(truth: Sequence[Dict[str, Any]], pred: Sequence[Dict[str, Any]],
                  classes: Sequence[str]) -> Optional[Dict[str, Any]]:
    """Per rule: fired, the true labels it fired on, and right on the correct hitter. None when
    the predictions are not rule-based."""
    if not any("rule_id" in p for p in pred):
        return None
    by_id = {r["event_id"]: r for r in pred}
    labelled = [t for t in truth if t["stroke"] in classes]
    rules: Dict[str, Dict[str, Any]] = {}
    why: Dict[str, int] = {}
    named = 0
    for t in labelled:
        p = by_id.get(t["event_id"]) or {}
        rid = p.get("rule_id")
        if rid is None or TS._abstained(p.get("stroke")):
            key = str(p.get("abstention_reason") or "NO_PREDICTION")
            why[key] = why.get(key, 0) + 1
            continue
        named += 1
        r = rules.setdefault(rid, {"fired": 0, "true_labels": {}, "right_on_correct_hitter": 0,
                                   "on_wrong_hitter": 0})
        r["fired"] += 1
        r["true_labels"][t["stroke"]] = r["true_labels"].get(t["stroke"], 0) + 1
        if p.get("hitter") != t["hitter"]:
            r["on_wrong_hitter"] += 1
        elif p.get("stroke") == t["stroke"]:
            r["right_on_correct_hitter"] += 1
    for r in rules.values():
        r["precision_on_correct_hitter"] = TS._ratio(r["right_on_correct_hitter"],
                                                     r["fired"] - r["on_wrong_hitter"])
    return {"labelled_events": len(labelled), "named_by_a_rule": named,
            "coverage": TS._ratio(named, len(labelled)), "by_rule": rules,
            "abstention_reasons": why}


def _id_kind(v: Any) -> str:
    return "int" if isinstance(v, int) and not isinstance(v, bool) else type(v).__name__


def check_rows(truth: Sequence[Dict[str, Any]], pred: Sequence[Dict[str, Any]]) -> None:
    """Raise ValueError for rows this scorer would otherwise score wrongly without a sound."""
    for name, rows in (("TRUTH", truth), ("PREDICTION", pred)):
        ids = [r.get("event_id") for r in rows]
        if len(ids) != len(set(ids)):
            raise ValueError("%s_EVENT_ID_REPEATED" % name)
    lacking = [t.get("event_id") for t in truth
               if not all(k in t for k in ("event_id", "hitter", "stroke"))]
    if lacking:
        raise ValueError("TRUTH_ROW_MISSING_A_FIELD: %s" % lacking[:5])
    th = {_id_kind(t["hitter"]) for t in truth if t["hitter"] not in NOT_ANNOTATED}
    ph = {_id_kind(p.get("hitter")) for p in pred if p.get("hitter") not in NOT_ANNOTATED}
    if th and ph and th != ph:
        raise ValueError("HITTER_IDS_IN_DIFFERENT_SPACES: truth %s, prediction %s"
                         % (sorted(th), sorted(ph)))
    if truth and pred and not ({p.get("event_id") for p in pred} &
                               {t["event_id"] for t in truth}):
        raise ValueError("NO_PREDICTION_SHARES_AN_EVENT_ID_WITH_THE_TRUTH")


def score(truth: Sequence[Dict[str, Any]], pred: Sequence[Dict[str, Any]],
          classes: Sequence[str]) -> Dict[str, Any]:
    """Every figure the evaluation names, overall and grouped."""
    check_rows(truth, pred)
    by_id = {r["event_id"]: r for r in pred}
    hitter, stroke, outside, landing = [], [], [], []
    not_annotated = 0
    for t in truth:
        p = by_id.get(t["event_id"]) or {}
        tags = {k: t.get(k) for k in GROUPS if k != "player"}
        tags["player"] = t.get("player_key") or t.get("hitter")
        known = t["hitter"] not in NOT_ANNOTATED
        not_annotated += not known
        hitter_right = known and not TS._abstained(p.get("hitter")) and p.get("hitter") == t["hitter"]
        hitter_wrong = known and not TS._abstained(p.get("hitter")) and p.get("hitter") != t["hitter"]
        if known:
            hitter.append({"truth": t["hitter"], "pred": p.get("hitter"), **tags})
        row = {"truth": t["stroke"], "pred": p.get("stroke"), "hitter_right": hitter_right,
               "hitter_wrong": hitter_wrong, **tags}
        (stroke if t["stroke"] in classes else outside).append(row)
        landing.append({"truth_m": t.get("landing_m"), "pred_m": p.get("landing_m"),
                        "uncertainty_m": p.get("uncertainty_m"), "truth_call": t.get("line_call"),
                        "pred_call": p.get("line_call"), **tags})
    on_wrong = [r for r in stroke + outside if r["hitter_wrong"] and not TS._abstained(r["pred"])]
    return TS.report(
        TS.EVIDENCE_REAL,
        hitter=TS.hitter_metrics(hitter), truth_hitter_not_annotated=not_annotated,
        stroke=TS.stroke_metrics(stroke, classes),
        stroke_given_correct_hitter=TS.stroke_metrics([r for r in stroke if r["hitter_right"]],
                                                      classes),
        stroke_on_wrong_hitter={"named": len(on_wrong),
                                "label_equal_to_the_true_hitters": sum(
                                    1 for r in on_wrong if r["pred"] == r["truth"]),
                                "note": "a stroke read from a player who did not hit; never "
                                        "counted as a correct stroke of the true hitter"},
        stroke_truth_outside_taxonomy={
            "events": len(outside),
            "named_by_model": sum(1 for r in outside if not TS._abstained(r["pred"])),
            "true_labels": sorted({str(r["truth"]) for r in outside})},
        landing=TS.landing_metrics(landing), calibration=TS.uncertainty_calibration(landing),
        labelled=TS.label_counts(stroke, classes),
        rule_coverage=rule_coverage(truth, pred, classes),
        by_group={"hitter": TS.grouped(hitter, GROUPS, TS.hitter_metrics),
                  "stroke": TS.grouped(stroke, GROUPS, lambda r: TS.stroke_metrics(r, classes)),
                  "landing": TS.grouped(landing, GROUPS, TS.landing_metrics)})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth")
    ap.add_argument("--pred")
    ap.add_argument("--classes", help="comma-separated, from the owner-approved taxonomy")
    ap.add_argument("--out")
    a = ap.parse_args(argv)
    if not a.truth or not a.pred or not a.classes or not a.out:
        print(json.dumps({"verdict": "BLOCKED", "metrics": "NOT_MEASURED", "reason":
                          "NO_INDEPENDENTLY_ANNOTATED_DOUBLES_GROUND_TRUTH_SUPPLIED"}, indent=1))
        return 3
    truth = _lines(a.truth)
    if any(r.get("synthetic") for r in truth):
        print(json.dumps({"verdict": "BLOCKED", "reason": "SYNTHETIC_ROWS_ARE_NOT_GROUND_TRUTH"}))
        return 3
    from src.doubles_stroke import training as TR
    tax = TR.approved_taxonomy()
    if tax["status"] != TR.PASS or a.classes.split(",") != list(tax["labels"]):
        print(json.dumps({"verdict": "BLOCKED", "reason": "TAXONOMY_NOT_APPROVED"
                          if tax["status"] != TR.PASS else
                          "CLASSES_ARE_NOT_THE_APPROVED_TAXONOMY_IN_ORDER"}))
        return 3
    refused = refused_videos(truth)
    if refused or not truth:
        print(json.dumps({"verdict": "BLOCKED", "reason": "VIDEO_NOT_CLEARED_FOR_EVALUATION",
                          "refused": refused}, indent=1))
        return 3
    try:
        doc = score(truth, _lines(a.pred), a.classes.split(","))
    except ValueError as exc:
        print(json.dumps({"verdict": "REFUSED", "reason": str(exc)}))
        return 3
    with open(a.out, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(doc, fh, indent=1)
    print(json.dumps({"verdict": "SCORED", "out": a.out}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
