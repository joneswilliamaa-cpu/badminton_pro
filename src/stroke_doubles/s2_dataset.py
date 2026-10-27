"""
The S² Doubles Dataset, read for this project (`s2_doubles_adapter/1`).

    source   https://github.com/HuangYuHsien/S2DoublesDataset
    pinned   c9168210e13f4869cbc8ebf47f9bc671b056cbab (2023-04-17)
    local    a clone OUTSIDE the working copy (default: the per-user application-data folder,
             badminton_pro/external_datasets/S2DoublesDataset); never inside the repository

WHAT THE REPOSITORY HOLDS (verified at the pinned commit; nothing else is assumed)
    Match.csv                  3 doubles matches: event, round, date, sets, the four players' NAMES,
                               the team on the down court in set 1, a video->court-image homography
                               and the court corners in video pixels
    Match NNN/RallySeg.csv     per rally: score key, the players on the up / down court (NAMES),
                               start / end frame, a video-problem flag
    Match NNN/label/setK.csv   per shot: rally, ball_round, time, start / end frame, hitter A-D,
                               serve / return / dead-ball, stroke type (Chinese), backhand, hit
                               height, hit and landing points and all four players' feet (video px),
                               loss / score reasons, a flaw flag and an undocumented `db` column
    Match NNN/tracknet/*.csv   per rally: TrackNet shuttle (x, y) by frame offset from the rally
                               start; undetected frames are absent
    NO VIDEO. The README says the videos "could be fetched from BWF YouTube channel"; none is
    fetched here.

NAMES NEVER LEAVE THIS MODULE
    Player names (Match.csv, RallySeg.csv) are used only in memory to tell which TEAM is on which
    court half, and to detect the same player in two matches (a pseudonymous hash). Every output
    carries `s2_m001`-style match refs, teams AB / CD, players A-D and `pl_<hash>` keys only.

DATASET IDENTITY IS NOT A TRACK
    A-D are the dataset's players. A runtime tracker id is attached only by `map_slots_to_tracks`,
    and only as VERIFIED when one track's foot point is uniquely close to the labelled feet AND the
    slot -> track pairing is consistent across the whole rally. Until then `track_id` is None with
    `track_mapping_status: UNMAPPED_NO_VIDEO`.

USE IS GATED (`require_use`)
    allowed: `inspect` (metadata and statistics) and `local_prepare` (non-distributable files
    outside the repository). Refused: `train`, `evaluate`, `distribute`, `production`. The source
    has NO licence file, and its video is BWF broadcast footage, which this project treats as
    LICENSE_BLOCKED. Unblocking needs a declared licence AND a RIGHTS_CLEARED decision per video
    in the footage rights review log, and production additionally needs the owner's approval.
"""
from __future__ import annotations

import collections
import csv
import hashlib
import math
import os
import re
import subprocess
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

