"""
One resolver for every way a person refers to a player.

WHAT A REFERENCE IS
    "Aarav", "Player 2", "the yellow shirt player", "the player in yellow with black
    shorts", "track_1". Five ways of pointing at the same kind of thing, resolved in that
    order of strength, by this module and nothing else.

THE FAILURE THIS PREVENTS
    Answering about the wrong player. Every number in that answer would be real, the name
    beside it would be real, and only the join would be false — which is the one error a
    reader cannot detect. So when a reference fits two players, this resolver returns
    AMBIGUOUS and stops. It does not pick the first, the nearest, the most confident or
    the lowest track number.

WHY THE MODEL IS NOT INVOLVED
    Resolution is deterministic and happens BEFORE any language model is called. Asking a
    1.5B model which yellow player was meant would produce an answer with no evidence
    behind it, phrased confidently. The model's job starts after the players are known.

WHY A NAME IS NOT AN IDENTIFIER
    Two tracks may carry the same name. `player_display_service` disambiguates the label
    ("Aarav · Player 1"), but a person typing "Aarav" still means either — so that is
    AMBIGUOUS too, and the internal key stays video + analysis + track throughout.
"""
from __future__ import annotations

import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import player_display_service as PDS         # noqa: E402
from streamlit_app.services import player_reference as PR                # noqa: E402
from streamlit_app.services import visual_descriptor as VD               # noqa: E402

SERVICE_VERSION = "player_reference_resolver/1"

# Statuses
RESOLVED = "RESOLVED"
AMBIGUOUS = "AMBIGUOUS"
NOT_FOUND = "NOT_FOUND"
CROSS_VIDEO_REJECTED = "CROSS_VIDEO_REJECTED"
INVALID_REFERENCE = "INVALID_REFERENCE"

# How a reference was matched, strongest first. The order IS the resolution order.
USER_ENTERED_NAME = "USER_ENTERED_NAME"
DEFAULT_PLAYER_LABEL = "DEFAULT_PLAYER_LABEL"
APPEARANCE_DESCRIPTOR = "APPEARANCE_DESCRIPTOR"
COMPOSITE_DESCRIPTOR = "COMPOSITE_DESCRIPTOR"
TRACK_ID = "TRACK_ID"

PRIORITY = (USER_ENTERED_NAME, DEFAULT_PLAYER_LABEL, APPEARANCE_DESCRIPTOR,
            COMPOSITE_DESCRIPTOR, TRACK_ID)

EXACT = "EXACT"
DESCRIPTOR = "DESCRIPTOR"

# Why a reference could not be narrowed to one player. The caller shows the reason; it
# never uses it to break the tie, because a reason for ambiguity is not a resolution.
MULTIPLE_PLAYERS_MATCH_NAME = "MULTIPLE_PLAYERS_MATCH_NAME"
MULTIPLE_PLAYERS_MATCH_DEFAULT_LABEL = "MULTIPLE_PLAYERS_MATCH_DEFAULT_LABEL"
MULTIPLE_PLAYERS_MATCH_APPEARANCE = "MULTIPLE_PLAYERS_MATCH_APPEARANCE"

AMBIGUITY_REASON = {
    USER_ENTERED_NAME: MULTIPLE_PLAYERS_MATCH_NAME,
    DEFAULT_PLAYER_LABEL: MULTIPLE_PLAYERS_MATCH_DEFAULT_LABEL,
    APPEARANCE_DESCRIPTOR: MULTIPLE_PLAYERS_MATCH_APPEARANCE,
    COMPOSITE_DESCRIPTOR: MULTIPLE_PLAYERS_MATCH_APPEARANCE,
    TRACK_ID: MULTIPLE_PLAYERS_MATCH_NAME,
}

DEFAULT_LABEL_RE = re.compile(r"\bplayer\s+(\d+)\b", re.IGNORECASE)
TRACK_RE = re.compile(r"\btrack[_\s]?(\d+)\b", re.IGNORECASE)

# The reader asked to be SHOWN something rather than told it. Reported alongside the
# resolved players so a caller can put the existing chart on screen; it never changes
# which player was meant, and it never selects a metric - `report_service` still decides
# that, from the same question, as it always has.
SHOW_REQUEST = "SHOW_REQUEST"
SHOW_RE = re.compile(
    r"\b(?:show|display|draw|plot|see|view)\b.{0,40}?"
    r"\b(?:heatmap|heat\s?map|map|court|chart|graph|movement|positions?)\b",
    re.IGNORECASE | re.DOTALL)

