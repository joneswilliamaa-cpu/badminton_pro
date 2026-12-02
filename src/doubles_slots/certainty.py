"""
Which doubles slots are still known to be the same person.

THE DEFECT THIS ADDRESSES (O2)
    The slot assigner keeps four canonical slots (two per court half). When one partner hides
    the other, the tracker loses a box and later finds one again, and nothing measured says
    which partner it is. The assigner picks by position and motion, which is often wrong, and
    the dashboard then shows the swapped identities with the same confidence as before
    (synthetic slot IDF1 0.74 in the partner-overlap scenario).

WHAT THIS MODULE DOES
    It does not choose identities and does not change the assigner (that file is not edited).
    It watches the assigner's output and marks the two slots of a half UNCERTAIN from the
    moment the partners could have been confused:

        PARTNER_OVERLAP     their boxes overlap heavily, or their court positions coincide
        HIDDEN_BEHIND_PARTNER  one of them is not observed while its last position is at the
                               partner's position
        REACQUIRED_NEAR_PARTNER  a slot is given a NEW track while the partner is close

    A slot that is re-acquired far from its partner stays CERTAIN: position alone separates
    them there.

THERE IS NO AUTOMATIC RECOVERY
    Position and motion are what failed, so they cannot be used to declare the pair resolved
    again. The pair stays UNCERTAIN until independent evidence is supplied through `confirm`
    (a person's confirmation, or an appearance model once one is approved). No appearance or
    re-identification model is used, downloaded or trained here.

STATUS
    Opt-in and not wired into the dashboard. Evaluated on synthetic scenes only
    (evaluation/doubles). The thresholds are declared, not tuned.
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

CERTAIN, UNCERTAIN = "CERTAIN", "UNCERTAIN"
PARTNER_OVERLAP = "PARTNER_OVERLAP"
HIDDEN_BEHIND_PARTNER = "HIDDEN_BEHIND_PARTNER"
REACQUIRED_NEAR_PARTNER = "REACQUIRED_NEAR_PARTNER"

PARTNERS: Tuple[Tuple[str, str], ...] = (("near", "near2"), ("far", "far2"))

# Declared geometry. Two people standing shoulder to shoulder are about 0.6 m apart; a box
# overlap of 0.3 already hides most of one torso.
OVERLAP_IOU = 0.30
COINCIDENT_METRES = 0.60
HIDDEN_RADIUS_METRES = 1.50
REACQUIRE_RADIUS_METRES = 2.00


def _iou(a: Sequence[float], b: Sequence[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _distance(a: Optional[Tuple[float, float]], b: Optional[Tuple[float, float]]):
    if a is None or b is None:
        return None
    return math.hypot(a[0] - b[0], a[1] - b[1])


class SlotCertainty:
    """Feed it every frame's slot assignment; read each slot's state back."""

    def __init__(self, partners: Sequence[Tuple[str, str]] = PARTNERS):
        self.partners = tuple(partners)
        self.state: Dict[str, str] = {}
        self.reason: Dict[str, Optional[str]] = {}
        self.since: Dict[str, Optional[int]] = {}
        self._tid: Dict[str, Optional[int]] = {}
        self._last_xy: Dict[str, Optional[Tuple[float, float]]] = {}
        self.events: List[Dict[str, Any]] = []
        for pair in self.partners:
            for slot in pair:
                self.state[slot], self.reason[slot], self.since[slot] = CERTAIN, None, None
                self._tid[slot], self._last_xy[slot] = None, None

    def _mark(self, frame: int, pair: Tuple[str, str], reason: str) -> None:
        changed = False
        for slot in pair:
            if self.state[slot] != UNCERTAIN:
                self.state[slot], self.reason[slot], self.since[slot] = UNCERTAIN, reason, frame
                changed = True
        if changed:
            self.events.append({"frame": frame, "slots": list(pair), "reason": reason})

    def observe(self, frame: int, assigned: Dict[str, Tuple[int, str]],
                players: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """
        `assigned` is SlotAssigner.observe's return value; `players` are the same frame's
        player records (local_track_id, bbox, court_position, confidence).
        """
        by_tid = {p.get("local_track_id"): p for p in players}
        seen: Dict[str, Optional[Dict[str, Any]]] = {}
        for pair in self.partners:
            for slot in pair:
                held = assigned.get(slot)
                player = by_tid.get(held[0]) if held else None
                # a record with no detector confidence is the tracker's prediction
                if player is not None and player.get("confidence") is None:
                    player = None
                seen[slot] = player

        def position(player):
            court = (player or {}).get("court_position") or {}
            if court.get("x") is None or court.get("y") is None:
                return None
            return (float(court["x"]), float(court["y"]))

        for pair in self.partners:
            a, b = pair
            pa, pb = seen[a], seen[b]
            xa, xb = position(pa), position(pb)
            # a new track on a slot while the partner is close
            for slot, other_xy, own, own_xy in ((a, xb or self._last_xy[b], pa, xa),
                                                (b, xa or self._last_xy[a], pb, xb)):
                held = assigned.get(slot)
                if held and own is not None and self._tid[slot] is not None \
                        and held[0] != self._tid[slot]:
                    gap = _distance(own_xy, other_xy)
                    if gap is not None and gap <= REACQUIRE_RADIUS_METRES:
                        self._mark(frame, pair, REACQUIRED_NEAR_PARTNER)
            if pa is not None and pb is not None:
                gap = _distance(xa, xb)
                if _iou(pa["bbox"], pb["bbox"]) >= OVERLAP_IOU or \
                        (gap is not None and gap <= COINCIDENT_METRES):
                    self._mark(frame, pair, PARTNER_OVERLAP)
            else:
                for hidden, visible_xy in ((a, xb), (b, xa)):
                    if seen[hidden] is None and visible_xy is not None \
                            and self._last_xy[hidden] is not None:
                        gap = _distance(self._last_xy[hidden], visible_xy)
                        if gap is not None and gap <= HIDDEN_RADIUS_METRES:
                            self._mark(frame, pair, HIDDEN_BEHIND_PARTNER)
            for slot, player, xy in ((a, pa, xa), (b, pb, xb)):
                held = assigned.get(slot)
                if held and player is not None:
                    self._tid[slot] = held[0]
                if xy is not None:
                    self._last_xy[slot] = xy
        return self.snapshot()

    def confirm(self, frame: int, slot: str, evidence: str) -> None:
        """
        Independent evidence re-establishes a pair. `evidence` names what it was, for the
        audit trail; position or motion is not accepted.
        """
        if evidence.strip().lower() in ("", "position", "motion", "velocity", "trajectory"):
            raise ValueError("position and motion are what failed; they cannot confirm a slot")
        for pair in self.partners:
            if slot in pair:
                for member in pair:
                    self.state[member], self.reason[member] = CERTAIN, None
                    self.since[member] = None
                self.events.append({"frame": frame, "slots": list(pair),
                                    "reason": "CONFIRMED_BY:" + evidence})
                return
        raise KeyError(slot)

    def snapshot(self) -> Dict[str, Dict[str, Any]]:
        return {slot: {"identity_state": self.state[slot], "reason": self.reason[slot],
                       "uncertain_since_frame": self.since[slot]} for slot in self.state}