VERSION = "s2_doubles_adapter/1"
EVENT_SCHEMA = "s2_doubles_event/1"
SOURCE = {
    "name": "S2 Doubles Dataset (S²-Labeling doubles)",
    "repository": "https://github.com/HuangYuHsien/S2DoublesDataset",
    "commit": "c9168210e13f4869cbc8ebf47f9bc671b056cbab",
    "commit_date": "2023-04-17",
    "attribution": "S² Doubles Dataset, HuangYuHsien/S2DoublesDataset (GitHub), commit c9168210; "
                   "doubles labelling method based on S²-Labeling",
    "code_or_data_licence": "NONE_DECLARED: no LICENSE file at the pinned commit; the README's "
                            "'shared with the community to facilitate further research' is not a "
                            "licence grant",
    "source_video": "BWF YouTube channel broadcasts (per the README); NOT in the repository; NOT "
                    "fetched",
    "source_video_rights": "RIGHTS_REVIEW_REQUIRED - BWF broadcast footage is LICENSE_BLOCKED for "
                           "production in this project (reports/bfmd_rights_assessment.md)",
}
FPS_DECLARED = 30.0                     # README: "The FPS of video should be 30 FPS"
COURT_IMAGE_CORNERS = [(27, 100), (339, 100), (339, 784), (27, 784)]   # README, doubles_court.png
COURT_W_M, COURT_L_M = 6.10, 13.40
TEAMS = {"A": "AB", "B": "AB", "C": "CD", "D": "CD"}
PLAYERS = ("A", "B", "C", "D")
SERVER = {"1": "SERVE", "2": "RETURN", "3": "DEAD_BALL"}
HEIGHT = {"1": "OVER_NET", "2": "BELOW_NET"}
NAME_COLUMNS = ("name", "win_A", "win_B", "lose_C", "lose_D")
# the source's stroke vocabulary (observed at the pinned commit) with a descriptive gloss only
GLOSS = {"網前小球": "net_shot (S² term)", "平球": "drive", "挑球": "lift", "殺球": "smash",
         "推撲球": "push_or_rush (merged in S²)", "發短球": "short_serve", "切球": "drop",
         "防守回抽": "defensive_drive", "發長球": "long_serve", "放小球": "net_drop",
         "擋小球": "block", "小平球": "small_drive", "長球": "clear",
         "防守回挑": "defensive_lift", "後場抽平球": "rear_court_drive"}
ALLOWED_USES = ("inspect", "local_prepare")
BLOCKED_USES = ("train", "evaluate", "distribute", "production")


class UsageBlocked(PermissionError):
    pass


def default_path() -> str:
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local",
                                                          "share")
    return os.path.join(base, "badminton_pro", "external_datasets", "S2DoublesDataset")


def require_use(use: str) -> None:
    """The only gate for using S² data. Nothing in this module can clear the blocked uses."""
    if use in ALLOWED_USES:
        return
    if use not in BLOCKED_USES:
        raise UsageBlocked("unknown use %r" % use)
    reasons = ["LICENCE_NOT_DECLARED_AT_PINNED_COMMIT",
               "SOURCE_VIDEO_IS_BWF_BROADCAST_RIGHTS_REVIEW_REQUIRED",
               "NO_RIGHTS_CLEARED_DECISION_FOR_ANY_S2_VIDEO"]
    if use == "production":
        reasons.append("PRODUCTION_REQUIRES_SEPARATE_OWNER_APPROVAL")
    raise UsageBlocked("S² use %r is blocked: %s" % (use, ", ".join(reasons)))


# ------------------------------------------------------------------ reading
def _rows(path: str) -> List[Dict[str, str]]:
    with open(path, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _pkey(name: str) -> str:
    return "pl_" + hashlib.sha256(re.sub(r"\s+", " ", name.strip().casefold()).encode()
                                  ).hexdigest()[:10]


def verify_source(path: str) -> Dict[str, Any]:
    """Is `path` the pinned S² commit, outside the repository, with the expected layout?"""
    problems = []
    root = os.path.normcase(os.path.abspath(os.path.dirname(os.path.dirname(
        os.path.dirname(os.path.abspath(__file__))))))
    if os.path.normcase(os.path.abspath(path)).startswith(root + os.sep):
        problems.append("SOURCE_INSIDE_THE_REPOSITORY")
    if not os.path.isfile(os.path.join(path, "Match.csv")):
        return {"ok": False, "problems": problems + ["MATCH_CSV_MISSING"], "commit": None}
    commit = None
    try:
        commit = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], capture_output=True,
                                text=True, timeout=20).stdout.strip() or None
    except (OSError, subprocess.SubprocessError):
        pass
    if commit != SOURCE["commit"]:
        problems.append("COMMIT_NOT_PINNED:%s" % commit)
    try:
        dirty = subprocess.run(["git", "-C", path, "status", "--porcelain"], capture_output=True,
                               text=True, timeout=20).stdout.strip()
        if dirty:
            problems.append("WORKING_COPY_MODIFIED")
    except (OSError, subprocess.SubprocessError):
        problems.append("GIT_STATUS_UNAVAILABLE")
    return {"ok": not problems, "problems": problems, "commit": commit}


