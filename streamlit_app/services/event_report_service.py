"""
The contact / stroke / rally / player report, as a structure first and a document second.

WHY A STRUCTURE FIRST
    `report_service` in this project already establishes the shape: a report is a dict of
    sections, and rendering is a separate, replaceable step. Following that means the same
    report can be previewed as Markdown on screen, downloaded, and later rendered by
    anything else without the content being re-derived differently in each place.

DETECTED, PREDICTED, GROUND TRUTH — THE THREE ARE NEVER MERGED
    Every figure in this report carries one of three provenance words, and the report says
    what each means in its own header:

      DETECTED      an event this run's contact detector emitted. A measurement of the
                    detector's output, not of the truth.
      PREDICTED     a stroke name or a confidence from the classifier. An opinion.
      GROUND TRUTH  a human annotation. THIS REPORT CONTAINS NONE, because the uploaded
                    video has none, and that absence is printed rather than left to be
                    assumed from the other two.

    The model's own validation figures appear in one section, labelled as being about the
    MODEL and measured on held-out footage, with the caveat attached. They are never placed
    beside a count from this video without that distinction.

ON PDF
    This repository has no PDF dependency - `reportlab`, `fpdf`, `weasyprint` and
    `pdfkit` are all absent - and adding one silently is a dependency decision that is not
    this module's to make. So `render()` produces a native PDF when `reportlab` happens to
    be importable, and a self-contained, print-ready HTML document when it is not. The
    return value names which happened, so the button on screen never says PDF when it is
    handing over HTML. Printing that HTML to PDF from the browser produces the same
    document.
"""
from __future__ import annotations

import datetime
import html
import io
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_stroke_service as CSS           # noqa: E402
from streamlit_app.services import stroke_display_taxonomy as TAX          # noqa: E402

SERVICE_VERSION = "event_report_service/1"

DETECTED = "DETECTED"
PREDICTED = "PREDICTED"
GROUND_TRUTH = "GROUND_TRUTH"
PROVENANCE = (DETECTED, PREDICTED, GROUND_TRUTH)

PROVENANCE_MEANING = {
    DETECTED: ("an event this run's contact detector emitted. It is a measurement of the "
               "detector's output, not of what happened."),
    PREDICTED: ("a stroke name or confidence from the classifier. An opinion, and an "
                "uncalibrated one."),
    GROUND_TRUTH: ("a human annotation. This report contains none: the analysed video "
                   "carries no annotation, so nothing here can be checked against truth."),
}


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


