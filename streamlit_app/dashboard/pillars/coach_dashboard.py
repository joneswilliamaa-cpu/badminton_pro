"""
The unified AI Coach dashboard: everything that already exists, in one reading order.

WHAT THIS MODULE IS
    An arrangement, not a new dashboard. Every number, sentence, chart and label on it is
    produced by a component that already existed and is already tested. This file decides
    what appears, in what order, and nothing else — it computes no analytic, resolves no
    name and phrases no comparison.

    That is the whole design constraint: a section here can only ever show LESS than the
    dedicated screen it summarises, never something different. If this page and the
    Players page ever disagreed about a number, the fault would be a second calculation
    living here, so there is none.

THE ORDER, AND WHY IT IS THIS ORDER
    Match overview → players → what the coach observed → where they moved → how two
    compare → ask a question → what these numbers do not mean → the audit trail.

    It goes from the least committal to the most: counts first, then measurements, then
    readings of them, then a conversation. The two things a reader is most likely to
    over-read — a comparison and a model answer — come after the measurements that
    qualify them, not before.
"""
from __future__ import annotations

import html
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                         # noqa: E402
from streamlit_app.services import coach_intelligence as CINT             # noqa: E402
from streamlit_app.services import coach_conversation_service as CC      # noqa: E402
from streamlit_app.services import coach_question_router as ROUTE        # noqa: E402
from streamlit_app.services import coach_suggestions as SUG              # noqa: E402
from streamlit_app.services import coach_recommendations as REC          # noqa: E402
from streamlit_app.services import match_story as MS                     # noqa: E402
from streamlit_app.services import rally_service as RLY                  # noqa: E402
from streamlit_app.services import canonical_rally_service as CRS  # noqa: E402
from streamlit_app.services import stroke_service as STK                 # noqa: E402
from streamlit_app.services import comparability as CP                    # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ              # noqa: E402
from streamlit_app.services import player_display_service as PDS          # noqa: E402
from streamlit_app.services import player_reference_resolver as PRR       # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard.charts import court_heatmap as CT            # noqa: E402
from streamlit_app.dashboard.components import comparison_card as CMP     # noqa: E402
from streamlit_app.dashboard.components import empty_state as ES          # noqa: E402
from streamlit_app.dashboard.components import metric_card as MC          # noqa: E402
from streamlit_app.dashboard.components import navigation as NAV         # noqa: E402
from streamlit_app.dashboard.components import player_card as PC          # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI          # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR          # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402
from streamlit_app.dashboard.pillars import player_analytics as PA        # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

# The four the brief names, in its order.
HEADLINE_METRICS = ("movement_distance", "average_speed", "court_coverage",
                    "tracking_duration")
COMPARE_METRICS = ("movement_distance", "average_speed", "court_coverage",
                   "tracking_duration")

CHOOSE = "Choose a player…"

ABOUT = [
    "These metrics are computed from video tracking.",
    "Available measurements may include movement distance, court speed, court coverage "
    "and tracking duration.",
    "Some metrics may be unavailable because the current pipeline does not measure "
    "them. An unavailable measurement is not a zero.",
    "These measurements describe observed movement. They do not independently establish "
    "player skill, fitness, tactics or overall playing ability.",
]


# ==================================================== 1. the coach header
def _available_metrics(bundles: Sequence[Dict[str, Any]]) -> List[str]:
    """Which headline metrics any track actually has. A presence check, not a score."""
    present = []
    for card_key in HEADLINE_METRICS:
        if any(DS.is_showable((b.get("cells") or {}).get(card_key)) for b in bundles):
            present.append(PL.name(card_key))
    return present


def header(ctx) -> None:
    """
    Who is in the video, what can be measured, and which model may write here.

    Deliberately free of the model's digest, path and quantization: those identify a
    build, and a reader deciding whether to trust a sentence is not helped by a hash.
    They remain in Advanced Details.
    """
    bundles = ctx["bundles"]
    model = AC.model_state()
    ready = bool(model.get("ready"))
    metrics = _available_metrics(bundles)

    st.markdown(
        "<div class='bd-insight' style='margin-bottom:14px'>"
        "<div class='hdr'>🧠 AI Badminton Coach</div>"
        "<div class='bd-dim' style='margin:2px 0 12px'>Video analysis</div>"
        "<div class='bd-coachbar'>"
        f"<div><span class='k'>👥 Players</span>"
        f"<span class='v'>{len(bundles)}</span></div>"
        f"<div><span class='k'>📊 Measurable metrics</span>"
        f"<span class='v'>{SAFE.text(' · '.join(metrics)) if metrics else 'None available'}</span>"
        f"</div>"
        f"<div><span class='k'>🤖 Model</span>"
        f"<span class='v'>{SAFE.text(AC.DECLARED_MODEL)}</span></div>"
        f"<div><span class='k'>Status</span>"
        f"<span class='v'>{'READY' if ready else 'MODEL NOT INSTALLED'}</span></div>"
        "</div></div>", unsafe_allow_html=True)

    if not ready:
        st.caption("The language model is not installed. Every measurement and every "
                   "report below still works: they are computed, not generated.")


