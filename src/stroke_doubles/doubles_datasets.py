"""
Doubles-suitability inspection of BFMD and FineBadminton-20K (`doubles_dataset_inspection/1`).
Reads the LOCAL copies only; fetches nothing; writes nothing; never outputs a player name.

    BFMD              dataset/BFMD_data (the authors' package; 12 singles + 7 doubles matches)
    FineBadminton-20K badminton_dataset/raw/finebadminton (iLearn-Lab @ 72cae601; 70 annotation
                      files, a subset of the videos)

EVERY NUMBER IS ONE OF
    measured     counted here from the files
    documented   stated by the dataset's own README / card, not re-counted here
    unavailable  cannot be measured from what is held (e.g. pose without a video run)

WHAT IS CHECKED
    matches, doubles matches, videos (present locally, size, frame count / fps from container
    metadata), rallies, hit events; per hit: a hitter identity among four players (person, not
    court half) and a stroke label - and whether BOTH exist on the same event; timestamp defects
    (end < start, outside the rally, beyond the video, non-monotonic), duplicate events, hits inside
    replay intervals; which per-player annotation layers (pose, boxes, shuttle) exist per match.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import json
import os
import re
from typing import Any, Dict, List, Optional

VERSION = "doubles_dataset_inspection/1"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BFMD_DIR = os.path.join(ROOT, "dataset", "BFMD_data")
FB_DIR = os.path.join(ROOT, "badminton_dataset", "raw", "finebadminton")
BFMD_LAYERS = ("metadata", "court", "court_perframe", "player_bbox", "pose", "shuttle",
               "shot_type", "caption", "hits_doubles", "hit_inferred")


def _ref(prefix: str, name: str) -> str:
    return "%s_%s" % (prefix, hashlib.sha256(name.encode("utf-8")).hexdigest()[:10])


def video_meta(path: str) -> Dict[str, Any]:
    """Container metadata only (no frame is decoded): presence, size, frame count, fps, size."""
    if not os.path.isfile(path):
        return {"present": False}
    out = {"present": True, "bytes": os.path.getsize(path), "symlink": os.path.islink(path)}
    try:
        import cv2
        cap = cv2.VideoCapture(path)
        out.update(frames=int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or None,
                   fps=round(cap.get(cv2.CAP_PROP_FPS), 3) or None,
                   width=int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)) or None,
                   height=int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT)) or None)
        cap.release()
    except Exception as exc:                                              # noqa: BLE001
        out["metadata_error"] = type(exc).__name__
    return out


# ------------------------------------------------------------------ BFMD
def _timeline(path: str) -> List[Dict[str, Any]]:
    d = json.load(open(path, encoding="utf-8"))
    task = d[0] if isinstance(d, list) else d
    out = []
    for r in (task.get("annotations") or [{}])[0].get("result") or []:
        v = r.get("value") or {}
        for lab in v.get("timelinelabels") or []:
            for rg in v.get("ranges") or []:
                out.append({"label": lab, "start": rg.get("start"), "end": rg.get("end")})
    return out


def bfmd_doubles(base: str = BFMD_DIR, probe_video: bool = True) -> Dict[str, Any]:
    hd = os.path.join(base, "annotations", "hits_doubles")
    if not os.path.isdir(hd):
        return {"available": False, "reason": "NO_HITS_DOUBLES_FOLDER"}
    matches = []
    for f in sorted(glob.glob(os.path.join(hd, "*.json"))):
        name = os.path.splitext(os.path.basename(f))[0]
        tl = _timeline(f)
        lab = collections.Counter(t["label"] for t in tl)
        rallies = sorted((t["start"], t["end"]) for t in tl if t["label"] == "Rally")
        replays = [(t["start"], t["end"]) for t in tl if t["label"] == "replay"]
        hits = sorted(t["start"] for t in tl if t["label"] == "hit")
        dup = sum(c - 1 for c in collections.Counter(hits).values() if c > 1)
        near_dup = sum(1 for a, b in zip(hits, hits[1:]) if 0 < b - a <= 5)
        in_rally = sum(1 for h in hits if any(s <= h <= e for s, e in rallies))
        in_replay = sum(1 for h in hits if any(s <= h <= e for s, e in replays))
        ranges_bad = sum(1 for t in tl if t["start"] is None or t["end"] is None or
                         t["end"] < t["start"])
        layers = {l: os.path.isfile(os.path.join(base, "annotations", l, name + ".json")) or
                  bool(glob.glob(os.path.join(base, "annotations", l, name + "*")))
                  for l in BFMD_LAYERS}
        vid = video_meta(os.path.join(base, "videos_doubles", name + ".mp4")) if probe_video \
            else {"present": os.path.isfile(os.path.join(base, "videos_doubles", name + ".mp4"))}
        beyond = sum(1 for h in hits if vid.get("frames") and h >= vid["frames"])
        matches.append({
            "match_ref": _ref("bfmd_d", name), "format": "DOUBLES",
            "labels": dict(lab), "rallies": len(rallies), "hits": len(hits),
            "hits_inside_a_rally_interval": in_rally, "hits_outside_any_rally": len(hits) - in_rally,
            "hits_inside_a_replay_interval": in_replay,
            "duplicate_hit_frames": dup, "hits_within_5_frames_of_the_previous": near_dup,
            "ranges_invalid": ranges_bad, "hits_beyond_video_end": beyond,
            "hitter_identity_labels": 0, "stroke_labels": 0,
            "annotation_layers_present": {k: v for k, v in layers.items() if v},
            "video": vid})
    tot = collections.Counter()
    for m in matches:
        for k in ("rallies", "hits", "hits_outside_any_rally", "hits_inside_a_replay_interval",
                  "duplicate_hit_frames", "hits_within_5_frames_of_the_previous",
                  "ranges_invalid", "hits_beyond_video_end"):
            tot[k] += m[k]
    return {"available": True, "matches": matches,
            "totals": {"doubles_matches": len(matches), **tot,
                       "events_with_four_player_hitter_identity": 0,
                       "events_with_stroke_label": 0,
                       "events_with_both": 0,
                       "videos_present": sum(1 for m in matches if m["video"].get("present"))},
            "why_zero": "hits_doubles carries generic `hit` / `bounce` / `net_hit` moments only; "
                        "no hitter field and no shot type (BFMD README section 7), and no pose, "
                        "player-box, shuttle, court or metadata layer exists for the doubles "
                        "matches"}


def bfmd_singles_summary(base: str = BFMD_DIR) -> Dict[str, Any]:
    hi = os.path.join(base, "annotations", "hit_inferred")
    n_files = n_hits = 0
    types = collections.Counter()
    for f in sorted(glob.glob(os.path.join(hi, "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        n_files += 1
        for h in d.get("hits") or []:
            n_hits += 1
            types[h.get("shot_type")] += 1
    return {"singles_matches_with_hit_inferred": n_files, "hits": n_hits,
            "shot_types": dict(types.most_common())}


# ------------------------------------------------------------------ leakage groups
def _groups(members: Dict[str, List[str]]) -> List[List[str]]:
    """Connected components of items that share any key (union-find)."""
    parent = {m: m for m in members}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    owner: Dict[str, str] = {}
    for m, keys in members.items():
        for k in keys:
            if k in owner:
                parent[find(m)] = find(owner[k])
            else:
                owner[k] = m
    out = collections.defaultdict(list)
    for m in members:
        out[find(m)].append(m)
    return sorted(sorted(v) for v in out.values())


_ROUND = re.compile(r"-(QF|SF|F|R\d+|R16|R32)$")
_TAIL = re.compile(r"(-[A-Z]{3}(-\d+)?)$")


def bfmd_team_keys(match_name: str) -> List[str]:
    """Two pseudonymous team keys from a BFMD doubles file name
    ('<Tournament>-<year>-<team>-vs.-<team>-<round>'); seeds, country codes and round removed."""
    body = re.split(r"-\d{4}-", match_name, maxsplit=1)[-1]
    left, _, right = body.partition("-vs.-")
    right = _ROUND.sub("", right)
    keys = []
    for t in (left, right):
        t = _TAIL.sub("", t.strip())
        t = _TAIL.sub("", t)
        keys.append(_ref("team", re.sub(r"[\s-]+", "-", t.strip(" -").casefold())))
    return keys


def bfmd_doubles_groups(base: str = BFMD_DIR) -> Dict[str, Any]:
    names = [os.path.splitext(os.path.basename(f))[0] for f in
             sorted(glob.glob(os.path.join(base, "annotations", "hits_doubles", "*.json")))]
    members = {_ref("bfmd_d", n): bfmd_team_keys(n) for n in names}
    return {"groups": _groups(members),
            "matches": len(members), "teams": len({k for v in members.values() for k in v})}


def fb_player_groups(base: str = FB_DIR) -> Dict[str, Any]:
    members = {}
    for f in sorted(glob.glob(os.path.join(base, "annotations", "*.json"))):
        vid_id = re.sub(r"_updated$", "", os.path.splitext(os.path.basename(f))[0])
        names = {p.get("name") for r in json.load(open(f, encoding="utf-8"))
                 for p in r.get("playerList") or [] if p.get("name")}
        members[_ref("fb", vid_id)] = [_ref("pl", n.casefold()) for n in names]
    groups = _groups(members)
    return {"groups": len(groups), "largest_group_videos": max(len(g) for g in groups),
            "videos": len(members), "players": len({k for v in members.values() for k in v})}


# ------------------------------------------------------------------ FineBadminton-20K
def finebadminton(base: str = FB_DIR, probe_video: bool = True) -> Dict[str, Any]:
    ann = os.path.join(base, "annotations")
    files = sorted(glob.glob(os.path.join(ann, "*.json")))
    if not files:
        return {"available": False, "reason": "NO_ANNOTATION_FILES"}
    videos, tot = [], collections.Counter()
    types, hitter_side, roster_sizes = collections.Counter(), collections.Counter(), \
        collections.Counter()
    for f in files:
        vid_id = re.sub(r"_updated$", "", os.path.splitext(os.path.basename(f))[0])
        d = json.load(open(f, encoding="utf-8"))
        names, v = set(), collections.Counter()
        fps = None
        for r in d:
            fps = fps or r.get("fps")
            roster = [p.get("name") for p in r.get("playerList") or [] if p.get("name")]
            roster_sizes[len(roster)] += 1
            names.update(roster)
            v["rallies"] += 1
            if not r.get("playerList"):
                v["rallies_without_player_list"] += 1
            rs, re_ = r.get("start_frame"), r.get("end_frame")
            prev, seen = None, set()
            for h in r.get("hitting") or []:
                v["hits"] += 1
                s, e = h.get("start_frame"), h.get("end_frame")
                fal = h.get("Foundational Actions Level") or {}
                types[fal.get("hit type")] += 1
                hitter_side[fal.get("hitter")] += 1
                if not isinstance(s, int) or not isinstance(e, int):
                    v["hits_without_integer_frames"] += 1
                    continue
                if e < s:
                    v["hit_end_before_start"] += 1
                if isinstance(rs, int) and isinstance(re_, int) and not (rs <= s <= re_):
                    v["hit_outside_its_rally"] += 1
                if prev is not None and s < prev:
                    v["hits_not_monotonic"] += 1
                prev = s
                key = (s, h.get("player"))
                if key in seen:
                    v["duplicate_hits"] += 1
                seen.add(key)
                if h.get("player") and h.get("player") in roster:
                    v["hits_with_a_named_player_in_the_roster"] += 1
                elif h.get("player"):
                    v["hits_with_a_player_not_in_the_roster"] += 1
                else:
                    v["hits_without_a_player"] += 1
                if fal.get("hit type"):
                    v["hits_with_a_hit_type"] += 1
        meta = video_meta(os.path.join(base, "videos", vid_id + ".mp4")) if probe_video \
            else {"present": os.path.isfile(os.path.join(base, "videos", vid_id + ".mp4"))}
        videos.append({"video_ref": _ref("fb", vid_id), "distinct_players": len(names),
                       "format": "DOUBLES" if len(names) >= 4 else
                       ("SINGLES" if len(names) == 2 else "UNDETERMINED"),
                       "declared_fps": fps, **dict(v), "video": meta})
        tot.update(v)
    fmt = collections.Counter(x["format"] for x in videos)
    return {"available": True, "videos": videos,
            "totals": {"annotation_files": len(files), **tot,
                       "videos_present_locally": sum(1 for x in videos if x["video"]["present"]),
                       "formats": dict(fmt),
                       "events_with_four_player_hitter_identity": 0 if not fmt.get("DOUBLES")
                       else None},
            "roster_sizes_per_rally": dict(sorted(roster_sizes.items())),
            "hit_types": dict(types.most_common()),
            "hitter_field_values": dict(hitter_side.most_common()),
            "why_hitter_is_not_four_player": "every rally roster holds at most two people (server "
                                              "and receiver); `hitter` is a court half "
                                              "(top / bottom)"}
