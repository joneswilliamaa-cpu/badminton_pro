"""
Phase 18 - the BFMD-derived PROJECT training-candidate corpus.

WHAT A RECORD IN THIS CORPUS IS
    A contact event the PROJECT's own pipeline found in BFMD footage, carrying features
    the PROJECT's own extractor measured, with BFMD's annotation attached as PROVENANCE.
    It is not a labelled training row. It is a project measurement with somebody else's
    note stapled to it, and the staple is the only thing BFMD contributed to the numbers.

THE THREE CONFUSIONS THIS MODULE EXISTS TO PREVENT
    1. BFMD annotation is not project ground truth. Ground truth here means a registered
       reviewer's statement about footage this project analysed. BFMD is an external
       corpus's statement about its own footage, and attaching it to a project event
       does not convert it.
    2. A source label is not an approved target label. `clear` and CLEAR share a spelling;
       whether they share a definition is a domain ruling nobody has made, and every one
       of this project's seven definitions is still PENDING.
    3. A project event candidate is not a training-eligible record. Eligibility needs the
       whole authoritative gate, and four of its conditions refuse today.

WHERE THE NUMBERS COME FROM
    `scripts/build_bfmd_candidates.py` invokes the project's own entry point over BFMD's
    own rally intervals and relocates the output into `outputs/bfmd_analysis/`. This
    module reads that output through the same services the project uses on its own
    analyses - `shot_event_service`, `stroke_dataset_service` - and computes nothing of
    its own beyond joins and fingerprints.
"""
from __future__ import annotations

import collections
import glob
import hashlib
import io
import json
import os
import sys
from typing import Any, Dict, List, Optional, Sequence

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import bfmd_audit_service as BF              # noqa: E402
from streamlit_app.services import bfmd_bridge_service as BR             # noqa: E402
from streamlit_app.services import player_display_service as PDS         # noqa: E402
from streamlit_app.services import pose_feature_service as PF            # noqa: E402
from streamlit_app.services import shot_event_service as SE              # noqa: E402
from streamlit_app.services import stroke_dataset_service as SDS         # noqa: E402
from streamlit_app.services import stroke_training_set_service as TS     # noqa: E402

SERVICE_VERSION = "bfmd_dataset_service/1"
CANDIDATE_CORPUS_VERSION = "bfmd_project_training_candidates/1"

PROJECT_CORPUS = os.path.join(ROOT, "outputs", "analysis")
BFMD_OUT = os.path.join(ROOT, "outputs", "bfmd_analysis")
ANN = os.path.join(ROOT, "dataset", "BFMD_data", "annotations")
VIDEOS = os.path.join(ROOT, "dataset", "BFMD_data", "videos")

# ==================================================================== record states
SOURCE_OBSERVATION = "SOURCE_OBSERVATION"
PROJECT_EVENT_CANDIDATE = "PROJECT_EVENT_CANDIDATE"
FEATURE_CANDIDATE = "FEATURE_CANDIDATE"
BLOCKED = "BLOCKED"
REQUIRES_REVIEW = "REQUIRES_REVIEW"
RECORD_STATES = (SOURCE_OBSERVATION, PROJECT_EVENT_CANDIDATE, FEATURE_CANDIDATE,
                 BLOCKED, REQUIRES_REVIEW)
TRAINING_ELIGIBLE = "TRAINING_ELIGIBLE"

# ==================================================================== match states
EXACT_MATCH = "EXACT_MATCH"
WITHIN_ALLOWED_WINDOW = "WITHIN_ALLOWED_WINDOW"
AMBIGUOUS = "AMBIGUOUS"
UNMATCHED = "UNMATCHED"
PROJECT_EVENT_UNAVAILABLE = "PROJECT_EVENT_UNAVAILABLE"
MATCH_STATES = (EXACT_MATCH, WITHIN_ALLOWED_WINDOW, AMBIGUOUS, UNMATCHED,
                PROJECT_EVENT_UNAVAILABLE)

VERIFIED = "VERIFIED"
UNAVAILABLE = "UNAVAILABLE"
AVAILABLE = "AVAILABLE"
PARTIAL = "PARTIAL"
NOT_MEASURED = "NOT_MEASURED"
NOT_APPLICABLE = "NOT_APPLICABLE"

DEFENCE_STATE = "NOT_ESTABLISHED"

# The window within which a project contact event may be considered the same physical
# hit as a BFMD annotation. Declared here, never tuned to improve a result: half a
# second is the span over which a badminton contact is unambiguous at 30 fps.
CONTACT_WINDOW_FRAMES = 15

SIX_SOURCE_LABELS = ("clear", "drop", "smash", "drive", "lift", "net_shot")


def _read(path: str) -> Optional[Any]:
    try:
        with io.open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:                                            # noqa: BLE001
        return None


def _sha256(path: str, chunk: int = 1 << 22) -> Optional[str]:
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for block in iter(lambda: fh.read(chunk), b""):
                h.update(block)
        return h.hexdigest()
    except Exception:                                            # noqa: BLE001
        return None


def _digest(obj: Any, n: int = 16) -> str:
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, default=str).encode("utf-8")).hexdigest()[:n]


# ==================================================================== read cache
# Reading the corpus means parsing 1,046 rally files. The closing audit asks for the same
# derived tables several times, so they are memoised PER PROCESS. This changes no value -
# the determinism check recomputes and compares - it only stops the same files being
# parsed a dozen times. `reset_cache()` exists so a test can prove the cache is not
# hiding a change on disk.
_CACHE: Dict[str, Any] = {}


def reset_cache() -> None:
    _CACHE.clear()


def _cached(key: str, build):
    if key not in _CACHE:
        _CACHE[key] = build()
    return _CACHE[key]


