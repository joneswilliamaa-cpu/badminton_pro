"""
PHASE 1 - resolve the rights status of the four audited videos into a canonical registry.

    python scripts/resolve_stroke_video_rights.py

WHAT THIS PRODUCES
    config/stroke_video_rights_registry.json  - one auditable record per video
    reports/STROKE_VIDEO_RIGHTS_RESOLUTION_REPORT.md

WHY THE REGISTRY IS NOT THE DECLARATION
    Two files, deliberately:

      config/stroke_video_rights_registry.json    findings. What the evidence SAYS. An agent
                                                  may write this, because it records
                                                  observations and cites them.
      config/footage_rights_declaration.json      permission. What a human GRANTS. Only a
                                                  person may write it, and this script does
                                                  not touch it.

    Collapsing them would let a documented observation ("the container says BWF TV") sit in
    the same field as a granted permission, and a later reader could not tell which was which.

RESOLUTION RULE
    A video reaches RIGHTS_CLEARED only on documentary evidence of permission. Absence of
    evidence resolves to NEEDS_HUMAN_RIGHTS_REVIEW, and positive evidence of third-party
    ownership resolves to LICENSE_BLOCKED. Possession, decodability, a filename, an uploader
    name and YouTube availability are none of them evidence of permission.
"""
from __future__ import annotations

import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

REGISTRY_VERSION = "stroke_video_rights_registry/1"

TECH_AUDIT = os.path.join(ROOT, "reports", "four_video_technical_audit.json")
ASSESSMENT = os.path.join(ROOT, "reports", "four_video_production_assessment.json")
SESSION_REGISTRY = os.path.join(ROOT, "SESSION_REGISTRY.json")
REVIEWER_REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")
DECLARATION = os.path.join(ROOT, "config", "footage_rights_declaration.json")

REGISTRY_OUT = os.path.join(ROOT, "config", "stroke_video_rights_registry.json")
REPORT_MD = os.path.join(ROOT, "reports", "STROKE_VIDEO_RIGHTS_RESOLUTION_REPORT.md")

RIGHTS_CLEARED = "RIGHTS_CLEARED"
NEEDS_REVIEW = "NEEDS_HUMAN_RIGHTS_REVIEW"
LICENSE_BLOCKED = "LICENSE_BLOCKED"
RIGHTS_UNKNOWN = "RIGHTS_UNKNOWN"
STATES = (RIGHTS_CLEARED, NEEDS_REVIEW, LICENSE_BLOCKED, RIGHTS_UNKNOWN)

# Filenames each digest has been observed under. A rights determination attaches to BYTES,
# never to a name: renaming a file changes nothing about who owns the footage, and the
# declaration schema already says "a re-encode is a different video" - the converse is that a
# rename is the SAME video. This table exists because that converse was actually exercised.
OBSERVED_FILENAMES = {
    "ca977719a32e772c614db60437a626deb902a1b9a5cda198572b5a1f01128675": {
        "filenames": [
            "YONEX US Open 2026  Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5]  F - BWF TV (1080p, h264) - Trim.mp4",
            "video - Trim.mp4",
        ],
        "note": ("Same 324,123,910 bytes under both names; only the first name survives on "
                 "disk as a record in this repository. The broadcast attribution that the "
                 "original filename carried is absent from the second, but the container's "
                 "own 'BWF TV' tag and the SESSION_REGISTRY digest entry are unchanged, so "
                 "the LICENSE_BLOCKED determination is unchanged too."),
    },
}

ALIAS_BY_NAME = {name: digest
                 for digest, entry in OBSERVED_FILENAMES.items()
                 for name in entry["filenames"]}


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def sha256_of(path, chunk=1 << 22):
    """Digest the actual bytes. The only identity a rights determination may key on."""
    import hashlib
    h = hashlib.sha256()
    with io.open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                return h.hexdigest()
            h.update(block)


def rights_reviewers():
    """Reviewers actually scoped to decide a rights question. Currently none."""
    doc = load(REVIEWER_REGISTRY)
    out = []
    for r in doc.get("reviewers") or []:
        scope = [str(s).lower() for s in (r.get("scope") or [])]
        role = str(r.get("role") or "")
        if r.get("status") != "ACTIVE":
            continue
        if any("rights" in s or "licen" in s for s in scope) or \
                role in ("RIGHTS_REVIEWER", "APPROVING_AUTHORITY", "LEGAL_REVIEWER"):
            out.append(r)
    return out


