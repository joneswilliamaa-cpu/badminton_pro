"""
Player display names: one resolver, three priorities, and no invented people.

WHAT THIS SERVICE IS FOR
    A track id is an internal identifier. "Track track_1" on a coach's screen is a
    system detail leaking into a report, and it is the first thing that makes an
    analytics product look like a debugger.

    So the display layer asks this service what to call a track, and it answers with the
    strongest label it can justify — never with a stronger one.

THE THREE TIERS
    1. USER_ENTERED      — a name somebody typed for this video and this analysis
    2. VERIFIED_IDENTITY — a verified, video-scoped identity record from the pipeline
    3. DEFAULT           — "Player 1", "Player 2", which claim only an ordering

    A typed name outranks a pipeline claim on purpose: somebody who watched the footage
    knows something no component here does, and a later claim must not overwrite them.

THE ONE RULE THAT MATTERS
    A NAME IS NEVER INVENTED. `track_1` becomes "Aarav" only where somebody supplied that
    mapping FOR THIS VIDEO. Everything else falls through to "Player 1", which claims
    nothing except an ordering.

AN APPEARANCE DESCRIPTOR IS NOT A NAME
    "Player in Yellow Shirt" describes what was worn. It is a DESCRIPTION and never
    occupies the name slot, because a description that becomes a name quietly merges two
    systems that have to stay separate. Descriptions still appear beside the name, on the
    card subtitle, where they say what they mean.

    The failure this prevents is subtle and total: a real person's name attached to a
    track that is not them. Every number beside it would be real, the name would be real,
    and only the join would be false — which is the one error nobody on screen can see.

WHY A NAME IS SCOPED TO ONE VIDEO
    `track_1` in one match is not `track_1` in another. The tracker restarts its numbering
    per video, so carrying a name across videos is not a shortcut, it is a wrong answer.
    Every assignment is keyed by video AND analysis AND track, and a lookup that does not
    match all three returns nothing.

WHAT THIS SERVICE DOES NOT DO
    It does not touch analytics, evidence, tracking or identity mapping. It reads them and
    returns a string. `player_id`, `track_id` and `video_id` remain what the evidence layer
    records; only the label a reader sees changes.
"""
from __future__ import annotations

import io
import threading
import json
import os
import re
import sys
import tempfile
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "player_display_service/1"

# Where a name came from, strongest first. The order IS the resolution order.
USER_ENTERED = "USER_ENTERED"
VERIFIED_IDENTITY = "VERIFIED_IDENTITY"
DEFAULT = "DEFAULT"

PRIORITY = (USER_ENTERED, VERIFIED_IDENTITY, DEFAULT)

# A name a person typed outranks one the pipeline claims. Somebody who watched the
# footage and wrote "Aarav" knows something no component of this system does, and a
# pipeline that later claims otherwise should not overwrite them silently.

# The two that assert a named human is this track. DEFAULT asserts only an ordering.
NAMES_A_PERSON = (USER_ENTERED, VERIFIED_IDENTITY)

# An appearance descriptor is deliberately NOT here. "Player in Yellow Shirt" describes
# what was worn; it is not a name, and letting it occupy the name slot would quietly
# merge two systems that have to stay separate. Descriptions still appear beside the
# name, on the card subtitle, where they belong.
APPEARANCE_IS_NOT_A_NAME = (
    "An appearance descriptor describes visible clothing or court position. It is a "
    "DESCRIPTION, never a player name, and it is never used as one.")

# The status the identity pipeline actually emits, and the one thing it does not mean.
# Every appearance record in this repo carries APPEARANCE_RESOLVED: a colour was read
# from a crop. Reading that as "this person is Aarav" would promote a measurement of
# cloth into a claim about a human being, which is the failure the whole naming layer
# exists to prevent.
APPEARANCE_RESOLVED = "APPEARANCE_RESOLVED"
APPEARANCE_RESOLVED_IS_NOT_VERIFIED = (
    "APPEARANCE_RESOLVED means a colour was read from this track's crops. It is not an "
    "identity verification, it names nobody, and it never satisfies the "
    "VERIFIED_IDENTITY priority.")