def load(path: str) -> Dict[str, Any]:
    """Every annotation at `path`, with names replaced in memory. Raises on a missing Match.csv."""
    matches = []
    for i, m in enumerate(_rows(os.path.join(path, "Match.csv")), start=1):
        ref = "s2_m%03d" % int(m.get("id") or i)
        folder = os.path.join(path, "Match %03d" % int(m.get("id") or i))
        names = {p: (m.get(c) or "") for p, c in zip(PLAYERS, ("win_A", "win_B", "lose_C",
                                                               "lose_D"))}
        team_of_name = {}
        for p, n in names.items():
            team_of_name[n.strip().casefold()] = TEAMS[p]
        try:
            H = [[float(v) for v in row] for row in
                 __import__("json").loads(m.get("homography_matrix") or "null")]
        except (ValueError, TypeError):
            H = None
        rally_seg = []
        seg_path = os.path.join(folder, "RallySeg.csv")
        for r in (_rows(seg_path) if os.path.isfile(seg_path) else []):
            rally_seg.append({"key": r.get("Score"), "start": _int(r.get("Start")),
                              "end": _int(r.get("End")),
                              "up_team": _team_on(r.get("UpCourt"), team_of_name),
                              "down_team": _team_on(r.get("DownCourt"), team_of_name),
                              "video_problem": r.get("Comment") == "1"})
        shots = []
        for lf in sorted(os.listdir(os.path.join(folder, "label"))) if os.path.isdir(
                os.path.join(folder, "label")) else []:
            mset = re.match(r"set(\d+)\.csv$", lf)
            if not mset:
                continue
            for r in _rows(os.path.join(folder, "label", lf)):
                shots.append({"set": int(mset.group(1)), **{k: v for k, v in r.items()}})
        tracknet = {}
        tdir = os.path.join(folder, "tracknet")
        for tf in sorted(os.listdir(tdir)) if os.path.isdir(tdir) else []:
            if tf.endswith(".csv"):
                tracknet[tf[:-4]] = [(_int(r.get("index")), _float(r.get("x")),
                                      _float(r.get("y"))) for r in _rows(os.path.join(tdir, tf))]
        matches.append({"match_ref": ref, "event": m.get("event"), "round": m.get("round"),
                        "year": _int(m.get("year")), "sets": _int(m.get("set")),
                        "downcourt_set1": "AB" if m.get("downcourt") == "0" else (
                            "CD" if m.get("downcourt") == "1" else None),
                        "homography": H,
                        "players": {p: _pkey(n) for p, n in names.items()},
                        "rally_seg": rally_seg, "shots": shots, "tracknet": tracknet})
    return {"version": VERSION, "source": dict(SOURCE), "path_is_external": True,
            "matches": matches}


def _int(v) -> Optional[int]:
    try:
        return int(str(v).strip())
    except (TypeError, ValueError):
        return None


def _float(v) -> Optional[float]:
    try:
        x = float(str(v).strip())
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _team_on(cell: Optional[str], team_of_name: Dict[str, str]) -> Optional[str]:
    """The team whose two players are named in an Up/DownCourt cell - or None."""
    text = (cell or "").casefold()
    teams = {t for n, t in team_of_name.items() if n and n in text}
    return next(iter(teams)) if len(teams) == 1 else None


def _hms(t: Optional[str]) -> Optional[int]:
    m = re.fullmatch(r"(\d+):(\d{2}):(\d{2})", (t or "").strip())
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else None