# ==================================================== 2. match overview
def match_overview(ctx) -> None:
    from streamlit_app.dashboard import state as ST

    analysis, bundles = ctx["analysis"], ctx["bundles"]
    st.markdown("<div class='bd-section'>🧠 Match summary</div>",
                unsafe_allow_html=True)
    court = RS.court_points(ctx["frames"], bundles)
    # Counted with len([...]). The pillar layer bans addition outright so that no reader
    # of this file has to work out whether a total is a count of cells or an addition of
    # measurements. It is always the former.
    cells = [c for b in bundles for c in (b.get("cells") or {}).values()]
    have = len([c for c in cells if DS.is_showable(c)])
    total = len(cells)

    cards = st.columns(4)
    MC.fact("Video", ST.short_name(analysis.get("video")) or None, "🎥", cards[0])
    MC.fact("Players Tracked", len(bundles) or None, "👥", cards[1],
            caption="Tracks, not people")
    MC.fact("Measurements Available", f"{have} / {total}" if total else None,
            "🎯", cards[2], caption="Evidence cells carrying a value")
    MC.fact("Court Positions", court.get("count") or None, "📍", cards[3],
            caption="Observed positions on the mapped court")

    # The availability half of the summary. Stated as AVAILABLE / NOT AVAILABLE rather
    # than as a count, because a count invites comparison with something and these are
    # presence answers.
    summary = CINT.match_summary(analysis, bundles, ctx["frames"], ctx["positions"])
    more = st.columns(3)
    MC.fact("Timeline Events", summary["timeline_events"], "🕒", more[0],
            caption="Timestamped events across every layer")
    MC.fact("Movement Observations", summary["movement_observations"], "🏃", more[1])
    MC.fact("Court Observations", summary["court_observations"], "📍", more[2])
    st.caption(summary["no_derived_score"])


# ==================================================== 3. player overview cards
def player_overview(ctx, on_open=None) -> None:
    """
    One card per track, from the same component the Players screen uses.

    Reused rather than reimplemented: a second card would eventually round a number
    differently, and nobody would know which screen to believe.
    """
    st.markdown("<div class='bd-section'>👥 Player overview</div>",
                unsafe_allow_html=True)
    bundles = ctx["bundles"]
    grid = st.columns(min(4, max(1, len(bundles))))
    for position, bundle in enumerate(bundles):
        with grid[position % len(grid)]:
            PA.player_block(ctx, bundle, on_open)


# ==================================================== 4. coach insight cards
def insight_cards(ctx) -> None:
    """
    What the deterministic engine observed, as cards rather than a paragraph.

    Every sentence is `report_service`'s or `ai_coach`'s own — including the ranking
    wording, which is the only phrasing sanctioned to say who recorded the most of
    something without saying who is better. Player names are relabelled; nothing else is.
    """
    bundles, labels = ctx["bundles"], ctx["labels"]
    st.markdown("<div class='bd-section'>🧠 AI Coach insights</div>",
                unsafe_allow_html=True)

    for card_key, icon, title in (("movement_distance", "📏", "Movement"),
                                  ("average_speed", "⚡", "Speed"),
                                  ("court_coverage", "🗺", "Court coverage")):
        ranking = RS.quality_ranking(bundles, card_key, among_available_only=True)
        lines = [PDS.relabel_text(line, labels, bundles)
                 for line in (ranking.get("lines") or [])]
        if not lines:
            lines = [f"{PL.name(card_key)} is not available for any track in this "
                     f"video."]
        CI.card(icon, title, lines[:3],
                footnote="Based on measured data only.")

    CI.card("📋", "Data availability",
            CI.availability_lines(bundles, labels), footnote=PL.NOT_A_ZERO)


# ==================================================== 4b. movement insights
def movement_insights(ctx) -> None:
    """
    Every player's movement metrics as cards, measured or not.

    The cards are built by `coach_intelligence`, which composes them from the bundle and
    `plain_language`. This function places them; it computes nothing, which is why a
    figure here cannot differ from the same figure on the Players screen.

    A metric that was not measured still gets a card saying so. Dropping it would leave a
    row that looks complete while omitting exactly the thing a reader came to check.
    """
    st.markdown("<div class='bd-section'>🏃 Movement insights</div>",
                unsafe_allow_html=True)
    st.caption("Measured movement for each tracked player. A metric that was not "
               "measured is shown as not measured, never as zero.")

    for bundle in ctx["bundles"]:
        track = (bundle.get("name") or {}).get("track_id")
        label = ctx["labels"].get(track, "")
        insights = CINT.player_insights(bundle, label, ctx["positions"].get(track))

        st.markdown(f"<div class='bd-sub-head'>👤 {SAFE.text(label)}</div>",
                    unsafe_allow_html=True)
        row = st.columns(len(insights["movement"]))
        for column, card in zip(row, insights["movement"]):
            column.markdown(
                MC.html(card["title"], card["value"], available=card["value_bearing"],
                        status=card["status"]),
                unsafe_allow_html=True)
        st.caption(insights["court"]["explanation"])
        st.caption(insights["availability"]["explanation"])


