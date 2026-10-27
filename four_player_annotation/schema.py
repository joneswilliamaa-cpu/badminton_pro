"""
The stroke-event record (`four_player_stroke_annotation/1`): vocabulary, stable ids and
validation. No I/O.

STATUSES
    DRAFT         created (from an AI candidate or by hand); nothing confirmed by a person yet
    PENDING       a person confirmed the hitter and the stroke and submitted it for review
    NEEDS_REVIEW  flagged by the annotator, or returned by the reviewer
    VERIFIED      approved by a different, authorised reviewer
    REJECTED      a false contact candidate, or rejected on review
A deleted event keeps its record and history; it is hidden, never erased.

HITTER
    A, B, C, D    match-local slots chosen by a person. A slot is a position in ONE match, never a
                  person's identity across matches, and never inferred from a tracker id
    UNKNOWN       a person decided the hitter cannot be identified
    UNRESOLVED    not decided yet (cannot be submitted)

STROKE
    stroke_status LABELLED (a label from the configured taxonomy), UNKNOWN (a person decided it
                  cannot be told), UNRESOLVED (not decided yet; cannot be submitted).
                  "unknown" is a status, never a class.

UNCERTAINTY (version 2), kept separately for the hitter and the stroke
    hitter_uncertainty / stroke_uncertainty   null, or {reason, candidates, note}: WHY it is not
                  decided. A recorded hitter uncertainty means the hitter is UNKNOWN or UNRESOLVED -
                  a guessed slot is never stored as the hitter. A stroke uncertainty means the
                  stroke is not LABELLED, except DEFINITION_UNCLEAR (a chosen draft label whose
                  definition boundary goes to the owner). `candidates` names what it might be
                  (slots, or draft labels); it is evidence for a reviewer, never a label.
                  POSSIBLE_PUSH_RUSH is how a push / rush is recorded while push/rush is
                  unresolved: never as drive, net_shot or any other label.
    Submitting an UNKNOWN hitter or stroke needs its reason.
"""
from __future__ import annotations

import datetime
import hashlib
import math
import re
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "four_player_stroke_annotation/2"
FINGERPRINT_METHOD = "sha256_of_file_bytes/1"

SLOTS = ("A", "B", "C", "D")
HITTER_UNKNOWN, HITTER_UNRESOLVED = "UNKNOWN", "UNRESOLVED"
HITTER_VALUES = SLOTS + (HITTER_UNKNOWN, HITTER_UNRESOLVED)

LABELLED, UNKNOWN, UNRESOLVED = "LABELLED", "UNKNOWN", "UNRESOLVED"
STROKE_STATUSES = (LABELLED, UNKNOWN, UNRESOLVED)

DRAFT, PENDING, NEEDS_REVIEW, VERIFIED, REJECTED = (
    "DRAFT", "PENDING", "NEEDS_REVIEW", "VERIFIED", "REJECTED")
STATUSES = (DRAFT, PENDING, NEEDS_REVIEW, VERIFIED, REJECTED)

AI_PROPOSED, MANUAL = "AI_PROPOSED", "MANUAL"
# created by a person, after looking at the frames, from an aligned dataset reference
# (references.py); the reference's own label is kept apart in source_refs
REFERENCE_SUGGESTED = "REFERENCE_SUGGESTED"
ORIGINS = (AI_PROPOSED, MANUAL, REFERENCE_SUGGESTED)
REFERENCE_SOURCE_PREFIX = "REFERENCE:"

VISIBILITY = ("CLEAR", "PARTIALLY_OCCLUDED", "NOT_VISIBLE", "OFF_FRAME", "NOT_ASSESSED")
QUALITY = ("GOOD", "UNCERTAIN_TIMING", "POOR", "NOT_ASSESSED")
REVIEW_STATES = ("NOT_REVIEWED", "APPROVED", "RETURNED", "REJECTED")
TEAMS = ("T1", "T2")

HITTER_UNCERTAINTY_REASONS = ("OCCLUDED_AT_CONTACT", "PLAYERS_OVERLAP", "OUT_OF_FRAME",
                              "TRACK_IDENTITY_UNCERTAIN", "OTHER")
STROKE_UNCERTAINTY_REASONS = ("CONTACT_NOT_VISIBLE", "TRAJECTORY_UNCLEAR", "BETWEEN_CANDIDATES",
                              "POSSIBLE_PUSH_RUSH", "NOT_A_CANDIDATE_LABEL",
                              "DEFINITION_UNCLEAR", "OTHER")