def to_court_m(H, x, y) -> Optional[Tuple[float, float]]:
    """Video pixels -> metres on the doubles court (x 0..6.10 left->right, y 0..13.40 far->near),
    through S²'s homography to its court image (corners (27,100)-(339,784) px)."""
    if H is None or x is None or y is None:
        return None
    u = H[0][0] * x + H[0][1] * y + H[0][2]
    v = H[1][0] * x + H[1][1] * y + H[1][2]
    w = H[2][0] * x + H[2][1] * y + H[2][2]
    if not w:
        return None
    (x0, y0), (x1, _), (_, y1) = COURT_IMAGE_CORNERS[0], COURT_IMAGE_CORNERS[1], \
        COURT_IMAGE_CORNERS[2]
    return ((u / w - x0) / (x1 - x0) * COURT_W_M, (v / w - y0) / (y1 - y0) * COURT_L_M)


# ------------------------------------------------------------------ events
def _rally_of(match: Dict[str, Any], set_no: int, shots: Sequence[Dict[str, str]]):
    last = shots[-1]
    key = "%d_%02d_%02d" % (set_no, _int(last.get("roundscore_AB")) or 0,
                            _int(last.get("roundscore_CD")) or 0)
    return next((r for r in match["rally_seg"] if r["key"] == key), None), key


def to_events(ds: Dict[str, Any]) -> List[Dict[str, Any]]:
    """One `s2_doubles_event/1` per labelled shot. Source labels are kept verbatim; nothing is
    mapped to the production taxonomy; no track id is attached."""
    out = []
    for m in ds["matches"]:
        by_rally = collections.OrderedDict()
        for s in m["shots"]:
            by_rally.setdefault((s["set"], _int(s.get("rally"))), []).append(s)
        for (set_no, rally_no), shots in by_rally.items():
            seg, key = _rally_of(m, set_no, shots)
            for s in shots:
                sf, ef = _int(s.get("start_frame")), _int(s.get("end_frame"))
                hitter = s.get("player") if s.get("player") in PLAYERS else None
                team = TEAMS.get(hitter)
                side = None
                if seg is not None and team is not None and seg["up_team"] in ("AB", "CD"):
                    side = "FAR" if seg["up_team"] == team else "NEAR"
                feet = {p: (_float(s.get("player_%s_x" % p)), _float(s.get("player_%s_y" % p)))
                        for p in PLAYERS}
                flags = []
                if s.get("flaw") == "1":
                    flags.append("SOURCE_FLAW_FLAG")
                if seg is not None and seg["video_problem"]:
                    flags.append("RALLY_VIDEO_PROBLEM_FLAG")
                out.append({
                    "schema": EVENT_SCHEMA, "source": "S2", "source_commit": SOURCE["commit"],
                    "match_ref": m["match_ref"], "set": set_no, "rally_key": key,
                    "rally_index": rally_no, "ball_round": _int(s.get("ball_round")),
                    "frame_index": sf, "end_frame": ef,
                    "frame_semantics": "S² 'shot start' frame; not a validated contact frame",
                    "timestamp_s": None if sf is None else round(sf / FPS_DECLARED, 4),
                    "fps_declared": FPS_DECLARED,
                    "dataset_player": hitter, "team": team, "side": side,
                    "player_key": m["players"].get(hitter) if hitter else None,
                    "track_id": None, "track_mapping_status": "UNMAPPED_NO_VIDEO",
                    "stroke_source_label": s.get("ball_type") or None,
                    "stroke_gloss": GLOSS.get(s.get("ball_type") or ""),
                    "stroke_production_label": None, "production_mapping": "NOT_MAPPED",
                    "shot_kind": SERVER.get(s.get("server")),
                    "rally_end": s.get("server") == "3",
                    "backhand": {"0": False, "1": True}.get(s.get("backhand")),
                    "hit_height": HEIGHT.get(s.get("hit_height")),
                    "feet_px": {p: list(v) if None not in v else None for p, v in feet.items()},
                    "feet_court_m": {p: (None if None in v else
                                         _round2(to_court_m(m["homography"], *v)))
                                     for p, v in feet.items()},
                    "hit_point_px": [_float(s.get("hit_x")), _float(s.get("hit_y"))],
                    "uncertainty_flags": flags})
    return out


