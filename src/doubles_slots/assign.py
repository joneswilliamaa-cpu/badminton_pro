"""
Detections -> four canonical slots, frame by frame (`doubles_slots/1`). See the package docstring.

    SlotAssigner().update(frame, dets) -> {slot: Det}, with `events` and `rejected` kept
    detections(record) -> (dets, rejected)    one stored frame record's usable players

MECHANISMS (from COURTSIDE's doubles tracker; numbers are its own, in court metres)
  1 persistence   a tracker id, once given a slot, keeps it
  2 velocity re-ID a new id near a lost slot's predicted position (last + velocity x gap) inherits
                  it; the radius widens with the travel the slot's own velocity implies
  3 optimal       re-ID and cold fill are scored together and solved exactly (<= 2 x 2)
  4 sticky halves a track keeps its half unless it shows on the other side HALF_FLIP_FRAMES running
  + at most two players per half (doubles; one in singles); the next is rejected THIRD_IN_HALF
    (SECOND_IN_HALF in singles)
  + one id holds one slot and one slot one id: giving a slot to an id takes it from any other id

CHANGED FROM COURTSIDE, because this project's records have what its tracker never saw
  a  SLOT HOLDERS OUTRANK NEWCOMERS. COURTSIDE keeps a half's two LARGEST boxes; on the doubles
     test video a person passing in front of the camera (box ~4x any player's) then displaced the
     real near player for 30 frames. Here a track already holding one of the half's slots is kept
     first; area only orders the rest.
  b  BLIND FRAMES. A frame whose court fit is invalid has no court positions at all. COURTSIDE's
     court never fails, so its re-ID clock ran on every frame; here blind frames do not count
     toward REID_MAX_GAP (a player cannot be "lost" on a frame nobody can see the court), and on
     them a track that holds a slot keeps it (HELD_BLIND, no position) - nobody new is admitted.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

COURT_W, COURT_L = 6.1, 13.4
NET_Y = COURT_L / 2.0                       # this project's frame: far half is y < NET_Y
SLOTS = {"near": ("near", "near2"), "far": ("far", "far2")}
ALL_SLOTS = ("near", "near2", "far", "far2")
# Singles: one slot per half. Same mechanisms, capacity one; a second in-court person in a half
# is rejected SECOND_IN_HALF (an umpire, a line judge, a coach, a duplicate box).
SINGLES_SLOTS = {"near": ("near",), "far": ("far",)}
LAYOUTS = {"doubles": SLOTS, "singles": SINGLES_SLOTS}


def slots_of(layout: Dict[str, Tuple[str, ...]]) -> Tuple[str, ...]:
    return tuple(s for half in ("near", "far") for s in layout[half])

REID_RADIUS_M = 1.5
REID_SLACK = 1.0
REID_MAX_RADIUS_M = 4.0
REID_MAX_GAP = 15                           # frames
MAX_SPEED_M_PER_FRAME = 0.35
COLD_COST = 100.0
AREA_COST_W = 0.5
HALF_FLIP_FRAMES = 5
HALF_MEMORY_FRAMES = 600
IN_COURT_MARGIN_M = 0.7

PERSISTENCE, REID, COLD_FILL, HELD_BLIND = "PERSISTENCE", "REID", "COLD_FILL", "HELD_BLIND"
NOT_A_PLAYER, NO_COURT_POSITION, OUT_OF_COURT = "NOT_A_PLAYER", "NO_COURT_POSITION", "OUT_OF_COURT"
COURT_INVALID, NO_TRACK_ID, DUPLICATE_TRACK = "COURT_INVALID", "NO_TRACK_ID", "DUPLICATE_TRACK"
THIRD_IN_HALF, NO_FREE_SLOT = "THIRD_IN_HALF", "NO_FREE_SLOT"
SECOND_IN_HALF = "SECOND_IN_HALF"


def half_of(y: float) -> str:
    return "far" if y < NET_Y else "near"


@dataclass(eq=False)
class Det:
    tid: int
    x: float
    y: float
    area: float
    confidence: Optional[float] = None


@dataclass
class SlotState:
    last_frame: Optional[int] = None
    last_xy: Optional[Tuple[float, float]] = None
    prev_frame: Optional[int] = None
    prev_xy: Optional[Tuple[float, float]] = None
    last_area: Optional[float] = None
    tid: Optional[int] = None
    last_blind: int = 0                     # the assigner's blind-frame count at last_frame

    def gap(self, frame: int, blind: int) -> Optional[int]:
        """Frames since the slot was last seen, not counting blind frames."""
        if self.last_frame is None:
            return None
        return frame - self.last_frame - (blind - self.last_blind)

    def velocity(self) -> Tuple[float, float]:
        if None in (self.last_xy, self.prev_xy, self.last_frame, self.prev_frame):
            return (0.0, 0.0)
        dt = self.last_frame - self.prev_frame
        if dt <= 0:
            return (0.0, 0.0)
        vx = (self.last_xy[0] - self.prev_xy[0]) / dt
        vy = (self.last_xy[1] - self.prev_xy[1]) / dt
        s = math.hypot(vx, vy)
        if s > MAX_SPEED_M_PER_FRAME:
            vx, vy = vx * MAX_SPEED_M_PER_FRAME / s, vy * MAX_SPEED_M_PER_FRAME / s
        return (vx, vy)

    def predict(self, frame: int, blind: int = 0) -> Optional[Tuple[float, float]]:
        if self.last_xy is None or self.last_frame is None:
            return None
        if self.gap(frame, blind) > REID_MAX_GAP:
            return None
        vx, vy = self.velocity()
        g = max(frame - self.last_frame, 0)
        return (self.last_xy[0] + vx * g, self.last_xy[1] + vy * g)

    def reid_radius(self, frame: int) -> float:
        if self.last_frame is None:
            return REID_RADIUS_M
        travel = math.hypot(*self.velocity()) * max(frame - self.last_frame, 0)
        return min(REID_RADIUS_M + REID_SLACK * travel, REID_MAX_RADIUS_M)

    def commit(self, frame: int, d: Det, blind: int = 0) -> None:
        self.prev_frame, self.prev_xy = self.last_frame, self.last_xy
        self.last_frame, self.last_xy = frame, (d.x, d.y)
        self.last_blind = blind
        if d.area:
            self.last_area = d.area
        self.tid = d.tid


def best_matching(costs: Dict[Tuple[int, int], float], n_dets: int, n_slots: int
                  ) -> List[Tuple[int, int]]:
    """Exact minimum-cost bipartite matching for the tiny doubles case: the largest matching,
    then the cheapest (leaving a real player unslotted is worse than an imperfect pairing)."""
    best_key, best = None, []

    def rec(i, used, pairs, total):
        nonlocal best_key, best
        if i == n_dets:
            key = (-len(pairs), total)
            if best_key is None or key < best_key:
                best_key, best = key, list(pairs)
            return
        for j in range(n_slots):
            if j not in used and (i, j) in costs:
                pairs.append((i, j))
                rec(i + 1, used | {j}, pairs, total + costs[(i, j)])
                pairs.pop()
        rec(i + 1, used, pairs, total)

    rec(0, frozenset(), [], 0.0)
    return best


def detections(record: Dict[str, Any]) -> Tuple[List[Det], List[Dict[str, Any]]]:
    """A stored frame record's players as slot candidates, and every player it rejects, with the
    reason. The court must be valid on the frame for any court position to count (a COURT_INVALID
    rejection is not final: `SlotAssigner.observe` lets a current slot holder keep its slot)."""
    frame = record.get("frame_index")
    court_valid = bool((record.get("court") or {}).get("valid"))
    dets, rejected, seen = [], [], set()
    for p in record.get("players") or []:
        tid = p.get("local_track_id")

        def reject(reason):
            rejected.append({"frame": frame, "tid": tid, "reason": reason})
        if not isinstance(tid, int) or isinstance(tid, bool):
            reject(NO_TRACK_ID)
            continue
        if tid in seen:
            reject(DUPLICATE_TRACK)
            continue
        seen.add(tid)
        if p.get("is_player") is False:
            reject(NOT_A_PLAYER)
            continue
        if not court_valid:
            reject(COURT_INVALID)
            continue
        pos = p.get("court_position") or {}
        x, y = pos.get("x"), pos.get("y")
        if not all(isinstance(v, (int, float)) and math.isfinite(v) for v in (x, y)):
            reject(NO_COURT_POSITION)
            continue
        m = IN_COURT_MARGIN_M
        if not (-m <= x <= COURT_W + m and -m <= y <= COURT_L + m):
            reject(OUT_OF_COURT)
            continue
        box = p.get("bbox") or [0, 0, 0, 0]
        area = max(0.0, float(box[2]) - float(box[0])) * max(0.0, float(box[3]) - float(box[1]))
        dets.append(Det(tid, float(x), float(y), area, p.get("confidence")))
    return dets, rejected


@dataclass
class SlotAssigner:
    layout: Dict[str, Tuple[str, ...]] = field(default_factory=lambda: SLOTS)
    slot_of_tid: Dict[int, str] = field(default_factory=dict)
    half_of_tid: Dict[int, str] = field(default_factory=dict)
    state: Dict[str, SlotState] = field(default_factory=dict)
    events: List[Dict[str, Any]] = field(default_factory=list)
    rejected: List[Dict[str, Any]] = field(default_factory=list)
    _disagree: Dict[int, int] = field(default_factory=dict)
    _seen: Dict[int, int] = field(default_factory=dict)
    _last_prune: int = 0
    blind_frames: int = 0

    def __post_init__(self):
        for s in slots_of(self.layout):
            self.state.setdefault(s, SlotState())

    def observe(self, record: Dict[str, Any]) -> Dict[str, Tuple[int, str]]:
        """One stored frame record -> {slot: (tid, method)}; rejections go to `rejected`."""
        frame = int(record.get("frame_index"))
        dets, rejected = detections(record)
        if not bool((record.get("court") or {}).get("valid")):
            self.blind_frames += 1
            return self._hold_blind(frame, rejected)
        self.rejected.extend(rejected)
        return {s: (d.tid, m) for s, (d, m) in self.update(frame, dets).items()}

    def _hold_blind(self, frame: int, rejected: List[Dict[str, Any]]
                    ) -> Dict[str, Tuple[int, str]]:
        out: Dict[str, Tuple[int, str]] = {}
        for r in rejected:
            s = self.slot_of_tid.get(r["tid"]) if r["reason"] == COURT_INVALID else None
            if s is not None and s not in out:
                out[s] = (r["tid"], HELD_BLIND)
            else:
                self.rejected.append(r)
        return out

    def _half_for(self, frame: int, d: Det) -> str:
        obs = half_of(d.y)
        self._seen[d.tid] = frame
        prev = self.half_of_tid.get(d.tid)
        if prev is None or prev == obs:
            self._disagree[d.tid] = 0
            self.half_of_tid[d.tid] = obs
            return obs
        n = self._disagree.get(d.tid, 0) + 1
        self._disagree[d.tid] = n
        if n < HALF_FLIP_FRAMES:
            return prev
        self._disagree[d.tid] = 0
        self.half_of_tid[d.tid] = obs
        old = self.slot_of_tid.pop(d.tid, None)
        self.events.append({"frame": frame, "kind": "HALF_FLIP", "tid": d.tid, "to": obs,
                            "released_slot": old})
        return obs

    def _prune(self, frame: int) -> None:
        if frame - self._last_prune < HALF_MEMORY_FRAMES:
            return
        self._last_prune = frame
        for tid in [t for t, f in self._seen.items() if frame - f > HALF_MEMORY_FRAMES]:
            for m in (self._seen, self.half_of_tid, self._disagree, self.slot_of_tid):
                m.pop(tid, None)

    def _cost(self, frame: int, d: Det, slot: str) -> Tuple[float, str]:
        st = self.state[slot]
        pen = (AREA_COST_W * abs(math.log(d.area / st.last_area))
               if st.last_area and d.area > 0 else 0.0)
        pred = st.predict(frame, self.blind_frames)
        if pred is None:
            return COLD_COST + pen, COLD_FILL
        dist = math.hypot(d.x - pred[0], d.y - pred[1])
        if dist <= st.reid_radius(frame):
            return dist + pen, REID
        return COLD_COST + dist + pen, COLD_FILL

    def _give(self, frame: int, slot: str, d: Det, method: str) -> None:
        """Slot -> id, and nobody else keeps that slot (duplicate identity prevention)."""
        for tid in [t for t, s in self.slot_of_tid.items() if s == slot and t != d.tid]:
            del self.slot_of_tid[tid]
        prev = self.state[slot]
        if prev.tid is not None and prev.tid != d.tid:
            gap = prev.gap(frame, self.blind_frames)
            jump = (None if prev.last_xy is None else
                    round(math.hypot(d.x - prev.last_xy[0], d.y - prev.last_xy[1]), 3))
            self.events.append({"frame": frame, "kind": "SLOT_HANDOVER", "slot": slot,
                                "from_tid": prev.tid, "to_tid": d.tid, "method": method,
                                "gap_frames": gap, "jump_m": jump})
        self.slot_of_tid[d.tid] = slot

    def update(self, frame: int, dets: Sequence[Det]) -> Dict[str, Tuple[Det, str]]:
        out: Dict[str, Tuple[Det, str]] = {}
        by_half: Dict[str, List[Det]] = {"near": [], "far": []}
        for d in dets:
            by_half[self._half_for(frame, d)].append(d)
        self._prune(frame)
        for half, slots in self.layout.items():
            ranked = sorted(by_half[half],
                            key=lambda d: (self.slot_of_tid.get(d.tid) not in slots, -d.area))
            cap = len(slots)
            extra = THIRD_IN_HALF if cap == 2 else SECOND_IN_HALF
            cands = ranked[:cap]
            for d in ranked[cap:]:
                self.rejected.append({"frame": frame, "tid": d.tid, "reason": extra,
                                      "half": half})
            taken, leftover = set(), []
            for d in cands:
                s = self.slot_of_tid.get(d.tid)
                if s in slots and s not in taken:
                    out[s] = (d, PERSISTENCE)
                    taken.add(s)
                else:
                    leftover.append(d)
            free = [s for s in slots if s not in taken]
            scored = {(i, j): self._cost(frame, d, s)
                      for i, d in enumerate(leftover) for j, s in enumerate(free)}
            match = best_matching({k: v[0] for k, v in scored.items()}, len(leftover), len(free))
            matched = set()
            for i, j in match:
                method = scored[(i, j)][1]
                self._give(frame, free[j], leftover[i], method)
                out[free[j]] = (leftover[i], method)
                matched.add(i)
            for i, d in enumerate(leftover):
                if i not in matched:
                    self.rejected.append({"frame": frame, "tid": d.tid, "reason": NO_FREE_SLOT,
                                          "half": half})
        for s, (d, _) in out.items():
            self.state[s].commit(frame, d, self.blind_frames)
        return out
