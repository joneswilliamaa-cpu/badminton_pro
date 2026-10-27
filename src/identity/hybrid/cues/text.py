"""
Jersey-number and printed-name evidence (two separate cues sharing one aggregation rule).

A READ is one provider answer on one keyframe crop, split into the two cues:

    {"cue": "jersey_number" | "player_name", "frame", "track_id",
     "state": MEASURED | NOT_DETECTED | LOW_QUALITY | UNAVAILABLE,
     "value": normalised text or None, "raw": the provider's own text (kept: normalising must
     not lose the original), "confidence": provider confidence or None,
     "provider": name, "provider_status": APPROVED | LICENCE_VERIFIED_NOT_APPROVED | ...,
     "crop": {"bbox": [x1, y1, x2, y2] in frame pixels, "region": box_upper | pose_torso,
              "rectified_deg": angle or None, "sha256": sha256 of the exact JPEG read},
     "quality": {"h", "sharpness", "coverage", "facing"}, "preprocessing": config sha256}

AGGREGATION over the reads of one identity piece (`aggregate`):
  1. reads inside a crossing guard window of this track, reads whose crop is overlapped by
     another person beyond `max_overlap`, and (names, when require_back) reads not facing BACK
     are EXCLUDED and counted - a crop that may show the other player is never evidence;
  2. the remaining reads form independent VIEWS (`common.views`, gap `view_gap_frames`); one
     view casts ONE vote: its majority value, or nothing when it is split;
  3. view votes are clustered (numbers: equal; names: fuzzy similarity >= cluster_similarity);
     MEASURED when the best cluster has >= min_views views and >= min_agreement of the decided
     views; CONFLICT when a second cluster also reaches min_views; AMBIGUOUS otherwise;
  4. a MEASURED value is checked against the roster (VERIFIED_UNIQUE / UNVERIFIED_UNIQUE /
     MULTIPLE / NOT_IN_ROSTER / NO_ROSTER). Numbers outside `valid_range` are refused.
Nothing here guesses: no value is ever completed from the roster, and an unreadable cue stays
unreadable.
"""
from __future__ import annotations

from collections import Counter
from typing import Any, Dict, List, Optional, Sequence, Tuple

from src.identity.hybrid.cues import common as C
from src.identity.hybrid.cues import roster as RO

NUMBER, NAME = "jersey_number", "player_name"


def _same(cue: str, a: str, b: str, cfg: Dict[str, Any]) -> bool:
    if cue == NUMBER:
        return a == b
    from src.identity import player_identity_v6_evidence as V6E
    return (V6E.name_similarity(a, b) or 0.0) >= float(cfg["cluster_similarity"])


def _cluster(cue: str, values: Sequence[str], cfg: Dict[str, Any]) -> List[List[str]]:
    clusters: List[List[str]] = []
    for v in values:
        for cl in clusters:
            if _same(cue, v, cl[0], cfg):
                cl.append(v)
                break
        else:
            clusters.append([v])
    return clusters


def _rep(cluster: Sequence[str]) -> str:
    return max(Counter(cluster).items(), key=lambda kv: (kv[1], len(kv[0]), kv[0]))[0]


def _valid_number(v: str, cfg: Dict[str, Any]) -> bool:
    lo, hi = cfg.get("valid_range") or (0, 999)
    try:
        return lo <= int(v) <= hi
    except (TypeError, ValueError):
        return False


