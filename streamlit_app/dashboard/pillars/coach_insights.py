"""
The right-hand column: what the coach observed, in sentences.

THE CHAIN, AND WHERE THIS MODULE SITS IN IT

    analytics → deterministic insight engine → safe coach facts
                                                    │
                                        ┌───────────┴───────────┐
                                        │                       │
                              Qwen2.5-1.5B-Instruct        (model absent
                                   rewrite                  or refused)
                                        │                       │
                                  validation                    │
                                        │                       │
                              ok ───────┴──── failed ───────────┤
                                        │                       │
                                     rewrite                deterministic
                                        └───────────┬───────────┘
                                                    │
                                             THIS MODULE

    Everything above the last line belongs to `ai_coach` and is not reimplemented here.
    This module receives whichever text won and renders it. It has no branch that can
    tell an accepted rewrite from a refused one, which is why no reader can ever be shown
    a verification error in place of an answer that already existed.

WHAT AN INSIGHT CARD IS
    An icon, a short title, and one or more sentences built from measurements. Nothing on
    a card is generated: even when the model rewrites the wording, every number in it came
    from the bundle and was checked back against it.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import ai_coach as AC                         # noqa: E402
from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import measurement_quality as MQ              # noqa: E402
from streamlit_app.dashboard.pillars import plain_language as PL          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

# The five cards Pillar 1 shows, in reading order.
MOVEMENT = {"key": "movement", "icon": "🏃", "title": "Movement Analysis"}
COVERAGE = {"key": "coverage", "icon": "🗺", "title": "Court Coverage"}
COMPARISON = {"key": "comparison", "icon": "⚖️", "title": "Player Comparison"}
TIMELINE = {"key": "timeline", "icon": "📈", "title": "Movement Timeline"}
AVAILABILITY = {"key": "availability", "icon": "📋", "title": "Data Availability"}

REWRITE_LABEL = "✨ Rewrite in plain language"


def card(icon: str, title: str, lines: Sequence[str], footnote: str = "") -> None:
    """One insight. Absent lines are dropped, never rendered as an empty card."""
    body = "".join(f"<p>{SAFE.text(line)}</p>" for line in lines if line)
    if not body:
        return
    st.markdown(
        "<div class='bd-insight bd-insight-card'>"
        f"<div class='hdr'>{SAFE.text(icon)} {SAFE.text(title)}</div>"
        f"{body}"
        + (f"<div class='src'>{SAFE.text(footnote)}</div>" if footnote else "")
        + "</div>", unsafe_allow_html=True)


# ==================================================== the five Pillar 1 cards
def movement_lines(bundle: Dict[str, Any], label: str) -> List[str]:
    cells = bundle.get("cells") or {}
    return [PL.sentence(key, cells.get(key), label)
            for key in ("movement_distance", "average_speed", "maximum_speed")]


def coverage_lines(bundle: Dict[str, Any], label: str,
                   position: Optional[Dict[str, Any]] = None) -> List[str]:
    cells = bundle.get("cells") or {}
    return [PL.sentence("court_coverage", cells.get("court_coverage"), label),
            PL.court_zone_sentence(position, label)]


def comparison_lines(report: Optional[Dict[str, Any]],
                     label_a: str, label_b: str) -> List[str]:
    """
    The comparison, phrased by the deterministic engine.

    Its sentences are used verbatim apart from the player NAME, because the natural way
    to write a comparison is to rank, and ranking is the one claim the evidence cannot
    support. Only the engine's own wording is safe here.
    """
    if not report:
        return ["Select a second player to compare measured values."]
    rows = report.get("rows") or []
    if not any(row.get("case") == "BOTH_MEASURED" for row in rows):
        return ["Movement data is unavailable for one or more selected players, "
                "so a complete comparison cannot be made."]
    lines = []
    for line in report.get("summary") or []:
        lines.append(str(line).replace(report.get("player_a", ""), label_a)
                     .replace(report.get("player_b", ""), label_b))
    return lines


def timeline_lines(timeline: Optional[Dict[str, Any]], label: str) -> List[str]:
    if not timeline or timeline.get("status") != "MEASURED":
        return [f"A movement timeline is not available for {label}. "
                + PL.absence((timeline or {}).get("status"))]
    samples = timeline.get("sample_count") or 0
    gaps = timeline.get("gap_frames") or 0
    lines = [f"The timeline shows {samples} measured position samples for {label}."]
    if gaps:
        lines.append(f"{gaps} frames have no measured position and are left as gaps "
                     f"rather than joined up, so the chart does not show movement "
                     f"nothing observed.")
    return lines


def availability_lines(bundles: Sequence[Dict[str, Any]],
                       labels: Dict[str, str]) -> List[str]:
    """How much of the picture exists, per track. A count, never a grade."""
    lines = []
    for bundle in bundles:
        track = (bundle.get("name") or {}).get("track_id")
        cells = (bundle.get("cells") or {})
        keys = ("movement_distance", "average_speed", "maximum_speed", "court_coverage",
                "tracking_duration")
        have = len([key for key in keys if DS.is_showable(cells.get(key))])
        lines.append(PL.availability_sentence(have, len(keys),
                                              labels.get(track, track)))
    return lines


def observed_column(bundle: Dict[str, Any], label: str,
                    position: Optional[Dict[str, Any]],
                    timeline: Optional[Dict[str, Any]],
                    comparison: Optional[Dict[str, Any]],
                    comparison_labels,
                    bundles: Sequence[Dict[str, Any]],
                    labels: Dict[str, str]) -> None:
    """The five cards of Pillar 1, in order."""
    card(MOVEMENT["icon"], MOVEMENT["title"], movement_lines(bundle, label))
    card(COVERAGE["icon"], COVERAGE["title"],
         coverage_lines(bundle, label, position))
    card(COMPARISON["icon"], COMPARISON["title"],
         comparison_lines(comparison, *comparison_labels))
    card(TIMELINE["icon"], TIMELINE["title"], timeline_lines(timeline, label))
    card(AVAILABILITY["icon"], AVAILABILITY["title"],
         availability_lines(bundles, labels),
         footnote=PL.NOT_A_ZERO)


# ==================================================== the optional model rewrite
def rewrite_control(question: str, players: Sequence[Dict[str, Any]],
                    bundles: Sequence[Dict[str, Any]],
                    all_bundles: Sequence[Dict[str, Any]],
                    analysis: Optional[Dict[str, Any]],
                    positions: Optional[Dict[str, Any]] = None,
                    key: str = "rw") -> None:
    """
    Offer the model rewrite, and render whichever text the service returns.

    The rewrite is a BUTTON rather than automatic because a 1.5B model takes seconds per
    answer, and a report that blocks on it reads as broken. The deterministic sentences
    are already on screen before it is pressed; pressing it can only change the wording.

    Whatever comes back is rendered the same way. On this footage the rewrite is usually
    refused — the model reaches for "reliability", "fitness" and "tactics", which the
    claim guard rejects — and the reader simply keeps the measured sentences.
    """
    if not st.button(REWRITE_LABEL, key=f"{key}_go"):
        return
    with st.spinner("Rewording the measured answer…"):
        result = AC.coach(question, list(players), list(bundles), None, None,
                          MQ.policy_state(), positions or {}, list(all_bundles),
                          analysis, ui_mode=AC.COACH_MODE)
    response = result["response"]
    card("🗣", "In plain language", response.get("sentences") or [],
         footnote="Every number here is the measured one; the wording is all that "
                  "can change.")


def model_pill() -> None:
    """Which model may write here, and whether it is installed. Never a substitute."""
    state = AC.model_state()
    ready = bool(state.get("ready"))
    st.markdown(
        f"<span class='bd-pill{'' if ready else ' mute'}'>"
        f"{'🟢' if ready else '⚪'} {SAFE.text(AC.DECLARED_MODEL)}</span>",
        unsafe_allow_html=True)
    if not ready:
        st.caption("The language model is not installed. The measured sentences above "
                   "are the answer; nothing else is substituted for it.")
