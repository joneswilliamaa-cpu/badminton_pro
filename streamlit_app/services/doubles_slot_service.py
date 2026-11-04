"""
The four-slot view of a DOUBLES analysis, for every dashboard page (`doubles_slot_view/1`).

    is_doubles(analysis)       the identity layer resolved it as a doubles match
    view(analysis)             a derived copy whose players are the four slots (or the original)
    notice(analysis)           what the Players page must say about the slots, or None
    slot_rows(analysis)        one diagnostic row per slot

WHY THE LOADER, NOT ONE PAGE
    Cards, frame annotation, rallies, coach answers and contact naming all read the analysis's
    `players` and its `player_identity` resolution. Swapping only the cards would leave one
    page with four players and the next with five. So `pipeline_service.load_analysis` and
    `frame_records` pass doubles analyses through `view`, and every page reads the same four.

WHAT THE VIEW CHANGES (in memory; the stored analysis is never rewritten)
    players                 the four slot records (src/doubles_slots, keys D1-D4)
    player_identity         a player_identity/1 resolution of the slots: D1-D4 participants,
                            track_map = which tracker id held which slot over which frames
    player_identity_summary match_mode doubles, the slot count and its status
    doubles_slots           quality, roles, every rejected detection, handovers, timing
KEPT AS DIAGNOSTICS
    persistent_players / player_identity_persistent / player_identity_summary_persistent
                            the identity layer's own result, including its anomaly, untouched

A view that cannot be built is never silent: the original analysis comes back with
`doubles_slots_error`, and `notice` reports it.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import os
import sys
from typing import Any, Dict, List, Optional

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SCHEMA = "doubles_slot_view/1"
EXPECTED = 4
_CACHE: Dict[tuple, Dict[str, Any]] = {}
_CACHE_MAX = 16


def _match_mode(analysis: Optional[dict]) -> Optional[str]:
    a = analysis or {}
    return ((a.get("player_identity_summary") or {}).get("match_mode")
            or (a.get("player_identity") or {}).get("match_mode"))


def is_doubles(analysis: Optional[dict]) -> bool:
    return isinstance(analysis, dict) and _match_mode(analysis) == "doubles"


def is_view(analysis: Optional[dict]) -> bool:
    return isinstance(analysis, dict) and isinstance(analysis.get("doubles_slots"), dict)


def _analytics_cfg() -> dict:
    spec = importlib.util.spec_from_file_location(
        "resolve_player_identity", os.path.join(ROOT, "scripts", "resolve_player_identity.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    from src.config_validation import resolve_player_performance_analytics_config
    return resolve_player_performance_analytics_config(mod.production_config())


def slot_document(analysis: dict, out_dir: Optional[str] = None) -> Dict[str, Any]:
    from src.doubles_slots import run as DR
    jsonl = analysis.get("jsonl")
    st = os.stat(jsonl)
    key = (os.path.abspath(jsonl), st.st_size, st.st_mtime_ns, out_dir)
    doc = _CACHE.get(key)
    if doc is None:
        doc = DR.load_or_resolve(analysis, _analytics_cfg, out_dir)
        while len(_CACHE) >= _CACHE_MAX:          # the analysis list views every doubles match
            _CACHE.pop(next(iter(_CACHE)))
        _CACHE[key] = doc
    return doc


def _resolution(doc: dict, analysis: dict) -> dict:
    """The slots as a player_identity/1 resolution, so every Resolution reader sees them."""
    from src.doubles_slots import run as DR
    quality = doc["quality"]["slots"]
    present = {r["identity"]["player_id"]: r for r in doc["player_records"]}
    players = []
    for i, slot in enumerate(doc["slots"], 1):
        key = DR.PLAYER_KEYS[slot]
        if key not in present:
            continue
        q = quality[slot]
        players.append({
            "schema_version": "player_identity/1", "player_id": key, "public_player_id": key,
            "participant": True, "display_index": i, "slot": slot,
            "display_label": doc["labels"][slot],
            "track_ids": present[key]["identity"]["doubles_slot"]["track_ids"],
            "identity_state": "DOUBLES_SLOT_" + q["identity_status"],
            "canonical_state": "DOUBLES_SLOT",
            "identity_confidence": None,
            "tracking_confidence": q["tracking_confidence"],
            "identity_kind": "DOUBLES_SLOT",
        })
    track_map = []
    for n, m in enumerate(doc.get("track_segments") or []):
        slot = DR.SLOT_OF_KEY[m["player_id"]]
        track_map.append({
            "track_id": m["track_id"], "segment_id": f"T{m['track_id']}.S{n}",
            "player_id": m["player_id"], "start_frame": m["start_frame"],
            "end_frame": m["end_frame"], "association_confidence": None,
            "association_method": "DOUBLES_SLOT_ASSIGNMENT",
            "association_reason": f"held slot {slot}",
            "identity_state": "DOUBLES_SLOT_" + quality[slot]["identity_status"],
            "canonical_state": "DOUBLES_SLOT", "tracklet_class": "DOUBLES_SLOT",
            "possible_players": None,
        })
    n = len(players)
    status = "PLAYER_COUNT_CONSISTENT" if n == EXPECTED else "PLAYER_COUNT_UNCERTAIN"
    reason = (None if n == EXPECTED else
              f"only {n} of the 4 doubles slots ever held a player in the usable frames; the "
              "missing slot is reported, not invented")
    return {
        "schema": "player_identity/1", "schema_version": "player_identity/1",
        "identity_version": doc["schema"], "mode": "doubles_slots",
        "video_id": doc["video_id"], "fps": doc["fps"],
        "config_digest": "doubles_slots:" + doc["records"]["sha256"][:16],
        "match_mode": "doubles",
        "player_count": {"status": status, "expected": EXPECTED, "participants": n,
                         "reason": reason},
        "players": players, "track_map": track_map,
        "camera_cuts": [{"frame": f} for f in doc.get("camera_cuts") or []],
        "derived_from": ("src/doubles_slots over the stored frame records; the persistent "
                         "identity resolution is kept at player_identity_persistent"),
    }


def view(analysis: Optional[dict], out_dir: Optional[str] = None) -> Optional[dict]:
    """The four-slot view of a doubles analysis; anything else comes back unchanged."""
    if not is_doubles(analysis) or is_view(analysis):
        return analysis
    try:
        doc = slot_document(analysis, out_dir)
    except Exception as exc:                                              # noqa: BLE001
        out = dict(analysis)
        out["doubles_slots_error"] = f"{type(exc).__name__}: {exc}"
        return out
    res = _resolution(doc, analysis)
    out = dict(analysis)
    out["persistent_players"] = analysis.get("players")
    out["player_identity_persistent"] = analysis.get("player_identity")
    out["player_identity_summary_persistent"] = analysis.get("player_identity_summary")
    out["players"] = copy.deepcopy(doc["player_records"])
    out["player_identity"] = res
    pc = res["player_count"]
    out["player_identity_summary"] = {
        "schema": "player_identity/1", "identity_version": doc["schema"],
        "mode": "doubles_slots", "match_mode": "doubles", "participants": pc["participants"],
        "player_count_status": pc["status"], "player_count_reason": pc["reason"],
        "persistent_participants": ((analysis.get("player_identity_summary") or {})
                                    .get("participants")),
        "persistent_player_count_status": ((analysis.get("player_identity_summary") or {})
                                           .get("player_count_status")),
    }
    out["doubles_slots"] = {
        "schema": SCHEMA, "source_schema": doc["schema"], "labels": doc["labels"],
        "player_keys": doc["player_keys"], "quality": doc["quality"], "roles": doc["roles"],
        "detections": doc["detections"], "events": doc["events"],
        "segments": doc["segments"], "camera_cuts": doc["camera_cuts"],
        "analytics": doc["analytics"], "seconds": doc["seconds"],
        "records": doc["records"],
    }
    return out


# ============================================================ what the pages show
def slot_rows(analysis: Optional[dict]) -> List[Dict[str, Any]]:
    ds = (analysis or {}).get("doubles_slots") or {}
    if not ds:
        return []
    rows = []
    for slot, key in ds["player_keys"].items():
        q = ds["quality"]["slots"][slot]
        r = ds["roles"]["slots"][slot]
        tracks = sorted({g["tid"] for g in ds["segments"].get(slot) or []})
        rows.append({
            "player": ds["labels"][slot],
            "side": "near" if slot.startswith("near") else "far",
            "usual role": r["usual_role"] or "—",
            "front share": r["front_share"],
            "tracking confidence": q["tracking_confidence"],
            "data coverage": q["recall"],
            "identity": q["identity_status"],
            "uncertain from frame": ", ".join(str(f) for f in q["uncertain_from_frames"]) or "—",
            "tracker ids": ", ".join(f"T{t}" for t in tracks) or "—",
            "id recoveries": q["handovers"]["reid"],
            "cold fills": q["handovers"]["cold_fill"],
            "position jumps": q["position_jumps"],
        })
    return rows


def slot_row_for(analysis: Optional[dict], player_key: Optional[str]) -> Optional[Dict[str, Any]]:
    ds = (analysis or {}).get("doubles_slots") or {}
    for slot, key in (ds.get("player_keys") or {}).items():
        if key == player_key:
            label = ds["labels"][slot]
            return next((r for r in slot_rows(analysis) if r["player"] == label), None)
    return None


def persistent_rows(analysis: Optional[dict]) -> List[Dict[str, Any]]:
    """The identity layer's own players (the five-card result), kept for diagnosis."""
    doc = (analysis or {}).get("player_identity_persistent") or {}
    rows = []
    for p in doc.get("players") or []:
        rows.append({"identity": p.get("player_id"), "participant": bool(p.get("participant")),
                     "tracker ids": ", ".join(f"T{t}" for t in p.get("track_ids") or []),
                     "frames": f"{p.get('first_seen_frame')}-{p.get('last_seen_frame')}",
                     "state": p.get("identity_state")})
    return rows


