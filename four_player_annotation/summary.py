"""
A review summary for the project owner: what annotators and reviewers recorded, counted. It
resolves nothing - no majority vote, no mapping, no label chosen for anyone - and it is not
evidence about the world, only about the store it reads:

    events by review state      draft / needs review / reviewed (and the raw statuses)
    stroke labels               per draft label, plus UNKNOWN and UNRESOLVED (never a class)
    hitters                     per slot, plus UNKNOWN and UNRESOLVED, and why
    taxonomy review             examples flagged BETWEEN_CANDIDATES (with the pairs),
                                POSSIBLE_PUSH_RUSH, NOT_A_CANDIDATE_LABEL, DEFINITION_UNCLEAR
    disagreements               a reviewer's RETURN / REJECT with an alternative reading, from
                                the audit history (the event itself keeps the annotator's reading)

A SYNTHETIC store's summary says so in `evidence_status`: practice records are never evidence.
"""
from __future__ import annotations

import collections
from typing import Any, Dict, Optional

from four_player_annotation import schema as SC
from four_player_annotation import store as ST

REVIEW_STATE = {SC.DRAFT: "draft", SC.PENDING: "needs_review", SC.NEEDS_REVIEW: "needs_review",
                SC.VERIFIED: "reviewed", SC.REJECTED: "reviewed"}
PRACTICE = "SYNTHETIC_PRACTICE_NOT_EVIDENCE"
OBSERVED = "OBSERVED_IN_THIS_STORE_ONLY"


def _reading(hitter, status, label) -> str:
    stroke = label if status == SC.LABELLED else status
    return "hitter %s / stroke %s" % (hitter, stroke)


def review_summary(store: ST.Store, taxonomy: Dict[str, Any],
                   video_sha256: Optional[str] = None) -> Dict[str, Any]:
    events = store.events(video_sha256)
    labels = collections.Counter()
    labels_reviewed = collections.Counter()
    stroke_states = collections.Counter()
    hitters = collections.Counter()
    hitter_reasons = collections.Counter()
    stroke_reasons = collections.Counter()
    review = collections.Counter()
    pairs = collections.Counter()
    push_rush_resembles = collections.Counter()
    for e in events:
        review[REVIEW_STATE[e["status"]]] += 1
        if e["status"] == SC.REJECTED:
            continue                                   # a rejected candidate holds no stroke
        hitters[e["hitter"]] += 1
        if e["stroke_status"] == SC.LABELLED:
            labels[e["stroke_label"]] += 1
            if e["status"] == SC.VERIFIED:
                labels_reviewed[e["stroke_label"]] += 1
        else:
            stroke_states[e["stroke_status"]] += 1
        hu, su = e.get("hitter_uncertainty"), e.get("stroke_uncertainty")
        if hu:
            hitter_reasons[hu["reason"]] += 1
        if su:
            stroke_reasons[su["reason"]] += 1
            if su["reason"] == "BETWEEN_CANDIDATES":
                pairs[" / ".join(sorted(su["candidates"]))] += 1
            if su["reason"] == "POSSIBLE_PUSH_RUSH":
                push_rush_resembles.update(su["candidates"] or ["(none named)"])
    wanted = {e["event_id"] for e in events}
    disagreements = []
    for h in store.history():
        d = h.get("detail") or {}
        if h["action"] in ("REVIEW_RETURN", "REVIEW_REJECT") and d.get("suggestion") and \
                h.get("event_id") in wanted:
            a, s = d.get("annotated") or {}, d["suggestion"]
            a_stroke = (a.get("stroke_status"), a.get("stroke_label"))
            s_stroke = (s["stroke_status"], s.get("stroke_label")) if "stroke_status" in s \
                else a_stroke
            s_hitter = s.get("hitter", a.get("hitter"))
            disagreements.append({
                "event_id": h["event_id"], "decision": h["action"].split("_", 1)[1],
                "reviewer": h["actor"],
                "annotated": _reading(a.get("hitter"), *a_stroke),
                "suggested": _reading(s_hitter, *s_stroke),
                "hitter_differs": s_hitter != a.get("hitter"),
                "stroke_differs": s_stroke != a_stroke})
    return {
        "store_mode": store.mode,
        "evidence_status": PRACTICE if store.mode == ST.SYNTHETIC else OBSERVED,
        "taxonomy": {"id": taxonomy["id"], "version": taxonomy["version"],
                     "status": taxonomy["status"]},
        "events": len(events),
        "by_review_state": {k: review[k] for k in ("draft", "needs_review", "reviewed")},
        "stroke_labels": {lab: labels[lab] for lab in taxonomy["labels"]},
        "stroke_labels_reviewed": {lab: labels_reviewed[lab] for lab in taxonomy["labels"]},
        "stroke_not_labelled": {k: stroke_states[k] for k in (SC.UNKNOWN, SC.UNRESOLVED)},
        "hitters": {k: hitters[k] for k in SC.HITTER_VALUES},
        "hitter_uncertainty_reasons": dict(hitter_reasons),
        "stroke_uncertainty_reasons": dict(stroke_reasons),
        "taxonomy_review": {
            "flagged": sum(stroke_reasons[r] for r in SC.TAXONOMY_REVIEW_REASONS),
            "by_reason": {r: stroke_reasons[r] for r in SC.TAXONOMY_REVIEW_REASONS},
            "between_candidates": dict(pairs.most_common()),
            "possible_push_rush_resembles": dict(push_rush_resembles.most_common())},
        "disagreements": disagreements,
        "resolved_automatically": 0,
        "note": ("Counts of what people recorded in this store. Nothing is resolved or mapped "
                 "here, and a count of zero means 'not recorded here', not 'does not occur'."),
    }
