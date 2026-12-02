"""
🎯 Contact & Stroke Analysis — the event chain, end to end, on the loaded video.

WHAT THIS PAGE IS
    VIDEO → CONTACT → STROKE → RALLY → PLAYER ANALYTICS → REPORT, over the analysis
    already in session. It presents; it does not compute. Every figure comes from
    `contact_stroke_service`, which loads the two trained checkpoints once and calls them.

    There is no model, no threshold, no taxonomy and no arithmetic on a measurement in this
    file. That is not a style preference: the existing dashboard tests read a view's source
    and reject a name, a sum or a pipeline import, and those guards are the reason a page
    cannot quietly disagree with the service behind it.

THE THREE THINGS THIS PAGE IS CAREFUL NOT TO IMPLY
    1. That the model's validation numbers describe THIS video. They do not. This video
       has no human annotation, so the accuracy of the events on screen is not measurable.
       The validated figures are shown once, in an expander, labelled as being about the
       model and measured on held-out footage.
    2. That the display confidence slider changes inference. It hides rows that were
       already detected. It is labelled "Display confidence filter" and reports how many
       rows it hid.
    3. That the classifier can name all nine requested strokes. It can name seven. High
       Serve and Low Serve are shown with the reason they cannot be produced, and a serve
       is reported undifferentiated rather than guessed into one of them.

WHY UNKNOWN IS PRINTED RATHER THAN THE BEST GUESS
    The classifier declines below its own threshold. A declined contact is a real outcome
    with a real cause, and `Unknown` is the honest rendering of it. The ranking it nearly
    said is available per row, so nothing is lost by not pretending.
"""
from __future__ import annotations

import csv
import io
import json
import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import contact_stroke_service as CSS           # noqa: E402
from streamlit_app.services import contact_analysis_router as CAR          # noqa: E402
from streamlit_app.services import event_overlay_service as EOS            # noqa: E402
from streamlit_app.services import event_report_service as ERS             # noqa: E402
from streamlit_app.services import stroke_display_taxonomy as TAX          # noqa: E402
from streamlit_app.services import match_format_service as MF          # noqa: E402
from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402
from streamlit_app.services import doubles_identity_evidence_service as DIE  # noqa: E402
from streamlit_app.services import hitter_evidence_service as HES       # noqa: E402
from streamlit_app.services import contact_attribution_service as CAS   # noqa: E402
from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402
from streamlit_app.dashboard import charts as CH                           # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES           # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC           # noqa: E402

# Widget keys. `cs_` because `cd_` is already the unified coach dashboard's prefix.
K_MINCONF = "cs_minconf"
K_PLAYER = "cs_player"
K_RALLY = "cs_rally"
K_STROKE = "cs_stroke"
K_TIMELINE = "cs_timeline"
K_RALLY_PICK = "cs_rally_pick"
K_OVERLAY_PATH = "cs_overlay_path"


@st.cache_resource(show_spinner="Loading the contact and stroke models…")
def _models():
    """
    Loaded ONCE per process, not once per frame and not once per rerun.

    `@st.cache_resource` is the right decorator: these are two torch modules on a device,
    not data. Re-loading them on every rerun would put a visible pause on every widget
    interaction, and re-loading per frame is the anti-pattern the brief names.
    """
    return CSS.load_models()


@st.cache_data(ttl=1800, show_spinner="Detecting contacts and classifying strokes…")
def _analysis(_cache_key: str, session_id: str, _labels_key: str):
    """
    The whole event chain for one analysis, cached on the analysis's own cache key.

    Keyed on a STRING rather than on the analysis dict, for the reason
    `dashboard/state.py` records: an unhashable dict churns identity every rerun and turns
    the cache into a permanent miss. The frames are re-read here rather than passed in for
    the same reason.
    """
    from streamlit_app.services import pipeline_service as PS
    analysis = PS.load_analysis(session_id) if session_id else None
    frames = PS.frame_records(session_id) if session_id else []
    from streamlit_app.services import contact_identity_service as CID
    # persistent players re-key the result AFTER the pinned contact service has run
    return CID.apply(CSS.analyse(_models(), frames, analysis,
                                 json.loads(_labels_key or "{}")), frames, analysis)


@st.cache_data(ttl=1800, show_spinner="Detecting contacts and classifying strokes…")
def _flagged_analysis(config_key: str, session_id: str, _labels_key: str):
    """
    The FLAGGED route's result, cached apart from `_analysis` (owner-authorised, 2026-10-10).

    A separate cached function is a separate cache, so a legacy result and an experimental one
    can never be served for each other. `config_key` IS hashed - it has no leading underscore -
    and names every flag, court-policy, model and contract version that can change the answer
    (`contact_analysis_router.config_key`), so a configuration change cannot return a stale
    result. A result whose experimental part failed is raised past the cache, never stored.
    Reached only when `contact_analysis_router.decide()` routes here; by default it does not.
    """
    from streamlit_app.services import pipeline_service as PS
    analysis = PS.load_analysis(session_id) if session_id else None
    frames = PS.frame_records(session_id) if session_id else []
    return CAR.cacheable(CAR.run(_models(), frames, analysis,
                                 json.loads(_labels_key or "{}")))