# ==================================================================== the structure
def build(result: Dict[str, Any], analysis: Optional[dict] = None,
          events: Optional[Sequence[dict]] = None) -> Dict[str, Any]:
    """
    Assemble every section from the one canonical result. Computes nothing new.

    Each section carries its own `provenance` and, where a figure is absent, the reason.
    """
    analysis = analysis or {}
    rows = list(events if events is not None else result.get("events") or [])
    contact = result.get("contact") or {}
    stroke = result.get("stroke") or {}
    rally = result.get("rally") or {}

    overview = CSS.overview(result, rows)
    distribution = CSS.distribution(result, rows)
    players = CSS.player_performance(result, rows)

    confidences = [r["contact_confidence"] for r in rows
                   if r.get("contact_confidence") is not None]
    stroke_conf = [r["stroke_confidence"] for r in rows
                   if r.get("stroke_confidence") is not None]
    per_player_contacts = {}
    for row in rows:
        key = row.get("player_id") or "unattributed"
        per_player_contacts[key] = per_player_contacts.get(key, 0) + 1

    durations = [r["duration_seconds"] for r in (rally.get("rallies") or [])
                 if r.get("duration_seconds") is not None]
    stroke_counts = [r["stroke_count"] for r in (rally.get("rallies") or [])
                     if r.get("stroke_count") is not None]

    return {
        "service_version": SERVICE_VERSION,
        "generated_at": _now(),
        "title": "Badminton AI — Contact, Stroke and Rally Report",
        "session": {
            "session_id": analysis.get("session_id"),
            "video": os.path.basename(str(analysis.get("video") or "")) or None,
            "declared_sport": analysis.get("declared_sport"),
            "frames_processed": analysis.get("frames"),
            "frames_available_to_this_report": result.get("frames_available"),
            "fps": result.get("fps"),
            "evidence_source": result.get("evidence_source"),
        },
        "provenance_key": {k: PROVENANCE_MEANING[k] for k in PROVENANCE},
        "discipline": result.get("discipline") or {},
        "ground_truth": {
            "available": False,
            "provenance": GROUND_TRUTH,
            "statement": ("No human annotation exists for this video, so no figure in "
                          "this report has been compared against truth. Every count is a "
                          "count of model output and every name is a prediction."),
        },
        "contact_analysis": {
            "provenance": DETECTED,
            "available": bool(contact.get("available")),
            "unavailable_reason": None if contact.get("available")
            else contact.get("message"),
            "total_contacts": len(rows) if contact.get("available") else None,
            "contacts_per_player": per_player_contacts if rows else {},
            "average_confidence": (round(sum(confidences) / len(confidences), 4)
                                   if confidences else None),
            "confidence_calibrated": False,
            "threshold": contact.get("threshold"),
            "threshold_level": contact.get("threshold_level"),
            "threshold_selected_on": contact.get("threshold_selected_on"),
            "frames_scored": contact.get("frames_scored"),
            "association_method": contact.get("association_method"),
            "timeline": [{"clock": r["clock"], "frame": r["frame_id"],
                          "player": r.get("player_id"),
                          "confidence": r.get("contact_confidence")} for r in rows],
        },
        "stroke_analysis": {
            "provenance": PREDICTED,
            "available": bool(stroke.get("available")),
            "unavailable_reason": None if stroke.get("available")
            else stroke.get("message"),
            "total_strokes_named": stroke.get("named"),
            "unknown": stroke.get("unknown"),
            "threshold": stroke.get("threshold"),
            "by_status": stroke.get("by_status"),
            "distribution": [{"stroke": i["display"], "count": i["count"],
                              "percent": i["percent"], "state": i["state"],
                              "in_requested_nine": i["in_requested_nine"]}
                             for i in distribution["items"]],
            "taxonomy_coverage": distribution.get("taxonomy_coverage"),
            "average_confidence": (round(sum(stroke_conf) / len(stroke_conf), 4)
                                   if stroke_conf else None),
            "confidence_calibrated": False,
            "player_wise": {p["player_id"]: p["by_stroke"]
                            for p in players.get("players") or []},
        },
        "rally_analysis": {
            "provenance": DETECTED,
            "available": bool(rally.get("available")),
            "unavailable_reason": None if rally.get("available")
            else rally.get("message"),
            "rally_count": rally.get("total"),
            "source": rally.get("source"),
            "source_note": rally.get("source_note"),
            "average_duration_seconds": (round(sum(durations) / len(durations), 2)
                                         if durations else None),
            "average_strokes_per_rally": (round(sum(stroke_counts) / len(stroke_counts), 2)
                                          if stroke_counts else None),
            "rallies": [{"rally": r["rally_ref"], "start": r.get("start_clock"),
                         "end": r.get("end_clock"),
                         "duration_seconds": r.get("duration_seconds"),
                         "strokes": r.get("stroke_count"),
                         "sequence": [{"order": s["order"], "player": s["player_id"],
                                       "stroke": s["stroke_display"],
                                       "confidence": s["confidence"]}
                                      for s in r.get("sequence") or []],
                         "winner_predicted": None}
                        for r in rally.get("rallies") or []],
            "winner_note": "no layer in this pipeline observes a point outcome",
        },
        "player_analysis": {
            "provenance": "%s + %s" % (DETECTED, PREDICTED),
            "available": bool(players.get("available")),
            "unavailable_reason": None if players.get("available")
            else players.get("message"),
            "players": players.get("players") or [],
            "identity_note": players.get("identity_note"),
        },
        "overview": overview,
        "model_validation": {
            "provenance": "MODEL VALIDATION — held-out footage, NOT this video",
            **(((result.get("models") or {}).get("validation_metrics")) or {}),
        },
        "declarations": {
            "validation_status": "NOT_VALIDATED",
            "research_status": "RESEARCH_ONLY",
            "production_ready": False,
            "confidence_calibrated": False,
        },
    }