def session_sources():
    """What the project's own session registry says about each digest."""
    doc = load(SESSION_REGISTRY)
    rows = doc["entries"]
    rows = rows if isinstance(rows, list) else list(rows.values())
    by_digest = {}
    for r in rows:
        for _path, info in (r.get("file_digests") or {}).items():
            digest = info.get("sha256")
            if digest:
                by_digest[digest] = {
                    "session_id": r.get("session_id"),
                    "source": r.get("source"),
                    "declared_by": r.get("declared_by"),
                    "bytes": info.get("bytes"),
                }
    return by_digest


# Per-video documentary findings, each citing where it came from. These are OBSERVATIONS
# recorded in earlier audits, not new judgements invented here.
FINDINGS = {
    "video_1_kff_singapore": {
        "title": "KFF Singapore Badminton Open 2026 | Rankireddy/Shetty (IND) [4] vs Lee/Yang (TPE) | R16",
        "uploader_channel": "BWF TV",
        "uploader_evidence": ("the MP4 container carries the string 'BWF TV' and the full "
                              "broadcast episode title. This is a tag the muxer wrote, not an "
                              "inference from the filename."),
        "acquisition_source": ("obtained as a broadcast recording and trimmed locally: the "
                               "container carries the Windows build string '10.0.26200.0' and "
                               "the filename carries a '- Trim' suffix"),
        "ownership_evidence": ("BWF / its broadcast rights holders. The project's own "
                              "SESSION_REGISTRY.json records this digest as 'BWF TV "
                              "broadcast, Singapore Open 2026 R16', declared_by OPERATOR."),
        "camera_original_indicators": 0,
        "resolution": LICENSE_BLOCKED,
        "resolution_reason": ("third-party broadcast footage with no grant of any kind to this "
                              "project. Two independent findings agree: embedded container "
                              "attribution, and the operator's own registry entry."),
    },
    "video_2_yonex_us_open": {
        "title": "YONEX US Open 2026 | Su Li Yang (TPE) [8] vs Kidambi Srikanth (IND) [5] | F",
        "uploader_channel": "BWF TV",
        "uploader_evidence": ("the container carries 'BWF TV' and the full broadcast episode "
                              "title"),
        "acquisition_source": ("broadcast recording, trimmed locally; same container markers "
                              "as video 1"),
        "ownership_evidence": ("BWF / its broadcast rights holders. SESSION_REGISTRY.json "
                              "records this digest as 'BWF TV broadcast, US Open 2026 final', "
                              "declared_by OPERATOR."),
        "camera_original_indicators": 0,
        "resolution": LICENSE_BLOCKED,
        "resolution_reason": "identical evidence pattern to video 1.",
    },
    "video_3_ashith_amrutha": {
        "title": "s Ashith & Amrutha - ALL INDIA SENIOR RANKING TOURNAMENT",
        "uploader_channel": None,
        "uploader_evidence": ("NONE. The container carries no title, no artist and no channel "
                              "- only an empty 'mdirappl' metadata handler."),
        "acquisition_source": ("UNKNOWN. The container is a FRAGMENTED MP4 with 267 moof "
                               "fragments and an mfra index, muxed by Lavf59.27.100 (FFmpeg). "
                               "That is the shape of streaming delivery re-muxed, not of a "
                               "camera original - but it does not identify the source."),
        "ownership_evidence": ("NONE FOUND. A repository-wide search for this file's digest "
                               "returned only the technical audit. Note that "
                               "SESSION_REGISTRY.json's s_allindia entry references a "
                               "DIFFERENT file - a 59.9 MB '- Trim.mp4', digest 09675ecf... - "
                               "not this 188.9 MB full version, so that record does not cover "
                               "it."),
        "camera_original_indicators": 0,
        "resolution": NEEDS_REVIEW,
        "resolution_reason": ("no rights evidence exists in either direction. It cannot be "
                              "cleared without a human declaration, and it cannot be called "
                              "blocked either, because nothing establishes that it is "
                              "third-party."),
    },
    "video_4_akshan_shetty": {
        "title": "AKSHAN SHETTY_ YONEX SUNRISE ALL INDIA RANKING RAJAMUNDRY 2025",
        "uploader_channel": None,
        "uploader_evidence": "NONE. Empty 'mdirappl' handler, no title, artist or channel.",
        "acquisition_source": ("UNKNOWN. Fragmented MP4, 216 moof fragments, mfra index, "
                               "Lavf59.27.100 - byte-for-byte the same acquisition signature "
                               "as video 3, at the identical profile, level and resolution."),
        "ownership_evidence": ("NONE FOUND. Searches for the digest, 'AKSHAN' and 'RAJAMUNDRY' "
                               "returned only the technical audit. Absent from "
                               "SESSION_REGISTRY.json and ATTRIBUTION_FOOTAGE_REGISTRY.json "
                               "entirely; added to the Desktop on 2026-09-24."),
        "camera_original_indicators": 0,
        "resolution": NEEDS_REVIEW,
        "resolution_reason": ("as video 3, and entirely unregistered in this project. The "
                              "named player is not presumed to own the recording: event "
                              "footage is normally the organiser's or a contracted "
                              "videographer's."),
    },
    "video_5_videoplayback": {
        "title": "videoplayback (1).mp4 — no embedded title",
        "uploader_channel": None,
        "uploader_evidence": ("NONE. No title, artist, channel, device or date tag of any "
                              "kind. The only identifying strings in the container are "
                              "'Google' and 'dash'."),
        "acquisition_source": (
            "UNKNOWN as a matter of record. The container is a video-only AV1 track (NO audio "
            "stream) in a fragmented MP4 with 472 moof fragments and a `sidx` segment index, "
            "carrying the strings 'Google' and 'dash'. That combination is an adaptive-"
            "streaming (DASH) segment - what a streaming platform serves, and what a stream "
            "downloader saves before muxing audio back in. It is not what a camera writes."),
        "ownership_evidence": (
            "NONE FOUND. Appeared 2026-09-24. No entry in SESSION_REGISTRY.json, "
            "ATTRIBUTION_FOOTAGE_REGISTRY.json or config/footage_rights_declaration.json, and "
            "no licence, URL or DOI anywhere in the repository."),
        "camera_original_indicators": 0,
        "resolution": NEEDS_REVIEW,
        "resolution_reason": (
            "no rights evidence exists. The container evidence points away from a camera "
            "original, but it does not identify a source or an owner, so this is a review "
            "question rather than a determination. It is NOT cleared."),
    },
}

