"""
Exports: JSONL and CSV of the store's events, plus a manifest, written to a NEW folder.

    <export_root>/<export_id>/records.jsonl
    <export_root>/<export_id>/records.csv
    <export_root>/<export_id>/export_manifest.json

NEVER OVERWRITES: the folder is assembled under a temporary name and renamed into place in one
step; an existing folder is refused. Source videos, AI outputs and earlier exports are never
touched.

REPRODUCIBLE: records sorted by video, frame and event id; JSON with sorted keys; a fixed CSV
column order; no export time inside the record files. The same store state gives byte-identical
record files.

TRAINING ELIGIBILITY is computed per record, never asserted. A record is training-eligible only
when EVERY condition holds; the reasons it is not are listed on the record. A training-ready
export is REFUSED unless every exported record is eligible. Today it is always refused: no
approved doubles taxonomy, no approved doubles labelling policy, and no footage cleared for
training exist.
"""
from __future__ import annotations

import csv
import datetime
import hashlib
import io
import json
import os
import shutil
import tempfile
from typing import Any, Dict, List, Optional, Sequence, Tuple

from four_player_annotation import rights as R
from four_player_annotation import schema as SC

EXPORT_SCHEMA = "four_player_stroke_annotation_export/2"
RECORDS_JSONL, RECORDS_CSV, MANIFEST = "records.jsonl", "records.csv", "export_manifest.json"
CSV_COLUMNS = (
    "schema_version", "event_id", "match_id", "rally_number", "rally_id", "video_ref",
    "video_sha256", "fingerprint_method", "contact_frame", "contact_time_s",
    "contact_time_source", "contact_interval", "hitter", "hitter_track_id_at_contact",
    "hitter_confirmed_by", "hitter_uncertainty", "team", "stroke_label", "stroke_status",
    "stroke_confirmed_by", "stroke_uncertainty", "taxonomy_id", "taxonomy_version",
    "taxonomy_status", "guidance_version", "contact_visibility",
    "contact_quality", "status", "origin", "source_refs", "ai_suggestions_shown",
    "annotator_id", "annotator_notes", "reviewer_id", "review_status", "reviewer_notes",
    "near_duplicate_of", "synthetic", "created_at", "modified_at", "record_class",
    "training_eligible", "training_ineligible_reasons")
JSON_COLUMNS = ("contact_interval", "source_refs", "training_ineligible_reasons",
                "hitter_uncertainty", "stroke_uncertainty")
# Not in the policy yet: a reference to an approved doubles labelling policy. None exists; the
# reason is therefore always present. Changing this needs an owner decision and a code review,
# never a configuration edit.
NO_POLICY = "NO_APPROVED_DOUBLES_LABELLING_POLICY"
PRACTICE_PREFIX = "practice_export"
PURPOSE_PRACTICE = "SYNTHETIC_DEMO_PRACTICE_ONLY_NOT_ANNOTATION_OR_TRAINING_DATA"
PURPOSE_ANNOTATION = "HUMAN_ANNOTATION_RECORDS"


class ExportRefused(PermissionError):
    pass


def record_class(rec: Dict[str, Any]) -> str:
    """The five classes an export distinguishes."""
    return {SC.DRAFT: "DRAFT", SC.PENDING: "PENDING", SC.NEEDS_REVIEW: "PENDING",
            SC.VERIFIED: "VERIFIED", SC.REJECTED: "REJECTED"}[rec["status"]]


# The separate outputs of one export (2026-10-25). Each record is in exactly one partition;
# TRAINING_FILE is a further view holding only records that pass EVERY eligibility check, and it
# is written only when at least one does (today none can: NO_POLICY is always a reason).
AI_UNREVIEWED, REVIEW_PENDING, ADJUDICATED, EXCLUDED = (
    "AI_PROPOSAL_UNREVIEWED", "HUMAN_REVIEW_PENDING", "ADJUDICATED", "EXCLUDED_OR_UNRESOLVED")
