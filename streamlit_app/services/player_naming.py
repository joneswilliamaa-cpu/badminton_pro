"""
One way to write a player reference, and one rule for when two references are the same.

THE DEFECT THIS ADDRESSES (O15)
    The dashboard shows "Player 1" and "PLAYER_01". They look like the same player written
    two ways. They are not: they come from two identifier SPACES.

        SLOT        "Player 1", "S1", "near"      a canonical player slot from the identity
                                                   layer (singles: near / far; doubles: four)
        COURT_HALF  "PLAYER_01", "PLAYER_02"      the court half a contact was attributed to
                                                   (PLAYER_01 is the far half)
        TRACK       "T7", "track 7"               a raw tracker id
        PERSISTENT  "P003"                         a persistent identity

WHAT THIS MODULE GUARANTEES
    * Inside one space, formatting never makes a new player: "player 1", "Player  01",
      "PLAYER 1" and "P1" (slot shorthand) are one identity.
    * Across spaces, two references are NEVER the same identity, however alike they look.
      `same_player("Player 1", "PLAYER_01")` is False. Linking a slot to a court half is a
      claim about who stood where, and only `link_half_to_slot` makes it, from the stored
      slot layout, for singles, and only while the layout says so.
    * A display name is presentation. It never determines identity, changing it never
      changes the id, and it is always untrusted text (encode it with output_safety).
    * Nothing here rewrites a stored analysis. Old records keep the ids they were written
      with; `parse` reads them.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

SLOT, COURT_HALF, TRACK, PERSISTENT, UNKNOWN = "SLOT", "COURT_HALF", "TRACK", "PERSISTENT", \
    "UNKNOWN"

# PLAYER_01 is the far half in this project's court frame (contact_stroke_service).
HALF_OF = {1: "far", 2: "near"}
SLOT_NAMES = {"near": 1, "far": 2, "near2": 3, "far2": 4}
SLOT_HALF = {1: "near", 2: "far", 3: "near", 4: "far"}

_COURT_HALF = re.compile(r"^PLAYER_0*(\d+)$")                 # exact stored form only
_SLOT_WORD = re.compile(r"^player\s*0*(\d+)$", re.I)
_SLOT_SHORT = re.compile(r"^[sp]\s*0*(\d+)$", re.I)
_TRACK = re.compile(r"^(?:t|track)\s*[_#]?\s*0*(\d+)$", re.I)
_PERSISTENT = re.compile(r"^p0*(\d{3,})$", re.I)


@dataclass(frozen=True)
class PlayerRef:
    space: str
    number: Optional[int]
    player_id: str                 # stable, space-qualified: "slot:1", "court_half:1"
    canonical_label: str           # how this module writes it
    team_id: Optional[str] = None
    slot_id: Optional[str] = None
    identity_confidence: Optional[float] = None

    @property
    def known(self) -> bool:
        return self.space != UNKNOWN


def _clean(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def parse(reference: Any) -> PlayerRef:
    """
    Read a stored or typed reference into its space and number.

    `PLAYER_01` is matched in its exact stored spelling (capitals and underscore). Anything
    else that reads as "player N" is a SLOT. That asymmetry is deliberate: the stored
    court-half id is machine-written and never retyped by a person.
    """
    text = _clean(reference)
    if not text:
        return PlayerRef(UNKNOWN, None, "unknown:", "Not attributed")
    match = _COURT_HALF.match(text)
    if match:
        number = int(match.group(1))
        return PlayerRef(COURT_HALF, number, "court_half:%d" % number, "PLAYER_%02d" % number,
                         team_id=HALF_OF.get(number))
    match = _PERSISTENT.match(text)
    if match:
        number = int(match.group(1))
        return PlayerRef(PERSISTENT, number, "persistent:%d" % number, "P%03d" % number)
    lowered = text.lower()
    if lowered in SLOT_NAMES:
        number = SLOT_NAMES[lowered]
        return PlayerRef(SLOT, number, "slot:%d" % number, "Player %d" % number,
                         team_id=SLOT_HALF[number], slot_id="S%d" % number)
    match = _SLOT_WORD.match(text.replace("_", " ")) or _SLOT_SHORT.match(text)
    if match:
        number = int(match.group(1))
        return PlayerRef(SLOT, number, "slot:%d" % number, "Player %d" % number,
                         team_id=SLOT_HALF.get(number), slot_id="S%d" % number)
    match = _TRACK.match(text)
    if match:
        number = int(match.group(1))
        return PlayerRef(TRACK, number, "track:%d" % number, "Track %d" % number)
    return PlayerRef(UNKNOWN, None, "unknown:" + lowered, text)


def same_player(a: Any, b: Any) -> bool:
    """True only for two references in the SAME space with the same number."""
    first, second = parse(a), parse(b)
    return first.known and second.known and first.player_id == second.player_id


def looks_alike_but_differs(a: Any, b: Any) -> bool:
    """Two references a reader would take for one player that are in different spaces."""
    first, second = parse(a), parse(b)
    return (first.known and second.known and first.space != second.space
            and first.number == second.number)


def qualified_label(reference: Any) -> str:
    """A label that cannot be mistaken for another space's player of the same number."""
    ref = parse(reference)
    if ref.space == COURT_HALF:
        half = HALF_OF.get(ref.number)
        return "%s side of the court (%s)" % (half.capitalize(), ref.canonical_label) \
            if half else ref.canonical_label
    return ref.canonical_label


def link_half_to_slot(reference: Any, discipline: str,
                      slot_layout: Optional[Dict[str, str]] = None) -> Optional[PlayerRef]:
    """
    The slot a court-half reference denotes, or None when that cannot be said.

    Only in singles, where each half holds exactly one slot, and only when the stored slot
    layout for the analysis is supplied and agrees. In doubles a half holds two people, so
    a court half never names a person and this returns None.
    """
    ref = parse(reference)
    if ref.space != COURT_HALF or str(discipline).lower() != "singles":
        return None
    half = HALF_OF.get(ref.number)
    if not half or not slot_layout:
        return None
    slot_name = slot_layout.get(half)
    if slot_name not in SLOT_NAMES or SLOT_HALF[SLOT_NAMES[slot_name]] != half:
        return None
    return parse(slot_name)


def identity_record(reference: Any, display_name: Optional[str] = None,
                    identity_confidence: Optional[float] = None) -> Dict[str, Any]:
    """The canonical record. `display_name` is carried as given and marked untrusted."""
    ref = parse(reference)
    return {"player_id": ref.player_id, "space": ref.space,
            "canonical_label": ref.canonical_label,
            "display_name": display_name if display_name not in (None, "") else None,
            "display_name_trusted": False, "team_id": ref.team_id, "slot_id": ref.slot_id,
            "identity_confidence": identity_confidence}