MESSAGES = {
    NOT_FOUND: "No player in this video matches that description.",
    CROSS_VIDEO_REJECTED: ("Appearance information is available in stored records but "
                           "does not belong to this video."),
    INVALID_REFERENCE: "That does not name a player in this video.",
}

AMBIGUOUS_MESSAGE = ("More than one player matches that description, so it cannot be "
                     "used to pick one. Choose the player you meant.")

NOT_A_NAME = ("An appearance descriptor describes visible clothing or court position. "
              "It identifies a track in this video; it is not a personal identity.")

NO_GUESSING = ("When a reference fits more than one player the resolver stops and asks. "
               "Choosing the first, the nearest or the lowest track number would attach "
               "one player's measurements to a description that fits another.")

# What an appearance record can and cannot be scoped by, stated rather than assumed.
#
# Names and selections are keyed by video AND analysis AND track. Appearance records are
# not: the identity pipeline writes `video_id` and `scoped_track_id` and no analysis id,
# so a SECOND analysis of the SAME video reads the first run's appearance records. The
# tracker renumbers per run, so `track_1` in run B need not be `track_1` in run A, and a
# colour could then be joined to the wrong track.
#
# Not fixed here: the field would have to be added by the identity pipeline, which this
# layer must not modify. Recorded so the gap is a known one rather than an assumed
# guarantee. `resolve_player_reference` still refuses records from a different VIDEO.
APPEARANCE_SCOPE = ("Appearance records are scoped by video only. The identity pipeline "
                    "records no analysis id on them, so two analyses of one video share "
                    "them, and a re-run that renumbers tracks could join a colour to the "
                    "wrong track. Names and selections are scoped by video AND analysis "
                    "AND track and are unaffected.")


# ==================================================== helpers
def _blank(status: str, reference: str, detail: Optional[str] = None,
           **extra) -> Dict[str, Any]:
    out = {
        "service_version": SERVICE_VERSION,
        "status": status,
        "reference": reference,
        "player_id": None,
        # Always a LIST, and empty on every non-resolved path. A caller that reads
        # `player_ids` gets nothing to act on when nothing was resolved, rather than a
        # falsy id it might still pass to an evidence lookup.
        "player_ids": [],
        "track_id": None,
        "label": None,
        "matched_by": None,
        "confidence": None,
        "matches": [],
        "reason": None,
        "needs_selection": status == AMBIGUOUS,
        "message": detail or MESSAGES.get(status, ""),
    }
    out.update(extra)
    # `resolved_by` is the documented name; `matched_by` is the name the first callers
    # used. They are one value, written twice, so neither spelling can drift into
    # meaning something different from the other.
    out["resolved_by"] = out.get("matched_by")
    if out["status"] == AMBIGUOUS and out.get("reason") is None:
        out["reason"] = AMBIGUITY_REASON.get(out.get("matched_by"))
    return out


def _resolved(reference: str, track_id: str, label: str, matched_by: str,
              confidence: str, analysis) -> Dict[str, Any]:
    return {
        "service_version": SERVICE_VERSION,
        "status": RESOLVED,
        "reference": reference,
        # The analytics key, always: a label may repeat and may change; this may not.
        "player_id": f"{PDS.video_id(analysis)}:{track_id}",
        "player_ids": [f"{PDS.video_id(analysis)}:{track_id}"],
        "track_id": track_id,
        "label": label,
        "matched_by": matched_by,
        "resolved_by": matched_by,
        "confidence": confidence,
        "matches": [],
        "reason": None,
        "needs_selection": False,
        "message": "",
        "video_id": PDS.video_id(analysis),
        "analysis_id": PDS.analysis_id(analysis),
    }


def _candidate(track_id: str, label: str, player_labels, descriptor: str = "") -> Dict:
    entry = (player_labels or {}).get(track_id) or {}
    return {"track_id": track_id, "label": label or entry.get("label"),
            "descriptor": descriptor,
            "source": entry.get("source"),
            "player_key": track_id}


