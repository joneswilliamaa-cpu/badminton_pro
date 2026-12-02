"""
PILLAR 1 — Match Analytics.

    LEFT   court heatmap · measured court zones · movement timeline
    RIGHT  the five insight cards: movement, coverage, comparison, timeline, availability

The court zones are the descriptor service's own measured fractions. They are drawn as
two separate splits — side and depth — because that is what was measured. A 3×3 grid
would imply a joint distribution nothing computed, and it would look more authoritative
than the marginal one it was built from.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, Optional

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.services import visual_descriptor as VD                # noqa: E402
from streamlit_app.dashboard.charts import court_heatmap as CT            # noqa: E402
from streamlit_app.dashboard.charts import movement_chart as MV           # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI          # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

TITLE = "Match Analytics"
SUBTITLE = "Movement, court position, and measured player activity."

ZONE_ORDER = {"side": ("LEFT", "CENTER", "RIGHT"),
              "depth": ("FRONT", "CENTER", "BACK")}
ZONE_TITLE = {"side": "Across the court", "depth": "Up and down the court"}


def zones(position: Optional[Dict[str, Any]], label: str) -> None:
    """
    Where the measured positions actually fell, as two measured splits.

    Every percentage here is `describe_position`'s own fraction. Nothing is smoothed and
    no region is filled in: a zone at 0% means nothing was observed there.
    """
    if not position or not position.get("samples"):
        st.info(f"No measured court positions are available for {label}.")
        return
    for axis in ("side", "depth"):
        block = position.get(axis) or {}
        fractions = block.get("fractions") or {}
        if not fractions:
            continue
        st.markdown(f"<div class='bd-zone-title'>{ZONE_TITLE[axis]}</div>",
                    unsafe_allow_html=True)
        rows = []
        for zone in ZONE_ORDER[axis]:
            share = fractions.get(zone)
            if share is None:
                continue
            percent = float(share) * 100.0
            rows.append(
                f"<div class='bd-zone'><div class='bd-zone-k'>{SAFE.text(zone.title())}</div>"
                f"<div class='bd-zone-track'><div class='bd-zone-fill' "
                f"style='width:{percent:.1f}%'></div></div>"
                f"<div class='bd-zone-v'>{percent:.0f}%</div></div>")
        st.markdown("".join(rows), unsafe_allow_html=True)
        named = block.get("position")
        if named == "AMBIGUOUS" and block.get("reason"):
            st.caption("⚠ " + block["reason"])
    st.caption(f"{position.get('samples')} measured position samples. "
               + VD.NOT_A_HABIT)


def render(ctx, track: str, comparison_track: Optional[str] = None) -> None:
    from streamlit_app.dashboard import state as ST
    from streamlit_app.services import player_performance_service as PPS

    bundle = ST.bundle_for(ctx, track)
    label = ST.label_for(ctx, track)
    position = ST.position_for(ctx, track)
    timeline = PPS.movement_timeline(ctx["frames"], bundle["player_id"])

    comparison = comparison_labels = None
    other = ST.bundle_for(ctx, comparison_track) if comparison_track else None
    if other is not None and other is not bundle:
        comparison = RS.comparison(bundle, other)
        comparison_labels = (label, ST.label_for(ctx, comparison_track))
    else:
        comparison_labels = (label, "")

    PLR.header(TITLE, SUBTITLE, "📊")
    left, right = PLR.columns()

    with left:
        PLR.visual_heading("Court heatmap")
        CT.render(ctx["frames"], [bundle], CT.view_picker("ma_view"), key="ma",
                  player_label=label, names=PLR.court_names(ctx, [bundle]))

        PLR.visual_heading("Measured court zones")
        zones(position, label)

        PLR.visual_heading("Movement timeline")
        MV.single(ctx["frames"], bundle, label, MV.axis_picker("ma_axis"), key="ma")

    with right:
        PLR.insight_heading()
        CI.observed_column(bundle, label, position, timeline, comparison,
                           comparison_labels, ctx["bundles"], ctx["labels"])
        CI.model_pill()
        CI.rewrite_control(
            f"How did {label} move during the match?",
            [{"label": label, "track_id": track}], [bundle], ctx["bundles"],
            ctx["analysis"], {label: position} if position else None, key="ma")

    PLR.limitations([
        "These measurements describe what was tracked in this video. They do not "
        "establish skill, fitness, tactics or overall playing ability.",
        "Nothing in this system has been compared against human ground truth.",
    ])
    PLR.advanced_details([bundle], key="ma_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
