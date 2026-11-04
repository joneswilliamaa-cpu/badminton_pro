"""
Front / back and formation per side, from slot geometry (`doubles_slots/1`).

From COURTSIDE roles.py: per frame where BOTH of a side's slots have a court position, the slot
closer to the net is FRONT, the other BACK; the pair is in ATTACK formation when stacked
(depth gap > lateral gap), DEFENCE when side by side. Both calls are debounced with its Schmitt
trigger (FRONT_BAND 0.5 m, FORMATION_BAND 0.4 m) so a balanced stance does not flicker.

Roles are recomputed every frame from positions, so they do not depend on which physical
player a slot holds - they survive the identity switches the slots flag.
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

from src.doubles_slots.assign import NET_Y, SLOTS

FORMATION_BAND = 0.4
FRONT_BAND = 0.5
ATTACK, DEFENCE, FRONT, BACK = "ATTACK", "DEFENCE", "FRONT", "BACK"


class _Schmitt:
    def __init__(self, pos: str, neg: str, band: float):
        self.pos, self.neg, self.band, self.state = pos, neg, band, None

    def __call__(self, margin: float) -> str:
        if self.state is None:
            self.state = self.pos if margin >= 0 else self.neg
        elif margin > self.band:
            self.state = self.pos
        elif margin < -self.band:
            self.state = self.neg
        return self.state


def _median(v: List[float]) -> Optional[float]:
    if not v:
        return None
    s = sorted(v)
    n = len(s)
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


class RoleTracker:
    """Feed it each frame's slot positions; read `summary()`."""

    def __init__(self):
        self.front = {side: _Schmitt("a", "b", FRONT_BAND) for side in SLOTS}
        self.formation = {side: _Schmitt(ATTACK, DEFENCE, FORMATION_BAND) for side in SLOTS}
        self.frames = {side: 0 for side in SLOTS}
        self.front_frames = {s: 0 for pair in SLOTS.values() for s in pair}
        self.formation_frames = {side: {ATTACK: 0, DEFENCE: 0} for side in SLOTS}
        self.front_swaps = {side: 0 for side in SLOTS}
        self.depth = {side: [] for side in SLOTS}
        self.lateral = {side: [] for side in SLOTS}
        self._last_front: Dict[str, Optional[str]] = {side: None for side in SLOTS}

    def update(self, positions: Dict[str, Tuple[float, float]]) -> Dict[str, dict]:
        out = {}
        for side, (a, b) in SLOTS.items():
            pa, pb = positions.get(a), positions.get(b)
            if pa is None or pb is None:
                continue
            da, db = abs(pa[1] - NET_Y), abs(pb[1] - NET_Y)
            front = a if self.front[side](db - da) == "a" else b
            depth, lateral = abs(pa[1] - pb[1]), abs(pa[0] - pb[0])
            formation = self.formation[side](depth - lateral)
            self.frames[side] += 1
            self.front_frames[front] += 1
            self.formation_frames[side][formation] += 1
            if self._last_front[side] not in (None, front):
                self.front_swaps[side] += 1
            self._last_front[side] = front
            self.depth[side].append(depth)
            self.lateral[side].append(lateral)
            out[side] = {"front": front, "back": b if front == a else a, "formation": formation}
        return out

    def summary(self) -> dict:
        sides = {}
        for side, pair in SLOTS.items():
            n = self.frames[side]
            sides[side] = {
                "frames_both_positioned": n,
                "attack_share": round(self.formation_frames[side][ATTACK] / n, 3) if n else None,
                "defence_share": round(self.formation_frames[side][DEFENCE] / n, 3) if n else None,
                "front_swaps": self.front_swaps[side],
                "median_depth_gap_m": (round(_median(self.depth[side]), 2)
                                       if self.depth[side] else None),
                "median_lateral_gap_m": (round(_median(self.lateral[side]), 2)
                                         if self.lateral[side] else None),
            }
        slots = {}
        for side, pair in SLOTS.items():
            n = self.frames[side]
            for s in pair:
                share = round(self.front_frames[s] / n, 3) if n else None
                slots[s] = {"front_share": share,
                            "back_share": None if share is None else round(1 - share, 3),
                            "usual_role": (None if share is None else
                                           FRONT if share > 0.6 else BACK if share < 0.4
                                           else "ROTATING")}
        return {"sides": sides, "slots": slots,
                "bands_m": {"front": FRONT_BAND, "formation": FORMATION_BAND}}