INFERENCES_REFUSED = [
    "the filename",
    "the folder the file sits in",
    "possession of the file",
    "the player named in the title",
    "the tournament named in the title",
    "availability on YouTube",
    "the ability to decode the file",
]


def operator_authorizations():
    """The operator's 'use this' instructions, read from the declaration, keyed on bytes.

    Read rather than hardcoded, so the authorization has exactly one home and a human edit
    to that file is what changes it. An authorization says who permits USE; it says nothing
    about who holds the rights, so nothing here may reach final_rights_status.
    """
    doc = load(DECLARATION)
    block = doc.get("operator_use_authorizations") or {}
    return {a["video_sha256"]: a for a in (block.get("authorizations") or [])}


def previous_statuses():
    """Each video's rights_status as the registry on disk currently records it.

    Read before the registry is rewritten, so 'previous' means the prior recorded verdict
    rather than a copy of the one being written now.
    """
    if not os.path.exists(REGISTRY_OUT):
        return {}
    try:
        return {v["video_id"]: v.get("rights_status")
                for v in load(REGISTRY_OUT).get("videos") or []}
    except (ValueError, KeyError):
        return {}


LICENSES = os.path.join(ROOT, "config", "video_source_licenses.json")


def web_candidates():
    """
    Publicly-licensed acquisition candidates, folded into this registry as findings.

    They are carried in their own section rather than merged into `videos` because they have
    no sha256: nothing was downloaded, since download happens only after rights pass. A record
    with no digest contributes nothing to the digest lookup the annotation queue uses, which
    is the correct behaviour - an undownloaded candidate cannot be annotated.
    """
    if not os.path.exists(LICENSES):
        return {"present": False, "count": 0,
                "note": "config/video_source_licenses.json has not been generated"}
    try:
        doc = load(LICENSES)
    except (ValueError, OSError):
        return {"present": False, "count": 0, "note": "licence audit could not be read"}

    rows = doc.get("candidates") or []
    return {
        "present": True,
        "source": "config/video_source_licenses.json",
        "audited_at": doc.get("audited_at"),
        "count": len(rows),
        "by_status": doc.get("summary", {}).get("by_status", {}),
        "rights_cleared": doc.get("summary", {}).get("rights_cleared", 0),
        "downloaded": doc.get("summary", {}).get("downloaded", 0),
        "records": [{
            "video_id": r["video_id"],
            "title": r["title"],
            "platform": r["platform"],
            "license_name": r["license_name"],
            "final_rights_status": r["final_status"],
            "sha256": r.get("sha256"),
            "may_enter_annotation_pipeline": r["final_status"] == RIGHTS_CLEARED,
            "criteria": r["criteria"],
        } for r in rows],
        "why_none_can_be_annotated_yet": (
            "every record carries sha256=null because none was downloaded. The annotation "
            "queue resolves rights by digest, so a candidate becomes reachable only once it "
            "is both cleared and downloaded - in that order."),
    }


