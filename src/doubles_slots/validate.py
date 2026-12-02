"""
Label-free tracking quality of the four slots (`doubles_slots/1`).

From COURTSIDE validate.py: coverage (frames with all four slots positioned), per-slot recall,
median per-frame step and TELEPORTS (a > 1.5 m jump within <= 5 frames, the ID-swap signature).
Added here: the slot handovers by method, blind frames (court invalid), and per slot an
identity status and a tracking-confidence level.

TELEPORTS ARE SPLIT BY TRACKER ID. COURTSIDE's court is calibrated once, so any jump is an ID
swap. Here the homography is refitted per frame, and on the doubles test video most > 1.5 m
one-frame jumps keep the SAME tracker id (the far court's projection jitter): those are a
position-quality measure (`position_jumps`), not an identity event. Only a jump ACROSS tracker
ids (`teleports`) counts against the slot's identity.

IDENTITY STATUS (per slot)
  CONTINUOUS  one tracker id throughout, or only same-id persistence across blind frames
  RECOVERED   changed tracker id only by velocity re-ID (a nearby new id inherited the slot)
  UNCERTAIN   a COLD_FILL handover (no geometric continuity: a new id after a long gap or a
              camera cut) or a cross-id teleport: the slot may hold a different player after it

TRACKING CONFIDENCE (per slot) is a display level from these measured components, not a
validated probability (no doubles identity ground truth exists - see identity-gt-infrastructure):
  HIGH    recall >= 0.85, no teleport, no cold handover
  MEDIUM  recall >= 0.60, <= 2 teleports, <= 1 cold handover
  LOW     otherwise
"""
from __future__ import annotations

import math
from typing import Dict, List, Optional, Tuple

from src.doubles_slots.assign import ALL_SLOTS, COLD_FILL, REID

TELEPORT_M = 1.5
TELEPORT_MAXGAP = 5
HIGH_RECALL, MEDIUM_RECALL = 0.85, 0.60
CONTINUOUS, RECOVERED, UNCERTAIN = "CONTINUOUS", "RECOVERED", "UNCERTAIN"
HIGH, MEDIUM, LOW = "HIGH", "MEDIUM", "LOW"


class SlotValidator:
    def __init__(self, slots=None):
        self.slots = tuple(slots or ALL_SLOTS)
        self.frames = 0
        self.blind = 0
        self.all_four = 0
        self.present = {s: 0 for s in self.slots}
        self.held_blind = {s: 0 for s in self.slots}
        self.steps = {s: [] for s in self.slots}
        self.teleports: Dict[str, List[dict]] = {s: [] for s in self.slots}
        self.position_jumps = {s: 0 for s in self.slots}
        self._last: Dict[str, Optional[Tuple[int, float, float, int]]] = {s: None
                                                                          for s in self.slots}

    def update(self, frame: int, blind: bool, assigned: Dict[str, Tuple[int, str]],
               positions: Dict[str, Tuple[float, float]]) -> None:
        self.frames += 1
        if blind:
            self.blind += 1
            for s in assigned:
                self.held_blind[s] += 1
            return
        if all(s in positions for s in self.slots):
            self.all_four += 1
        for s, (x, y) in positions.items():
            self.present[s] += 1
            tid = assigned[s][0]
            last = self._last[s]
            if last is not None:
                lf, lx, ly, ltid = last
                gap = frame - lf
                d = math.hypot(x - lx, y - ly)
                if gap > 0:
                    self.steps[s].append(d / gap)
                if d > TELEPORT_M and gap <= TELEPORT_MAXGAP:
                    if ltid == tid:
                        self.position_jumps[s] += 1
                    else:
                        self.teleports[s].append({"frame": frame, "jump_m": round(d, 3),
                                                  "gap_frames": gap, "from_tid": ltid,
                                                  "to_tid": tid})
            self._last[s] = (frame, x, y, tid)

    def summary(self, events: List[dict]) -> dict:
        seen = self.frames - self.blind
        hand = {s: [e for e in events if e.get("kind") == "SLOT_HANDOVER" and e["slot"] == s]
                for s in self.slots}
        slots = {}
        for s in self.slots:
            recall = round(self.present[s] / seen, 3) if seen else 0.0
            cold = [e for e in hand[s] if e["method"] == COLD_FILL]
            reid = [e for e in hand[s] if e["method"] == REID]
            tele = self.teleports[s]
            status = UNCERTAIN if (cold or tele) else RECOVERED if reid else CONTINUOUS
            if recall >= HIGH_RECALL and not tele and not cold:
                level = HIGH
            elif recall >= MEDIUM_RECALL and len(tele) <= 2 and len(cold) <= 1:
                level = MEDIUM
            else:
                level = LOW
            st = sorted(self.steps[s])
            slots[s] = {
                "positioned_frames": self.present[s],
                "held_blind_frames": self.held_blind[s],
                "recall": recall,
                "median_step_cm": (round(st[len(st) // 2] * 100, 1) if st else None),
                "teleports": len(tele),
                "teleport_samples": tele[:10],
                "position_jumps": self.position_jumps[s],
                "handovers": {"reid": len(reid), "cold_fill": len(cold)},
                "uncertain_from_frames": sorted({e["frame"] for e in cold}
                                                | {t["frame"] for t in tele}),
                "identity_status": status,
                "tracking_confidence": level,
            }
        return {
            "frames": self.frames,
            "blind_frames": self.blind,
            # every slot positioned at once (four in doubles, two in singles); the all_four_*
            # names are kept for the documents written before singles existed
            "slot_count": len(self.slots),
            "all_slots_frames": self.all_four,
            "all_slots_coverage": round(self.all_four / seen, 3) if seen else 0.0,
            "all_four_frames": self.all_four,
            "all_four_coverage": round(self.all_four / seen, 3) if seen else 0.0,
            "slots": slots,
            "thresholds": {"teleport_m": TELEPORT_M, "teleport_max_gap_frames": TELEPORT_MAXGAP,
                           "high_recall": HIGH_RECALL, "medium_recall": MEDIUM_RECALL},
            "confidence_note": ("a display level from measured recall, teleports and cold "
                                "handovers; not a validated probability - no doubles identity "
                                "ground truth exists"),
        }
