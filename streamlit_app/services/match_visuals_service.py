"""
The data behind the match pages (Points, Court, Patterns, Film Room, AI Lab): `match_visuals/1`.
Every function reads stored results and returns plain data; nothing here runs a model, and a
figure the evidence cannot support is returned as UNSUPPORTED with the reason, never estimated.

    points(scoreboard, rallies)            score progression, rally winners, runs, clutch, lengths
    court(frames)                          per-player position heat, coverage, distance
    patterns(events, scoreboard)           stroke response matrix, openings, mix by game (model
                                           output, not validated)
    film(rallies, aligned, events)         the rally list and each rally's shot timeline
    lab(analysis, frames, scoreboard)      what each pipeline stage produced, and the OCR's own
                                           counts

Layout and reading of the pages follow COURTSIDE's web design (jayclim/BadmintonAI @5c356f05,
docs/WEBAPP_DESIGN.md, MIT, (c) 2026 J. Lim): score worm, rally-length win rates, clutch points,
movement heat, response matrix, film room, AI lab. Its numbers came from ShuttleSet labels and
BWF broadcasts; here they come only from this project's own outputs, and the shot-type figures
that need validated shot labels say so.

COURT FRAME. This project's court frame (origin far-left, y toward the near baseline, 6.1 x
13.4 m). The shuttle has no court position (the homography is the ground plane's), so no shuttle
point is ever placed on the court here.
"""
from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional, Sequence

from src.scoreboard import score_state as SS

SCHEMA = "match_visuals/1"
UNSUPPORTED = "UNSUPPORTED"
COURT_W, COURT_L = 6.1, 13.4
HEAT_BINS = (6, 13)                  # about 1 m cells
CLUTCH_FROM = 18
LENGTH_BUCKETS = (("short", 0.0, 5.0), ("mid", 5.0, 10.0), ("long", 10.0, 1e9))
NOT_VALIDATED = ("model output of the served stroke classifier; not validated against human "
                 "labels on this footage")


def _unsupported(reason: str) -> Dict[str, Any]:
    return {"state": UNSUPPORTED, "reason": reason}