# ==================================================== 4c. stroke, rally and story
def event_summaries(ctx) -> None:
    """
    What the event layers found, and where they could not run.

    Placed after movement because it is the least available part of this pipeline: a
    reader who meets "stroke classification unavailable" first would reasonably conclude
    the analysis produced nothing, having not yet seen the movement measurements that it
    did produce.

    Every count here is read from a service. This function arranges.
    """
    stroke = STK.summary(ctx["frames"])
    rally = CRS.summary(ctx["frames"])

    st.markdown("<div class='bd-section'>🏸 Stroke summary</div>",
                unsafe_allow_html=True)
    if not stroke["available"]:
        st.info(stroke["message"])
    else:
        row = st.columns(4)
        for column, (title, key) in zip(row, (("Stroke Events", "total"),
                                              ("Classified", "classified"),
                                              ("Inferred", "inferred"),
                                              ("Ambiguous", "ambiguous"))):
            value = stroke.get(key)
            column.markdown(
                MC.html(title, str(value) if value is not None else "Not available",
                        available=value is not None), unsafe_allow_html=True)
        st.caption(stroke["why_no_named_strokes"])

    st.markdown("<div class='bd-section'>🔄 Rally summary</div>",
                unsafe_allow_html=True)
    if not rally["available"]:
        st.info(rally["message"])
    else:
        row = st.columns(4)
        for column, (title, key) in zip(row, (("Rallies Detected", "total"),
                                              ("Measured Durations",
                                               "measured_durations"),
                                              ("Longest Measured", "longest_display"),
                                              ("Average Measured", "average_display"))):
            value = rally.get(key)
            column.markdown(
                MC.html(title, str(value) if value is not None else "Not available",
                        available=value is not None), unsafe_allow_html=True)
        if rally["exclusion_note"]:
            st.caption(rally["exclusion_note"])

    st.caption(MS.headline(ctx["frames"]))


# ==================================================== 4d. previews of the deep pages
#
# Each is a summary with a way through to the full page. A preview may only ever show
# LESS than the page it summarises, never something different: it calls the same service
# and renders a subset, so the two cannot disagree.
def story_preview(ctx) -> None:
    st.markdown("<div class='bd-section'>📖 Match story</div>", unsafe_allow_html=True)
    chrono = MS.chronology(ctx["frames"], ctx["labels"], ctx["bundles"])
    if not chrono["available"]:
        st.info(chrono["message"])
        return
    for entry in chrono["events"][:6]:
        line = st.columns([1, 6])
        line[0].caption(entry["clock"])
        line[1].markdown(entry["sentence"])
    if chrono["count"] > 6:
        st.caption(f"{chrono['count'] - 6} further events are on the Match Story page.")
    if st.button("Read the full match story", key="cd_go_story"):
        NAV.go("story")
        st.rerun()


def journey_preview(ctx) -> None:
    st.markdown("<div class='bd-section'>📈 Player journey</div>",
                unsafe_allow_html=True)
    st.caption("Movement, rally participation, stroke events and court position for one "
               "player, each reporting its own availability.")
    if st.button("Open Player Journey", key="cd_go_journey"):
        NAV.go("journey")
        st.rerun()


def recommendations_preview(ctx) -> None:
    """
    What the reader can review, with the measurement each suggestion rests on.

    The evidence is shown here rather than only on the Training page: a suggestion whose
    basis is not visible is indistinguishable from an opinion, and the preview is where
    most readers will meet it.
    """
    st.markdown("<div class='bd-section'>💡 Smart review suggestions</div>",
                unsafe_allow_html=True)
    result = REC.for_analysis(ctx["bundles"], ctx["labels"], ctx["positions"],
                              ctx["frames"])

    # Grouped by suggestion, listing who it applies to.
    #
    # Taking the first review per player printed the same movement suggestion once per
    # player, with no name attached — three identical bullets that read as a bug rather
    # than as three players sharing a suggestion. The suggestion is the thing; the
    # players are who it covers.
    grouped: Dict[str, Dict[str, Any]] = {}
    for row in result["reviews"]:
        for review in row["reviews"]:
            entry = grouped.setdefault(review["title"], {"review": review,
                                                         "players": []})
            entry["players"].append(row["player"])

    if not grouped:
        st.info("No recommendation is supported by the current measurements.")
    for title, entry in list(grouped.items())[:3]:
        review = entry["review"]
        st.markdown(f"**{title}** — {review['recommendation']}")
        st.caption(f"For {', '.join(entry['players'])} · based on "
                   + ", ".join(name.replace("_", " ")
                               for name in review["supported_by"]))
    if st.button("Open Training Suggestions", key="cd_go_training"):
        NAV.go("training")
        st.rerun()


