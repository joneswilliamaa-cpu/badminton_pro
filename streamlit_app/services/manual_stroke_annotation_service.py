"""
Manual stroke annotation for the 9-class production taxonomy: storage, validation, resume,
export.

NOT THE SAME MODULE AS `stroke_annotation_service`
    `streamlit_app/services/stroke_annotation_service.py` already exists and is untouched.
    It is the SEVEN-class annotation contract, with the OTHER / UNCLEAR / NOT_A_SHOT
    vocabulary and its own agreement rules, reading STROKE_LABEL_SPECIFICATION.json.
    This module is the NINE-class production annotation path over 31-frame temporal
    candidates. They are different taxonomies with different review vocabularies, so they
    are separate files rather than one file with a mode flag.

WHAT THIS LAYER GUARANTEES
    * a label is only ever what a human chose. Nothing in this module infers, defaults or
      maps a stroke class, and there is no code path that writes a label without a
      reviewer_id.
    * the nine canonical classes are the only production labels. UNCERTAIN, NOT_A_STROKE and
      INSUFFICIENT_EVIDENCE are review states, carry label=None, and can never reach the
      production manifest.
    * storage is append-only. A correction appends a new record; the superseded one stays on
      disk. Nothing is overwritten and nothing is deleted.
    * candidates are read, never written. The candidate file and the source videos are
      opened read-only.

THE RIGHTS GATE ON INTAKE
    A candidate whose licence is not APPROVED is NOT admitted to the queue. That is
    deliberate: letting a reviewer spend hours labelling footage that cannot be used would
    produce decisions that look like production data and are not. The intake accounting
    reports exactly how many candidates were refused and why, so an empty queue is never
    mistaken for "no candidates exist".
"""
from __future__ import annotations

import collections
import datetime
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

SERVICE_VERSION = "manual_stroke_annotation_service/1"

# The taxonomy version already frozen across every manifest row in this project. The task
# brief's example record spells it "production_9class_v1"; the string in use everywhere else
# is "production_9_class_v1". Introducing a second spelling would mean two taxonomy versions
# for one taxonomy, so the existing one is kept and the difference is recorded here.
TAXONOMY_VERSION = "production_9_class_v1"
TAXONOMY_VERSION_NOTE = (
    "The brief's example showed 'production_9class_v1'. The value in use across "
    "config/stroke_taxonomy.dataset.json and all 75,799 manifest rows is "
    "'production_9_class_v1'. The existing string is authoritative; a second spelling would "
    "be a second taxonomy version for one taxonomy.")

TAXONOMY_PATH = os.path.join(ROOT, "config", "stroke_taxonomy.dataset.json")

ANNOTATION_DIR = os.path.join(ROOT, "data", "production", "annotations")
ANNOTATION_PATH = os.path.join(ANNOTATION_DIR, "stroke_annotations.jsonl")
AUDIT_PATH = os.path.join(ANNOTATION_DIR, "annotation_audit_log.jsonl")
EXPORT_MANIFEST = os.path.join(ROOT, "data", "production", "manifest",
                               "annotated_production_manifest.jsonl")

CANDIDATE_SOURCES = [
    os.path.join(ROOT, "data", "production", "serve_collection", "candidates",
                 "serve_candidates.jsonl"),
    os.path.join(ROOT, "data", "production", "manifest", "production_manifest.jsonl"),
]

REVIEWER_REGISTRY = os.path.join(ROOT, "config", "reviewer_registry.json")

# The canonical rights verdict, keyed on the bytes of each video. The queue consults THIS,
# not a license_status field written into a candidate row: a field in a data file records what
# some earlier build believed, while the registry records what the evidence establishes. The
# two are checked together, so a row must satisfy both to be annotated.
RIGHTS_REGISTRY = os.path.join(ROOT, "config", "stroke_video_rights_registry.json")
RIGHTS_CLEARED = "RIGHTS_CLEARED"

APPROVED = "APPROVED"
UNCERTAIN = "UNCERTAIN"
NOT_A_STROKE = "NOT_A_STROKE"
INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"
REVIEW_STATES = (UNCERTAIN, NOT_A_STROKE, INSUFFICIENT_EVIDENCE)
ALL_STATES = (APPROVED,) + REVIEW_STATES
SINGLE_PASS_REFUSAL = ("SINGLE_PASS_IS_NOT_FINAL: one reviewer's label is never final; two "
                       "independent blind passes and adjudication are required")