def rally_inputs(rally_rows: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The rally service's rows in the shape the scoreboard alignment takes."""
    return [{"rally_ref": r["rally_ref"], "start_s": r.get("start_seconds"),
             "end_s": r.get("end_seconds"), "duration_s": r.get("duration_seconds"),
             "event_count": r.get("event_count")} for r in (rally_rows or {}).get("rallies") or []]


# ------------------------------------------------------------------------------- points
def points(scoreboard: Optional[Dict[str, Any]], rallies: Sequence[Dict[str, Any]]
           ) -> Dict[str, Any]:
    if not scoreboard:
        return {"schema": SCHEMA, "available": False,
                "reason": "no scoreboard reading for this analysis: calibrate and run the "
                          "scoreboard OCR in the AI Lab"}
    rows = scoreboard["rows"]
    winners = scoreboard.get("rally_winners") or []
    aligned = SS.align_rallies(winners, rallies) if rallies else [
        {**w, "rally_ref": None, "alignment": "NO_RALLIES_DETECTED"} for w in winners]
    by_ref = {r["rally_ref"]: r for r in rallies}
    progression: Dict[int, List[Dict[str, Any]]] = defaultdict(list)
    won = Counter()
    best_run = {r: 0 for r in rows}
    run_row, run_n = None, 0
    clutch = Counter()
    lengths = {r: {b[0]: {"won": 0, "played": 0} for b in LENGTH_BUCKETS} for r in rows}
    for i, w in enumerate(aligned):
        a, b = w["score_after"]
        progression[w["game_no"]].append({"n": len(progression[w["game_no"]]) + 1,
                                          rows[0]: a, rows[1]: b, "lead": a - b,
                                          "winner": w["winner"], "timestamp": w["timestamp"],
                                          "rally_ref": w.get("rally_ref")})
        won[w["winner"]] += 1
        run_n = run_n + 1 if w["winner"] == run_row else 1
        run_row = w["winner"]
        best_run[run_row] = max(best_run[run_row], run_n)
        before = (a - (w["winner"] == rows[0]), b - (w["winner"] == rows[1]))
        if max(before) >= CLUTCH_FROM:
            clutch[w["winner"]] += 1
        dur = (by_ref.get(w.get("rally_ref")) or {}).get("duration_s")
        if dur is not None:
            bucket = next(n for n, lo, hi in LENGTH_BUCKETS if lo <= dur < hi)
            for r in rows:
                lengths[r][bucket]["played"] += 1
            lengths[w["winner"]][bucket]["won"] += 1
    n_aligned = sum(1 for w in aligned if w.get("rally_ref"))
    return {"schema": SCHEMA, "available": True, "rows": rows,
            "games": scoreboard["games"], "progression": dict(progression),
            "rally_winners": aligned, "points_won": {r: won[r] for r in rows},
            "best_run": best_run, "clutch_points_won": {r: clutch[r] for r in rows},
            "clutch_rule": "points won when either score was %d or more before the rally"
                           % CLUTCH_FROM,
            "rally_length": (lengths if n_aligned else
                             _unsupported("no settled rally could be matched to a detected rally")),
            "rally_length_rule": "rally duration in seconds from the rally service "
                                 "(short < 5 s, mid 5-10 s, long > 10 s)",
            "aligned_rallies": n_aligned,
            "winners_and_errors_by_shot": _unsupported(
                "needs a validated shot type and outcome (winner, error, net, out) for each "
                "rally-ending shot; the project has neither"),
            "serve_and_receive": _unsupported(
                "needs who served each rally; the scoreboard does not show the server here"),
            "flagged_events": scoreboard.get("flagged_events") or [],
            "ends": scoreboard.get("ends")}


def score_line(scoreboard: Optional[Dict[str, Any]]) -> Optional[str]:
    """'21-18 · 15-21 · 21-19' from the scoreboard's games, or None without a reading."""
    if not scoreboard:
        return None
    g = scoreboard.get("games") or {}
    parts = ["%d-%d" % tuple(x["score"]) for x in g.get("completed") or []]
    cur = g.get("current")
    if cur and not cur.get("finished"):
        parts.append("%d-%d (in play)" % tuple(cur["score"]))
    return " · ".join(parts) or None


def points_csv(data: Dict[str, Any]) -> str:
    """The settled points as CSV, for the Reports page."""
    import csv
    import io
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["game", "score_after_" + data["rows"][0], "score_after_" + data["rows"][1],
                "winner", "board_changed_s", "rally_ref", "board_lag_s"])
    for p in data.get("rally_winners") or []:
        w.writerow([p["game_no"], p["score_after"][0], p["score_after"][1], p["winner"],
                    p["timestamp"], p.get("rally_ref") or "", p.get("board_lag_s") or ""])
    return buf.getvalue()


# -------------------------------------------------------------------------------- court
def _player_key(p: Dict[str, Any]) -> Optional[str]:
    if p.get("is_player") is False:
        return None
    pid = p.get("player_id")
    if pid:
        return str(pid)
    if "player_id" in p:
        # the loader annotated this frame with the canonical players and this detection is
        # none of them (a rejected detection: a line judge, a passer-by, a third in a half) -
        # it is not a player on this page either; the Players page lists it as a diagnostic
        return None
    tid = p.get("local_track_id")
    return None if tid is None else "track_%s" % tid


