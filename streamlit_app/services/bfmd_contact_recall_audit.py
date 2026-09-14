"""
Phase 18B - why do BFMD hit annotations and project contact events disagree?

WHAT THIS MODULE IS ALLOWED TO DO
    Look. Nothing here detects, promotes, re-grades, re-times or repairs anything. Every
    function reads completed pipeline output and reports what it finds. The production
    matching window is untouched; this module's wider DIAGNOSTIC window exists so that a
    near-miss can be SEEN, and a near-miss that is seen is still a near-miss.

THE DISTINCTION THAT MAKES THAT SAFE
    `diagnostic_nearest` finds the closest project event within a generous span. That is
    an OBSERVATION about distance. `bfmd_dataset_service.contact_bridge` decides what
    counts as a match, using the production window, and this module never writes to it.
    A reader who confuses the two would conclude that widening a diagnostic window
    improved recall, which is exactly backwards.

WHY THIS PHASE EXISTS AT ALL
    The first measurement said 4 of 104 BFMD shots matched a project contact event. That
    number was wrong, and wrong for a reason worth recording: the harness let every rally
    of a match overwrite the previous rally's output, so the corpus was one rally's events
    repeated N times. On per-rally output the same measurement is an order of magnitude
    different. The lesson is in the code as well as the prose: `project_events` is read
    per rally, and `duplicate_event_audit` exists to make a recurrence loud.
"""
from __future__ import annotations

import collections
import glob
import io
import json
import os
import statistics
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import bfmd_dataset_service as DS            # noqa: E402
from streamlit_app.services import shot_event_service as SE              # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402

SERVICE_VERSION = "bfmd_contact_recall_audit/1"

# The production window is DS.CONTACT_WINDOW_FRAMES and is not touched. This wider span
# is for diagnosis only: it lets a shot 40 frames from an event be reported as "40 frames
# away" rather than as "nothing nearby", which are different findings.
DIAGNOSTIC_WINDOW_FRAMES = 90

# ==================================================================== categories
TEMPORAL_MISMATCH = "TEMPORAL_MISMATCH"
PROJECT_EVENT_NOT_DETECTED = "PROJECT_EVENT_NOT_DETECTED"
PROJECT_EVENT_REJECTED = "PROJECT_EVENT_REJECTED"
PROJECT_EVENT_AMBIGUOUS = "PROJECT_EVENT_AMBIGUOUS"
NO_NEARBY_PROJECT_EVENT = "NO_NEARBY_PROJECT_EVENT"
SEMANTIC_DIFFERENCE_POSSIBLE = "SEMANTIC_DIFFERENCE_POSSIBLE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
MATCHED = "MATCHED"
EXPLANATIONS = (MATCHED, TEMPORAL_MISMATCH, PROJECT_EVENT_NOT_DETECTED,
                PROJECT_EVENT_REJECTED, PROJECT_EVENT_AMBIGUOUS,
                NO_NEARBY_PROJECT_EVENT, SEMANTIC_DIFFERENCE_POSSIBLE,
                INSUFFICIENT_EVIDENCE)

SIX = DS.SIX_SOURCE_LABELS


def _events_by_match() -> Dict[str, List[dict]]:
    out = {}
    for match in DS._processed_matches():
        out[match] = DS.project_events(match)
    return out


def duplicate_event_audit() -> Dict[str, Any]:
    """
    Are any two project events sitting on the same frame?

    This is the defect that produced the first, wrong recall number: rally outputs
    collided, so one rally's events were read once per rally and the corpus looked like
    dozens of copies of a single frame. A recurrence must be loud, not subtle.
    """
    rows = []
    total_dupes = 0
    for match, events in _events_by_match().items():
        byframe = collections.defaultdict(list)
        for e in events:
            byframe[e.get("peak_frame")].append(e)
        dupes = {f: len(v) for f, v in byframe.items() if len(v) > 1}
        total_dupes += len(dupes)
        rows.append({"match_id": match, "events": len(events),
                     "distinct_peak_frames": len(byframe),
                     "frames_with_more_than_one_event": len(dupes),
                     "worst_multiplicity": max(dupes.values()) if dupes else 1})
    return {
        "service_version": SERVICE_VERSION,
        "per_match": rows,
        "frames_with_duplicates": total_dupes,
        "clean": total_dupes == 0,
        "why_this_is_checked": (
            "Rally outputs once collided on a shared session id, so every rally of a "
            "match overwrote the previous one and the corpus read as N copies of one "
            "rally. The first recall measurement was computed from that and was wrong by "
            "an order of magnitude."),
    }


