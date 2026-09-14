"""
Public display labels built from appearance, falling back to the track.

A LABEL IS ONLY USED WHEN IT IDENTIFIES ONE TRACK
    "Player in Black Shirt" is useless - worse than useless - when two tracks wore black,
    because it reads as a unique reference and is not one. So a colour label is issued
    only when that colour is unique among the tracks in this video; otherwise the track
    id is the label, which is always unique and never overclaims.

AMBIGUOUS AND UNAVAILABLE BOTH FALL BACK TO THE TRACK
    Not to "Player in Unknown Shirt", which invents a description, and not to a blank,
    which reads as a missing player.
"""
from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services.identity_mapping import track_identity_models as TIM  # noqa: E402
from streamlit_app.services.player_reference import reference_models as RM        # noqa: E402

SERVICE_VERSION = "appearance_label/1"

GARMENT_WORDS = {"shirt_color": "Shirt", "shorts_color": "Shorts",
                 "shoe_color": "Shoes"}


def _titled(colour: str) -> str:
    return str(colour).capitalize()


def label_for(mapping: Optional[Dict[str, Any]],
              unique_colors: Optional[Dict[str, int]] = None,
              attribute: str = "shirt_color") -> Dict[str, Any]:
    """
    The display label for one track, and why that label was chosen.

    `unique_colors` is a tally of how many tracks in THIS video wear each colour. Without
    it the label falls back to the track id, because uniqueness cannot be assumed and a
    non-unique colour label is a false reference.
    """
    if not mapping:
        return {"label": "Unknown track", "source": "NONE", "glyph": "",
                "track_label": "Unknown track",
                "why": "no mapping record was supplied."}

    track_label = TIM.display_name(mapping.get("track_id"))
    attr = (mapping.get("attributes") or {}).get(attribute) or {}
    colour = attr.get("value") if attr.get("available") else None

    if not colour:
        return {"label": track_label, "source": "TRACK_ID", "glyph": "",
                "track_label": track_label, "color": None,
                "status": attr.get("status"),
                "why": (f"the {GARMENT_WORDS.get(attribute, 'garment').lower()} colour "
                        f"is {attr.get('status')}, so the track id is used instead of an "
                        f"invented description.")}

    count = (unique_colors or {}).get(str(colour).upper())
    if count is None or count > 1:
        return {"label": track_label, "source": "TRACK_ID", "glyph": "",
                "track_label": track_label, "color": colour,
                "status": attr.get("status"),
                "why": ((f"{count} tracks in this video have a {colour} "
                         f"{GARMENT_WORDS.get(attribute, '').lower()}, so the colour does "
                         f"not identify one of them.") if count
                        else ("colour uniqueness was not established, so the track id is "
                              "used."))}

    garment = GARMENT_WORDS.get(attribute, "Shirt")
    return {
        "label": f"Player in {_titled(colour)} {garment}",
        "combined": (f"{RM.COLOR_GLYPHS.get(str(colour).upper(), '')} "
                     f"{_titled(colour)} {garment} — {track_label}").strip(),
        "source": "APPEARANCE",
        "glyph": RM.COLOR_GLYPHS.get(str(colour).upper(), ""),
        "color": colour,
        "attribute": attribute,
        "status": attr.get("status"),
        "track_label": track_label,
        "evidence_ids": attr.get("evidence_ids") or [],
        "why": f"exactly one track in this video has a {colour} {garment.lower()}.",
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }


def color_tally(mappings: Sequence[Dict[str, Any]],
                attribute: str = "shirt_color") -> Dict[str, int]:
    """How many tracks in this video wear each measured colour."""
    tally: Dict[str, int] = {}
    for m in mappings or []:
        attr = (m.get("attributes") or {}).get(attribute) or {}
        if attr.get("available") and attr.get("value"):
            key = str(attr["value"]).upper()
            tally[key] = tally.get(key, 0) + 1
    return tally


def labels_for(mappings: Sequence[Dict[str, Any]],
               attribute: str = "shirt_color") -> Dict[str, Dict[str, Any]]:
    """Labels for every mapped track, keyed by scoped player key."""
    tally = color_tally(mappings, attribute)
    return {m["player_key"]: label_for(m, tally, attribute) for m in mappings or []}


def label_index(analysis: Optional[Dict[str, Any]],
                records: Optional[Sequence[dict]] = None,
                attribute: str = "shirt_color") -> Dict[str, Any]:
    """
    Track id -> label, for the chart and selector layers.

    Keyed by BARE track id on purpose: the caller has already scoped the analysis, and
    every mapping in the index came from it. The index itself is never shared between
    videos - it is rebuilt per analysis.
    """
    from streamlit_app.services.identity_mapping import identity_mapping_service as IM
    mapped = IM.mapping(analysis, records)
    labels = labels_for(mapped["players"], attribute)
    by_track: Dict[str, Dict[str, Any]] = {}
    for m in mapped["players"]:
        by_track[str(m["track_id"])] = labels[m["player_key"]]
        by_track[f"track_{m['track_id']}"] = labels[m["player_key"]]
    return {
        "service_version": SERVICE_VERSION,
        "by_track": by_track,
        "by_key": labels,
        "tally": color_tally(mapped["players"], attribute),
        "appearance_available": bool(mapped["players"]),
        "rejected_count": mapped["rejected_count"],
        "video_scoped": True,
        "not_identity": RM.APPEARANCE_IS_NOT_IDENTITY,
    }


def chart_label(track_id: Optional[str], index: Optional[Dict[str, Any]] = None) -> str:
    """
    One chart-axis label. Falls back to the track id, never to a blank or a guess.

    Charts are the surface where a wrong label is least likely to be questioned: the bar
    is the evidence and the name beside it is read as fact.
    """
    fallback = TIM.display_name(track_id)
    if not index:
        return fallback
    found = (index.get("by_track") or {}).get(str(track_id))
    if not found:
        return fallback
    return found.get("combined") or found.get("label") or fallback


def relabel_series(series: Dict[str, Any], index: Optional[Dict[str, Any]],
                   bundles: Optional[Sequence[Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
    """
    A chart series with appearance labels on the axis, and nothing else changed.

    Returns a COPY. Values, units, statuses, evidence ids, exclusions and ordering are
    all carried through untouched - only the name beside each bar differs. A relabelling
    that also reordered or refiltered would be an analytics change wearing a display
    change's clothes.
    """
    if not index or not series.get("points"):
        return series

    by_display: Dict[str, str] = {}
    for b in bundles or []:
        name = (b.get("name") or {}).get("display")
        track = (b.get("name") or {}).get("track_id")
        if name and track:
            by_display[name] = str(track)

    out = dict(series)
    points = []
    for point in series["points"]:
        track = by_display.get(point.get("player"))
        label = chart_label(track, index) if track else None
        points.append({**point,
                       "player": label or point.get("player"),
                       "original_player": point.get("player"),
                       "track_id": track})
    out["points"] = points
    out["relabelled"] = True
    out["relabel_note"] = ("axis labels only. Values, units, statuses, evidence ids and "
                           "ordering are unchanged.")
    excluded = []
    for e in series.get("excluded") or []:
        track = by_display.get(e.get("player"))
        excluded.append({**e, "player": (chart_label(track, index) if track
                                         else e.get("player"))})
    out["excluded"] = excluded
    return out