def _flagged_result(ctx, decision, session_id, labels_key):
    """The flagged route; an uncacheable result is returned for this render only."""
    if not session_id:
        return CAR.run(_models(), ctx.get("frames") or [], ctx.get("analysis"),
                       ctx.get("labels") or {}, decision)
    try:
        return _flagged_analysis(CAR.config_key(ctx, _models(), decision, labels_key),
                                 str(session_id), labels_key)
    except CAR.Uncacheable as exc:
        return exc.result


def result_for(ctx):
    """
    Public entry to the SAME cached result this page renders.

    The Reports page needs the identical analysis. Calling `CSS.analyse` again from
    there would load the models a second time and could disagree with what this page
    shows; going through this accessor hits the same `@st.cache_data` entry.
    """
    result = with_hitter_evidence(_result(ctx), ctx)
    # the rallies are published again FROM the result that carries the hitter states, so
    # the canonical set every page and the coach read names a hitter only where committed
    try:
        CRS.publish(ctx.get("frames"), CRS.from_result(result, ctx.get("analysis")))
    except Exception:                                                     # noqa: BLE001
        pass
    return result


def _result(ctx):
    """
    The cached result, with its rallies published as the canonical set for these frames.

    Every page reaches the result through here, so every page and every service that is
    handed the same frames reads the same rally records (canonical_rally_service).
    """
    result = _compute_result(ctx)
    try:
        CRS.publish(ctx.get("frames"), CRS.from_result(result, ctx.get("analysis")))
    except Exception:                                                     # noqa: BLE001
        pass
    return result


def with_hitter_evidence(result, ctx):
    """
    The result with a hitter state on every contact (hitter_evidence_service), using the
    doubles slot certainty of this analysis where there is one. Applied in `result_for`, the
    accessor every page and the coach call, so no page shows a contact without it. `_result`
    itself stays byte-identical to the legacy result: existing tests freeze that output. If the layer cannot run, the
    result says NOT_EVALUATED and names no hitter state; it never falls back to a guess.
    """
    if not isinstance(result, dict):
        return result
    try:
        checker, _certainty = DIE.checker(ctx.get("analysis"), ctx.get("frames"))
        return HES.apply(result, checker)
    except Exception as exc:                                              # noqa: BLE001
        out = dict(result)
        out["hitter_attribution"] = {
            "service_version": HES.SERVICE_VERSION, "available": False,
            "state": "NOT_EVALUATED", "counts": {s: 0 for s in HES.STATES},
            "inferred_gaps": [], "evidence_label": HES.EVIDENCE_LABEL,
            "message": "The hitter evidence layer could not run (%s)." % type(exc).__name__}
        return out


def canonical_rallies(ctx):
    """The one rally record set for the loaded analysis. Computes the result if needed."""
    if ctx.get("analysis") is not None:
        try:
            result_for(ctx)
        except Exception:                                                 # noqa: BLE001
            pass
    return CRS.for_frames(ctx.get("frames"))


def _compute_result(ctx):
    """The cached result for the loaded analysis, or a live call when it has no id."""
    analysis = ctx.get("analysis") or {}
    session_id = analysis.get("session_id")
    labels_key = json.dumps(ctx.get("labels") or {}, sort_keys=True)
    # Legacy unless the integration file routes to the flagged entry point (default: it does
    # not); every configuration doubt resolves to legacy inside `decide()`.
    decision = CAR.decide()
    if decision["route"] == CAR.FLAGGED:
        return _flagged_result(ctx, decision, session_id, labels_key)
    if session_id:
        return _analysis(str(ctx.get("key") or session_id), str(session_id), labels_key)
    # An analysis held only in memory still deserves the page; it just cannot be cached.
    from streamlit_app.services import contact_identity_service as CID
    return CID.apply(CSS.analyse(_models(), ctx.get("frames") or [], analysis,
                                 ctx.get("labels") or {}), ctx.get("frames") or [], analysis)


