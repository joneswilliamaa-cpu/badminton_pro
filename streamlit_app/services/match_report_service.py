"""
The user-facing match report: PDF, JSON and CSV over one completed analysis.

WHAT THIS IS AND IS NOT
    It is a presentation layer. Every figure is read from `contact_stroke_service`'s
    analysis result and from the loaded perception records. Nothing is recomputed here,
    no model is loaded, and no number is invented.

WHAT STAYS OUT OF THE USER REPORT
    Research governance - approval registries, label-mapping status, taxonomy activation
    states, DO_NOT_SHIP flags. Those describe how the project decides what it may say,
    not what happened in this match, and a coach reading a match report has no use for
    them.

WHAT STAYS IN
    Real limits that change how a number should be read: which classes the model can
    emit, that side rather than identity is what the pipeline resolves, and that model
    validation figures are not this video's accuracy. Removing those would not be tidying
    - it would make the report claim more than it measured.
"""
from __future__ import annotations

import collections
import csv
import datetime
import html
import io
import json
import os
from typing import Any, Dict, List, Optional, Sequence

SERVICE_VERSION = "match_report_service/1"

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import sys                                                               # noqa: E402
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import match_format_service as MF            # noqa: E402
from streamlit_app.services import contact_attribution_service as CAS    # noqa: E402
from streamlit_app.services import stroke_report_diagnostics as SRD      # noqa: E402


