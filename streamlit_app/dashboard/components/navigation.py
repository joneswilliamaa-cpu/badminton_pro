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

# THE PRODUCTION NAVIGATION IS A SUBSET OF THIS REGISTRY, NOT THE WHOLE OF IT.
#
# `production: True` rows are the ones a user sees. The rest are retained research and
# development screens: they still route, still answer a `?section=` deep link and are
# still exercised by tests, but they are not offered in the sidebar or the mobile bar.
#
# They are kept rather than deleted because several tests walk `KEYS` and assert every
# key resolves to a view, the AI Coach navigates by key, and the research workflow reaches
# them directly. Deleting the rows would break routing; hiding them is what was asked for.
SECTIONS = (
    # ---------------------------------------------------------------- production
    {"key": "overview", "icon": "🏠", "label": "Overview",
     "title": "Match Overview", "sub": "What this video contains",
     "production": True},
    {"key": "shots", "icon": "🎥", "label": "Video Analysis",
     "title": "Video Analysis",
     "sub": "Upload a match and run the analysis",
     "production": True},
    {"key": "events", "icon": "🎯", "label": "Contact & Stroke",
     "title": "Contact & Stroke Analysis",
     "sub": "Detected contacts, classified strokes, rallies and player analytics",
     "production": True},
    {"key": "rallies", "icon": "🏸", "label": "Rallies",
     "title": "Rally Analysis",
     "sub": "Rallies, their durations and their stroke sequences",
     "production": True},
    {"key": "players", "icon": "👤", "label": "Players",
     "title": "Players", "sub": "Every tracked player in this video",
     "owns_title": True, "production": True},
    {"key": "performance", "icon": "📊", "label": "Performance",
     "title": "Performance Analytics",
     "sub": "Strokes, rallies, movement and court activity",
     "owns_title": True, "production": True},
    # COURTSIDE-style match pages (2026-11-04): data from match_visuals_service and the
    # scoreboard OCR (src/scoreboard); see reports/COURTSIDE_OCR_VISUALIZATION.md.
    {"key": "points", "icon": "🏆", "label": "Points",
     "title": "Points", "sub": "The score, rally winners and runs, read from the scoreboard",
     "production": True},
    {"key": "court", "icon": "🗺", "label": "Court",
     "title": "Court", "sub": "Where each player stood: heat, coverage and distance",
     "production": True},
    {"key": "patterns", "icon": "🧩", "label": "Patterns",
     "title": "Patterns", "sub": "Stroke responses, openings and mix (model output)",
     "production": True},
    {"key": "film", "icon": "🎬", "label": "Film Room",
     "title": "Film Room", "sub": "Each rally: video, 2D replay, shot timeline and AI overlay",
     "production": True},
    {"key": "lab", "icon": "🧪", "label": "AI Lab",
     "title": "AI Lab", "sub": "Pipeline stages and the scoreboard OCR workspace",
     "production": True},
    {"key": "reports", "icon": "📄", "label": "Reports",
     "title": "Reports", "sub": "Download the analysis as PDF, JSON or CSV",
     "production": True},
    {"key": "coach", "icon": "🤖", "label": "AI Coach",
     "title": "AI Coach", "sub": "Ask about the current match",
     "production": True},
    # Optional by the brief, kept because it renders cleanly with and without an
    # analysis loaded - which is the test the brief set for it.
    {"key": "compare", "icon": "⚖️", "label": "Compare",
     "title": "Player Comparison", "sub": "Measured values, side by side",
     "owns_title": True, "production": True},

    # ---------------------------------------------- retained, not in the navigation
    # Research and development screens. Reachable by `?section=<key>` and by tests;
    # absent from the sidebar and the mobile bar.
    {"key": "strokes", "icon": "🏸", "label": "Taxonomy",
     "title": "Stroke Taxonomy", "sub": "Stroke categories, and what can be named",
     "production": False},
    {"key": "story", "icon": "📖", "label": "Match Story",
     "title": "Match Story", "sub": "The analysis in sentences, including the gaps",
     "production": False},
    {"key": "journey", "icon": "📈", "label": "Journey",
     "title": "Player Journey", "sub": "One player through the video",
     "production": False},
    {"key": "training", "icon": "🎯", "label": "Training",
     "title": "Training Suggestions", "sub": "Only where a measurement supports one",
     "production": False},
    {"key": "stroke_classification", "icon": "🏸", "label": "Classifier",
     "title": "Research Classifier Validation",
     "sub": "Held-out testing only; not the video workflow",
     "owns_title": True, "production": False},
    {"key": "stroke_analyst", "icon": "🧪", "label": "Analyst",
     "title": "Stroke Analyst Workspace",
     "sub": "Confidence, corrections, rallies; research analytics only",
     "owns_title": True, "production": False},
    {"key": "analytics", "icon": "📊", "label": "Analytics",
     "title": "Match Analytics", "sub": "Charts across the whole match",
     "owns_title": True, "production": False},
    # The persistent identity manager's human-assisted fallback. Not in the navigation while
    # `persistent` is not the production identity mode; reachable by `?section=identity`.
    {"key": "identity", "icon": "🧩", "label": "Identity review",
     "title": "Identity Review", "sub": "The AI asks when it is not sure who a player is",
     "production": False},
    # Hybrid identity (config/hybrid_identity.yaml). Not in the navigation; reachable by
    # `?section=whoami`, and it asks nothing unless rollout is `hybrid`.
    {"key": "whoami", "icon": "🙋", "label": "Help us identify you",
     "title": "Help Us Identify You", "sub": "One question, only when we are not sure",
     "production": False},
    # Engineering diagnostics of identity decisions (multi-cue evidence). Not in the
    # navigation; reachable by `?section=identity_diagnostics`; read-only.
    {"key": "identity_diagnostics", "icon": "🔎", "label": "Identity diagnostics",
     "title": "Identity Diagnostics", "sub": "Why identities were linked, or withheld",
     "production": False},

    # ------------------------------------------------- legal footer, not in the bars
    # About & Legal Information (2026-11-10). Not a research screen: it is reached from the
    # footer link under every page (`footer_link`) rather than from the sidebar or the
    # mobile bar, whose production lists are pinned by tests.
    {"key": "about", "icon": "ℹ️", "label": "About & legal",
     "title": "About & Legal Information",
     "sub": "Software ownership, licences and acknowledgements",
     "production": False, "footer": True},
)

