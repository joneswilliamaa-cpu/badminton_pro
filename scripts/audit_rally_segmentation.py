"""
RALLY SEGMENTATION DATASET AND PROVENANCE AUDIT.

Answers two questions before any accuracy claim can be made:

  1. Does rally ground truth exist anywhere in or around this repository?
  2. Which clips contaminate each of this layer's parameters, resolved TRANSITIVELY?

Writes JSON artefacts. Every number quoted in the reports is read back from these files
rather than remembered.

    python scripts/audit_rally_segmentation.py
"""
from __future__ import annotations

import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import rally_segmentation as RS                      # noqa: E402
from src.eval import rally_corpus as RC                                  # noqa: E402

OUT = os.path.join(HERE, "outputs", "rally_segmentation")


def write(name, obj):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2, default=str)
    print(f"  -> {os.path.relpath(p, HERE)}")
    return p


# The pipeline clips whose footage has been through a detector in this repository. Used to
# express what selection history would contaminate, if any parameter had been selected.
EXISTING_PIPELINE_CLIPS = ["night_portrait", "video1_kff", "video21_amateur",
                           "video2_edwin", "video3_usopen", "video4_allindia",
                           "video5_lindan"]


def parameter_provenance() -> dict:
    """
    Where each of this layer's parameters came from.

    NONE was selected against footage. All five calibrated values ship null; the harness
    DECLARES values for measurement and the report says so. The structural caps are
    architectural decisions, not fitted quantities. That makes the contaminating clip set
    empty - which is a real finding, not an omission, and it is the only reason a future
    frozen split could be built from any clip at all.
    """
    params = {
        "start_threshold": {"selection_clips": [], "evidence_class": "NOT_CALIBRATED"},
        "end_gap_seconds": {"selection_clips": [], "evidence_class": "NOT_CALIBRATED"},
        "minimum_duration_seconds": {"selection_clips": [],
                                     "evidence_class": "NOT_CALIBRATED"},
        "minimum_evidence_frames": {"selection_clips": [],
                                    "evidence_class": "NOT_CALIBRATED"},
        "ambiguity_margin": {"selection_clips": [], "evidence_class": "NOT_CALIBRATED"},
        "max_retained_observations": {"selection_clips": [],
                                      "evidence_class": "MEASURED_STRUCTURAL"},
        "max_retained_transitions": {"selection_clips": [],
                                     "evidence_class": "MEASURED_STRUCTURAL"},
        "max_closed_rally_history": {"selection_clips": [],
                                     "evidence_class": "MEASURED_STRUCTURAL"},
        "max_tracked_rally_ids": {"selection_clips": [],
                                  "evidence_class": "MEASURED_STRUCTURAL"},
        "end_on_camera_cut": {"selection_clips": [],
                              "evidence_class": "MEASURED_STRUCTURAL"},
        # The upstream ancestors this layer's evidence rests on. Their own selection
        # history contaminates anything derived from them - which is why the shuttle
        # threshold appears here even though this layer never chose it.
        "shuttle_threshold_0_55": {
            "selection_clips": ["video1_kff", "video2_edwin", "video3_usopen",
                                "video4_allindia", "video5_lindan"],
            "evidence_class": "INHERITED_UPSTREAM"},
        "camera_shot_boundary_detector": {
            "selection_clips": ["video1_kff", "video2_edwin"],
            "evidence_class": "INHERITED_UPSTREAM"},
    }
    # Which parameter inherits from which. `end_gap_seconds` does NOT inherit from the
    # shuttle threshold as a value, but the EVIDENCE it acts on does - a gap is a gap in
    # shuttle detections, so any clip that tuned the detector shapes what a gap looks like.
    inheritance = {
        "start_threshold": "shuttle_threshold_0_55",
        "end_gap_seconds": "shuttle_threshold_0_55",
        "minimum_evidence_frames": "shuttle_threshold_0_55",
        "end_on_camera_cut": "camera_shot_boundary_detector",
    }
    return RC.resolve_parameter_provenance(params, inheritance)