# ==================================================================== sections
def _stage_board(ctx, result) -> None:
    """
    Real pipeline stages, in real states. Nothing here advances on a timer.

    Perception rows are read from the stored analysis's own stage block, so a tick means
    the pipeline reported that stage reached. The four event rows are read from this
    page's own result.
    """
    board = CSS.stage_board(ctx.get("analysis"), result)
    st.markdown("<div class='bd-section'>Processing stages</div>",
                unsafe_allow_html=True)
    columns = st.columns(4)
    for index, row in enumerate(board):
        target = columns[index % 4]
        target.markdown(f"{row['glyph']} {row['label']}")
        if row.get("detail"):
            target.caption(row["detail"])
    if CSS.all_complete(board):
        st.success("All analysis complete ✅")
    else:
        st.caption("A ⚠️ row means that stage did not produce a usable result for this "
                   "video. The reason is printed beside it, and every other section on "
                   "this page still works.")


def _discipline_banner(result) -> None:
    """
    Singles or doubles, and what that means for the numbers below.

    Shown at the very top when it is doubles, because it changes how the per-player tables
    must be read and a reader who scrolls past it has already been misled.
    """
    fmt = MF.format_of(result)
    # The brief's exact wording first, then this page's own detail. The two say the same
    # thing at different depths; the standard notice is what a reader compares across
    # pages, so it must be identical everywhere and appear before the page-specific text.
    FN.banner(fmt, show_measurement=False)

    found = result.get("discipline") or {}
    if found.get("state") == CSS.DOUBLES:
        st.caption("%s Affected: %s"
                   % (found.get("detail") or "",
                      "; ".join(f"{k} — {v}"
                                for k, v in (found.get("affected") or {}).items())))
    elif found.get("state") == CSS.DISCIPLINE_UNKNOWN and found.get("detail"):
        st.caption("Format not determined: %s" % found["detail"])


def _overview(result, events) -> None:
    st.markdown("<div class='bd-section'>Overview</div>", unsafe_allow_html=True)
    facts = CSS.overview(result, events)
    cards = st.columns(4)
    spec = (("Contacts", "contacts", "🎯", "contacts_note"),
            ("Strokes named", "strokes_named", "🏸", "strokes_note"),
            ("Rallies", "rallies", "🔄", "rallies_note"),
            ("Event span (s)", "span_seconds", "⏱", None))
    for column, (title, key, icon, note_key) in zip(cards, spec):
        value = facts.get(key)
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", icon,
                    available=value is not None),
            unsafe_allow_html=True)
        if value is None and note_key and facts.get(note_key):
            column.caption(facts[note_key])
    if facts.get("first_event_clock"):
        st.caption("First event %s · last event %s · %s unknown stroke(s)"
                   % (facts["first_event_clock"], facts["last_event_clock"],
                      facts.get("strokes_unknown")))


def _video(ctx, result, events) -> None:
    """The video, with every event offered as a seek point."""
    st.markdown("<div class='bd-section'>Video</div>", unsafe_allow_html=True)
    analysis = ctx.get("analysis") or {}
    source = analysis.get("annotated_video") or (
        st.session_state.get("uploaded_video") or {}).get("path")
    if not source or not os.path.exists(str(source)):
        st.caption("No video file is available for playback in this session. Every table "
                   "below still works.")
        return
    if analysis.get("annotated_video"):
        st.caption("Showing the annotated render this analysis produced. Contact and "
                   "stroke overlays appear on it only if they were enabled for that run.")

    timeline = CSS.timeline(result, events)
    options = {"Start of video": 0}
    if timeline["available"]:
        for point in timeline["points"]:
            options[point["choice"]] = point["seconds"]
    overlay = st.session_state.get(K_OVERLAY_PATH)
    playing = overlay if (overlay and os.path.exists(str(overlay))) else source
    if playing == overlay:
        st.success("Showing the contact/stroke overlay rendered from this analysis.")

    chosen = st.selectbox("Jump to an event", list(options), key=K_TIMELINE)
    # `chosen` can come back None when the widget's stored value belongs to a previous
    # video and no longer names an option. `options[None]` then raised KeyError: None on
    # a page the reader could not navigate away from. The player still renders; it just
    # starts at the beginning and says so.
    if chosen is None or chosen not in options:
        st.video(str(playing))
        st.caption("Select an event to jump to.")
    else:
        st.video(str(playing), start_time=CSS.seek_seconds(options[chosen]))
    if not timeline["available"]:
        st.caption(timeline["message"])

    _overlay_controls(ctx, result, events, source)


