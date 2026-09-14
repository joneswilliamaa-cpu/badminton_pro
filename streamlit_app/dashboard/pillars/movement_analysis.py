"""
PILLAR 4 — Court & Movement Analysis.

    LEFT   the large court view: measured positions, the movement path, the heatmap
    RIGHT  what the court view and the timeline actually show, in sentences

WHY THE RIGHT COLUMN SAYS WHAT THE CHART SHOWS
    A heatmap is read as a habit — "he plays the back court" — when all it records is
    where a track was observed during one clip. The cards beside it say what was plotted
    and what that does not establish, next to the picture rather than in a footnote
    nobody scrolls to.
"""
from __future__ import annotations

import os
import sys
from typing import Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_performance_service as PPS      # noqa: E402
from streamlit_app.services import visual_descriptor as VD               # noqa: E402
from streamlit_app.dashboard.charts import court_heatmap as CT            # noqa: E402
from streamlit_app.dashboard.charts import movement_chart as MV           # noqa: E402
from streamlit_app.dashboard.charts import speed_chart as SP              # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI          # noqa: E402
from streamlit_app.dashboard.pillars import match_analytics as MA         # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR          # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402

TITLE = "Court & Movement Analysis"
SUBTITLE = "Where the player was measured, and how that changed over time."

COURT_POSITION = ("The visualization shows the court areas where the player was "
                  "measured during the video. An empty area means nothing was observed "
                  "there, not that the player avoided it.")
MOVEMENT_PATTERN = ("The chart shows changes in measured movement over time. Each "
                    "unbroken line is a run of consecutive observed frames; a break is "
                    "a tracking dropout, not a pause in play.")


def render(ctx, tracks: Optional[Sequence[str]] = None) -> None:
    from streamlit_app.dashboard import state as ST

    labels = ctx["labels"]
    chosen = list(tracks) if tracks else list(labels)
    bundles = [b for b in ctx["bundles"]
               if (b.get("name") or {}).get("track_id") in chosen] or ctx["bundles"]
    focus = bundles[0]
    focus_track = (focus.get("name") or {}).get("track_id")
    focus_label = labels.get(focus_track, focus_track)
    position = ST.position_for(ctx, focus_track)
    timeline = PPS.movement_timeline(ctx["frames"], focus["player_id"])

    PLR.header(TITLE, SUBTITLE, "🗺")
    left, right = PLR.columns()

    with left:
        PLR.visual_heading("Court activity")
        court = CT.render(ctx["frames"], bundles, CT.view_picker("mo_view"), key="mo",
                          player_label=(focus_label if len(bundles) == 1 else None),
                          names=PLR.court_names(ctx, bundles))

        PLR.visual_heading("Movement path over time")
        MV.timelines(ctx["frames"], bundles, labels, MV.axis_picker("mo_axis"),
                     key="mo")

        PLR.visual_heading("Speed over time")
        SP.over_time(ctx["frames"], bundles, labels, key="mo")

        PLR.visual_heading("Measured court zones")
        MA.zones(position, focus_label)

    with right:
        PLR.insight_heading("What the AI Coach Observed")
        CI.card("📍", "Court Position",
                [COURT_POSITION,
                 PL.court_zone_sentence(position, focus_label),
                 (f"{court.get('count')} measured positions are plotted."
                  if court.get("count") else
                  "No measured positions were available to plot.")])
        CI.card("📈", "Movement Pattern",
                [MOVEMENT_PATTERN] + CI.timeline_lines(timeline, focus_label))
        CI.card("⚡", "Speed",
                CI.movement_lines(focus, focus_label)[1:])
        CI.model_pill()
        CI.rewrite_control(
            f"Where on the court was {focus_label} measured?",
            [{"label": focus_label, "track_id": focus_track}], [focus],
            ctx["bundles"], ctx["analysis"],
            {focus_label: position} if position else None, key="mo")

    PLR.limitations([
        VD.NOT_A_HABIT,
        "Speed samples above the note shown on the chart are tracking or homography "
        "artefacts. They are displayed rather than filtered, because removing them "
        "would delete the evidence that the measurement is unreliable.",
    ])
    PLR.advanced_details(bundles, key="mo_adv", names=labels,
                         player_labels=ctx["player_labels"])
