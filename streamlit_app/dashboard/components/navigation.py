"""
Navigation: a sidebar on desktop, a fixed bottom bar on mobile, one source of truth.

WHY BOTH ARE ALWAYS RENDERED
    Which one is visible is a CSS decision, not a Python one. Guessing the viewport
    server-side is wrong for exactly the person whose screen is unusual, and being wrong
    there means shipping them a dashboard with no navigation at all.

WHY THE SECTION LIVES IN THE URL
    A section chosen by button press disappears on refresh and cannot be linked to. The
    query parameter is the address; session state is the cache of it.
"""
from __future__ import annotations

import streamlit as st

SECTIONS = (
    {"key": "overview", "icon": "🏠", "label": "Overview",
     "title": "Match Overview", "sub": "What this video contains"},
    # `owns_title` marks a section whose view renders a pillar with its own heading.
    # Those get a compact breadcrumb here, because printing the same title twice down
    # the page reads as two sections rather than one.
    {"key": "performance", "icon": "📈", "label": "Performance",
     "title": "Performance Analytics", "sub": "Movement, speed and court activity",
     "owns_title": True},
    {"key": "players", "icon": "👤", "label": "Players",
     "title": "Players", "sub": "Every tracked player in this video",
     "owns_title": True},
    {"key": "compare", "icon": "⚔️", "label": "Compare",
     "title": "Player Comparison", "sub": "Measured values, side by side",
     "owns_title": True},
    # The event layers. Added to THIS registry rather than to a second one, so a section
    # cannot exist in the sidebar and not in the router, or the reverse.
    {"key": "strokes", "icon": "🏸", "label": "Strokes",
     "title": "Stroke Analysis", "sub": "Stroke events, and what can be named"},
    {"key": "shots", "icon": "🎯", "label": "Shots",
     "title": "Shot & Serve Classification",
     "sub": "The taxonomy, its states, and what is not declared"},
    {"key": "rallies", "icon": "🔄", "label": "Rallies",
     "title": "Rally Analysis", "sub": "Detected rallies and measured durations"},
    {"key": "story", "icon": "📖", "label": "Match Story",
     "title": "Match Story", "sub": "The analysis in sentences, including the gaps"},
    {"key": "journey", "icon": "📈", "label": "Journey",
     "title": "Player Journey", "sub": "One player through the video"},
    {"key": "training", "icon": "🎯", "label": "Training",
     "title": "Training Suggestions", "sub": "Only where a measurement supports one"},
    {"key": "analytics", "icon": "📊", "label": "Analytics",
     "title": "Match Analytics", "sub": "Charts across the whole match",
     "owns_title": True},
    {"key": "coach", "icon": "🤖", "label": "AI Coach",
     "title": "AI Coach", "sub": "Ask about the current match"},
)

KEYS = tuple(s["key"] for s in SECTIONS)
DEFAULT = KEYS[0]
STATE_KEY = "bd_section"
PARAM = "section"


def section_by_key(key):
    for section in SECTIONS:
        if section["key"] == key:
            return section
    return SECTIONS[0]


def current() -> str:
    """The active section, taken from the URL when it names a real one."""
    asked = None
    try:
        asked = st.query_params.get(PARAM)
    except Exception:                                                     # noqa: BLE001
        asked = None
    if asked in KEYS:
        st.session_state[STATE_KEY] = asked
    # The stored value is validated too, not just the incoming one: a stale or hand-set
    # section would otherwise be handed straight to the view table and raise a KeyError
    # on a screen the reader cannot navigate away from.
    stored = st.session_state.get(STATE_KEY)
    return stored if stored in KEYS else DEFAULT


def go(key: str) -> None:
    """Move to a section and reflect it in the URL."""
    if key not in KEYS:
        return
    st.session_state[STATE_KEY] = key
    try:
        st.query_params[PARAM] = key
    except Exception:                                                     # noqa: BLE001
        pass


def sidebar(active: str, status=None) -> None:
    """The desktop navigation. Hidden by CSS below 861px."""
    with st.sidebar:
        st.markdown(
            "<div style='font-weight:780;font-size:1.05rem;color:var(--ink)'>"
            "🏸 Badminton AI Coach</div>"
            "<div class='bd-dim' style='margin-bottom:14px'>Sports analytics</div>",
            unsafe_allow_html=True)
        for section in SECTIONS:
            on = section["key"] == active
            if st.button(f"{section['icon']}  {section['label']}",
                         key=f"nav_{section['key']}", width="stretch",
                         type="primary" if on else "secondary"):
                go(section["key"])
                st.rerun()
        if status:
            st.markdown("<div style='margin-top:14px'></div>", unsafe_allow_html=True)
            st.markdown(status, unsafe_allow_html=True)


BOTTOM_KEY = "bd_bottomnav"


def bottom(active: str) -> None:
    """
    The mobile navigation, rendered on every screen and revealed by CSS under 861px.

    WHY BUTTONS AND NOT LINKS
        An `<a href="?section=…">` is a full page navigation, and a Streamlit page load
        starts a NEW session. Tapping the bar on a phone would therefore discard the
        loaded analysis and drop the reader back on an empty Overview — the one thing a
        navigation must never do. Buttons rerun the same session instead.

        The keyed container is what the stylesheet pins to the bottom of the viewport;
        `st.container(key=…)` puts `st-key-bd_bottomnav` on the element, so the CSS has
        a real handle and does not have to guess at Streamlit's generated classes.
    """
    with st.container(key=BOTTOM_KEY):
        columns = st.columns(len(SECTIONS))
        for column, section in zip(columns, SECTIONS):
            on = section["key"] == active
            if column.button(f"{section['icon']}\n\n{section['label']}",
                             key=f"bnav_{section['key']}", width="stretch",
                             type="primary" if on else "secondary"):
                go(section["key"])
                st.rerun()


def header(active: str, right_html: str = "") -> None:
    """
    The page header: what you are looking at, and the state of the analysis.

    A section whose view renders its own pillar heading gets a one-line breadcrumb
    instead of a second large title.
    """
    section = section_by_key(active)
    if section.get("owns_title"):
        st.markdown(
            "<div class='bd-head bd-head-compact'>"
            f"<div class='bd-crumb'>{section['icon']} {section['label']}</div>"
            f"<div>{right_html}</div></div>",
            unsafe_allow_html=True)
        return
    st.markdown(
        "<div class='bd-head'><div>"
        f"<h1 class='bd-title'>{section['icon']} {section['title']}</h1>"
        f"<p class='bd-sub'>{section['sub']}</p></div>"
        f"<div>{right_html}</div></div>",
        unsafe_allow_html=True)