PARTITION_FILES = {AI_UNREVIEWED: "ai_proposals_unreviewed.jsonl",
                   REVIEW_PENDING: "human_review_pending.jsonl",
                   ADJUDICATED: "adjudicated.jsonl",
                   EXCLUDED: "excluded_or_unresolved.jsonl"}
TRAINING_FILE = "training_eligible.jsonl"


def partition(rec: Dict[str, Any]) -> str:
    """Which output a record belongs to:
    - AI_PROPOSAL_UNREVIEWED: an AI contact proposal nobody has acted on (a DRAFT whose hitter and
      stroke are both still unresolved; confirming happens only on submit, which leaves DRAFT);
    - HUMAN_REVIEW_PENDING: submitted by an annotator, awaiting review;
    - ADJUDICATED: approved in review (VERIFIED);
    - EXCLUDED_OR_UNRESOLVED: rejected, returned for review, or an unfinished draft."""
    st = rec["status"]
    if st == SC.VERIFIED:
        return ADJUDICATED
    if st == SC.PENDING:
        return REVIEW_PENDING
    if st == SC.DRAFT and rec.get("origin") == SC.AI_PROPOSED and \
            rec.get("hitter") == SC.HITTER_UNRESOLVED and \
            rec.get("stroke_status") == SC.UNRESOLVED:
        return AI_UNREVIEWED
    return EXCLUDED


def eligibility(rec: Dict[str, Any], taxonomy: Dict[str, Any], training_gate: Dict[str, Any]
                ) -> List[str]:
    """Every reason this record may not be used as training data (empty = eligible)."""
    out = []
    if rec["synthetic"]:
        out.append("SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA")
    if rec["status"] != SC.VERIFIED:
        out.append("NOT_VERIFIED:%s" % rec["status"])
    if rec["hitter"] not in SC.SLOTS:
        out.append("HITTER_NOT_IDENTIFIED:%s" % rec["hitter"])
    if rec["stroke_status"] != SC.LABELLED:
        out.append("STROKE_NOT_LABELLED:%s" % rec["stroke_status"])
    su = rec.get("stroke_uncertainty")
    if su and su.get("reason") in SC.TAXONOMY_REVIEW_REASONS:
        out.append("TAXONOMY_REVIEW_PENDING:%s" % su["reason"])
    if taxonomy["status"] != "APPROVED" or rec.get("taxonomy_status") != "APPROVED":
        out.append("TAXONOMY_NOT_APPROVED")
    if rec.get("taxonomy_id") != taxonomy["id"] or rec.get("taxonomy_version") != \
            taxonomy["version"]:
        out.append("LABELLED_UNDER_A_DIFFERENT_TAXONOMY_VERSION")
    if training_gate.get("verdict") != R.PASS:
        out.append("FOOTAGE_NOT_CLEARED_FOR_TRAINING")
    if rec["ai_suggestions_shown"]:
        out.append("AI_SUGGESTIONS_WERE_VISIBLE_WHILE_LABELLING")
    out += reference_reasons(rec)
    out.append(NO_POLICY)
    return out


def reference_reasons(rec: Dict[str, Any]) -> List[str]:
    """A dataset reference's restrictions travel with anything derived from it, and no mechanism
    clears a reference source for training. Decided by the origin OR any reference source, so a
    record that lost either still cannot pass as training data."""
    refs = SC.reference_refs(rec)
    if rec.get("origin") != SC.REFERENCE_SUGGESTED and not refs:
        return []
    sources = sorted({str(s["source"])[len(SC.REFERENCE_SOURCE_PREFIX):] or "UNKNOWN"
                      for s in refs}) or ["UNKNOWN"]
    return ["REFERENCE_SOURCE_NOT_CLEARED_FOR_TRAINING:%s" % s for s in sources]


def _team(team_map: Optional[Dict[str, List[str]]], slot: str) -> Optional[str]:
    for t, slots in (team_map or {}).items():
        if slot in slots:
            return t
    return None


