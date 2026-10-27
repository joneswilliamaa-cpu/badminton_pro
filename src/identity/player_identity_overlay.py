"""
Debug overlay for the persistent identity layer: ALL THREE ids on every box.

    P1 | T13 | S13.2 | 0.93 | CONFIRMED     a participant, its tracker id, its SEGMENT id,
                                            association confidence, identity state
    P2 | T17 | S17.1 | 0.61 | UNCERTAIN     ... and one the layer is not sure of
    OFF_COURT | T17 | S17.0                 background person (never a player)
    IDENTITY_UNCERTAIN | T21 | S21.1 (P1/P2?)   unassigned, with the players it could be
    P9 (provisional) | T8 | S8.0 | ...      a provisional identity (not a participant)
    ... | ~SUSPECT                          mode v6_production: the unit's purity state, when
                                            purity is not positively established
    PLAYER_2 / ID: HIGH / SRC: AUTO / T17 / S17.1
    UNKNOWN / ID: UNCERTAIN / SRC: AUTO / T21 / S21.1 / REASON: SAME_KIT_CONFLICT_UNRESOLVED
                                            mode persistent: confidence category, identity
                                            source (AUTO / USER / AUTO+USER) and, for an
                                            uncertain player, the reason. An uncertain player
                                            is never drawn as identified.

The point is visual verification that T7 -> P1, T13 -> P1, T21 -> P1 is correct: a reader
watching the video sees the player id stay on the person while the tracker id changes under
it - or sees exactly where it does not.

The segment id is the part that was missing. `track_id == player_id` is never assumed, and the
unit the layer actually reasons about is the SEGMENT - so an overlay that showed only the two
ends of the mapping could not show where a segment boundary fell, which is exactly what a
reader checking an impure track needs to see.

READ-ONLY. Drawing an overlay must never change what the layer decided (brief section 29):
this module only reads a finished `Resolution` and returns a new image.
"""
from __future__ import annotations

import colorsys
from typing import Optional

import cv2

from src.identity import player_identity as PI

_GREY = (170, 170, 170)


def _colour(player_id: Optional[str]):
    if not player_id:
        return _GREY
    n = int(player_id[1:]) if player_id[1:].isdigit() else hash(player_id)
    r, g, b = colorsys.hsv_to_rgb(((n * 0.618033988749895) % 1.0), 0.85, 1.0)
    return int(b * 255), int(g * 255), int(r * 255)


def _segment(m: dict) -> str:
    """`T13.2` -> `S13.2`: the same id, marked as a segment so it cannot be misread as the
    tracker id beside it."""
    seg = m.get("segment_id")
    return f"S{seg[1:]}" if isinstance(seg, str) and seg.startswith("T") else str(seg)


def _purity(m: dict) -> str:
    """The purity state, shown only when it is NOT positively established - an operator needs
    to see the exception, not a `~PURE` on every box."""
    p = (m.get("purity") or {}).get("chain") or {}
    st = p.get("purity_state")
    if not st or st in ("TRACK_PURE", "TRACK_SEGMENTED"):
        return ""
    score = p.get("purity_score")
    short = st.replace("TRACK_", "")
    return f" | ~{short}" + (f" {score:.2f}" if isinstance(score, (int, float)) else "")


def label_for(res: PI.Resolution, track_id: int, frame: int) -> tuple:
    m = res.entry(track_id, frame)
    if m is None:
        return f"T{track_id} | NO_SEGMENT", None
    if m.get("provenance") is not None:
        return _persistent_label(res, m, track_id, frame)
    pid, state = m.get("player_id"), m.get("identity_state")
    conf = m.get("association_confidence")
    seg = _segment(m)
    pur = _purity(m)
    if m.get("tracklet_class") == PI.OFF_COURT_PERSON:
        return f"OFF_COURT | T{track_id} | {seg}", None
    if pid is None:
        could = "/".join(m.get("possible_players") or [])
        return (f"{state} | T{track_id} | {seg}" + (f" ({could}?)" if could else "") + pur,
                None)
    p = res.players.get(pid) or {}
    shown = res.label(pid) if p.get("participant") else f"{pid} (provisional)"
    c = "-" if conf is None else f"{conf:.2f}"
    return f"{shown} | {pid} | T{track_id} | {seg} | {c} | {state}{pur}", pid


def _persistent_label(res: PI.Resolution, m: dict, track_id: int, frame: int) -> tuple:
    from src.identity import persistent_identity_manager as PM
    prov = m["provenance"]
    state = res.canonical_state(track_id, frame)     # a pending interval lowers this frame
    pid = m.get("public_player_id")
    contract = {"track_id": track_id, "track_segment_id": m.get("segment_id"),
                "player_id": pid, "identity_state": state, "source": prov.get("source"),
                "confidence_category": (prov.get("confidence_category")
                                        if state == PI.CONFIRMED_PLAYER else
                                        PM.NOT_A_PLAYER if state == PI.OFF_COURT_PERSON
                                        else PM.UNCERTAIN)}
    lab = PM.overlay_label(contract, prov, res.label(pid) if pid else None)
    text = " / ".join(lab["lines"][:3] + [f"T{track_id}", _segment(m)] + lab["lines"][4:])
    return text + _purity(m), (pid if lab["identified"] else None)


def draw(frame_bgr, rec: dict, res: PI.Resolution):
    out = frame_bgr.copy()
    fi = rec.get("frame_index")
    for p in rec.get("players") or []:
        tid = p.get("local_track_id")
        bb = p.get("bbox")
        if not isinstance(tid, int) or not bb:
            continue
        text, pid = label_for(res, tid, fi)
        part = bool(pid and (res.players.get(pid) or {}).get("participant"))
        col = _colour(pid) if part else _GREY
        x1, y1, x2, y2 = [int(v) for v in bb]
        cv2.rectangle(out, (x1, y1), (x2, y2), col, 3 if part else 1)
        (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 1)
        y = max(th + 4, y1 - 4)
        cv2.rectangle(out, (x1, y - th - 4), (x1 + tw + 4, y + 2), (0, 0, 0), -1)
        cv2.putText(out, text, (x1 + 2, y - 2), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 1,
                    cv2.LINE_AA)
    cv2.putText(out, f"f{fi}  persistent player id | tracker id | segment id | confidence "
                     f"| state | ~purity (when not established)",
                (10, 22), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (255, 255, 255), 2, cv2.LINE_AA)
    return out
