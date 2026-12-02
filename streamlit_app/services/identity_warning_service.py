"""
Canonical player slots and suspected-swap warnings, for every page that names a player
(BADMINTON-PRODUCTION-READINESS-004, workstream D).

WHAT IS CANONICAL
    Doubles: exactly four slots (the slot assigner's `player_keys`); singles: exactly two. A raw
    tracker id is never a canonical identity: it is listed as evidence only. A slot document
    that does not hold exactly the expected number is reported as SLOT_COUNT_MISMATCH and no
    card should be drawn from it as if it were complete.

WHAT A WARNING IS
    `doubles_identity_evidence_service.evaluate` replays the stored slot assignment and flags
    the moments two partners could have been confused. Each flag becomes one warning:
        status              SUSPECTED_SWAP_UNRESOLVED   still in doubt at the end of the clip
                            SUSPECTED_SWAP_CONFIRMED_BY_PERSON  a person confirmed afterwards
        affected            the two canonical players (and their labels)
        frame / time        where the doubt began
        evidence            the detector's reason (e.g. PARTNER_OVERLAP)
        identity_unresolved True while either player is still UNCERTAIN
        identity_changed    always False: nothing here swaps, corrects or re-assigns identities

    "Suspected" is the strongest word used. A warning is never described as a correction.

NO RESOLUTION
    No ReID model, jersey reading or face recognition is used. An unresolved warning stays
    unresolved until a person confirms (`confirmations`).
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence

from streamlit_app.services import doubles_identity_evidence_service as DIE
from streamlit_app.services import doubles_slot_service as DSS

SERVICE_VERSION = "identity_warning_service/1"
UNRESOLVED = "SUSPECTED_SWAP_UNRESOLVED"
CONFIRMED_BY_PERSON = "SUSPECTED_SWAP_CONFIRMED_BY_PERSON"
SLOT_COUNT_MISMATCH = "SLOT_COUNT_MISMATCH"
_CACHE: Dict[Any, Dict[str, Any]] = {}
_CACHE_MAX = 8


def canonical_slots(analysis: Optional[dict]) -> Dict[str, Any]:
    """The canonical players of this analysis, by mode, and whether the count is exact."""
    ds = (analysis or {}).get("doubles_slots") or {}
    mode = (DSS.canonical_mode(analysis)
            or (ds.get("mode") if ds.get("mode") in DSS.EXPECTED_BY_MODE else None)
            or ("doubles" if DSS.is_doubles(analysis) else "singles"))
    expected = DSS.EXPECTED_BY_MODE.get(mode)
    keys = ds.get("player_keys") or {}
    if keys:
        labels = ds.get("labels") or {}
        slots = [{"canonical_player_id": str(key), "slot": slot,
                  "label": labels.get(slot) or str(key),
                  "raw_track_ids": sorted({str(g.get("tid")) for g in
                                           (ds.get("segments") or {}).get(slot) or []}),
                  "raw_track_ids_are_evidence_only": True}
                 for slot, key in keys.items()]
    else:
        slots = [{"canonical_player_id": str(p.get("player_id") or p.get("track_id")),
                  "slot": None, "label": str(p.get("label") or p.get("player_id")
                                             or p.get("track_id")),
                  "raw_track_ids": [], "raw_track_ids_are_evidence_only": True}
                 for p in (analysis or {}).get("players") or []]
    ids = [s["canonical_player_id"] for s in slots]
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    exact = expected is not None and len(slots) == expected and not duplicates
    return {"service_version": SERVICE_VERSION, "mode": mode, "expected": expected,
            "count": len(slots), "slots": slots, "duplicates": duplicates,
            "state": "EXACT" if exact else SLOT_COUNT_MISMATCH}


def _fps(analysis: Optional[dict]) -> Optional[float]:
    for key in ("fps", "video_fps"):
        value = (analysis or {}).get(key)
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None


def warnings(analysis: Optional[dict], frames: Optional[Sequence[dict]],
             confirmations: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Every suspected swap, as a warning; never a correction."""
    cache_key = None
    if not confirmations and isinstance(analysis, dict) and frames is not None:
        cache_key = (analysis.get("session_id"), id(frames), len(frames))
        if cache_key in _CACHE:
            return _CACHE[cache_key]
    evaluation = DIE.evaluate(analysis, frames, confirmations)
    base = {"service_version": SERVICE_VERSION, "identity_changed": False,
            "resolution_method": "none: a person's confirmation is the only evidence accepted",
            "evidence_label": evaluation.get("evidence_label")}
    if not evaluation.get("available"):
        out = dict(base, available=False, state=evaluation.get("state"),
                   message=evaluation.get("message"), warnings=[], unresolved=0)
        return _keep(cache_key, out)
    players = evaluation["players"]
    by_slot = {p["slot"]: (key, p) for key, p in players.items()}
    fps = _fps(analysis)
    out_rows: List[Dict[str, Any]] = []
    seen = set()
    for event in evaluation.get("events") or []:
        if str(event.get("reason", "")).startswith("CONFIRMED_BY:"):
            continue
        pair = tuple(sorted(event.get("slots") or []))
        if (pair, event.get("frame")) in seen:
            continue
        seen.add((pair, event.get("frame")))
        affected = [by_slot[s] for s in pair if s in by_slot]
        unresolved = any(p["identity_state"] == DIE.UNCERTAIN for _k, p in affected)
        frame = event.get("frame")
        out_rows.append({
            "status": UNRESOLVED if unresolved else CONFIRMED_BY_PERSON,
            "affected": [{"canonical_player_id": k, "label": p.get("label") or k,
                          "slot": p["slot"]} for k, p in affected],
            "frame": frame,
            "time_seconds": round(frame / fps, 2) if fps and isinstance(frame, int) else None,
            "evidence": event.get("reason"),
            "identity_unresolved": unresolved,
            "identity_changed": False})
    unresolved = sum(1 for w in out_rows if w["identity_unresolved"])
    return _keep(cache_key, dict(base, available=True, state="EVALUATED", warnings=out_rows,
                                 unresolved=unresolved, message=None))


