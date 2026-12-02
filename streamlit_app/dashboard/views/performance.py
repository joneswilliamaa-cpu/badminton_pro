"""
📊 Performance — the cross-component workspace.

WHAT THIS PAGE IS FOR
    Summary and comparison ACROSS the analysis. The detail lives elsewhere and is not
    repeated here:

        Contact & Stroke  every event, inspectable
        Rallies           every rally, with its jump-to-video
        Players           one player in depth
        Performance       the totals, the comparison, the shape of the match

    So this page shows counts and distributions, not the event table; rally durations and
    compact sequences, not the rally inspector.

WHAT IT CONSOLIDATES
    The useful content of four retired screens. Analytics and the old Performance both
    drew movement, so they collapse into one Player Journey section over the existing
    `movement_analysis` pillar. Journey's court positions join it. Match Story's
    chronology becomes Match Timeline.

    Analyst contributes NOTHING of its own. It reads the held-out ShuttleSet22 corpus,
    not the uploaded video - its own loader says "Not live video" - so transplanting its
    numbers would put a research dataset under a heading about this match. The Insights
    section offers the same KIND of observation, computed from this analysis.

IDENTITY
    Players appear under whatever label the pipeline resolved: a court side or a local
    track id. Neither is a person, and this page never upgrades one into a name.
"""
from __future__ import annotations

import os
import sys

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import performance_summary_service as PF      # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.services import match_format_service as MF          # noqa: E402
from streamlit_app.dashboard.components import format_notice as FN     # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC          # noqa: E402
from streamlit_app.dashboard.pillars import movement_analysis as MO       # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

K_PLAYERS = "perf_players"
K_STROKE_PLAYER = "perf_f_player"
K_STROKE_RALLY = "perf_f_rally"
K_STROKE_NAME = "perf_f_stroke"
K_JOURNEY = "perf_journey_player"


def _card(column, title, value, icon, caption=None) -> None:
    """One metric. An absent value says so; it is never rendered as 0."""
    column.markdown(
        MC.html(title, str(value) if value is not None else "Not available", icon,
                available=value is not None, caption=caption),
        unsafe_allow_html=True)


def _unavailable(block, fallback: str) -> bool:
    """Render a section's absence and report whether the caller should stop."""
    if block.get("available"):
        return False
    st.info(block.get("reason") or fallback)
    return True


# ==================================================================== 1. summary
def _match_summary(result, analysis) -> None:
    st.markdown("<div class='bd-section'>Match summary</div>", unsafe_allow_html=True)
    summary = PF.match_summary(result, analysis)
    if _unavailable(summary, "No analysis data is available."):
        return
    row = st.columns(4)
    _card(row[0], "Contacts", summary["contacts"], "◉")
    _card(row[1], "Strokes", summary["strokes_named"], "🏸",
          caption="classified; %s unknown" % summary["strokes_unknown"])
    _card(row[2], "Rallies", summary["rallies"], "🔄")
    _card(row[3], "Video duration (s)", summary["video_duration_seconds"], "⏱")

    row = st.columns(4)
    _card(row[0], "Players detected", summary["players_detected"], "👤")
    _card(row[1], "Frames analysed", summary["frames_analysed"], "🔢")
    _card(row[2], "Event span (s)", summary["event_span_seconds"], "↔")
    _card(row[3], "First event (s)", summary["first_event_seconds"], "▶")
    st.caption("These are this video's own counts. They are not the model's published "
               "validation figures, which describe held-out footage and are reported "
               "with the model, not here.")