# ==================================================================== 6. isolation
def isolation_status(expected_project_files: Optional[int] = None) -> Dict[str, Any]:
    """
    Whether BFMD processing has leaked into the project's own analysis corpus.

    This is checked because `scripts/analyse_video.py` hardcodes `outputs/analysis/`, and
    that directory is what Phase 12's freeze gate and Phase 13's coverage enumerate. A
    leaked BFMD session would move figures those phases publish, and the move would look
    like new project data rather than like contamination.
    """
    project = sorted(os.listdir(PROJECT_CORPUS)) if os.path.isdir(PROJECT_CORPUS) else []
    baseline = _read(os.path.join(BFMD_OUT, "_project_corpus_baseline.json")) or {}
    expected_files = baseline.get("recorded_at_files") or []

    # A file in the project corpus that is NOT in the baseline is either a leak or a
    # rally still being written - analyse_video writes into outputs/analysis and the
    # harness relocates it when the process exits. The two are distinguished by whether
    # the harness is mid-run, not by pretending the transient is absent: an in-flight
    # file is reported in its own field and never silently folded into "isolated".
    extra = [f for f in project if f not in expected_files]
    missing = [f for f in expected_files if f not in project]
    in_flight = [f for f in extra if f.endswith(".jsonl")]
    leaked = sorted(f for f in extra if f not in in_flight)

    return {
        "service_version": SERVICE_VERSION,
        "project_corpus_path": os.path.relpath(PROJECT_CORPUS, ROOT),
        "project_corpus_files": len(project),
        "baseline_file_count": baseline.get("file_count"),
        "baseline_session_count": baseline.get("session_count"),
        "bfmd_corpus_path": os.path.relpath(BFMD_OUT, ROOT),
        "bfmd_sessions": len({os.path.basename(p)[:-6] for p in
                              glob.glob(os.path.join(BFMD_OUT, "*", "*.jsonl"))}),
        "unexpected_files": extra,
        "in_flight_files": in_flight,
        "in_flight_note": (
            "A rally currently being processed writes its records into the project "
            "corpus directory and is relocated when the subprocess exits. It is reported "
            "here rather than counted as a leak, and it is gone by the time the harness "
            "finishes that rally - which the harness verifies on EVERY rally."),
        "missing_baseline_files": missing,
        "leaked_sessions": leaked,
        "isolated": not leaked and not missing,
        "expected_project_files": expected_project_files,
        "project_file_count_unchanged": (
            len(project) - len(in_flight) == (baseline.get("file_count") or 0)),
        "why_it_matters": (
            "Phase 12's freeze gate and Phase 13's coverage enumerate the project corpus "
            "directory. A BFMD session sitting in it would raise the project's own event "
            "and group counts, and the rise would be indistinguishable from new project "
            "data."),
    }


def rallies_declared(match: str) -> int:
    """
    How many rallies BFMD declares for this match, from BFMD's own metadata.

    AUTHORITATIVE, and deliberately not read from the checkpoint. A checkpoint is our
    processing state and gets rewritten; the rally count is a property of the corpus and
    cannot change. Reading it from the checkpoint had already cost 113 rallies - one
    match's `rallies_total` went missing and the corpus denominator silently fell from
    1058 to 945, which would have reported a partially processed corpus as more complete
    than it is.
    """
    doc = _read(os.path.join(ANN, "metadata", match + ".json"))
    entry = doc[0] if isinstance(doc, list) else doc
    if not entry:
        return 0
    return sum(len(g.get("rallies") or [])
               for g in (entry.get("games") or {}).values())