def available_measurements(ctx) -> None:
    """
    What this analysis has, per player, as availability rather than as values.

    A separate section from the movement cards on purpose: those show the numbers, this
    shows the coverage. A reader deciding whether to trust a comparison needs to know how
    much of the report each player actually has before they read either player's figures.
    """
    st.markdown("<div class='bd-section'>📊 Available measurements</div>",
                unsafe_allow_html=True)
    row = st.columns(min(4, max(1, len(ctx["bundles"]))))
    for position, bundle in enumerate(ctx["bundles"]):
        track = (bundle.get("name") or {}).get("track_id")
        label = ctx["labels"].get(track, "")
        card = CINT.availability_card(bundle, label)
        with row[position % len(row)]:
            st.markdown(
                MC.html(f"👤 {label}", card["value"], available=card["value_bearing"],
                        status=card["status"]),
                unsafe_allow_html=True)
    st.caption(PL.NOT_A_ZERO)


# ==================================================== 8. data limitations
def limitations() -> None:
    """
    What these numbers are not, stated on the page rather than in a tooltip.

    Every line withholds a claim. They are authored by `coach_intelligence` and rendered
    as written: they are not model output and never pass through the claim guard, which
    exists to police what a model asserts. A guard that rejected "this has not been
    validated" would be suppressing the one sentence that keeps the page honest.
    """
    st.markdown("<div class='bd-section'>⚠️ What this system does not measure</div>",
                unsafe_allow_html=True)
    from streamlit_app.services import movement_reliability as MR
    for line in (MR.LIMITATION,) + tuple(CINT.LIMITATIONS):
        st.markdown(f"- {line}")
    st.caption(CINT.quality_note()["message"])


# ==================================================== 5. court heatmap
def heatmap(ctx) -> None:
    st.markdown("<div class='bd-section'>🗺 Court movement heatmap</div>",
                unsafe_allow_html=True)
    bundles, labels = ctx["bundles"], ctx["labels"]

    controls = st.columns([2, 3])
    with controls[0]:
        who = CT.player_filter(list(ctx["tracks"]), key="cd_who")
    with controls[1]:
        view = CT.view_picker("cd_view")

    # The selector shows display labels; the filter uses the track id behind them. The
    # label is never the key.
    if who == CT.ALL_PLAYERS:
        scope, label = bundles, None
    else:
        track = ctx["tracks"].get(who)
        scope = [b for b in bundles
                 if (b.get("name") or {}).get("track_id") == track]
        label = who

    CT.render(ctx["frames"], scope, view, key="cd", player_label=label,
              names=PLR.court_names(ctx, scope))
    st.caption("Observed court positions only.")


# ==================================================== 6. comparison
def comparison(ctx) -> None:
    from streamlit_app.dashboard import state as ST

    st.markdown("<div class='bd-section'>⚖️ Player comparison</div>",
                unsafe_allow_html=True)
    if len(ctx["bundles"]) < 2:
        st.info("A comparison needs at least two tracked players.")
        return

    options = [CHOOSE] + list(ctx["tracks"])
    picker = st.columns([3, 3, 2])
    first = picker[0].selectbox("Player A", options, key="cd_cmp_a")
    second = picker[1].selectbox("Player B", options, key="cd_cmp_b")

    if first == CHOOSE or second == CHOOSE:
        st.caption("Choose two players to compare. The system does not pick for you.")
        return
    if first == second:
        st.info("Those are the same player. Choose two different players.")
        return

    track_a, track_b = ctx["tracks"][first], ctx["tracks"][second]
    bundle_a, bundle_b = ST.bundle_for(ctx, track_a), ST.bundle_for(ctx, track_b)
    report = RS.comparison(bundle_a, bundle_b)
    rows = {row["card_key"]: row for row in report.get("rows") or []}

    for card_key in COMPARE_METRICS:
        row = rows.get(card_key)
        if row is None:
            continue
        CMP.metric_block(row, first, second, CP.compare(bundle_a, bundle_b, card_key))

    CI.card("⚖️", "Coach observation",
            CI.comparison_lines(report, first, second),
            footnote="Describes measured values only. It does not rank the players.")