def _overlay_controls(ctx, result, events, source) -> None:
    """
    Render the contact/stroke overlay on demand.

    On demand rather than automatically: it writes a video file and takes about as long as
    the clip, and doing that on every page load would make the screen feel broken. The
    existing overlays are delegated to the pipeline's own renderer, so this adds the badge
    and nothing else.
    """
    with st.expander("Render the annotated video with contact and stroke overlays"):
        if not events:
            st.caption("No event to draw. Render becomes available once a contact is "
                       "detected.")
            return
        st.caption("Existing overlays — player boxes, player ids, racket, shuttle, court — "
                   "are drawn by the pipeline's own renderer, unchanged. This adds a badge "
                   "on the frames where a contact was detected, held for %d frames so it "
                   "is readable, and draws nothing on any other frame."
                   % EOS.HOLD_FRAMES)
        if st.button("Render overlay video", key="cs_render", type="primary"):
            bar = st.progress(0.0, text="starting…")

            def on_progress(done, total):
                bar.progress(CSS.progress_fraction(done, total),
                             text=CSS.progress_caption(done, total))

            with st.spinner("Drawing overlays…"):
                out = EOS.render(source, ctx.get("frames") or [], events,
                                 overlays=st.session_state.get("overlays"),
                                 on_progress=on_progress)
            bar.empty()
            if not out.get("ok"):
                st.error(out.get("message") or "The overlay could not be rendered.")
                st.caption("Every table and export on this page is unaffected.")
                return
            st.session_state[K_OVERLAY_PATH] = out["path"]
            st.success("Wrote %d frame(s) with %d badge frame(s) across %d event(s)."
                       % (out["frames_written"], out["badges_drawn"],
                          out["event_frames"]))
            st.caption(out["provenance"])
            st.rerun()


def _timeline(result, events) -> None:
    """
    The interactive timeline. Clicking a point is a selection, which seeks the player.

    Streamlit cannot command an `st.video` element to seek from a click, so the
    interaction is a selection that feeds the same seek control the video uses - the
    closest supported behaviour rather than a broken one.
    """
    st.markdown("<div class='bd-section'>Event timeline</div>", unsafe_allow_html=True)
    timeline = CSS.timeline(result, events)
    if not timeline["available"]:
        st.info(timeline["message"])
        return
    go = CH.plotly()
    if go is None:
        CH.no_plotly()
        st.dataframe(timeline["points"], width="stretch")
        return

    labels = sorted({p["label"] for p in timeline["points"]})
    figure = go.Figure()
    for label in labels:
        group = [p for p in timeline["points"] if p["label"] == label]
        figure.add_trace(go.Scatter(
            x=[p["seconds"] for p in group],
            y=[p["player_id"] or "unattributed" for p in group],
            mode="markers", name=label,
            marker=dict(size=13, color=CH.colour_for(label, labels)),
            customdata=[[p["clock"], p["rally_id"] or "—",
                         p["contact_confidence"], p["stroke_confidence"]]
                        for p in group],
            hovertemplate=("<b>" + label + "</b><br>%{customdata[0]}<br>"
                           "player %{y}<br>rally %{customdata[1]}<br>"
                           "contact %{customdata[2]}<br>stroke %{customdata[3]}"
                           "<extra></extra>")))
    CH.layout(figure, "", "seconds", None, 260)
    st.plotly_chart(figure, width="stretch", key="cs_timeline_chart")
    st.caption("One marker per contact, coloured by stroke. Span %s → %s."
               % (timeline["span"]["start_clock"], timeline["span"]["end_clock"]))

    picked = st.selectbox("Event details", [p["choice"] for p in timeline["points"]],
                          key="cs_tl_pick")
    point = next((p for p in timeline["points"] if p["choice"] == picked), None)
    if point:
        detail = st.columns(5)
        for column, (title, value) in zip(detail, (
                ("Time", point["clock"]), ("Frame", point["frame_id"]),
                ("Player", point["player_id"] or "Not attributed"),
                ("Stroke", point["label"]),
                ("Rally", point["rally_id"] or "Not segmented"))):
            column.markdown(MC.html(title, str(value), "", available=value is not None),
                            unsafe_allow_html=True)
        st.caption("Contact confidence %s · stroke confidence %s. Both uncalibrated."
                   % (point["contact_confidence"], point["stroke_confidence"]))


def _contacts(result, events) -> None:
    fmt = MF.format_of(result)
    st.markdown("<div class='bd-section'>Contact analysis</div>",
                unsafe_allow_html=True)
    contact = result.get("contact") or {}
    if not contact.get("available"):
        st.warning("**Contact analysis unavailable.** %s" % (contact.get("message") or ""))
        st.caption("Detection, tracking, pose and shuttle trajectory are unaffected and "
                   "are shown on the Shots and Performance screens.")
        return
    rows = [r for r in events if r.get("contact")]
    st.caption("%d contact event(s) on screen. The detector scored %s candidate frame(s) "
               "at a %s-level threshold of %s, calibrated on %s."
               % (len(rows), contact.get("frames_scored"),
                  contact.get("threshold_level"), contact.get("threshold"),
                  contact.get("threshold_selected_on")))
    display = [{
        "Contact": index,
        "Time": row["clock"],
        "Frame": row["frame_id"],
        fmt["column_header"]: MF.label_for(row["player_id"], fmt),
        "Confidence": row["contact_confidence"],
        "Rally": row["rally_id"] or "—",
    } for index, row in enumerate(rows, start=1)]
    st.dataframe(display, width="stretch", hide_index=True)
    st.caption(contact.get("confidence_note") or "")
    # An analysis with no contact has no association method, and `%s` rendered that as
    # the Python repr: "Player association: None." - which reads as a named method rather
    # than as an absence. Absence is stated in words.
    method = contact.get("association_method")
    st.caption("Player association: %s. %s"
               % (method if method else
                  "not applicable - no contact was detected to associate",
                  "PLAYER_01 is the far (top) half, PLAYER_02 the near (bottom) half."))