BROADCAST = os.path.join(ROOT, "data", "raw", "broadcast")


def broadcast_acquisitions():
    """
    Videos acquired in Phase 4, as rights findings keyed by sha256.

    Unlike the web candidates these HAVE digests, so they reach the annotation queue's
    digest lookup - which is exactly why they must be here: a downloaded file that the
    registry did not know about would resolve as 'not in the registry' today, but the
    reason it must be refused is that it is BWF footage, and the registry should say so.
    """
    import glob
    records = []
    for meta_path in sorted(glob.glob(os.path.join(BROADCAST, "*", "yt_*",
                                                   "download_metadata.json"))):
        try:
            dl = load(meta_path)
        except (ValueError, OSError):
            continue
        if not dl.get("sha256"):
            continue
        status = dl.get("rights_status") or NEEDS_REVIEW
        records.append({
            "video_id": dl["video_id"],
            "source_dataset": dl.get("source_dataset"),
            "match_id": dl.get("match_id"),
            "sha256": dl["sha256"],
            "source_url": dl.get("source_url"),
            "final_rights_status": status,
            "documentary_rights_status": status,
            "rights_status_reason": dl.get("rights_status_reason"),
            "may_enter_annotation_pipeline": status == RIGHTS_CLEARED,
            "acquired": "owner-directed acquisition, Phase 4, 2026-09-27",
            "note": ("a successful download is not a licence. The status comes from the "
                     "uploader evidence yt-dlp recorded, not from the fact that the bytes "
                     "arrived."),
        })
    by = {}
    for r in records:
        by.setdefault(r["final_rights_status"], []).append(r["video_id"])
    return {"count": len(records), "by_status": by,
            "rights_cleared": len(by.get(RIGHTS_CLEARED, [])), "records": records}


def observed_names(digest, absolute_path):
    """Every filename this digest has been seen under, aliases first."""
    known = OBSERVED_FILENAMES.get(digest, {}).get("filenames")
    if known:
        return list(known)
    if absolute_path:
        return [os.path.basename(absolute_path)]
    return None


def resolve_path(path):
    """Answer 'what is the rights status of THIS file on disk', keyed on its bytes.

    Exists because a file was handed over under a neutral name after the name that carried
    its broadcast attribution was removed. Hashing is the whole answer: an unrecognised
    digest is RIGHTS_UNKNOWN and gets no benefit from resembling anything.
    """
    doc = build()
    if not os.path.exists(path):
        return {"path": path, "error": "FILE_NOT_FOUND", "rights_status": RIGHTS_UNKNOWN}

    digest = sha256_of(path)
    for r in doc["videos"]:
        if r["file"]["sha256"] == digest:
            return {
                "path": path,
                "basename": os.path.basename(path),
                "sha256": digest,
                "matched_video_id": r["video_id"],
                "matched_by": "SHA256_OF_BYTES",
                "title_of_matched_record": r["title"],
                "observed_filenames": r["file"]["observed_filenames"],
                "filename_alias_note": r["file"]["filename_alias_note"],
                "rights_status": r["rights_status"],
                "rights_status_reason": r["rights_status_reason"],
                "may_enter_annotation_pipeline": r["may_enter_annotation_pipeline"],
                "renamed_since_determination": (
                    os.path.basename(path) != os.path.basename(
                        r["file"]["absolute_path"] or "")),
                "note": ("The determination attaches to these bytes. Renaming the file does "
                         "not alter who owns the footage, so it does not alter this status."),
            }
    return {
        "path": path,
        "basename": os.path.basename(path),
        "sha256": digest,
        "matched_video_id": None,
        "rights_status": RIGHTS_UNKNOWN,
        "rights_status_reason": ("this digest appears in no findings record. An unrecognised "
                                "file is unknown, not cleared."),
        "may_enter_annotation_pipeline": False,
    }