FALLBACK_PREFIX = "Player"
STORE = os.path.join(ROOT, "outputs", "player_names.json")
MAX_NAME = 48

NOT_A_PERSON = ("A display name is a label for a TRACK in this video. It is not a "
                "verified personal identity, and it does not carry to another video.")
NO_VERIFIED_SOURCE = ("No component of this pipeline produces a verified identity-to-"
                      "name mapping: `global_player_id` is null on every record and "
                      "cross-shot identity is UNAVAILABLE. The VERIFIED_IDENTITY "
                      "priority is implemented and currently unreachable, which is the "
                      "honest state rather than a reason to promote a weaker source "
                      "into it.")


# ==================================================== scope
def analysis_id(analysis: Optional[Dict[str, Any]]) -> str:
    return str((analysis or {}).get("session_id") or "")


def video_id(analysis: Optional[Dict[str, Any]]) -> str:
    """
    The video a name belongs to.

    Taken from the stored path's stem, which is the content digest for an uploaded file
    and the filename for one adopted in place. Either way it changes when the footage
    changes, which is the only property a scope key needs.
    """
    video = str((analysis or {}).get("video") or "")
    if not video:
        return ""
    return os.path.splitext(os.path.basename(video))[0]


def scope_key(video: str, analysis: str, track_id: str) -> str:
    """The three parts a name is keyed by. All three must match, or there is no name."""
    return f"{video}::{analysis}::{track_id}"


def bare_track(track_id: Optional[str]) -> str:
    return str(track_id or "").replace("track_", "")


def track_order(track_id: Optional[str]):
    """
    A stable ordering for fallback numbering.

    Numeric track ids sort numerically, so track_1, track_2, track_4 become Player 1,
    Player 2, Player 3 rather than an order that depends on dictionary insertion.
    """
    bare = bare_track(track_id)
    match = re.fullmatch(r"\d+", bare)
    if match:
        return (0, int(bare), "")
    # Persistent player ids ("P1", "P12") order numerically too: P12 is not before P5.
    # Doubles and singles slots ("D1".."D4", "S1", "S2") likewise.
    player = re.fullmatch(r"[PDS](\d+)", bare)
    return (0, int(player.group(1)), "") if player else (1, 0, bare)


# ==================================================== the assignment store
def _load_store() -> Dict[str, Any]:
    try:
        with io.open(STORE, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_store(data: Dict[str, Any]) -> bool:
    """
    Replace the file atomically.

    A half-written names file is read as "no names", which silently renames every player
    back to a fallback. Writing to a temporary file and replacing it means the store is
    either the old content or the new one.
    """
    folder = os.path.dirname(STORE)
    try:
        os.makedirs(folder, exist_ok=True)
        handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=folder,
                                             delete=False, suffix=".tmp")
        with handle:
            json.dump(data, handle, indent=2, ensure_ascii=False)
        os.replace(handle.name, STORE)
        return True
    except OSError:
        return False


def clean_name(name: Optional[str]) -> str:
    """A name the reader typed, trimmed. Empty means "no name", never a blank label."""
    text = " ".join(str(name or "").split())
    return text[:MAX_NAME]