def _strokes(result, events) -> None:
    fmt = MF.format_of(result)
    st.markdown("<div class='bd-section'>Stroke analysis</div>", unsafe_allow_html=True)
    stroke = result.get("stroke") or {}
    if not stroke.get("available"):
        st.warning("**Stroke analysis unavailable.** %s" % (stroke.get("message") or ""))
        st.caption("Contact events, detection, tracking and rally information above are "
                   "unaffected.")
        return

    coverage = stroke.get("taxonomy_coverage") or {}
    if coverage.get("verdict") == TAX.TAXONOMY_MISMATCH:
        st.warning("**%s** — %s\n\n%s"
                   % (TAX.TAXONOMY_MISMATCH, coverage.get("headline"),
                      coverage.get("mismatch_detail") or ""))
    elif coverage.get("requested_missing"):
        st.info("**%s**" % coverage.get("headline"))

    # A REASON COLUMN, not just a label. Five different inference statuses render as the
    # single word "Unknown", and they are not the same event: one is a class the model
    # ranked first but below its threshold, another is a contact it could never run on
    # because no player was associated with it. Only the first has anything to do with
    # the threshold, and a reader who cannot tell them apart will reach for the threshold
    # for both.
    display = []
    for row in events:
        contract = row.get("classification") or {}
        ranked = contract.get("ranked_label")
        display.append({
            "Time": row["clock"],
            fmt["column_header"]: MF.label_for(row["player_id"], fmt),
            "Stroke": row.get("stroke") or TAX.UNKNOWN_DISPLAY,
            "Confidence": row.get("stroke_confidence"),
            "Reason": contract.get("reason_short") or "—",
            # Shown only when a label was WITHHELD, and never in the Stroke column: it is
            # what the model ranked first, not what it said.
            "Ranked first (not a label)": (
                "—" if contract.get("accepted") or not ranked else ranked),
            "Rally": row.get("rally_id") or "—",
        })
    st.dataframe(display, width="stretch", hide_index=True)
    _reason_key(events)
    st.caption("%s named, %s Unknown at the classifier's own threshold of %s. %s"
               % (stroke.get("named"), stroke.get("unknown"), stroke.get("threshold"),
                  stroke.get("threshold_note") or ""))
    st.caption("Status breakdown: %s" % stroke.get("by_status"))
    st.caption(stroke.get("confidence_note") or "")


def _reason_key(events) -> None:
    """
    One line per reason actually present, with the sentence that explains it.

    Only the reasons this analysis produced are listed. A fixed legend naming all four
    would tell a reader that a failure mode occurred here when it did not.
    """
    seen = {}
    for row in events:
        contract = row.get("classification") or {}
        reason = contract.get("reason")
        if reason and reason != TAX.R_ACCEPTED and reason not in seen:
            seen[reason] = contract.get("reason_detail") or ""
    if not seen:
        return
    with st.expander("Why some contacts carry no stroke label", expanded=False):
        for reason, detail in seen.items():
            st.markdown("**%s** — %s" % (TAX.REASON_SHORT.get(reason, reason), detail))
        st.caption(
            "The ranked class is shown for a withheld label so the decision is auditable. "
            "It is not a prediction the system is making and is not counted anywhere.")