def _round2(t):
    return None if t is None else [round(t[0], 3), round(t[1], 3)]


# ------------------------------------------------------------------ validation
def validate(ds: Dict[str, Any]) -> Dict[str, Any]:
    """Counts and every inconsistency found. Reports; never repairs."""
    rep: Dict[str, Any] = {"version": VERSION, "source": dict(SOURCE), "matches": []}
    tot = collections.Counter()
    classes, hitters = collections.Counter(), collections.Counter()
    for m in ds["matches"]:
        mr = {"match_ref": m["match_ref"], "event": m["event"], "sets": m["sets"],
              "rallies_in_rallyseg": len(m["rally_seg"]), "homography": m["homography"] is not None}
        shots = m["shots"]
        mr["shots"] = len(shots)
        empties = collections.Counter(k for s in shots for k, v in s.items()
                                      if k not in ("set",) and (v is None or v == ""))
        mr["empty_fields"] = dict(sorted(empties.items()))
        bad_codes = collections.Counter()
        for s in shots:
            if s.get("player") not in PLAYERS:
                bad_codes["player"] += 1
            if s.get("server") not in SERVER:
                bad_codes["server"] += 1
            for k in ("hit_height", "return_height"):
                if s.get(k) not in HEIGHT and s.get(k) not in ("", None):
                    bad_codes[k + "=" + str(s.get(k))] += 1
            if s.get("ball_type") not in GLOSS:
                bad_codes["ball_type_unknown"] += 1
            if s.get("db") not in ("0", "", None):
                bad_codes["db_nonzero"] += 1
        mr["invalid_codes"] = dict(bad_codes)
        ts = collections.Counter()
        by_rally = collections.OrderedDict()
        for s in shots:
            by_rally.setdefault((s["set"], _int(s.get("rally"))), []).append(s)
        mr["rallies_in_labels"] = len(by_rally)
        no_end, side_mismatch, side_checked = 0, 0, 0
        for (set_no, _), rs in by_rally.items():
            seg, _key = _rally_of(m, set_no, rs)
            if not any(s.get("server") == "3" for s in rs):
                no_end += 1
            prev = None
            for s in rs:
                sf, ef, t = _int(s.get("start_frame")), _int(s.get("end_frame")), _hms(s.get("time"))
                if sf is None or ef is None:
                    ts["frame_missing_or_not_integer"] += 1
                    continue
                if ef < sf:
                    ts["end_before_start"] += 1
                if t is None:
                    ts["time_unparseable"] += 1
                elif abs(sf / FPS_DECLARED - t) >= 1.0:
                    ts["time_disagrees_with_frame_by_1s_or_more"] += 1
                if prev is not None and sf < prev:
                    ts["not_monotonic_in_rally"] += 1
                prev = sf
                if seg is None:
                    ts["rally_not_in_rallyseg"] += 1
                elif not (seg["start"] <= sf <= seg["end"]):
                    ts["outside_rallyseg_span"] += 1
                hitter = s.get("player")
                if seg is not None and seg["up_team"] and hitter in PLAYERS and m["homography"]:
                    cm = to_court_m(m["homography"], _float(s.get("player_%s_x" % hitter)),
                                    _float(s.get("player_%s_y" % hitter)))
                    if cm is not None:
                        side_checked += 1
                        far_by_team = seg["up_team"] == TEAMS[hitter]
                        if far_by_team != (cm[1] < COURT_L_M / 2):
                            side_mismatch += 1
        mr["timestamp_problems"] = dict(ts)
        mr["rallies_without_dead_ball_row"] = no_end
        mr["hitter_side_checked"] = side_checked
        mr["hitter_side_team_vs_position_mismatch"] = side_mismatch
        mr["rallies_with_unresolved_court_team"] = sum(1 for r in m["rally_seg"]
                                                      if r["up_team"] is None)
        mr["rallies_flagged_video_problem"] = sum(1 for r in m["rally_seg"] if r["video_problem"])
        tn_keys = set(m["tracknet"])
        seg_keys = {r["key"] for r in m["rally_seg"]}
        cov = []
        out_of_span = 0
        for r in m["rally_seg"]:
            pts = m["tracknet"].get(r["key"]) or []
            n = (r["end"] - r["start"] + 1) if None not in (r["start"], r["end"]) else 0
            cov.append(len(pts) / n if n > 0 else 0.0)
            out_of_span += sum(1 for i, _, _ in pts if i is None or i < 0 or i > n)
        mr["tracknet"] = {"files": len(tn_keys), "rallies_without_file": len(seg_keys - tn_keys),
                          "files_without_rally": len(tn_keys - seg_keys),
                          "median_detected_frame_fraction": round(sorted(cov)[len(cov) // 2], 3)
                          if cov else None,
                          "indices_outside_rally_span": out_of_span}
        mr["hitter_distribution"] = dict(sorted(collections.Counter(s.get("player")
                                                                    for s in shots).items()))
        mr["class_distribution"] = dict(collections.Counter(s.get("ball_type")
                                                            for s in shots).most_common())
        rep["matches"].append(mr)
        tot["shots"] += len(shots)
        tot["rallies"] += len(by_rally)
        classes.update(s.get("ball_type") for s in shots)
        hitters.update(s.get("player") for s in shots)
    rep["totals"] = {"matches": len(ds["matches"]), **tot}
    rep["class_distribution"] = dict(classes.most_common())
    rep["hitter_distribution"] = dict(sorted(hitters.items()))
    rep["player_overlap"] = player_groups(ds)
    return rep


# ------------------------------------------------------------------ leakage-safe splits
def player_groups(ds: Dict[str, Any]) -> Dict[str, Any]:
    """Matches that share a player (pseudonymous key) belong together: splitting them across
    partitions would leak a player's style even though the frames differ."""
    parent = {m["match_ref"]: m["match_ref"] for m in ds["matches"]}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    owner: Dict[str, str] = {}
    shared = []
    for m in ds["matches"]:
        for p in m["players"].values():
            if p in owner and find(owner[p]) != find(m["match_ref"]):
                shared.append(sorted((owner[p], m["match_ref"])))
                parent[find(m["match_ref"])] = find(owner[p])
            owner.setdefault(p, m["match_ref"])
    groups = collections.defaultdict(list)
    for m in ds["matches"]:
        groups[find(m["match_ref"])].append(m["match_ref"])
    return {"groups": sorted(sorted(v) for v in groups.values()),
            "matches_sharing_players": sorted({tuple(x) for x in shared})}


def split_by_match(ds: Dict[str, Any], assignment: Dict[str, str]) -> Dict[str, Any]:
    """Partition whole matches (never shots or frames) by an EXPLICIT assignment, and refuse one
    that puts two matches sharing a player in different partitions. Local preparation only."""
    require_use("local_prepare")
    refs = [m["match_ref"] for m in ds["matches"]]
    problems = ["MATCH_NOT_ASSIGNED:%s" % r for r in refs if assignment.get(r) not in
                ("TRAIN", "DEV", "HELDOUT")]
    for g in player_groups(ds)["groups"]:
        parts = {assignment.get(r) for r in g}
        if len(parts) > 1:
            problems.append("PLAYER_SHARED_ACROSS_PARTITIONS:%s" % "+".join(g))
    counts = collections.defaultdict(collections.Counter)
    for m in ds["matches"]:
        part = assignment.get(m["match_ref"])
        counts[part]["matches"] += 1
        counts[part]["shots"] += len(m["shots"])
    return {"ok": not problems, "problems": problems,
            "partitions": {k: dict(v) for k, v in counts.items()},
            "unit": "MATCH (and every match sharing a player with it)"}


# ------------------------------------------------------------------ identity mapping
def map_slots_to_tracks(events: Sequence[Dict[str, Any]], records_by_frame: Dict[int, dict],
                        max_box_heights: float = 0.5, min_margin_box_heights: float = 0.15
                        ) -> List[Dict[str, Any]]:
    """Attach a runtime track to each event's hitter ONLY when verified:
       1. at the event frame, the track whose foot point is nearest the labelled hitter's feet is
          within `max_box_heights` of its own box height, and the runner-up is at least
          `min_margin_box_heights` farther (unique; the same declared 0.15 box-height margin the
          hitter-attribution rule uses);
       2. within one rally, every dataset player maps to one track and every track to one player.
    Anything else keeps track_id None with the reason. Declared engineering defaults, untuned;
    the inputs (runtime records on the source video) do not exist for S² today."""
    out = [dict(e) for e in events]
    per_rally = collections.defaultdict(list)
    for i, e in enumerate(out):
        rec = records_by_frame.get(e.get("frame_index"))
        feet = (e.get("feet_px") or {}).get(e.get("dataset_player") or "")
        if rec is None:
            e.update(track_id=None, track_mapping_status="NO_RUNTIME_RECORD")
            continue
        if not feet:
            e.update(track_id=None, track_mapping_status="NO_LABELLED_FEET")
            continue
        cands = []
        for p in rec.get("players") or []:
            tid, fp, bb = p.get("local_track_id"), p.get("foot_image_xy"), p.get("bbox")
            if not isinstance(tid, int) or not fp or not bb:
                continue
            h = float(bb[3]) - float(bb[1])
            if h <= 0:
                continue
            cands.append((math.hypot(fp[0] - feet[0], fp[1] - feet[1]) / h, tid))
        cands.sort()
        if not cands or cands[0][0] > max_box_heights:
            e.update(track_id=None, track_mapping_status="NO_TRACK_NEAR_LABELLED_FEET")
        elif len(cands) > 1 and cands[1][0] - cands[0][0] < min_margin_box_heights:
            e.update(track_id=None, track_mapping_status="AMBIGUOUS")
        else:
            e.update(track_id=cands[0][1], track_mapping_status="CANDIDATE")
            per_rally[(e["match_ref"], e["set"], e["rally_key"])].append(i)
    for idx in per_rally.values():
        p2t, t2p = collections.defaultdict(set), collections.defaultdict(set)
        for i in idx:
            p2t[out[i]["dataset_player"]].add(out[i]["track_id"])
            t2p[out[i]["track_id"]].add(out[i]["dataset_player"])
        for i in idx:
            e = out[i]
            if len(p2t[e["dataset_player"]]) > 1 or len(t2p[e["track_id"]]) > 1:
                e.update(track_id=None, track_mapping_status="CONFLICT_IN_RALLY")
            else:
                e["track_mapping_status"] = "VERIFIED"
    return out


# ------------------------------------------------------------------ BST compatibility
def bst_label_compatibility(source_labels: Iterable[str]) -> Dict[str, Any]:
    """Which S² stroke labels exist VERBATIM in BST's ShuttleSet label spaces (src/stroke_bst).
    BST's 17 -> 12 merge rule is not published in its code, so no merge is applied here."""
    from src.stroke_bst import labels as BL
    t17 = {x.split("_", 1)[1] for x in BL.SHUTTLESET_35 if x != BL.UNKNOWN_SOURCE}
    t12 = {x.split("_", 1)[1] for x in BL.SHUTTLESET_MERGED_25 if x != BL.UNKNOWN_SOURCE}
    out = {}
    for lab in sorted(set(source_labels)):
        out[lab] = {"gloss": GLOSS.get(lab), "in_bst_shuttleset_35": lab in t17,
                    "in_bst_shuttleset_merged_25": lab in t12}
    return out