def _format(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The match format for this result, from the ONE service that decides it.

    Read here rather than re-derived, so an exported file cannot describe a different
    format from the page the reader exported it from.
    """
    return MF.format_of(result)


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _num(value) -> Optional[float]:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return None if result != result else result


def _clock(seconds) -> str:
    value = _num(seconds)
    if value is None:
        return "—"
    minutes, rest = divmod(int(round(value)), 60)
    return "%02d:%02d" % (minutes, rest)


def _rally_rows(result):
    """
    The rally list, from wherever the caller's result holds it.

    The canonical analysis nests them under `result["rally"]["rallies"]`. Reading a
    top-level "rallies" key reported 0 rallies in the report while the dashboard showed
    four, which is precisely the cross-page disagreement a report must never introduce.
    """
    result = result or {}
    block = result.get("rally")
    if isinstance(block, dict):
        return list(block.get("rallies") or [])
    rallies = result.get("rallies") or []
    if isinstance(rallies, dict):
        rallies = list(rallies.get("rallies") or [])
    return list(rallies)


# ------------------------------------------------------------------ assembly
def build(result: Optional[Dict[str, Any]], analysis: Optional[Dict[str, Any]] = None,
          video_name: Optional[str] = None,
          diagnostics: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """
    One report structure, shared by all three formats.

    Returns a payload with `available: False` and a reason rather than raising, so the
    Reports page can explain an empty state instead of crashing on one.

    `diagnostics` is `stroke_report_diagnostics.diagnose(...)` when the caller has the frames:
    it adds the court check and the per-contact hitter verdicts. Without it the stroke status
    and the per-contact trace are still filled, from the result alone.
    """
    if not result or not (result.get("events") or _rally_rows(result)):
        return {
            "available": False,
            "reason": ("No completed analysis is loaded. Run a video on the Video "
                       "Analysis page, then return here."),
            "service_version": SERVICE_VERSION,
            "generated_at": _now(),
        }

    # Keys read from `contact_stroke_service`'s own rows, not assumed:
    #   event  -> clock, frame_id, player_id, contact, stroke, stroke_confidence,
    #             contact_confidence, rally_id, timestamp_seconds
    #   rally  -> rally_ref, start_clock, end_clock, duration_seconds, stroke_count,
    #             sequence[{order, clock, player_id, stroke_display, confidence}]
    events = list(result.get("events") or [])
    rallies = _rally_rows(result)
    model = result.get("model") or result.get("models") or {}
    video = result.get("video") or {}
    unknown_display = "Unknown"

    def _stroke_of(event):
        name = event.get("stroke")
        if not name or name == unknown_display:
            return None
        return name

    named = [e for e in events if _stroke_of(e)]
    unknown = [e for e in events if not _stroke_of(e)]
    per_stroke = collections.Counter(_stroke_of(e) for e in named)
    per_player = collections.defaultdict(lambda: collections.Counter())
    contacts_per_player = collections.Counter()
    for event in events:
        who = event.get("player_id") or "Unattributed"
        contacts_per_player[who] += 1
        name = _stroke_of(event)
        if name:
            per_player[who][name] += 1

    durations = [_num(r.get("duration_seconds")) for r in rallies]
    durations = [d for d in durations if d is not None]
    confidences = [_num(e.get("stroke_confidence")) for e in named]
    confidences = [c for c in confidences if c is not None]
    seconds = [_num(e.get("timestamp_seconds")) for e in events]
    seconds = [v for v in seconds if v is not None]

    rally_players = collections.defaultdict(set)
    for rally in rallies:
        for step in (rally.get("sequence") or []):
            who = step.get("player_id") or "Unattributed"
            rally_players[who].add(rally.get("rally_ref"))

    players = []
    for who in sorted(contacts_per_player):
        players.append({
            "player": who,
            "contacts": contacts_per_player[who],
            "strokes_named": sum(per_player[who].values()),
            "unknown": contacts_per_player[who] - sum(per_player[who].values()),
            "rallies": len(rally_players.get(who, ())),
            "by_stroke": dict(per_player[who].most_common()),
        })

    labels = list(model.get("stroke_labels") or model.get("labels")
                  or model.get("source_labels") or [])
    stroke_status = SRD.model_status(result, diagnostics)
    # "Players" is the canonical player count every page shows (four doubles / two singles
    # slots). The number of distinct attributed hitters is a different quantity - in doubles a
    # hitter is a court HALF - and is kept under its own name.
    from streamlit_app.services import doubles_slot_service as DSS
    hitters = len([p for p in players if p["player"] != "Unattributed"])
    counts = DSS.player_counts(analysis) if isinstance(analysis, dict) else {}
    canonical = counts.get("players") if counts.get("source") == "CANONICAL_SLOTS" else None

    return {
        "available": True,
        "service_version": SERVICE_VERSION,
        "generated_at": _now(),
        "overview": {
            "video": video_name or video.get("name")
            or (analysis or {}).get("video") or "the loaded analysis",
            "duration_seconds": video.get("duration_seconds")
            or (analysis or {}).get("wall_seconds"),
            "resolution": video.get("resolution"),
            "fps": video.get("fps"),
            "frames_analysed": video.get("frames") or (analysis or {}).get("frames"),
            "players_detected": canonical if canonical is not None else hitters,
            "players_with_attributed_contacts": hitters,
            "players_source": "CANONICAL_SLOTS" if canonical is not None
            else "ATTRIBUTED_CONTACTS",
            "contacts": len(events),
            "strokes_named": len(named),
            "strokes_unknown": len(unknown),
            "rallies": len(rallies),
            "stroke_model_status": stroke_status["status"],
        },
        # Never blank: PREDICTED, ABSTAINED, ATTRIBUTION_UNRESOLVED, INVALID_FEATURES,
        # MODEL_UNAVAILABLE or NOT_INVOKED, with the counts and the reason in words.
        "stroke_model_status": stroke_status,
        # One record per contact: detection, hitter, features, classifier, outcome, score
        # and model - so an "Unknown" stroke says which stage stopped it.
        "events_trace": SRD.event_trace(result, diagnostics),
        "pipeline_stages": (diagnostics or {}).get("stages"),
        "court_check": (diagnostics or {}).get("court"),
        "players": players,
        # owner decision 16: the per-player table above counts the side decoder's
        # assignment; this block counts only committed hitters (canonical_contact/1)
        "players_counted_by": "side decoder assignment, not hitter attribution",
        "hitter_attribution": CAS.report_section(
            result, (analysis or {}).get("session_id")),
        # THE FORMAT HEADER. A file read on its own must say what a row is a total over,
        # because "player_01: 6 contacts" in a doubles export is two people's work and
        # nothing else in the file would reveal it.
        "match_format": _format(result)["format"].lower(),
        "aggregation_level": _format(result)["aggregation_level"].lower(),
        "person_level_validated": _format(result)["person_level_valid"],
        "per_half": MF.export_block(result, players, ref_key="player"),
        "contacts": {
            "total": len(events),
            "per_player": dict(contacts_per_player.most_common()),
            "first": _clock(min(seconds)) if seconds else "\u2014",
            "last": _clock(max(seconds)) if seconds else "\u2014",
        },
        "strokes": {
            "named": len(named),
            "unknown": len(unknown),
            "distribution": dict(per_stroke.most_common()),
            "mean_confidence": (round(sum(confidences) / len(confidences), 3)
                                if confidences else None),
            "classes_the_model_can_emit": labels,
        },
        "rallies": {
            "total": len(rallies),
            "mean_duration_seconds": (round(sum(durations) / len(durations), 2)
                                      if durations else None),
            "longest_seconds": (round(max(durations), 2) if durations else None),
            "list": [{
                "rally": r.get("rally_ref"),
                "start": r.get("start_clock"),
                "end": r.get("end_clock"),
                "duration_seconds": r.get("duration_seconds"),
                "strokes": r.get("stroke_count"),
                "sequence": ["%s \u2014 %s" % (
                    step.get("player_id") or "Unattributed",
                    step.get("stroke_display") or unknown_display)
                    for step in (r.get("sequence") or [])],
            } for r in rallies],
        },
        "analysis_metadata": {
            # Read through SRD: the analysis nests the versions under `models.stroke_model`
            # and `models.contact_model`, which the old top-level lookup never found, so
            # both fields printed blank on every live report.
            "stroke_model": SRD.stroke_model_version(model),
            "contact_detector": SRD.contact_model_version(model),
            "classes_trained": len(labels) or None,
            "stroke_model_status": stroke_status["status"],
            "stroke_score_meaning": SRD.SCORE_MEANING,
            # Kept, because it changes how the numbers above should be read.
            "player_identity_note": (
                "The pipeline resolves which SIDE of the court played each stroke. It "
                "does not identify people, so players appear by side."),
            "accuracy_note": (
                "Model validation figures are measured on held-out footage and are not "
                "an accuracy for this video, which has no ground truth."),
        },
    }


def json_bytes(report: Dict[str, Any]) -> bytes:
    return json.dumps(report, indent=1, ensure_ascii=False,
                      default=str).encode("utf-8")


# The two stroke-outcome columns are APPENDED, so every existing column keeps its position.
CSV_COLUMNS = ("rally", "time", "frame", "player", "match_format",
               "aggregation_level", "contact", "stroke", "confidence",
               "stroke_outcome", "stroke_outcome_reason")


def csv_text(result: Optional[Dict[str, Any]],
             diagnostics: Optional[Dict[str, Any]] = None) -> str:
    """One row per event, in the columns a spreadsheet user expects."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(CSV_COLUMNS),
                            extrasaction="ignore")
    writer.writeheader()
    fmt = _format(result)
    trace = {row["frame"]: row for row in SRD.event_trace(result, diagnostics)}
    for event in list((result or {}).get("events") or []):
        row = trace.get(event.get("frame_id")) or {}
        association = (row.get("hitter") or {}).get("stroke_layer_association")
        writer.writerow({
            "rally": event.get("rally_id"),
            "time": event.get("clock"),
            "frame": event.get("frame_id"),
            # On doubles this column names a HALF, so it is labelled as one rather than
            # left as a reference a spreadsheet reader would take for a person.
            "player": MF.label_for(event.get("player_id"), fmt),
            "match_format": fmt["format"].lower(),
            "aggregation_level": fmt["aggregation_level"].lower(),
            "contact": "yes" if event.get("contact") else "no",
            "stroke": event.get("stroke") or "Unknown",
            "confidence": event.get("stroke_confidence"),
            "stroke_outcome": row.get("outcome"),
            "stroke_outcome_reason": (
                "%s:%s" % (row.get("reason"), association)
                if association and association != "ASSOCIATED" else row.get("reason")),
        })
    return buffer.getvalue()