def diagnostic_nearest(events: Sequence[dict], frame: int) -> Dict[str, Any]:
    """
    The closest project event to a frame, within the DIAGNOSTIC span. Observation only.

    Returns before/after separately, because a systematic offset looks completely
    different from symmetric jitter and the two have different causes.
    """
    before = after = None
    for e in events:
        pf = e.get("peak_frame")
        if pf is None:
            continue
        d = pf - frame
        if abs(d) > DIAGNOSTIC_WINDOW_FRAMES:
            continue
        if d <= 0 and (before is None or d > before[1]):
            before = (e, d)
        if d >= 0 and (after is None or d < after[1]):
            after = (e, d)
    nearest = None
    if before and after:
        nearest = before if abs(before[1]) <= abs(after[1]) else after
    else:
        nearest = before or after
    return {
        "nearest_event": nearest[0] if nearest else None,
        "nearest_distance": nearest[1] if nearest else None,
        "before_event": before[0] if before else None,
        "before_distance": before[1] if before else None,
        "after_event": after[0] if after else None,
        "after_distance": after[1] if after else None,
        "side": ("BOTH" if before and after else
                 "BEFORE" if before else "AFTER" if after else "NONE"),
        "is_diagnostic_only": True,
    }


def _frame_evidence(match: str, frame: int) -> Dict[str, Any]:
    """Perception evidence the project recorded at one frame. Read, never derived."""
    ckpt = DS._read(os.path.join(DS.BFMD_OUT, match, "_checkpoint.json")) or {}
    for entry in (ckpt.get("rallies") or {}).values():
        if entry.get("status") != "PROCESSED":
            continue
        if not (entry["processed_start_frame"] <= frame <= entry["processed_end_frame"]):
            continue
        path = os.path.join(ROOT, entry.get("records_path") or "")
        if not os.path.exists(path):
            continue
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if rec.get("frame_index") != frame:
                    continue
                players = rec.get("players") or []
                posed = sum(1 for p in players
                            if isinstance(p.get("pose"), dict)
                            and p["pose"].get("keypoints"))
                return {
                    "racket_status": ("PRESENT" if rec.get("rackets") else "ABSENT"),
                    "racket_count": len(rec.get("rackets") or []),
                    "shuttle_status": ("PRESENT"
                                       if (rec.get("shuttle") or {}).get("bbox")
                                       else "ABSENT"),
                    "court_status": ("VALID" if (rec.get("court") or {}).get("valid")
                                     else "INVALID"),
                    "player_count": len(players),
                    "posed_players": posed,
                }
    return {"racket_status": DS.NOT_MEASURED, "racket_count": None,
            "shuttle_status": DS.NOT_MEASURED, "court_status": DS.NOT_MEASURED,
            "player_count": None, "posed_players": None}


def _explain(row: Dict[str, Any], nearest: Dict[str, Any],
             evidence: Dict[str, Any]) -> str:
    """
    An evidence category, never a verdict about who is right.

    Nothing here concludes that BFMD is wrong or that the detector is wrong. Where the
    evidence does not decide, the category says so.
    """
    if row["MATCH_STATUS"] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW):
        return MATCHED
    ev = nearest.get("nearest_event")
    if ev is None:
        if evidence.get("racket_status") == "ABSENT" or \
                evidence.get("shuttle_status") == "ABSENT":
            return PROJECT_EVENT_NOT_DETECTED
        return NO_NEARBY_PROJECT_EVENT
    status = ev.get("contact_status")
    distance = abs(nearest.get("nearest_distance") or 0)
    if status == SE.CONTACT_AMBIGUOUS:
        return PROJECT_EVENT_AMBIGUOUS
    if status == SE.CONTACT_REJECTED:
        return PROJECT_EVENT_REJECTED
    if status == SE.CONTACT_CANDIDATE and distance > DS.CONTACT_WINDOW_FRAMES:
        return TEMPORAL_MISMATCH
    return INSUFFICIENT_EVIDENCE