def build():
    tech = {v["video_key"]: v for v in load(TECH_AUDIT)["videos"]}
    sessions = session_sources()
    reviewers = rights_reviewers()
    declaration = load(DECLARATION)
    authorizations = operator_authorizations()
    previous = previous_statuses()

    records = []
    for key, f in FINDINGS.items():
        t = tech.get(key, {})
        digest = t.get("sha256")
        short = (digest or "")[:32]
        session = sessions.get(short) or sessions.get(digest)
        auth = authorizations.get(digest)

        # The documentary finding is the ONLY input to the final status. The operator's
        # authorization is carried beside it, never folded into it - a use instruction cannot
        # convey a right the instructing party does not hold. Asserted below, not just hoped.
        documentary = f["resolution"]
        final = documentary

        records.append({
            "video_id": key,
            "title": f["title"],
            "source": ("BWF TV broadcast" if f["uploader_channel"] == "BWF TV"
                       else "UNDETERMINED"),
            "uploader_channel": f["uploader_channel"],
            "uploader_evidence": f["uploader_evidence"],
            "acquisition_source": f["acquisition_source"],
            "file": {
                "absolute_path": t.get("absolute_path"),
                "sha256": digest,
                "bytes": t.get("file_size_bytes"),
                "duration_s": t.get("duration_s"),
                "fps": t.get("fps"),
                "resolution": ("%sx%s" % (t.get("width"), t.get("height"))
                               if t.get("width") else None),
                "container_shape": t.get("container_shape"),
                "observed_filenames": observed_names(digest, t.get("absolute_path")),
                "filename_alias_note": OBSERVED_FILENAMES.get(digest, {}).get("note"),
            },
            "ownership_permission_evidence": f["ownership_evidence"],
            "camera_original_indicators": f["camera_original_indicators"],
            "project_session_record": session,
            "usage_permission": "NOT_ESTABLISHED",
            "commercial_production_permission": "NOT_ESTABLISHED",
            "annotation_permission": "NOT_ESTABLISHED",
            "derivative_model_training_permission": "NOT_ESTABLISHED",
            "redistribution_status": (
                "PROHIBITED" if f["resolution"] == LICENSE_BLOCKED else "NOT_ESTABLISHED"),
            "evidence_reference": [
                "reports/four_video_technical_audit.json",
                "reports/four_video_production_assessment.md",
                "SESSION_REGISTRY.json" if session else None,
            ],
            "supplied_path": (auth or {}).get("supplied_path"),
            "filename": ((auth or {}).get("filename")
                         or (os.path.basename(t["absolute_path"])
                             if t.get("absolute_path") else None)),
            "matched_video_id": key,
            "previous_rights_status": previous.get(key),
            "operator_use_authorized": bool(auth),
            "operator_statement": (auth or {}).get("operator_statement"),
            "operator_authorized_at": (
                load(DECLARATION).get("operator_use_authorizations", {}).get("authorized_at")
                if auth else None),
            "documentary_rights_status": documentary,
            "final_rights_status": final,
            "authorization_changed_the_status": final != documentary,
            "evidence": {
                "uploader_attribution": f["uploader_evidence"],
                "ownership": f["ownership_evidence"],
                "acquisition": f["acquisition_source"],
                "camera_original_indicators": f["camera_original_indicators"],
                "project_session_record": session,
                "documents": [
                    "reports/four_video_technical_audit.json",
                    "config/footage_rights_declaration.json" if auth else None,
                    "SESSION_REGISTRY.json" if session else None,
                ],
                "documentary_authorization_from_rights_holder": None,
                "documentary_authorization_note": (
                    "No licence, permission or written grant from any rights holder exists for "
                    "this video. This field is the one that would change final_rights_status; "
                    "operator_use_authorized is not."),
            },
            "why_authorization_does_not_change_it": (
                "final_rights_status is copied from documentary_rights_status. An instruction "
                "to use a file is permission from the person instructing; it is not a grant "
                "of the copyright, broadcast or likeness rights that person does not hold. "
                "Recorded beside the finding so both are legible, and never merged into it."
                if auth else None),
            "reviewer": None,
            "reviewer_note": (
                "No reviewer is scoped to decide a rights question. The reviewer registry "
                "holds 1 ACTIVE reviewer whose role is BADMINTON_DOMAIN_REVIEWER with scope "
                "['serve_subtype_annotation']. A stroke-annotation scope is not rights "
                "authority, and the agent that produced this record is not a reviewer."),
            "review_date": None,
            "rights_status": f["resolution"],
            "rights_status_reason": f["resolution_reason"],
            "may_enter_annotation_pipeline": f["resolution"] == RIGHTS_CLEARED,
            "notes": ("This record states what the evidence SAYS. It grants nothing. A "
                      "permission grant lives only in config/footage_rights_declaration.json "
                      "and only a human may write one."),
        })
        records[-1]["evidence_reference"] = [
            e for e in records[-1]["evidence_reference"] if e]
        records[-1]["evidence"]["documents"] = [
            e for e in records[-1]["evidence"]["documents"] if e]

    # The invariant, enforced rather than documented. If an authorization ever upgrades a
    # status, the registry must refuse to be written at all - a registry that quietly cleared
    # a blocked broadcast because someone asked to use it is worse than no registry.
    for r in records:
        if r["final_rights_status"] != r["documentary_rights_status"]:
            raise AssertionError(
                "%s: final_rights_status %r does not match documentary_rights_status %r. An "
                "operator use-authorization must never change a rights finding."
                % (r["video_id"], r["final_rights_status"], r["documentary_rights_status"]))
        if r["operator_use_authorized"] and r["final_rights_status"] == RIGHTS_CLEARED:
            raise AssertionError(
                "%s reached RIGHTS_CLEARED while carrying an operator use-authorization. "
                "Clearance must rest on documentary evidence from a rights holder, which "
                "evidence.documentary_authorization_from_rights_holder records as absent."
                % r["video_id"])

    by_state = {}
    for r in records:
        by_state.setdefault(r["rights_status"], []).append(r["video_id"])

    return {
        "registry_version": REGISTRY_VERSION,
        "generated_at": "2026-09-25",
        "generated_by": "scripts/resolve_stroke_video_rights.py",
        "is_a_findings_record_not_a_permission_grant": (
            "This registry records observations and cites them. It does not grant any "
            "permission. Permission lives in config/footage_rights_declaration.json, which "
            "only a human may write and which this script does not touch."),
        "allowed_rights_states": list(STATES),
        "videos": records,
        "summary": {
            "total": len(records),
            "by_state": by_state,
            "rights_cleared": len(by_state.get(RIGHTS_CLEARED, [])),
            "may_enter_annotation_pipeline": [
                r["video_id"] for r in records if r["may_enter_annotation_pipeline"]],
        },
        "web_acquisition_candidates": web_candidates(),
        "broadcast_acquisitions": broadcast_acquisitions(),
        "operator_use_authorization": {
            "count": sum(1 for r in records if r["operator_use_authorized"]),
            "videos": [r["video_id"] for r in records if r["operator_use_authorized"]],
            "changed_any_rights_status": any(
                r["authorization_changed_the_status"] for r in records),
            "cleared_any_video": sum(
                1 for r in records
                if r["operator_use_authorized"] and r["final_rights_status"] == RIGHTS_CLEARED),
            "separation_statement": (
                "Operator authorization to use a file is recorded separately from documentary "
                "evidence of third-party copyright, participant consent, and commercial "
                "rights."),
            "enforced_how": (
                "build() raises rather than writing the registry if final_rights_status ever "
                "diverges from documentary_rights_status, or if an authorized video reaches "
                "RIGHTS_CLEARED."),
        },
        "rights_reviewers_available": len(reviewers),
        "rights_reviewers_note": (
            "0 reviewers hold rights scope. Every record therefore carries reviewer=null and "
            "review_date=null rather than a signature from somebody without the authority."),
        "declaration_state": declaration.get("declaration_state"),
        "declaration_count": len(declaration.get("declarations") or []),
        "inferences_explicitly_refused": INFERENCES_REFUSED,
        "what_would_change_a_verdict": {
            "video_1_kff_singapore": (
                "a written licence or permission from BWF, or its rights agent, covering "
                "commercial ML training and deployment on the broadcast"),
            "video_2_yonex_us_open": "as video 1",
            "video_3_ashith_amrutha": (
                "an answer to: who recorded it, from whom was it obtained and under what "
                "terms, is commercial ML training and deployment permitted, may derived "
                "31-frame clips be uploaded to a third-party annotation service, and have the "
                "identifiable players consented in writing"),
            "video_4_akshan_shetty": "as video 3",
            "video_5_videoplayback": (
                "the same answers as video 3, plus: what is this file, where did it come "
                "from, and is any licence or permission attached to it"),
        },
    }