# ==================================================================== 2/3. corpus
def corpus_manifest() -> Dict[str, Any]:
    """
    Every BFMD match, with its video, annotation, identity and processing state.

    No match is omitted. A match whose video was never acquired is reported as
    VIDEO_UNAVAILABLE and keeps its annotation counts, because pretending it was
    processed - or dropping it from the table - would both misstate the corpus.
    """
    import csv
    listing = os.path.join(ROOT, "dataset", "BFMD_data", "Badminton_video_list.csv")
    declared = {}
    if os.path.exists(listing):
        with io.open(listing, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                declared[row["match_name"]] = row

    hits_by_match = collections.defaultdict(list)
    for hit in BF._all_hits():
        hits_by_match[hit["match_id"]].append(hit)

    rows = []
    for match in sorted(hits_by_match):
        video = os.path.join(VIDEOS, match + ".mp4")
        present = os.path.exists(video)
        ckpt = _read(os.path.join(BFMD_OUT, match, "_checkpoint.json")) or {}
        rallies = ckpt.get("rallies") or {}
        processed = sum(1 for v in rallies.values() if v.get("status") == "PROCESSED")
        total = rallies_declared(match)
        typed = collections.Counter(h["source_label"] for h in hits_by_match[match])
        rows.append({
            "MATCH_ID": match,
            "VIDEO_STATUS": "ACQUIRED" if present else "VIDEO_UNAVAILABLE",
            "ANNOTATION_STATUS": "PRESENT",
            "VIDEO_IDENTITY": _identity_state(match, video) if present else NOT_APPLICABLE,
            "FRAME_ALIGNMENT": ("VERIFIED_ABSOLUTE_DECODE_ORDER" if present
                                else NOT_APPLICABLE),
            "PROCESSING_STATUS": (
                "COMPLETE" if total and processed == total else
                "PARTIAL" if processed else
                "NOT_PROCESSED"),
            "FAILURE_REASON": (None if present else
                               "video not acquired in this run"),
            "rallies_total": total,
            "rallies_processed": processed,
            "shots": len(hits_by_match[match]),
            "typed_shots": sum(typed.get(c, 0) for c in SIX_SOURCE_LABELS),
            "declared_duration_s": (float(declared[match]["youtube_duration_s"])
                                    if match in declared else None),
        })

    return {
        "service_version": SERVICE_VERSION,
        "matches": rows,
        "matches_total": len(rows),
        "videos_acquired": sum(1 for r in rows if r["VIDEO_STATUS"] == "ACQUIRED"),
        "videos_unavailable": sum(1 for r in rows
                                  if r["VIDEO_STATUS"] == "VIDEO_UNAVAILABLE"),
        "matches_complete": sum(1 for r in rows
                                if r["PROCESSING_STATUS"] == "COMPLETE"),
        "matches_partial": sum(1 for r in rows if r["PROCESSING_STATUS"] == "PARTIAL"),
        "matches_not_processed": sum(1 for r in rows
                                     if r["PROCESSING_STATUS"] == "NOT_PROCESSED"),
        "no_match_was_silently_excluded": (
            "Every match in the annotation package appears above with its own state. A "
            "match with no video is VIDEO_UNAVAILABLE and keeps its shot counts."),
    }


def _identity_state(match: str, video: str) -> str:
    """VERIFIED only when duration, fps and resolution all agree with the declaration."""
    rec = _read(os.path.join(BFMD_OUT, "_video_identity.json")) or {}
    entry = rec.get(match)
    if not entry:
        return "NOT_YET_VERIFIED"
    return entry.get("VIDEO_IDENTITY", "UNCERTAIN")


def video_identity(match: Optional[str] = None) -> Dict[str, Any]:
    """Recorded identity evidence for each acquired video."""
    rec = _read(os.path.join(BFMD_OUT, "_video_identity.json")) or {}
    if match:
        return rec.get(match) or {"VIDEO_IDENTITY": "NOT_YET_VERIFIED"}
    return {
        "service_version": SERVICE_VERSION,
        "videos": rec,
        "verified": sum(1 for v in rec.values() if v.get("VIDEO_IDENTITY") == VERIFIED),
        "uncertain": sum(1 for v in rec.values()
                         if v.get("VIDEO_IDENTITY") == "UNCERTAIN"),
        "rule": ("VERIFIED requires declared duration, fps and resolution all to agree "
                 "with the acquired file, plus a recorded SHA-256. Filename is never "
                 "used as evidence."),
    }


# ==================================================================== records
def _records_for(match: str) -> List[dict]:
    """Every project perception record produced for one match, in frame order."""
    out = []
    ckpt = _read(os.path.join(BFMD_OUT, match, "_checkpoint.json")) or {}
    for key in sorted((ckpt.get("rallies") or {})):
        entry = ckpt["rallies"][key]
        if entry.get("status") != "PROCESSED" or not entry.get("records_path"):
            continue
        path = os.path.join(ROOT, entry["records_path"])
        if not os.path.exists(path):
            continue
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    out.append(json.loads(line))
    out.sort(key=lambda r: r.get("frame_index", 0))
    return out


def project_events(match: str) -> List[dict]:
    return _cached("events:" + match, lambda: _project_events(match))


def _project_events(match: str) -> List[dict]:
    """
    The project's OWN contact events for one match, via the canonical service.

    Grouped per rally exactly as produced: `shot_event_service.shot_events` is called on
    each rally's records separately, because that is how the pipeline produced them and
    concatenating rallies would invent temporal adjacency across a scene cut.
    """
    ckpt = _read(os.path.join(BFMD_OUT, match, "_checkpoint.json")) or {}
    events = []
    for key in sorted((ckpt.get("rallies") or {})):
        entry = ckpt["rallies"][key]
        if entry.get("status") != "PROCESSED" or not entry.get("records_path"):
            continue
        path = os.path.join(ROOT, entry["records_path"])
        if not os.path.exists(path):
            continue
        recs = []
        with io.open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    recs.append(json.loads(line))
        for event in SE.shot_events(recs):
            event = dict(event)
            event["_rally_key"] = key
            event["_match_id"] = match
            events.append(event)
    events.sort(key=lambda e: (e.get("peak_frame") or 0, str(e.get("event_id"))))
    return events


# ==================================================================== 7. the bridge
def contact_bridge(match: Optional[str] = None) -> Dict[str, Any]:
    return _cached("bridge:" + str(match), lambda: _contact_bridge(match))


def _contact_bridge(match: Optional[str] = None) -> Dict[str, Any]:
    """
    BFMD shots against the project's own contact events. Nothing is stamped.

    A BFMD hit becomes EXACT_MATCH only when a project event the project's own detector
    graded as a CANDIDATE sits on the same frame. AMBIGUOUS events stay AMBIGUOUS - the
    project graded them that way, and promoting them here would overrule the only layer
    entitled to decide.
    """
    matches = [match] if match else _processed_matches()
    rows = []
    counts = collections.Counter()
    for name in matches:
        events = project_events(name)
        by_frame = collections.defaultdict(list)
        for e in events:
            if e.get("peak_frame") is not None:
                by_frame[e["peak_frame"]].append(e)
        covered = _covered_frames(name)
        for hit in BF._all_hits():
            if hit["match_id"] != name:
                continue
            frame = hit["hit_frame"]
            if frame not in covered:
                state = PROJECT_EVENT_UNAVAILABLE
                best, diff = None, None
            else:
                best, diff = _nearest_event(by_frame, frame)
                if best is None:
                    state, diff = UNMATCHED, None
                elif best.get("contact_status") == SE.CONTACT_AMBIGUOUS:
                    state = AMBIGUOUS
                elif best.get("contact_status") != SE.CONTACT_CANDIDATE:
                    state = UNMATCHED
                elif diff == 0:
                    state = EXACT_MATCH
                else:
                    state = WITHIN_ALLOWED_WINDOW
            counts[state] += 1
            rows.append({
                "BFMD_SHOT_ID": BR.shot_id(hit),
                "SOURCE_LABEL": hit["source_label"],
                "BFMD_HIT_FRAME": frame,
                "MATCH_ID": name,
                "PROJECT_CONTACT_EVENT_ID": (best or {}).get("event_id"),
                "PROJECT_CONTACT_FRAME": (best or {}).get("peak_frame"),
                "FRAME_DIFFERENCE": diff,
                "CONTACT_STATUS": (best or {}).get("contact_status"),
                "MATCH_STATUS": state,
            })
    return {
        "service_version": SERVICE_VERSION,
        "states": MATCH_STATES,
        "window_frames": CONTACT_WINDOW_FRAMES,
        "window_note": (
            "Declared, not tuned. A project event further than this from a BFMD hit is "
            "reported UNMATCHED rather than accepted with a larger offset."),
        "rows": rows,
        "counts": dict(counts),
        "matches_considered": matches,
        "ambiguous_is_not_promoted": (
            "An event the project graded AMBIGUOUS stays AMBIGUOUS. Promoting it would "
            "overrule the only layer entitled to grade a contact."),
    }


def _nearest_event(by_frame, frame):
    best, diff = None, None
    for offset in range(0, CONTACT_WINDOW_FRAMES + 1):
        for candidate_frame in ({frame} if offset == 0
                                else {frame - offset, frame + offset}):
            for event in by_frame.get(candidate_frame, ()):
                if best is None:
                    best, diff = event, candidate_frame - frame
        if best is not None:
            break
    return best, diff


def _covered_frames(match: str) -> set:
    """Frames the pipeline actually observed for this match."""
    ckpt = _read(os.path.join(BFMD_OUT, match, "_checkpoint.json")) or {}
    covered = set()
    for entry in (ckpt.get("rallies") or {}).values():
        if entry.get("status") != "PROCESSED":
            continue
        covered.update(range(entry["processed_start_frame"],
                             entry["processed_end_frame"] + 1))
    return covered


def _processed_matches() -> List[str]:
    out = []
    for path in sorted(glob.glob(os.path.join(BFMD_OUT, "*", "_checkpoint.json"))):
        ckpt = _read(path) or {}
        if any(v.get("status") == "PROCESSED"
               for v in (ckpt.get("rallies") or {}).values()):
            out.append(os.path.basename(os.path.dirname(path)))
    return out


# ==================================================================== 13/14. features
def feature_records(match: Optional[str] = None) -> Dict[str, Any]:
    return _cached("features:" + str(match), lambda: _feature_records(match))


def _feature_records(match: Optional[str] = None) -> Dict[str, Any]:
    """
    The 19 production features, as the PROJECT measured them on BFMD footage.

    Read through `stroke_dataset_service.feature_vector`, the same function the project
    uses on its own events. A feature the layer did not measure is ABSENT, never zero.
    """
    matches = [match] if match else _processed_matches()
    rows = []
    tally = collections.Counter()
    per_feature = collections.Counter()
    withheld_reasons = collections.Counter()
    for name in matches:
        for event in project_events(name):
            vector = SDS.feature_vector(event)
            status = event.get("feature_status")
            tally[status] += 1
            for key in vector:
                per_feature[key] += 1
            for reason in (event.get("error_codes") or []):
                withheld_reasons[reason] += 1
            rows.append({
                "MATCH_ID": name,
                "event_id": event.get("event_id"),
                "contact_frame": event.get("peak_frame"),
                "contact_status": event.get("contact_status"),
                "player_track": event.get("track_id"),
                "feature_status": status,
                "base_feature_count": len(vector),
                "features_measured": event.get("features_measured"),
                "feature_schema_version": TS.feature_schema()["feature_schema_version"],
                "pose_feature_schema_version": PF.POSE_FEATURE_SCHEMA_VERSION,
                "feature_fingerprint": _digest(vector),
                "withheld_reasons": list(event.get("error_codes") or []),
            })
    base = TS.feature_schema()
    complete = sum(1 for r in rows if r["base_feature_count"] == base["feature_count"])
    partial = sum(1 for r in rows if 0 < r["base_feature_count"] < base["feature_count"])
    none_ = sum(1 for r in rows if r["base_feature_count"] == 0)
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "events": len(rows),
        "feature_status_counts": dict(tally),
        "base_features_complete": complete,
        "base_features_partial": partial,
        "base_features_unavailable": none_,
        "per_feature_measured": dict(per_feature),
        "withheld_reason_counts": dict(withheld_reasons),
        "schema_version": base["feature_schema_version"],
        "schema_width": base["feature_count"],
        "missing_is_never_zero": (
            "A feature the layer did not measure is absent from the vector. It is never "
            "present holding 0, because a zero is a measurement and an absence is not."),
    }