def shot_table() -> Dict[str, Any]:
    """The shot-level audit table: one row per BFMD shot inside a processed window."""
    bridge = DS.contact_bridge()
    events = _events_by_match()
    features = {}
    for match in events:
        for r in DS.feature_records(match)["rows"]:
            features[r["event_id"]] = r

    rows = []
    for row in bridge["rows"]:
        if row["MATCH_STATUS"] == DS.PROJECT_EVENT_UNAVAILABLE:
            continue
        match = row["MATCH_ID"]
        frame = row["BFMD_HIT_FRAME"]
        nearest = diagnostic_nearest(events.get(match, ()), frame)
        evidence = _frame_evidence(match, frame)
        ev = nearest.get("nearest_event") or {}
        feat = features.get(row.get("PROJECT_CONTACT_EVENT_ID")) or {}
        rows.append({
            "match_id": match,
            "bfmd_rally_grouping_key": None,
            "shot_id": row["BFMD_SHOT_ID"],
            "source_label": row["SOURCE_LABEL"],
            "bfmd_hit_frame": frame,
            "bfmd_timestamp_seconds": round(frame / 30.0, 4),
            "nearest_project_contact_event": ev.get("event_id"),
            "nearest_project_contact_frame": ev.get("peak_frame"),
            "nearest_frame_difference": nearest.get("nearest_distance"),
            "nearest_side": nearest.get("side"),
            "before_distance": nearest.get("before_distance"),
            "after_distance": nearest.get("after_distance"),
            "nearest_contact_status": ev.get("contact_status"),
            "project_contact_status": row.get("CONTACT_STATUS"),
            "player_attribution_status": ev.get("attribution_status"),
            "racket_status": evidence["racket_status"],
            "shuttle_status": evidence["shuttle_status"],
            "court_status": evidence["court_status"],
            "trajectory_status": (ev.get("trajectory") or {}).get("status"),
            "feature_record_status": feat.get("feature_status"),
            "feature_count": feat.get("base_feature_count"),
            "production_match_status": row["MATCH_STATUS"],
            "final_match_category": _explain(row, nearest, evidence),
        })
    return {
        "service_version": SERVICE_VERSION,
        "diagnostic_window_frames": DIAGNOSTIC_WINDOW_FRAMES,
        "production_window_frames": DS.CONTACT_WINDOW_FRAMES,
        "the_two_windows_are_different": (
            "The diagnostic span only decides what gets REPORTED as nearby. What counts "
            "as a match is still the production window, and this module cannot change it."),
        "explanations": EXPLANATIONS,
        "rows": rows,
        "shots": len(rows),
        "category_counts": dict(collections.Counter(
            r["final_match_category"] for r in rows)),
        "production_status_counts": dict(collections.Counter(
            r["production_match_status"] for r in rows)),
    }