def markdown(doc):
    s = doc["summary"]
    lines = [
        "# Stroke video rights resolution — PHASE 1",
        "",
        "**0 of 4 videos reached `RIGHTS_CLEARED`.** 2 are `LICENSE_BLOCKED`, "
        "2 are `NEEDS_HUMAN_RIGHTS_REVIEW`.",
        "",
        "> This report records what the evidence **says**. It grants nothing. A permission "
        "grant lives only in `config/footage_rights_declaration.json`, which only a human may "
        "write and which this process did not touch.",
        "",
        "## Resolution",
        "",
        "| video | duration | fps | resolution | rights_status | may annotate |",
        "|---|---|---|---|---|---|",
    ]
    for r in doc["videos"]:
        f = r["file"]
        lines.append("| %s | %s s | %s | %s | **`%s`** | %s |"
                     % (r["video_id"], f["duration_s"], f["fps"], f["resolution"],
                        r["rights_status"], "yes" if r["may_enter_annotation_pipeline"]
                        else "**no**"))
    lines += [
        "",
        "## Why no record carries a reviewer signature",
        "",
        "> %s" % doc["rights_reviewers_note"],
        "",
        "The one ACTIVE reviewer is a `BADMINTON_DOMAIN_REVIEWER` scoped to "
        "`serve_subtype_annotation`. Deciding whether footage may be used commercially is not "
        "within that scope, and the agent that generated this registry is not a reviewer. So "
        "`reviewer` and `review_date` are null on every record rather than carrying a "
        "signature from somebody without the authority to give one.",
        "",
        "## Per-video records",
        "",
    ]
    for r in doc["videos"]:
        f = r["file"]
        lines += [
            "### %s — `%s`" % (r["video_id"], r["rights_status"]),
            "",
            "| field | value |",
            "|---|---|",
            "| title | %s |" % r["title"],
            "| source | %s |" % r["source"],
            "| uploader / channel | %s |" % (r["uploader_channel"] or "**none found**"),
            "| sha256 | `%s` |" % (f["sha256"] or "")[:32],
            "| duration / fps / resolution | %s s / %s / %s |"
            % (f["duration_s"], f["fps"], f["resolution"]),
            "| container shape | %s |" % f["container_shape"],
            "| camera-original indicators | **%d** |" % r["camera_original_indicators"],
            "| usage permission | `%s` |" % r["usage_permission"],
            "| commercial / production permission | `%s` |"
            % r["commercial_production_permission"],
            "| annotation permission | `%s` |" % r["annotation_permission"],
            "| derivative / model-training permission | `%s` |"
            % r["derivative_model_training_permission"],
            "| redistribution | `%s` |" % r["redistribution_status"],
            "| reviewer / review date | null / null |",
            "",
            "**Uploader evidence.** %s" % r["uploader_evidence"],
            "",
            "**Acquisition source.** %s" % r["acquisition_source"],
            "",
            "**Ownership evidence.** %s" % r["ownership_permission_evidence"],
            "",
            "**Resolution.** %s" % r["rights_status_reason"],
            "",
            "**What would change this verdict.** %s"
            % doc["what_would_change_a_verdict"][r["video_id"]],
            "",
        ]
        if r["project_session_record"]:
            ps = r["project_session_record"]
            lines += ["**The project's own session record.** `%s` → source *%s*, "
                      "declared_by **%s**. That is the operator's own characterisation, not "
                      "the agent's reading."
                      % (ps["session_id"], ps["source"], ps["declared_by"]), ""]
        lines += ["**Evidence.** %s" % ", ".join("`%s`" % e
                                                 for e in r["evidence_reference"]), "", "---",
                  ""]

    lines += [
        "## Inferences explicitly refused",
        "",
        "None of the following was treated as evidence of permission:",
        "",
    ] + ["- %s" % i for i in doc["inferences_explicitly_refused"]] + [
        "",
        "## Consequence for PHASE 2",
        "",
        "Phase 2 admits only `RIGHTS_CLEARED` videos. **0 qualify**, so the annotation "
        "pipeline receives nothing and every later phase stays blocked. No video was uploaded "
        "anywhere and no frame was decoded from any of the four.",
        "",
        "## Files",
        "",
        "- `config/stroke_video_rights_registry.json` — the canonical registry (findings)",
        "- `config/footage_rights_declaration.json` — **untouched**, %d declarations, state "
        "`%s` (permission; human-only)" % (doc["declaration_count"],
                                           doc["declaration_state"]),
        "",
    ]
    return "\n".join(lines) + "\n"