def _distribution(result, events) -> None:
    st.markdown("<div class='bd-sub-head'>Stroke distribution</div>",
                unsafe_allow_html=True)
    dist = CSS.distribution(result, events)
    if not dist["available"]:
        st.info(dist.get("message") or "No stroke distribution is available.")
        return
    emittable = [i for i in dist["items"] if i["count"] is not None]
    go = CH.plotly()
    if go is not None and any(i["count"] for i in emittable):
        figure = go.Figure()
        names = [i["display"] for i in emittable]
        figure.add_trace(go.Bar(
            x=names, y=[i["count"] for i in emittable],
            marker=dict(color=[CH.colour_for(n, names) for n in names]),
            customdata=[[i["percent"]] for i in emittable],
            hovertemplate="<b>%{x}</b><br>%{y} event(s)<br>%{customdata[0]}%"
                          "<extra></extra>"))
        CH.layout(figure, "", "", "events", 300)
        st.plotly_chart(figure, width="stretch", key="cs_dist_chart")
    table = [{
        "Stroke": item["display"],
        # A STRING on every row. Mixing int with the em dash gave the column a mixed
        # dtype, and Arrow refuses to serialise that - the whole distribution table
        # silently failed to render as soon as one class had no count. The dash still
        # means "no count exists", which is not the same as zero.
        "Count": (str(item["count"]) if item["count"] is not None else "—"),
        "Percent": (f"{item['percent']}%" if item["percent"] is not None else "—"),
        "In the 9": "yes" if item["in_requested_nine"] else "no",
        "State": item["state"].replace("_", " ").lower(),
    } for item in dist["items"]]
    st.dataframe(table, width="stretch", hide_index=True)
    st.caption(dist["zero_note"])
    missing = [i for i in dist["items"] if i["count"] is None]
    if missing:
        st.caption("Why %s show a dash: %s"
                   % (" and ".join(i["display"] for i in missing), missing[0]["why"]))


def _rallies(result) -> None:
    fmt = MF.format_of(result)
    st.markdown("<div class='bd-section'>Rally analysis</div>", unsafe_allow_html=True)
    rally = result.get("rally") or {}
    if not rally.get("available"):
        st.info("**Rally analysis unavailable.** %s" % (rally.get("message") or ""))
        return
    st.caption("%d rally/rallies, from %s. %s"
               % (rally.get("total"), rally.get("source"),
                  rally.get("source_note") or ""))
    refs = [r["rally_ref"] for r in rally["rallies"]]
    chosen = st.selectbox("Rally", refs, key=K_RALLY_PICK)
    row = next((r for r in rally["rallies"] if r["rally_ref"] == chosen), None)
    if row is None:
        return
    cards = st.columns(4)
    for column, (title, value) in zip(cards, (
            ("Start", row.get("start_clock")), ("End", row.get("end_clock")),
            ("Duration (s)", row.get("duration_seconds")),
            ("Strokes", row.get("stroke_count")))):
        column.markdown(
            MC.html(title, str(value) if value is not None else "Not available", "",
                    available=value is not None), unsafe_allow_html=True)
    sequence = row.get("sequence") or []
    if not sequence:
        st.caption("No contact fell inside this rally's window, so it has no stroke "
                   "sequence. That is a segmentation outcome, not a withheld result.")
    else:
        st.dataframe([{
            "#": item["order"], "Time": item["clock"],
            fmt["column_header"]: MF.label_for(item["player_id"], fmt),
            "Stroke": item["stroke_display"],
            "Confidence": item["confidence"],
            "Reason": (item.get("classification") or {}).get("reason_short") or "—",
        } for item in sequence], width="stretch", hide_index=True)
        _reason_key(sequence)
    st.caption("Winner: %s — %s." % (row.get("winner_predicted") or "not predicted",
                                     row.get("winner_note")))


def _players(result, events) -> None:
    st.markdown("<div class='bd-section'>Player performance</div>",
                unsafe_allow_html=True)
    report = CSS.player_performance(result, events)
    if not report["available"]:
        st.info(report.get("message"))
        return
    columns = st.columns(max(1, len(report["players"])))
    for column, player in zip(columns, report["players"]):
        column.markdown(f"#### {player['player_id']}")
        column.markdown(MC.html("Total strokes", str(player["total_strokes"]), "🏸"),
                        unsafe_allow_html=True)
        column.markdown(MC.html("Contacts", str(player["contacts"]), "🎯"),
                        unsafe_allow_html=True)
        rallies = player.get("rallies")
        column.markdown(
            MC.html("Rallies", str(rallies) if rallies is not None else "Not available",
                    "🔄", available=rallies is not None), unsafe_allow_html=True)
        if player.get("by_stroke"):
            column.dataframe([{"Stroke": k, "Count": v}
                              for k, v in player["by_stroke"].items()],
                             width="stretch", hide_index=True)
        else:
            column.caption("No stroke was named for this player. %d contact(s) came back "
                           "Unknown." % player["unknown_strokes"])
        column.caption("Serves: %s · unknown: %s · mean contact confidence: %s"
                       % (player["serves"], player["unknown_strokes"],
                          player["mean_contact_confidence"]))
    st.caption(report["identity_note"])
    _attributed_players(result)
    found = result.get("discipline") or {}
    if found.get("state") == CSS.DOUBLES:
        st.error("⚠️ On doubles footage these are per-HALF totals, not per-person. Two "
                 "people share each half and the models were validated on singles.")