def rejected_rows(analysis: Optional[dict]) -> List[Dict[str, Any]]:
    det = ((analysis or {}).get("doubles_slots") or {}).get("detections") or {}
    return [{"tracker id": f"T{tid}", **{k.lower(): n for k, n in reasons.items()}}
            for tid, reasons in sorted((det.get("rejected_by_track") or {}).items(),
                                       key=lambda kv: int(kv[0]) if kv[0].isdigit() else 10**9)]


def notice(analysis: Optional[dict]) -> Optional[Dict[str, Any]]:
    """None for a non-doubles analysis; otherwise what the Players page says above the cards."""
    if not isinstance(analysis, dict):
        return None
    if analysis.get("doubles_slots_error"):
        return {"status": "DOUBLES_SLOTS_UNAVAILABLE",
                "text": ("The four doubles player slots could not be built for this analysis ("
                         + analysis["doubles_slots_error"] + "). The cards below are the "
                         "persistent identity layer's players.")}
    ds = analysis.get("doubles_slots")
    if not ds:
        return None
    q = ds["quality"]
    uncertain = [ds["labels"][s] for s, v in q["slots"].items()
                 if v["identity_status"] == "UNCERTAIN"]
    det = ds["detections"]
    persistent = (analysis.get("player_identity_summary") or {})
    parts = [f"Doubles: four player slots, at most two per court half. All four players "
             f"were tracked together on {round(100 * q['all_four_coverage'])}% of the frames "
             f"with a valid court ({q['blind_frames']} frames had no valid court)."]
    if persistent.get("persistent_player_count_status") == "PLAYER_IDENTITY_ANOMALY":
        parts.append(f"The identity layer had split the players into "
                     f"{persistent.get('persistent_participants')} identities; those are "
                     "kept as diagnostics below, not shown as cards.")
    parts.append(f"{det['rejected']} detections were not assigned to any slot "
                 "(reasons listed below).")
    if uncertain:
        parts.append("Identity uncertain for " + ", ".join(uncertain) + ": the slot changed "
                     "tracker id without a position match, so part of its time may belong "
                     "to another player.")
    return {"status": "DOUBLES_SLOTS", "text": " ".join(parts), "uncertain": uncertain,
            "rows": slot_rows(analysis)}


def fingerprint(analysis: Optional[dict]) -> Optional[str]:
    """A short id of the slot view a page rendered (for cache keys and debugging)."""
    ds = (analysis or {}).get("doubles_slots") or {}
    sha = (ds.get("records") or {}).get("sha256")
    return hashlib.sha256(f"{SCHEMA}:{sha}".encode()).hexdigest()[:12] if sha else None