def main():
    doc = build()
    io.open(REGISTRY_OUT, "w", encoding="utf-8").write(
        json.dumps(doc, ensure_ascii=False, indent=1))
    io.open(REPORT_MD, "w", encoding="utf-8").write(markdown(doc))

    print("=" * 78)
    print("PHASE 1 - STROKE VIDEO RIGHTS RESOLUTION")
    print("=" * 78)
    print("%-26s %-28s %-9s %-9s %s"
          % ("video", "final_rights_status", "op.auth", "annotate", "documentary"))
    for r in doc["videos"]:
        print("%-26s %-28s %-9s %-9s %s"
              % (r["video_id"], r["final_rights_status"],
                 "YES" if r["operator_use_authorized"] else "-",
                 r["may_enter_annotation_pipeline"], r["documentary_rights_status"]))
    print()
    auth = doc["operator_use_authorization"]
    print("operator use-authorized   : %d %s" % (auth["count"], auth["videos"]))
    print("authorization changed any : %s" % auth["changed_any_rights_status"])
    print("authorization cleared any : %d" % auth["cleared_any_video"])
    print()
    print("by state:", json.dumps(doc["summary"]["by_state"]))
    print("RIGHTS_CLEARED            :", doc["summary"]["rights_cleared"])
    print("may enter annotation      :", doc["summary"]["may_enter_annotation_pipeline"])
    print("rights reviewers available:", doc["rights_reviewers_available"])
    print("declaration (untouched)   : %d, state=%s"
          % (doc["declaration_count"], doc["declaration_state"]))
    print()
    print("wrote", os.path.relpath(REGISTRY_OUT, ROOT))
    print("wrote", os.path.relpath(REPORT_MD, ROOT))
    return doc


def main_resolve(paths):
    print("=" * 78)
    print("RESOLVE BY BYTES - what is the rights status of these files?")
    print("=" * 78)
    out = []
    for p in paths:
        r = resolve_path(p)
        out.append(r)
        print()
        print("file            :", r.get("basename") or r["path"])
        print("sha256          :", (r.get("sha256") or "")[:48])
        print("matches record  :", r.get("matched_video_id") or "NONE")
        if r.get("renamed_since_determination"):
            print("RENAMED         : yes - determination follows the bytes, not the name")
        print("rights_status   :", r["rights_status"])
        print("may annotate    :", r.get("may_enter_annotation_pipeline"))
        print("reason          :", (r.get("rights_status_reason") or "")[:300])
    print()
    blocked = [r for r in out if r["rights_status"] == LICENSE_BLOCKED]
    cleared = [r for r in out if r["rights_status"] == RIGHTS_CLEARED]
    print("%d file(s): %d LICENSE_BLOCKED, %d RIGHTS_CLEARED, %d other"
          % (len(out), len(blocked), len(cleared), len(out) - len(blocked) - len(cleared)))
    return out


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--resolve":
        main_resolve(sys.argv[2:])
    else:
        main()