def _by_position(player_labels: Dict[str, Any], position: int) -> List[str]:
    """
    Tracks whose DEFAULT ordinal is this number, whatever they are called now.

    "Player 1" keeps meaning the first track after somebody names it Aarav. Matching only
    the visible label would make the reference disappear the moment a name was typed,
    which reads to the user as the system forgetting a player it had a second ago - and
    the ordinal is on screen beside the name whenever two players share one.

    The ordinal is a position within this video's track order, so it is unique by
    construction and this lookup cannot itself create an ambiguity.
    """
    return [track for track, entry in (player_labels or {}).items()
            if entry.get("default_position") == position]


def _base_name(label: str) -> str:
    """"Aarav · Player 1" -> "Aarav". The name a person would actually type."""
    return str(label or "").split(" · ")[0].strip()


# ==================================================== priorities 1 and 2
def _by_label(reference: str, player_labels: Dict[str, Any],
              wanted_source: Optional[str]) -> List[str]:
    """
    Tracks whose display label matches the reference.

    Matched on the whole label and on the base name, so "Aarav" finds both
    "Aarav · Player 1" and "Aarav · Player 2" — and finding both is the point: a person
    typing "Aarav" means either, and this resolver must say so rather than choose.
    """
    needle = str(reference or "").strip().casefold()
    if not needle:
        return []
    hits = []
    for track, entry in (player_labels or {}).items():
        if wanted_source and entry.get("source") != wanted_source:
            continue
        label = str(entry.get("label") or "")
        if needle in (label.casefold(), _base_name(label).casefold()):
            hits.append(track)
    return hits


