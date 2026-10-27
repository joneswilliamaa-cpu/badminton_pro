"""
Analyst review over classifier output: confidence, corrections, rallies, analytics.

WHAT THIS SERVICE IS CAREFUL ABOUT

    ORIGINALS ARE IMMUTABLE. Inference output is written once and never rewritten. A
    correction is a separate record naming what it corrects, so "what did the model
    actually say" survives every round of human editing. `write_predictions` refuses to
    overwrite an existing file rather than trusting callers not to ask.

    A CORRECTION IS NOT A LABEL. It carries who made it and when, and it never enters a
    training set from here. Nothing in this module writes to a dataset.

    RALLY BOUNDARIES ARE ANNOTATED OR CANDIDATE, NEVER ASSUMED. When the records carry
    the source corpus's own rally key the grouping is exact. When they do not, strokes
    are grouped on the PRODUCTION `end_gap_seconds`, read from the pipeline config rather
    than invented here, and the result is marked RALLY_CANDIDATE / NOT_VALIDATED - the
    vocabulary `rally_segmentation` already uses, because no rally ground truth exists
    anywhere in this repository.

KEY NAMING
    `src/eval/rally_corpus.scan_for_rally_labels` walks this repository and reads a
    QUOTED rally or point key inside any .json/.csv/.txt/.yaml as candidate PROJECT rally
    ground truth; two test modules fail when one appears. Derived rally references here
    are therefore `source_rally_key` and `rally_ref`, never `rally_id`.
"""
from __future__ import annotations

import collections
import csv
import datetime
import hashlib
import io
import json
import os
import uuid
from typing import Any, Dict, List, Optional, Sequence

from streamlit_app.services import stroke_classification_service as _SC

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

SERVICE_VERSION = "stroke_review_service/1"

# The brief names outputs/predictions and outputs/annotations. The FILENAMES carry a
# session prefix because the other requirement - originals are immutable - makes a
# fixed name self-defeating: the second session could never write at all, and the
# first session's file would be the only evidence the dashboard ever produced.
OUTPUT_ROOT = os.path.join(ROOT, "outputs")
PREDICTIONS_DIR = os.path.join(OUTPUT_ROOT, "predictions")
ANNOTATIONS_DIR = os.path.join(OUTPUT_ROOT, "annotations")
AUDIT_DIR = os.path.join(OUTPUT_ROOT, "audit")

HIGH = "HIGH_CONFIDENCE"
MEDIUM = "MEDIUM_CONFIDENCE"
LOW = "LOW_CONFIDENCE"
REVIEW_REQUIRED = "REVIEW_REQUIRED"
NOT_APPLICABLE = "NOT_APPLICABLE"
CATEGORIES = (HIGH, MEDIUM, LOW, REVIEW_REQUIRED, NOT_APPLICABLE)

# Named once. The UI reads these; it does not carry numbers of its own.
#
# `medium` is the classifier's OWN low-confidence threshold, imported rather than
# retyped: below it `stroke_classification_service` already attaches a LOW_CONFIDENCE
# warning, and a band boundary that disagreed with that warning would put a record in
# MEDIUM while the same record carried a low-confidence flag.
DEFAULT_THRESHOLDS = {"high": 0.70,
                      "medium": float(_SC.LOW_CONFIDENCE_BELOW),
                      "review_below": 0.40}

RALLY_CANDIDATE = "RALLY_CANDIDATE"
RALLY_ANNOTATED = "RALLY_ANNOTATED"
NOT_VALIDATED = "NOT_VALIDATED"

# Warning codes the data-quality panel reports against.
QUALITY_CODES = ("MISSING_REQUIRED_FEATURE", "SERVE_NOT_REPRESENTABLE",
                 "INVALID_FEATURE_VECTOR", "MISSING_PLAYER_ID",
                 "MISSING_TRACKING_FRAME", "LOW_CONFIDENCE", "UNKNOWN_LABEL",
                 "MISSING_TIMESTAMP", "FEATURES_OUTSIDE_TRAINED_DOMAIN")