def assigned_names(analysis: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """Every name assigned in THIS video and analysis, keyed by track id."""
    video, session = video_id(analysis), analysis_id(analysis)
    if not video and not session:
        return {}
    prefix = f"{video}::{session}::"
    out = {}
    for key, value in _load_store().items():
        if key.startswith(prefix) and isinstance(value, str) and value.strip():
            out[key[len(prefix):]] = value
    return out


_STORE_LOCK = threading.Lock()     # owner decision 18: one writer at a time


def assign_name(analysis: Optional[Dict[str, Any]], track_id: str,
                name: Optional[str]) -> Dict[str, Any]:
    """
    Attach a name to one track in one video. An empty name removes the assignment.

    Returns what was stored, so a caller can show it back rather than assume it worked.
    """
    video, session = video_id(analysis), analysis_id(analysis)
    key = scope_key(video, session, str(track_id))
    text = clean_name(name)
    with _STORE_LOCK:                # read, change, replace: never interleaved
        store = _load_store()
        if text:
            store[key] = text
        else:
            store.pop(key, None)
        saved = _write_store(store)
    return {"service_version": SERVICE_VERSION, "key": key, "name": text or None,
            "saved": saved, "video_id": video, "analysis_id": session,
            "track_id": str(track_id),
            "scope_rule": ("the name is stored against this video, this analysis and "
                           "this track. It is not visible from any other video.")}


def clear_name(analysis: Optional[Dict[str, Any]], track_id: str) -> Dict[str, Any]:
    return assign_name(analysis, track_id, None)


# ==================================================== the five priorities
def _verified_identity(records: Optional[Sequence[dict]], analysis, track_id):
    """
    A name from a VERIFIED identity record scoped to this video.

    Requires all three: a name on the record, a verified status, and the record's own
    video matching this analysis. `APPEARANCE_RESOLVED` is deliberately NOT accepted —
    it means a colour was read, not that a person was identified, and promoting it here
    would turn a description into a claim about who somebody is.
    """
    wanted = video_id(analysis)
    for record in records or []:
        if bare_track(record.get("track_id")) != bare_track(track_id):
            continue
        if str(record.get("identity_status") or "").upper() != "VERIFIED":
            continue
        name = clean_name(record.get("player_name") or record.get("verified_name"))
        if not name:
            continue
        scope = os.path.splitext(os.path.basename(
            str(record.get("video_id") or "")))[0]
        if scope and wanted and scope != wanted:
            continue
        return name
    return None


def _slot_label(analysis: Optional[Dict[str, Any]], track_id: str) -> Optional[str]:
    """A player slot's own default label ("Player 1".."Player 4"): an ordering, not a person."""
    ds = (analysis or {}).get("doubles_slots") or {}
    for slot, key in (ds.get("player_keys") or {}).items():
        if key == str(track_id):
            return (ds.get("labels") or {}).get(slot)
    return None


def _fallback(track_id: str, ordinals: Dict[str, int]) -> str:
    position = ordinals.get(str(track_id))
    return f"{FALLBACK_PREFIX} {position}" if position else FALLBACK_PREFIX


def _ordinals(track_ids: Sequence[str]) -> Dict[str, int]:
    """track_1, track_2, track_4 -> Player 1, Player 2, Player 3. Never a random order."""
    return {str(track): position
            for position, track in enumerate(sorted(track_ids, key=track_order), 1)}


# ==================================================== resolution
def resolve(analysis: Optional[Dict[str, Any]], track_id: str,
            track_ids: Optional[Sequence[str]] = None,
            records: Optional[Sequence[dict]] = None,
            index: Optional[Dict[str, Any]] = None,
            assigned: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """
    The display label for one track, and where it came from.

    Three tiers, in this order:
      1. USER_ENTERED       — a name somebody typed for THIS video and analysis
      2. VERIFIED_IDENTITY  — a verified, video-scoped identity record
      3. DEFAULT            — "Player N", which claims only an ordering

    `index` is accepted and deliberately unused for naming: an appearance descriptor is a
    DESCRIPTION and never occupies the name slot. The parameter stays so a caller cannot
    be surprised by a signature change, and so this comment sits where somebody would
    otherwise be tempted to wire it in.

    `track_ids` is the full set in this video; it decides the default numbering, so the
    number is a property of the video rather than of the order a caller happened to ask
    in.
    """
    track = str(track_id)
    every = list(track_ids or [track])
    ordinals = _ordinals(every)
    assigned = assigned if assigned is not None else assigned_names(analysis)

    label = clean_name(assigned.get(track)) or None
    if label:
        source, verified = USER_ENTERED, False
    else:
        label = _verified_identity(records, analysis, track)
        if label:
            source, verified = VERIFIED_IDENTITY, True
        else:
            label = _slot_label(analysis, track)
            if not label:
                label = _fallback(track, ordinals)
            source, verified = DEFAULT, False

    return {
        "service_version": SERVICE_VERSION,
        "label": label,
        "source": source,
        "verified": verified,
        "video_scoped": True,
        "track_id": track,
        "video_id": video_id(analysis),
        "analysis_id": analysis_id(analysis),
        "names_a_person": source in NAMES_A_PERSON,
        "default_position": ordinals.get(track),
    }


def resolve_all(analysis: Optional[Dict[str, Any]],
                track_ids: Sequence[str],
                records: Optional[Sequence[dict]] = None,
                index: Optional[Dict[str, Any]] = None) -> Dict[str, Dict[str, Any]]:
    """
    Every track's name at once, with duplicates disambiguated.

    Two tracks given the same name stay two tracks: they are never merged, and neither
    is renamed away. The ordinal is appended to both, so the reader can see there are two
    and the underlying ids are untouched.
    """
    every = [str(t) for t in track_ids]
    assigned = assigned_names(analysis)
    resolved = {track: resolve(analysis, track, every, records, index, assigned)
                for track in every}

    seen: Dict[str, List[str]] = {}
    for track, entry in resolved.items():
        seen.setdefault(entry["label"], []).append(track)

    for name, tracks in seen.items():
        if len(tracks) < 2:
            continue
        for track in tracks:
            entry = resolved[track]
            position = entry.get("default_position")
            suffix = (f"{FALLBACK_PREFIX} {position}" if position
                      else bare_track(track))
            entry["label"] = f"{name} · {suffix}"
            entry["duplicate_of"] = name
    return resolved


def display_map(analysis: Optional[Dict[str, Any]], track_ids: Sequence[str],
                records: Optional[Sequence[dict]] = None,
                index: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """track id -> the string to show. The map every UI layer reads."""
    return {track: entry["label"]
            for track, entry in resolve_all(analysis, track_ids, records,
                                            index).items()}


# ==================================================== the documented entry points
def get_player_display_name(player_id: str,
                            analysis: Optional[Dict[str, Any]],
                            track_ids: Optional[Sequence[str]] = None,
                            records: Optional[Sequence[dict]] = None,
                            index: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Resolve from an analytics player id (`<clip>:track_1`) or a bare track id."""
    track = str(player_id or "").rsplit(":", 1)[-1]
    if track and not track.startswith("track_") and track.isdigit():
        track = f"track_{track}"
    return resolve(analysis, track, track_ids, records, index)


def get_display_name(analysis_id_value: str, video_id_value: str,
                     track_id: str,
                     analysis: Optional[Dict[str, Any]] = None,
                     track_ids: Optional[Sequence[str]] = None,
                     records: Optional[Sequence[dict]] = None,
                     index: Optional[Dict[str, Any]] = None) -> str:
    """
    The single function every UI component calls.

    Takes the scope explicitly so a caller cannot accidentally resolve against the wrong
    video: when `analysis` is supplied its scope must match, or the name is refused and
    the fallback is returned.
    """
    if analysis is not None:
        if (analysis_id(analysis) != analysis_id_value
                or video_id(analysis) != video_id_value):
            return _fallback(str(track_id), _ordinals(list(track_ids or [track_id])))
        return resolve(analysis, track_id, track_ids, records, index)["label"]
    assigned = {}
    key = scope_key(video_id_value, analysis_id_value, str(track_id))
    stored = _load_store().get(key)
    if isinstance(stored, str) and stored.strip():
        assigned[str(track_id)] = stored
    if assigned:
        return clean_name(assigned[str(track_id)])
    return _fallback(str(track_id), _ordinals(list(track_ids or [track_id])))


# ==================================================== presentation helpers
def relabel_series(series: Dict[str, Any], names: Dict[str, str],
                   bundles: Optional[Sequence[Dict[str, Any]]] = None
                   ) -> Dict[str, Any]:
    """
    Put display names on a chart series without touching its values.

    The series is copied, and only the `player` field of each point and exclusion is
    rewritten. Values, units, statuses and evidence ids are carried through untouched.
    """
    from streamlit_app.services import report_service as RS

    by_service_name = {}
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        if track in names:
            by_service_name[RS.player_name(bundle)] = names[track]
            by_service_name[(bundle.get("name") or {}).get("display")] = names[track]

    def renamed(label):
        return by_service_name.get(label, names.get(str(label), label))

    out = dict(series)
    out["points"] = [dict(p, player=renamed(p.get("player")))
                     for p in series.get("points") or []]
    out["excluded"] = [dict(e, player=renamed(e.get("player")))
                       for e in series.get("excluded") or []]
    return out


def relabel_text(text: Optional[str], names: Dict[str, str],
                 bundles: Optional[Sequence[Dict[str, Any]]] = None) -> str:
    """
    Swap service-side player names for display names inside a finished sentence.

    Only the NAME changes. The measurement, its unit and the claim are the deterministic
    engine's own words and are never rewritten here.
    """
    from streamlit_app.services import report_service as RS

    out = str(text or "")
    for bundle in bundles or []:
        track = (bundle.get("name") or {}).get("track_id")
        if track not in names:
            continue
        for service_name in (RS.player_name(bundle),
                             (bundle.get("name") or {}).get("display")):
            if service_name:
                out = out.replace(service_name, names[track])
    return out


def technical_id(entry: Dict[str, Any]) -> str:
    """What developer mode shows beside the name. Never shown to a normal reader."""
    return f"{entry.get('label')} · Track ID: {entry.get('track_id')}"


def resolve_player_display_name(video_id_value: str, analysis_id_value: str,
                                track_id: str,
                                analysis: Optional[Dict[str, Any]] = None,
                                track_ids: Optional[Sequence[str]] = None,
                                records: Optional[Sequence[dict]] = None
                                ) -> Dict[str, Any]:
    """
    The documented entry point: scope in, `{label, source, track_id}` out.

    The scope is passed explicitly so a caller cannot resolve against the wrong video by
    accident. When `analysis` is also supplied its scope must agree, or the default is
    returned rather than somebody else's name.
    """
    if analysis is not None and (analysis_id(analysis) != analysis_id_value
                                 or video_id(analysis) != video_id_value):
        ordinals = _ordinals(list(track_ids or [track_id]))
        return {"service_version": SERVICE_VERSION,
                "label": _fallback(str(track_id), ordinals), "source": DEFAULT,
                "verified": False, "video_scoped": True, "track_id": str(track_id),
                "video_id": video_id_value, "analysis_id": analysis_id_value,
                "names_a_person": False,
                "default_position": ordinals.get(str(track_id)),
                "scope_refused": True}
    if analysis is not None:
        return resolve(analysis, track_id, track_ids, records)
    stub = {"session_id": analysis_id_value,
            "video": f"{video_id_value}.mp4", "players": []}
    return resolve(stub, track_id, track_ids, records)


def resolve_player_labels(video_id_value: str, analysis_id_value: str,
                          players: Sequence[Any],
                          analysis: Optional[Dict[str, Any]] = None,
                          records: Optional[Sequence[dict]] = None
                          ) -> Dict[str, Dict[str, Any]]:
    """
    The central label map, built once per render.

    `players` may be bundles or bare track ids. The result is keyed by track id, which is
    the analytics key — the label is never the key, because two players may share a name
    and a name may change while a track id may not.
    """
    tracks = []
    for player in players or []:
        if isinstance(player, dict):
            tracks.append((player.get("name") or {}).get("track_id")
                          or player.get("track_id"))
        else:
            tracks.append(str(player))
    tracks = [str(t) for t in tracks if t]
    if analysis is None:
        analysis = {"session_id": analysis_id_value,
                    "video": f"{video_id_value}.mp4", "players": []}
    return resolve_all(analysis, tracks, records)