def pdf_available() -> bool:
    try:
        import reportlab                                             # noqa: F401
        return True
    except ImportError:
        return False


def pdf_bytes(report: Dict[str, Any]) -> Optional[bytes]:
    """
    The match report as a real PDF.

    Returns None when reportlab is absent rather than writing HTML under a .pdf name:
    a file that lies about its own format is worse than an honest refusal.
    """
    if not pdf_available() or not report.get("available"):
        return None
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (SimpleDocTemplate, Paragraph, Spacer, Table,
                                    TableStyle)

    from streamlit_app.services import legal_attribution_service as LAS

    legal = LAS.pdf_attribution()
    frame_width = A4[0] - 36 * mm
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, title="Badminton match report",
                            leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                            bottomMargin=max(16 * mm, LAS.footer_height(legal["footer"],
                                                                        frame_width)))
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("h1", parent=styles["Heading1"], fontSize=18, spaceAfter=4)
    h2 = ParagraphStyle("h2", parent=styles["Heading2"], fontSize=12, spaceBefore=10,
                        spaceAfter=4)
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=13)
    dim = ParagraphStyle("dim", parent=body, textColor=colors.HexColor("#5b6472"))

    def table(rows, widths=None):
        item = Table(rows, colWidths=widths, hAlign="LEFT")
        item.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 8.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#eef2f7")),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#c9d2de")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        return item

    story: List[Any] = []
    overview = report["overview"]
    story.append(Paragraph("Badminton match report", h1))
    story.append(Paragraph("Generated %s" % report["generated_at"], dim))

    story.append(Paragraph("1. Match overview", h2))
    story.append(table([
        ["Video", str(overview["video"])[:70]],
        ["Duration", "%s s" % overview["duration_seconds"]
         if overview["duration_seconds"] else "—"],
        ["Resolution", overview["resolution"] or "—"],
        ["Frame rate", overview["fps"] or "—"],
        ["Players detected", overview["players_detected"]],
        ["Contacts", overview["contacts"]],
        ["Strokes named", overview["strokes_named"]],
        ["Strokes unknown", overview["strokes_unknown"]],
        ["Rallies", overview["rallies"]],
    ], [45 * mm, 120 * mm]))

    story.append(Paragraph("2. Player statistics", h2))
    rows = [["Player", "Contacts", "Strokes named", "Unknown", "Rallies"]]
    for player in report["players"]:
        rows.append([player["player"], player["contacts"], player["strokes_named"],
                     player["unknown"], player["rallies"]])
    story.append(table(rows, [45 * mm, 28 * mm, 34 * mm, 26 * mm, 26 * mm]))

    story.append(Paragraph("3. Contact analysis", h2))
    contacts = report["contacts"]
    story.append(table([["Total contacts", contacts["total"]],
                        ["First contact", contacts["first"]],
                        ["Last contact", contacts["last"]]],
                       [45 * mm, 60 * mm]))

    story.append(Paragraph("4. Stroke analysis", h2))
    strokes = report["strokes"]
    rows = [["Stroke", "Count"]]
    for name, count in strokes["distribution"].items():
        rows.append([str(name), count])
    if strokes["unknown"]:
        rows.append(["Unknown", strokes["unknown"]])
    story.append(table(rows, [60 * mm, 30 * mm]))
    if strokes["mean_confidence"] is not None:
        story.append(Paragraph("Mean score of named strokes: %s (an uncalibrated ranking "
                               "score, not a probability)" % strokes["mean_confidence"], body))

    status = report.get("stroke_model_status") or {}
    if status:
        story.append(Spacer(1, 4))
        story.append(Paragraph("Stroke model status: <b>%s</b>" % status.get("status"), body))
        rows = [["Outcome", "Contacts"]]
        for name, count in (status.get("by_outcome") or {}).items():
            if count:
                rows.append([name, count])
        story.append(table(rows, [60 * mm, 30 * mm]))
        if status.get("explanation"):
            story.append(Paragraph(status["explanation"], body))
    stages = report.get("pipeline_stages") or []
    if stages:
        story.append(Paragraph("Where each contact stopped", h2))
        rows = [["Stage", "In", "Out", "Note"]]
        for stage in stages:
            note = stage.get("note")
            if isinstance(note, dict):
                note = ", ".join("%s %s" % (k, v) for k, v in note.items())
            rows.append([stage["stage"], str(stage.get("in") if stage.get("in") is not None
                                             else "—"),
                         str(stage.get("out")), Paragraph(str(note or ""), body)])
        story.append(table(rows, [52 * mm, 18 * mm, 30 * mm, 70 * mm]))

    story.append(Paragraph("5. Rally analysis", h2))
    rallies = report["rallies"]
    rows = [["Rally", "Start", "End", "Duration (s)", "Strokes"]]
    for rally in rallies["list"]:
        rows.append([rally["rally"], rally["start"], rally["end"],
                     rally["duration_seconds"], rally["strokes"]])
    story.append(table(rows, [30 * mm, 30 * mm, 30 * mm, 34 * mm, 26 * mm]))

    story.append(Paragraph("6. Performance summary", h2))
    story.append(table([
        ["Mean rally duration", "%s s" % rallies["mean_duration_seconds"]
         if rallies["mean_duration_seconds"] is not None else "—"],
        ["Longest rally", "%s s" % rallies["longest_seconds"]
         if rallies["longest_seconds"] is not None else "—"],
        ["Strokes named", strokes["named"]],
        ["Strokes unknown", strokes["unknown"]],
    ], [45 * mm, 60 * mm]))

    story.append(Paragraph("7. Analysis metadata", h2))
    meta = report["analysis_metadata"]
    story.append(table([
        ["Stroke model", str(meta.get("stroke_model") or "not loaded")[:60]],
        ["Stroke model status", str(meta.get("stroke_model_status") or "—")],
        ["Stroke score", Paragraph(str(meta.get("stroke_score_meaning") or "—"), body)],
        ["Contact detector", str(meta.get("contact_detector") or "not loaded")[:60]],
        ["Classes the model can emit", meta.get("classes_trained") or "—"],
    ], [55 * mm, 110 * mm]))
    story.append(Spacer(1, 4))
    story.append(Paragraph(meta["player_identity_note"], dim))
    story.append(Paragraph(meta["accuracy_note"], dim))

    # Ownership, licence, dataset and third-party attribution, read from the records
    # (legal_attribution_service), with the legal footer on every page.
    for number, section in enumerate(legal["sections"], start=8):
        story.append(Paragraph("%d. %s" % (number, section["title"]), h2))
        for text in section["paragraphs"]:
            story.append(Paragraph(html.escape(text), dim))

    def footer(canvas, document):
        LAS.draw_footer(canvas, document, legal["footer"])

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
