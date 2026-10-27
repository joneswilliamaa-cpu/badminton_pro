"""
Audit report for the manual annotation effort.

    python scripts/report_manual_annotation.py

Writes reports/manual_annotation_report.{md,json}. Every number is counted from the
annotation log, the candidate intake and the taxonomy config - none is typed in.
"""
from __future__ import annotations

import collections
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import manual_stroke_annotation_service as M  # noqa: E402

REPORTS = os.path.join(ROOT, "reports")


def integrity_checks(all_records, latest):
    """Duplicates, schema violations and taxonomy violations, counted not assumed."""
    classes = M.taxonomy()["classes"]
    required = ["sample_id", "video_id", "video_sha256", "contact_frame", "window_start",
                "window_end", "fps", "player_id", "label", "review_status", "confidence",
                "reviewer_id", "notes", "annotated_at", "taxonomy_version"]

    invalid, taxonomy_violations = [], []
    for r in all_records:
        missing = [k for k in required if k not in r]
        if missing:
            invalid.append({"sample_id": r.get("sample_id"), "missing_fields": missing})
            continue
        status = r.get("review_status")
        label = r.get("label")
        if status == M.APPROVED:
            if label not in classes:
                taxonomy_violations.append(
                    {"sample_id": r.get("sample_id"),
                     "problem": "APPROVED with label=%r which is not canonical" % label})
            if label in M.FORBIDDEN_LABELS:
                taxonomy_violations.append(
                    {"sample_id": r.get("sample_id"),
                     "problem": "forbidden source label %r used as production class" % label})
        elif status in M.REVIEW_STATES:
            if label is not None:
                taxonomy_violations.append(
                    {"sample_id": r.get("sample_id"),
                     "problem": "review state %s carries label=%r" % (status, label)})
        else:
            invalid.append({"sample_id": r.get("sample_id"),
                            "problem": "review_status=%r" % status})
        if r.get("taxonomy_version") != M.TAXONOMY_VERSION:
            taxonomy_violations.append(
                {"sample_id": r.get("sample_id"),
                 "problem": "taxonomy_version=%r" % r.get("taxonomy_version")})
        if r.get("window_start") is not None and r.get("window_end") is not None:
            if r["window_end"] - r["window_start"] != M.WINDOW_FRAMES - 1:
                invalid.append({"sample_id": r.get("sample_id"),
                                "problem": "window spans %s frames, not %s"
                                % (r["window_end"] - r["window_start"] + 1,
                                   M.WINDOW_FRAMES)})

    # A repeated sample_id across REVISIONS is legitimate; two records with the same
    # sample_id AND the same revision is not.
    rev_counts = collections.Counter(
        (r.get("sample_id"), r.get("revision")) for r in all_records)
    duplicate_revisions = [{"sample_id": s, "revision": v, "count": n}
                           for (s, v), n in rev_counts.items() if n > 1]

    return {
        "records_total": len(all_records),
        "records_current": len(latest),
        "superseded_records": len(all_records) - len(latest),
        "invalid_records": invalid,
        "invalid_record_count": len(invalid),
        "taxonomy_violations": taxonomy_violations,
        "taxonomy_violation_count": len(taxonomy_violations),
        "duplicate_sample_id_revisions": duplicate_revisions,
        "duplicate_sample_id_revision_count": len(duplicate_revisions),
        "duplicate_note": (
            "A sample_id appearing more than once across revisions is expected - a "
            "correction appends. Only a repeated (sample_id, revision) pair is a defect."),
    }


def build():
    intake = M.load_candidates()
    prog = M.progress(intake)
    all_records = M.annotations(latest_only=False)
    latest = M.annotations(latest_only=True)
    checks = integrity_checks(all_records, latest)
    export = M.export_production(write=False)
    classes = M.taxonomy()["classes"]

    approved_total = prog["approved"]
    per_class_pct = {
        c: (round(100.0 * prog["per_class"].get(c, 0) / approved_total, 2)
            if approved_total else None) for c in classes}

    doc = {
        "report_version": "manual_annotation_report/1",
        "generated_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).isoformat(),
        "taxonomy_version": M.TAXONOMY_VERSION,
        "taxonomy_version_note": M.TAXONOMY_VERSION_NOTE,
        "taxonomy": classes,
        "review_states": list(M.REVIEW_STATES),
        "review_states_are_not_classes": (
            "UNCERTAIN, NOT_A_STROKE and INSUFFICIENT_EVIDENCE carry label=None and are "
            "excluded from the production manifest by export_production()."),
        "total_candidates": prog["total_candidates"],
        "total_annotated": prog["annotated"],
        "remaining": prog["remaining"],
        "annotations_on_disk": prog["annotations_on_disk"],
        "annotations_outside_current_queue": prog["annotations_outside_current_queue"],
        "approved": prog["approved"],
        "uncertain": prog["uncertain"],
        "not_a_stroke": prog["not_a_stroke"],
        "insufficient_evidence": prog["insufficient_evidence"],
        "count_per_class": {c: prog["per_class"].get(c, 0) for c in classes},
        "percentage_per_class": per_class_pct,
        "count_per_class_display": {
            M.display_name(c): prog["per_class"].get(c, 0) for c in classes},
        "count_per_video": prog["per_video"],
        "count_per_player": prog["per_player"],
        "confidence_distribution": prog["confidence_distribution"],
        "annotation_completion_rate": prog["completion_rate"],
        "annotation_completion_rate_note": prog["completion_rate_note"],
        "integrity": checks,
        "export_preview": export,
        "candidate_intake": prog["intake"],
    }
    return doc


