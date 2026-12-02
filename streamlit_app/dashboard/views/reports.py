"""
📄 Reports — the match report as a PDF, a JSON file or a CSV.

WHERE THE NUMBERS COME FROM
    The same cached analysis the Contact & Stroke page renders, reached through
    `contact_stroke.result_for`. Nothing is recomputed here and no model is loaded: a
    second call to the analyser would load the checkpoints again and could disagree with
    what the other page shows.

WHAT IS AND IS NOT IN THE USER REPORT
    Research governance is out - approval registries, label-mapping status, taxonomy
    activation, shippability flags. A coach reading a match report has no use for how the
    project decides what it may say.

    Two limits stay in, because they change how the numbers should be read: the pipeline
    resolves a court SIDE rather than a person, and model validation figures are not this
    video's accuracy. Dropping those would not be tidying; it would make the report claim
    more than it measured.
"""
from __future__ import annotations

import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import match_report_service as MR         # noqa: E402
from streamlit_app.services import match_format_service as MF          # noqa: E402
from streamlit_app.services import stroke_report_diagnostics as SRD    # noqa: E402
from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC      # noqa: E402
from streamlit_app.dashboard.views import contact_stroke as CS        # noqa: E402


def _stem(report) -> str:
    name = str((report.get("overview") or {}).get("video") or "match")
    return os.path.splitext(os.path.basename(name))[0] or "match"


def _result_key(result) -> str:
    """What the diagnostics depend on in the result: each contact's frame, side and status."""
    import hashlib
    import json
    rows = [(e.get("frame_id"), e.get("side"), e.get("stroke_status"))
            for e in (result or {}).get("events") or []]
    return hashlib.sha256(json.dumps(rows, default=str).encode("utf-8")).hexdigest()


@st.cache_data(ttl=1800, show_spinner="Checking why each contact was or was not named…")
def _diagnostics(session_id: str, result_key: str, _result, _analysis):
    """The court check and hitter cross-check, read from the stored frames. Runs no model."""
    from streamlit_app.services import pipeline_service as PS
    return SRD.diagnose(_result, PS.frame_records(session_id), _analysis)


def _diagnostics_for(ctx, result):
    analysis = ctx.get("analysis") or {}
    try:
        if analysis.get("session_id"):
            return _diagnostics(str(analysis["session_id"]), _result_key(result), result,
                                analysis)
        return SRD.diagnose(result, ctx.get("frames") or [], analysis)
    except Exception:                                                # noqa: BLE001
        import logging
        logging.getLogger("dashboard").exception("stroke diagnostics failed")
        return None


def _scoreboard_downloads(ctx) -> None:
    """The scoreboard OCR record and its settled points, when the OCR has run."""
    from src.scoreboard import store as SB
    from streamlit_app.services import match_visuals_service as MV
    from streamlit_app.services import video_analysis_service as VA
    sid = (ctx.get("analysis") or {}).get("session_id") or ""
    doc = SB.load(sid)
    if not doc:
        return
    from streamlit_app.dashboard.views import contact_stroke as _CS
    _CS.canonical_rallies(ctx)      # one rally record set for every page (O18)
    data = MV.points(doc, MV.rally_inputs(VA.rally_rows(ctx.get("frames") or [])))
    cols = st.columns(2)
    cols[0].download_button("Scoreboard OCR record (JSON)", json.dumps(doc, indent=1,
                                                                       default=str),
                            file_name="%s_scoreboard.json" % sid, mime="application/json",
                            key="rp_sb_json")
    if data.get("available"):
        cols[1].download_button("Settled points (CSV)", MV.points_csv(data),
                                file_name="%s_points.csv" % sid, mime="text/csv",
                                key="rp_sb_csv")