def main() -> int:
    argparse.ArgumentParser().parse_args()

    print("== 1. repository scan for rally ground truth ==")
    scan = RC.scan_for_rally_labels(HERE)
    print(f"  {scan['candidate_count']} candidate file(s) carry a rally/point/scoreboard "
          f"annotation key")
    print(f"  {len(scan['excluded_self_reference'])} self-reference file(s) excluded")
    write("rally_label_scan.json", scan)

    print("== 2. label usability ==")
    usab = RC.label_usability({}, RC.AUTH_NONE, 0, "none")
    for b in usab["blockers"]:
        print(f"  BLOCKER {b['blocker']}: {b['detail'][:92]}")
    write("rally_label_usability.json", usab)

    print("== 3. transitive parameter provenance ==")
    prov = parameter_provenance()
    print(f"  {len(prov['parameters'])} parameters resolved; "
          f"{prov['all_contaminating_clip_count']} contaminating clip(s) in total")
    for name, r in sorted(prov["parameters"].items()):
        if r["contaminating_clip_count"]:
            print(f"    {name:<32} depth {r['chain_depth']}  "
                  f"clips {r['contaminating_clips']}")
    write("rally_parameter_provenance.json", prov)

    print("== 4. split feasibility ==")
    clip_to_session = {c: f"session_{i}" for i, c in enumerate(EXISTING_PIPELINE_CLIPS)}
    feas = RC.split_feasibility(clip_to_session,
                                contaminated_clips=prov["all_contaminating_clips"])
    print(f"  clips {feas['clips']}  sessions {feas['sessions']}  "
          f"clean {len(feas['clean_clips'])}  feasible {feas['feasible']}")
    for b in feas["blockers"]:
        print(f"  BLOCKER {b['blocker']}: {b['detail'][:92]}")
    write("rally_split_feasibility.json", feas)

    print("== 5. split construction ==")
    refusal = RC.build_split_or_refuse(feas, usab)
    print(f"  {refusal['status']} with {refusal['blocker_count']} blocker(s)")
    write("rally_split_refusal.json", refusal)

    print("== 6. evaluation lock ==")
    # Every field that can honestly be filled is filled; the rest stay null and the lock
    # stays INCOMPLETE, which is what makes the frozen set unopenable.
    lock = RC.build_evaluation_lock({
        "model_version": RS.POLICY_VERSION,
        "source_code_digest": RC.digest_file(
            os.path.join(HERE, "src", "components", "rally_segmentation.py")),
        "config_digest": RC.canonical_digest(
            {"note": "shipped configuration - every calibrated value null"}),
        "upstream_dependency_digests": {
            "shuttle_threshold": 0.55,
            "contact_event_segmentation": "DISABLED",
            "player_tracking": "ENABLED",
            "court_detection": "ENABLED",
            "shot_boundary_detection": "ENABLED"},
        "dataset_digest": None,          # no rally dataset exists
        "split_manifest": None,          # refused, see rally_split_refusal.json
        "metric_definitions": RC.METRICS_VERSION,
        "matching_tolerance_seconds": None,   # NOT DECLARED by any authority
        "acceptance_criteria": None,          # NOT APPROVED
        "selection_provenance": prov["all_contaminating_clips"],
        "frozen_access_budget": 1,
    })
    print(f"  lock state {lock['state']}; missing {lock['missing_count']} field(s): "
          f"{lock['missing_fields']}")
    write("rally_evaluation_lock.json", lock)

    print("== 7. frozen access ==")
    led = RC.FrozenAccessLedger(os.path.join(OUT, "rally_frozen_access_log.json"))
    integ = RC.verify_lock(lock, {})
    try:
        led.open_frozen_once("rally_frozen_v1", lock, integ)
        print("  OPENED - this should not happen while the lock is incomplete")
    except RC.FrozenAccessViolation as e:
        print(f"  REFUSED, budget preserved at {led.access_count()}")
        print(f"    {str(e)[:120]}")
    write("rally_frozen_access.json",
          {"access_count": led.access_count(), "budget": led.doc.get("budget"),
           "entries": led.doc.get("entries"),
           "lock_state": lock["state"], "integrity": integ})

    print("== 8. promotion gate ==")
    gate = RC.promotion_decision({
        # The only requirements this build can evidence today.
        "negative_control_behaviour": True,
        "transitive_selection_provenance_audit": True,
    })
    print(f"  {gate['decision']}: {gate['missing_count']} of "
          f"{gate['total_requirements']} requirements missing")
    print(f"  next: {gate['next_required_action']}")
    write("rally_promotion_gate.json", gate)

    print("\nAUDIT COMPLETE - no split written, no tolerance invented, frozen budget "
          "untouched.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