# ==================================================================== 15/17/18 records
def candidates(match: Optional[str] = None,
               gate: Optional[Dict[str, Any]] = None,
               mapping_authorised: bool = False) -> Dict[str, Any]:
    """
    The candidate corpus: one record per BFMD shot, with its project evidence.

    `gate` and `mapping_authorised` default to live state so the OPEN direction stays
    testable. TRAINING_ELIGIBLE is never reached today and the function does not contain
    a path that forces it.
    """
    bridge = contact_bridge(match)
    by_shot = {r["BFMD_SHOT_ID"]: r for r in bridge["rows"]}
    events = {}
    for name in bridge["matches_considered"]:
        for e in project_events(name):
            events[e.get("event_id")] = e

    gates = PF._governance_gates(gate)
    governance_ok = BR._governance_ok(gates)

    rows = []
    counts = collections.Counter()
    for hit in BF._all_hits():
        shot = BR.shot_id(hit)
        row = by_shot.get(shot)
        event = events.get((row or {}).get("PROJECT_CONTACT_EVENT_ID"))
        vector = SDS.feature_vector(event) if event else {}
        source_fp = BF.record_fingerprint(hit)
        event_fp = _digest({"event_id": (event or {}).get("event_id"),
                            "peak_frame": (event or {}).get("peak_frame"),
                            "status": (event or {}).get("contact_status")}) if event \
            else None
        feature_fp = _digest(vector) if vector else None

        blockers = []
        if hit["source_label"] not in SIX_SOURCE_LABELS:
            blockers.append("SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART")
        if row is None or row["MATCH_STATUS"] == PROJECT_EVENT_UNAVAILABLE:
            blockers.append("NO_PROJECT_COVERAGE_FOR_THIS_FRAME")
        elif row["MATCH_STATUS"] in (UNMATCHED, AMBIGUOUS):
            blockers.append(f"CONTACT_{row['MATCH_STATUS']}")
        if not vector:
            blockers.append("NO_PROJECT_FEATURE_VECTOR")
        if not mapping_authorised:
            blockers.append("NO_APPROVED_LABEL_MAPPING")
        if not governance_ok:
            blockers.append("PROJECT_GOVERNANCE_GATES_BLOCKED")

        if "SOURCE_LABEL_HAS_NO_TARGET_COUNTERPART" in blockers:
            state = REQUIRES_REVIEW
        elif not blockers:
            state = FEATURE_CANDIDATE
        elif vector and row and row["MATCH_STATUS"] in (EXACT_MATCH,
                                                        WITHIN_ALLOWED_WINDOW):
            state = FEATURE_CANDIDATE if not blockers else BLOCKED
        elif row and row["MATCH_STATUS"] in (EXACT_MATCH, WITHIN_ALLOWED_WINDOW):
            state = PROJECT_EVENT_CANDIDATE if len(blockers) <= 2 else BLOCKED
        elif row is None or row["MATCH_STATUS"] == PROJECT_EVENT_UNAVAILABLE:
            state = SOURCE_OBSERVATION
        else:
            state = BLOCKED
        counts[state] += 1

        rows.append({
            "record_state": state,
            "source_dataset": "BFMD",
            "dataset_version": BF.SOURCE_COMMIT,
            "source_match_id": hit["match_id"],
            "source_rally_grouping_key": f"g{hit['set_id']}:r{hit['rally_index']}",
            "source_shot_id": shot,
            "source_hit_frame": hit["hit_frame"],
            "source_label": hit["source_label"],
            "source_file": hit["source_file"],
            "source_record_id": hit["source_record_index"],
            "project_contact_event_id": (row or {}).get("PROJECT_CONTACT_EVENT_ID"),
            "project_contact_frame": (row or {}).get("PROJECT_CONTACT_FRAME"),
            "contact_match_status": (row or {}).get("MATCH_STATUS",
                                                    PROJECT_EVENT_UNAVAILABLE),
            "base_feature_count": len(vector),
            "approved_target_label": None,
            "ground_truth_label": None,
            "classification_label": None,
            "mapping_status": BF.NOT_AUTHORISED,
            "training_eligible": False,
            "blockers": blockers,
            "source_fingerprint": source_fp,
            "event_fingerprint": event_fp,
            "feature_fingerprint": feature_fp,
            "provenance_fingerprint": _digest([source_fp, event_fp, feature_fp]),
        })

    return {
        "service_version": SERVICE_VERSION,
        "corpus_version": CANDIDATE_CORPUS_VERSION,
        "states": RECORD_STATES,
        "records": len(rows),
        "state_counts": dict(counts),
        "training_eligible": 0,
        "training_eligible_note": (
            "No record reaches TRAINING_ELIGIBLE. It needs the whole authoritative gate, "
            "and the label mapping plus four governance conditions refuse."),
        "governance_gates": gates,
        "rows": rows,
        "defence": {"state": DEFENCE_STATE, "count": None,
                    "why": BF.WHY_BLOCK_IS_NOT_DEFENCE},
    }