CONFIDENCE = ("HIGH", "MEDIUM", "LOW")

WINDOW_FRAMES = 31
PRE, POST = 15, 15

# Labels that exist in source corpora and may never become a production class.
FORBIDDEN_LABELS = frozenset({
    "serve", "generic_serve", "Serve", "Generic Serve", "long_serve", "short_serve",
    "block", "push", "press", "net_kill", "Block", "Push", "Press", "Net Kill",
    "forehand", "backhand", "defence",
})


class AnnotationError(ValueError):
    """A refusal. Never caught and turned into a permissive default."""


def _load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _read_jsonl(path):
    if not os.path.exists(path):
        return []
    out = []
    for line in io.open(path, encoding="utf-8"):
        line = line.strip()
        if line:
            out.append(json.loads(line))
    return out


# --------------------------------------------------------------------- taxonomy
def taxonomy():
    """The nine, with their display spellings. Read from config, never hardcoded here."""
    doc = _load(TAXONOMY_PATH)
    classes = list(doc["classes"])
    if len(classes) != 9:
        raise AnnotationError(
            "the taxonomy file declares %d classes; production requires exactly 9"
            % len(classes))
    display = doc["relationship_to_display_taxonomy"]["map"]
    return {"classes": classes, "display": display,
            "serve_classes": list(doc["serve_classes"]),
            "non_serve_classes": list(doc["non_serve_classes"])}


def display_name(label):
    return taxonomy()["display"].get(label, label)


def label_for_display(display):
    for k, v in taxonomy()["display"].items():
        if v == display:
            return k
    raise AnnotationError("%r is not one of the nine display names" % display)


# ------------------------------------------------------------------- reviewers
def active_reviewers():
    """Reviewers the registry lists as ACTIVE. An empty list blocks every save."""
    if not os.path.exists(REVIEWER_REGISTRY):
        return []
    doc = _load(REVIEWER_REGISTRY)
    # PROJECT_OWNER is a reserved system identity, never a reviewer (owner decision
    # 2026-10-12), however the registry spells it
    from src.stroke_temporal.governance import is_reserved_identity
    return [r for r in (doc.get("reviewers") or []) if r.get("status") == "ACTIVE"
            and not is_reserved_identity(r.get("reviewer_id"))]


# ------------------------------------------------------------------ candidates
UNAVAILABLE = "UNAVAILABLE"


def window_problems(candidate):
    """
    Every way a 31-frame window can be invalid, as a list of reasons.

    The arithmetic is checked rather than assumed. A window of 80..120 around contact 100 is
    41 frames with contact at index 20, and it was previously admitted and then recorded as
    `window_frames: 31` - a stamped constant instead of a measurement, which put a false
    value in a provenance record.
    """
    reasons = []
    start = candidate.get("window_start")
    end = candidate.get("window_end")
    contact = candidate.get("contact_frame")
    total = candidate.get("video_frame_count")

    if contact is None:
        reasons.append("no contact_frame")
    if start is None:
        reasons.append("no window_start")
    if end is None:
        reasons.append("no window_end")
    if reasons:
        return reasons

    span = end - start + 1
    if span != WINDOW_FRAMES:
        reasons.append("window spans %d frames, not %d" % (span, WINDOW_FRAMES))
    if contact - start != PRE:
        reasons.append("contact_frame - window_start = %d, not %d" % (contact - start, PRE))
    if end - contact != POST:
        reasons.append("window_end - contact_frame = %d, not %d" % (end - contact, POST))
    if start < 0:
        reasons.append("window_start=%d is negative, so frames would have to be invented"
                       % start)
    if total is not None and end >= total:
        reasons.append("window_end=%d is at or past the video's %d frames" % (end, total))
    return reasons


