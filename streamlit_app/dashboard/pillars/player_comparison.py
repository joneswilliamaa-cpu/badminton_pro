"""
PILLAR 2 — Player Comparison.

    LEFT   the comparison chart and the measured bars
    RIGHT  the comparison in sentences

WHAT THIS PILLAR IS NOT ALLOWED TO SAY
    Which player is better. `report_service.comparison` phrases every line as a
    measurement difference — "recorded more measured movement distance" — and this module
    passes those lines through with only the NAME changed. It writes no comparison
    sentence of its own, because the natural way to write one is to rank.

WHEN THE COMPARISON CANNOT BE MADE
    It says so in those words, and shows neither bar. A bar of length zero and a
    measurement of zero look identical.
"""
from __future__ import annotations

import os
import sys
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import comparability as CP                    # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402
from streamlit_app.dashboard.charts import comparison_chart as CC         # noqa: E402
from streamlit_app.dashboard.components import comparison_card as CMP     # noqa: E402
from streamlit_app.dashboard.components import player_card as PC          # noqa: E402
from streamlit_app.dashboard.pillars import coach_insights as CI          # noqa: E402
from streamlit_app.dashboard.pillars import pillar_layout as PLR          # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402

TITLE = "Player Comparison"
SUBTITLE = "Measured values, side by side."
METRICS = ("movement_distance", "average_speed", "court_coverage")

INCOMPLETE = ("Movement data is unavailable for one or more selected players, "
              "so a complete comparison cannot be made.")


def render(ctx, track_a: str, track_b: str) -> None:
    from streamlit_app.dashboard import state as ST

    bundle_a, bundle_b = ST.bundle_for(ctx, track_a), ST.bundle_for(ctx, track_b)
    label_a, label_b = ST.label_for(ctx, track_a), ST.label_for(ctx, track_b)
    report = RS.comparison(bundle_a, bundle_b)
    rows = {row["card_key"]: row for row in report.get("rows") or []}
    comparability = {key: CP.compare(bundle_a, bundle_b, key) for key in METRICS}

    PLR.header(TITLE, SUBTITLE, "⚖️")

    CMP.versus(label_a, PC.avatar(track_a, ctx["index"]),
               PC.descriptor(track_a, ctx["index"], ST.position_for(ctx, track_a)),
               label_b, PC.avatar(track_b, ctx["index"]),
               PC.descriptor(track_b, ctx["index"], ST.position_for(ctx, track_b)))

    left, right = PLR.columns()

    with left:
        PLR.visual_heading("Measured values")
        for card_key in METRICS:
            row = rows.get(card_key)
            if row is None:
                continue
            CMP.metric_block(row, label_a, label_b, comparability.get(card_key))

        PLR.visual_heading("Across every tracked player")
        CC.panel([bundle_a, bundle_b], "movement_distance", ctx["index"], key="pc",
                 names=ctx["labels"])

    with right:
        PLR.insight_heading("What the AI Coach Observed")
        CI.card("⚖️", "Comparison",
                CI.comparison_lines(report, label_a, label_b))

        note = (report.get("availability") or {}).get("sentence")
        if note:
            CI.card("📋", "Measurement availability", [note])

        unavailable = [PL.name(key) for key, row in rows.items()
                       if key in METRICS and row.get("case") != "BOTH_MEASURED"]
        if unavailable:
            CI.card("⚪", "Not compared",
                    [INCOMPLETE,
                     "Not compared: " + ", ".join(unavailable) + "."],
                    footnote=PL.NOT_A_ZERO)

        CI.model_pill()

    PLR.limitations([
        "A difference in a measured value is not a difference in playing ability.",
        "No approved policy exists for deciding whether two measurement conditions are "
        "comparable, so the comparability of every row is reported rather than assumed.",
    ])
    PLR.advanced_details([bundle_a, bundle_b],
                         comparability_rows=list(comparability.values()),
                         key="pc_adv", names=ctx["labels"],
                         player_labels=ctx["player_labels"])