# the reasons that put an example on the owner's taxonomy-review list
TAXONOMY_REVIEW_REASONS = ("BETWEEN_CANDIDATES", "POSSIBLE_PUSH_RUSH", "NOT_A_CANDIDATE_LABEL",
                           "DEFINITION_UNCLEAR")
# the only stroke reason that may accompany a LABELLED stroke
LABELLED_MAY_CARRY = ("DEFINITION_UNCLEAR",)
NOTE_REQUIRED = ("OTHER", "NOT_A_CANDIDATE_LABEL")
# statuses and placeholders that are never a stroke class, whatever a taxonomy file says
NOT_CLASSES = ("unknown", "unresolved", "out", "out_of_scope", "out-of-scope", "none", "n/a")

TIME_SOURCE_PTS = "CONTAINER_PTS"

_SHA = re.compile(r"^[0-9a-f]{64}$")
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="microseconds")


def _int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def is_sha256(v) -> bool:
    return isinstance(v, str) and bool(_SHA.match(v))


def is_identifier(v) -> bool:
    return isinstance(v, str) and bool(_ID.match(v))


# ------------------------------------------------------------------ stable identifiers
def video_ref(video_sha256: str) -> str:
    """Pseudonymous video identifier: never a file name, never a match title."""
    return "vid_" + video_sha256[:12]


def default_match_id(video_sha256: str) -> str:
    return "match_" + video_sha256[:12]


def rally_id(match_id: str, rally_number: int) -> str:
    return "%s_r%03d" % (match_id, int(rally_number))


def event_id(video_sha256: str, origin: str, origin_key: str) -> str:
    """Fixed when the event is created and never recomputed, so editing the contact frame does
    not change it. An AI-proposed event's key is the AI event's own key, so the same AI event
    cannot be imported twice."""
    raw = "%s|%s|%s" % (video_sha256, origin, origin_key)
    return "fpe_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:20]


# ------------------------------------------------------------------ the record
def new_event(*, video_sha256: str, match_id: str, rally_number: int, contact_frame: int,
              contact_time_s: Optional[float], origin: str, origin_key: str, annotator_id: str,
              taxonomy: Dict[str, Any], source_refs: Optional[List[Dict[str, Any]]] = None,
              interval: Optional[List[int]] = None, ai_suggestions_shown: bool = False,
              synthetic: bool = False, guidance_version: Optional[str] = None
              ) -> Dict[str, Any]:
    ts = now()
    return {
        "schema_version": SCHEMA_VERSION,
        "event_id": event_id(video_sha256, origin, origin_key),
        "match_id": match_id,
        "rally_number": int(rally_number),
        "rally_id": rally_id(match_id, rally_number),
        "video_ref": video_ref(video_sha256),
        "video_sha256": video_sha256,
        "fingerprint_method": FINGERPRINT_METHOD,
        "contact_frame": int(contact_frame),
        "contact_time_s": contact_time_s,
        "contact_time_source": TIME_SOURCE_PTS if contact_time_s is not None else None,
        "contact_interval": list(interval) if interval else None,
        "hitter": HITTER_UNRESOLVED,
        "hitter_track_id_at_contact": None,
        "hitter_confirmed_by": None,
        "hitter_uncertainty": None,
        "stroke_label": None,
        "stroke_status": UNRESOLVED,
        "stroke_confirmed_by": None,
        "stroke_uncertainty": None,
        "taxonomy_id": taxonomy["id"],
        "taxonomy_version": taxonomy["version"],
        "taxonomy_status": taxonomy["status"],
        "guidance_version": guidance_version,
        "contact_visibility": "NOT_ASSESSED",
        "contact_quality": "NOT_ASSESSED",
        "status": DRAFT,
        "origin": origin,
        "source_refs": list(source_refs or []),
        "ai_suggestions_shown": bool(ai_suggestions_shown),
        "annotator_id": annotator_id,
        "annotator_notes": "",
        "reviewer_id": None,
        "review_status": "NOT_REVIEWED",
        "reviewer_notes": "",
        "near_duplicate_of": None,
        "deleted": False,
        "synthetic": bool(synthetic),
        "created_at": ts,
        "modified_at": ts,
    }


