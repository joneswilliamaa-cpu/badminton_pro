"""
Track to player identity, with conflicts surfaced rather than resolved.

THE REGISTRY REFUSES MORE THAN IT ASSERTS
    A jersey number that resolves to two tracks in the same frame is a CONFLICT, not a
    tie to be broken. A track whose number changes from 18 to 7 is a CONFLICT, not an
    update. Both cases mean the extractor, the tracker, or the footage disagrees with
    itself, and silently picking a winner would hide the one signal that says so.

CROSS-VIDEO ISOLATION IS STRUCTURAL
    Every key is `<video_id>:<track_id>`. `track_1` from one video cannot reach `track_1`
    from another because there is no unscoped form to collide on. Cross-video association
    requires explicit authorisation and is refused by default: two people in the same kit
    are far more likely than the same person in two clips.
"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.components import player_identity_evidence as EV

REGISTRY_VERSION = "player_identity_registry/1"

RESOLVED = EV.IDENTITY_RESOLVED
AMBIGUOUS = EV.IDENTITY_AMBIGUOUS
UNAVAILABLE = EV.IDENTITY_UNAVAILABLE
TEMPORARY = EV.IDENTITY_TEMPORARY
CONFLICTED = EV.IDENTITY_CONFLICTED

CONFLICT_DUPLICATE_NUMBER = "IDENTITY_CONFLICT_DUPLICATE_NUMBER"
CONFLICT_TEMPORAL_CHANGE = "IDENTITY_CONFLICT_TEMPORAL_CHANGE"
CONFLICT_CROSS_VIDEO = "IDENTITY_CONFLICT_CROSS_VIDEO"


class RegistryError(ValueError):
    """Refusal to record an identity the evidence does not support."""


class PlayerIdentityRegistry:
    """
    One registry per run. Append-only history; nothing is overwritten in place.

    `assign` records what the evidence said and what the registry made of it. A conflict
    is recorded as a conflict and the affected tracks are moved to CONFLICTED, because a
    registry that resolves its own contradictions has destroyed the evidence that they
    existed.
    """

    def __init__(self, video_id: str, allow_cross_video: bool = False):
        self.video_id = str(video_id)
        self.allow_cross_video = bool(allow_cross_video)
        self.entries: Dict[str, Dict[str, Any]] = {}
        self.history: List[Dict[str, Any]] = []
        self.conflicts: List[Dict[str, Any]] = []

    # ---------------------------------------------------------------- assignment
    def assign(self, track_id: Any, jersey: Dict[str, Any],
               frame_range: Optional[Sequence[int]] = None) -> Dict[str, Any]:
        """
        Record what the jersey evidence says about one track.

        A number is only an identity when it was MEASURED. AMBIGUOUS and UNAVAILABLE
        produce an identity state of the same name rather than a best guess, because a
        guessed identity contaminates every attribute attached to it afterwards.
        """
        scoped = EV.scoped_track(self.video_id, track_id)
        status = str(jersey.get("status") or EV.UNAVAILABLE)
        value = jersey.get("value")

        if status == EV.MEASURED and value is not None:
            identity, label = RESOLVED, f"player_{int(value)}"
        elif status == EV.AMBIGUOUS:
            identity, label = AMBIGUOUS, None
        else:
            identity, label = UNAVAILABLE, None

        prior = self.entries.get(scoped)
        if prior and prior.get("jersey_number") is not None and value is not None \
                and int(prior["jersey_number"]) != int(value):
            # The same track carrying two different numbers over time.
            conflict = {
                "kind": CONFLICT_TEMPORAL_CHANGE,
                "scoped_track_id": scoped,
                "was": prior["jersey_number"],
                "now": int(value),
                "meaning": ("the same track was read as two different numbers. Either the "
                            "tracker merged two players or the extractor misread one of "
                            "them; both are reasons to distrust the number, not to "
                            "update it."),
            }
            self.conflicts.append(conflict)
            identity, label = CONFLICTED, None
            value = None

        entry = {
            "scoped_track_id": scoped,
            "video_id": self.video_id,
            "track_id": str(track_id),
            "jersey_number": (int(value) if value is not None
                              and identity == RESOLVED else None),
            "jersey_status": status,
            "player_label": label,
            "identity_status": identity,
            "frame_range": list(frame_range) if frame_range else None,
            "evidence_id": jersey.get("evidence_id"),
        }
        self.entries[scoped] = entry
        self.history.append({"op": "ASSIGN", **entry})
        self._detect_duplicates()
        return self.entries[scoped]

    def mark_temporary(self, track_id: Any, reason: str) -> Dict[str, Any]:
        """A track being observed but not yet decided. Explicitly not an identity."""
        scoped = EV.scoped_track(self.video_id, track_id)
        entry = self.entries.get(scoped) or {
            "scoped_track_id": scoped, "video_id": self.video_id,
            "track_id": str(track_id), "jersey_number": None,
            "jersey_status": EV.NOT_MEASURED, "player_label": None,
            "frame_range": None, "evidence_id": None}
        entry = {**entry, "identity_status": TEMPORARY, "temporary_reason": reason}
        self.entries[scoped] = entry
        self.history.append({"op": "TEMPORARY", **entry})
        return entry

    # ---------------------------------------------------------------- conflicts
    def _detect_duplicates(self) -> None:
        """
        Two live tracks claiming one number.

        Recorded and both tracks moved to CONFLICTED. There is deliberately no
        tie-break: whichever track "wins" would carry a number the evidence does not
        support, and the loser would lose an identity it may have had a better claim to.
        """
        by_number: Dict[int, List[str]] = {}
        for scoped, e in self.entries.items():
            n = e.get("jersey_number")
            if n is not None and e.get("identity_status") == RESOLVED:
                by_number.setdefault(int(n), []).append(scoped)
        for number, tracks in by_number.items():
            if len(tracks) < 2:
                continue
            if any(c["kind"] == CONFLICT_DUPLICATE_NUMBER and c["number"] == number
                   for c in self.conflicts):
                continue
            self.conflicts.append({
                "kind": CONFLICT_DUPLICATE_NUMBER,
                "number": number,
                "tracks": sorted(tracks),
                "meaning": ("one number cannot identify two players at once. No tie-break "
                            "is applied: the winner would carry a number the evidence "
                            "does not support."),
            })
            for scoped in tracks:
                self.entries[scoped] = {**self.entries[scoped],
                                        "identity_status": CONFLICTED,
                                        "player_label": None}
                self.history.append({"op": "CONFLICT", "scoped_track_id": scoped,
                                     "number": number})

    # ---------------------------------------------------------------- lookup
    def by_scoped_track(self, scoped: str) -> Optional[Dict[str, Any]]:
        return self.entries.get(scoped)

    def by_jersey(self, number: int) -> Dict[str, Any]:
        """
        Find the track wearing a number, or refuse.

        PLAYER_NOT_FOUND and AMBIGUOUS_PLAYER are different answers and are kept apart: a
        question about a number nobody wore is not the same as one about a number two
        people wore.
        """
        hits = [e for e in self.entries.values()
                if e.get("jersey_number") == int(number)
                and e.get("identity_status") == RESOLVED]
        if not hits:
            conflicted = [e for e in self.entries.values()
                          if e.get("identity_status") == CONFLICTED]
            return {"status": "PLAYER_NOT_FOUND", "number": int(number),
                    "reason": (f"no track resolved to number {number}"
                               + (f"; {len(conflicted)} track(s) are CONFLICTED"
                                  if conflicted else "")),
                    "candidates": []}
        if len(hits) > 1:
            return {"status": "AMBIGUOUS_PLAYER", "number": int(number),
                    "reason": f"{len(hits)} tracks resolved to number {number}",
                    "candidates": [e["scoped_track_id"] for e in hits]}
        return {"status": "RESOLVED", "number": int(number),
                "scoped_track_id": hits[0]["scoped_track_id"],
                "entry": hits[0]}

    def resolve_cross_video(self, scoped_a: str, scoped_b: str,
                            authorised: bool = False) -> Dict[str, Any]:
        """
        Association across videos, refused unless explicitly authorised.

        Two people in the same team kit are far more likely than the same person in two
        clips, and a colour descriptor cannot tell them apart.
        """
        va, _ = EV.split_scoped(scoped_a)
        vb, _ = EV.split_scoped(scoped_b)
        if va == vb:
            return {"status": "SAME_VIDEO", "authorised": True}
        if not (authorised and self.allow_cross_video):
            self.conflicts.append({
                "kind": CONFLICT_CROSS_VIDEO, "a": scoped_a, "b": scoped_b,
                "meaning": "cross-video association was attempted without authorisation"})
            return {"status": "REFUSED_CROSS_VIDEO", "a": scoped_a, "b": scoped_b,
                    "reason": ("track ids are scoped by video. Associating across videos "
                               "requires explicit authorisation, because two people in "
                               "the same kit are more likely than one person in two "
                               "clips, and a colour descriptor cannot tell them apart.")}
        return {"status": "AUTHORISED", "a": scoped_a, "b": scoped_b}

    # ---------------------------------------------------------------- output
    def summary(self) -> Dict[str, Any]:
        states: Dict[str, int] = {}
        for e in self.entries.values():
            states[e["identity_status"]] = states.get(e["identity_status"], 0) + 1
        return {
            "registry_version": REGISTRY_VERSION,
            "video_id": self.video_id,
            "tracks": len(self.entries),
            "identity_states": states,
            "resolved": [e["scoped_track_id"] for e in self.entries.values()
                         if e["identity_status"] == RESOLVED],
            "conflicts": self.conflicts,
            "conflict_count": len(self.conflicts),
            "cross_video_allowed": self.allow_cross_video,
            "history_length": len(self.history),
            "validated_identities": 0,
            "accuracy": EV.NOT_MEASURED,
            "reading_rule": ("a RESOLVED identity means a number was read consistently. "
                             "It has not been checked against a human label, so no "
                             "identity here is VALIDATED."),
        }