# ==================================================== 7. ask the coach
def selection_cards(ctx, resolution) -> Optional[str]:
    """
    One card per candidate, and no default.

    The reader chooses. Picking the first, the nearest or the lowest track number would
    attach a real player's measurements to a description that fits somebody else, and
    every number on screen would still be right.
    """
    st.warning(f"⚠️ {resolution['message']}")
    st.caption(PRR.NO_GUESSING)
    matches = resolution.get("matches") or []
    columns = st.columns(min(3, max(1, len(matches))))
    chosen = None
    for column, match in zip(columns * len(matches), matches):
        with column:
            track = match["track_id"]
            st.markdown(
                f"<div class='bd-card' style='padding:14px 15px'>"
                f"<div style='font-weight:700;color:var(--ink)'>👤 "
                f"{SAFE.text(match.get('label') or track)}</div>"
                f"<div class='bd-dim' style='margin:4px 0'>"
                f"{SAFE.text(PC.descriptor(track, ctx['index'], ST_position(ctx, track)))}</div>"
                f"</div>", unsafe_allow_html=True)
            if st.button("Select player", key=f"cd_pick_{track}", width="stretch"):
                chosen = track
    return chosen


def ST_position(ctx, track):
    return (ctx.get("positions") or {}).get(track)


def _chat_history(ctx):
    """
    Every exchange so far, with a source indicator on each answer.

    "Measurement-Based Answer" is on every answer, because every answer is one.
    "AI-Rephrased" appears only when a rewrite actually survived validation — the coach
    service is the only thing that knows, and this badge reports it rather than deciding
    it.
    """
    from streamlit_app.dashboard import state as ST

    history = ST.get(CC.HISTORY_KEY, ctx["analysis"]) or []
    if not history:
        return
    st.markdown("<div class='bd-sub-head'>💬 Coach conversation</div>",
                unsafe_allow_html=True)
    for entry in history:
        # escaped: typed by the user / written by the model, and unsafe_allow_html markdown is
        # not sanitised by Streamlit (tests/test_chat_html_escaping.py)
        st.markdown(
            f"<div class='bd-msg user'><div class='who'>👤</div>"
            f"<div class='body'>{html.escape(str(entry['question']))}</div></div>",
            unsafe_allow_html=True)
        body = "".join(f"<p style='margin:0 0 8px'>{html.escape(str(line))}</p>"
                       for line in entry.get("sentences") or [])
        st.markdown(
            f"<div class='bd-msg'><div class='who'>🤖</div>"
            f"<div class='body'>{body}</div></div>", unsafe_allow_html=True)
        badges = ["📊 Measurement-Based Answer"]
        if entry.get("model_used"):
            badges.append("🤖 AI-Rephrased")
        st.caption(" · ".join(badges))


def explore_further(ctx, tracks, kind) -> None:
    """
    Where to go next, using the sections that already exist.

    These buttons NAVIGATE. None of them computes anything: a "view movement" button that
    drew its own chart would be a second movement analysis reachable from the coach, and
    the two would eventually disagree about the same player.
    """
    from streamlit_app.dashboard import state as ST

    st.markdown("<div class='bd-sub-head'>🔍 Explore further</div>",
                unsafe_allow_html=True)
    options = [("📈 View movement analysis", "performance"),
               ("🗺 View court heatmap", "analytics"),
               ("⚔️ Compare with another player", "compare")]
    if kind == CINT.COURT_POSITION:
        options = [options[1], options[0], options[2]]

    row = st.columns(len(options))
    for column, (label, section) in zip(row, options):
        if column.button(label, key=f"cd_go_{section}", width="stretch"):
            if tracks:
                ST.set_value(ST.SELECTED, tracks[0], ctx["analysis"])
            NAV.go(section)
            st.rerun()


def _suggestions(ctx, subject, bundle, track):
    """The questions this data can answer, and none that it cannot."""
    compare_label = next((label for label in ctx["tracks"] if label != subject), None)
    compare_track = ctx["tracks"].get(compare_label) if compare_label else None
    compare_bundle = next((b for b in ctx["bundles"]
                           if (b.get("name") or {}).get("track_id") == compare_track),
                          None)
    return SUG.build(subject, bundle, ctx["positions"].get(track),
                     compare_label, compare_bundle, records=ctx["frames"], limit=6)


