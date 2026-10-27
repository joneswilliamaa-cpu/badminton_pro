"""
The identity vocabulary, and the boundary it exists to hold.

VISIBLE APPEARANCE IS NOT PERSONAL IDENTITY
    A shirt colour, a jersey number and a 432-dimensional colour histogram together
    identify a TRACK inside ONE video. They do not identify a person, they do not persist
    across videos, and nothing in this module can be made to say that they do.

    `display_name` is therefore always derived from the track, never from a name, and
    there is no field anywhere in this layer that holds a personal name.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

# Identity statuses, from weakest to strongest claim. None of them is a person.
TRACK_ONLY = "TRACK_ONLY"
APPEARANCE_RESOLVED = "APPEARANCE_RESOLVED"
NUMBER_RESOLVED = "NUMBER_RESOLVED"
AMBIGUOUS = "AMBIGUOUS"
CONFLICTED = "CONFLICTED"
UNAVAILABLE = "UNAVAILABLE"

IDENTITY_STATUSES = (TRACK_ONLY, APPEARANCE_RESOLVED, NUMBER_RESOLVED, AMBIGUOUS,
                     CONFLICTED, UNAVAILABLE)

STATUS_MEANING: Dict[str, str] = {
    TRACK_ONLY: ("A tracked figure in this video. No appearance attribute was resolved."),
    APPEARANCE_RESOLVED: ("Visible clothing attributes were measured for this track. "
                          "This is clothing, not a person."),
    NUMBER_RESOLVED: ("A jersey number was read consistently for this track. A number is "
                      "not a verified personal identity."),
    AMBIGUOUS: "The evidence does not settle this track's appearance.",
    CONFLICTED: "Different observations disagree, so no value is reported.",
    UNAVAILABLE: "No appearance evidence exists for this track.",
}

# Stated on every record and every screen that shows one.
NOT_A_PERSON = ("This identifies a video-scoped track, not a real-world person.")

APPEARANCE_ATTRIBUTES = ("shirt_color", "shorts_color", "shoe_color", "jersey_number")

# What the 432-dimensional descriptor may and may not be used for. Carried in the record
# so a downstream caller cannot claim it was never told.
DESCRIPTOR_KIND = "HSV_COLOUR_STRUCTURE_DESCRIPTOR"
DESCRIPTOR_ALLOWED = ("visual similarity exploration", "colour-based grouping",
                      "candidate retrieval within one video")
DESCRIPTOR_PROHIBITED = ("same-person assertion", "cross-video track merging",
                         "person re-identification", "personal identity")
DESCRIPTOR_NOTE = ("this is a colour-structure descriptor, not a learned person "
                   "re-identification model. Appearance similarity is not identity, and "
                   "two similar vectors are not evidence of the same person.")


def display_name(track_id: Optional[str]) -> str:
    """Always derived from the track. There is no code path that returns a person's name."""
    track = str(track_id or "").strip()
    if not track:
        return "Unknown track"
    if track.lower().startswith("track_"):
        return "Track " + track.split("_", 1)[1]
    if len(track) > 1 and track[0] == "P" and track[1:].isdigit():
        # a PERSISTENT player id from the identity layer (a set of tracklets), not a track
        # and not a name
        return f"Persistent player {track}"
    return f"Track {track}"