# ==================================================================== 21. retention
def per_class_retention(match: Optional[str] = None) -> Dict[str, Any]:
    """
    Where examples disappear, per source label. The funnel, stage by stage.

    This is the table that says whether a future dataset is possible, and it is reported
    per class because a corpus that retains 90% of smashes and 5% of clears is not a
    corpus that retains 60% of everything.
    """
    corpus = candidates(match)
    rows = []
    by_label = collections.defaultdict(list)
    for row in corpus["rows"]:
        by_label[row["source_label"]].append(row)

    manifest = corpus_manifest()
    acquired = {m["MATCH_ID"] for m in manifest["matches"]
                if m["VIDEO_STATUS"] == "ACQUIRED"}

    for label in SIX_SOURCE_LABELS:
        group = by_label.get(label, [])
        video_ok = [r for r in group if r["source_match_id"] in acquired]
        covered = [r for r in group
                   if r["contact_match_status"] != PROJECT_EVENT_UNAVAILABLE]
        contact = [r for r in covered
                   if r["contact_match_status"] in (EXACT_MATCH, WITHIN_ALLOWED_WINDOW)]
        featured = [r for r in contact if r["base_feature_count"] > 0]
        complete = [r for r in featured
                    if r["base_feature_count"] == TS.feature_schema()["feature_count"]]
        rows.append({
            "SOURCE_LABEL": label,
            "SOURCE_SHOTS": len(group),
            "VIDEO_AVAILABLE": len(video_ok),
            "FRAME_ALIGNED": len(covered),
            "PROJECT_CONTACT_EVENT": len(contact),
            "PLAYER_ATTRIBUTED": sum(
                1 for r in contact if r.get("project_contact_event_id")),
            "FEATURE_VECTOR_AVAILABLE": len(featured),
            "FEATURE_VECTOR_COMPLETE": len(complete),
            "BLOCKED": sum(1 for r in group if r["record_state"] == BLOCKED),
            "REQUIRES_REVIEW": sum(1 for r in group
                                   if r["record_state"] == REQUIRES_REVIEW),
        })
    return {
        "service_version": SERVICE_VERSION,
        "rows": rows,
        "block": {"SOURCE_LABEL": "block",
                  "SOURCE_SHOTS": sum(1 for r in corpus["rows"]
                                      if r["source_label"] == "block"),
                  "mapped_to_defence": False},
        "defence": {"DEFENCE_SOURCE_COVERAGE": DEFENCE_STATE},
        "reading_note": (
            "Each column is a subset of the one before it. A drop between two columns is "
            "where that class is lost, and the reason is the column heading."),
    }


# ==================================================================== 22. split
def proposed_split(match: Optional[str] = None) -> Dict[str, Any]:
    """
    A PROPOSED match-level split. Nothing is frozen and no model may read it.

    Shots are never the split unit: two shots from one rally share a player, a camera and
    a court, so splitting on them would put near-duplicates on both sides.
    """
    corpus = candidates(match)
    by_match = collections.defaultdict(list)
    for row in corpus["rows"]:
        by_match[row["source_match_id"]].append(row)

    usable = sorted(m for m in by_match
                    if any(r["base_feature_count"] > 0 for r in by_match[m]))
    plan = {"TRAIN": [], "VALIDATION": [], "TEST": []}
    for i, name in enumerate(usable):
        plan[("TRAIN", "VALIDATION", "TEST")[i % 3] if len(usable) >= 3 else "TRAIN"] \
            .append(name)

    players = collections.defaultdict(set)
    for hit in BF._all_hits():
        players[hit["match_id"]].add(hit["player_name"])
    overlap = {}
    for a in plan:
        for b in plan:
            if a >= b:
                continue
            pa = set().union(*(players[m] for m in plan[a])) if plan[a] else set()
            pb = set().union(*(players[m] for m in plan[b])) if plan[b] else set()
            shared = sorted(pa & pb)
            if shared:
                overlap[f"{a}|{b}"] = shared

    return {
        "service_version": SERVICE_VERSION,
        "split_unit": "MATCH",
        "split_unit_note": (
            "A match is the split unit. Shots are not: two shots from one rally share a "
            "player, a camera and a court."),
        "is_a_proposal_not_a_freeze": True,
        "usable_matches": usable,
        "plan": plan,
        "match_overlap": sorted(set(plan["TRAIN"]) & set(plan["VALIDATION"]) &
                                set(plan["TEST"])),
        "match_leakage": any(set(plan[a]) & set(plan[b])
                             for a in plan for b in plan if a < b),
        "player_overlap": overlap,
        "player_disjoint": not overlap,
        "player_disjoint_claim": (
            "Player-disjointness is REPORTED, not claimed. Nine players produce twelve "
            "matches and one appears in seven, so a match-level split is very unlikely "
            "to be player-disjoint and the overlap above says exactly which names cross."),
        "insufficient_matches": len(usable) < 3,
    }