def ask(ctx) -> None:
    """
    One question, routed through every check that must happen before a model is reachable.

    The ORDER is the safety property: intent, then context, then player resolution, then
    availability, and only then an answer. A question about who is better stops at the
    first stage and never reaches a language model, so there is no opportunity for one to
    write a fluent answer the evidence cannot support.

    Nothing here computes. The router decides where to stop, `coach_intelligence` builds
    the cards, `ai_coach` writes the answer, and this function places them.
    """
    from streamlit_app.dashboard import state as ST

    st.markdown("<div class='bd-section'>💬 Ask your AI Coach</div>",
                unsafe_allow_html=True)
    st.caption("Ask about the players, movement, speed or court activity in this video. "
               "You can name a player, say “Player 2”, describe what they were wearing, "
               "or refer back to the player you just asked about.")

    labels = list(ctx["tracks"])
    if not labels:
        return

    asked = None
    subject = st.selectbox("About", labels, key="cd_ask_who")
    track = ctx["tracks"][subject]
    bundle = next((b for b in ctx["bundles"]
                   if (b.get("name") or {}).get("track_id") == track), None)

    # ---- suggested questions, gated on what this video actually measured
    panel = _suggestions(ctx, subject, bundle, track)
    st.markdown("<div class='bd-sub-head'>Suggested questions</div>",
                unsafe_allow_html=True)
    items = panel["suggestions"]
    for start_at in range(0, len(items), 2):
        row = st.columns(2)
        for column, item in zip(row, items[start_at:start_at + 2]):
            if column.button(f"{item['icon']} {item['question']}",
                             key=f"cd_sug_{abs(hash(item['question']))}",
                             width="stretch"):
                asked = item["question"]

    typed = st.text_input("Your question", key="cd_ask",
                          placeholder="Compare Aarav and Veer, or ask about his "
                                      "movement",
                          label_visibility="collapsed")
    if st.button("Ask", key="cd_ask_go", type="primary") and typed.strip():
        asked = typed.strip()

    if asked:
        ST.set_value("cd_question", asked, ctx["analysis"])
        ST.set_value("cd_confirmed", None, ctx["analysis"])
    question = ST.get("cd_question", ctx["analysis"])

    _chat_history(ctx)
    if not question:
        return

    st.markdown(f"<div class='bd-msg user'><div class='who'>👤</div>"
                f"<div class='body'>{SAFE.text(question)}</div></div>", unsafe_allow_html=True)

    # ---- a stored choice is re-checked against THIS analysis on every render.
    #
    # Checked on read rather than cleared on write: the event that invalidates a choice
    # happens on a different screen, and a selection cleared only by the code that knows
    # to clear it survives every path nobody thought of.
    stored = ST.get("cd_confirmed", ctx["analysis"])
    selection = PRR.validate_selection(stored, ctx["analysis"], ctx["player_labels"])
    if selection["status"] == PRR.STALE:
        ST.set_value("cd_confirmed", None, ctx["analysis"])
        st.info(selection["message"])
    confirmed = [selection["track_id"]] if selection["current"] else []

    # ---- the conversation context, re-validated against this analysis every render
    context = ST.get(CC.CONTEXT_KEY, ctx["analysis"])
    checked = CC.validate(context, ctx["analysis"], ctx["player_labels"])
    if checked["status"] == CC.STALE_CONTEXT:
        ST.set_value(CC.CONTEXT_KEY, None, ctx["analysis"])
        st.info(checked["message"])
        context = None

    routed = ROUTE.route(question, ctx["analysis"], ctx["player_labels"],
                         ctx["bundles"], ctx["records"], ctx["frames"],
                         ctx["positions"], context, confirmed)

    # ---- an unsupported question is ANSWERED, and never sent to the model
    if routed["status"] in (ROUTE.REFUSED, ROUTE.NEEDS_CONTEXT, ROUTE.NOT_MEASURED):
        CI.card("📊", "What this analysis can say", routed["sentences"],
                footnote="No model was involved in this answer.")
        _ask_again(ctx)
        return

    # ---- an ambiguous reference asks, and answers nothing until a person chooses
    if routed["status"] == ROUTE.NEEDS_SELECTION:
        picked = selection_cards(ctx, routed["resolution"]["selection_required"][0])
        if picked:
            ST.set_value("cd_confirmed",
                         PRR.selection_record(ctx["analysis"], picked, question),
                         ctx["analysis"])
            st.rerun()
        return

    tracks = routed["tracks"] or [track]
    chosen = [b for b in ctx["bundles"]
              if (b.get("name") or {}).get("track_id") in tracks] or [bundle]
    players = [{"label": ctx["labels"].get((b.get("name") or {}).get("track_id")),
                "track_id": (b.get("name") or {}).get("track_id")} for b in chosen]
    effective = routed["question"]
    if routed["expansion"] and routed["expansion"]["expanded"]:
        st.caption(routed["expansion"]["message"])

    intent = CINT.question_intent(effective)

    # ---- rally and stroke questions are answered deterministically, without the model.
    #
    # Their honest answers are largely statements about what is not measured, and a
    # rewrite of "no stroke name is active" is the one sentence on this dashboard most
    # likely to come back naming a stroke.
    # The resolved TRACKS go with the labels, so a question naming a player is answered
    # about that player. The ids come from the central resolver's output above; nothing
    # here resolves a reference of its own.
    event_lines = ROUTE.event_answer(routed.get("intent"), ctx["frames"], effective,
                                     [p["label"] for p in players],
                                     tracks=[p["track_id"] for p in players],
                                     names=ctx["labels"])
    if event_lines:
        CI.card("🏸", "What this analysis measured", event_lines,
                footnote="No model was involved in this answer.")
        _remember(ctx, tracks, routed["metric"], intent, effective, event_lines)
        explore_further(ctx, tracks, intent)
        _ask_again(ctx)
        return

    # ---- "Who recorded the highest measured movement distance?"
    #
    # Answered deterministically and WITHOUT the model. The ranking engine's wording is
    # the only phrasing sanctioned to say who recorded the most of something without
    # saying who is better, and it carries its own exclusions and caveat. A rewrite of it
    # is a rewrite of the one sentence on this page most likely to be read as a verdict.
    if intent == CINT.RANKING and not routed["resolution"]["references"]:
        metric = RS.metric_from_question(effective) or "movement_distance"
        ranking = CINT.highest(ctx["bundles"], metric, ctx["labels"])
        CI.card("🏆", RS.display_name(metric), ranking["sentences"],
                footnote="Measured values only. This ranks measurements, not players.")
        _remember(ctx, [], metric, intent, effective, ranking["sentences"])
        _ask_again(ctx)
        return

    # ---- a two-player question needs the COMPARISON, or the answer describes one.
    #
    # Passing None here produced a card headed "Aarav and Veer" whose every sentence was
    # about Aarav — the heading naming two players and the body answering about one,
    # which reads as a complete answer and is not. The block is the deterministic
    # engine's own comparison; the coach explains it and computes none of it.
    comparison = comparability = None
    if len(chosen) == 2:
        metric = routed["metric"] or RS.metric_from_question(effective)
        comparability = CP.compare(chosen[0], chosen[1], metric)
        comparison = AC.comparison_block(RS.comparison(chosen[0], chosen[1]), metric,
                                         comparability, players[0]["label"],
                                         players[1]["label"])
        if comparison is not None:
            comparison["card_key"] = metric

    with st.spinner("Reading the measurements…"):
        result = AC.coach(effective, players, chosen, comparison, comparability,
                          MQ.policy_state(), None, ctx["bundles"], ctx["analysis"],
                          ui_mode=AC.COACH_MODE)
    response = result["response"]
    sentences = response.get("sentences") or []
    CI.card("🤖", " and ".join(p["label"] for p in players), sentences,
            footnote="Every number here is the measured one; only the wording can vary.")
    badges = ["📊 Measurement-Based Answer"]
    if response.get("model_used"):
        badges.append("🤖 AI-Rephrased")
    st.caption(" · ".join(badges))

    # ---- Key measurements: what the answer is made of, shown under it.
    #
    # A coaching answer a reader cannot check is a claim. So one resolved player brings
    # their measured movement cards, the court sentence and the availability count with
    # the answer — the same cards the Movement section shows, from the same service, so
    # the figure under the answer cannot differ from the figure above it.
    if len(chosen) == 1:
        subject_track = (chosen[0].get("name") or {}).get("track_id")
        insights = CINT.player_insights(chosen[0], players[0]["label"],
                                        ctx["positions"].get(subject_track))
        st.markdown("<div class='bd-sub-head'>📊 Key measurements</div>",
                    unsafe_allow_html=True)
        row = st.columns(len(insights["movement"]))
        for column, card in zip(row, insights["movement"]):
            column.markdown(
                MC.html(card["title"], card["value"], available=card["value_bearing"],
                        status=card["status"]),
                unsafe_allow_html=True)
        st.caption(insights["court"]["explanation"])
        st.caption(insights["availability"]["explanation"])

    # ---- Metric comparison: the deterministic engine's own rows, relabelled.
    #
    # Each row carries its own case, so ONE_MISSING sits beside BOTH_MEASURED without
    # either being flattened into the other. No number on this table is computed here.
    if len(chosen) == 2:
        report = RS.comparison(chosen[0], chosen[1])
        label_a, label_b = players[0]["label"], players[1]["label"]
        st.markdown("<div class='bd-sub-head'>📊 Metric comparison</div>",
                    unsafe_allow_html=True)
        for line in CINT.relabelled_summary(report, label_a, label_b)[:2]:
            st.markdown(line)
        header = st.columns([3, 2, 2, 3])
        for column, title in zip(header, ("Metric", label_a, label_b, "Availability")):
            column.markdown(f"**{title}**")
        cards = CINT.comparison_cards(report, label_a, label_b, chosen[0], chosen[1])
        for row_data, card in zip(report.get("rows") or [], cards):
            line = st.columns([3, 2, 2, 3])
            line[0].markdown(PL.name(row_data.get("card_key")))
            line[1].markdown((row_data.get("a") or {}).get("text") or "—")
            line[2].markdown((row_data.get("b") or {}).get("text") or "—")
            line[3].caption(card["status"])

    # "Show Aarav's heatmap" asks to be SHOWN, and a court question is answered better
    # with the court than without it. Either way it is the same `CT.render` the heatmap
    # section uses, filtered to the resolved tracks — a second court drawn here would
    # eventually disagree with that one about what the court looks like.
    if routed["resolution"].get("intent") == PRR.SHOW_REQUEST \
            or intent == CINT.COURT_POSITION:
        st.markdown("<div class='bd-sub-head'>📍 Court analysis</div>",
                    unsafe_allow_html=True)
        CT.render(ctx["frames"], chosen, CT.VIEWS[0], key="cd_ask_map",
                  player_label=(players[0]["label"] if len(players) == 1 else None),
                  names=PLR.court_names(ctx, chosen))
        st.caption("Observed court positions only.")

    _remember(ctx, tracks, routed["metric"], intent, effective, sentences,
              bool(response.get("model_used")))
    explore_further(ctx, tracks, intent)
    _ask_again(ctx)