def render(ctx) -> None:
    analysis = ctx.get("analysis")
    if not analysis:
        st.info("No analysis is loaded.\n\n"
                "Upload and process a video on the **Video Analysis** page, then return "
                "here to download the report.")
        return

    _scoreboard_downloads(ctx)
    try:
        result = CS.result_for(ctx)
    except Exception:                                                # noqa: BLE001
        import logging
        logging.getLogger("dashboard").exception("report source failed")
        st.error("The analysis could not be read, so no report can be built. The other "
                 "pages are unaffected.")
        return

    diagnostics = _diagnostics_for(ctx, result)
    report = MR.build(result, analysis, diagnostics=diagnostics)
    if not report.get("available"):
        st.info(report.get("reason") or "No completed analysis is available.")
        return

    # The format limitation belongs ABOVE the numbers it qualifies, and above the
    # download buttons: a reader who exports before scrolling still sees it, and the
    # exported files carry the same statement in their own header.
    FN.banner(MF.format_of(result))

    overview = report["overview"]
    st.markdown("<div class='bd-section'>Match summary</div>", unsafe_allow_html=True)
    cards = st.columns(5)
    for column, (title, key, icon) in zip(cards, (
            ("Contacts", "contacts", "◉"),
            ("Strokes named", "strokes_named", "🏸"),
            ("Rallies", "rallies", "🔄"),
            ("Players", "players_detected", "👤"),
            ("Duration (s)", "duration_seconds", "⏱"))):
        value = overview.get(key)
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", icon,
                    available=value is not None),
            unsafe_allow_html=True)

    status = report.get("stroke_model_status") or {}
    if status:
        # The stroke model's status is stated, never left blank: a reader seeing 0 named
        # strokes must be told whether the model ran, abstained, or never got the chance.
        st.markdown("<div class='bd-section'>Stroke model</div>", unsafe_allow_html=True)
        (st.info if status["status"] == SRD.PREDICTED else st.warning)(
            "**Stroke model status: %s.** %s" % (status["status"], status["explanation"]))
        prov = status.get("provenance") or {}
        st.caption("Model: %s · score: %s" % (prov.get("stroke_model_version") or "not loaded",
                                              prov.get("score_meaning")))

    st.markdown("<div class='bd-section'>Download</div>", unsafe_allow_html=True)
    stem = _stem(report)
    columns = st.columns(3)

    pdf = MR.pdf_bytes(report)
    if pdf:
        columns[0].download_button("📄  Download PDF", pdf,
                                   file_name="%s_report.pdf" % stem,
                                   mime="application/pdf", key="rep_pdf",
                                   width="stretch", type="primary")
    else:
        columns[0].button("📄  PDF unavailable", key="rep_pdf_off", disabled=True,
                          width="stretch")
        columns[0].caption("The PDF library is not installed in this environment. The "
                           "JSON and CSV below carry the same figures.")

    columns[1].download_button("🧾  Download JSON", MR.json_bytes(report),
                               file_name="%s_report.json" % stem,
                               mime="application/json", key="rep_json",
                               width="stretch")
    columns[2].download_button("📊  Download CSV", MR.csv_text(result, diagnostics),
                               file_name="%s_events.csv" % stem, mime="text/csv",
                               key="rep_csv", width="stretch")
    st.caption("The PDF is the readable report. The JSON carries the full structure, "
               "and the CSV is one row per detected contact for a spreadsheet.")

    with st.expander("What the report contains"):
        st.markdown(
            "1. Match overview\n2. Player statistics\n3. Contact analysis\n"
            "4. Stroke analysis\n5. Rally analysis\n6. Performance summary\n"
            "7. Analysis metadata")
        meta = report["analysis_metadata"]
        st.caption(meta["player_identity_note"])
        st.caption(meta["accuracy_note"])

    st.markdown("<div class='bd-section'>Preview</div>", unsafe_allow_html=True)
    st.markdown("**Players**")
    st.dataframe([{k: v for k, v in row.items() if k != "by_stroke"}
                  for row in report["players"]], width="stretch", hide_index=True)
    strokes = report["strokes"]
    if strokes["distribution"]:
        st.markdown("**Stroke distribution**")
        st.dataframe([{"Stroke": name, "Count": count}
                      for name, count in strokes["distribution"].items()],
                     width="stretch", hide_index=True)
    if report["rallies"]["list"]:
        st.markdown("**Rallies**")
        st.dataframe([{k: v for k, v in row.items() if k != "sequence"}
                      for row in report["rallies"]["list"]],
                     width="stretch", hide_index=True)