# ==================================================================== 2. players
def _player_performance(result) -> None:
    """
    Per-PERSON on singles, per-COURT HALF on doubles and on an undetermined format.

    The numbers are the same numbers in both cases - what changes is what they are
    called and what they claim to be a total over. Two people share a half on doubles,
    so "PLAYER_01: 6 contacts" there is two people's work under one person's name. The
    counts are NOT split or merged here: inventing a per-person split is exactly the
    attribution the models do not support.
    """
    fmt = MF.format_of(result)
    st.markdown("<div class='bd-section'>%s</div>" % SAFE.text(fmt["section_title"]),
                unsafe_allow_html=True)
    FN.banner(fmt)
    block = PF.player_performance(result)
    if _unavailable(block, "Player data unavailable."):
        return
    players = block["players"]
    columns = st.columns(len(players)) if players else []
    for column, player in zip(columns, players):
        column.markdown("**%s**" % MF.label_for(player["player"], fmt))
        column.markdown(
            MC.html("Contacts", str(player["contacts"]), "◉", available=True),
            unsafe_allow_html=True)
        column.markdown(
            MC.html("Strokes", str(player["strokes_named"]), "🏸", available=True,
                    caption="%s unknown" % player["strokes_unknown"]),
            unsafe_allow_html=True)
        column.markdown(
            MC.html("Rallies", str(player["rallies"]), "🔄", available=True),
            unsafe_allow_html=True)
        if player["stroke_distribution"]:
            column.markdown("*Stroke distribution*")
            column.dataframe(
                [{"Stroke": name, "Count": count}
                 for name, count in player["stroke_distribution"].items()],
                width="stretch", hide_index=True)
        else:
            column.caption("Stroke data unavailable for this player: no contact of "
                           "theirs was classified.")
    if fmt["person_level_valid"]:
        st.caption("Players are identified by %s."
                   % (players[0]["identity_basis"] if players else "the pipeline"))
    else:
        st.caption("Per-half totals. Each column is one half of the court, identified by "
                   "%s, and covers everyone who played on that half."
                   % (players[0]["identity_basis"] if players else "the pipeline"))
    from streamlit_app.services import contact_attribution_service as CAS
    split = CAS.player_split(result)
    if split["available"]:
        st.markdown("*By hitter evidence*")
        st.dataframe(CAS.rows_for_table(split, lambda pid: MF.label_for(pid, fmt)),
                     width="stretch", hide_index=True)
        st.caption("Counted for a player only where the hitter is confirmed or inferred, "
                   "in separate columns. " + CAS.NOT_ATTRIBUTED_TEXT)


# ==================================================================== 3. strokes
def _stroke_analysis(result) -> None:
    st.markdown("<div class='bd-section'>Stroke analysis</div>",
                unsafe_allow_html=True)
    options = PF.filter_options(result)
    columns = st.columns(3)
    players = columns[0].multiselect("Player", options["players"],
                                     default=options["players"], key=K_STROKE_PLAYER)
    rallies = columns[1].multiselect("Rally", options["rallies"],
                                     default=options["rallies"], key=K_STROKE_RALLY)
    strokes = columns[2].multiselect("Stroke", options["strokes"],
                                     default=options["strokes"], key=K_STROKE_NAME)

    block = PF.stroke_summary(result, players, rallies, strokes)
    if _unavailable(block, "Stroke data unavailable."):
        return
    rows = []
    for row in block["rows"]:
        entry = {"Stroke": row["stroke"], "Count": row["count"],
                 "Share %": row["percentage"], "Mean conf.": row["mean_confidence"]}
        entry.update({name: count for name, count in row["by_player"].items()})
        rows.append(entry)
    st.dataframe(rows, width="stretch", hide_index=True)
    st.bar_chart({row["stroke"]: row["count"] for row in block["rows"]})
    st.caption("%s classified, %s Unknown in the current selection. The filters above "
               "are a display control: they hide rows and change no model threshold and "
               "no stored result. Every event is on the Contact & Stroke page."
               % (block["named"], block["unknown"]))