def build_rows(store, taxonomy: Dict[str, Any], gate: R.RightsGate,
               video_paths: Optional[Dict[str, str]] = None) -> Tuple[List[Dict[str, Any]],
                                                                        Dict[str, Any]]:
    """Every non-deleted event, validated, with its class and eligibility."""
    rows, bad, gates = [], [], {}
    for rec in store.events():
        rec = {k: v for k, v in rec.items() if k != "_revision"}
        problems = SC.validate_event(rec, taxonomy if rec["taxonomy_id"] == taxonomy["id"]
                                     else None)
        if problems:
            bad.append((rec.get("event_id"), problems))
            continue
        sha = rec["video_sha256"]
        if sha not in gates:
            gates[sha] = gate.check(sha, (video_paths or {}).get(sha), R.TRAINING_USES)
        team_map = (store.setting(sha, "team_map") or {}).get("value")
        reasons = eligibility(rec, taxonomy, gates[sha])
        row = dict(rec)
        row.pop("deleted", None)
        row["team"] = _team(team_map, rec["hitter"]) if rec["hitter"] in SC.SLOTS else None
        row["record_class"] = record_class(rec)
        row["training_eligible"] = not reasons
        row["training_ineligible_reasons"] = reasons
        rows.append(row)
    if bad:
        raise ExportRefused("records fail validation and were not exported: %s" % bad[:5])
    rows.sort(key=lambda r: (r["video_sha256"], r["contact_frame"], r["event_id"]))
    return rows, {sha: {"verdict": g["verdict"], "reasons": g["reasons"]}
                  for sha, g in sorted(gates.items())}


