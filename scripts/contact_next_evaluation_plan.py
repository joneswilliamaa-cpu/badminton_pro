"""
Write the pre-registered next contact evaluation plan, once (Phase 6).

    python scripts/contact_next_evaluation_plan.py     # outputs/contact_stroke/next_eval/contact_evaluation_plan.v1.json (+ .sha256)

The acceptance block is COPIED from CONTACT_GROUND_TRUTH_FINAL.json (the project's existing
bar), not restated; `src.contact_events.eval_plan.check_acceptance` refuses any plan whose
block differs unless an owner-approved policy change is recorded. Nothing here evaluates
anything: the plan is written before the data it names exists.
"""
from __future__ import annotations

import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from src.contact_events import data_usage as DU                        # noqa: E402
from src.contact_events import eval_plan as EP                         # noqa: E402
from src.contact_events import evaluation as E                         # noqa: E402
from src.contact_events import timebase as TB                          # noqa: E402

CKPT = os.path.join(ROOT, "outputs", "contact_models", "contact_offline_h15_tcn_E_full.pt")
SIDECAR = os.path.splitext(CKPT)[0] + "_event_threshold.json"


def main():
    if os.path.exists(EP.PLAN_PATH):
        print("refused: plan v1 exists; a change is a new version (v2), never an edit")
        return 2
    bar = EP.existing_bar()
    plan = {
        "plan_id": "contact_evaluation_plan", "version": 1,
        "pre_registered_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "status": "PRE_REGISTERED_NOT_RUN",
        "purpose": ("the first evaluation of any CHANGED contact detector, and of the served "
                    "detector as the paired baseline, on new independent human labels"),
        "acceptance": {
            "criteria": bar,
            "source": "CONTACT_GROUND_TRUTH_FINAL.json acceptance_criteria",
            "source_sha256": EP.sha_file(EP.BAR_PATH),
            "change_policy": ("unchanged unless the owner records an approved change in "
                              "config/contact_acceptance_policy_changes.json; none exists"),
            "false_contact_rate_reading": ("as written: the pooled rate must not exceed 2.0 "
                                           "per minute; its clip-level 95 % interval is "
                                           "reported beside it")},
        "matching": {
            "tolerance_ms": E.TOLERANCE_MS,
            "tolerance_note": "5 frames at 30 fps; converted per clip through the clip's "
                              "authoritative timebase, never index / nominal fps",
            "rule": "one-to-one, greedy by smallest |time difference| "
                    "(src/contact/evaluate.match_events on timebase-converted frames)",
            "timebase": TB.TIMEBASE_VERSION,
            "event_kind": TB.RACKET_SHUTTLE_CONTACT,
            "other_kinds_never_matched": [k for k in TB.EVENT_KINDS
                                          if k != TB.RACKET_SHUTTLE_CONTACT]},
        "dataset": {
            "inclusion": [
                "footage with a recorded rights basis and participant consent for this use",
                "labelled under reports/CONTACT_ANNOTATION_PROTOCOL.md (protocol "
                "contact_annotation_protocol/2): two independent annotators + adjudicator",
                "every clip probed with src.contact_events.timebase; labels and perception "
                "share that clip's frame table",
                "scoring regions are annotated EXHAUSTIVE intervals (every contact inside "
                "labelled); positives-only labels score recall only"],
            "exclusion": [
                "any unit in the data-usage registry (DETECTOR_TRAINING, "
                "CONSUMED_FINAL_TEST, DEVELOPMENT): every BFMD singles and doubles match "
                "touched so far and every FineBadminton High Serve window already used",
                "a VFR clip whose annotation tool and perception decode were not both "
                "PTS-indexed (timebase.verify_opencv_seek or exact_frame)",
                "half a detector window at every perceived-span edge"],
            "registry_entries_at_registration": len(DU.entries()),
            "registry_last_entry_sha256": (DU.entries()[-1]["entry_sha256"]
                                           if DU.entries() else None),
            "sample_design_targets": {
                "independent_sources": ">= 8 recording sessions; no source > 20 % of contacts",
                "contacts": ">= 300 adjudicated contacts in FINAL_TEST",
                "doubles_matches": ">= 4",
                "serves": ">= 60, of which High Serve >= 30",
                "occluded_or_partly_visible_contacts": ">= 30",
                "camera_cut_windows": ">= 20",
                "low_resolution_sources_below_720p": ">= 2",
                "shuttle_visibility_strata": "clear / partial / not visible at contact, >= 30 "
                                             "each where the footage allows",
                "note": "design targets for interpretable strata; the acceptance bar's own "
                        "dataset_minimum still applies and is not lowered by these"}},
        "splits": {
            "unit": "whole source video (recording session)",
            "assignment": "seeded hash of the source sha256, fixed at intake BEFORE any "
                          "label or perception exists",
            "CALIBRATION": "threshold / abstention-rule fitting and harness debugging; any "
                           "number of reads",
            "FINAL_TEST": "sealed (hash) at intake; read once by a logged run; a second read "
                          "is refused",
            "calibration_share": 0.4},
        "metrics": {
            "primary": ["event precision (clip-level 95 % interval lower bound)",
                        "event recall (clip-level 95 % interval lower bound)",
                        "false contacts per minute of exhaustive scoring region",
                        "median and p90 absolute timing error (frames at the clip rate, ms)"],
            "secondary": ["recall by stratum: doubles / singles, serve / rally shot, "
                          "occlusion, camera cut, resolution, shuttle visibility at contact",
                          "false contacts by kind (at bounce, at net hit, near a true contact, "
                          "unexplained)", "abstention share and reasons",
                          "per-match precision / recall / false-contact rate"]},
        "intervals": {
            "decision": "match-cluster percentile bootstrap, 10,000 resamples, seed 20261010 "
                        "(src.contact_events.eval_plan.cluster_bootstrap)",
            "reported_beside": "Wilson (proportions) and Garwood exact Poisson (rates), "
                               "which assume independence and are therefore narrower"},
        "scoring_of_uncertainty": {
            "vocabulary": "ANNOTATION_PROTOCOL_CONTACT.md v1 decision labels, extended by "
                          "v2 visibility labels (reports/CONTACT_ANNOTATION_PROTOCOL.md)",
            "UNAVAILABLE (adjudicated: contact moment not visible - occluded, off-frame, cut)": (
                "excluded from every denominator, with a +-tolerance neighbourhood in which "
                "detections are neither TP nor FP"),
            "AMBIGUOUS (adjudicated)": (
                "excluded from precision and recall; a CONFIRMED detection within tolerance "
                "of it is a forced decision on uncertain truth (the bar requires 0); an "
                "abstention there is the correct behaviour"),
            "CONTACT with visibility PARTIAL": "counted; reported as its own stratum",
            "abstained candidate (CANDIDATE_UNRESOLVED)": "not a predicted contact: neither "
                                                          "TP nor FP; its truth counts as "
                                                          "missed; abstention share reported",
            "missing evidence": "never imputed; strata report it"},
        "baseline_comparison": {
            "baseline": "the served detector, unchanged",
            "baseline_checkpoint_sha256": EP.sha_file(CKPT),
            "baseline_event_threshold_sha256": EP.sha_file(SIDECAR),
            "pairing": "same FINAL_TEST clips, same protocol, one run each",
            "improvement_claimed_only_if": ("the paired match-cluster bootstrap interval of "
                                            "the difference excludes 0 AND the changed "
                                            "detector clears the acceptance bar"),
            "consumed_evaluation": ("outputs/contact_stroke/eval/final_results.json is "
                                    "context only; it is never re-read as evidence and "
                                    "nothing is tuned on it")},
        "not_allowed_after_registration": [
            "changing the tolerance, metrics, interval method, exclusions or acceptance",
            "looking at FINAL_TEST before the run", "a second FINAL_TEST run",
            "tuning anything on the consumed evaluation or on FINAL_TEST"]}
    EP.check_acceptance(plan, bar)
    os.makedirs(os.path.dirname(EP.PLAN_PATH), exist_ok=True)
    with open(EP.PLAN_PATH, "w", encoding="utf-8", newline="\n") as fh:
        json.dump(plan, fh, indent=1)
    with open(EP.PLAN_PATH + ".sha256", "w", encoding="utf-8", newline="\n") as fh:
        fh.write(EP.sha_file(EP.PLAN_PATH) + "\n")
    print("written", EP.PLAN_PATH, EP.sha_file(EP.PLAN_PATH)[:16])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
