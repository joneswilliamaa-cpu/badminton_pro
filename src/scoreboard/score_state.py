"""
From readings to a match: temporal voting, score events, badminton rules, ends (`scoreboard_ocr/1`).

    accept(readings)                  board states that held for CONFIRM consecutive READ samples
    events(states, rows)              POINT / GAME_END / flagged changes between accepted states
    games(states, events)             completed games and the current one, checked against the rules
    ends(events, rows, initial)       which end each row plays from, and when it changes
    align_rallies(events, rallies)    each point to the rally it ended
    summarise(...)                    the whole record a page reads

TEMPORAL VOTING. A board state is accepted when it is READ in CONFIRM consecutive READ samples
(UNCERTAIN and UNREADABLE samples neither confirm nor break a run) no more than MAX_GAP_S apart.
Its time is the first sample of the run, so a one-frame misread never becomes a score.

EVENTS (between consecutive accepted states)
    POINT            the current game moved by exactly one point for one row: that row won the rally
    GAME_END         a completed-game cell appeared (or both current scores reset on a board that
                     keeps no game cells); when the finished game differs from the last state by one
                     point, that last rally's winner is known too
    SCORE_JUMP       more than one point at once (samples missed): no winner is claimed
    SCORE_CORRECTION a score went down (an umpire correction, or an earlier state was wrong)
    INCONSISTENT     anything else (cells disappeared, completed games changed): ignored, flagged
Every flagged event is kept with its reason; only POINT and the known last rally of a game count.

RULES (BWF): a game is won at 21 with a two-point lead, or at 30. Players change ends after each game
and, in the deciding game, when the leading score first reaches 11. The board shows the score AFTER
a rally some time after it ends, so a point's time is when the board changed, not the rally's end.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.scoreboard import ocr as OCR

CONFIRM = 2
MAX_GAP_S = 10.0
POINT, GAME_END = "POINT", "GAME_END"
SCORE_JUMP, SCORE_CORRECTION, INCONSISTENT = "SCORE_JUMP", "SCORE_CORRECTION", "INCONSISTENT"
GAMES_TO_WIN = 2


def game_over(a: int, b: int) -> bool:
    return (max(a, b) >= 21 and abs(a - b) >= 2) or max(a, b) == 30


def _key(reading: Dict[str, Any], rows: Sequence[str]) -> Tuple[Tuple[int, ...], ...]:
    return tuple(tuple(reading["rows"][r]["numbers"]) for r in rows)


def accept(readings: Sequence[Dict[str, Any]], rows: Sequence[str], confirm: int = CONFIRM,
           max_gap_s: float = MAX_GAP_S) -> List[Dict[str, Any]]:
    """Accepted board states, in time order: {frame, timestamp, key, cells, confirmed_by}."""
    states: List[Dict[str, Any]] = []
    run: List[Dict[str, Any]] = []
    for r in sorted(readings, key=lambda x: x["frame"]):
        if r.get("state") != OCR.READ:
            continue
        k = _key(r, rows)
        if run and (k != run[-1]["key"] or r["timestamp"] - run[-1]["timestamp"] > max_gap_s):
            run = []
        run.append({"frame": r["frame"], "timestamp": r["timestamp"], "key": k})
        if len(run) == confirm and (not states or states[-1]["key"] != k):
            states.append({"frame": run[0]["frame"], "timestamp": run[0]["timestamp"], "key": k,
                           "cells": len(k[0]), "confirmed_by": [x["frame"] for x in run]})
    return states


def _split_key(key) -> Tuple[List[Tuple[int, int]], Tuple[int, int]]:
    a, b = key
    return list(zip(a[:-1], b[:-1])), (a[-1], b[-1])


def events(states: Sequence[Dict[str, Any]], rows: Sequence[str]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    resets = 0           # games ended on a board that keeps no game cells
    for prev, cur in zip(states, states[1:]):
        p_done, p_now = _split_key(prev["key"])
        c_done, c_now = _split_key(cur["key"])
        base = {"frame": cur["frame"], "timestamp": cur["timestamp"], "after": list(c_now),
                "before": list(p_now), "game_no": len(c_done) + resets + 1}
        if c_done == p_done:
            d = (c_now[0] - p_now[0], c_now[1] - p_now[1])
            if d in ((1, 0), (0, 1)):
                if game_over(*p_now):
                    out.append({**base, "kind": INCONSISTENT,
                                "reason": "POINT_AFTER_A_FINISHED_GAME"})
                else:
                    out.append({**base, "kind": POINT, "winner": rows[0] if d[0] else rows[1]})
            elif c_now == (0, 0) and game_over(*p_now):
                # a board that keeps no game cells: both scores reset after a finished game
                out.append({**base, "kind": GAME_END, "game_no": len(c_done) + resets + 1,
                            "final": list(p_now), "game_winner": _winner(p_now, rows),
                            "last_rally_winner": None, "cells_kept": False})
                resets += 1
            elif d[0] >= 0 and d[1] >= 0:
                out.append({**base, "kind": SCORE_JUMP, "missed": sum(d) - 1,
                            "reason": "MORE_THAN_ONE_POINT_BETWEEN_SAMPLES"})
            elif c_now == (0, 0) and not game_over(*p_now):
                out.append({**base, "kind": INCONSISTENT, "reason": "RESET_BEFORE_GAME_OVER"})
            else:
                out.append({**base, "kind": SCORE_CORRECTION, "reason": "A_SCORE_WENT_DOWN"})
        elif len(c_done) == len(p_done) + 1 and c_done[:-1] == p_done:
            final = c_done[-1]
            ev = {**base, "kind": GAME_END, "game_no": len(c_done), "final": list(final),
                  "game_winner": _winner(final, rows), "cells_kept": True}
            d = (final[0] - p_now[0], final[1] - p_now[1])
            ev["last_rally_winner"] = (rows[0] if d == (1, 0) else rows[1] if d == (0, 1)
                                       else None)
            if not game_over(*final):
                ev["flag"] = "FINAL_SCORE_NOT_A_FINISHED_GAME"
            if d[0] < 0 or d[1] < 0:
                ev["flag"] = "FINAL_SCORE_BELOW_LAST_SCORE"
            out.append(ev)
            if c_now in ((1, 0), (0, 1)):
                # the board went straight to the new game's first point: that rally is known too
                out.append({**base, "kind": POINT, "game_no": len(c_done) + 1,
                            "before": [0, 0], "winner": rows[0] if c_now[0] else rows[1],
                            "note": "first point of a game, shown with the finished game"})
            elif c_now != (0, 0):
                out.append({**base, "kind": SCORE_JUMP, "game_no": len(c_done) + 1,
                            "before": [0, 0], "missed": sum(c_now) - 1,
                            "reason": "NEW_GAME_FIRST_SEEN_AFTER_MORE_THAN_ONE_POINT"})
        else:
            out.append({**base, "kind": INCONSISTENT, "reason": "GAME_CELLS_CHANGED"})
    return out


def _winner(score, rows):
    a, b = score
    return rows[0] if a > b else rows[1] if b > a else None


def rally_winners(evs: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Every rally whose winner the board settles: POINT events and the known last rally of a
    game (a GAME_END whose final differs from the last state by one point)."""
    out = []
    for e in evs:
        if e["kind"] == POINT:
            out.append({"frame": e["frame"], "timestamp": e["timestamp"], "winner": e["winner"],
                        "game_no": e["game_no"], "score_after": e["after"]})
        elif e["kind"] == GAME_END and e.get("last_rally_winner") and not e.get("flag"):
            out.append({"frame": e["frame"], "timestamp": e["timestamp"],
                        "winner": e["last_rally_winner"], "game_no": e["game_no"],
                        "score_after": e["final"], "ended_game": True})
    return out