def court(frames: Sequence[Dict[str, Any]], fps: Optional[float] = None) -> Dict[str, Any]:
    nx, ny = HEAT_BINS
    heat: Dict[str, List[List[int]]] = {}
    last: Dict[str, Any] = {}
    dist = Counter()
    samples = Counter()
    for rec in frames:
        for p in rec.get("players") or []:
            key = _player_key(p)
            pos = p.get("court_position") or {}
            x, y = pos.get("x"), pos.get("y")
            if key is None or x is None or y is None:
                continue
            if not (-1.0 <= x <= COURT_W + 1.0 and -1.0 <= y <= COURT_L + 1.0):
                continue                      # off the court plane: not a court position
            grid = heat.setdefault(key, [[0] * nx for _ in range(ny)])
            gx = min(nx - 1, max(0, int(x / COURT_W * nx)))
            gy = min(ny - 1, max(0, int(y / COURT_L * ny)))
            grid[gy][gx] += 1
            samples[key] += 1
            prev = last.get(key)
            t = rec.get("timestamp_seconds")
            if prev and t is not None and prev[2] is not None and 0 < t - prev[2] <= 0.5:
                step = ((x - prev[0]) ** 2 + (y - prev[1]) ** 2) ** 0.5
                if step <= 3.0:               # a jump larger than any stride is a track error
                    dist[key] += step
            last[key] = (x, y, t)
    players = {}
    for key, grid in heat.items():
        cells = sum(1 for row in grid for v in row if v)
        share = cells / float(nx * ny)
        players[key] = {"heat": grid, "samples": samples[key],
                        "cells_visited": cells, "coverage_share": round(share, 3),
                        "coverage_pct": round(100 * share), "distance_m": round(dist[key], 1)}
    return {"schema": SCHEMA, "available": bool(players), "players": players,
            "bins": {"x": nx, "y": ny, "cells": nx * ny, "court_w_m": COURT_W,
                     "court_l_m": COURT_L, "dx_m": COURT_W / nx, "dy_m": COURT_L / ny},
            "frame": "project court frame: origin far-left, y toward the near baseline",
            "distance_rule": "sum of steps between samples at most 0.5 s apart and at most 3 m "
                             "long, from tracked court positions (not validated)",
            "landing_map": _unsupported(
                "shuttle landings are estimated only by the hitter/landing layers, which run in "
                "the evaluation scope; production has them off"),
            "reason": None if players else "no tracked player has a court position"}


# ----------------------------------------------------------------------------- patterns
def _named(e: Dict[str, Any]) -> Optional[str]:
    s = e.get("stroke")
    return s if s and s != "Unknown" else None


def patterns(events: Sequence[Dict[str, Any]], scoreboard: Optional[Dict[str, Any]] = None
             ) -> Dict[str, Any]:
    by_rally: Dict[Any, List[Dict[str, Any]]] = defaultdict(list)
    for e in events or []:
        key = e.get("rally_id")
        if key is not None:
            by_rally[key].append(e)
    response, openings, mix = Counter(), Counter(), Counter()
    named = 0
    for key, evs in by_rally.items():
        evs = sorted(evs, key=lambda e: e.get("frame_id") or 0)
        strokes = [_named(e) for e in evs]
        named += sum(1 for s in strokes if s)
        for a, b in zip(strokes, strokes[1:]):
            if a and b:
                response[(a, b)] += 1
        first = [s for s in strokes[:2] if s]
        if len(first) == 2:
            openings[tuple(first)] += 1
        for s in strokes:
            if s:
                mix[s] += 1
    if not named:
        return {"schema": SCHEMA, "available": False,
                "reason": "no stroke was named in this analysis (every contact is Unknown), so "
                          "there is no pattern to show"}
    labels = sorted({s for pair in response for s in pair} | set(mix))
    matrix = [[response.get((a, b), 0) for b in labels] for a in labels]
    return {"schema": SCHEMA, "available": True, "basis": NOT_VALIDATED,
            "labels": labels, "response_matrix": matrix,
            "openings": [{"first": k[0], "second": k[1], "count": v}
                         for k, v in openings.most_common(10)],
            "stroke_mix": dict(mix.most_common()), "named_strokes": named,
            "rallies": len(by_rally),
            "serve_types": _unsupported("the approved taxonomy has no high/low serve classes"),
            "trends_by_game": _unsupported(
                "needs strokes matched to games; the scoreboard games and the stroke events are "
                "not linked by rally in this analysis") if not scoreboard else
            {"state": "SEE_POINTS", "reason": "game boundaries are on the Points page"}}