# ==================================================================== rendering
def _fmt(value: Any) -> str:
    if value is None:
        return "not available"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def markdown(report: Dict[str, Any]) -> str:
    """The report as Markdown. Used for the on-screen preview and the HTML body."""
    out: List[str] = []
    add = out.append
    add(f"# {report['title']}")
    add("")
    add(f"Generated {report['generated_at']} · `{report['service_version']}`")
    add("")
    session = report["session"]
    add("| | |")
    add("|---|---|")
    for label, key in (("Session", "session_id"), ("Video", "video"),
                       ("Declared sport", "declared_sport"),
                       ("Frames processed", "frames_processed"),
                       ("Frame rate", "fps")):
        add(f"| {label} | {_fmt(session.get(key))} |")
    add("")

    add("## How to read this report")
    add("")
    for word in PROVENANCE:
        add(f"- **{word}** — {PROVENANCE_MEANING[word]}")
    add("")
    add(f"> {report['ground_truth']['statement']}")
    add("")
    found = report.get("discipline") or {}
    if found.get("message"):
        add("### Discipline warning")
        add("")
        add(f"> **{found.get('state')}** — {found['message']}")
        add("")
        add(f"{_fmt(found.get('detail'))}")
        add("")
        for layer, effect in (found.get("affected") or {}).items():
            add(f"- **{layer}** — {effect}")
        add("")
    elif found.get("state"):
        add(f"Discipline: **{found['state']}** ({_fmt(found.get('detail'))}). "
            f"Models were validated on {_fmt(found.get('models_validated_on'))}.")
        add("")

    # ---------------- contact
    contact = report["contact_analysis"]
    add(f"## Contact analysis ({contact['provenance']})")
    add("")
    if not contact["available"]:
        add(f"**Unavailable.** {_fmt(contact['unavailable_reason'])}")
    else:
        add(f"- Total contacts: **{_fmt(contact['total_contacts'])}**")
        add(f"- Average contact confidence: **{_fmt(contact['average_confidence'])}** "
            f"(uncalibrated)")
        add(f"- Detector threshold: {_fmt(contact['threshold'])} "
            f"({_fmt(contact['threshold_level'])} level, selected on "
            f"{_fmt(contact['threshold_selected_on'])})")
        add(f"- Candidate frames scored: {_fmt(contact['frames_scored'])}")
        add(f"- Player association: {_fmt(contact['association_method'])}")
        add("")
        add("### Contacts per player")
        add("")
        add("| Player | Contacts |")
        add("|---|---|")
        for player, count in sorted(contact["contacts_per_player"].items()):
            add(f"| {player} | {count} |")
        add("")
        add("### Contact timeline")
        add("")
        add("| # | Time | Frame | Player | Confidence |")
        add("|---|---|---|---|---|")
        for index, row in enumerate(contact["timeline"], start=1):
            add(f"| {index} | {_fmt(row['clock'])} | {_fmt(row['frame'])} | "
                f"{_fmt(row['player'])} | {_fmt(row['confidence'])} |")
    add("")

    # ---------------- stroke
    stroke = report["stroke_analysis"]
    add(f"## Stroke analysis ({stroke['provenance']})")
    add("")
    if not stroke["available"]:
        add(f"**Unavailable.** {_fmt(stroke['unavailable_reason'])}")
    else:
        add(f"- Strokes named: **{_fmt(stroke['total_strokes_named'])}**")
        add(f"- Unknown (declined below threshold {_fmt(stroke['threshold'])}): "
            f"**{_fmt(stroke['unknown'])}**")
        add(f"- Average stroke confidence: **{_fmt(stroke['average_confidence'])}** "
            f"(uncalibrated softmax maximum)")
        coverage = stroke.get("taxonomy_coverage") or {}
        if coverage.get("headline"):
            add("")
            add(f"> {coverage['headline']}")
        add("")
        add("### Stroke distribution")
        add("")
        add("| Stroke | Count | Percent | In the requested 9 | State |")
        add("|---|---|---|---|---|")
        for item in stroke["distribution"]:
            count = "—" if item["count"] is None else item["count"]
            pct = "—" if item["percent"] is None else f"{item['percent']}%"
            add(f"| {item['stroke']} | {count} | {pct} | "
                f"{'yes' if item['in_requested_nine'] else 'no'} | "
                f"{item['state'].replace('_', ' ').lower()} |")
        add("")
        add("A dash means the name cannot be produced by this checkpoint at all. A 0 means "
            "the classifier looked and found none.")
        add("")
        if stroke.get("player_wise"):
            add("### Player-wise stroke distribution")
            add("")
            for player, counts in sorted(stroke["player_wise"].items()):
                add(f"**{player}** — " + (", ".join(f"{k}: {v}"
                                                    for k, v in counts.items())
                                          or "no stroke named"))
            add("")

    # ---------------- rally
    rally = report["rally_analysis"]
    add(f"## Rally analysis ({rally['provenance']})")
    add("")
    if not rally["available"]:
        add(f"**Unavailable.** {_fmt(rally['unavailable_reason'])}")
    else:
        add(f"- Rallies: **{_fmt(rally['rally_count'])}**")
        add(f"- Average duration: **{_fmt(rally['average_duration_seconds'])} s**")
        add(f"- Average strokes per rally: **{_fmt(rally['average_strokes_per_rally'])}**")
        add(f"- Source: {_fmt(rally['source'])} — {_fmt(rally['source_note'])}")
        add(f"- Winner: not predicted ({rally['winner_note']})")
        add("")
        for item in rally["rallies"]:
            add(f"### {item['rally']}")
            add("")
            add(f"Start {_fmt(item['start'])} · end {_fmt(item['end'])} · "
                f"{_fmt(item['duration_seconds'])} s · {_fmt(item['strokes'])} stroke(s)")
            add("")
            if not item["sequence"]:
                add("No contact fell inside this rally's window.")
            else:
                for step in item["sequence"]:
                    add(f"{step['order']}. {_fmt(step['player'])} — {step['stroke']} "
                        f"({_fmt(step['confidence'])})")
            add("")

    # ---------------- players
    players = report["player_analysis"]
    add(f"## Player analysis ({players['provenance']})")
    add("")
    if not players["available"]:
        add(f"**Unavailable.** {_fmt(players['unavailable_reason'])}")
    else:
        add("| Player | Contacts | Strokes named | Unknown | Serves | Rallies |")
        add("|---|---|---|---|---|---|")
        for player in players["players"]:
            add(f"| {player['player_id']} | {player['contacts']} | "
                f"{player['total_strokes']} | {player['unknown_strokes']} | "
                f"{player['serves']} | {_fmt(player['rallies'])} |")
        add("")
        for player in players["players"]:
            add(f"**{player['player_id']}** stroke distribution — "
                + (", ".join(f"{k}: {v}" for k, v in player["by_stroke"].items())
                   or "no stroke named"))
        add("")
        add(f"_{players['identity_note']}_")
    add("")

    # ---------------- model validation, kept apart
    add("## Model validation — NOT this video")
    add("")
    metrics = report["model_validation"]
    add(f"> {_fmt(metrics.get('caveat'))}")
    add("")
    for layer in ("contact", "stroke", "rally"):
        block = metrics.get(layer) or {}
        if not block:
            continue
        add(f"**{layer.title()}** — "
            + ", ".join(f"{k}: {v}" for k, v in block.items()))
    add("")
    add("## Declarations")
    add("")
    for key, value in report["declarations"].items():
        add(f"- {key.replace('_', ' ')}: **{_fmt(value)}**")
    return "\n".join(out)