def rights_reference(video_sha256, registry_path=None):
    """
    The annotation's link back to why its source video was allowed.

    Resolved from the registry at annotation time, not copied from the candidate row, so the
    record states the verdict that actually admitted it.
    """
    verdict = rights_by_digest(registry_path).get(video_sha256)
    path = registry_path or RIGHTS_REGISTRY
    try:
        # A repo-relative path is the useful form, but on Windows relpath RAISES across drive
        # letters, and a test registry in %TEMP% on C: with the repo on E: hit exactly that.
        # A provenance field must never be the thing that crashes an annotation.
        shown = os.path.relpath(path, ROOT).replace("\\", "/")
    except ValueError:
        shown = path.replace("\\", "/")
    return {
        "registry": shown,
        "declaration": "config/footage_rights_declaration.json",
        "video_sha256": video_sha256,
        "final_rights_status_at_annotation": verdict or UNAVAILABLE,
    }


def rights_by_digest(registry_path=None):
    """
    sha256 -> final_rights_status, from the canonical rights registry.

    Fails CLOSED: a missing or unreadable registry returns an empty map, and an empty map
    refuses every candidate, because the alternative is annotating footage whose rights
    nobody can look up.
    """
    path = registry_path or RIGHTS_REGISTRY
    if not os.path.exists(path):
        return {}
    try:
        doc = _load(path)
    except (ValueError, OSError):
        return {}
    out = {}
    for v in doc.get("videos") or []:
        digest = (v.get("file") or {}).get("sha256")
        if digest:
            # final_rights_status is the post-authorization verdict; rights_status is the
            # older field name. An operator use-authorization never raises either one.
            out[digest] = v.get("final_rights_status") or v.get("rights_status")

    # Web acquisition candidates live in their own registry section. They carry sha256=null
    # until downloaded, so today they add nothing here - which is the point: a candidate has
    # to be cleared AND downloaded, in that order, before it can be annotated.
    web = doc.get("web_acquisition_candidates") or {}
    for r in web.get("records") or []:
        if r.get("sha256"):
            out[r["sha256"]] = r.get("final_rights_status")

    # Phase 4 acquisitions carry real digests, so they are reachable here - and they must
    # resolve to their actual status (LICENSE_BLOCKED for BWF footage), not merely to
    # 'unknown'. Both refuse today; only one refuses for the right reason.
    for r in (doc.get("broadcast_acquisitions") or {}).get("records") or []:
        if r.get("sha256"):
            out[r["sha256"]] = r.get("final_rights_status")
    return out


def load_candidates(path=None, enforce_rights=True, registry_path=None):
    """
    The annotation queue, plus the accounting for everything refused.

    `enforce_rights=False` exists only for tests that need to exercise the downstream
    machinery; the UI never passes it, and a candidate admitted that way still cannot be
    exported because export re-checks the licence independently.
    """
    sources = [path] if path else CANDIDATE_SOURCES
    rows, source_used = [], None
    for candidate_path in sources:
        if candidate_path and os.path.exists(candidate_path):
            found = _read_jsonl(candidate_path)
            if found:
                rows, source_used = found, candidate_path
                break

    windowed = [r for r in rows if r.get("temporal_window_constructible")]
    registry = rights_by_digest(registry_path)
    refusals = collections.Counter()
    admitted = []
    for r in rows:
        reasons = []
        if not r.get("temporal_window_constructible"):
            reasons.append("temporal_window_not_constructible")
        if r.get("window_frames") not in (None, WINDOW_FRAMES):
            reasons.append("window_frames=%s" % r.get("window_frames"))
        if enforce_rights and r.get("license_status") != "APPROVED":
            reasons.append("license_status=%s" % r.get("license_status"))
        if enforce_rights:
            # The authoritative check, on the digest. A row absent from the registry is
            # refused: no verdict exists for those bytes, and absence is not clearance.
            digest = r.get("video_sha256")
            verdict = registry.get(digest)
            if verdict is None:
                reasons.append("video_sha256 not in the rights registry")
            elif verdict != RIGHTS_CLEARED:
                reasons.append("final_rights_status=%s" % verdict)
        if not r.get("video_sha256"):
            reasons.append("no video_sha256")
        reasons.extend(window_problems(r))
        if reasons:
            for reason in reasons:
                refusals[reason] += 1
        else:
            admitted.append(r)

    return {
        "source": source_used,
        "total_rows": len(rows),
        "rows_with_window": len(windowed),
        "admitted": admitted,
        "admitted_count": len(admitted),
        "refused_count": len(rows) - len(admitted),
        "refusal_reasons": dict(refusals),
        "rights_enforced": bool(enforce_rights),
        "queue_empty_explanation": (
            None if admitted else
            "%d candidate row(s) were read and %d have a constructible 31-frame window, but "
            "none was admitted. The refusal counts above say why. An empty queue here means "
            "'nothing is eligible to annotate', not 'no candidates exist'."
            % (len(rows), len(windowed))),
    }