def _jsonl(rows: Sequence[Dict[str, Any]]) -> bytes:
    return "".join(json.dumps(r, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
                   + "\n" for r in rows).encode("utf-8")


def _csv(rows: Sequence[Dict[str, Any]]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in rows:
        w.writerow([json.dumps(r.get(c), sort_keys=True, ensure_ascii=False)
                    if c in JSON_COLUMNS else
                    ("" if r.get(c) is None else
                     ("true" if r.get(c) is True else "false" if r.get(c) is False
                      else r.get(c))) for c in CSV_COLUMNS])
    return buf.getvalue().encode("utf-8")


def export(store, taxonomy: Dict[str, Any], gate: R.RightsGate, export_root: str, *,
           actor: str, training_ready: bool = False,
           video_paths: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    rows, gates = build_rows(store, taxonomy, gate, video_paths)
    if not rows:
        # an empty export would read as a dataset that exists; nothing is written
        raise ExportRefused("NOTHING_TO_EXPORT: the store has no records")
    if training_ready:
        reasons = sorted({x for r in rows for x in r["training_ineligible_reasons"]})
        if reasons:
            raise ExportRefused("TRAINING_READY_EXPORT_REFUSED: %d of %d records are "
                                "ineligible: %s" % (
                                    sum(1 for r in rows if not r["training_eligible"]),
                                    len(rows), ", ".join(reasons)))
    jl, cv = _jsonl(rows), _csv(rows)
    parts = {name: _jsonl([r for r in rows if partition(r) == p])
             for p, name in PARTITION_FILES.items()}
    eligible = [r for r in rows if r["training_eligible"]]
    if eligible:
        parts[TRAINING_FILE] = _jsonl(eligible)
    content = hashlib.sha256(jl + cv).hexdigest()
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    synthetic = store.mode == "SYNTHETIC"
    # a practice export is named as one, so it cannot be mistaken for annotation data on disk
    export_id = "%s_%s_%s" % (PRACTICE_PREFIX if synthetic else "export", stamp, content[:10])
    final = os.path.join(export_root, export_id)
    if os.path.exists(final):
        raise ExportRefused("EXPORT_FOLDER_EXISTS: %s" % export_id)
    os.makedirs(export_root, exist_ok=True)
    manifest = {
        "schema": EXPORT_SCHEMA, "record_schema": SC.SCHEMA_VERSION, "export_id": export_id,
        "exported_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "exported_by": actor, "store_mode": store.mode,
        "synthetic": synthetic,
        "purpose": PURPOSE_PRACTICE if synthetic else PURPOSE_ANNOTATION,
        "taxonomy": {"id": taxonomy["id"], "version": taxonomy["version"],
                     "status": taxonomy["status"], "sha256": taxonomy.get("sha256"),
                     "not_approved_because": taxonomy.get("not_approved_because")},
        "training_ready_requested": bool(training_ready),
        "training_ready": bool(rows) and all(r["training_eligible"] for r in rows),
        "counts": {
            "records": len(rows),
            "by_class": {c: sum(1 for r in rows if r["record_class"] == c)
                         for c in ("DRAFT", "PENDING", "VERIFIED", "REJECTED")},
            "training_eligible": sum(1 for r in rows if r["training_eligible"]),
            "by_partition": {p: sum(1 for r in rows if partition(r) == p)
                             for p in PARTITION_FILES}},
        "partitions": {"files": dict(PARTITION_FILES),
                       "training_eligible_file": TRAINING_FILE if eligible else None,
                       "note": ("every record is in exactly one partition file; the training "
                                "file is written only for records passing every check")},
        "footage_training_gate": gates,
        "files": {RECORDS_JSONL: {"sha256": hashlib.sha256(jl).hexdigest(), "bytes": len(jl)},
                  RECORDS_CSV: {"sha256": hashlib.sha256(cv).hexdigest(), "bytes": len(cv)},
                  **{n: {"sha256": hashlib.sha256(b).hexdigest(), "bytes": len(b)}
                     for n, b in parts.items()}},
        "note": ("Human-reviewed annotation records. Not evidence of any model's accuracy, and "
                 "not a training dataset unless training_ready is true."),
    }
    tmp = tempfile.mkdtemp(prefix=".tmp_export_", dir=export_root)
    try:
        for name, data in ((RECORDS_JSONL, jl), (RECORDS_CSV, cv), *parts.items(),
                           (MANIFEST, json.dumps(manifest, indent=1, sort_keys=True)
                            .encode("utf-8"))):
            with open(os.path.join(tmp, name), "wb") as fh:
                fh.write(data)
        os.rename(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    store.note(actor, "EXPORT", manifest["exported_at"],
               {"export_id": export_id, "records": len(rows),
                "training_ready": manifest["training_ready"],
                "files": manifest["files"]})
    return {"dir": final, "export_id": export_id, "manifest": manifest}


def load(export_dir: str, taxonomy: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Read an export back and check it: file hashes, record validity, JSONL = CSV."""
    with open(os.path.join(export_dir, MANIFEST), encoding="utf-8") as fh:
        manifest = json.load(fh)
    problems = []
    raw = {}
    for name in (RECORDS_JSONL, RECORDS_CSV):
        with open(os.path.join(export_dir, name), "rb") as fh:
            raw[name] = fh.read()
        if hashlib.sha256(raw[name]).hexdigest() != manifest["files"][name]["sha256"]:
            problems.append("HASH_MISMATCH:%s" % name)
    jl = [json.loads(l) for l in raw[RECORDS_JSONL].decode("utf-8").splitlines() if l.strip()]
    rows = list(csv.DictReader(io.StringIO(raw[RECORDS_CSV].decode("utf-8"))))
    if len(jl) != len(rows):
        problems.append("ROW_COUNT_DIFFERS")
    for j, c in zip(jl, rows):
        base = {k: v for k, v in j.items() if k not in ("team", "record_class",
                                                        "training_eligible",
                                                        "training_ineligible_reasons")}
        base["deleted"] = False
        bad = SC.validate_event(base, taxonomy if taxonomy and
                                base.get("taxonomy_id") == taxonomy["id"] else None)
        if bad:
            problems.append("INVALID:%s:%s" % (j.get("event_id"), bad))
        if parse_csv_row(c) != {k: j.get(k) for k in CSV_COLUMNS}:
            problems.append("CSV_DIFFERS_FROM_JSONL:%s" % j.get("event_id"))
        if j["training_eligible"] != (not j["training_ineligible_reasons"]):
            problems.append("ELIGIBILITY_INCONSISTENT:%s" % j.get("event_id"))
        # re-derived here, never taken from the file: synthetic and reference-derived records
        # are never training data, whatever an export (or an edit to one) says
        never = (["SYNTHETIC"] if j.get("synthetic") is not False else []) + \
            (["REFERENCE_DERIVED"] if reference_reasons(j) else [])
        if never and (j.get("training_eligible") is not False or not set(
                j.get("training_ineligible_reasons") or []) >= set(
                    (["SYNTHETIC_DATA_IS_NEVER_TRAINING_DATA"] if "SYNTHETIC" in never else [])
                    + reference_reasons(j))):
            problems.append("NEVER_TRAINING_DATA_BUT_NOT_MARKED:%s:%s" % (
                "+".join(never), j.get("event_id")))
    # the partition files (exports from 2026-10-25 on): each must hold exactly the records the
    # partition rule assigns it, re-derived here from records.jsonl, never taken from the file
    parts = manifest.get("partitions")
    if parts is not None:
        expected = {name: [r for r in jl if partition(r) == p]
                    for p, name in parts.get("files", {}).items()}
        if parts.get("files") != PARTITION_FILES:
            problems.append("PARTITION_FILES_DIFFER")
        eligible = [r for r in jl if r.get("training_eligible") is True and
                    not r.get("training_ineligible_reasons")]
        if eligible:
            expected[TRAINING_FILE] = eligible
        if parts.get("training_eligible_file") != (TRAINING_FILE if eligible else None):
            problems.append("TRAINING_FILE_DECLARATION_WRONG")
        if not eligible and os.path.exists(os.path.join(export_dir, TRAINING_FILE)):
            problems.append("TRAINING_FILE_PRESENT_WITHOUT_ELIGIBLE_RECORDS")
        for name, want in expected.items():
            p = os.path.join(export_dir, name)
            if not os.path.isfile(p) or name not in manifest["files"]:
                problems.append("PARTITION_FILE_MISSING:%s" % name)
                continue
            data = open(p, "rb").read()
            if hashlib.sha256(data).hexdigest() != manifest["files"][name]["sha256"]:
                problems.append("HASH_MISMATCH:%s" % name)
            got = [json.loads(l) for l in data.decode("utf-8").splitlines() if l.strip()]
            if got != want:
                problems.append("PARTITION_CONTENT_WRONG:%s" % name)
    return {"manifest": manifest, "records": jl, "csv_rows": rows, "problems": problems}


_INT_COLUMNS = ("rally_number", "contact_frame", "hitter_track_id_at_contact")
_FLOAT_COLUMNS = ("contact_time_s",)
_BOOL_COLUMNS = ("ai_suggestions_shown", "synthetic", "training_eligible")
_TEXT_COLUMNS = ("annotator_notes", "reviewer_notes")       # may be empty, never null


def parse_csv_row(row: Dict[str, str]) -> Dict[str, Any]:
    """One CSV row back to typed values (the inverse of `_csv`)."""
    out: Dict[str, Any] = {}
    for c in CSV_COLUMNS:
        v = row.get(c, "")
        if c in JSON_COLUMNS:
            out[c] = json.loads(v)
        elif v == "":
            out[c] = "" if c in _TEXT_COLUMNS else None
        elif c in _INT_COLUMNS:
            out[c] = int(v)
        elif c in _FLOAT_COLUMNS:
            out[c] = float(v)
        elif c in _BOOL_COLUMNS:
            out[c] = v == "true"
        else:
            out[c] = v
    return out