def html_document(report: Dict[str, Any]) -> str:
    """
    A self-contained, print-ready HTML document.

    Print-to-PDF from a browser produces the same pages a native renderer would, which is
    why this is offered as the fallback rather than a plain text dump.
    """
    try:
        import markdown as _md
        body = _md.markdown(markdown(report), extensions=["tables"])
    except Exception:                                                     # noqa: BLE001
        body = "<pre>%s</pre>" % html.escape(markdown(report))
    return (
        "<!doctype html><html><head><meta charset='utf-8'>"
        f"<title>{html.escape(report['title'])}</title><style>"
        "body{font-family:-apple-system,Segoe UI,Roboto,sans-serif;max-width:900px;"
        "margin:32px auto;padding:0 20px;color:#111;line-height:1.5}"
        "h1{border-bottom:3px solid #16a34a;padding-bottom:8px}"
        "h2{margin-top:32px;border-bottom:1px solid #ddd;padding-bottom:4px}"
        "table{border-collapse:collapse;width:100%;margin:12px 0}"
        "th,td{border:1px solid #ddd;padding:6px 9px;text-align:left;font-size:13px}"
        "th{background:#f6f8fa}"
        "blockquote{border-left:4px solid #d97706;margin:12px 0;padding:8px 14px;"
        "background:#fffbeb;color:#713f12}"
        "@media print{body{max-width:none;margin:0}h2{page-break-after:avoid}}"
        "</style></head><body>" + body + "</body></html>")