def _uncertainty_problems(u, kind: str, reasons, allowed) -> List[str]:
    """Problems with one uncertainty object; `allowed` limits its candidates (None = any)."""
    if u is None:
        return []
    if not isinstance(u, dict) or set(u) - {"reason", "candidates", "note"}:
        return ["%s_UNCERTAINTY_MALFORMED" % kind]
    out = []
    reason, cands, note = u.get("reason"), u.get("candidates", []), u.get("note", "")
    if reason not in reasons:
        out.append("%s_UNCERTAINTY_REASON" % kind)
    if not isinstance(note, str) or len(note) > 1000:
        out.append("%s_UNCERTAINTY_NOTE" % kind)
    elif reason in NOTE_REQUIRED and not note.strip():
        out.append("%s_UNCERTAINTY_NOTE_REQUIRED" % kind)
    if not isinstance(cands, list) or not all(isinstance(c, str) and c for c in cands) or \
            len(set(cands)) != len(cands):
        out.append("%s_UNCERTAINTY_CANDIDATES" % kind)
    elif allowed is not None and any(c not in allowed for c in cands):
        out.append("%s_UNCERTAINTY_CANDIDATE_NOT_ALLOWED" % kind)
    elif reason == "BETWEEN_CANDIDATES" and len(cands) < 2:
        out.append("%s_UNCERTAINTY_NEEDS_TWO_CANDIDATES" % kind)
    return out


def uncertainty(reason: Optional[str], candidates=(), note: str = "") -> Optional[Dict[str, Any]]:
    """The uncertainty object, or None when no reason is given."""
    if not reason:
        return None
    return {"reason": reason, "candidates": list(candidates), "note": note or ""}


def reference_refs(rec: Dict[str, Any]) -> List[Dict[str, Any]]:
    """The dataset-reference entries of a record's source_refs (references.py)."""
    refs = rec.get("source_refs") if isinstance(rec, dict) else None
    return [s for s in (refs if isinstance(refs, list) else [])
            if isinstance(s, dict) and str(s.get("source") or "").startswith(
                REFERENCE_SOURCE_PREFIX)]


def _reference_problems(rec: Dict[str, Any]) -> List[str]:
    """A REFERENCE_SUGGESTED event carries exactly one well-formed reference, never marked
    verified, and records that suggestions were shown; no other event carries one."""
    refs = reference_refs(rec)
    if rec.get("origin") != REFERENCE_SUGGESTED:
        return ["REFERENCE_SOURCE_ON_A_NON_REFERENCE_EVENT"] if refs else []
    if len(refs) != 1:
        return ["REFERENCE_EVENT_WITHOUT_EXACTLY_ONE_REFERENCE_SOURCE"]
    r, out = refs[0], []
    if not str(r["source"])[len(REFERENCE_SOURCE_PREFIX):] or \
            not isinstance(r.get("source_ref"), str) or not r["source_ref"]:
        out.append("REFERENCE_SOURCE_INCOMPLETE")
    if not isinstance(r.get("reference_label"), dict):
        out.append("REFERENCE_LABEL_MISSING")
    if r.get("verified") is not False:
        out.append("REFERENCE_MARKED_VERIFIED")
    if rec.get("ai_suggestions_shown") is not True:
        out.append("REFERENCE_EVENT_WITHOUT_SUGGESTIONS_SHOWN")
    return out