# ----------------------------------------------------------------- annotations
def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def _record_digest(rec):
    payload = json.dumps({k: rec[k] for k in sorted(rec) if k != "record_digest"},
                         ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def validate_annotation(*, label, review_status, confidence, reviewer_id):
    """
    The only place a label/state combination is judged valid. Raises; never coerces.
    """
    if reviewer_id is None or not str(reviewer_id).strip():
        raise AnnotationError(
            "reviewer_id is required. An annotation with no reviewer is not a human decision.")

    if review_status not in ALL_STATES:
        raise AnnotationError(
            "review_status=%r must be one of %s" % (review_status, list(ALL_STATES)))

    classes = taxonomy()["classes"]

    if review_status == APPROVED:
        if label is None:
            raise AnnotationError(
                "an APPROVED annotation must carry one of the nine canonical labels; "
                "label=None is only valid with a review state")
        if label in FORBIDDEN_LABELS:
            raise AnnotationError(
                "label=%r is a source-corpus label and may never become a production class. "
                "It is not renamed into a neighbour; the annotation is refused." % label)
        if label not in classes:
            raise AnnotationError(
                "label=%r is not one of the nine canonical classes: %s" % (label, classes))
        if confidence not in CONFIDENCE:
            raise AnnotationError(
                "confidence=%r must be one of %s" % (confidence, list(CONFIDENCE)))
    else:
        if label is not None:
            raise AnnotationError(
                "review_status=%s must carry label=None. A review state is not a stroke "
                "class and pairing it with a label would make it look like one."
                % review_status)
    return True


def record_annotation(*, candidate, label, review_status, confidence, reviewer_id,
                      notes="", annotation_path=None, audit_path=None):
    """
    Append one annotation. Never overwrites; a correction appends and supersedes.
    """
    validate_annotation(label=label, review_status=review_status,
                        confidence=confidence, reviewer_id=reviewer_id)

    registered = {r.get("reviewer_id") for r in active_reviewers()}
    if registered and reviewer_id not in registered:
        raise AnnotationError(
            "reviewer_id=%r is not an ACTIVE reviewer in config/reviewer_registry.json. "
            "Saving would attribute a decision to somebody the project has not registered."
            % reviewer_id)
    if not registered:
        raise AnnotationError(
            "no ACTIVE reviewer exists in config/reviewer_registry.json, so no annotation "
            "can be attributed to a person. Register a reviewer before annotating.")

    sample_id = candidate.get("sample_id")
    if not sample_id:
        raise AnnotationError("the candidate carries no sample_id")

    contact = candidate.get("contact_frame")
    start = candidate.get("window_start",
                          None if contact is None else contact - PRE)
    end = candidate.get("window_end",
                        None if contact is None else contact + POST)

    # Checked here as well as at intake. A candidate could reach this function without having
    # passed through load_candidates, and an invalid window must not become a record that
    # merely asserts it was valid.
    problems = window_problems(dict(candidate, window_start=start, window_end=end,
                                    contact_frame=contact))
    if problems:
        raise AnnotationError(
            "the temporal window is invalid, so it cannot be annotated: %s. Windows are "
            "never padded and never extrapolated." % "; ".join(problems))

    rec = {
        "schema_version": "stroke_annotation/2",
        "sample_id": sample_id,
        "event_key": candidate.get("event_key"),
        "video_id": candidate.get("video_id"),
        "video_sha256": candidate.get("video_sha256"),
        "contact_frame": contact,
        "window_start": start,
        "window_end": end,
        # MEASURED from the window, not stamped with the constant. Validation above has
        # already established it equals WINDOW_FRAMES, so this cannot disagree - but it is a
        # measurement, so a future change to the window cannot silently keep saying 31.
        "window_frames": end - start + 1,
        "fps": candidate.get("fps"),
        "timestamp": candidate.get("timestamp"),
        "player_id": candidate.get("player_id"),
        "match_id": candidate.get("match_id"),
        # Step 10: recorded as UNAVAILABLE rather than omitted or invented. The candidate
        # corpora carry match_id but no session_id.
        "session_id": candidate.get("session_id") or UNAVAILABLE,
        "rights_reference": rights_reference(candidate.get("video_sha256")),
        "label": label,
        "review_status": review_status,
        "confidence": confidence if review_status == APPROVED else None,
        "reviewer_id": reviewer_id,
        "notes": notes or "",
        "annotated_at": _now(),
        "taxonomy_version": TAXONOMY_VERSION,
        "service_version": SERVICE_VERSION,
        # carried through so export can re-check rights without trusting this record
        "license_status_at_annotation": candidate.get("license_status"),
        "provenance_status_at_annotation": candidate.get("provenance_status"),
    }
    rec["record_digest"] = _record_digest(rec)

    apath = annotation_path or ANNOTATION_PATH
    lpath = audit_path or AUDIT_PATH
    os.makedirs(os.path.dirname(apath), exist_ok=True)

    prior = [a for a in _read_jsonl(apath) if a.get("sample_id") == sample_id]
    rec["supersedes_digest"] = prior[-1]["record_digest"] if prior else None
    rec["revision"] = len(prior) + 1
    rec["record_digest"] = _record_digest(rec)

    with io.open(apath, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    with io.open(lpath, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps({
            "at": rec["annotated_at"], "action": "ANNOTATE",
            "sample_id": sample_id, "revision": rec["revision"],
            "label": label, "review_status": review_status,
            "reviewer_id": reviewer_id,
            "supersedes_digest": rec["supersedes_digest"],
            "record_digest": rec["record_digest"],
        }, ensure_ascii=False) + "\n")
    return rec


def annotations(annotation_path=None, latest_only=True):
    """Every annotation, or the current revision of each. History is never discarded."""
    rows = _read_jsonl(annotation_path or ANNOTATION_PATH)
    if not latest_only:
        return rows
    latest = {}
    for r in rows:
        sid = r.get("sample_id")
        if sid not in latest or r.get("revision", 1) >= latest[sid].get("revision", 1):
            latest[sid] = r
    return list(latest.values())


# ---------------------------------------------------------------------- resume
def progress(candidates=None, annotation_path=None):
    """Everything the resume panel shows. Derived, never stored."""
    intake = candidates if candidates is not None else load_candidates()
    admitted = intake["admitted"]
    done = {a["sample_id"]: a for a in annotations(annotation_path)}

    per_class = collections.Counter()
    per_state = collections.Counter()
    per_video = collections.Counter()
    per_player = collections.Counter()
    per_confidence = collections.Counter()
    for a in done.values():
        per_state[a.get("review_status")] += 1
        if a.get("review_status") == APPROVED and a.get("label"):
            per_class[a["label"]] += 1
            per_confidence[a.get("confidence")] += 1
        per_video[str(a.get("video_id"))] += 1
        per_player[str(a.get("player_id"))] += 1

    admitted_ids = {c["sample_id"] for c in admitted}
    annotated_in_queue = len(admitted_ids & set(done))
    return {
        "total_candidates": len(admitted),
        "annotated": annotated_in_queue,
        "remaining": max(0, len(admitted) - annotated_in_queue),
        "annotations_on_disk": len(done),
        "annotations_outside_current_queue": len(set(done) - admitted_ids),
        "approved": per_state.get(APPROVED, 0),
        "uncertain": per_state.get(UNCERTAIN, 0),
        "not_a_stroke": per_state.get(NOT_A_STROKE, 0),
        "insufficient_evidence": per_state.get(INSUFFICIENT_EVIDENCE, 0),
        "per_class": dict(per_class),
        "per_class_display": {display_name(k): v for k, v in per_class.items()},
        "per_video": dict(per_video),
        "per_player": dict(per_player),
        "confidence_distribution": dict(per_confidence),
        "completion_rate": (round(annotated_in_queue / len(admitted), 6)
                            if admitted else None),
        "completion_rate_note": (
            None if admitted else
            "undefined rather than 0.0 or 1.0: there is nothing in the queue to complete"),
        "intake": {k: v for k, v in intake.items() if k != "admitted"},
    }


# --------------------------------------------------------------------- filters
FILTERS = ("all", "unannotated", "annotated", "approved", "uncertain",
           "not_a_stroke", "insufficient_evidence")


def filter_candidates(candidates, state="all", video_id=None, player_id=None,
                      confidence=None, label=None, annotation_path=None):
    """Apply the queue filters. Returns candidates, each with its annotation attached."""
    if state not in FILTERS:
        raise AnnotationError("state=%r must be one of %s" % (state, list(FILTERS)))
    done = {a["sample_id"]: a for a in annotations(annotation_path)}
    out = []
    for c in candidates:
        a = done.get(c["sample_id"])
        if state == "unannotated" and a is not None:
            continue
        if state == "annotated" and a is None:
            continue
        if state == "approved" and (a is None or a.get("review_status") != APPROVED):
            continue
        if state in ("uncertain", "not_a_stroke", "insufficient_evidence"):
            if a is None or a.get("review_status") != state.upper():
                continue
        if video_id and str(c.get("video_id")) != str(video_id):
            continue
        if player_id and str(c.get("player_id")) != str(player_id):
            continue
        if confidence and (a is None or a.get("confidence") != confidence):
            continue
        if label and (a is None or a.get("label") != label):
            continue
        out.append({"candidate": c, "annotation": a})
    return out


# ---------------------------------------------------------------------- export
def export_production(annotation_path=None, candidate_path=None, out_path=None,
                      write=True):
    """
    Build the annotated production manifest.

    Four independent conditions, all re-checked here rather than trusted from the
    annotation record: rights verified, window valid, review_status APPROVED, label one of
    the nine.

    AND A FIFTH, ALWAYS FAILED HERE (owner decision 2026-10-12): a single pass is never final.
    This app records ONE reviewer's label per sample, so a row that passes the four checks is
    refused as SINGLE_PASS_IS_NOT_FINAL and nothing is exported. Final labels come only from
    two independent blind passes and adjudication (src/stroke_temporal/annotation_store.py).
    The four checks still run first, so every refusal names the condition that failed.
    """
    intake = load_candidates(candidate_path)
    by_id = {c["sample_id"]: c for c in intake["admitted"]}
    classes = taxonomy()["classes"]
    registry = rights_by_digest()

    kept, refused = [], collections.Counter()
    for a in annotations(annotation_path):
        sid = a.get("sample_id")
        cand = by_id.get(sid)
        if cand is None:
            refused["candidate not in the rights-cleared queue"] += 1
            continue
        if a.get("review_status") != APPROVED:
            refused["review_status=%s" % a.get("review_status")] += 1
            continue
        if a.get("label") not in classes:
            refused["label=%r not canonical" % a.get("label")] += 1
            continue
        if cand.get("license_status") != "APPROVED":
            refused["license_status=%s" % cand.get("license_status")] += 1
            continue
        verdict = registry.get(cand.get("video_sha256"))
        if verdict != RIGHTS_CLEARED:
            refused["final_rights_status=%s" % verdict] += 1
            continue
        if not cand.get("temporal_window_constructible"):
            refused["temporal_window_not_constructible"] += 1
            continue
        if not a.get("reviewer_id"):
            refused["no reviewer_id"] += 1
            continue
        # passed the four checks: still one reviewer's label, so never final (the row builder
        # that marked it training_eligible was removed on 2026-10-12; rollback copy in
        # outputs/stroke_classification/rollback/owner_policy_20261012/)
        refused[SINGLE_PASS_REFUSAL] += 1

    dest = out_path or EXPORT_MANIFEST
    if write and kept:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with io.open(dest, "w", encoding="utf-8", newline="\n") as fh:
            for r in kept:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        written = True
    else:
        written = False

    return {
        "exported": len(kept),
        "written": written,
        "not_written_reason": (
            None if written else
            "nothing qualified, so no manifest file was written. An empty "
            "annotated_production_manifest.jsonl would read as a shipped dataset."),
        "out_path": dest,
        "refusals": dict(refused),
        "per_class": dict(collections.Counter(r["stroke_label"] for r in kept)),
        "review_states_excluded": list(REVIEW_STATES),
    }