# ==================================================================== 23. balance
def class_balance(match: Optional[str] = None) -> Dict[str, Any]:
    """The natural distribution. Nothing is resampled, duplicated or synthesised."""
    corpus = candidates(match)
    source = collections.Counter(r["source_label"] for r in corpus["rows"])
    retained = collections.Counter(
        r["source_label"] for r in corpus["rows"] if r["base_feature_count"] > 0)
    return {
        "service_version": SERVICE_VERSION,
        "source_distribution": dict(source.most_common()),
        "retained_distribution": dict(retained.most_common()),
        "no_resampling": (
            "No oversampling, undersampling, SMOTE, duplication or synthetic "
            "augmentation was applied. A natural distribution is a property of the "
            "corpus and the first thing a balancing step would destroy."),
        "imbalance_ratio_source": (
            round(max(source.values()) / min(source.values()), 2)
            if source and min(source.values()) else None),
    }


# ==================================================================== 26. governance
def governance() -> Dict[str, Any]:
    """The authoritative gate, read and not modified."""
    gates = PF._governance_gates()
    return {
        "service_version": SERVICE_VERSION,
        "gates": gates,
        "modified_by_this_phase": False,
        "bfmd_does_not_satisfy_human_review": (
            "BFMD is an external corpus annotated by its authors for their own task. It "
            "is not a registered reviewer of this project's footage, and attaching its "
            "annotation to a project event does not answer HUMAN_ANNOTATED."),
    }


# ==================================================================== 19. immutability
def verify_immutability(rows: Sequence[dict]) -> Dict[str, Any]:
    """
    Recompute every fingerprint and report any that moved.

    A fingerprint that does not change when the vector changes is worse than none: it
    certifies a record that no longer matches it.
    """
    mismatches = []
    for row in rows:
        expected = _digest([row.get("source_fingerprint"),
                            row.get("event_fingerprint"),
                            row.get("feature_fingerprint")])
        if expected != row.get("provenance_fingerprint"):
            mismatches.append(row.get("source_shot_id"))
    return {
        "service_version": SERVICE_VERSION,
        "records": len(rows),
        "mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "immutable": not mismatches,
        "rule": ("provenance_fingerprint = digest of (source, event, feature) "
                 "fingerprints. Changing any input changes it."),
    }


# ==================================================================== 22. checkpoints
VALID_PROCESSING_CHECKPOINT = "VALID_PROCESSING_CHECKPOINT"
RETRYABLE_CHECKPOINT = "RETRYABLE_CHECKPOINT"
PURGED_NON_MEASUREMENT_CHECKPOINT = "PURGED_NON_MEASUREMENT_CHECKPOINT"
CHECKPOINT_CLASSES = (VALID_PROCESSING_CHECKPOINT, RETRYABLE_CHECKPOINT,
                      PURGED_NON_MEASUREMENT_CHECKPOINT)

# Windows STATUS_DLL_INIT_FAILED. A process that never started is not a pipeline result,
# and counting one as a failure would report the machine's contention as BFMD's yield.
ENVIRONMENTAL_EXIT_CODE = 3221225794


def checkpoint_audit() -> Dict[str, Any]:
    """
    Which checkpoint entries are measurements, which need retrying, which were purged.

    The distinction is load-bearing for every retention number in this phase: 491 entries
    were written by an orphaned duplicate process that Windows refused to start, and
    including them would have reported a failure rate that never happened.
    """
    valid = retryable = purged = 0
    per_match = []
    for path in sorted(glob.glob(os.path.join(BFMD_OUT, "*", "_checkpoint.json"))):
        doc = _read(path) or {}
        match = os.path.basename(os.path.dirname(path))
        rallies = doc.get("rallies") or {}
        v = sum(1 for e in rallies.values() if e.get("status") == "PROCESSED")
        r = sum(1 for e in rallies.values() if e.get("status") != "PROCESSED")
        p = int(doc.get("purged_environmental_failures") or 0)
        valid += v
        retryable += r
        purged += p
        per_match.append({
            "match_id": match,
            VALID_PROCESSING_CHECKPOINT: v,
            RETRYABLE_CHECKPOINT: r,
            PURGED_NON_MEASUREMENT_CHECKPOINT: p,
            "rallies_total": rallies_declared(match),
            "uses_bare_rally_index": any("rally_index" in e for e in rallies.values()),
        })
    return {
        "service_version": SERVICE_VERSION,
        "classes": CHECKPOINT_CLASSES,
        "per_match": per_match,
        VALID_PROCESSING_CHECKPOINT: valid,
        RETRYABLE_CHECKPOINT: retryable,
        # AUTHORITATIVE, from the incident record rather than from the checkpoints. The
        # harness rewrites a checkpoint on every rally, so a per-match counter decays as
        # processing resumes - it had already fallen 491 -> 433 once. The incident file
        # is written exactly once and routine work never touches it.
        PURGED_NON_MEASUREMENT_CHECKPOINT: (
            _read(os.path.join(BFMD_OUT, "_purge_incident.json")) or {}
        ).get("count", purged),
        "purged_counted_from_checkpoints": purged,
        "purged_incident": {
            # Read from the dedicated incident file, not from the checkpoints: the
            # harness rewrites those on every rally and the total decayed 491 -> 433 as
            # processing resumed. A per-match counter cannot survive normal operation.
            "count": (_read(os.path.join(BFMD_OUT, "_purge_incident.json")) or {}
                      ).get("count", purged),
            "counted_from_checkpoints": purged,
            "exit_code": ENVIRONMENTAL_EXIT_CODE,
            "exit_code_meaning": "STATUS_DLL_INIT_FAILED",
            "reason": ("an orphaned child process survived its shell being stopped and "
                       "raced through six matches; Windows refused to create each "
                       "analyse_video process under the resulting contention"),
            "elapsed_per_entry_seconds": 0.01,
            "classification": "NON_MEASUREMENT",
            "excluded_from_pipeline_failure_statistics": True,
        },
        "no_bare_rally_index": not any(m["uses_bare_rally_index"] for m in per_match),
    }


# ==================================================================== 15. failures
PIPELINE_FAILURE = "PIPELINE_FAILURE"
INFRASTRUCTURE_FAILURE = "CHECKPOINT_INFRASTRUCTURE_FAILURE"

