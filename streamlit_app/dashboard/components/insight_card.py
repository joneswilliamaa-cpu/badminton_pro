"""
The AI Coach insight card.

WHAT REACHES THE READER
    Sentences produced by the deterministic insight engine, optionally rewritten by
    Qwen2.5-1.5B-Instruct. Nothing else. The card has no branch that renders a validator
    verdict, a model identity, an evidence id or a refusal notice, because a reader who
    is told "the AI response could not be verified" has been handed an error in place of
    an answer that already existed.

    When the rewrite fails any check, `ai_coach` returns the deterministic sentences and
    this card cannot tell the difference — which is the point.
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

from streamlit_app.services import ai_coach as AC                         # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402
from streamlit_app.services import report_service as RS                   # noqa: E402

# Strings that describe the machinery rather than the match. None of them may appear in
# a card rendered by this module; the test module asserts the list.
NEVER_SHOWN = ("UNSUPPORTED_CLAIM", "UNGROUNDED_NUMERIC_CLAIM", "UNCITED_CLAIM",
               "MODEL_IDENTITY_MISMATCH", "evidence_id", "ev_", "bundle_digest",
               "prompt_cells", "forbidden_claims", "could not be verified")


def card(title: str, kicker: str, sentences: Sequence[str],
         footnote: str = "", icon: str = "🤖") -> str:
    body = "".join(f"<p>{SAFE.text(s)}</p>" for s in sentences if s)
    return (
        "<div class='bd-insight'>"
        f"<div class='hdr'>{SAFE.text(icon)} {SAFE.text(title)}</div>"
        f"<div class='kicker'>{SAFE.text(kicker)}</div>"
        f"{body}"
        + (f"<div class='src'>{SAFE.text(footnote)}</div>" if footnote else "")
        + "</div>")


def render(title: str, kicker: str, sentences: Sequence[str],
           footnote: str = "", icon: str = "🤖") -> None:
    st.markdown(card(title, kicker, sentences, footnote, icon),
                unsafe_allow_html=True)


def from_response(response: Dict[str, Any], title: str = "AI Coach Insight",
                  kicker: str = "Match observation") -> None:
    """
    Render whatever the coach service produced.

    `response["sentences"]` is the answer on every path the service can take: model
    rewrite accepted, model rewrite refused, model absent, or data mode. The card treats
    all four identically.
    """
    render(title, kicker, response.get("sentences") or [],
           footnote="Stated from the measurements in this video.")


def match_observation(bundles: Sequence[Dict[str, Any]],
                      limit: int = 3) -> None:
    """
    The headline card on the Overview.

    Built from `ai_coach.match_summary`, which is deterministic: no model runs here, so
    the front page is never blank because a 1.5B model is missing.
    """
    facts = AC.match_summary(bundles)["facts"]
    render("AI Coach Insight", "📊 Match observation",
           [f["text"] for f in facts[:limit]],
           footnote="Computed from the measurements in this video, not generated.")


def deterministic_note(bundle: Dict[str, Any], label: str,
                       card_keys: Optional[Sequence[str]] = None) -> None:
    """The per-player note on a detail screen. Facts only, one sentence each."""
    facts = AC.player_facts(label, bundle, card_keys)
    render("AI Coach", "📊 Player observation", [f["text"] for f in facts],
           footnote="Stated from the measurements for this track.")


def limitations(lines: Sequence[str], heading: str = "Data limitations") -> None:
    """Collapsed by default: it qualifies the answer, it is not the answer."""
    with st.expander(f"⚠ {heading}", expanded=False):
        for line in lines:
            st.markdown(f"- {line}")


def standard_limitations() -> Sequence[str]:
    # distance and speed are experimental (movement_reliability): stated first, because they
    # are the numbers the coach quotes most
    from streamlit_app.services import movement_reliability as MR
    return (MR.LIMITATION, AC.NOT_VALIDATED, AC.NOT_ZERO, AC.NOT_ABILITY)


def metrics_used(response: Dict[str, Any]) -> None:
    """What the answer drew on, and what it could not — in metric names, never ids."""
    used = response.get("metrics_used") or []
    absent = response.get("unavailable") or []
    if not used and not absent:
        return
    columns = st.columns(2)
    with columns[0]:
        st.markdown("<div class='bd-section'>Data used</div>", unsafe_allow_html=True)
        if used:
            for key in used:
                st.markdown(f"✓ {RS.display_name(key)}")
        else:
            st.markdown("<span class='bd-note'>No metric-level measurements were "
                        "used for this answer.</span>", unsafe_allow_html=True)
    with columns[1]:
        st.markdown("<div class='bd-section'>Not available</div>",
                    unsafe_allow_html=True)
        if absent:
            for key in absent:
                st.markdown(f"⚪ {RS.display_name(key)}")
        else:
            st.markdown("<span class='bd-note'>Every metric this answer needed was "
                        "measured.</span>", unsafe_allow_html=True)