def validate_event(rec: Dict[str, Any], taxonomy: Optional[Dict[str, Any]] = None,
                   frame_count: Optional[int] = None) -> List[str]:
    """Every problem with one record. An empty list means the record may be saved."""
    if not isinstance(rec, dict):
        return ["NOT_AN_OBJECT"]
    out = []
    if rec.get("schema_version") != SCHEMA_VERSION:
        out.append("SCHEMA_VERSION")
    for k in ("event_id", "match_id", "rally_id", "video_ref", "annotator_id"):
        if not is_identifier(rec.get(k)):
            out.append("BAD_IDENTIFIER:%s" % k)
    if not is_sha256(rec.get("video_sha256")):
        out.append("VIDEO_SHA256")
    if not _int(rec.get("rally_number")) or rec["rally_number"] < 1:
        out.append("RALLY_NUMBER")
    elif is_identifier(rec.get("match_id")) and \
            rec.get("rally_id") != rally_id(rec["match_id"], rec["rally_number"]):
        out.append("RALLY_ID_DOES_NOT_MATCH")
    f = rec.get("contact_frame")
    if not _int(f) or f < 0:
        out.append("CONTACT_FRAME")
    elif frame_count is not None and f >= frame_count:
        out.append("CONTACT_FRAME_OUT_OF_RANGE")
    t = rec.get("contact_time_s")
    if t is not None and (not _num(t) or t < 0):
        out.append("CONTACT_TIME")
    iv = rec.get("contact_interval")
    if iv is not None:
        if not (isinstance(iv, list) and len(iv) == 2 and all(_int(v) for v in iv)
                and 0 <= iv[0] <= iv[1]):
            out.append("CONTACT_INTERVAL")
        elif _int(f) and not iv[0] <= f <= iv[1]:
            out.append("CONTACT_FRAME_OUTSIDE_INTERVAL")
        elif frame_count is not None and iv[1] >= frame_count:
            out.append("CONTACT_INTERVAL_OUT_OF_RANGE")
    if rec.get("hitter") not in HITTER_VALUES:
        out.append("HITTER")
    if rec.get("hitter_track_id_at_contact") is not None and \
            not _int(rec.get("hitter_track_id_at_contact")):
        out.append("HITTER_TRACK_ID")
    st, lab = rec.get("stroke_status"), rec.get("stroke_label")
    if st not in STROKE_STATUSES:
        out.append("STROKE_STATUS")
    elif st == LABELLED:
        if not isinstance(lab, str) or not lab:
            out.append("LABELLED_WITHOUT_LABEL")
        elif lab.strip().lower() in NOT_CLASSES:
            out.append("NOT_A_STROKE_CLASS")
        elif taxonomy is not None and lab not in taxonomy["labels"]:
            out.append("LABEL_NOT_IN_TAXONOMY")
    elif lab is not None:
        out.append("LABEL_ON_A_NON_LABELLED_STROKE")
    if rec.get("contact_visibility") not in VISIBILITY:
        out.append("CONTACT_VISIBILITY")
    if rec.get("contact_quality") not in QUALITY:
        out.append("CONTACT_QUALITY")
    status = rec.get("status")
    if status not in STATUSES:
        out.append("STATUS")
    if rec.get("origin") not in ORIGINS:
        out.append("ORIGIN")
    if rec.get("review_status") not in REVIEW_STATES:
        out.append("REVIEW_STATUS")
    # a person must have confirmed what a submitted record says
    if status in (PENDING, VERIFIED):
        if rec.get("hitter") == HITTER_UNRESOLVED or not rec.get("hitter_confirmed_by"):
            out.append("HITTER_NOT_CONFIRMED_BY_A_PERSON")
        if st == UNRESOLVED or not rec.get("stroke_confirmed_by"):
            out.append("STROKE_NOT_CONFIRMED_BY_A_PERSON")
    if status == VERIFIED:
        if rec.get("review_status") != "APPROVED" or not rec.get("reviewer_id"):
            out.append("VERIFIED_WITHOUT_APPROVAL")
        elif rec.get("reviewer_id") == rec.get("annotator_id"):
            out.append("REVIEWER_IS_THE_ANNOTATOR")
    if status != VERIFIED and rec.get("review_status") == "APPROVED":
        out.append("APPROVED_BUT_NOT_VERIFIED")
    # uncertainty, kept separately for the hitter and the stroke
    hu, su = rec.get("hitter_uncertainty"), rec.get("stroke_uncertainty")
    out += _uncertainty_problems(hu, "HITTER", HITTER_UNCERTAINTY_REASONS, SLOTS)
    out += _uncertainty_problems(su, "STROKE", STROKE_UNCERTAINTY_REASONS,
                                 taxonomy["labels"] if taxonomy is not None else None)
    if isinstance(hu, dict) and rec.get("hitter") in SLOTS:
        out.append("HITTER_SLOT_WITH_UNCERTAINTY")      # a guessed slot is never the hitter
    if isinstance(su, dict) and st == LABELLED and su.get("reason") not in LABELLED_MAY_CARRY:
        out.append("LABELLED_STROKE_WITH_UNCERTAINTY")
    if status in (PENDING, VERIFIED):
        if rec.get("hitter") == HITTER_UNKNOWN and not isinstance(hu, dict):
            out.append("HITTER_UNKNOWN_WITHOUT_REASON")
        if st == UNKNOWN and not isinstance(su, dict):
            out.append("STROKE_UNKNOWN_WITHOUT_REASON")
    gv = rec.get("guidance_version")
    if gv is not None and (not isinstance(gv, str) or not gv or len(gv) > 128):
        out.append("GUIDANCE_VERSION")
    for k in ("ai_suggestions_shown", "deleted", "synthetic"):
        if not isinstance(rec.get(k), bool):
            out.append("FLAG:%s" % k)
    if not isinstance(rec.get("source_refs"), list):
        out.append("SOURCE_REFS")
    else:
        out += _reference_problems(rec)
    for k in ("created_at", "modified_at"):
        try:
            datetime.datetime.fromisoformat(str(rec.get(k)))
        except ValueError:
            out.append("TIMESTAMP:%s" % k)
    return out