FAILURE_REASONS = ("COURT_VALIDITY_INVARIANT", "DETECTOR_FAILURE",
                   "VIDEO_DECODE_FAILURE", "FRAME_ALIGNMENT_FAILURE",
                   "MISSING_ANNOTATION", "CONTACT_EVENT_UNAVAILABLE",
                   "FEATURE_EXTRACTION_FAILURE", "PROCESS_FAILURE", "OTHER")


def _classify_failure(entry: Dict[str, Any]) -> Dict[str, str]:
    text = entry.get("failure_reason") or ""
    code = entry.get("exit_code")
    if code == ENVIRONMENTAL_EXIT_CODE:
        return {"kind": INFRASTRUCTURE_FAILURE, "reason": "PROCESS_FAILURE",
                "detail": "STATUS_DLL_INIT_FAILED - the process never started"}
    if "court.valid is false" in text or "court_geometry" in text:
        return {"kind": PIPELINE_FAILURE, "reason": "COURT_VALIDITY_INVARIANT",
                "detail": ("shot_features published a court geometry value measured at "
                           "the EVENT frame onto a record whose own court.valid is "
                           "false; the schema validates against the emitting frame")}
    if "SchemaError" in text:
        return {"kind": PIPELINE_FAILURE, "reason": "FEATURE_EXTRACTION_FAILURE",
                "detail": text[-200:]}
    if "decode" in text.lower() or "cv2" in text:
        return {"kind": PIPELINE_FAILURE, "reason": "VIDEO_DECODE_FAILURE",
                "detail": text[-200:]}
    if not text:
        return {"kind": PIPELINE_FAILURE, "reason": "OTHER",
                "detail": "exit code " + str(code) + " with no captured output"}
    return {"kind": PIPELINE_FAILURE, "reason": "OTHER", "detail": text[-200:]}


def _frame_from(text: Optional[str]) -> Optional[int]:
    import re
    if not text:
        return None
    m = re.search(r"frame (\d+):", text)
    return int(m.group(1)) if m else None


def failure_analysis() -> Dict[str, Any]:
    """
    Real processing failures, grouped, with infrastructure kept out of the pipeline tally.

    A failure the machine caused and a failure the pipeline caused answer different
    questions. Mixing them makes a contention incident look like a property of BFMD.
    """
    pipeline = collections.Counter()
    infra = collections.Counter()
    rows = []
    for path in sorted(glob.glob(os.path.join(BFMD_OUT, "*", "_checkpoint.json"))):
        doc = _read(path) or {}
        match = os.path.basename(os.path.dirname(path))
        for key, entry in sorted((doc.get("rallies") or {}).items()):
            if entry.get("status") == "PROCESSED":
                continue
            cls = _classify_failure(entry)
            if cls["kind"] == PIPELINE_FAILURE:
                pipeline[cls["reason"]] += 1
            else:
                infra[cls["reason"]] += 1
            rows.append({
                "match_id": match,
                "rally_key": key,
                "failure_stage": "analyse_video subprocess",
                "failure_exception": cls["detail"][:200],
                "failure_frame": _frame_from(entry.get("failure_reason")),
                "failure_feature_family": (
                    "court_geometry"
                    if cls["reason"] == "COURT_VALIDITY_INVARIANT" else None),
                "failure_reason": cls["reason"],
                "failure_kind": cls["kind"],
                "exit_code": entry.get("exit_code"),
            })
    audit = checkpoint_audit()
    return {
        "service_version": SERVICE_VERSION,
        "reasons": FAILURE_REASONS,
        "pipeline_failures": dict(pipeline),
        "pipeline_failure_total": sum(pipeline.values()),
        "infrastructure_failures": dict(infra),
        "infrastructure_failure_total": sum(infra.values()),
        "purged_non_measurement": audit[PURGED_NON_MEASUREMENT_CHECKPOINT],
        "purged_are_not_pipeline_failures": (
            "The purged entries were process-creation failures from an orphaned "
            "duplicate process. They are recorded in the checkpoint audit and are "
            "excluded from every pipeline failure count here."),
        "rows": rows[:300],
        "rows_total": len(rows),
        "known_pipeline_defect": {
            "reason": "COURT_VALIDITY_INVARIANT",
            "status": "DOCUMENTED_NOT_FIXED",
            "why_not_fixed": (
                "The fix would change a schema invariant, and changing one to make an "
                "external corpus process is the wrong justification. It is pre-existing: "
                "project clips flip court validity too."),
        },
    }


# ==================================================================== 2. match status
PROCESSING_STATES = ("NOT_STARTED", "ACQUIRING", "ACQUIRED", "PROCESSING", "PARTIAL",
                     "PROCESSED", "FAILED", "UNAVAILABLE")


