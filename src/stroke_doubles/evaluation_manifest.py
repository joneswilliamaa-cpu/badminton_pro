"""
The doubles stroke evaluation manifest (`doubles_stroke_evaluation_manifest/1`): what a dataset
must declare before ANY singles or doubles stroke number may be computed. It extends the
existing contact evaluation manifest (src/contact_events/evaluation_manifest: annotators,
partitions, hitter boxes) with what stroke classification needs; it never replaces it.

EVERY SESSION DECLARES
    session_id, dataset, video_sha256           content identity (pseudonymous; never a file path)
    match_format                                SINGLES or DOUBLES
    partition, group                            TRAIN / DEV / HELDOUT, assigned by MATCH group
    permissions                                 references to the rights decision and the consent
                                                record (the records live in their own ledgers;
                                                this file only points at them)
    provenance                                  source and who obtained it
    player_slots                                pseudonymous P1..P4 (DOUBLES: exactly four)
    annotators                                  pass_1, pass_2, adjudicator: three distinct ids
    label_files                                 sha256 of both blind passes and the adjudicated file
    events[]                                    frame, timestamp, hitter, stroke, conditions,
                                                uncertainty
    exclusions[]                                frame intervals not scored, with a reason

HITTER LABELS reuse `contact_hitter_label/1` kinds: PERSON_BOX (a box the annotator DRAWS, blind
to the tracker), UNSURE, NOT_VISIBLE. A DOUBLES event needs a hitter label - a court half names
two people. At scoring time a box is matched to a track by the existing
`evaluation_manifest.hitter_track_from_box`.

STROKE LABELS are in the evaluated classifier's OWN taxonomy (`classifier_taxonomy.labels`),
never mapped from another one. `stroke_status` LABELLED / UNSURE / NOT_A_STROKE.

REFUSED: a `template` manifest as a dataset; a group in two partitions; a DOUBLES session without
four player slots; any `name`-like key; a HELDOUT set without DOUBLES sessions (singles-only
evaluation cannot validate doubles).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Sequence

SCHEMA = "doubles_stroke_evaluation_manifest/1"
FORMATS = ("SINGLES", "DOUBLES")
PARTITIONS = ("TRAIN", "DEV", "HELDOUT")
HITTER_KINDS = ("PERSON_BOX", "UNSURE", "NOT_VISIBLE")
STROKE_STATUSES = ("LABELLED", "UNSURE", "NOT_A_STROKE")
CONDITIONS = ("occlusion", "crossing", "missing_pose", "shuttle_gap", "front_court",
              "rear_court", "track_id_change", "invalid_geometry", "overlapping_events")
SLOT = re.compile(r"^P[1-4]$")
SHA = re.compile(r"^[0-9a-f]{64}$")
NAME_KEYS = re.compile(r"(^|_)(name|player_name|full_name|athlete)$", re.I)


def _walk_keys(x, path=""):
    if isinstance(x, dict):
        for k, v in x.items():
            yield path + "/" + str(k), str(k)
            yield from _walk_keys(v, path + "/" + str(k))
    elif isinstance(x, list):
        for i, v in enumerate(x):
            yield from _walk_keys(v, "%s[%d]" % (path, i))


def validate(manifest: Dict[str, Any]) -> List[str]:
    """Every reason this manifest cannot define an evaluation; [] when it can."""
    e: List[str] = []
    if not isinstance(manifest, dict):
        return ["NOT_AN_OBJECT"]
    if manifest.get("schema") != SCHEMA:
        e.append("SCHEMA_NOT_%s" % SCHEMA)
    if manifest.get("template") is not False:
        e.append("TEMPLATE_IS_NOT_A_DATASET")
    for k in ("manifest_version", "annotation_version"):
        if not manifest.get(k):
            e.append("MISSING:%s" % k)
    tax = manifest.get("classifier_taxonomy") or {}
    labels = tax.get("labels")
    if not tax.get("id") or not isinstance(labels, list) or not labels or \
            len(set(labels)) != len(labels):
        e.append("CLASSIFIER_TAXONOMY_MISSING_OR_INVALID")
        labels = []
    acc = manifest.get("acceptance_criteria") or {}
    if not acc.get("path") or not SHA.match(str(acc.get("sha256") or "")):
        e.append("ACCEPTANCE_CRITERIA_NOT_REFERENCED")
    cm = manifest.get("contact_manifest") or {}
    if not cm.get("path") or not SHA.match(str(cm.get("sha256") or "")):
        e.append("CONTACT_MANIFEST_NOT_REFERENCED")
    for path, key in _walk_keys(manifest):
        if NAME_KEYS.search(key):
            e.append("NAME_FIELD_FORBIDDEN:%s" % path)
    sessions = manifest.get("sessions")
    if not isinstance(sessions, list) or not sessions:
        return e + ["NO_SESSIONS"]
    group_part: Dict[str, set] = {}
    ids = set()
    for i, s in enumerate(sessions):
        where = "sessions[%d]" % i
        sid = s.get("session_id")
        if not sid or sid in ids:
            e.append("%s:SESSION_ID_MISSING_OR_DUPLICATE" % where)
        ids.add(sid)
        if not SHA.match(str(s.get("video_sha256") or "")):
            e.append("%s:VIDEO_SHA256_INVALID" % where)
        fmt = s.get("match_format")
        if fmt not in FORMATS:
            e.append("%s:MATCH_FORMAT_INVALID" % where)
        part = s.get("partition")
        if part not in PARTITIONS:
            e.append("%s:PARTITION_INVALID" % where)
        if not s.get("group"):
            e.append("%s:GROUP_MISSING" % where)
        else:
            group_part.setdefault(s["group"], set()).add(part)
        perm = s.get("permissions") or {}
        for k in ("rights_decision_ref", "consent_ref"):
            if not perm.get(k):
                e.append("%s:PERMISSION_REFERENCE_MISSING:%s" % (where, k))
        if not SHA.match(str(perm.get("declaration_sha256") or "")):
            e.append("%s:RIGHTS_DECLARATION_SHA256_MISSING" % where)
        prov = s.get("provenance") or {}
        if not prov.get("source") or not prov.get("obtained_by"):
            e.append("%s:PROVENANCE_INCOMPLETE" % where)
        slots = s.get("player_slots") or []
        if not all(isinstance(x, str) and SLOT.match(x) for x in slots) or \
                len(set(slots)) != len(slots):
            e.append("%s:PLAYER_SLOTS_INVALID" % where)
        if fmt == "DOUBLES" and len(set(slots)) != 4:
            e.append("%s:DOUBLES_NEEDS_FOUR_PLAYER_SLOTS" % where)
        if fmt == "SINGLES" and len(set(slots)) != 2:
            e.append("%s:SINGLES_NEEDS_TWO_PLAYER_SLOTS" % where)
        ann = s.get("annotators") or {}
        people = [ann.get(k) for k in ("pass_1", "pass_2", "adjudicator")]
        if not all(people) or len(set(people)) != 3:
            e.append("%s:THREE_DISTINCT_ANNOTATORS_REQUIRED" % where)
        lf = s.get("label_files") or {}
        for k in ("pass_1_sha256", "pass_2_sha256", "adjudicated_sha256"):
            if not SHA.match(str(lf.get(k) or "")):
                e.append("%s:LABEL_FILE_HASH_INVALID:%s" % (where, k))
        frames = set()
        for j, ev in enumerate(s.get("events") or []):
            w = "%s.events[%d]" % (where, j)
            f = ev.get("frame")
            if not isinstance(f, int) or isinstance(f, bool) or f < 0 or f in frames:
                e.append("%s:FRAME_INVALID_OR_DUPLICATE" % w)
            frames.add(f)
            st = ev.get("stroke_status")
            if st not in STROKE_STATUSES:
                e.append("%s:STROKE_STATUS_INVALID" % w)
            if st == "LABELLED" and ev.get("stroke") not in labels:
                e.append("%s:STROKE_NOT_IN_CLASSIFIER_TAXONOMY" % w)
            if st != "LABELLED" and ev.get("stroke") is not None:
                e.append("%s:STROKE_GIVEN_WITHOUT_LABELLED_STATUS" % w)
            h = ev.get("hitter") or {}
            if fmt == "DOUBLES" and h.get("kind") not in HITTER_KINDS:
                e.append("%s:DOUBLES_EVENT_NEEDS_HITTER_LABEL" % w)
            if h.get("kind") == "PERSON_BOX":
                box = h.get("box")
                if not (isinstance(box, list) and len(box) == 4 and
                        all(isinstance(v, (int, float)) for v in box) and
                        box[2] > box[0] and box[3] > box[1]):
                    e.append("%s:HITTER_BOX_INVALID" % w)
            if h.get("player_slot") is not None and h["player_slot"] not in slots:
                e.append("%s:HITTER_SLOT_NOT_DECLARED" % w)
            bad = [c for c in ev.get("conditions") or [] if c not in CONDITIONS]
            if bad:
                e.append("%s:CONDITION_UNKNOWN:%s" % (w, ",".join(map(str, bad))))
        for k, x in enumerate(s.get("exclusions") or []):
            fr = x.get("frames")
            if not (isinstance(fr, list) and len(fr) == 2 and fr[0] <= fr[1]) or not x.get("reason"):
                e.append("%s.exclusions[%d]:INVALID" % (where, k))
    for g, parts in sorted(group_part.items()):
        if len(parts) > 1:
            e.append("GROUP_IN_SEVERAL_PARTITIONS:%s" % g)
    held = [s for s in sessions if s.get("partition") == "HELDOUT"]
    if not any(s.get("match_format") == "DOUBLES" for s in held):
        e.append("HELDOUT_HAS_NO_DOUBLES_SESSION")
    if not any(s.get("match_format") == "SINGLES" for s in held):
        e.append("HELDOUT_HAS_NO_SINGLES_SESSION")
    return e


def rights_check(manifest: Dict[str, Any], reviews) -> List[str]:
    """Every session must have a CURRENT RIGHTS_CLEARED decision in the footage rights review
    log (src/stroke_temporal/rights_review, `reviews` a RightsReviews) that permits
    `evaluation`, for these exact bytes and this exact declaration, and the manifest must cite
    that decision. The manifest's own words prove nothing; the log is the evidence."""
    out = []
    for i, s in enumerate(manifest.get("sessions") or []):
        where = "sessions[%d]" % i
        perm = s.get("permissions") or {}
        cur = reviews.current(str(s.get("video_sha256") or ""), perm.get("declaration_sha256"))
        if cur.get("state") != "DECIDED":
            out.append("%s:RIGHTS_NOT_DECIDED:%s" % (where, cur.get("reason") or cur.get("state")))
            continue
        if cur.get("decision") != "RIGHTS_CLEARED":
            out.append("%s:RIGHTS_NOT_CLEARED:%s" % (where, cur.get("decision")))
            continue
        if "evaluation" not in (cur.get("permitted_uses") or []):
            out.append("%s:EVALUATION_USE_NOT_PERMITTED" % where)
        ref = str(perm.get("rights_decision_ref") or "")
        if not ref or not str(cur.get("entry_sha256") or "").startswith(ref):
            out.append("%s:RIGHTS_REFERENCE_DOES_NOT_NAME_THE_CURRENT_DECISION" % where)
    return out