def _remember(ctx, tracks, metric, kind, question, sentences, model_used=False) -> None:
    """
    Store what this turn resolved to, as TRACK IDS scoped to this analysis.

    Never the name: a name is a label on a track, two tracks may share one, and
    re-resolving a stored name would quietly change who the conversation is about.

    Storing the resolved players is also what makes the rest of the dashboard follow the
    conversation — asking about Aarav selects Aarav everywhere, because the coach writes
    to the same selection keys every other screen reads.
    """
    from streamlit_app.dashboard import state as ST

    ST.set_value(CC.CONTEXT_KEY,
                 CC.remember(ctx["analysis"], tracks, metric, kind), ctx["analysis"])
    history = ST.get(CC.HISTORY_KEY, ctx["analysis"]) or []
    if not history or history[-1].get("question") != question:
        labels = [ctx["labels"].get(t, t) for t in tracks]
        ST.set_value(CC.HISTORY_KEY,
                     CC.record(history, CC.turn(question, sentences, tracks, labels,
                                                model_used)),
                     ctx["analysis"])

    if len(tracks) == 1:
        ST.set_value(ST.SELECTED, tracks[0], ctx["analysis"])
    elif len(tracks) == 2:
        ST.set_value(ST.COMPARE_A, tracks[0], ctx["analysis"])
        ST.set_value(ST.COMPARE_B, tracks[1], ctx["analysis"])