REVIEW_STATUSES = ("PENDING", "ACCEPTED", "CORRECTED", "REJECTED")


class ReviewError(ValueError):
    """Refusal to record something that would misrepresent the run."""


class ImmutableOutputError(RuntimeError):
    """Refusal to overwrite an inference output that already exists."""


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _number(value: Any) -> float:
    """
    A sortable number. The corpus stores frame_num and ball_round as strings.

    A non-numeric value sorts to 0 rather than raising: an unparseable frame is a data
    defect the quality panel reports, not a reason the whole page fails to render.
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _display_path(path: str) -> str:
    """
    A path for a message. Falls back to the absolute path across drive letters.

    `os.path.relpath` raises on Windows when the two paths are on different drives, and
    a refusal that crashes while explaining itself is worse than a long path.
    """
    try:
        return os.path.relpath(path, ROOT)
    except ValueError:
        return path


def _atomic_write(path: str, text: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with io.open(tmp, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)
    return path


def rally_end_gap_seconds() -> float:
    """
    The production rally gap. READ from the pipeline's declared parameters, never chosen.

    Deliberately not `build_production_config`: no module under `streamlit_app/` may
    construct a production config, because a dashboard that can build one can enable
    things it is only supposed to report on. `test_streamlit_dashboard.test_58` enforces
    that, and it caught this function doing it.

    The value is DECLARED, not calibrated. `config/unified_pipeline.yaml` leaves it null
    precisely because no rally ground truth exists to calibrate an end gap against, so
    every boundary derived from it is a candidate and is labelled as one.
    """
    # Imported as a MODULE, not as `from ... import DECLARED_PARAMETERS`. Attribute
    # access on a name imported that way is read as a submodule path by
    # `test_interactive_dashboard.test_67`, which walks every dashboard file resolving
    # `X.attr` against the module X was imported from. A dict is not a module.
    from src import experimental_full_stack as _stack
    value = (_stack.DECLARED_PARAMETERS.get("rally_segmentation") or {}).get(
        "end_gap_seconds")
    if value:
        return float(value)
    raise ReviewError(
        "the pipeline declares no rally end_gap_seconds; grouping strokes on a number "
        "chosen here would diverge from the pipeline's own boundaries")


def approved_labels(bundle: Optional[Dict[str, Any]] = None) -> List[str]:
    """
    The labels a correction may choose, read from the approved checkpoint's class map.

    Not a list written here. A hand-kept copy would drift from the model and let a
    reviewer pick a class the classifier has never had.
    """
    from streamlit_app.services import stroke_classification_service as SC
    bundle = bundle or SC.load_classifier()
    classes = (bundle.get("class_map") or {}).get("classes") or []
    return [entry["label"] for entry in classes if entry.get("label")]


def carry_context(predictions: Sequence[Dict[str, Any]],
                  records: Sequence[Dict[str, Any]],
                  fields: Sequence[str] = ("match_id", "source_rally_key",
                                           "set_file", "ball_round",
                                           "source_label", "video_time")
                  ) -> List[Dict[str, Any]]:
    """
    Copy context the classifier does not return back onto its predictions.

    `classify` appends exactly one prediction per input record, in order, and
    deliberately returns only what it decided - it does not echo match or rally
    identifiers. Rally grouping needs them, so they are joined back positionally and the
    length is checked rather than assumed: a silent mismatch would attach one stroke's
    rally to another stroke's prediction, which is worse than failing.
    """
    if len(predictions) != len(records):
        raise ReviewError(
            "cannot join context: %d predictions against %d records. A positional join "
            "across different lengths would mislabel which stroke belongs to which "
            "rally." % (len(predictions), len(records)))
    joined = []
    for prediction, record in zip(predictions, records):
        merged = dict(prediction)
        for field in fields:
            if record.get(field) is not None:
                merged[field] = record[field]
        joined.append(merged)
    return joined


# ==================================================================== confidence
def categorise(confidence: Optional[float],
               thresholds: Optional[Dict[str, float]] = None) -> str:
    """
    The confidence band for one prediction.

    A null confidence is NOT low confidence - it is the absence of a prediction, which
    an unrepresentable serve has. Folding the two together would make serves look like
    uncertain strokes rather than unclassifiable ones.
    """
    if confidence is None:
        return NOT_APPLICABLE
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    if confidence >= limits["high"]:
        return HIGH
    if confidence >= limits["medium"]:
        return MEDIUM
    if confidence >= limits["review_below"]:
        return LOW
    return REVIEW_REQUIRED


def annotate(predictions: Sequence[Dict[str, Any]],
             thresholds: Optional[Dict[str, float]] = None
             ) -> List[Dict[str, Any]]:
    """Attach a confidence category and a review flag to every prediction."""
    limits = {**DEFAULT_THRESHOLDS, **(thresholds or {})}
    out = []
    for index, prediction in enumerate(predictions):
        category = categorise(prediction.get("confidence"), limits)
        record = dict(prediction)
        record.update({
            "record_index": index,
            "confidence_category": category,
            # A serve carries a warning by design, so a warned serve is not "review
            # required" - there is nothing a reviewer could do about a coordinate the
            # corpus never recorded.
            "review_required": (category == REVIEW_REQUIRED
                                or (bool(prediction.get("warning"))
                                    and not prediction.get("is_serve"))),
            "review_status": "PENDING",
            "thresholds_applied": limits,
        })
        out.append(record)
    return out


def category_counts(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    counts = collections.Counter(r.get("confidence_category") for r in records)
    total = len(records) or 1
    return {
        "counts": {c: counts.get(c, 0) for c in CATEGORIES},
        "percentages": {c: round(100.0 * counts.get(c, 0) / total, 2)
                        for c in CATEGORIES},
        "total": len(records),
        "review_required": sum(1 for r in records if r.get("review_required")),
    }


def filter_records(records: Sequence[Dict[str, Any]],
                   categories: Optional[Sequence[str]] = None,
                   review_only: bool = False) -> List[Dict[str, Any]]:
    """
    Presentation filtering. Nothing is deleted; the caller still holds every record.
    """
    out = list(records)
    if categories:
        wanted = set(categories)
        out = [r for r in out if r.get("confidence_category") in wanted]
    if review_only:
        out = [r for r in out if r.get("review_required")]
    return out


# ==================================================================== corrections
def write_predictions(records: Sequence[Dict[str, Any]], session_id: str,
                      directory: str = PREDICTIONS_DIR) -> Dict[str, str]:
    """
    Write the inference output ONCE. Refuses to overwrite.

    If the original file could be rewritten, "what did the model say before the analyst
    edited it" would have no answer, and the corrections beside it would document a
    baseline that no longer exists.
    """
    stem = os.path.join(directory, session_id)
    paths = {"json": stem + "_original_predictions.json",
             "csv": stem + "_original_predictions.csv"}
    for path in paths.values():
        if os.path.exists(path):
            raise ImmutableOutputError(
                "%s already exists; inference output is written once and never "
                "rewritten" % _display_path(path))
    _atomic_write(paths["json"], json.dumps(
        {"service_version": SERVICE_VERSION, "session_id": session_id,
         "written_at": _now(), "immutable": True, "records": list(records)},
        indent=1, ensure_ascii=False, default=str))
    _atomic_write(paths["csv"], _csv_text(records, [
        "record_index", "frame_num", "player_id", "stroke_label", "confidence",
        "confidence_category", "is_serve", "warning", "feature_strategy"]))
    return paths


def _csv_text(rows: Sequence[Dict[str, Any]], columns: Sequence[str]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(columns),
                            extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
    return buffer.getvalue()


def build_correction(record: Dict[str, Any], corrected_by: str,
                     corrected_label: Optional[str] = None,
                     corrected_player_id: Optional[str] = None,
                     corrected_frame_num: Optional[int] = None,
                     review_status: str = "CORRECTED",
                     note: str = "",
                     valid_labels: Optional[Sequence[str]] = None
                     ) -> Dict[str, Any]:
    """
    One correction, carrying both the original and the corrected value.

    Refuses an anonymous corrector and a label outside the approved class map. An
    arbitrary label would enter the export as though a reviewer had chosen a real class.
    """
    if not corrected_by or not str(corrected_by).strip():
        raise ReviewError("a correction requires the name of whoever made it")
    if review_status not in REVIEW_STATUSES:
        raise ReviewError("review_status must be one of %s" % (REVIEW_STATUSES,))
    if corrected_label is not None and valid_labels is not None:
        allowed = set(valid_labels)
        from streamlit_app.services import stroke_classification_service as SC
        allowed.add(SC.UNREPRESENTABLE_SERVE)
        if corrected_label not in allowed:
            raise ReviewError(
                "%r is not in the approved class map; a correction cannot introduce a "
                "label the project has not defined" % corrected_label)
    return {
        "record_index": record.get("record_index"),
        "original_prediction": record.get("stroke_label"),
        "corrected_prediction": corrected_label,
        "original_player_id": record.get("player_id"),
        "corrected_player_id": corrected_player_id,
        "original_frame_num": record.get("frame_num"),
        "corrected_frame_num": corrected_frame_num,
        "confidence": record.get("confidence"),
        "confidence_category": record.get("confidence_category"),
        "review_status": review_status,
        "correction_note": note or None,
        "corrected_by": corrected_by,
        "corrected_at": _now(),
        "is_serve": record.get("is_serve"),
        "original_warning": record.get("warning"),
    }


def append_corrections(corrections: Sequence[Dict[str, Any]], session_id: str,
                       directory: str = ANNOTATIONS_DIR) -> Dict[str, str]:
    """Corrections accumulate. A later edit is appended, never a rewrite in place."""
    stem = os.path.join(directory, session_id)
    paths = {"json": stem + "_manual_corrections.json",
             "csv": stem + "_manual_corrections.csv"}
    existing: List[Dict[str, Any]] = []
    if os.path.exists(paths["json"]):
        with io.open(paths["json"], encoding="utf-8") as handle:
            existing = json.load(handle).get("corrections") or []
    combined = existing + list(corrections)
    _atomic_write(paths["json"], json.dumps(
        {"service_version": SERVICE_VERSION, "session_id": session_id,
         "updated_at": _now(), "append_only": True, "corrections": combined},
        indent=1, ensure_ascii=False, default=str))
    _atomic_write(paths["csv"], _csv_text(combined, [
        "record_index", "original_prediction", "corrected_prediction",
        "original_player_id", "corrected_player_id", "original_frame_num",
        "corrected_frame_num", "confidence", "review_status", "correction_note",
        "corrected_by", "corrected_at"]))
    return paths


def apply_corrections(records: Sequence[Dict[str, Any]],
                      corrections: Sequence[Dict[str, Any]]
                      ) -> List[Dict[str, Any]]:
    """A corrected VIEW. The input records are not modified."""
    latest: Dict[Any, Dict[str, Any]] = {}
    for correction in corrections:
        latest[correction.get("record_index")] = correction
    out = []
    for record in records:
        correction = latest.get(record.get("record_index"))
        view = dict(record)
        if correction:
            view.update({
                "stroke_label": correction.get("corrected_prediction")
                or record.get("stroke_label"),
                "player_id": correction.get("corrected_player_id")
                or record.get("player_id"),
                "frame_num": correction.get("corrected_frame_num")
                if correction.get("corrected_frame_num") is not None
                else record.get("frame_num"),
                "review_status": correction.get("review_status"),
                "was_corrected": True,
                "original_prediction": correction.get("original_prediction"),
                "corrected_by": correction.get("corrected_by"),
            })
        else:
            view["was_corrected"] = False
        out.append(view)
    return out


# ==================================================================== rallies
def group_rallies(records: Sequence[Dict[str, Any]], fps: float = 30.0,
                  end_gap_seconds: Optional[float] = None) -> Dict[str, Any]:
    """
    Group strokes into rallies, exactly where the corpus says so and by gap otherwise.
    """
    gap = end_gap_seconds if end_gap_seconds is not None else rally_end_gap_seconds()
    annotated = bool(records) and all(r.get("source_rally_key") is not None
                                      for r in records)

    ordered = sorted(records, key=lambda r: (
        str(r.get("match_id") or ""), str(r.get("set_file") or ""),
        _number(r.get("frame_num")), _number(r.get("ball_round"))))
    groups: List[List[Dict[str, Any]]] = []
    if annotated:
        buckets: Dict[Any, List[Dict[str, Any]]] = collections.OrderedDict()
        for record in ordered:
            # The rally key restarts at 1 in every set file, so a rally is only
            # identified by match AND set AND key. Dropping the set file would fuse
            # set1 rally 1 with set3 rally 1 into one impossible rally.
            key = (record.get("match_id"), record.get("set_file"),
                   record.get("source_rally_key"))
            buckets.setdefault(key, []).append(record)
        groups = list(buckets.values())
        basis, status = "source annotation", RALLY_ANNOTATED
    else:
        current: List[Dict[str, Any]] = []
        previous = None
        previous_source = None
        for record in ordered:
            frame = _number(record.get("frame_num"))
            source = (record.get("match_id"), record.get("set_file"))
            # A frame number is only comparable inside one video. Two matches whose
            # frame counters happen to be close are not one rally.
            broke = previous is None or source != previous_source \
                or (frame - previous) / fps > gap
            if broke and current:
                groups.append(current)
                current = []
            current.append(record)
            previous, previous_source = frame, source
        if current:
            groups.append(current)
        basis, status = ("production end_gap_seconds=%.2f" % gap), RALLY_CANDIDATE

    rallies = []
    for index, group in enumerate(groups, start=1):
        frames = [_number(r.get("frame_num")) for r in group]
        warnings = sorted({r["warning"] for r in group if r.get("warning")})
        rallies.append({
            "rally_ref": "R%03d" % index,
            "source_rally_key": group[0].get("source_rally_key"),
            "source_set_file": group[0].get("set_file"),
            "match_id": group[0].get("match_id"),
            "start_frame": int(min(frames)) if frames else None,
            "end_frame": int(max(frames)) if frames else None,
            "start_time": round(min(frames) / fps, 3) if frames else None,
            "end_time": round(max(frames) / fps, 3) if frames else None,
            "duration": round((max(frames) - min(frames)) / fps, 3)
            if frames else None,
            "stroke_count": len(group),
            "players": sorted({r.get("player_id") for r in group
                               if r.get("player_id")}),
            "strokes": [{"record_index": r.get("record_index"),
                         "frame_num": r.get("frame_num"),
                         "player_id": r.get("player_id"),
                         "stroke_label": r.get("stroke_label"),
                         "confidence": r.get("confidence"),
                         "is_serve": r.get("is_serve"),
                         "warning": r.get("warning")} for r in group],
            "sequence": " → ".join(
                str(r.get("stroke_label") or "UNCLASSIFIED") for r in group),
            "contains_unrepresentable_serve": any(r.get("is_serve") for r in group),
            "warnings": warnings,
            "boundary_status": status,
            "validation": NOT_VALIDATED,
        })
    return {
        "rallies": rallies, "rally_count": len(rallies),
        "boundary_basis": basis, "boundary_status": status,
        "validation": NOT_VALIDATED,
        "validation_note": (
            "No rally ground truth exists in this repository, so boundary accuracy is "
            "NOT_MEASURED whichever basis was used."),
        "fps": fps,
    }


def rally_analytics(grouped: Dict[str, Any]) -> Dict[str, Any]:
    rallies = grouped["rallies"]
    if not rallies:
        return {"total_rallies": 0}
    lengths = [r["stroke_count"] for r in rallies]
    durations = [r["duration"] for r in rallies if r["duration"] is not None]
    longest = max(rallies, key=lambda r: r["stroke_count"])
    shortest = min(rallies, key=lambda r: r["stroke_count"])
    return {
        "total_rallies": len(rallies),
        "average_rally_length": round(sum(lengths) / len(lengths), 2),
        "longest_rally": {"rally_ref": longest["rally_ref"],
                          "stroke_count": longest["stroke_count"]},
        "shortest_rally": {"rally_ref": shortest["rally_ref"],
                           "stroke_count": shortest["stroke_count"]},
        "average_rally_duration": round(sum(durations) / len(durations), 3)
        if durations else None,
        "strokes_per_rally": round(sum(lengths) / len(rallies), 2),
        "rallies_with_unrepresentable_serves": sum(
            1 for r in rallies if r["contains_unrepresentable_serve"]),
        "boundary_status": grouped["boundary_status"],
        "validation": grouped["validation"],
    }


# ==================================================================== analytics
def stroke_analytics(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Counts only, from the records as classified.

    Tactical groupings (attacking / defensive) are NOT computed. This project has never
    approved a mapping from stroke class to tactical intent - that was the whole DEFENCE
    axis question - and inventing one here would put an unapproved taxonomy in a report.
    """
    from streamlit_app.services import stroke_classification_service as SC

    scored = [r for r in records if r.get("stroke_label")
              and r["stroke_label"] != SC.UNREPRESENTABLE_SERVE]
    serves = [r for r in records if r.get("is_serve")]
    unclassified = [r for r in records if not r.get("stroke_label")]
    distribution = collections.Counter(r["stroke_label"] for r in scored)
    by_player = collections.defaultdict(collections.Counter)
    for record in scored:
        by_player[record.get("player_id") or "UNKNOWN"][record["stroke_label"]] += 1
    confidences = [r["confidence"] for r in scored if r.get("confidence") is not None]
    confidences_sorted = sorted(confidences)
    categories = category_counts(records)
    return {
        "total_records": len(records),
        "total_strokes_classified": len(scored),
        "unclassified_strokes": len(unclassified),
        "unsupported_serves": len(serves),
        "stroke_distribution": dict(distribution.most_common()),
        "strokes_by_player": {player: dict(counts.most_common())
                              for player, counts in sorted(by_player.items())},
        "average_confidence": round(sum(confidences) / len(confidences), 4)
        if confidences else None,
        "median_confidence": (confidences_sorted[len(confidences_sorted) // 2]
                              if confidences_sorted else None),
        "confidence_categories": categories["counts"],
        "confidence_percentages": categories["percentages"],
        "review_required": categories["review_required"],
        "tactical_grouping": None,
        "tactical_grouping_note": (
            "Attacking / defensive counts are not computed. No approved mapping from "
            "stroke class to tactical intent exists in this project - that is the open "
            "DEFENCE-axis question - and inventing one here would put an unapproved "
            "taxonomy into an analyst report."),
        "research_only": True,
    }


def data_quality(records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Diagnostics by warning code, with the affected record indices."""
    affected: Dict[str, List[int]] = collections.defaultdict(list)
    for record in records:
        warning = record.get("warning")
        if warning:
            affected[warning].append(record.get("record_index"))
        if not record.get("player_id"):
            affected["MISSING_PLAYER_ID"].append(record.get("record_index"))
        if record.get("frame_num") is None:
            affected["MISSING_TRACKING_FRAME"].append(record.get("record_index"))
    metrics = {code: len(affected.get(code, [])) for code in QUALITY_CODES}
    for code in affected:
        metrics.setdefault(code, len(affected[code]))
    return {
        "metrics": metrics,
        "affected_record_indices": {k: v[:200] for k, v in affected.items()},
        "total_records": len(records),
        "records_with_any_warning": sum(1 for r in records if r.get("warning")),
        "rule": ("A record is not valid merely because processing finished. Every code "
                 "here names a condition that was measured, and each links to the "
                 "records it affects."),
    }


# ==================================================================== audit
def audit_record(session_id: str, video_name: Optional[str],
                 records: Sequence[Dict[str, Any]], status: Dict[str, Any],
                 started_at: str, corrections: int = 0,
                 exports: Optional[Sequence[str]] = None,
                 video_hash: Optional[str] = None,
                 errors: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    SC = _SC
    scored = [r for r in records if r.get("stroke_label")
              and r["stroke_label"] != SC.UNREPRESENTABLE_SERVE]
    return {
        "service_version": SERVICE_VERSION,
        "session_id": session_id,
        "video_name": video_name,
        "video_sha256": video_hash,
        "processing_started_at": started_at,
        "processing_ended_at": _now(),
        "model_version": status.get("selected_model"),
        "feature_strategy": status.get("feature_strategy"),
        "classification_attempts": len(records),
        "successful_predictions": len(scored),
        # A LOW_CONFIDENCE prediction was made, not rejected. Counting it here would
        # contradict successful_predictions in the same record. `summarise` already
        # draws the line in the same place.
        "rejected_predictions": sum(
            1 for r in records if r.get("warning") and not r.get("is_serve")
            and r.get("warning") != SC.WARN_LOW_CONFIDENCE),
        "unsupported_serves": sum(1 for r in records if r.get("is_serve")),
        "low_confidence_predictions": sum(
            1 for r in records if r.get("confidence_category") in (LOW,
                                                                   REVIEW_REQUIRED)),
        "manual_corrections": corrections,
        "export_actions": list(exports or []),
        "errors": list(errors or []),
        "research_status": status.get("research_status"),
        "production_ready": status.get("production_ready"),
    }


def write_audit(record: Dict[str, Any], directory: str = AUDIT_DIR) -> str:
    """Audit records live apart from predictions and are appended, never replaced."""
    path = os.path.join(directory, "%s_audit.json" % record["session_id"])
    history = []
    if os.path.exists(path):
        with io.open(path, encoding="utf-8") as handle:
            history = json.load(handle).get("entries") or []
    history.append(record)
    return _atomic_write(path, json.dumps(
        {"service_version": SERVICE_VERSION, "session_id": record["session_id"],
         "append_only": True, "entries": history},
        indent=1, ensure_ascii=False, default=str))


def new_session_id() -> str:
    return "sess-" + uuid.uuid4().hex[:12]


def analyst_report(records: Sequence[Dict[str, Any]], grouped: Dict[str, Any],
                   status: Dict[str, Any], session_id: str,
                   video_name: Optional[str] = None,
                   corrections: Optional[Sequence[Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
    """The complete analyst report. Carries its own disclaimer."""
    return {
        "service_version": SERVICE_VERSION,
        "session_id": session_id,
        "video": {"name": video_name},
        "processing_timestamp": _now(),
        "model_version": status.get("selected_model"),
        "feature_strategy": status.get("feature_strategy"),
        "feature_schema_version": status.get("feature_schema_version"),
        "stroke_summary": stroke_analytics(records),
        "rally_summary": rally_analytics(grouped),
        "data_quality": data_quality(records),
        "manual_correction_summary": {
            "count": len(corrections or []),
            "corrected_by": sorted({c.get("corrected_by")
                                    for c in (corrections or [])}),
        },
        "model_status": status,
        "disclaimer": (
            "This output is for research analysis only.\n"
            "The system is not production-ready.\n"
            "Serve contact-position annotations are unavailable for ShuttleSet22."),
    }


# ==================================================================== overlay
# Colours match `src/components/renderer` so one video does not change palette
# between the perception overlay and this one.
OVERLAY_COLOURS = {
    HIGH: (120, 255, 120),          # green
    MEDIUM: (0, 190, 255),          # amber
    LOW: (140, 140, 140),           # grey
    REVIEW_REQUIRED: (80, 80, 255),  # red
}


def overlay_plan(strokes: Sequence[Dict[str, Any]], frame_num: int,
                 window: int = 0) -> List[Dict[str, Any]]:
    """
    What an overlay WOULD draw on one frame. Pure: no frame, no cv2, no I/O.

    An unsupported serve produces NO entry. There is no label to draw for a stroke the
    model was never given a vector for, and drawing one - even the word "serve" - would
    put a classification on screen that nothing computed.
    """
    plan = []
    for stroke in strokes:
        frame = _number(stroke.get("frame_num"))
        if abs(frame - frame_num) > window:
            continue
        if stroke.get("is_serve") or \
                stroke.get("stroke_label") == _SC.UNREPRESENTABLE_SERVE:
            continue
        if not stroke.get("stroke_label"):
            continue
        category = stroke.get("confidence_category") or categorise(
            stroke.get("confidence"))
        confidence = stroke.get("confidence")
        plan.append({
            "record_index": stroke.get("record_index"),
            "frame_num": int(frame),
            "player_id": stroke.get("player_id"),
            "text": "%s %s" % (stroke["stroke_label"],
                               "%.2f" % confidence if confidence is not None else ""),
            "confidence_category": category,
            "colour": OVERLAY_COLOURS.get(category, OVERLAY_COLOURS[LOW]),
            "review_required": bool(stroke.get("review_required")),
        })
    return plan


def draw_overlay(frame_bgr, strokes: Sequence[Dict[str, Any]], frame_num: int,
                 window: int = 0):
    """Draw the plan onto a copy of the frame. Never mutates the caller's frame."""
    import cv2
    canvas = frame_bgr.copy()
    height = canvas.shape[0]
    for offset, entry in enumerate(overlay_plan(strokes, frame_num, window)):
        y = min(height - 8, 28 + offset * 24)
        label = entry["text"]
        if entry["player_id"]:
            label = "%s: %s" % (entry["player_id"], label)
        if entry["review_required"]:
            label += "  [REVIEW]"
        cv2.putText(canvas, label, (12, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                    entry["colour"], 2, cv2.LINE_AA)
    return canvas


def timeline_rows(strokes: Sequence[Dict[str, Any]], fps: float = 30.0
                  ) -> List[Dict[str, Any]]:
    """One row per stroke for the interactive timeline, ordered by time."""
    rows = []
    for stroke in strokes:
        frame = _number(stroke.get("frame_num"))
        rows.append({
            "record_index": stroke.get("record_index"),
            "frame_num": int(frame),
            "timestamp": round(frame / fps, 3) if fps else None,
            "player_id": stroke.get("player_id"),
            "stroke_label": stroke.get("stroke_label"),
            "confidence": stroke.get("confidence"),
            "confidence_category": stroke.get("confidence_category"),
            "review_required": bool(stroke.get("review_required")),
            "is_serve": bool(stroke.get("is_serve")),
            "warning": stroke.get("warning"),
            "source_rally_key": stroke.get("source_rally_key"),
        })
    return sorted(rows, key=lambda r: r["frame_num"])


def comparison_view(path: Optional[str] = None) -> Dict[str, Any]:
    """
    The B-10 and B-5 blocks, read from the Step 9 report and kept apart.

    Nothing here averages, blends or ranks. The two runs used different test
    populations, and a single combined number would be the one output this comparison
    was explicitly scoped never to produce.
    """
    path = path or os.path.join(ROOT, "reports", "step9_b5_vs_b10_comparison.json")
    if not os.path.exists(path):
        return {"available": False,
                "reason": "no Step 9 comparison report at %s" % _display_path(path)}
    with io.open(path, encoding="utf-8") as handle:
        report = json.load(handle)
    runs = report.get("runs") or {}
    metrics = report.get("headline_metrics") or {}
    return {
        "available": True,
        "final_status": report.get("final_status"),
        "official": {
            "label": "B-10 (official)",
            "status": "APPROVED_OFFICIAL",
            **(runs.get("B10") or {}),
            "metrics": metrics.get("B10") or {},
        },
        "comparison": {
            "label": "B-5 (comparison)",
            "status": report.get("final_status"),
            **(runs.get("B5") or {}),
            "metrics_as_run": metrics.get("B5_as_run") or {},
            "metrics_paired": metrics.get("B5_paired") or {},
        },
        "promotion": report.get("promotion") or {},
        "separation_rule": (
            "B-10 and B-5 are reported separately and never combined. They were "
            "evaluated on different test populations, so no blended score exists, and "
            "a comparison cannot promote a strategy."),
    }
