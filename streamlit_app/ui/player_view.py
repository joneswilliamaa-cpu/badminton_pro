"""
The reading layer for players: summary card, player cards, detail view, evidence drawer.

EVIDENCE IS ONE CLICK AWAY, NOT ZERO CLICKS AWAY AND NOT GONE.
    A wall of `ev_dda0dd7edfdc` teaches a reader to skip the whole panel, and a reader who
    skips the panel is not auditing anything - the ids were load-bearing in appearance
    only. So the card shows the measurement and the status, and the drawer beside it shows
    the id, the track, the source frames and the provenance.

    Nothing is removed. `render_value`'s exact figure and every id are still reachable
    from the drawer and in full on the 🔬 Advanced Evidence page.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

import streamlit as st

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import display_service as DS                  # noqa: E402
from streamlit_app.services import evidence_service as EV                 # noqa: E402
from streamlit_app.ui import status_badges as SB                          # noqa: E402
from streamlit_app.services import output_safety as SAFE                # noqa: E402

CARD_CSS = """
<style>
 .pcard{border:1px solid #d8dee4;border-radius:12px;padding:14px 16px;margin-bottom:10px;
        background:var(--background-color)}
 .pcard h4{margin:0 0 2px 0;font-size:1.05rem}
 .pcard .trk{color:#57606a;font-size:.78rem;font-family:ui-monospace,monospace}
 .pgrid{display:grid;grid-template-columns:repeat(auto-fit,minmax(108px,1fr));gap:10px;
        margin-top:12px}
 .pm .k{color:#57606a;font-size:.72rem;text-transform:uppercase;letter-spacing:.03em}
 .pm .v{font-size:1.18rem;font-weight:600;font-variant-numeric:tabular-nums;
        line-height:1.3}
 .pm .v.na{font-size:.8rem;font-weight:600;color:#57606a}
 .hero{border:1px solid #d8dee4;border-left:4px solid #1a7f37;border-radius:12px;
       padding:14px 18px;margin-bottom:14px}
 .hero .cap{color:#57606a;font-size:.72rem;text-transform:uppercase;
            letter-spacing:.04em}
 .hero .big{font-size:1.5rem;font-weight:700;line-height:1.25}
</style>
"""

# The four figures a coach reads first. Everything else lives in the detail view.
CARD_FACE: Sequence[Any] = (
    ("movement_distance", "Movement"),
    ("average_speed", "Avg Speed"),
    ("court_coverage", "Coverage"),
    ("visibility", "Visibility"),
)


def css() -> None:
    st.markdown(SB.CSS + CARD_CSS, unsafe_allow_html=True)


# ============================================================ summary
def summary_card(summary: Dict[str, Any]) -> None:
    """
    The headline: how many tracks, and who recorded the highest measured values.

    Every superlative is worded HIGHEST MEASURED. "Best player" would be a judgement, and
    the same track can top a metric because the tracker fragmented and re-acquired it.
    """
    st.markdown(
        f"<div class='hero'><div class='cap'>Player Performance</div>"
        f"<div class='big'>{SAFE.text(summary.get('tracks', 0))} players tracked</div></div>",
        unsafe_allow_html=True)
    cols = st.columns(max(1, len(summary.get("leaders") or [])))
    for col, lead in zip(cols, summary.get("leaders") or []):
        col.markdown(f"<div class='cap' style='color:#57606a;font-size:.72rem;"
                     f"text-transform:uppercase'>{SAFE.text(lead['label'])}</div>",
                     unsafe_allow_html=True)
        if lead.get("player") is None:
            col.markdown(SB.badge(lead.get("status")), unsafe_allow_html=True)
            col.caption(lead.get("note", ""))
        else:
            col.markdown(f"**{lead['player']}** — {lead['display']}")
            col.markdown(SB.badge(lead.get("status")), unsafe_allow_html=True)
    st.caption(summary.get("wording_rule", ""))


# ============================================================ cards
def player_card(bundle: Dict[str, Any], key_prefix: str = "",
                on_details: bool = True) -> bool:
    """
    One player as a card. Four headline figures, no evidence ids on the face.

    Returns whether the reader pressed View Details, so the page decides what a detail
    view looks like and this module only reports the click.
    """
    name = bundle.get("name") or {}
    cells = bundle.get("cells") or {}
    tiles = []
    for key, label in CARD_FACE:
        c = cells.get(key)
        showable = DS.is_showable(c)
        value = DS.display_value(c)
        glyph = EV.status_meta((c or {}).get("evidence_status"))[0]
        status = (c or {}).get("evidence_status") or "NOT_MEASURED"
        tiles.append(
            f"<div class='pm'><div class='k'>{SAFE.text(label)}</div>"
            f"<div class='v{'' if showable else ' na'}'>{SAFE.text(value)}</div>"
            f"<div class='k'>{SAFE.text(glyph)} {SAFE.text(status)}</div></div>")
    st.markdown(
        f"<div class='pcard'><h4>{SAFE.text(name.get('display'))}</h4>"
        f"<div class='trk'>{SAFE.text(name.get('track_id'))}</div>"
        f"<div class='pgrid'>{''.join(tiles)}</div></div>",
        unsafe_allow_html=True)
    if on_details:
        return st.button("View Details", key=f"{key_prefix}details_{bundle['player_id']}",
                         width="stretch")
    return False


def card_grid(bundles: Sequence[Dict[str, Any]], per_row: int = 3,
              key_prefix: str = "") -> Optional[str]:
    """A row of player cards. Returns the player_id whose details were requested."""
    clicked = None
    for i in range(0, len(bundles), per_row):
        chunk = bundles[i:i + per_row]
        cols = st.columns(len(chunk))
        for col, b in zip(cols, chunk):
            with col:
                if player_card(b, key_prefix=key_prefix):
                    clicked = b["player_id"]
    return clicked


# ============================================================ detail
def detail_view(bundle: Dict[str, Any],
                identity_record: Optional[Dict[str, Any]] = None,
                key_prefix: str = "") -> None:
    """
    One player in full: identity, tracking, movement, court, pose, availability,
    appearance. Each metric with its human value, unit, status and an evidence drawer.
    """
    name = bundle.get("name") or {}
    st.markdown(f"### {SAFE.text(SAFE.md(name.get('display')))} "
                f"<span class='muted'>{SAFE.text(name.get('track_id'))}</span>",
                unsafe_allow_html=True)
    if name.get("source") == "TRACK_ID":
        st.caption(name.get("why_not_a_player_number")
                   or "No jersey number was read for this track, so it is named by its "
                      "track id. 'Player 2' would be a claim about a person.")

    for section in DS.detail_sections(bundle):
        if section["key"] == "identity":
            _identity_section(bundle, identity_record)
            continue
        if section["key"] == "appearance":
            _appearance_section(identity_record)
            continue
        if not section["cells"]:
            continue
        st.markdown(f"#### {section['title']}")
        if section["showable"] == 0:
            st.info(DS.empty_state(
                (section["cells"][0] or {}).get("evidence_status")))
        for c in section["cells"]:
            metric_row(c, key_prefix=f"{key_prefix}{section['key']}_")
    quality_note(bundle)


def metric_row(cell: Dict[str, Any], key_prefix: str = "") -> None:
    """One metric: name, human value, status badge, and an evidence drawer beside it."""
    c1, c2, c3 = st.columns([3, 2, 3])
    c1.markdown(f"**{cell.get('label') or cell.get('metric_name')}**")
    c2.markdown(f"<span class='cell'>{SAFE.text(DS.display_value(cell))}</span>",
                unsafe_allow_html=True)
    c3.markdown(SB.badge(cell.get("evidence_status")), unsafe_allow_html=True)
    if not DS.is_showable(cell):
        c1.caption(DS.empty_state(cell.get("evidence_status")))
    evidence_drawer(cell, key_prefix=key_prefix)


def evidence_drawer(cell: Dict[str, Any], key_prefix: str = "") -> None:
    """
    The audit trail for one metric, folded away until asked for.

    Everything the old inline dump showed is here - id, track, frames, status, source,
    provenance, and the exact unrounded value - so drilling down loses nothing.
    """
    label = cell.get("label") or cell.get("metric_name")
    with st.expander(f"🔎 Evidence — {label}", expanded=False):
        prov = cell.get("provenance") or {}
        rows = [
            ("Evidence ID", f"`{cell.get('evidence_id')}`"),
            ("Metric", cell.get("metric_name")),
            ("Exact value", f"`{DS.exact_value(cell)}`"),
            ("Unit", cell.get("unit") or "—"),
            ("Status", f"{EV.status_meta(cell.get('evidence_status'))[0]} "
                       f"{cell.get('evidence_status')}"),
            ("Track", cell.get("source_track") or cell.get("track_id") or "—"),
            ("Source frames", cell.get("source_frames")
             or cell.get("source_frame_range") or "—"),
            ("Source", prov.get("component") or cell.get("source") or "—"),
            ("Validated", str(prov.get("validated", False))),
        ]
        for k, v in rows:
            a, b = st.columns([1, 2])
            a.caption(k)
            b.markdown(str(v))
        st.caption(EV.status_meta(cell.get("evidence_status"))[2])


def quality_note(bundle: Dict[str, Any]) -> None:
    """The impossible-speed artefact, shown rather than filtered."""
    over = bundle.get("impossible_speed_samples")
    if not over:
        return
    peak = (bundle.get("cells") or {}).get("maximum_speed") or {}
    st.warning(
        f"**{over} speed sample(s) exceed the 12.42 m/s human sprint record**"
        + (f" (peak {DS.display_value(peak)})." if DS.is_showable(peak) else ".")
        + " These are tracking or homography artefacts, not athletic performance. They "
          "are shown rather than filtered, because a filter chosen to remove a known bad "
          "case is fitted to it.")


# ============================================================ identity
def _identity_section(bundle: Dict[str, Any],
                      record: Optional[Dict[str, Any]]) -> None:
    st.markdown("#### Identity")
    name = bundle.get("name") or {}
    c1, c2 = st.columns([2, 3])
    c1.markdown(f"**Name** {name.get('display')}")
    c2.caption(f"resolved from {name.get('source')}")
    if not record:
        st.info("Not available from the current pipeline. The identity and appearance "
                "subsystem is disabled by default and must be enabled for a run.")
        return
    status = record.get("identity_status")
    st.markdown(SB.badge(status), unsafe_allow_html=True)
    if str(status).upper() == "AMBIGUOUS":
        st.caption("IDENTITY_AMBIGUOUS — the footage does not settle which person this "
                   "track is. No name or number is invented to fill the gap.")


def _appearance_section(record: Optional[Dict[str, Any]]) -> None:
    """
    Jersey number and garment colours, each with its OWN status.

    A confident shirt colour says nothing about the shoe colour, so the four are never
    given a single shared status.
    """
    st.markdown("#### Appearance")
    if not record:
        st.info("Not available from the current pipeline.")
        return
    attrs = record.get("attributes") or {}
    cols = st.columns(4)
    for col, key, label in zip(cols,
                               ("jersey_number", "shirt_color", "shorts_color",
                                "shoe_color"),
                               ("Jersey Number", "Shirt", "Shorts", "Shoes")):
        a = attrs.get(key) or {}
        status = a.get("status") or "UNAVAILABLE"
        value = (EV.render_value(a.get("value"), status)
                 if a else "UNAVAILABLE")
        col.markdown(f"<div class='pm'><div class='k'>{SAFE.text(label)}</div>"
                     f"<div class='v{'' if status in EV.VALUE_BEARING else ' na'}'>"
                     f"{SAFE.text(value)}</div></div>", unsafe_allow_html=True)
        col.markdown(SB.badge(status), unsafe_allow_html=True)
        if a.get("candidates"):
            col.caption(f"candidates: {a['candidates']}")


# ============================================================ comparison
def comparison_view(comparison: Dict[str, Any]) -> None:
    """
    Two players side by side. States what was measured and which was greater, never who
    is better - there is no verdict field and no code path that could fill one.
    """
    st.caption(comparison.get("verdict_reason", ""))
    for r in comparison.get("rows", []):
        a, b = r.get("a") or {}, r.get("b") or {}
        c = st.columns([3, 2, 2, 3])
        c[0].markdown(f"**{r['metric']}**")
        c[1].markdown(DS.display_value(a))
        c[2].markdown(DS.display_value(b))
        if r["comparison"] == "COMPARABLE":
            c[3].caption(r.get("statement", ""))
        else:
            c[3].markdown(SB.badge(r["comparison"]), unsafe_allow_html=True)
            c[3].caption(r.get("reason", ""))
    st.info(f"Verdict: **{comparison.get('verdict')}** — "
            + comparison.get("verdict_reason", ""))
