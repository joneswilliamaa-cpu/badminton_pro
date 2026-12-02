"""
The dashboards' read side of the persistent player identity layer.

ONE PLACE TURNS A TRACK INTO A PLAYER
    Every surface that used to key on `local_track_id` asks this module instead. A track id
    is a temporary tracker trajectory; a player id ("P1") is a physical participant within
    one video, resolved by `src/identity/player_identity.py` and stored in the analysis
    document as `player_identity` (track_map: track_id + frame range -> player_id).

    A frame player is given `player_id` only when its tracklet belongs to a CONFIRMED match
    participant. Background people, uncertain and occluded tracklets get no player id - they
    are never "player 0" and never silently credited to someone.

ANALYSES MADE BEFORE THIS LAYER
    have no `player_identity` block. Everything here then returns None / leaves records
    untouched, and the dashboards keep their previous per-track behaviour, labelled as such.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ANALYSIS_DIR = os.path.join(ROOT, "outputs", "analysis")
# P<n>: a persistent player of the identity layer. D<n> / S<n>: a doubles / singles player slot
# (doubles_slot_service) - a different numbering on purpose, so the two are never confused.
_PLAYER_KEY = re.compile(r"P\d+|D\d+|S\d+")

_CACHE: Dict[str, Any] = {}


def _resolution_from_doc(doc: Optional[dict]):
    if not isinstance(doc, dict) or doc.get("schema") != "player_identity/1":
        return None
    from src.identity.player_identity import Resolution
    return Resolution(doc)


def resolution(analysis: Optional[dict]):
    """The Resolution for an analysis document, or None when it predates the layer."""
    if not isinstance(analysis, dict):
        return None
    doc = analysis.get("player_identity")
    if doc is None:
        return None
    key = f"{analysis.get('session_id')}:{doc.get('config_digest')}:{len(doc.get('track_map') or [])}"
    if key not in _CACHE:
        _CACHE.clear()
        _CACHE[key] = _resolution_from_doc(doc)
    return _CACHE[key]


def resolution_for_session(session_id: Optional[str]):
    if not session_id:
        return None
    p = os.path.join(ANALYSIS_DIR, f"{session_id}.json")
    if not os.path.isfile(p):
        return None
    try:
        with open(p, encoding="utf-8") as fh:
            doc = json.load(fh)
    except (OSError, ValueError):
        return None
    # the same view the dashboard loader serves: a doubles match resolves to its four slots,
    # so frame annotation and the cards can never name different players
    from streamlit_app.services import doubles_slot_service as DSS
    return resolution(DSS.view(doc))


def has_persistent_players(analysis: Optional[dict]) -> bool:
    return resolution(analysis) is not None


def is_player_key(key: Any) -> bool:
    return isinstance(key, str) and bool(_PLAYER_KEY.fullmatch(key))


def player_key_of(analytics_player_id: Optional[str]) -> Optional[str]:
    """`<video>:player_P5` -> `P5`; anything else -> None."""
    if isinstance(analytics_player_id, str) and ":player_" in analytics_player_id:
        k = analytics_player_id.rsplit(":player_", 1)[-1]
        return k if is_player_key(k) else None
    return None


def annotate_frames(records: Sequence[dict], res) -> List[dict]:
    """
    Add `player_id`, `player_identity_state` and `player_identity_confidence` to every frame
    player, IN PLACE, from the resolution. Non-destructive: `local_track_id` is untouched.
    """
    if res is None:
        return list(records)
    for rec in records:
        fi = rec.get("frame_index")
        if not isinstance(fi, int):
            continue
        for p in rec.get("players") or []:
            tid = p.get("local_track_id")
            if not isinstance(tid, int):
                continue
            ev = res.event_identity(tid, fi)
            p["player_id"] = ev["player_id"]
            p["player_identity_state"] = ev["identity_state"]
            p["player_identity_confidence"] = ev["player_identity_confidence"]
    return list(records)


def player_at(records_index: Dict, frame: int, track_id: Optional[int]) -> Optional[str]:
    if track_id is None:
        return None
    return records_index.get((int(frame), int(track_id)))


def frame_track_index(records: Sequence[dict]) -> Dict:
    """(frame, track) -> player_id for annotated records."""
    out = {}
    for rec in records:
        fi = rec.get("frame_index")
        for p in rec.get("players") or []:
            if "player_id" in p and isinstance(p.get("local_track_id"), int):
                out[(fi, p["local_track_id"])] = p["player_id"]
    return out


def event_identity(analysis: Optional[dict], track_id: Optional[int], frame: int) -> dict:
    """The downstream contract: track_id, player_id, player_identity_confidence, state."""
    res = resolution(analysis)
    if res is None:
        return {"track_id": track_id, "player_id": None, "player_identity_confidence": None,
                "identity_state": "PERSISTENT_IDENTITY_NOT_RESOLVED"}
    return res.event_identity(track_id, frame)


def label(analysis: Optional[dict], player_id: Optional[str]) -> Optional[str]:
    res = resolution(analysis)
    if res is None or not player_id:
        return None
    return res.label(player_id)


def banner(analysis: Optional[dict]) -> Optional[Dict[str, Any]]:
    """The player-count status a page must show, or None when it is consistent."""
    if not isinstance(analysis, dict):
        return None
    if analysis.get("player_identity") is None:
        return {"status": "PERSISTENT_IDENTITY_NOT_RESOLVED",
                "reason": "this analysis predates the persistent player identity layer, so "
                          "each card below is a raw tracker id, not a person. Run "
                          "scripts/resolve_player_identity.py on it."}
    pc = analysis["player_identity"].get("player_count") or {}
    if pc.get("status") in (None, "PLAYER_COUNT_CONSISTENT"):
        return None
    return {"status": pc.get("status"), "reason": pc.get("reason"),
            "expected": pc.get("expected"), "participants": pc.get("participants")}


def debug_rows(analysis: Optional[dict]) -> List[Dict[str, Any]]:
    """Developer view: one row per tracklet segment, grouped by player."""
    doc = (analysis or {}).get("player_identity")
    if not doc:
        return []
    res = resolution(analysis)
    rows = []
    for m in doc.get("track_map") or []:
        pid = m.get("player_id")
        part = bool(pid and res.players.get(pid, {}).get("participant"))
        rows.append({
            "player": (res.label(pid) if part else (pid or "—")),
            "player_id": pid,
            "participant": part,
            "track": f"T{m['track_id']}",
            "segment": m["segment_id"],
            "frames": f"{m['start_frame']}-{m['end_frame']}",
            "class": m.get("tracklet_class"),
            "method": m.get("association_method"),
            "state": m.get("identity_state"),
            "confidence": m.get("association_confidence"),
            "reason": m.get("association_reason"),
            "could_be": ", ".join(m.get("possible_players") or []) or None,
        })
    rows.sort(key=lambda r: (not r["participant"], r["player_id"] or "~", r["segment"]))
    return rows


# ======================================================================= shot ownership
# `shot_event_service` is pinned production code (its hash is a regression test of the
# contact-detector study), so the persistent mapping of an ATTRIBUTED event lives here and
# its consumers call this instead of `SE._track_key`.
def persistent_index(frames: Sequence[dict]) -> Optional[Dict]:
    """(frame, track) -> player_id for frames annotated by the loader; None when the
    analysis has no identity resolution (consumers then keep the legacy track keys)."""
    index, resolved = {}, False
    for rec in frames or []:
        fi = rec.get("frame_index")
        for p in rec.get("players") or []:
            if "player_id" in p:
                resolved = True
                if isinstance(p.get("local_track_id"), int):
                    index[(fi, p["local_track_id"])] = p.get("player_id")
    return index if resolved else None


def player_for_event(index: Optional[Dict], event: Dict[str, Any]) -> Optional[str]:
    track = event.get("track_id")
    if index is None or track is None:
        return None
    for frame in (event.get("peak_frame"), event.get("start_frame")):
        if not isinstance(frame, int):
            continue
        for d in (0, -1, 1, -2, 2, -3, 3):
            pid = index.get((frame + d, int(track)))
            if pid is not None:
                return pid
    return None


CONTRACT_FIELDS = ("track_id", "track_segment_id", "player_id",
                   "player_identity_confidence", "identity_state")


def event_contract(analysis: Optional[dict], event: Dict[str, Any]) -> Dict[str, Any]:
    """
    The five-field downstream contract for one event (brief section 45).

    One place, so a consumer that needs the whole contract does not have to reassemble it
    from `owner_key` (a bare string) plus a second lookup - which is how the fields drifted
    apart in the first place. `track_segment_id` is the field that was missing: an event
    belongs to a SEGMENT of a tracker trajectory, and two events on one tracker id can belong
    to two different people.

    An event with no resolvable identity returns the contract with nulls and a state, never a
    raw track dressed up as a player.
    """
    res = resolution(analysis)
    track = event.get("track_id")
    if res is None:
        return {"track_id": track, "track_segment_id": None, "player_id": None,
                "player_identity_confidence": None,
                "identity_state": "PERSISTENT_IDENTITY_NOT_RESOLVED"}
    frame = next((f for f in (event.get("peak_frame"), event.get("start_frame"),
                              event.get("frame")) if isinstance(f, int)), None)
    if track is None or frame is None:
        return {"track_id": track, "track_segment_id": None, "player_id": None,
                "player_identity_confidence": None,
                "identity_state": "NO_TRACK_AT_EVENT" if frame is not None
                else "NO_FRAME_ON_EVENT"}
    return res.event_contract(track, frame)


def owner_key(event: Dict[str, Any], index: Optional[Dict]) -> Optional[str]:
    """
    Who an attributed event belongs to: the persistent player ("P3") under a resolution,
    else the legacy `track_N`. Under a resolution an event on a tracklet that is not a
    confirmed participant has NO owner - it is excluded, never handed to a raw track.
    """
    if index is not None:
        return player_for_event(index, event)
    track = event.get("track_id")
    return f"track_{track}" if track is not None else None


def player_shot_counts(records: Optional[Sequence[dict]] = None,
                       names: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """`shot_event_service.player_shot_counts`, keyed by persistent player when resolved."""
    from streamlit_app.services import shot_event_service as SE
    index = persistent_index(list(records or []))
    if index is None:
        return SE.player_shot_counts(records, names)
    events = SE.shot_events(records, names)
    counts: Dict[str, Dict[str, int]] = {}
    excluded = {SE.AMBIGUOUS: 0, SE.UNAVAILABLE: 0, SE.REJECTED: 0, "NO_LABEL": 0}
    for event in events:
        label = event["label"]
        if not label:
            excluded["NO_LABEL"] += 1
            continue
        if not event["attributed"]:
            key = event["attribution_status"] or SE.NOT_EVALUATED
            excluded[key] = excluded.get(key, 0) + 1
            continue
        owner = owner_key(event, index)
        if owner is None:
            excluded["NOT_A_CONFIRMED_PARTICIPANT"] = \
                excluded.get("NOT_A_CONFIRMED_PARTICIPANT", 0) + 1
            continue
        counts.setdefault(owner, {})
        counts[owner][label] = counts[owner].get(label, 0) + 1
    rows = [{"track_id": owner, "player": (names or {}).get(owner), "label": label,
             "count": counts[owner][label], "state": SE.MEASURED}
            for owner in sorted(counts, key=lambda t: sorted(counts[t]))
            for label in sorted(counts[owner])]
    excluded_rows = [{"reason": key, "count": excluded[key],
                      "display": key.replace("_", " ").lower()}
                     for key in sorted(excluded) if excluded[key]]
    return {"service_version": SE.SERVICE_VERSION, "rows": rows, "counts": counts,
            "excluded": excluded, "excluded_rows": excluded_rows,
            "events_total": len(events),
            "attributed_events": sum(1 for e in events if e["attributed"]),
            "keyed_by": "PERSISTENT_PLAYER"}


def player_tracks(analysis: Optional[dict]) -> Dict[str, List[str]]:
    """`P1 -> ["T7", "T13", "T21"]` for the participants (the debug summary line)."""
    res = resolution(analysis)
    if res is None:
        return {}
    return {p["player_id"]: [f"T{t}" for t in p.get("track_ids") or []]
            for p in res.participants()}
