"""
The vocabulary of natural player references.

EVERY REFUSAL IS A DIFFERENT REFUSAL
    "Nobody matches", "several match", "the data belongs to another video" and "there is
    no appearance data at all" lead to four different next steps. Collapsing them into
    one "not found" throws away the only part the user can act on.

AN APPEARANCE LABEL IS A DESCRIPTION, NOT A NAME
    "Player in Yellow Shirt" describes what the tracker saw someone wearing. It is not a
    person, it does not persist across videos, and it is only ever used when it uniquely
    picks out one track in this video.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

RESOLVED = "RESOLVED"
AMBIGUOUS = "AMBIGUOUS"
UNAVAILABLE = "UNAVAILABLE"
CROSS_VIDEO_RECORD_REJECTED = "CROSS_VIDEO_RECORD_REJECTED"
APPEARANCE_NOT_AVAILABLE = "APPEARANCE_NOT_AVAILABLE"
AMBIGUOUS_REFERENCE = "AMBIGUOUS_REFERENCE"
NO_REFERENCE = "NO_REFERENCE"

REFERENCE_STATUSES = (RESOLVED, AMBIGUOUS, UNAVAILABLE, CROSS_VIDEO_RECORD_REJECTED,
                      APPEARANCE_NOT_AVAILABLE, AMBIGUOUS_REFERENCE, NO_REFERENCE)

MESSAGES: Dict[str, str] = {
    AMBIGUOUS: ("More than one player matches this appearance description. The system "
                "cannot choose between them."),
    UNAVAILABLE: ("Appearance information matching this description is not available "
                  "for this video."),
    CROSS_VIDEO_RECORD_REJECTED: ("Matching appearance information exists, but it "
                                  "belongs to a different video and cannot be used for "
                                  "this analysis."),
    APPEARANCE_NOT_AVAILABLE: ("Appearance information is not available for this "
                               "video."),
    AMBIGUOUS_REFERENCE: ("It is not clear which player this refers to. A follow-up "
                          "inherits a player only when exactly one was resolved in the "
                          "previous turn."),
    NO_REFERENCE: "No player was named or described in this question.",
}

# Colour glyphs for chart and selector labels. Decoration only - the word is the
# information, and the glyph never appears without it.
COLOR_GLYPHS: Dict[str, str] = {
    "YELLOW": "🟡", "BLACK": "⚫", "WHITE": "⚪", "RED": "🔴", "BLUE": "🔵",
    "GREEN": "🟢", "ORANGE": "🟠", "PURPLE": "🟣", "BROWN": "🟤", "GRAY": "⬜",
    "MULTICOLOR": "🎨",
}

APPEARANCE_IS_NOT_IDENTITY = ("An appearance label describes visible clothing in this "
                              "video. It is not a personal identity.")

NOT_ABILITY = ("These are measured tracking metrics and do not establish player skill, "
               "fitness, tactics, or overall playing ability.")


def message(status: Optional[str]) -> str:
    return MESSAGES.get(str(status or ""), "This reference could not be resolved.")