# ==================================================================== 4. rallies
def _rally_performance(result) -> None:
    st.markdown("<div class='bd-section'>Rally performance</div>",
                unsafe_allow_html=True)
    block = PF.rally_performance(result)
    if _unavailable(block, "Rally data unavailable."):
        return
    row = st.columns(4)
    _card(row[0], "Rallies", block["total"], "🔄")
    _card(row[1], "With a measured duration", block["measured_durations"], "⏱")
    _card(row[2], "Mean duration (s)", block["mean_duration_seconds"], "📐")
    _card(row[3], "Mean strokes / rally", block["mean_strokes_per_rally"], "🏸")

    durations = {r["rally"]: r["duration_seconds"] for r in block["rallies"]
                 if r["duration_seconds"] is not None}
    if durations:
        st.bar_chart(durations)
    st.dataframe([{k: v for k, v in r.items() if k != "sequence"}
                  for r in block["rallies"]], width="stretch", hide_index=True)

    names = [r["rally"] for r in block["rallies"]]
    if names:
        chosen = st.selectbox("Stroke sequence", names, key="perf_rally_seq")
        for rally in block["rallies"]:
            if rally["rally"] == chosen:
                if rally["sequence"]:
                    for order, line in enumerate(rally["sequence"], start=1):
                        st.markdown("%d. %s" % (order, line))
                else:
                    st.caption("No stroke was attributed inside this rally.")
    st.caption("Rally detail and the jump-to-video control are on the Rallies page. "
               "Nothing here re-segments a rally.")


# ==================================================================== 5. journey
def _player_journey(ctx) -> None:
    st.markdown("<div class='bd-section'>Player journey</div>", unsafe_allow_html=True)
    if not ctx.get("bundles"):
        st.info("Movement data unavailable: this analysis carries no tracked player.")
        return
    labels = list(ctx["tracks"])
    chosen = st.multiselect("Players", labels, default=labels, key=K_PLAYERS)
    tracks = [ctx["tracks"][name] for name in chosen] or list(ctx["labels"])
    # The existing movement pillar, not a second one. Court activity, the movement path
    # and speed over time all come from it, which is why the old Analytics and old
    # Performance screens collapse into this single section rather than two.
    MO.render(ctx, tracks)


# ==================================================================== 6. timeline
def _match_timeline(result) -> None:
    st.markdown("<div class='bd-section'>Match timeline</div>", unsafe_allow_html=True)
    block = PF.match_timeline(result)
    if _unavailable(block, "No measured event available."):
        return
    for entry in block["entries"]:
        line = st.columns([1, 5, 2])
        line[0].caption(entry["clock"] or "—")
        line[1].markdown(entry["text"])
        line[2].caption(entry["provenance"])
    if block["hidden"]:
        st.caption("%d further events are not listed here." % block["hidden"])
    st.caption(block["every_line_has_a_source"])


# ==================================================================== 7. insights
def _insights(result) -> None:
    st.markdown("<div class='bd-section'>Insights</div>", unsafe_allow_html=True)
    block = PF.insights(result)
    if _unavailable(block, "No measured event available, so nothing can be observed."):
        return
    for row in block["rows"]:
        if row["kind"] == "MEASUREMENT":
            st.markdown("- %s" % row["text"])
    derived = [row for row in block["rows"] if row["kind"] == "DERIVED_OBSERVATION"]
    if derived:
        st.markdown("**Derived observations**")
        for row in derived:
            st.markdown("- %s" % row["text"])
            st.caption("Derived observation — %s" % row["derivation"])
    st.caption(block["describes_not_judges"])


# ==================================================================== entry point
def render(ctx) -> None:
    if ctx.get("analysis") is None:
        ES.no_analysis()
        st.info("No analysis loaded.\n\n"
                "Upload and analyse a badminton video on the **Video Analysis** page to "
                "view performance.")
        return

    # The contact/stroke analysis, through the shared cached accessor. Calling the
    # analyser directly would load the checkpoints a second time and could disagree with
    # the Contact & Stroke page about the same video.
    result = None
    try:
        from streamlit_app.dashboard.views import contact_stroke as CS
        result = CS.result_for(ctx)
    except Exception:                                                # noqa: BLE001
        import logging
        logging.getLogger("dashboard").exception("performance event source failed")
        st.warning("Event data could not be read for this analysis. Movement below is "
                   "unaffected.")

    _match_summary(result, ctx.get("analysis"))
    st.divider()
    _player_performance(result)
    st.divider()
    _stroke_analysis(result)
    st.divider()
    _rally_performance(result)
    st.divider()
    _player_journey(ctx)
    st.divider()
    _match_timeline(result)
    st.divider()
    _insights(result)
