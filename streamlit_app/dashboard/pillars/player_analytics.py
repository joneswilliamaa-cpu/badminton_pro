"""
PILLAR 3 — Player Analytics.

Player cards: measured movement, average speed, court coverage and time tracked, each
with its unit and its status. Nothing on these cards is an identifier, a metric path or a
raw status word — those are in the collapsed drawer at the foot of the pillar.

EVERY CARD SHOWS THREE THINGS OR IT SHOWS NONE
    Value, unit and status travel together. A large number with no qualifier beside it
    reads as a fact somebody checked, and nothing in this system has been checked.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.dashboard.charts import comparison_chart as CC         # noqa: E402
from streamlit_app.dashboard.components import player_card as PC          # noqa: E402
from streamlit_app.dashboard.components import quality_badge as QB        # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI          # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR          # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

TITLE = "Player Analytics"
SUBTITLE = "What was measured for each tracked player."

# The four the brief names, in its order.
HEADLINE = (("movement_distance", "🏃"), ("average_speed", "📈"),
            ("court_coverage", "🗺"), ("tracking_duration", "⏱"))


def stat_row(bundle: Dict[str, Any]) -> str:
    """The four headline measurements as one block: name, value, unit, status."""
    cells = bundle.get("cells") or {}
    rows = []
    for card_key, icon in HEADLINE:
        shown = PL.measurement(card_key, cells.get(card_key))
        value = (shown["value"] if shown["available"]
                 else "Not available")
        rows.append(
            f"<div class='bd-stat'>"
            f"<div class='bd-stat-k'>{icon} {SAFE.text(shown['name'])}</div>"
            f"<div class='bd-stat-v{'' if shown['available'] else ' na'}'>{SAFE.text(value)}</div>"
            f"{QB.html(shown['status'])}"
            + (f"<div class='bd-stat-why'>{SAFE.text(shown['absence'])}</div>"
               if not shown["available"] else "")
            + (f"<div class='bd-stat-why'>⚠ {SAFE.text(shown['reliability_note'])}</div>"
               if shown.get("reliability_note") else "")
            + "</div>")
    return "<div class='bd-stats'>" + "".join(rows) + "</div>"


def player_block(ctx, bundle: Dict[str, Any], on_open=None) -> None:
    from streamlit_app.dashboard import state as ST

    track = (bundle.get("name") or {}).get("track_id")
    label = ST.label_for(ctx, track)
    position = ST.position_for(ctx, track)

    st.markdown(
        f"<div class='bd-card'><div class='bd-player'><div class='top'>"
        f"<div class='avatar'>{SAFE.text(PC.avatar(track, ctx['index']))}</div>"
        f"<div><div class='who'>👤 {SAFE.text(label)}</div>"
        f"<div class='desc'>{SAFE.text(PC.descriptor(track, ctx['index'], position))}</div>"
        f"</div></div>"
        + stat_row(bundle) +
        "</div></div>", unsafe_allow_html=True)

    if on_open is not None:
        if st.button("View Player Analysis →", key=f"pa_open_{track}",
                     width="stretch"):
            on_open(track)


def render(ctx, bundles: Optional[Sequence[Dict[str, Any]]] = None,
           on_open=None) -> None:
    """
    The pillar. `on_open` attaches the button that opens one player's own report; the
    detail screen passes None, because it is already showing that player.
    """
    bundles = list(bundles if bundles is not None else ctx["bundles"])
    PLR.header(TITLE, SUBTITLE, "👤")

    left, right = PLR.columns()

    with left:
        PLR.visual_heading("Player cards")
        grid = st.columns(min(2, max(1, len(bundles))))
        for position, bundle in enumerate(bundles):
            with grid[position % len(grid)]:
                player_block(ctx, bundle, on_open)

        PLR.visual_heading("Measured movement across players")
        CC.panel(bundles, "movement_distance", ctx["index"], key="pa",
                 names=ctx["labels"])

    with right:
        PLR.insight_heading("What the AI Coach Observed")
        for bundle in bundles:
            track = (bundle.get("name") or {}).get("track_id")
            label = ctx["labels"].get(track, track)
            CI.card("🏃", label, CI.movement_lines(bundle, label))
        CI.card("📋", "Data availability",
                CI.availability_lines(bundles, ctx["labels"]),
                footnote=PL.NOT_A_ZERO)
        CI.model_pill()

    PLR.limitations([
        "Every figure here describes a TRACK in this video, not a person.",
        "A measurement shown as unavailable was not observed. It is not a zero.",
    ])
    PLR.advanced_details(bundles, key="pa_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
