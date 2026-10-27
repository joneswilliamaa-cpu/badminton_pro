"""
The serve-subtype annotation gate.

Thirteen mandatory checks. Returns DATA_READY_FOR_TRAINING only when every one passes;
otherwise DATA_BLOCKED. There is no third outcome and no partial credit: the gate's job is
to answer whether the missing ground truth now exists and is auditable.

Usage:
    python scripts/run_serve_annotation_gate.py
Writes:
    reports/serve_subtype_distribution.json
    reports/serve_annotation_provenance.json
    reports/serve_annotation_gate.json
Exit:
    0 = DATA_READY_FOR_TRAINING
    1 = DATA_BLOCKED
"""
from __future__ import annotations

import datetime
import hashlib
import io
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from streamlit_app.services import serve_annotation_service as SA   # noqa: E402

PRODUCTION_CLASSES = ("smash", "drop", "clear", "drive", "lift", "net_shot",
                      "high_serve", "flick_serve", "low_serve")
SERVE_SUBTYPES = ("high_serve", "flick_serve", "low_serve")

BLOCKED = "DATA_BLOCKED"
READY = "DATA_READY_FOR_TRAINING"


def _sha256(path):
    digest = hashlib.sha256()
    with io.open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    checks = []

    def check(name, ok, evidence):
        checks.append({"check": name, "status": "PASS" if ok else "BLOCKED",
                       "evidence": evidence})
        print("  %-36s %-8s %s" % (name, checks[-1]["status"], evidence[:78]))

    print("=" * 78)
    print("SERVE SUBTYPE ANNOTATION GATE")
    print("=" * 78)

    # 1 reviewer registry
    registry = SA.registry()
    active = registry.get("active_reviewers") or []
    check("reviewer_registry", registry["reviewer_registry_state"] == "ACTIVE",
          "state=%s, %d active reviewer(s)"
          % (registry["reviewer_registry_state"], len(active)))

    # 2 event count
    candidates = SA.candidates()
    records = SA.load_records()
    check("event_count", len(candidates) == 918 and len(records) == len(candidates),
          "%d candidates, %d review records" % (len(candidates), len(records)))

    # 3 media availability
    eligible = sum(1 for c in candidates
                   if (c.get("media") or {}).get("training_eligibility"))
    check("media_availability", eligible == len(candidates) and bool(candidates),
          "%d of %d candidates media-eligible" % (eligible, len(candidates)))

    # 4 annotation completion
    complete = SA.annotation_complete()
    check("annotation_complete", complete["annotation_complete"],
          "pending=%d, review_blocked=%d, exclusion_policy=%s"
          % (complete["pending"], complete["review_blocked"],
             complete["pending_exclusion_policy"]))

    # 5 allowed labels
    label_ok = True
    detail = "5 canonical labels"
    try:
        SA.validate_allowed_labels(SA.ALLOWED_LABELS)
        for record in records.values():
            if record.get("allowed_labels"):
                SA.validate_allowed_labels(record["allowed_labels"])
    except SA.AnnotationError as error:
        label_ok, detail = False, str(error)[:70]
    check("allowed_labels", label_ok, detail)

    # 6 provenance
    provenance = SA.provenance()
    io.open(os.path.join(ROOT, "reports", "serve_annotation_provenance.json"), "w",
            encoding="utf-8").write(
        json.dumps(provenance, indent=1, ensure_ascii=False, default=str))
    check("provenance", provenance["every_example_traceable"],
          "%d approved, %d fully traceable, %d incomplete"
          % (provenance["approved_examples"], provenance["provenance_complete"],
             provenance["provenance_incomplete"]))

    # 7 audit log
    entries = SA.audit_entries()
    approved = SA.trainable_examples()
    check("audit_log", len(entries) >= len(approved) and (not approved or entries),
          "%d audit entries for %d approved examples" % (len(entries), len(approved)))

    # 8 match coverage
    distribution = SA.distribution()
    match_rows = SA.match_distribution()
    io.open(os.path.join(ROOT, "reports", "serve_subtype_distribution.json"), "w",
            encoding="utf-8").write(json.dumps(
                {"generated_at": datetime.datetime.now(
                    datetime.timezone.utc).isoformat(),
                 "overall": distribution, "by_match": match_rows,
                 "agreement": SA.agreement(),
                 "note": ("train/validation/test distribution is deliberately absent: the "
                          "production split is not rebuilt until approved labels exist")},
                indent=1, ensure_ascii=False, default=str))
    subtype_matches = {
        label: distribution["labels"][label]["matches_represented"]
        for label in SERVE_SUBTYPES}
    check("match_coverage", all(v > 0 for v in subtype_matches.values()),
          "matches per subtype: %s" % subtype_matches)

    # 9 production split integrity
    split = None
    split_path = os.path.join(ROOT, "reports", "stroke_production_split.json")
    if os.path.exists(split_path):
        split = json.load(io.open(split_path, encoding="utf-8"))
    check("production_split_integrity", bool(split) and split.get("overlaps_all_zero"),
          "not rebuilt - requires approved labels" if not split
          else "overlaps_all_zero=%s" % split.get("overlaps_all_zero"))

    # 10 serve subtype coverage in every split
    check("serve_subtype_coverage", False if not split else split.get(
        "serve_subtype_coverage_complete", False),
          "requires an approved-label split; none exists")

    # 11 all nine classes
    check("nine_class_coverage", False if not split else split.get(
        "nine_class_coverage_complete", False),
          "requires an approved-label split; none exists")

    # 12 no invented labels
    invented = set()
    for record in records.values():
        label = record.get("reviewed_label")
        if label and label not in SA.ALLOWED_LABELS:
            invented.add(label)
    check("no_invented_labels", not invented,
          "invented labels: %s" % (sorted(invented) or "none"))

    # 13 no unapproved cross-corpus mappings in use
    mapping_path = os.path.join(ROOT, "reports",
                                "shuttleset22_mapping_candidates.json")
    mappings = json.load(io.open(mapping_path, encoding="utf-8")) \
        if os.path.exists(mapping_path) else {}
    unapproved = [m for m in (mappings.get("candidates") or [])
                  if m.get("status") != "UNAPPROVED"]
    used = [r for r in records.values()
            if str(r.get("source_video") or "").lower().find("shuttleset") >= 0]
    check("no_unapproved_cross_corpus_mappings", not unapproved and not used,
          "%d mapping candidates, all UNAPPROVED; %d shuttleset records in the pool"
          % (len(mappings.get("candidates") or []), len(used)))

    # ---- the legacy checkpoint must be untouched by this task
    legacy = json.load(io.open(os.path.join(
        ROOT, "artifacts", "legacy_stroke_checkpoint_manifest.json"), encoding="utf-8"))
    ckpt = os.path.join(ROOT, legacy["checkpoint_path"])
    unchanged = os.path.exists(ckpt) and _sha256(ckpt) == legacy["checkpoint_sha256"]
    check("legacy_checkpoint_unchanged", unchanged,
          "sha256 %s" % ("matches the manifest" if unchanged else "CHANGED"))

    blocked = [c for c in checks if c["status"] != "PASS"]
    verdict = BLOCKED if blocked else READY

    print()
    print("  checks: %d, passed: %d, blocked: %d"
          % (len(checks), len(checks) - len(blocked), len(blocked)))
    print("  RESULT: %s" % verdict)

    payload = {
        "gate_version": "serve_annotation_gate/1",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "status": verdict,
        "checks": checks,
        "blocked_on": [c["check"] for c in blocked],
        "reviewer_registry_state": registry["reviewer_registry_state"],
        "policy": SA.policy(),
        "status_counts": SA.status_counts(),
        "agreement": SA.agreement(),
    }
    io.open(os.path.join(ROOT, "reports", "serve_annotation_gate.json"), "w",
            encoding="utf-8").write(
        json.dumps(payload, indent=1, ensure_ascii=False, default=str))
    print("  wrote reports/serve_annotation_gate.json")
    return 0 if verdict == READY else 1


if __name__ == "__main__":
    sys.exit(main())