# ---------------------------------------------------------------------------------- film
def fps_of(frames: Sequence[Dict[str, Any]]) -> Optional[float]:
    """The rate behind the records' own timestamps (timestamp = frame_index / fps)."""
    for rec in frames:
        t, i = rec.get("timestamp_seconds"), rec.get("frame_index")
        if t and i and t > 0:
            return round(i / t, 4)
    return None


def film(rallies: Sequence[Dict[str, Any]], aligned: Sequence[Dict[str, Any]],
         events: Sequence[Dict[str, Any]], fps: Optional[float]) -> Dict[str, Any]:
    by_ref = {w.get("rally_ref"): w for w in aligned or [] if w.get("rally_ref")}
    rows = []
    for r in rallies:
        w = by_ref.get(r["rally_ref"]) or {}
        t0, t1 = r.get("start_s"), r.get("end_s")
        shots = [e for e in events or [] if t0 is not None and t1 is not None and
                 e.get("timestamp_seconds") is not None and t0 <= e["timestamp_seconds"] <= t1]
        rows.append({"rally_ref": r["rally_ref"], "start_s": t0, "end_s": t1,
                     "duration_s": r.get("duration_s"),
                     "score_after": w.get("score_after"), "winner": w.get("winner"),
                     "start_frame": None if (t0 is None or not fps) else int(round(t0 * fps)),
                     "end_frame": None if (t1 is None or not fps) else int(round(t1 * fps)),
                     "shots": [{"timestamp_s": e.get("timestamp_seconds"),
                                "frame": e.get("frame_id"), "hitter": e.get("player_id"),
                                "stroke": e.get("stroke") or "Unknown",
                                "confidence": e.get("stroke_confidence")}
                               for e in sorted(shots, key=lambda e: e["timestamp_seconds"])]})
    return {"schema": SCHEMA, "available": bool(rows), "rallies": rows,
            "time_rule": "every time is the analysis's own timestamp (source frame index / fps); "
                         "the video player seeks to these seconds",
            "reason": None if rows else "the rally service found no rally in this analysis"}


# ----------------------------------------------------------------------------------- lab
def lab(analysis: Optional[Dict[str, Any]], frames: Sequence[Dict[str, Any]],
        scoreboard: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    analysis = analysis or {}
    n = len(frames)
    def count(pred):
        return sum(1 for r in frames if pred(r))
    stages = []
    for name, have in (
            ("players detected", lambda r: bool(r.get("players"))),
            ("court valid", lambda r: bool((r.get("court") or {}).get("valid"))),
            ("shuttle observed", lambda r: bool(r.get("shuttle"))),
            ("racket detected", lambda r: bool(r.get("rackets"))),
            ("pose present", lambda r: any(p.get("pose") for p in r.get("players") or []))):
        k = count(have)
        stages.append({"stage": name, "frames": k, "share": round(k / n, 3) if n else None})
    tracks = {p.get("local_track_id") for r in frames for p in r.get("players") or []
              if p.get("local_track_id") is not None}
    ocr = None
    if scoreboard:
        ocr = {"readings": scoreboard.get("readings"),
               "accepted_states": len(scoreboard.get("history") or []),
               "rally_winners": len(scoreboard.get("rally_winners") or []),
               "flagged_events": len(scoreboard.get("flagged_events") or []),
               "templates": scoreboard.get("templates"), "bounds": scoreboard.get("bounds"),
               "inspection": scoreboard.get("inspection") or []}
    return {"schema": SCHEMA, "frames": n, "stages": stages, "distinct_tracks": len(tracks),
            "stage_timing_ms": analysis.get("stage_timing") or {},
            "component_failures": analysis.get("component_failures") or {},
            "pipeline_stages": analysis.get("stages") or {},
            "accuracy": _unsupported("no human ground truth exists for this footage, so no "
                                     "detection, tracking or classification accuracy is shown"),
            "ocr": ocr}