# What the sidebar and the mobile bar render. Everything else still routes.
PRODUCTION_SECTIONS = tuple(s for s in SECTIONS if s.get("production"))
PRODUCTION_KEYS = tuple(s["key"] for s in PRODUCTION_SECTIONS)
HIDDEN_KEYS = tuple(s["key"] for s in SECTIONS if not s.get("production"))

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
        for section in PRODUCTION_SECTIONS:
            on = section["key"] == active
            if st.button(f"{section['icon']}  {section['label']}",
                         key=f"nav_{section['key']}", width="stretch",
                         type="primary" if on else "secondary"):
                go(section["key"])
                st.rerun()
        if status:
            st.markdown("<div style='margin-top:14px'></div>", unsafe_allow_html=True)
            st.markdown(status, unsafe_allow_html=True)


FOOTER_SECTIONS = tuple(s for s in SECTIONS if s.get("footer"))


def footer_link(active: str) -> None:
    """The legal footer link under every page (desktop and mobile alike)."""
    for section in FOOTER_SECTIONS:
        if section["key"] == active:
            continue
        if st.button(f"{section['icon']} {section['label']}",
                     key=f"bd_footer_{section['key']}", type="tertiary"):
            go(section["key"])
            st.rerun()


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
        columns = st.columns(len(PRODUCTION_SECTIONS))
        for column, section in zip(columns, PRODUCTION_SECTIONS):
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
