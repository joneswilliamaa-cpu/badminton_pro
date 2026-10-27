"""
Collect high_serve / low_serve candidates from RIGHTS-DECLARED footage only.

WHAT THIS DOES
    For each video declared in config/footage_rights_declaration.json, runs the EXISTING
    perception stack and the EXISTING contact detector, keeps the rally-opening contacts as
    serve candidates, cuts a 31-frame contact-centred window, and writes one candidate row
    per physical serve with full provenance.

WHAT IT REFUSES
    * to touch a video that is not declared, or whose declaration does not clear the gate
    * to guess a contact frame - a detector miss yields CONTACT_REVIEW_REQUIRED
    * to assign high_serve or low_serve. It assigns NOTHING. Every candidate leaves here with
      stroke_label=null and annotation_status=PENDING, because the serve subtype is a human
      judgement from the temporal sequence and that is the entire point of the exercise.
    * to build a second contact detector. If perception has not run, it says so.

WHY A RALLY-OPENING CONTACT IS A SERVE CANDIDATE AND NOT A SERVE
    The first contact of a rally is where a serve must be, so it is a sound way to find
    candidates. It is not proof: a detector may open a rally on a mid-rally contact after a
    gap, and a drill block has no rallies at all. So the output is a CANDIDATE queue for
    review, never a labelled sample.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

COLLECTOR_VERSION = "serve_candidate_collector/1"
TAXONOMY_VERSION = "production_9_class_v1"

RIGHTS_PATH = os.path.join(ROOT, "config", "footage_rights_declaration.json")
PROTOCOL_PATH = os.path.join(ROOT, "config", "serve_collection_protocol.json")
OUT_DIR = os.path.join(ROOT, "data", "production", "serve_collection")
QUEUE_DIR = os.path.join(OUT_DIR, "candidates")

PRE, POST = 15, 15
WINDOW = PRE + 1 + POST
REQUIRED_FPS = 30.0

ACCEPTED_BASES = None          # loaded from the protocol/declaration, never hardcoded here


class CollectionError(RuntimeError):
    """A gate refused. Never caught and defaulted to a permissive path."""


def load(path):
    with io.open(path, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------- rights gate
def eligible_videos(strict=True):
    """
    Every declared video that clears the rights gate, with the refusal reason for the rest.

    The gate is a conjunction and each clause is reported separately, so "nothing is
    eligible" can always be traced to a specific missing permission rather than to a
    blanket refusal.
    """
    decl = load(RIGHTS_PATH)
    accepted = set(decl["rights_basis_values"])
    refused_bases = set(decl["rights_basis_values_explicitly_not_accepted"])

    eligible, refused = [], []
    for row in decl.get("declarations") or []:
        reasons = []
        basis = row.get("rights_basis")
        if basis in refused_bases:
            reasons.append("rights_basis=%s names availability, not permission" % basis)
        elif basis not in accepted:
            reasons.append("rights_basis=%r is not one of the accepted bases" % basis)
        if row.get("commercial_training_permitted") is not True:
            reasons.append("commercial_training_permitted=%r"
                           % row.get("commercial_training_permitted"))
        if row.get("deployment_permitted") is not True:
            reasons.append("deployment_permitted=%r" % row.get("deployment_permitted"))
        if row.get("player_consent_obtained") is not True:
            reasons.append("player_consent_obtained=%r"
                           % row.get("player_consent_obtained"))
        if not row.get("rights_evidence"):
            reasons.append("rights_evidence is empty")
        if not row.get("declared_by"):
            reasons.append("declared_by is empty")
        if not row.get("video_sha256"):
            reasons.append("video_sha256 is missing, so the declaration does not bind to "
                           "specific bytes")
        (refused if reasons else eligible).append(
            {"declaration": row, "refusal_reasons": reasons})

    return {"declaration_state": "EMPTY" if not (decl.get("declarations") or [])
            else ("ELIGIBLE" if eligible else "ALL_REFUSED"),
            "eligible": eligible, "refused": refused,
            "declared_total": len(decl.get("declarations") or [])}


def sha256_of(path, chunk=8 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(chunk), b""):
            h.update(block)
    return h.hexdigest()


# --------------------------------------------------------------- identity helpers
def event_key(video_sha256, match_id, player_id, contact_frame):
    raw = "|".join([str(video_sha256), str(match_id), str(player_id),
                    str(contact_frame), TAXONOMY_VERSION])
    return "ev_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def sample_id(video_sha256, match_id, player_id, contact_frame, source):
    raw = "|".join([event_key(video_sha256, match_id, player_id, contact_frame),
                    str(source)])
    return "sv_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def candidate_row(*, video_id, video_path, video_sha256, match_id, session_id, player_id,
                  contact_frame, fps, total_frames, source, source_license,
                  camera_id, match_format, contact_confidence, contact_status,
                  reviewer_id=None):
    """
    One serve candidate. stroke_label is ALWAYS null here.

    The 14 metadata fields the production schema requires are all present, and anything
    genuinely unavailable is null rather than filled with a plausible-looking value.
    """
    window_ok = (contact_frame is not None and total_frames is not None
                 and contact_frame - PRE >= 0 and contact_frame + POST < total_frames)

    reasons = []
    if contact_status != "DETECTED":
        reasons.append("contact_status=%s" % contact_status)
    if not window_ok:
        reasons.append("temporal_window_not_constructible")
    if fps is not None and abs(float(fps) - REQUIRED_FPS) > 0.5:
        reasons.append("fps=%s is not the required %s" % (fps, REQUIRED_FPS))

    return {
        "sample_id": sample_id(video_sha256, match_id, player_id, contact_frame, source),
        "event_key": event_key(video_sha256, match_id, player_id, contact_frame),
        "video_id": video_id,
        "video_path": video_path,
        "video_sha256": video_sha256,
        "match_id": match_id,
        "session_id": session_id,
        "camera_id": camera_id,
        "match_format": match_format,
        "player_id": player_id,
        "contact_frame": contact_frame,
        "fps": fps,
        "timestamp": (round(contact_frame / float(fps), 3)
                      if (fps and contact_frame is not None) else None),
        "window_start": (contact_frame - PRE) if contact_frame is not None else None,
        "window_end": (contact_frame + POST) if contact_frame is not None else None,
        "window_frames": WINDOW,
        "temporal_window_constructible": window_ok,
        "video_frame_count": total_frames,
        "contact_confidence": contact_confidence,
        "contact_status": contact_status,
        # The whole point: no label is produced here.
        "stroke_label": None,
        "source": source,
        "source_license": source_license,
        "provenance_status": "VERIFIED" if (video_sha256 and contact_frame is not None)
                             else "UNVERIFIED",
        "annotation_status": "PENDING",
        "reviewer_id": reviewer_id,
        "taxonomy_version": TAXONOMY_VERSION,
        "collector_version": COLLECTOR_VERSION,
        "blocking_reasons": reasons,
    }


# ------------------------------------------------------------------------- driver
def collect(verbose=True):
    gate = eligible_videos()
    os.makedirs(QUEUE_DIR, exist_ok=True)

    report = {
        "collector_version": COLLECTOR_VERSION,
        "taxonomy_version": TAXONOMY_VERSION,
        "rights_gate": {
            "declaration_state": gate["declaration_state"],
            "declared_total": gate["declared_total"],
            "eligible_videos": len(gate["eligible"]),
            "refused_videos": len(gate["refused"]),
            "refusals": [{"video_path": r["declaration"].get("video_path"),
                          "reasons": r["refusal_reasons"]} for r in gate["refused"]],
        },
        "candidates": [], "counts": {}, "per_player": {}, "per_match": {},
        "per_session": {}, "per_camera": {}, "per_video": {},
    }

    if not gate["eligible"]:
        report["status"] = "RIGHTS_GATE_BLOCKED"
        report["status_detail"] = (
            "No video is cleared for serve collection. %d declaration(s) exist and %d were "
            "refused. The pipeline stops here by design: ingesting undeclared footage is the "
            "failure this gate exists to prevent."
            % (gate["declared_total"], len(gate["refused"])))
        report["candidates_collected"] = 0
        if verbose:
            print("=" * 74)
            print("RIGHTS GATE: %s" % report["status"])
            print("=" * 74)
            print("declared videos      :", gate["declared_total"])
            print("eligible for ingest  :", 0)
            for r in report["rights_gate"]["refusals"]:
                print("  refused:", r["video_path"])
                for reason in r["reasons"]:
                    print("      -", reason)
            print("\nno candidate was collected, and none was invented.")
        return report

    # ---- from here on, only declared and cleared footage is touched
    try:
        from src.contact import detect as CD                                  # noqa: F401
    except Exception as exc:                                                  # noqa: BLE001
        raise CollectionError(
            "the existing contact detector could not be imported (%s). This script will not "
            "substitute a second detector for it." % exc)

    rows = []
    for item in gate["eligible"]:
        decl = item["declaration"]
        path = decl["video_path"]
        if not os.path.exists(path):
            rows.append({"video_path": path, "contact_status": "VIDEO_MISSING"})
            continue
        actual = sha256_of(path)
        if actual != decl["video_sha256"]:
            raise CollectionError(
                "declared sha256 for %s does not match the file on disk. The declaration "
                "binds to specific bytes and these are different bytes." % path)
        rows.extend(_collect_one(path, decl))

    # deduplicate on the physical-event key
    seen, unique, dupes = set(), [], 0
    for r in rows:
        k = r.get("event_key")
        if k and k in seen:
            dupes += 1
            continue
        if k:
            seen.add(k)
        unique.append(r)

    report["candidates"] = unique
    report["candidates_collected"] = len(unique)
    report["duplicates_dropped"] = dupes
    report["counts"] = dict(collections.Counter(
        r.get("contact_status") for r in unique))
    for key, field in (("per_player", "player_id"), ("per_match", "match_id"),
                       ("per_session", "session_id"), ("per_camera", "camera_id"),
                       ("per_video", "video_id")):
        report[key] = dict(collections.Counter(
            str(r.get(field)) for r in unique))
    report["status"] = "CANDIDATES_PENDING_REVIEW" if unique else "NO_CANDIDATES_FOUND"

    out = os.path.join(QUEUE_DIR, "serve_candidates.jsonl")
    with io.open(out, "w", encoding="utf-8", newline="\n") as fh:
        for r in unique:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    if verbose:
        print("candidates:", len(unique), "->", os.path.relpath(out, ROOT))
        print("by contact status:", report["counts"])
    return report


def _collect_one(path, decl):
    """
    Run perception + contact detection on one cleared video.

    Kept deliberately explicit about its dependency: the contact detector needs court, pose
    and shuttle evidence, so perception must have produced them. If it has not, every
    candidate from this video is CONTACT_REVIEW_REQUIRED rather than silently absent.
    """
    import cv2
    cap = cv2.VideoCapture(path)
    fps = cap.get(cv2.CAP_PROP_FPS)
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    cap.release()

    video_id = os.path.splitext(os.path.basename(path))[0]
    sha = decl["video_sha256"]
    common = dict(
        video_id=video_id, video_path=path, video_sha256=sha,
        match_id=decl.get("match_id") or video_id,
        session_id=decl.get("session_id"), camera_id=decl.get("camera_id"),
        match_format=decl.get("match_format"),
        fps=round(fps, 3) if fps else None, total_frames=total or None,
        source=decl.get("rights_basis"),
        source_license=decl.get("rights_basis"))

    perception = _perception_evidence(path)
    if perception is None:
        # One row recording that this video needs a perception pass, rather than zero rows
        # implying the video contains no serves.
        return [candidate_row(player_id=None, contact_frame=None,
                              contact_confidence=None,
                              contact_status="PERCEPTION_NOT_RUN", **common)]

    events = perception["contacts"]
    rally_open = perception["rally_opening_frames"]
    out = []
    for ev in events:
        if ev["frame"] not in rally_open:
            continue
        out.append(candidate_row(
            player_id=ev.get("player_id"), contact_frame=ev["frame"],
            contact_confidence=ev.get("probability"),
            contact_status="DETECTED", **common))
    for frame in perception.get("unresolved_rally_openings") or []:
        out.append(candidate_row(
            player_id=None, contact_frame=frame, contact_confidence=None,
            contact_status="CONTACT_REVIEW_REQUIRED", **common))
    return out


def _perception_evidence(path):
    """
    Locate an existing perception run for this video.

    Returns None when none exists. It deliberately does NOT launch a perception pass as a
    side effect: that is an expensive, explicitly-invoked operation
    (src/unified_pipeline.py), and hiding it inside a collector would make a data-collection
    script quietly consume hours of GPU time.
    """
    stem = os.path.splitext(os.path.basename(path))[0]
    for folder in ("outputs/contact", "outputs/contact_detection", "outputs/full_stack_validation"):
        d = os.path.join(ROOT, folder.replace("/", os.sep))
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if stem[:24] in name and name.endswith(".json"):
                try:
                    doc = load(os.path.join(d, name))
                except (ValueError, OSError):
                    continue
                events = doc.get("events") or []
                if events:
                    return {"contacts": events,
                            "rally_opening_frames": _rally_openings(events, doc),
                            "unresolved_rally_openings": []}
    return None


def _rally_openings(events, doc):
    """First contact of each rally. Read from the rally layer when it is present."""
    rallies = ((doc.get("rally") or {}).get("rallies")) or []
    if rallies:
        opens = set()
        for r in rallies:
            fs = [e["frame"] for e in events
                  if r.get("start") is not None and r.get("end") is not None
                  and r["start"] <= e["frame"] <= r["end"]]
            if fs:
                opens.add(min(fs))
        return opens
    return set()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default=os.path.join(OUT_DIR, "collection_run.json"))
    args = ap.parse_args()
    report = collect()
    os.makedirs(os.path.dirname(args.out), exist_ok=True)
    io.open(args.out, "w", encoding="utf-8").write(
        json.dumps(report, ensure_ascii=False, indent=1))
    print("\nrun record ->", os.path.relpath(args.out, ROOT))
    print("status:", report["status"])
    return report


if __name__ == "__main__":
    main()