def write_markdown(doc):
    classes = doc["taxonomy"]
    lines = [
        "# Manual annotation report",
        "",
        f"Taxonomy version `{doc['taxonomy_version']}` — nine frozen classes.",
        "",
        "## Progress",
        "",
        "| metric | value |",
        "|---|---|",
        f"| Candidates in queue | **{doc['total_candidates']:,}** |",
        f"| Annotated | **{doc['total_annotated']:,}** |",
        f"| Remaining | **{doc['remaining']:,}** |",
        f"| Annotation records on disk | {doc['annotations_on_disk']:,} |",
        f"| Completion rate | "
        + (f"{doc['annotation_completion_rate'] * 100:.1f}%"
           if doc["annotation_completion_rate"] is not None else "**Unavailable**") + " |",
        "",
    ]
    if doc["annotation_completion_rate"] is None:
        lines += [f"> {doc['annotation_completion_rate_note']}", ""]

    lines += [
        "## Review states",
        "",
        "| state | count | enters production |",
        "|---|---|---|",
        f"| APPROVED | {doc['approved']:,} | yes, if all four export conditions hold |",
        f"| UNCERTAIN | {doc['uncertain']:,} | **no** |",
        f"| NOT_A_STROKE | {doc['not_a_stroke']:,} | **no** |",
        f"| INSUFFICIENT_EVIDENCE | {doc['insufficient_evidence']:,} | **no** |",
        "",
        "## Per class (APPROVED only)",
        "",
        "| class | display | count | share of approved |",
        "|---|---|---|---|",
    ]
    for c in classes:
        n = doc["count_per_class"][c]
        pct = doc["percentage_per_class"][c]
        lines.append(f"| `{c}` | {M.display_name(c)} | {n:,} | "
                     + (f"{pct:.2f}%" if pct is not None else "—") + " |")

    lines += [
        "",
        "## Integrity",
        "",
        "| check | result |",
        "|---|---|",
        f"| annotation records total | {doc['integrity']['records_total']:,} |",
        f"| current revisions | {doc['integrity']['records_current']:,} |",
        f"| superseded revisions retained | {doc['integrity']['superseded_records']:,} |",
        f"| invalid records | **{doc['integrity']['invalid_record_count']}** |",
        f"| taxonomy violations | **{doc['integrity']['taxonomy_violation_count']}** |",
        f"| duplicate (sample_id, revision) | "
        f"**{doc['integrity']['duplicate_sample_id_revision_count']}** |",
        "",
        f"> {doc['integrity']['duplicate_note']}",
        "",
        "## Candidate intake",
        "",
        f"Source read: `{doc['candidate_intake'].get('source')}`",
        "",
        f"- rows read: **{doc['candidate_intake'].get('total_rows'):,}**",
        f"- with a constructible 31-frame window: "
        f"**{doc['candidate_intake'].get('rows_with_window'):,}**",
        f"- **admitted to the queue: {doc['candidate_intake'].get('admitted_count'):,}**",
        f"- refused: {doc['candidate_intake'].get('refused_count'):,}",
        "",
    ]
    reasons = doc["candidate_intake"].get("refusal_reasons") or {}
    if reasons:
        lines += ["| refusal reason | candidates |", "|---|---|"]
        for k, v in sorted(reasons.items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {v:,} |")
        lines.append("")
    if doc["candidate_intake"].get("queue_empty_explanation"):
        lines += [f"> {doc['candidate_intake']['queue_empty_explanation']}", ""]

    ex = doc["export_preview"]
    lines += [
        "## Export preview",
        "",
        f"- would export: **{ex['exported']:,}** rows to "
        f"`data/production/manifest/annotated_production_manifest.jsonl`",
        f"- manifest written: {ex['written']}",
    ]
    if not ex["written"]:
        lines.append(f"- reason: {ex['not_written_reason']}")
    if ex["refusals"]:
        lines += ["", "| export refusal | count |", "|---|---|"]
        for k, v in sorted(ex["refusals"].items(), key=lambda kv: -kv[1]):
            lines.append(f"| `{k}` | {v:,} |")
    lines += ["", f"Review states never exported: "
                  f"{', '.join(ex['review_states_excluded'])}.", ""]
    lines += ["## Taxonomy version", "", f"> {doc['taxonomy_version_note']}", ""]

    os.makedirs(REPORTS, exist_ok=True)
    io.open(os.path.join(REPORTS, "manual_annotation_report.md"), "w",
            encoding="utf-8").write("\n".join(lines) + "\n")


def main():
    doc = build()
    os.makedirs(REPORTS, exist_ok=True)
    io.open(os.path.join(REPORTS, "manual_annotation_report.json"), "w",
            encoding="utf-8").write(json.dumps(doc, ensure_ascii=False, indent=1))
    write_markdown(doc)
    print("candidates: %d | annotated: %d | remaining: %d"
          % (doc["total_candidates"], doc["total_annotated"], doc["remaining"]))
    print("approved: %d | uncertain: %d | not_a_stroke: %d | insufficient: %d"
          % (doc["approved"], doc["uncertain"], doc["not_a_stroke"],
             doc["insufficient_evidence"]))
    print("invalid records: %d | taxonomy violations: %d | duplicate revisions: %d"
          % (doc["integrity"]["invalid_record_count"],
             doc["integrity"]["taxonomy_violation_count"],
             doc["integrity"]["duplicate_sample_id_revision_count"]))
    print("wrote reports/manual_annotation_report.{md,json}")
    return doc


if __name__ == "__main__":
    main()
