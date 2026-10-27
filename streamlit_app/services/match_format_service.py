"""
Match format, and what may therefore be said about a number.

THE ONE RULE
    A statistic is only a PERSON's statistic when exactly one person produced it. On
    doubles two people share a court half, and `PLAYER_01` is that half - so
    "PLAYER_01: 12 strokes" on doubles footage is two people's work presented as one
    person's. This module decides, once, which vocabulary a page may use.

WHY THE HALVES ARE "FAR" AND "NEAR" AND NOT "LEFT" AND "RIGHT"
    The brief's examples say LEFT HALF and RIGHT HALF. This pipeline does not measure
    left and right: `contact_stroke_service._player_ref` assigns a side from `cy` against
    `court.net_y`, which is TOP versus BOTTOM of the frame - the far and near halves as
    the camera sees them. Printing "LEFT HALF" over a number derived from the top half
    would be a spatial claim nothing here measured, which is the same class of error as
    printing "Player 1" over a half total. The halves are therefore named FAR and NEAR,
    and each carries the raw `top`/`bottom` token it came from.

FAIL CLOSED ON UNKNOWN
    A format that could not be determined is treated exactly like doubles. The two
    mistakes are not symmetric: withholding a per-person breakdown that was available
    costs a reader some detail, and inventing one that was not costs them the truth.
"""
from __future__ import annotations

import re

import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "match_format_service/1"

SINGLES = "SINGLES"
DOUBLES = "DOUBLES"
UNKNOWN_FORMAT = "UNKNOWN_FORMAT"
FORMATS = (SINGLES, DOUBLES, UNKNOWN_FORMAT)

# ------------------------------------------------------------------ provenance
# What one row of a table is a total OVER. Carried on every statistic so a consumer
# never infers the unit from the column heading.
PERSON = "PERSON"
COURT_HALF = "COURT_HALF"
TEAM = "TEAM"
MATCH = "MATCH"
AGGREGATION_LEVELS = (PERSON, COURT_HALF, TEAM, MATCH)

# ------------------------------------------------------------------ the warning
# Verbatim from the brief. Shown ONCE per page, never per row.
DOUBLES_WARNING_HEADING = "⚠️ DOUBLES ANALYSIS LIMITATION"
DOUBLES_WARNING_BODY = (
    "These are per-half totals, not per-person. Two players share each half, and the "
    "current models were validated on singles footage. Individual player attribution on "
    "doubles footage is not validated.")

UNKNOWN_WARNING_HEADING = "⚠️ MATCH FORMAT NOT DETERMINED"
UNKNOWN_WARNING_BODY = (
    "The number of players on court could not be established from this footage, so it "
    "cannot be confirmed that one person occupies each half. These are reported as "
    "per-half totals, not per-person, until the format is known."
    )

# The half labels, keyed by the side token the association layer actually produces.
HALF_LABEL = {"top": "FAR HALF", "bottom": "NEAR HALF"}
# and the player reference each side produces in the canonical events
PLAYER_REF_SIDE = {"PLAYER_01": "top", "PLAYER_02": "bottom"}

NOT_VALIDATED_NOTE = (
    "Individual tracks detected — person-level statistics not validated.")