def _hitter_evidence(result) -> None:
    """Which contacts have a hitter the evidence supports, and which do not."""
    st.markdown("<div class='bd-section'>Hitter evidence</div>", unsafe_allow_html=True)
    block = result.get("hitter_attribution") or {}
    if not block.get("available"):
        st.info(block.get("message") or "Hitter evidence was not evaluated for this analysis.")
        return
    counts = block["counts"]
    columns = st.columns(4)
    for column, state in zip(columns, HES.STATES):
        column.metric(HES.STATE_TEXT[state].split(":")[0], counts[state])
    st.caption(HES.summary_sentence(result))
    st.caption("Experimental. A hitter is shown only where the evidence supports one; an "
               "uncertain or unknown contact is never given the previous hitter. Checked on "
               "generated rallies only: accuracy on real play has not been measured. Other "
               "tables on this page still show the decoder's own answer for every contact.")
    rows = HES.rows_for_table(result)
    if rows:
        st.dataframe(rows, width="stretch", hide_index=True)
    for gap in block.get("inferred_gaps") or []:
        st.caption("A contact was probably missed between frames %s and %s (%.1f s apart). "
                   "Nothing observed it, so it has no hitter."
                   % (gap["between_frames"][0], gap["between_frames"][1], gap["gap_seconds"]))


def _event_table(result, events, filtered) -> None:
    fmt = MF.format_of(result)
    st.markdown("<div class='bd-section'>Contact + stroke event table</div>",
                unsafe_allow_html=True)
    if not events:
        st.info("No event matches the current filters. %d event(s) exist in this "
                "analysis." % filtered["total"])
        return
    st.dataframe([{
        "Time": row["clock"],
        "Frame": row["frame_id"],
        fmt["column_header"]: MF.label_for(row["player_id"], fmt),
        "Contact": "Yes" if row["contact"] else "No",
        "Stroke": row.get("stroke") or TAX.UNKNOWN_DISPLAY,
        "Contact conf.": row.get("contact_confidence"),
        "Stroke conf.": row.get("stroke_confidence"),
        "Reason": (row.get("classification") or {}).get("reason_short") or "—",
        "Hitter evidence": HES.STATE_TEXT.get(row.get("hitter_state"), "Not evaluated"),
        "Rally": row.get("rally_id") or "—",
    } for row in events], width="stretch", hide_index=True)
    _reason_key(events)
    st.caption("Sort by clicking a column header. %d of %d event(s) shown; %d hidden by "
               "the display filter." % (filtered["shown"], filtered["total"],
                                        filtered["hidden"]))


def _attributed_players(result) -> None:
    """The same contacts, counted by hitter evidence: confirmed and inferred apart."""
    split = CAS.player_split(result)
    st.markdown("**By hitter evidence**")
    if not split["available"]:
        st.caption(split["message"])
        return
    st.dataframe(CAS.rows_for_table(split), width="stretch", hide_index=True)
    st.caption("The cards above count every contact on a side, as the side decoder assigned "
               "it. This table counts a contact for a player only when its hitter is "
               "confirmed or inferred, in separate columns. " + CAS.NOT_ATTRIBUTED_TEXT
               + " Validated on synthetic rallies only.")


def _exports(ctx, result, events) -> None:
    st.markdown("<div class='bd-section'>Export</div>", unsafe_allow_html=True)
    analysis = ctx.get("analysis") or {}
    stem = str(analysis.get("session_id") or result.get("video_id") or "analysis")

    columns = st.columns(3)
    rows = CSS.csv_rows(result, events)
    if rows:
        buffer = io.StringIO()
        writer = csv.DictWriter(buffer, fieldnames=list(CSS.CSV_COLUMNS))
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
        columns[0].download_button("Download Event CSV", buffer.getvalue(),
                                   file_name=f"{stem}_events.csv", mime="text/csv",
                                   key="cs_dl_csv", width="stretch")
    else:
        columns[0].caption("No event to export.")

    payload = CSS.json_payload(result, analysis, events)
    # The pinned payload builder does not know the hitter evidence layer; the export carries
    # it beside the events, keyed by frame, so a downloaded file states the same as the page.
    payload["hitter_evidence"] = {
        "summary": result.get("hitter_attribution"),
        "contacts": [{"frame": c.get("frame"), "hitter_state": c.get("hitter_state"),
                      "hitter_player_id": c.get("hitter_player_id"),
                      "hitter_reason": c.get("hitter_reason"),
                      "hitter_candidates": c.get("hitter_candidates"),
                      "decoder_player_id": c.get("decoder_player_id")}
                     for c in (result.get("contact") or {}).get("events") or []],
        "canonical_contacts": CAS.canonical_contacts(result, analysis.get("session_id")),
        "per_player_by_hitter_state": CAS.player_split(result)}
    columns[1].download_button(
        "Download JSON", json.dumps(payload, indent=1, ensure_ascii=False, default=str),
        file_name=f"{stem}_events.json", mime="application/json", key="cs_dl_json",
        width="stretch")

    report = ERS.build(result, analysis, events)
    rendered = ERS.render(report)
    columns[2].download_button(
        rendered["label"], rendered["data"], file_name=f"{stem}_report{rendered['ext']}",
        mime=rendered["mime"], key="cs_dl_report", width="stretch")
    st.caption(rendered["note"])
    st.caption("The CSV carries exactly the nine contracted columns. The JSON carries the "
               "same events plus the layer states and model provenance; the raw source "
               "labels travel under `raw_source_labels`.")
    with st.expander("Preview the report"):
        st.markdown(ERS.markdown(report))