def games(states: Sequence[Dict[str, Any]], evs: Sequence[Dict[str, Any]], rows: Sequence[str]
          ) -> Dict[str, Any]:
    done: List[Dict[str, Any]] = []
    for e in evs:
        if e["kind"] == GAME_END:
            done.append({"game_no": e["game_no"], "score": e["final"],
                         "winner": e["game_winner"],
                         "valid_by_rules": game_over(*e["final"]) and not e.get("flag"),
                         "ended_at_frame": e["frame"], "ended_at_s": e["timestamp"]})
    current = None
    if states:
        c_done, c_now = _split_key(states[-1]["key"])
        if len(c_done) > len(done):           # a game finished before the first accepted state
            for i, g in enumerate(c_done[len(done):], len(done) + 1):
                done.append({"game_no": i, "score": list(g), "winner": _winner(g, rows),
                             "valid_by_rules": game_over(*g), "ended_at_frame": None,
                             "ended_at_s": None, "seen_only_as_a_completed_cell": True})
            done.sort(key=lambda g: g["game_no"])
        resets = sum(1 for e in evs if e["kind"] == GAME_END and not e.get("cells_kept", True))
        current = {"game_no": len(c_done) + resets + 1, "score": list(c_now),
                   "finished": game_over(*c_now)}
        if current["finished"]:
            # the match's last game: no new cell follows it, the rules say it is over
            done.append({"game_no": current["game_no"], "score": list(c_now),
                         "winner": _winner(c_now, rows), "valid_by_rules": True,
                         "ended_at_frame": states[-1]["frame"],
                         "ended_at_s": states[-1]["timestamp"],
                         "finished_by_rules_on_the_last_board": True})
    won = {r: sum(1 for g in done if g["winner"] == r and g["valid_by_rules"]) for r in rows}
    winner = next((r for r, n in won.items() if n >= GAMES_TO_WIN), None)
    return {"completed": done, "current": current, "games_won": won, "match_winner": winner}