def _keep(key, value):
    if key is not None:
        if len(_CACHE) >= _CACHE_MAX:
            _CACHE.clear()
        _CACHE[key] = value
    return value


def sentence(warning: Dict[str, Any]) -> str:
    names = " and ".join(a["label"] for a in warning["affected"]) or "two partners"
    when = ("%.1f s" % warning["time_seconds"]) if warning["time_seconds"] is not None \
        else "frame %s" % warning["frame"]
    if warning["identity_unresolved"]:
        return ("Suspected identity swap between %s from %s (frame %s; evidence: %s). "
                "Unresolved: identities were not changed, and figures for these players after "
                "this point may belong to either of them." % (names, when, warning["frame"],
                                                              warning["evidence"]))
    return ("Suspected identity swap between %s at %s (frame %s; evidence: %s), later "
            "confirmed by a person. Identities were not changed." % (names, when,
                                                                     warning["frame"],
                                                                     warning["evidence"]))


def banner(analysis: Optional[dict], frames: Optional[Sequence[dict]]) -> Optional[str]:
    """One line for a page header, or None when nothing is in doubt."""
    result = warnings(analysis, frames)
    if not result.get("available") or not result["unresolved"]:
        return None
    return ("⚠️ %d suspected identity swap%s unresolved. Player identities were not changed; "
            "see Identity review." % (result["unresolved"], "" if result["unresolved"] == 1
                                      else "s"))


def in_window(result: Dict[str, Any], start_frame, end_frame) -> List[Dict[str, Any]]:
    """Unresolved warnings that began before the window ended (they stay in force)."""
    if not result.get("available") or not isinstance(end_frame, int):
        return []
    return [w for w in result["warnings"] if w["identity_unresolved"]
            and isinstance(w["frame"], int) and w["frame"] <= end_frame]