def _model_panel(result) -> None:
    """The validated metrics, once, labelled as being about the model."""
    with st.expander("Models, and what their validation figures do and do not mean"):
        models = result.get("models") or {}
        metrics = (models.get("validation_metrics") or {})
        st.warning("**These figures describe the MODELS, measured on held-out BFMD "
                   "footage. They are not the accuracy of the events on this screen.** "
                   + str(metrics.get("caveat") or ""))
        st.write({"contact": metrics.get("contact"), "stroke": metrics.get("stroke"),
                  "rally": metrics.get("rally")})
        left, right = st.columns(2)
        left.markdown("**Contact model**")
        left.write(models.get("contact_model"))
        right.markdown("**Stroke model**")
        right.write(models.get("stroke_model"))
        st.markdown("**Stroke taxonomy**")
        st.dataframe([{
            "Display name": r["display"],
            "Source label": r["source_label"] or "—",
            "In the requested 9": "yes" if r["in_requested_nine"] else "no",
            "State": r["state"].replace("_", " ").lower(),
        } for r in TAX.rows(models.get("stroke_labels") or None)],
            width="stretch", hide_index=True)
        st.caption("Every event on this page is a PREDICTION. This video carries no human "
                   "annotation, so its own accuracy is not measurable and is not shown.")


def _sidebar(result):
    """Display filters. None of them re-runs inference, and the labels say so."""
    with st.sidebar:
        st.divider()
        st.markdown("**Contact & stroke filters**")
        default = (result.get("contact") or {}).get("threshold")
        minimum = st.slider(
            "Display confidence filter", 0.0, 1.0,
            float(default) if isinstance(default, (int, float)) else 0.0, 0.01,
            key=K_MINCONF)
        st.caption("Hides events already detected below this contact confidence. It does "
                   "NOT change either model's threshold and re-runs nothing. The default "
                   "is the detector's own validated operating point.")
        people = ["All players"] + CSS.players(result)
        player = st.selectbox("Player filter", people, key=K_PLAYER)
        refs = ["All rallies"] + CSS.rally_refs(result)
        rally = st.selectbox("Rally filter", refs, key=K_RALLY)
        names = ["All strokes"] + TAX.emittable_display_names(
            ((result.get("stroke") or {}).get("model_labels")) or None) \
            + [TAX.UNKNOWN_DISPLAY]
        stroke = st.selectbox("Stroke filter", names, key=K_STROKE)
    return CSS.filtered(
        result, minimum,
        None if player == "All players" else player,
        None if rally == "All rallies" else rally,
        None if stroke == "All strokes" else stroke)


# ==================================================================== entry point
def render(ctx) -> None:
    """
    The page. Sections in the order the brief asks for, each failing on its own.

    A layer that could not run prints its reason and the rest of the page continues: the
    contact table survives a missing stroke model, and the perception summaries survive
    both. Nothing here raises on absent evidence.
    """
    if ctx.get("analysis") is None:
        ES.no_analysis()
        st.caption("This screen reads the analysis loaded in the sidebar. Upload and run "
                   "a video on the Shots screen, or load a previous run.")
        return

    result = result_for(ctx)
    filtered = _sidebar(result)
    events = filtered["events"]

    _discipline_banner(result)
    _stage_board(ctx, result)
    st.divider()
    _overview(result, events)
    if filtered["hidden"]:
        st.caption("⚠️ %s %d of %d event(s) are hidden."
                   % (filtered["filter_note"], filtered["hidden"], filtered["total"]))
    st.divider()
    _video(ctx, result, events)
    st.divider()
    _contacts(result, events)
    st.divider()
    _hitter_evidence(result)
    st.divider()
    _timeline(result, events)
    st.divider()
    _strokes(result, events)
    _distribution(result, events)
    st.divider()
    _rallies(result)
    st.divider()
    _players(result, events)
    st.divider()
    _event_table(result, events, filtered)
    st.divider()
    _exports(ctx, result, events)
    st.divider()
    _model_panel(result)