def ends(evs: Sequence[Dict[str, Any]], rows: Sequence[str],
         initial: Optional[Dict[str, str]] = None, start: Optional[Dict[str, Any]] = None
         ) -> Dict[str, Any]:
    """End changes from the rules and the board's events: after each game, and in the deciding
    game when the leading score first reaches 11. Without `initial` ({row: 'near'|'far'} for game
    1) the ends are relative to game 1 ('as_game_1' / 'swapped'), never guessed."""
    swapped = False
    deciding = 2 * GAMES_TO_WIN - 1
    changes, intervals = [], []
    t0 = start or {"frame": None, "timestamp": None}
    cur_start = (t0["frame"], t0["timestamp"])
    game_no = 1
    mid_done = False

    def mapping(sw):
        if initial:
            flip = {"near": "far", "far": "near"}
            return {r: (flip[initial[r]] if sw else initial[r]) for r in rows}
        return {r: ("swapped" if sw else "as_game_1") for r in rows}

    for e in evs:
        reason = None
        if e["kind"] == GAME_END:
            reason = "END_OF_GAME_%d" % e["game_no"]
            game_no = e["game_no"] + 1
            mid_done = False
        elif (e["kind"] == POINT and game_no == deciding and not mid_done
              and max(e["after"]) == 11 and max(e["before"]) == 10):
            reason = "DECIDING_GAME_REACHED_11"
            mid_done = True
        if reason:
            intervals.append({"from_frame": cur_start[0], "from_s": cur_start[1],
                              "to_frame": e["frame"], "to_s": e["timestamp"],
                              "ends": mapping(swapped)})
            swapped = not swapped
            changes.append({"frame": e["frame"], "timestamp": e["timestamp"], "reason": reason,
                            "ends_after": mapping(swapped)})
            cur_start = (e["frame"], e["timestamp"])
    intervals.append({"from_frame": cur_start[0], "from_s": cur_start[1], "to_frame": None,
                      "to_s": None, "ends": mapping(swapped)})
    return {"absolute": bool(initial), "initial": initial, "changes": changes,
            "intervals": intervals,
            "note": None if initial else ("no initial ends were calibrated: ends are given "
                                          "relative to game 1")}


def align_rallies(winners: Sequence[Dict[str, Any]], rallies: Sequence[Dict[str, Any]]
                  ) -> List[Dict[str, Any]]:
    """Each settled rally winner to the LATEST rally that ended before the board changed and has no
    winner yet (the board trails its rally). rallies: [{rally_ref, start_s, end_s}]."""
    taken = set()
    out = []
    ordered = sorted((r for r in rallies if r.get("end_s") is not None), key=lambda r: r["end_s"])
    for w in sorted(winners, key=lambda x: x["timestamp"]):
        cand = [r for r in ordered if r["end_s"] <= w["timestamp"] and r["rally_ref"] not in taken]
        if not cand:
            out.append({**w, "rally_ref": None, "alignment": "NO_RALLY_BEFORE_THE_BOARD_CHANGE"})
            continue
        r = cand[-1]
        taken.add(r["rally_ref"])
        out.append({**w, "rally_ref": r["rally_ref"], "rally_start_s": r.get("start_s"),
                    "rally_end_s": r["end_s"], "board_lag_s": round(w["timestamp"] - r["end_s"], 3),
                    "alignment": "LATEST_ENDED_RALLY"})
    return out


def summarise(readings: Sequence[Dict[str, Any]], calibration: Dict[str, Any]
              ) -> Dict[str, Any]:
    rows = list(calibration["rows"])
    states = accept(readings, rows)
    evs = events(states, rows)
    counts: Dict[str, int] = {}
    for r in readings:
        counts[r.get("state")] = counts.get(r.get("state"), 0) + 1
    flagged = [e for e in evs if e["kind"] in (SCORE_JUMP, SCORE_CORRECTION, INCONSISTENT)
               or e.get("flag")]
    return {"rows": rows,
            "readings": {"total": len(readings), **counts},
            "history": [{"frame": s["frame"], "timestamp": s["timestamp"],
                         "cells": {r: list(s["key"][i]) for i, r in enumerate(rows)},
                         "game_no": s["cells"], "confirmed_by": s["confirmed_by"]}
                        for s in states],
            "events": evs, "flagged_events": flagged,
            "rally_winners": rally_winners(evs),
            "games": games(states, evs, rows),
            "ends": ends(evs, rows, calibration.get("initial_ends"),
                         states[0] if states else None)}