def temporal_distances(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Distance distribution, and whether the misses look like a systematic offset."""
    table = table or shot_table()
    rows = table["rows"]
    distances = [r["nearest_frame_difference"] for r in rows
                 if r["nearest_frame_difference"] is not None]
    absd = [abs(d) for d in distances]

    buckets = collections.Counter()
    for d in absd:
        if d <= 5:
            buckets[str(d)] += 1
        elif d <= 10:
            buckets["6-10"] += 1
        elif d <= 15:
            buckets["11-15"] += 1
        elif d <= 30:
            buckets["16-30"] += 1
        else:
            buckets[">30"] += 1
    buckets["none"] = sum(1 for r in rows if r["nearest_frame_difference"] is None)

    signed = [d for d in distances]
    return {
        "service_version": SERVICE_VERSION,
        "distribution_abs_frames": dict(buckets),
        "median_abs": statistics.median(absd) if absd else None,
        "mean_abs": round(statistics.fmean(absd), 3) if absd else None,
        "p90_abs": (sorted(absd)[int(0.9 * (len(absd) - 1))] if absd else None),
        "max_abs": max(absd) if absd else None,
        "signed_median": statistics.median(signed) if signed else None,
        "signed_mean": round(statistics.fmean(signed), 3) if signed else None,
        "side_counts": dict(collections.Counter(r["nearest_side"] for r in rows)),
        "systematic_offset": _offset_verdict(signed),
        "production_window_unchanged": DS.CONTACT_WINDOW_FRAMES,
    }


def _offset_verdict(signed: Sequence[int]) -> Dict[str, Any]:
    """
    Does the signed distance look like a constant offset or like jitter?

    A constant offset would mean the two layers disagree about WHEN a contact is, which
    is a synchronisation or definition question. Jitter around zero means they agree and
    differ only in precision. The verdict is reported, never corrected.
    """
    if not signed:
        return {"verdict": INSUFFICIENT_EVIDENCE, "n": 0}
    mean = statistics.fmean(signed)
    med = statistics.median(signed)
    n = len(signed)
    consistent = abs(mean) > 3 and abs(med) > 3
    return {
        "verdict": ("SYSTEMATIC_OFFSET_POSSIBLE" if consistent
                    else "NO_SYSTEMATIC_OFFSET_DETECTED"),
        "n": n,
        "signed_mean": round(mean, 3),
        "signed_median": med,
        "threshold": "abs(mean) > 3 and abs(median) > 3 frames",
        "not_corrected": (
            "No frame is shifted on this evidence. A consistent offset may be a "
            "synchronisation difference or a definitional one - where a corpus marks the "
            "moment of contact versus where a detector's support peaks - and telling "
            "those apart needs independent validation this audit does not have."),
    }


def class_breakdown(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Per source label. BLOCK is reported separately and DEFENCE stays unestablished."""
    table = table or shot_table()
    rows = table["rows"]
    out = []
    for label in SIX:
        group = [r for r in rows if r["source_label"] == label]
        out.append({
            "CLASS": label,
            "BFMD_SHOTS": len(group),
            "PROJECT_CANDIDATES_NEARBY": sum(
                1 for r in group
                if r["nearest_contact_status"] == SE.CONTACT_CANDIDATE),
            "MATCHED": sum(1 for r in group
                           if r["production_match_status"] in
                           (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW)),
            "AMBIGUOUS": sum(1 for r in group
                             if r["production_match_status"] == DS.AMBIGUOUS),
            "REJECTED": sum(1 for r in group
                            if r["nearest_contact_status"] == SE.CONTACT_REJECTED),
            "UNMATCHED": sum(1 for r in group
                             if r["production_match_status"] == DS.UNMATCHED),
        })
    block = [r for r in rows if r["source_label"] == "block"]
    return {
        "service_version": SERVICE_VERSION,
        "rows": out,
        "block": {"CLASS": "block", "BFMD_SHOTS": len(block),
                  "mapped_to_defence": False},
        "defence": DS.DEFENCE_STATE,
        "defence_note": BF.WHY_BLOCK_IS_NOT_DEFENCE,
    }


def rally_breakdown(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Per processed rally. This is contact correspondence, not classifier accuracy."""
    table = table or shot_table()
    per = collections.defaultdict(lambda: {"shots": 0, "matched": 0, "unmatched": 0,
                                           "ambiguous": 0})
    frame_to_rally = {}
    for match in DS._processed_matches():
        ckpt = DS._read(os.path.join(DS.BFMD_OUT, match, "_checkpoint.json")) or {}
        for key, entry in (ckpt.get("rallies") or {}).items():
            if entry.get("status") != "PROCESSED":
                continue
            frame_to_rally[(match, entry["processed_start_frame"],
                            entry["processed_end_frame"])] = key

    events_per_rally = collections.Counter()
    for match, events in _events_by_match().items():
        for e in events:
            events_per_rally[(match, e.get("_rally_key"))] += 1

    for row in table["rows"]:
        key = None
        for (m, lo, hi), rk in frame_to_rally.items():
            if m == row["match_id"] and lo <= row["bfmd_hit_frame"] <= hi:
                key = (m, rk)
                break
        if key is None:
            continue
        cell = per[key]
        cell["shots"] += 1
        if row["production_match_status"] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW):
            cell["matched"] += 1
        elif row["production_match_status"] == DS.AMBIGUOUS:
            cell["ambiguous"] += 1
        else:
            cell["unmatched"] += 1

    rows = []
    for (match, rk), cell in sorted(per.items()):
        rows.append({
            "match_id": match, "rally_key": rk,
            "BFMD_SHOTS": cell["shots"],
            "PROJECT_CONTACT_EVENTS": events_per_rally.get((match, rk), 0),
            "MATCHED": cell["matched"],
            "AMBIGUOUS": cell["ambiguous"],
            "UNMATCHED": cell["unmatched"],
            "MATCH_RATE": (round(cell["matched"] / cell["shots"], 4)
                           if cell["shots"] else None),
        })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "this_is_contact_correspondence_not_accuracy": (
            "MATCH_RATE is how often a BFMD annotation and a project contact candidate "
            "refer to the same moment. It says nothing about whether either is correct, "
            "and it is not a classifier score."),
    }


def match_breakdown(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Per processed match. No extrapolation to unprocessed matches."""
    table = table or shot_table()
    per = collections.defaultdict(lambda: {"shots": 0, "matched": 0, "unmatched": 0,
                                           "ambiguous": 0})
    for row in table["rows"]:
        cell = per[row["match_id"]]
        cell["shots"] += 1
        if row["production_match_status"] in (DS.EXACT_MATCH, DS.WITHIN_ALLOWED_WINDOW):
            cell["matched"] += 1
        elif row["production_match_status"] == DS.AMBIGUOUS:
            cell["ambiguous"] += 1
        else:
            cell["unmatched"] += 1
    events = {m: len(v) for m, v in _events_by_match().items()}
    rows = []
    for match, cell in sorted(per.items()):
        rows.append({
            "match_id": match,
            "BFMD_SHOTS": cell["shots"],
            "PROJECT_CONTACT_EVENTS": events.get(match, 0),
            "MATCHED": cell["matched"],
            "AMBIGUOUS": cell["ambiguous"],
            "UNMATCHED": cell["unmatched"],
            "CONTACT_CORRESPONDENCE_RATE": (round(cell["matched"] / cell["shots"], 4)
                                            if cell["shots"] else None),
        })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "no_extrapolation": (
            "These rates describe the rallies actually processed in these matches. They "
            "are not projected onto unprocessed rallies or unprocessed matches."),
    }


def matched_examples(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """The matched shots in full, and whether they look representative."""
    table = table or shot_table()
    matched = [r for r in table["rows"]
               if r["production_match_status"] in (DS.EXACT_MATCH,
                                                   DS.WITHIN_ALLOWED_WINDOW)]
    labels = collections.Counter(r["source_label"] for r in matched)
    all_labels = collections.Counter(r["source_label"] for r in table["rows"])
    return {
        "service_version": SERVICE_VERSION,
        "matched_count": len(matched),
        "rows": [{
            "BFMD_LABEL": r["source_label"],
            "BFMD_FRAME": r["bfmd_hit_frame"],
            "PROJECT_EVENT_FRAME": r["nearest_project_contact_frame"],
            "FRAME_DELTA": r["nearest_frame_difference"],
            "PROJECT_CONTACT_STATUS": r["nearest_contact_status"],
            "PLAYER": r["player_attribution_status"],
            "FEATURE_COMPLETENESS": r["feature_count"],
            "match_id": r["match_id"],
        } for r in matched],
        "label_distribution_matched": dict(labels),
        "label_distribution_all": dict(all_labels),
        "representative": _representativeness(labels, all_labels),
    }


def _representativeness(matched: collections.Counter,
                        overall: collections.Counter) -> Dict[str, Any]:
    """Whether matched shots over-represent any label. Reported, not corrected."""
    if not matched or not overall:
        return {"verdict": INSUFFICIENT_EVIDENCE, "n": sum(matched.values())}
    total_m = sum(matched.values())
    total_a = sum(overall.values())
    skew = {}
    for label in overall:
        share_a = overall[label] / total_a
        share_m = matched.get(label, 0) / total_m if total_m else 0
        skew[label] = round(share_m - share_a, 4)
    worst = max(skew.items(), key=lambda kv: abs(kv[1])) if skew else (None, 0)
    return {
        "verdict": ("SMALL_SAMPLE" if total_m < 30 else
                    "SKEWED" if abs(worst[1]) > 0.2 else "BROADLY_REPRESENTATIVE"),
        "matched_n": total_m,
        "share_difference_by_label": skew,
        "largest_skew": {"label": worst[0], "difference": worst[1]},
    }


def bottleneck_comparison(table: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    Is the contact event the bottleneck, or the feature extraction?

    Measured, not argued: how many shots reach a project contact event, and of those, how
    many reach a feature vector.
    """
    table = table or shot_table()
    rows = table["rows"]
    reached_contact = [r for r in rows
                       if r["production_match_status"] in (DS.EXACT_MATCH,
                                                            DS.WITHIN_ALLOWED_WINDOW)]
    with_features = [r for r in reached_contact if (r["feature_count"] or 0) > 0]
    complete = [r for r in reached_contact if (r["feature_count"] or 0) == 19]
    return {
        "service_version": SERVICE_VERSION,
        "bfmd_shots_in_processed_windows": len(rows),
        "reached_a_project_contact_event": len(reached_contact),
        "reached_a_feature_vector": len(with_features),
        "reached_a_complete_feature_vector": len(complete),
        "contact_retention": (round(len(reached_contact) / len(rows), 4)
                              if rows else None),
        "feature_retention_given_contact": (
            round(len(with_features) / len(reached_contact), 4)
            if reached_contact else None),
        "dominant_bottleneck": _bottleneck(len(rows), len(reached_contact),
                                           len(with_features)),
    }


def _bottleneck(shots: int, contacts: int, features: int) -> Dict[str, Any]:
    if not shots:
        return {"verdict": INSUFFICIENT_EVIDENCE}
    contact_loss = 1 - (contacts / shots)
    feature_loss = 1 - (features / contacts) if contacts else 1.0
    return {
        "verdict": ("CONTACT_EVENT" if contact_loss >= feature_loss
                    else "FEATURE_EXTRACTION"),
        "contact_stage_loss": round(contact_loss, 4),
        "feature_stage_loss": round(feature_loss, 4),
        "reading": ("Each figure is the share lost AT that stage, not overall. The larger "
                    "one is where the corpus is actually being spent."),
    }


def audit() -> Dict[str, Any]:
    """Everything, in one payload."""
    table = shot_table()
    return {
        "service_version": SERVICE_VERSION,
        "is_a_sample_measurement": True,
        "sample_note": (
            "Counts describe the rallies processed at audit time and are not projected "
            "onto the rest of the corpus."),
        "duplicate_event_audit": duplicate_event_audit(),
        "shots": table["shots"],
        "category_counts": table["category_counts"],
        "production_status_counts": table["production_status_counts"],
        "temporal": temporal_distances(table),
        "classes": class_breakdown(table),
        "rallies": rally_breakdown(table),
        "matches": match_breakdown(table),
        "matched_examples": matched_examples(table),
        "bottleneck": bottleneck_comparison(table),
        "production_pipeline_unchanged": True,
        "future_investigation": FUTURE_INVESTIGATION,
    }


# Proposals only. Nothing here is implemented in this phase, and none of it may be
# implemented to raise a BFMD number - each would have to be justified on the project's
# own terms first.
FUTURE_INVESTIGATION = (
    {"id": "FI-1", "question": ("Do AMBIGUOUS contact events near BFMD hits become "
                                "CANDIDATE when a second player track is available? "
                                "Attribution is UNAVAILABLE on most of them."),
     "would_require": "an attribution-layer investigation, independent of BFMD"},
    {"id": "FI-2", "question": ("Does the project's contact detector miss contacts that "
                                "BFMD annotates, or does it decline to grade them? The "
                                "two have different remedies and this audit cannot "
                                "separate them without contact ground truth."),
     "would_require": "human contact annotation on a shared clip"},
    {"id": "FI-3", "question": ("Is a BFMD hit frame the moment of racket contact or the "
                                "first frame of the shot? A definitional difference "
                                "would show as a small consistent offset."),
     "would_require": "the BFMD authors' annotation protocol, or frame-level review"},
)