# ==================================================== the resolver
def resolve_player_reference(reference: str,
                             analysis: Optional[Dict[str, Any]] = None,
                             player_labels: Optional[Dict[str, Any]] = None,
                             records: Optional[Sequence[dict]] = None,
                             frames: Optional[Sequence[dict]] = None,
                             bundles: Optional[Sequence[Dict[str, Any]]] = None,
                             analysis_id: Optional[str] = None,
                             video_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Resolve one reference to one track, or say why it could not be done.

    `analysis_id` and `video_id` are accepted so a caller can state the scope it believes
    it is in; when they disagree with `analysis`, the reference is refused rather than
    resolved against the wrong footage.
    """
    text = str(reference or "").strip()
    if not text:
        return _blank(INVALID_REFERENCE, text, "No player reference was given.")

    if analysis is not None:
        if (analysis_id is not None and PDS.analysis_id(analysis) != analysis_id) or \
                (video_id is not None and PDS.video_id(analysis) != video_id):
            return _blank(CROSS_VIDEO_REJECTED, text,
                          "The reference was resolved against different footage than "
                          "the caller expected, so it was refused.")

    labels = player_labels or {}

    # ---- 1. a name somebody typed
    hits = _by_label(text, labels, PDS.USER_ENTERED)
    if len(hits) == 1:
        return _resolved(text, hits[0], labels[hits[0]]["label"],
                         USER_ENTERED_NAME, EXACT, analysis)
    if len(hits) > 1:
        return _blank(AMBIGUOUS, text, AMBIGUOUS_MESSAGE,
                      matched_by=USER_ENTERED_NAME,
                      matches=[_candidate(t, labels[t]["label"], labels) for t in hits])

    # ---- 2. the default label, "Player 2"
    default = DEFAULT_LABEL_RE.search(text)
    if default:
        position = int(default.group(1))
        wanted = f"{PDS.FALLBACK_PREFIX} {position}"
        hits = _by_position(labels, position) or _by_label(wanted, labels, None)
        if len(hits) == 1:
            return _resolved(text, hits[0], labels[hits[0]]["label"],
                             DEFAULT_PLAYER_LABEL, EXACT, analysis)
        if len(hits) > 1:
            return _blank(AMBIGUOUS, text, AMBIGUOUS_MESSAGE,
                          matched_by=DEFAULT_PLAYER_LABEL,
                          matches=[_candidate(t, labels[t]["label"], labels)
                                   for t in hits])
        return _blank(NOT_FOUND, text,
                      f"There is no {wanted} in this video.")

    # ---- 5. a track id, accepted from advanced users but never displayed
    track = TRACK_RE.search(text)
    if track:
        wanted = f"track_{int(track.group(1))}"
        if wanted in labels:
            return _resolved(text, wanted, labels[wanted]["label"], TRACK_ID, EXACT,
                             analysis)
        return _blank(NOT_FOUND, text, f"There is no {wanted} in this video.")

    # ---- 3 and 4. appearance, alone or composite
    #
    # Delegated to `visual_descriptor`, which already applies the descriptor ladder and
    # refuses a colour shared by two tracks. Reimplementing that here would produce a
    # second opinion on which descriptions are unique.
    if analysis is None:
        return _blank(NOT_FOUND, text)
    parsed = VD.parse(text)
    if not (parsed.get("colours") or parsed.get("positions")):
        return _blank(INVALID_REFERENCE, text)

    composite = bool(parsed.get("positions")) or len(parsed.get("colours") or []) > 1
    matched_by = COMPOSITE_DESCRIPTOR if composite else APPEARANCE_DESCRIPTOR

    result = VD.resolve(analysis, text, records, frames, bundles)
    status = result.get("status")

    if status == PR.RESOLVED:
        track_id = result.get("track_id")
        label = (labels.get(track_id) or {}).get("label") \
            or (result.get("label") or {}).get("label")
        return _resolved(text, track_id, label, matched_by, DESCRIPTOR, analysis)

    if status == PR.AMBIGUOUS:
        matches = []
        for card in result.get("candidates") or []:
            track_id = f"track_{card.get('track_id')}"
            matches.append(_candidate(
                track_id, (labels.get(track_id) or {}).get("label"), labels,
                descriptor=card.get("court_label") or ""))
            matches[-1]["attributes"] = card.get("attributes") or []
            matches[-1]["court_label"] = card.get("court_label")
        return _blank(AMBIGUOUS, text, result.get("message") or AMBIGUOUS_MESSAGE,
                      matched_by=matched_by, matches=matches)

    if status == PR.CROSS_VIDEO_RECORD_REJECTED:
        return _blank(CROSS_VIDEO_REJECTED, text,
                      result.get("message") or MESSAGES[CROSS_VIDEO_REJECTED],
                      matched_by=matched_by)

    return _blank(NOT_FOUND, text, result.get("message") or MESSAGES[NOT_FOUND],
                  matched_by=matched_by)


# ==================================================== finding references in a question
def extract_references(question: str,
                       player_labels: Optional[Dict[str, Any]] = None
                       ) -> List[Dict[str, Any]]:
    """
    Every player reference in a question, in the order they appear.

    Names are found by matching the labels that EXIST in this video, never by guessing
    which words look like a name. A question mentioning somebody who is not in this
    footage therefore yields no reference for them, which is the truthful outcome.
    """
    text = str(question or "")
    found: List[Dict[str, Any]] = []

    def add(position, value, kind):
        if any(existing["at"] == position for existing in found):
            return
        found.append({"at": position, "text": value, "kind": kind})

    for track, entry in (player_labels or {}).items():
        for candidate in {str(entry.get("label") or ""),
                          _base_name(entry.get("label") or "")}:
            if not candidate:
                continue
            match = re.search(rf"(?<!\w){re.escape(candidate)}(?!\w)", text,
                              re.IGNORECASE)
            if match:
                kind = (USER_ENTERED_NAME if entry.get("source") == PDS.USER_ENTERED
                        else DEFAULT_PLAYER_LABEL)
                add(match.start(), match.group(0), kind)

    for match in DEFAULT_LABEL_RE.finditer(text):
        add(match.start(), match.group(0), DEFAULT_PLAYER_LABEL)
    for match in TRACK_RE.finditer(text):
        add(match.start(), match.group(0), TRACK_ID)

    # Appearance phrases: a colour, optionally with a garment and a court position.
    for match in re.finditer(
            r"(?<!\w)((?:the\s+)?(?:player\s+)?(?:in\s+|wearing\s+)?"
            r"(?P<colour>black|white|red|blue|yellow|green|orange|purple|pink|grey|gray)"
            r"(?:\s+(?:shirt|jersey|top|shorts))?"
            r"(?:\s+(?:player|one))?"
            r"(?:\s+(?:with|and)\s+\w+\s+shorts)?"
            r"(?:\s+(?:in|on|at)\s+the\s+(?:back|front|left|right)(?:\s+court)?)?)",
            text, re.IGNORECASE):
        add(match.start(), match.group(0).strip(), APPEARANCE_DESCRIPTOR)

    return sorted(found, key=lambda item: item["at"])


def resolve_question(question: str,
                     analysis: Optional[Dict[str, Any]] = None,
                     player_labels: Optional[Dict[str, Any]] = None,
                     records: Optional[Sequence[dict]] = None,
                     frames: Optional[Sequence[dict]] = None,
                     bundles: Optional[Sequence[Dict[str, Any]]] = None
                     ) -> Dict[str, Any]:
    """
    Every reference in a question, resolved.

    `blocked` is the caller's gate: when it is true at least one reference could not be
    resolved to exactly one player, and NO language model may be called. Generating a
    comparison at that point would answer about a player nobody chose.
    """
    references = extract_references(question, player_labels)
    resolutions = [resolve_player_reference(item["text"], analysis, player_labels,
                                            records, frames, bundles)
                   for item in references]

    unresolved = [r for r in resolutions if r["status"] != RESOLVED]
    resolved = [r for r in resolutions if r["status"] == RESOLVED]

    # The same track named twice ("compare Aarav and Aarav") is one player, not two.
    seen, unique = set(), []
    for entry in resolved:
        if entry["track_id"] in seen:
            continue
        seen.add(entry["track_id"])
        unique.append(entry)

    ambiguous = [r for r in unresolved if r["status"] == AMBIGUOUS]

    # One status for the whole question, worst-first. A question that resolved three
    # references and failed the fourth is not RESOLVED: answering it would silently drop
    # the player whose reference failed.
    if ambiguous:
        status = AMBIGUOUS
    elif any(r["status"] == CROSS_VIDEO_REJECTED for r in unresolved):
        status = CROSS_VIDEO_REJECTED
    elif unresolved:
        status = unresolved[0]["status"]
    elif unique:
        status = RESOLVED
    else:
        status = NOT_FOUND

    return {
        "service_version": SERVICE_VERSION,
        "question": question,
        "status": status,
        # The documented shape: one entry per resolved reference, carrying the track it
        # names, the label to show for it, and how it was matched.
        "references": [{"track_id": r["track_id"], "label": r["label"],
                        "resolved_by": r["resolved_by"],
                        "reference": r["reference"]} for r in unique],
        "player_ids": [r["player_id"] for r in unique],
        "found": references,
        "resolutions": resolutions,
        "players": unique,
        "unresolved": unresolved,
        "blocked": bool(unresolved),
        # A BOOL, so a caller cannot accidentally treat "which candidates" as "does this
        # need a choice". The candidates live in `selection_required`.
        "needs_selection": bool(ambiguous),
        "selection_required": ambiguous,
        "reason": ambiguous[0]["reason"] if ambiguous else None,
        "intent": SHOW_REQUEST if SHOW_RE.search(str(question or "")) else None,
        "no_guessing": NO_GUESSING,
    }


# ==================================================== the documented entry point
def resolve(question: str,
            analysis: Optional[Dict[str, Any]] = None,
            analysis_id: Optional[str] = None,
            video_id: Optional[str] = None,
            players: Optional[Sequence[Any]] = None,
            player_labels: Optional[Dict[str, Any]] = None,
            appearance_records: Optional[Sequence[dict]] = None,
            frames: Optional[Sequence[dict]] = None,
            bundles: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """
    The function every view calls. Scope in, resolved players out.

    This is the ONLY entry point a view, chart, card or report is meant to use. It exists
    so that "which player did they mean" has one answer per question in this product: a
    second implementation would not announce itself, it would simply return a different
    track for the same words on a different screen, and both screens would look right.

    `players` is accepted so a caller can pass the bundles it is rendering and have the
    label map built from exactly those, rather than from a set assembled elsewhere. When
    `player_labels` is supplied it wins, because it is already the map the screen is
    displaying and resolving against a second map would let the name on the card and the
    name in the answer disagree.
    """
    labels = player_labels
    if labels is None:
        labels = PDS.resolve_player_labels(
            video_id or PDS.video_id(analysis),
            analysis_id or PDS.analysis_id(analysis),
            players or [], analysis, appearance_records)

    if analysis is not None:
        if (analysis_id is not None and PDS.analysis_id(analysis) != analysis_id) or \
                (video_id is not None and PDS.video_id(analysis) != video_id):
            refused = _blank(CROSS_VIDEO_REJECTED, str(question or ""),
                             "The question was resolved against different footage than "
                             "the caller expected, so it was refused.")
            return {"service_version": SERVICE_VERSION, "question": question,
                    "status": CROSS_VIDEO_REJECTED, "references": [], "player_ids": [],
                    "found": [], "resolutions": [refused], "players": [],
                    "unresolved": [refused], "blocked": True,
                    "needs_selection": False, "selection_required": [],
                    "reason": None, "intent": None, "no_guessing": NO_GUESSING}

    return resolve_question(question, analysis, labels, appearance_records, frames,
                            bundles)


# ==================================================== advanced details
def advanced_details(track_id: str, player_labels: Optional[Dict[str, Any]] = None,
                     analysis: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """
    The technical identity of one player, for the Advanced Details drawer only.

    A track id is the internal key and it belongs where somebody has asked to see the
    internals. On a normal screen it is noise that makes a coaching product look like a
    debugger, so this returns the fields rather than rendering them, and the one caller
    renders them inside a collapsed expander.
    """
    entry = (player_labels or {}).get(track_id) or {}
    scope = (PDS.analysis_id(analysis) if analysis is not None
             else str(entry.get("analysis_id") or ""))
    video = (PDS.video_id(analysis) if analysis is not None
             else str(entry.get("video_id") or ""))
    return {
        "Player Label": str(entry.get("label") or ""),
        "Label Source": str(entry.get("source") or PDS.DEFAULT),
        "Track ID": str(track_id),
        "Analysis ID": scope,
        "Video ID": video,
    }


# ==================================================== scoped selection
SELECTION_KEY = "player_reference_selection"
STALE = "STALE_SELECTION"
CURRENT = "CURRENT_SELECTION"


def selection_record(analysis: Optional[Dict[str, Any]], track_id: str,
                     reference: str = "") -> Dict[str, Any]:
    """
    What a confirmed selection stores.

    The track id, with its video and analysis. Never the name: names are not unique, so a
    stored name would re-resolve to a different player the moment a second one shared it.
    """
    return {"video_id": PDS.video_id(analysis),
            "analysis_id": PDS.analysis_id(analysis),
            "track_id": str(track_id),
            "reference": str(reference or "")}


def selection_is_current(stored: Optional[Dict[str, Any]],
                         analysis: Optional[Dict[str, Any]]) -> bool:
    if not stored:
        return False
    return (stored.get("video_id") == PDS.video_id(analysis)
            and stored.get("analysis_id") == PDS.analysis_id(analysis))


STALE_SELECTION = ("The previously selected player belongs to different footage and is "
                   "no longer applied.")


def validate_selection(stored: Optional[Dict[str, Any]],
                       analysis: Optional[Dict[str, Any]],
                       player_labels: Optional[Dict[str, Any]] = None
                       ) -> Dict[str, Any]:
    """
    Check a stored selection against the analysis on screen, on every render.

    Checked on READ rather than cleared on write, because the write that invalidates a
    selection happens somewhere else entirely - a different video is loaded, a run is
    re-analysed - and a selection that is only cleared by the code that knows to clear it
    is a selection that survives every path nobody thought of.

    A stale selection is DISCARDED, never re-pointed at whichever track now happens to
    carry that id: `track_1` in another video is a different person.
    """
    if not stored:
        return {"status": None, "current": False, "track_id": None, "message": ""}
    if not selection_is_current(stored, analysis):
        return {"status": STALE, "current": False, "track_id": None,
                "message": STALE_SELECTION,
                "stored_video_id": stored.get("video_id"),
                "stored_analysis_id": stored.get("analysis_id")}
    track = stored.get("track_id")
    if player_labels is not None and track not in player_labels:
        return {"status": STALE, "current": False, "track_id": None,
                "message": ("The previously selected player is not present in this "
                            "analysis and is no longer applied.")}
    return {"status": CURRENT, "current": True, "track_id": track, "message": ""}