def summary(manifest: Dict[str, Any]) -> Dict[str, Any]:
    """Counts per partition, format and stroke label - what the owner checks against minimums."""
    out: Dict[str, Any] = {}
    for s in manifest.get("sessions") or []:
        key = "%s/%s" % (s.get("partition"), s.get("match_format"))
        row = out.setdefault(key, {"sessions": 0, "groups": set(), "events": 0,
                                   "hitter_boxes": 0, "strokes": {}})
        row["sessions"] += 1
        row["groups"].add(s.get("group"))
        for ev in s.get("events") or []:
            row["events"] += 1
            row["hitter_boxes"] += int((ev.get("hitter") or {}).get("kind") == "PERSON_BOX")
            if ev.get("stroke_status") == "LABELLED":
                row["strokes"][ev["stroke"]] = row["strokes"].get(ev["stroke"], 0) + 1
    for row in out.values():
        row["groups"] = len(row["groups"])
    return out


def reference_events(session: Dict[str, Any],
                     players_at: Optional[callable] = None) -> List[Dict[str, Any]]:
    """Reference events for metrics.event_metrics. `players_at(frame)` returns the tracker's
    players at that frame; a PERSON_BOX hitter is matched to a track ONLY here, at scoring time,
    with the existing rule (IoU >= 0.5 with exactly one track)."""
    from src.contact_events.evaluation_manifest import hitter_track_from_box
    out = []
    for ev in session.get("events") or []:
        h = ev.get("hitter") or {}
        track, status = None, h.get("kind") or "NOT_LABELLED"
        if h.get("kind") == "PERSON_BOX" and players_at is not None:
            m = hitter_track_from_box(h["box"], players_at(ev["frame"]))
            track, status = m["track_id"], m["status"]
        out.append({"frame": ev["frame"], "track_id": track, "hitter_match": status,
                    "match": session.get("group"), "camera": session.get("camera"),
                    "stroke": ev.get("stroke") if ev.get("stroke_status") == "LABELLED"
                    else None,
                    "side": h.get("side"), "conditions": list(ev.get("conditions") or [])})
    return out