def aggregate(reads: Sequence[Dict[str, Any]], cue: str, cfg: Dict[str, Any],
              roster: Optional[RO.Roster] = None, team_id: Optional[str] = None,
              guard_ranges: Sequence[Tuple[int, int]] = ()) -> Dict[str, Any]:
    reads = [r for r in reads if r.get("cue") == cue]
    excluded = Counter()
    usable = []
    for r in reads:
        q = r.get("quality") or {}
        if C.in_any(r["frame"], guard_ranges):
            excluded["crossing_guard"] += 1
        elif (q.get("coverage") or 0.0) > float(cfg["max_overlap"]):
            excluded["overlapped_crop"] += 1
        elif cue == NAME and cfg.get("require_back") and q.get("facing") != "BACK":
            excluded["not_back_facing"] += 1
        elif cue == NUMBER and r.get("state") == C.MEASURED and \
                not _valid_number(r.get("value"), cfg):
            excluded["invalid_number"] += 1
        else:
            usable.append(r)
    out: Dict[str, Any] = {"cue": cue, "reads": len(reads), "excluded": dict(excluded),
                           "value": None, "views": 0, "support_views": 0, "agreement": None,
                           "alternatives": [], "roster_status": None, "roster_players": [],
                           "evidence": [],
                           "providers": sorted({r.get("provider") for r in reads
                                                if r.get("provider")})}
    if reads and all(r.get("state") == C.UNAVAILABLE for r in reads):
        out["state"] = C.UNAVAILABLE
        out["why"] = sorted({str(r.get("raw"))[:80] for r in reads})[:3]
        return out
    if not usable:
        out["state"] = C.NOT_VISIBLE
        return out
    votes = []                                 # (view value, view frames)
    states = Counter(r.get("state") for r in usable)
    for view in C.views(usable, int(cfg["view_gap_frames"])):
        vals = [r["value"] for r in view if r.get("state") == C.MEASURED and r.get("value")]
        if not vals:
            continue
        cls = sorted(_cluster(cue, vals, cfg), key=len, reverse=True)
        if len(cls) > 1 and len(cls[0]) == len(cls[1]):
            continue                           # a split view casts no vote
        votes.append((_rep(cls[0]), view))
    out["views"] = len(votes)
    if not votes:
        out["state"] = (C.NOT_DETECTED if states.get(C.NOT_DETECTED) else
                        C.LOW_QUALITY if states.get(C.LOW_QUALITY) else
                        C.UNAVAILABLE if states.get(C.UNAVAILABLE) else
                        C.NOT_VISIBLE if states.get(C.NOT_VISIBLE) else C.NOT_DETECTED)
        return out
    clusters = sorted(_cluster(cue, [v for v, _ in votes], cfg), key=len, reverse=True)
    best = clusters[0]
    value = _rep(best)
    support, agreement = len(best), len(best) / len(votes)
    strong_rivals = [cl for cl in clusters[1:] if len(cl) >= int(cfg["min_views"])]
    out.update(value=value, support_views=support, agreement=round(agreement, 3),
               alternatives=[{"value": _rep(cl), "views": len(cl)} for cl in clusters[1:]])
    if strong_rivals and support >= int(cfg["min_views"]):
        out["state"] = C.CONFLICT
    elif support >= int(cfg["min_views"]) and agreement >= float(cfg["min_agreement"]) - 1e-9:
        out["state"] = C.MEASURED
    else:
        out["state"] = C.AMBIGUOUS
    for v, view in votes:
        if _same(cue, v, value, cfg):
            r = next(x for x in view if x.get("state") == C.MEASURED)
            out["evidence"].append({"frame": r["frame"],
                                    "crop_sha256": (r.get("crop") or {}).get("sha256"),
                                    "bbox": (r.get("crop") or {}).get("bbox")})
    if out["state"] == C.MEASURED:
        if roster is None:
            out["roster_status"] = RO.NO_ROSTER
        else:
            m = (roster.match_number if cue == NUMBER else roster.match_name)(value, team_id)
            out["roster_status"], out["roster_players"] = m["status"], m["players"]
            if m["status"] == RO.NOT_IN_ROSTER and cfg.get("allow_unrostered"):
                out["roster_status"] = "NOT_IN_ROSTER_ALLOWED"
    return out


def text_identity(number: Dict[str, Any], name: Dict[str, Any]) -> Dict[str, Any]:
    """One piece's text identity from its number and name evidence. Both come from the same
    crops and the same provider call, so they are NOT two independent confirmations: their
    agreement only means consistency; their disagreement is a CONFLICT that blocks the text."""
    got = {c: e for c, e in ((NUMBER, number), (NAME, name)) if e and e["state"] == C.MEASURED}
    conflicts = [c for c, e in ((NUMBER, number), (NAME, name)) if e and e["state"] == C.CONFLICT]
    out: Dict[str, Any] = {"sources": sorted(got), "state": None, "key": None,
                           "roster_player": None, "roster_status": None, "reasons": []}
    if conflicts:
        out.update(state=C.CONFLICT)
        out["reasons"].append(f"CONFLICTING_{conflicts[0].upper()}_READINGS")
        return out
    if not got:
        out["state"] = C.UNAVAILABLE if all(
            (e or {}).get("state") == C.UNAVAILABLE for e in (number, name)) else C.NOT_DETECTED
        return out
    players = {c: e.get("roster_players") or [] for c, e in got.items()}
    statuses = {c: e.get("roster_status") for c, e in got.items()}
    uniq = {c: p[0] for c, p in players.items() if len(p) == 1}
    if len(got) == 2 and len(uniq) == 2 and uniq[NUMBER] != uniq[NAME]:
        out.update(state=C.CONFLICT)
        out["reasons"].append("NUMBER_AND_NAME_DIFFERENT_ROSTER_PLAYERS")
        return out
    if uniq:
        rp = next(iter(uniq.values()))
        out.update(state=C.MEASURED, key=f"roster:{rp}", roster_player=rp,
                   roster_status=(RO.VERIFIED_UNIQUE
                                  if all(statuses[c] == RO.VERIFIED_UNIQUE for c in uniq)
                                  else RO.UNVERIFIED_UNIQUE))
        if len(got) == 2 and len(uniq) == 2:
            out["reasons"].append("NUMBER_AND_NAME_AGREE")
        return out
    # no roster (or no unique roster player): the text itself, name preferred
    c = NAME if NAME in got else NUMBER
    out.update(state=C.MEASURED, key=f"{c}:{got[c]['value']}",
               roster_status=statuses.get(c) or RO.NO_ROSTER)
    if len(got) == 2:
        out["reasons"].append("NUMBER_AND_NAME_NOT_ROSTER_LINKED")
    return out