def _discipline(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    return (result or {}).get("discipline") or {}


def format_of(result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    The match format for one analysis, and everything a page needs to present it.

    Reads the EXISTING `contact_stroke_service.discipline` measurement rather than
    counting players again. A second counter would eventually disagree with the first,
    and this one is already driven from in-court pose geometry per frame.
    """
    found = _discipline(result)
    state = found.get("state")

    if state == "DOUBLES":
        fmt = DOUBLES
    elif state == "SINGLES":
        fmt = SINGLES
    else:
        # Covers DISCIPLINE_UNKNOWN, a missing block, and an analysis whose discipline
        # was never measured. All of them mean the same thing here: not established.
        fmt = UNKNOWN_FORMAT

    person_level = fmt == SINGLES
    return {
        "format": fmt,
        "aggregation_level": PERSON if person_level else COURT_HALF,
        "person_level_valid": person_level,
        "warning_heading": (None if person_level else
                            DOUBLES_WARNING_HEADING if fmt == DOUBLES
                            else UNKNOWN_WARNING_HEADING),
        "warning_body": (None if person_level else
                         DOUBLES_WARNING_BODY if fmt == DOUBLES
                         else UNKNOWN_WARNING_BODY),
        "section_title": ("Player performance" if person_level
                          else "Doubles court-half performance" if fmt == DOUBLES
                          else "Court-half performance (format not determined)"),
        "row_noun": "player" if person_level else "court half",
        # The table column heading. Chosen here rather than written as "Player / half"
        # in the view, for two reasons: the heading should say what the column actually
        # holds for THIS video rather than list both possibilities, and the view's own
        # guard bans the substring " / " as arithmetic - it cannot tell a division from
        # a separator, and it is right not to guess.
        "column_header": "Player" if person_level else "Court half",
        "measured": {
            "state": state,
            "doubles_share": found.get("doubles_share"),
            "singles_share": found.get("singles_share"),
            "resolvable_frames": found.get("resolvable_frames"),
            "detail": found.get("detail"),
        },
        "models_validated_on": SINGLES,
        "service_version": SERVICE_VERSION,
    }


def label_for(player_ref: Optional[str], fmt: Dict[str, Any]) -> str:
    """
    What to call one row.

    In singles the existing court-side reference is kept verbatim - it is already a
    side-derived label and the brief asks for the existing terminology. Otherwise the
    same reference names a HALF and is rendered as one.
    """
    if not player_ref:
        return "Not attributed"
    if fmt.get("person_level_valid"):
        return str(player_ref)
    # A PERSISTENT PLAYER ("Player 3") was resolved per person by the identity layer, so it
    # is a person in doubles too - unlike PLAYER_01/02, which name a court half.
    if re.fullmatch(r"Player \d+", str(player_ref)):
        return str(player_ref)
    side = PLAYER_REF_SIDE.get(str(player_ref))
    if side:
        return "%s (%s)" % (HALF_LABEL[side], side)
    # A TRACK_n reference on doubles is a track, not a person and not a half.
    return "%s (track, not a person)" % player_ref


def half_key(player_ref: Optional[str]) -> Optional[str]:
    """The export key for a half: `far_half` / `near_half`, from the side token."""
    side = PLAYER_REF_SIDE.get(str(player_ref or ""))
    if side is None:
        return None
    return "far_half" if side == "top" else "near_half"


def describe_rows(rows: List[Dict[str, Any]], fmt: Dict[str, Any],
                  ref_key: str = "player_id") -> List[Dict[str, Any]]:
    """
    Re-label a list of per-reference rows for the format, adding the aggregation level.

    The NUMBERS ARE NOT TOUCHED. Doubles changes what a row is called and what the row
    claims to be a total over; it does not change what was counted. Merging or splitting
    the counts here would be inventing an attribution the models do not support.
    """
    out = []
    for row in rows or []:
        copy = dict(row)
        copy["display_label"] = label_for(row.get(ref_key), fmt)
        copy["aggregation_level"] = fmt["aggregation_level"]
        copy["is_person"] = bool(fmt.get("person_level_valid"))
        out.append(copy)
    return out


def export_block(result: Optional[Dict[str, Any]],
                 per_reference: List[Dict[str, Any]],
                 ref_key: str = "player_id") -> Dict[str, Any]:
    """
    The format header every export carries, plus the per-half blocks on doubles.

    `match_format` and `aggregation_level` are always present, so a consumer reading a
    file in isolation cannot mistake a half total for a person total. On singles the
    per-reference rows keep their own key; on doubles they are keyed `far_half` /
    `near_half` and NEVER `player_1` / `player_2`.
    """
    fmt = format_of(result)
    block: Dict[str, Any] = {
        "match_format": fmt["format"].lower(),
        "aggregation_level": fmt["aggregation_level"].lower(),
        "models_validated_on": SINGLES.lower(),
        "person_level_validated": bool(fmt["person_level_valid"]),
        "format_measurement": fmt["measured"],
    }
    if not fmt["person_level_valid"]:
        block["aggregation_note"] = fmt["warning_body"]
    for row in per_reference or []:
        reference = row.get(ref_key)
        if fmt["person_level_valid"]:
            key = str(reference or "unattributed").lower()
        else:
            key = half_key(reference) or ("track_%s" % reference).lower()
        block[key] = dict(row, aggregation_level=fmt["aggregation_level"])
    return block