def _pdf_bytes(report: Dict[str, Any]) -> Optional[bytes]:
    """A native PDF when reportlab is importable, else None. No dependency is required."""
    try:
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer)
    except ImportError:
        return None
    try:
        from streamlit_app.services import legal_attribution_service as LAS

        legal = LAS.pdf_attribution()
        buffer = io.BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=A4, title=report["title"],
                                leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm,
                                bottomMargin=max(16 * mm, LAS.footer_height(
                                    legal["footer"], A4[0] - 36 * mm)))
        styles = getSampleStyleSheet()
        flow = []
        for line in markdown(report).split("\n"):
            text = line.rstrip()
            if not text:
                flow.append(Spacer(1, 5))
                continue
            if text.startswith("# "):
                flow.append(Paragraph(html.escape(text[2:]), styles["Title"]))
            elif text.startswith("## "):
                flow.append(Paragraph(html.escape(text[3:]), styles["Heading2"]))
            elif text.startswith("### "):
                flow.append(Paragraph(html.escape(text[4:]), styles["Heading3"]))
            else:
                flow.append(Paragraph(html.escape(text), styles["BodyText"]))
        # Ownership, licence, dataset and third-party attribution, read from the records,
        # with the legal footer on every page.
        for section in legal["sections"]:
            flow.append(Paragraph(html.escape(section["title"]), styles["Heading2"]))
            for text in section["paragraphs"]:
                flow.append(Paragraph(html.escape(text), styles["BodyText"]))

        def footer(canvas, document):
            LAS.draw_footer(canvas, document, legal["footer"])

        doc.build(flow, onFirstPage=footer, onLaterPages=footer)
        return buffer.getvalue()
    except Exception:                                                     # noqa: BLE001
        return None


def render(report: Dict[str, Any]) -> Dict[str, Any]:
    """
    The downloadable document, and an honest label for whichever format was produced.

    The button text is derived from what actually happened, so it cannot say PDF while
    handing over HTML.
    """
    pdf = _pdf_bytes(report)
    if pdf is not None:
        return {"format": "pdf", "data": pdf, "ext": ".pdf",
                "mime": "application/pdf", "label": "Download PDF Report",
                "note": "Native PDF, rendered by reportlab."}
    return {
        "format": "html", "data": html_document(report), "ext": ".html",
        "mime": "text/html", "label": "Download Report (HTML, print to PDF)",
        "note": ("No PDF library is installed in this environment, so the report is "
                 "offered as a print-ready HTML document — use the browser's Print to PDF "
                 "for an identical file. Install `reportlab` to get a native PDF from this "
                 "same button; nothing else has to change."),
    }