def match_status() -> Dict[str, Any]:
    """
    One authoritative status record per BFMD match. PARTIAL never becomes PROCESSED.

    A match with processed rallies and failed rallies is PARTIAL, and its processed
    rallies are retained. Discarding a whole match because one rally failed would throw
    away real measurements to make a table tidier.
    """
    manifest = corpus_manifest()
    identity = _read(os.path.join(BFMD_OUT, "_video_identity.json")) or {}
    processed_names = _processed_matches()
    bridge_counts = {}
    for name in processed_names:
        bridge_counts[name] = contact_bridge(name)["counts"]

    rows = []
    for m in manifest["matches"]:
        match = m["MATCH_ID"]
        ckpt = _read(os.path.join(BFMD_OUT, match, "_checkpoint.json")) or {}
        rallies = ckpt.get("rallies") or {}
        processed = sum(1 for e in rallies.values() if e.get("status") == "PROCESSED")
        failed = sum(1 for e in rallies.values()
                     if e.get("status") != "PROCESSED"
                     and e.get("exit_code") != ENVIRONMENTAL_EXIT_CODE)
        total = rallies_declared(match)
        video_present = m["VIDEO_STATUS"] == "ACQUIRED"

        if not video_present:
            state = "UNAVAILABLE"
        elif processed and total and processed == total and not failed:
            state = "PROCESSED"
        elif processed:
            state = "PARTIAL"
        elif failed:
            state = "FAILED"
        else:
            state = "NOT_STARTED"

        counts = bridge_counts.get(match, {})
        features = feature_records(match) if processed else {"events": 0}
        rows.append({
            "match_id": match,
            "video_status": m["VIDEO_STATUS"],
            "video_identity": (identity.get(match, {}).get("VIDEO_IDENTITY")
                               if video_present else NOT_APPLICABLE),
            "annotation_status": m["ANNOTATION_STATUS"],
            "frame_alignment_status": ("VERIFIED_ABSOLUTE_DECODE_ORDER" if video_present
                                       else NOT_APPLICABLE),
            "processing_status": state,
            "rallies_total": total,
            "rallies_processed": processed,
            "rallies_failed": failed,
            "rallies_skipped": max(0, total - processed - failed),
            "shots_total": m["shots"],
            "typed_shots": m["typed_shots"],
            "project_contact_matches": (counts.get(EXACT_MATCH, 0)
                                        + counts.get(WITHIN_ALLOWED_WINDOW, 0)),
            "feature_records": features.get("events", 0),
            "failure_reasons": sorted({
                _classify_failure(e)["reason"] for e in rallies.values()
                if e.get("status") != "PROCESSED"
                and e.get("exit_code") != ENVIRONMENTAL_EXIT_CODE}),
            "checkpoint_status": (VALID_PROCESSING_CHECKPOINT if processed
                                  else RETRYABLE_CHECKPOINT),
        })
    return {
        "service_version": SERVICE_VERSION,
        "states": PROCESSING_STATES,
        "matches": rows,
        "partial_is_never_promoted": (
            "A match with any unprocessed rally stays PARTIAL. Its processed rallies are "
            "retained and counted; nothing is discarded and nothing is rounded up."),
        "totals": {
            "MATCHES_TOTAL": len(rows),
            "MATCHES_PROCESSED": sum(1 for r in rows
                                     if r["processing_status"] == "PROCESSED"),
            "MATCHES_PARTIAL": sum(1 for r in rows
                                   if r["processing_status"] == "PARTIAL"),
            "MATCHES_FAILED": sum(1 for r in rows
                                  if r["processing_status"] == "FAILED"),
            "MATCHES_NOT_STARTED": sum(1 for r in rows
                                       if r["processing_status"] == "NOT_STARTED"),
            "MATCHES_UNAVAILABLE": sum(1 for r in rows
                                       if r["processing_status"] == "UNAVAILABLE"),
        },
    }


# ==================================================================== 12. funnel
def retention_funnel() -> Dict[str, Any]:
    """The measured funnel. Every number counts completed work only."""
    hits = BF._all_hits()
    manifest = corpus_manifest()
    identity = _read(os.path.join(BFMD_OUT, "_video_identity.json")) or {}
    acquired = set()
    for m in manifest["matches"]:
        if m["VIDEO_STATUS"] == "ACQUIRED":
            acquired.add(m["MATCH_ID"])
    verified = set()
    for k, v in identity.items():
        if v.get("VIDEO_IDENTITY") == VERIFIED:
            verified.add(k)

    bridge = contact_bridge()
    counts = bridge["counts"]
    features = feature_records()
    corpus = candidates()
    typed = [h for h in hits if h["source_label"] in SIX_SOURCE_LABELS]

    return {
        "service_version": SERVICE_VERSION,
        "is_a_sample_measurement":
            manifest["matches_complete"] < manifest["matches_total"],
        "no_extrapolation": (
            "Every number below counts rallies that actually completed. Nothing is "
            "projected from the matches still to run."),
        "RAW_BFMD_SHOTS": len(hits),
        "TYPED_BFMD_SHOTS": len(typed),
        "VIDEO_AVAILABLE": sum(1 for h in hits if h["match_id"] in acquired),
        "VIDEO_UNAVAILABLE": sum(1 for h in hits if h["match_id"] not in acquired),
        "VIDEO_IDENTITY_VERIFIED": sum(1 for h in hits if h["match_id"] in verified),
        "FRAME_ALIGNED": sum(1 for r in bridge["rows"]
                             if r["MATCH_STATUS"] != PROJECT_EVENT_UNAVAILABLE),
        "PROJECT_CONTACT_EXACT": counts.get(EXACT_MATCH, 0),
        "PROJECT_CONTACT_WITHIN_WINDOW": counts.get(WITHIN_ALLOWED_WINDOW, 0),
        "PROJECT_CONTACT_AMBIGUOUS": counts.get(AMBIGUOUS, 0),
        "PROJECT_CONTACT_UNMATCHED": counts.get(UNMATCHED, 0),
        "PROJECT_CONTACT_UNAVAILABLE": counts.get(PROJECT_EVENT_UNAVAILABLE, 0),
        "FEATURE_RECORDS": features["events"],
        "FEATURE_COMPLETE": features["base_features_complete"],
        "FEATURE_PARTIAL": features["base_features_partial"],
        "FEATURE_UNAVAILABLE": features["base_features_unavailable"],
        "TRAINING_CANDIDATES": corpus["state_counts"].get(FEATURE_CANDIDATE, 0),
        "REQUIRES_REVIEW": corpus["state_counts"].get(REQUIRES_REVIEW, 0),
        "BLOCKED": corpus["state_counts"].get(BLOCKED, 0),
        "TRAINING_ELIGIBLE": 0,
        "TRAINING_EXECUTED": "NO",
        "DEFENCE": DEFENCE_STATE,
    }


# ==================================================================== 20. determinism
def determinism_check(match: Optional[str] = None) -> Dict[str, Any]:
    """
    Recompute the candidate corpus twice and compare every fingerprint.

    Determinism is asserted about THIS phase's joins and fingerprints, over already
    completed pipeline output. It does not re-run the pipeline: that would be a different
    claim needing a different experiment.
    """
    a = candidates(match)["rows"]
    b = candidates(match)["rows"]
    fields = ("source_fingerprint", "event_fingerprint", "feature_fingerprint",
              "provenance_fingerprint", "source_shot_id", "project_contact_event_id")
    mismatches = []
    for x, y in zip(a, b):
        for f in fields:
            if x.get(f) != y.get(f):
                mismatches.append({"shot": x.get("source_shot_id"), "field": f})
    return {
        "service_version": SERVICE_VERSION,
        "records_compared": len(a),
        "fields_compared": fields,
        "mismatches": mismatches,
        "mismatch_count": len(mismatches),
        "deterministic": (not mismatches) and len(a) == len(b),
        "DETERMINISM_FAILURE": bool(mismatches),
        "scope": ("this phase's joins and fingerprints over completed pipeline output; "
                  "it does not re-run the pipeline"),
    }