def _ask_again(ctx) -> None:
    from streamlit_app.dashboard import state as ST

    if st.button("Ask another question", key="cd_ask_clear"):
        ST.set_value("cd_question", None, ctx["analysis"])
        ST.set_value("cd_confirmed", None, ctx["analysis"])
        st.rerun()


# ==================================================== 8. about, and the audit trail
def about() -> None:
    with st.expander("ℹ️ About these measurements", expanded=False):
        for line in ABOUT:
            st.markdown(f"- {line}")
        policy = MQ.policy_state()
        st.caption(f"📊 Measurement quality: {policy['mode'].replace('_', ' ').title()}")
        st.caption(policy["not_validation"])


def quality_note() -> None:
    """
    The policy state, stated rather than translated into a band.

    No LOW/MEDIUM/HIGH: no threshold has been approved by a named authority, so there is
    no classification to report and inventing one would be the single most misleading
    thing this page could do.
    """
    policy = MQ.policy_state()
    mode = SAFE.text(policy["mode"].replace("_", " ").title())
    rule = SAFE.attr(policy["rule"])
    st.markdown(
        f"<span class='bd-badge none' title='{rule}'>"
        f"📊 Measurement quality: {mode}</span>",
        unsafe_allow_html=True)


# ==================================================== the page
def render(ctx, on_open=None) -> None:
    if ctx["analysis"] is None:
        ES.no_analysis()
        return

    header(ctx)
    match_overview(ctx)

    if not ctx["bundles"]:
        st.divider()
        ES.no_players()
        return

    # The section order this brief specifies. It moves AI Coach insights up to second and
    # places the event layers after the story, so the page reads outward: what the match
    # was, what the coach observed, who the players are, how two compare, then the
    # narrative, the journey, and finally the event layers whose availability is thinnest.
    #
    # Meeting "stroke classification unavailable" before the movement measurements would
    # leave a reader concluding the analysis produced nothing, having not yet seen what it
    # did produce.
    st.divider()
    insight_cards(ctx)
    st.divider()
    player_overview(ctx, on_open)
    st.divider()
    comparison(ctx)
    st.divider()
    story_preview(ctx)
    st.divider()
    journey_preview(ctx)
    st.divider()
    heatmap(ctx)
    st.divider()
    movement_insights(ctx)
    st.divider()
    event_summaries(ctx)
    st.divider()
    recommendations_preview(ctx)
    st.divider()
    available_measurements(ctx)
    st.divider()
    ask(ctx)
    st.divider()
    limitations()
    st.divider()
    quality_note()
    about()
    PLR.advanced_details(ctx["bundles"], key="cd_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
