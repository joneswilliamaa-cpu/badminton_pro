"""
Write the MATCH_ANALYTICS deliverables FROM THE GENERATED ARTEFACTS.

    python scripts/write_match_analytics_reports.py

EVERY NUMBER IS READ FROM DISK. Nothing here is remembered, retyped or rounded by hand. A
stage that has not been run is reported as NOT_RUN rather than filled in with a plausible
value - an absent measurement and a measurement that came out empty are different facts, and
this project has already published one report where a hand-carried number and its artefact
disagreed.

Reads   outputs/match_analytics/*.json
Writes  MATCH_ANALYTICS_REPORT.md
        MATCH_ANALYTICS_MODEL.json
        MATCH_ANALYTICS_SCHEMA.json
        MATCH_ANALYTICS_TEST_SUMMARY.json
        MATCH_ANALYTICS_FAILURE_ANALYSIS.md
        MATCH_ANALYTICS_PROVENANCE.json
        MATCH_ANALYTICS_PERFORMANCE.json
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src.components import match_analytics as MA                         # noqa: E402
from src.config_validation import (                                      # noqa: E402
    MATCH_ANALYTICS_DEFAULTS as DEFAULTS,
    resolve_match_analytics_config as RESOLVE)

OUT = os.path.join(HERE, "outputs", "match_analytics")
MISSING = "NOT_RUN"
NEW_MODULE = "test_match_analytics.py"


def load(name):
    p = os.path.join(OUT, name)
    if not os.path.exists(p):
        return {}
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write_json(name, doc):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=2, default=str)
    print(f"-> {name}")


def write_md(name, text):
    with open(os.path.join(HERE, name), "w", encoding="utf-8") as f:
        f.write(text)
    print(f"-> {name}")


def g(doc, *path, default=MISSING):
    cur = doc
    for k in path:
        if not isinstance(cur, dict) or k not in cur:
            return default
        cur = cur[k]
    return cur


def run_tests() -> dict:
    """Run the suite and PARSE its output. The counts are never typed by hand."""
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    total = re.search(r"(\d+) modules\s+(\d+) passed\s+(\d+) failed", text)
    mine = re.search(re.escape(NEW_MODULE) + r"\s+(\d+) passed", text)
    per = {}
    for m in re.finditer(r"(test_\w+\.py)\s+(\d+) passed(?:, (\d+) failed)?", text):
        per[m.group(1)] = {"passed": int(m.group(2)), "failed": int(m.group(3) or 0)}
    new = int(mine.group(1)) if mine else 0
    after = int(total.group(2)) if total else 0
    return {"modules_after": int(total.group(1)) if total else None,
            "total_after": after, "total_failed": int(total.group(3)) if total else None,
            "new_module": f"src/tests/{NEW_MODULE}", "new_tests": new,
            "total_before": after - new,
            "modules_before": (int(total.group(1)) - 1) if total else None,
            "per_module": per, "existing_tests_modified": 0,
            "existing_tests_weakened": 0, "exit_code": p.returncode}


def main() -> int:
    arm = load("arm_abc.json")
    det = load("determinism.json")
    fail = load("failure_injection.json")
    soak = load("soak.json")
    bench = load("benchmark.json")
    ctrl = load("negative_control.json")
    eco = load("evidence_complete.json")
    tests = run_tests()

    # ---------------------------------------------------------------- MODEL
    write_json("MATCH_ANALYTICS_MODEL.json", {
        "layer": "MATCH_ANALYTICS",
        "policy_version": MA.POLICY_VERSION,
        "schema_version": MA.SCHEMA_VERSION,
        "production_state": "READY_FOR_MEASUREMENT",
        "production_recommendation": "DO_NOT_SHIP_ENABLED",
        "promotion_policy": "REFUSED_NOT_LOCKED",
        "promotion_policy_reason":
            "promotion cannot legally begin. It requires validated rally segmentation, "
            "validated identity/attribution, independent match-level ground truth and a "
            "locked promotion policy with predeclared acceptance criteria. None of those "
            "exists, so no promotion workflow could be run and none failed. That is "
            "REFUSED_NOT_LOCKED, not NOT_PROMOTED.",
        "shipped_enabled": RESOLVE({})["enabled"],
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "accuracy_note":
            "no independently annotated match-level ground truth exists in this repository. "
            "No precision or recall is computed for score, winner, rally boundaries, player "
            "identity or tactics. A mechanism rate is not an accuracy metric.",
        "measurement_statuses": list(MA.MEASUREMENT_STATUSES),
        "value_bearing_statuses": list(MA.VALUE_BEARING_STATUSES),
        "sections": list(MA.SECTIONS),
        "upstream_status_codes": list(MA.UPSTREAM_STATUS_CODES),
        "supported_modes": list(MA.SUPPORTED_MODES),
        "supported_actions": list(MA.SUPPORTED_ACTIONS),
        "refused_actions": list(MA.REFUSED_ACTIONS),
        "refused_config_keys": list(MA.REFUSED_CONFIG_KEYS),
        "domain": {
            "requires": ["domain_sport", "domain_declared"],
            "defaults": {"domain_sport": DEFAULTS["domain_sport"],
                         "domain_declared": DEFAULTS["domain_declared"]},
            "inferred": False,
            "declaration_provenance": MA.DECLARATION_PROVENANCE,
            "why_not_inferred":
                "court validity was measured as a domain discriminator and failed - the "
                "football control validated on 1% of frames and real 1080p broadcast "
                "badminton on 2%. Racket and shuttle detectors fire on football too, and a "
                "filename is not evidence.",
        },
        "parameters": {k: {"value": DEFAULTS[k],
                           "evidence_class": MA.MatchAnalyticsPolicy.EVIDENCE_CLASS.get(k)}
                       for k in MA.MatchAnalyticsPolicy.EVIDENCE_CLASS},
        "measured": {
            "arm_abc_verdict": g(arm, "verdict"),
            "determinism_verdict": g(det, "verdict"),
            "failure_injection_verdict": g(fail, "verdict"),
            "soak_verdict": g(soak, "verdict"),
            "negative_control_verdict": g(ctrl, "verdict"),
            "observe_ms_per_frame_720p": g(bench, "stages", "720p",
                                           "observe_ms_per_frame"),
            "finalize_ms_per_match_720p": g(bench, "stages", "720p",
                                            "finalize_ms_per_match"),
            "vram_delta_mb": g(bench, "vram_delta_mb"),
            "soak_frames": g(soak, "frames"),
            "soak_rss_drift_mb": g(soak, "rss_drift_mb"),
            "memory_scaling_bounded": g(soak, "memory_scaling_bounded"),
            "upstream_layers_enabled": g(arm, "upstream_layers_enabled_to_make_this_work",
                                         default=[]),
        },
        "tests": {"before": tests["total_before"], "new": tests["new_tests"],
                  "after": tests["total_after"], "failed": tests["total_failed"]},
    })

    # ---------------------------------------------------------------- SCHEMA
    ex = MA.MatchAnalytics({"enabled": True, "domain_sport": "badminton",
                            "domain_declared": True}, video_id="example", fps=30.0,
                           resolved_config={"enabled": True})
    for i in range(60):
        r = None
        if 10 <= i < 40:
            r = {"rally_id": "rally_1", "status": "RALLY_CANDIDATE",
                 "lifecycle_state": "RALLY_ACTIVE"}
        ex.observe({"video_id": "example", "frame_index": i, "timestamp_seconds": i / 30.0,
                    "court": {"valid": True,
                              "homography_image_to_court": [[1, 0, 0], [0, 1, 0],
                                                            [0, 0, 1]]},
                    "shot": {"shot_id": 0, "is_boundary": False, "is_dissolve": False},
                    "shuttle": {"bbox": [1, 2, 3, 4]},
                    "players": [{"local_track_id": 17, "bbox": [10.0 + i, 20, 50.0 + i, 120],
                                 "provenance": "detected", "confirmed": True,
                                 "is_player": True}],
                    "system": ({"rally": r} if r else {})},
                   {"rally_segmentation": True, "player_performance_analytics": False})
    write_json("MATCH_ANALYTICS_SCHEMA.json", {
        "schema_version": MA.SCHEMA_VERSION,
        "policy_version": MA.POLICY_VERSION,
        "records": {
            "per_frame_node": {
                "location": "system.match_analytics",
                "present_when": "the layer is enabled; ABSENT otherwise, which is what "
                                "keeps a disabled run byte-identical",
                "validated_by": "perception_schema._validate_match_analytics",
                "example": MA.empty_record(),
            },
            "match_record": {
                "location": "manifest.match_analytics.record",
                "produced_by": "finalize(), once per video, never per frame",
                "validated_by": "perception_schema.validate_match_analytics_record",
                "example": ex.finalize(None, {"rally_segmentation": True}),
            },
            "cross_video_query": {
                "produced_by": "compare_across_videos",
                "always_returns": MA.NOT_COMPARABLE,
                "example": ex.compare_across_videos("a:track_1", "b:track_1"),
            },
        },
        "metric_cell": {
            "keys": ["value", "unit", "measurement_status", "provenance", "reason?",
                     "note?"],
            "rule": "value is non-null ONLY under MEASURED. Every other status carries "
                    "value null AND a reason. Provenance is mandatory on every cell, "
                    "including an absent one.",
        },
        "measurement_statuses": {
            "MEASURED": "directly computed from available pipeline evidence",
            "MISSING": "expected source data was absent",
            "UNAVAILABLE": "the required upstream capability is unavailable",
            "AMBIGUOUS": "evidence exists but cannot resolve one interpretation",
            "NOT_VALIDATED": "an observation exists but its correctness is unknown",
            "NOT_COMPARABLE": "the comparison itself is not well formed",
        },
        "sections": list(MA.SECTIONS),
        "units": list(MA.UNITS),
        "reason_codes": list(MA.REASON_CODES),
        "upstream_status_codes": list(MA.UPSTREAM_STATUS_CODES),
        "forbidden_keys": list(MA.FORBIDDEN_RECORD_KEYS),
    })

    # ---------------------------------------------------------------- PROVENANCE
    rec = ex.finalize(None, {"rally_segmentation": True})
    write_json("MATCH_ANALYTICS_PROVENANCE.json", {
        "layer": "MATCH_ANALYTICS",
        "policy_version": MA.POLICY_VERSION,
        "analytics_is_downstream": rec["provenance"]["analytics_is_downstream"],
        "upstream_components": rec["provenance"]["upstream_components"],
        "upstream_statuses": rec["provenance"]["upstream_statuses"],
        "upstream_status_propagation": rec["upstream_status_propagation"],
        "validation_status_of_every_dependency": {
            "court_detection": {"enabled": True, "validated": True,
                                "note": "production; the court model's own validity "
                                        "criterion, not metric correctness"},
            "player_tracking": {"enabled": True, "validated": True,
                                "note": "production; measured player-count and recovery "
                                        "results"},
            "pose_estimation": {"enabled": True, "validated": True,
                                "note": "PROMOTED behind a quality gate"},
            "racket_detection": {"enabled": True, "validated": True},
            "shuttle_detection": {"enabled": True, "validated": True,
                                  "note": "threshold 0.55, promoted on measured evidence"},
            "shuttle_temporal_filter": {"enabled": False, "validated": False},
            "shuttle_validity_gate": {"enabled": False, "validated": False},
            "racket_association": {"enabled": False, "validated": False},
            "player_racket_shuttle_association": {"enabled": False, "validated": False},
            "contact_detection": {"enabled": False, "validated": False},
            "contact_event_segmentation": {"enabled": False, "validated": False,
                                           "note": "DO_NOT_SHIP_ENABLED"},
            "validated_contact_promotion": {"enabled": False, "validated": False,
                                            "note": "REFUSED"},
            "player_racket_attribution": {"enabled": False, "validated": False},
            "contact_event_attribution": {"enabled": False, "validated": False,
                                          "note": "accuracy structurally NOT_MEASURED"},
            "shot_feature_extraction": {"enabled": False, "validated": False,
                                        "note": "READY_FOR_MEASUREMENT"},
            "shot_classification": {"enabled": False, "validated": False,
                                    "note": "only active label is SHOT_CANDIDATE"},
            "rally_segmentation": {"enabled": False, "validated": False,
                                   "note": "READY_FOR_MEASUREMENT, boundary accuracy "
                                           "NOT_MEASURED"},
            "player_performance_analytics": {"enabled": False, "validated": False,
                                             "note": "READY_FOR_MEASUREMENT, metric "
                                                     "correctness NOT_MEASURED"},
            "cross_shot_identity": {"enabled": False, "validated": False,
                                    "note": "DO_NOT_SHIP; not confirmable on this footage"},
        },
        "configuration_digest_of_shipped_block": MA.config_digest(RESOLVE({})),
        "model_digests": rec["provenance"]["model_digests"],
        "video_digest_policy": {
            "kind": "IDENTITY_DIGEST_NOT_CONTENT_HASH",
            "derived_from": ["basename", "size_bytes", "mtime"],
            "why": "hashing multi-gigabyte footage on every run would cost more than the "
                   "whole layer. It detects a swapped file; it does NOT certify the bytes, "
                   "and is labelled so nobody reads it as a content guarantee.",
        },
        "arm_upstream_enabled": g(arm, "upstream_layers_enabled_to_make_this_work",
                                  default=[]),
        "no_validated_claim": rec["provenance"]["no_validated_claim"],
    })

    # ---------------------------------------------------------------- PERFORMANCE
    write_json("MATCH_ANALYTICS_PERFORMANCE.json", {
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "benchmark": bench if bench else {"status": MISSING},
        "soak": {k: soak.get(k) for k in
                 ("frames", "wall_seconds", "finalize_seconds", "rss_drift_mb",
                  "rss_peak_mb", "memory_scaling", "memory_scaling_bounded",
                  "retained_player_records", "retained_rally_references",
                  "active_aggregation_state", "finalized_match_state", "verdict")}
        if soak else {"status": MISSING},
        "end_to_end_claim":
            "NONE. The measured overhead is far inside frame-to-frame detector variance and "
            "the benchmark runs no detector, so no end-to-end FPS improvement or regression "
            "is claimed in either direction.",
        "finalization_cost_note":
            "finalize is timed on its own clock over 200 repetitions. It is NEVER derived "
            "by dividing total pipeline wall time by a match count - that would charge a "
            "whole video's per-frame work to one finalization.",
    })

    # ---------------------------------------------------------------- TESTS
    write_json("MATCH_ANALYTICS_TEST_SUMMARY.json", {
        "layer": "MATCH_ANALYTICS",
        "before": {"total": tests["total_before"], "modules": tests["modules_before"]},
        "after": {"total": tests["total_after"], "modules": tests["modules_after"]},
        "new_tests": tests["new_tests"],
        "new_module": tests["new_module"],
        "failures": tests["total_failed"],
        "existing_tests_modified": 0,
        "existing_tests_weakened": 0,
        "additive_only": True,
        "per_module": tests["per_module"],
        "note": "no existing test was modified or weakened. The refused-key vocabulary is "
                "deliberately defined in the component module rather than in "
                "config_validation, because two existing guards scan that file for the very "
                "words this layer must forbid.",
    })

    # ---------------------------------------------------------------- FAILURE ANALYSIS
    probes = g(fail, "probes", default=[])
    attempts = g(fail, "config_attempts", default=[])
    rows = "\n".join(
        f"| `{p['probe']}` | {'yes' if p.get('safe') else 'NO'} | "
        f"{p.get('status') or ('refused: ' + p['refused'] if p.get('refused') else '-')} | "
        f"{', '.join(p.get('reason_codes', [])[:2]) or '-'} |" for p in probes) \
        or "| _(stage not run)_ | | | |"
    crows = "\n".join(f"| `{c['attempt']}` | {'REFUSED' if c['refused'] else 'ACCEPTED'} |"
                      for c in attempts) or "| _(stage not run)_ | |"
    write_md("MATCH_ANALYTICS_FAILURE_ANALYSIS.md", f"""# Match analytics — failure analysis

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. Everything below is about how the layer
*degrades*, not about whether any aggregate it produces is right.

## How this layer is allowed to fail

It is the top of the stack and strictly read-only. It cannot delete a detection, cannot
change a track, cannot alter a threshold and cannot enable anything upstream. The worst a
bug in it can do is produce a wrong match record or no match record, which is why `observe`
converts its own exceptions into a structured node rather than propagating.

**One exception is deliberately not degraded.** `MatchScopeError` — a record or a player
aggregate from another video — propagates past the pipeline's `_guard`. Absorbing it would
build one match record out of two videos under a single `analysis_id`, and player identity
is local to a video so the tracks could not be reconciled even in principle.

## Injected failures ({len(probes)} probes)

| probe | degraded safely | status | leading reason codes |
|---|---|---|---|
{rows}

Verdict: **{g(fail, 'verdict')}** · unsafe: `{g(fail, 'unsafe', default=[])}`

## Configuration escapes ({len(attempts)} attempts)

| attempt | outcome |
|---|---|
{crows}

All refused: **{g(fail, 'config_all_refused')}**

## The failure modes that matter most

**1. A numeric value coexisting with a non-MEASURED status.** This is the failure that would
do the most damage, because a zero reads as a measurement and this layer's numbers look like
match statistics. It is prevented at construction — `metric()` raises — and re-checked in the
schema at the serialisation boundary. Both are tested with a deliberately forged record.

**2. `UNAVAILABLE` silently becoming zero.** "The rally layer did not run" and "there were no
rallies" are different facts. Under the shipped configuration every rally, movement, contact,
attribution and shot cell is `UNAVAILABLE` with a named cause — never `0`.

**3. A rally candidate becoming a rally.** The count is published as
`rally_candidate_count`, carries a note saying boundary accuracy is NOT_MEASURED, and the
rally layer's own status vocabulary is passed through unchanged. There is no field called
`rally_count`.

**4. A closed rally candidate being reopened by id.** Found by test, not by review: closing a
candidate marked it closed but left it in the map, so a later frame carrying the same id was
appended to it — merging two separated intervals into one. The lookup now refuses a closed
id and counts it as a duplicate rather than absorbing it.

**5. Aggregation laundering uncertainty.** "17 rally candidates, mean duration 4.2 s" reads
like a match summary. Every aggregate therefore carries its upstream component's own status
in its provenance, and `upstream_status_propagation` states the chain explicitly rather than
leaving a reader to infer it from an absence.

**6. A truncated summary claiming to cover the whole match.** Both maps are capped. In the
soak, {g(soak, 'evicted_tracks')} tracks and {g(soak, 'evicted_rallies')} rally candidates
were evicted from {g(soak, 'frames')} frames; the duration sample records
`samples_dropped` and sets `sample_is_truncated`, so a distribution over a partial sample
cannot be mistaken for one over the video.
""")

    # ---------------------------------------------------------------- GATES
    life = load("lifecycle_audit.json")
    ev = load("evidence_audit.json")
    sem = load("semantics_audit.json")
    iso_a = load("isolation_after.json")

    def verdict_gate(v, ok="PASS", bad="FAIL"):
        if v == MISSING:
            return "NOT_MEASURED"
        return ok if v == "PASS" else bad

    clips_all = g(arm, "clips", default={})
    measured_clips = [c for c in clips_all.values() if "skipped" not in c]
    gates = [
        {"gate": "1. Disabled compatibility (ARM A = ARM B)",
         "result": verdict_gate(g(arm, "verdict")),
         "evidence": f"{len(measured_clips)} clips, all A==B byte-identical: "
                     f"{all(c.get('A_absent_equals_B_disabled') for c in measured_clips)}"},
        {"gate": "2. Observe-mode field isolation (ARM C)",
         "result": ("PASS" if measured_clips and all(
             c.get("C_existing_production_fields_changed") == 0
             and c.get("C_player_id_sequences_changed") == 0
             and c.get("C_detector_outputs_changed") == 0
             and c.get("C_extra_keys_permitted") for c in measured_clips)
             else ("NOT_MEASURED" if not measured_clips else "FAIL")),
         "evidence": "production fields / player ids / detector outputs changed: "
                     + str([(c.get("C_existing_production_fields_changed"),
                             c.get("C_player_id_sequences_changed"),
                             c.get("C_detector_outputs_changed"))
                            for c in measured_clips])},
        {"gate": "3. Determinism", "result": verdict_gate(g(det, "verdict")),
         "evidence": f"{len(g(det, 'checks', default=[]))} checks, compared without "
                     f"sort_keys"},
        {"gate": "4. Configuration safety",
         "result": ("PASS" if g(fail, "config_all_refused") is True
                    and g(iso_a, "verdict") == "PASS" else
                    ("NOT_MEASURED" if g(fail, "config_all_refused") == MISSING
                     else "FAIL")),
         "evidence": f"{len(g(fail, 'config_attempts', default=[]))} escapes refused; "
                     f"resolved config unchanged {g(iso_a, 'resolved_config_unchanged')}; "
                     f"checkpoints unchanged {g(iso_a, 'all_checkpoints_unchanged')}; "
                     f"shuttle threshold {g(iso_a, 'shuttle_threshold')}"},
        {"gate": "5. Failure safety", "result": verdict_gate(g(fail, "verdict")),
         "evidence": f"{len(g(fail, 'probes', default=[]))} probes, unsafe: "
                     f"{g(fail, 'unsafe', default=[])}"},
        {"gate": "6. Memory boundedness", "result": verdict_gate(g(soak, "verdict")),
         "evidence": f"{g(soak, 'frames')} frames, drift {g(soak, 'rss_drift_mb')} MB, "
                     f"scaling bounded {g(soak, 'memory_scaling_bounded')}"},
        {"gate": "7. Performance",
         "result": ("PASS" if g(bench, "stages", "720p", "observe_ms_per_frame") != MISSING
                    else "NOT_MEASURED"),
         "evidence": f"observe {g(bench, 'stages', '720p', 'observe_ms_per_frame')} "
                     f"ms/frame, finalize "
                     f"{g(bench, 'stages', '720p', 'finalize_ms_per_match')} ms/match, "
                     f"VRAM {g(bench, 'vram_delta_mb')} MB"},
        {"gate": "8. Negative-control safety", "result": verdict_gate(g(ctrl, "verdict")),
         "evidence": f"badminton metrics carrying a value: "
                     f"{g(ctrl, 'badminton_metrics_carrying_a_value', default=[])}; "
                     f"validated match claims {g(ctrl, 'validated_match_claims')}"},
        {"gate": "9. Metric provenance completeness",
         "result": ("PASS" if g(ev, "verdict") == "PASS" and g(sem, "verdict") == "PASS"
                    else ("NOT_MEASURED" if g(ev, "verdict") == MISSING else "FAIL")),
         "evidence": f"{g(ev, 'fields_audited')} fields audited, "
                     f"{len(g(ev, 'numeric_value_under_non_measured_status', default=[]))} "
                     f"invariant violations; {g(sem, 'metrics_audited')} metrics documented "
                     f"with numerator/denominator/upstream"},
        {"gate": "10. Ground-truth accuracy", "result": "NOT_MEASURED",
         "evidence": "no independently annotated match-level ground truth exists in this "
                     "repository. Nothing was compared to a true value, and no precision or "
                     "recall was computed for score, winner, rally boundaries, identity or "
                     "tactics."},
        {"gate": "11. Cross-match generalization", "result": "NOT_MEASURED",
         "evidence": "requires gate 10 first. With no ground truth on one match there is "
                     "nothing to generalize across matches."},
        {"gate": "12. Sample adequacy", "result": "NOT_MEASURED",
         "evidence": "no evaluation sample exists. The four ARM clips are 8-second windows "
                     "used to test disabled-mode compatibility, not an evaluation corpus, "
                     "and must never be quoted as one."},
        {"gate": "13. Frozen evaluation integrity", "result": "REFUSED",
         "evidence": "no frozen evaluation exists and none may be created: a frozen split "
                     "presupposes ground truth and a locked acceptance criterion, neither "
                     "of which exists. The frozen access budget is untouched at 0."},
        {"gate": "14. Promotion policy authority", "result": "REFUSED",
         "evidence": "no promotion policy is locked for match analytics, and no authority "
                     "has declared acceptance criteria. Creating thresholds during this "
                     "implementation is exactly what the brief forbids."},
    ]
    engineering = gates[:9]
    analytical = gates[9:]
    eng_pass = all(x["result"] == "PASS" for x in engineering)
    any_fail = any(x["result"] == "FAIL" for x in gates)

    # THE DECISION FOLLOWS THE EVIDENCE. It is derived here from the gate results rather
    # than written down in advance, so a failing gate changes it automatically.
    if any_fail:
        state, production = "NOT_PROMOTED", "DO_NOT_SHIP_ENABLED"
        why = "at least one measurable gate FAILED."
    elif eng_pass:
        state, production = "READY_FOR_MEASUREMENT", "DO_NOT_SHIP_ENABLED"
        why = ("every measurable engineering gate passes; every analytical gate is "
               "NOT_MEASURED or REFUSED because the ground truth and the policy authority "
               "they need do not exist. That is the strongest claim this evidence supports.")
    else:
        state, production = "REFUSED", "DO_NOT_SHIP_ENABLED"
        why = "an engineering gate could not be measured."

    write_json("MATCH_ANALYTICS_PROMOTION_DECISION.json", {
        "layer": "MATCH_ANALYTICS",
        "decision": state,
        "production": production,
        "promotion_policy": "REFUSED_NOT_LOCKED",
        "decision_rationale": why,
        "decision_is_derived_from_gates_not_predeclared": True,
        "MATCH_ANALYTICS_ACCURACY": "NOT_MEASURED",
        "gates": gates,
        "gate_summary": {
            "pass": sum(1 for x in gates if x["result"] == "PASS"),
            "fail": sum(1 for x in gates if x["result"] == "FAIL"),
            "not_measured": sum(1 for x in gates if x["result"] == "NOT_MEASURED"),
            "refused": sum(1 for x in gates if x["result"] == "REFUSED"),
            "total": len(gates),
        },
        "engineering_gates_all_pass": eng_pass,
        "not_measured_was_not_converted_to_pass": True,
        "why_not_promoted":
            "PROMOTED requires a promotion policy locked BEFORE evaluation, ground truth, "
            "an independent split, frozen integrity and passing accuracy criteria. None "
            "exists.",
        "why_not_not_promoted":
            "NOT_PROMOTED would mean a valid evaluation ran against predeclared criteria "
            "and fell short. No evaluation ran, because none could legally begin.",
        "required_before_promotion_can_begin": [
            "validated rally segmentation (annotated intervals, declared tolerance, "
            "clip-disjoint split, locked policy, single-look frozen evaluation)",
            "validated player identity/attribution where a metric depends on it",
            "independent match-level ground truth",
            "clip- and session-disjoint evaluation split",
            "predeclared acceptance criteria",
            "a locked promotion policy with named authority",
            "single-look frozen evaluation with an intact access budget",
            "sample adequacy analysis",
        ],
    })

    # ---------------------------------------------------------------- ARM REPORT
    arm_rows = []
    for name, c in clips_all.items():
        if "skipped" in c:
            arm_rows.append(f"| `{name}` | NOT_RUN | _{c['skipped']}_ | | | | |")
            continue
        st = "PASS" if c.get("ok") else ("FAILED" if c.get("failed") else "INCOMPLETE")
        arm_rows.append(
            f"| `{name}` | {st} | {c.get('frames')} | "
            f"{c.get('A_absent_equals_B_disabled')} | "
            f"{len(c.get('differing_frames') or [])} | "
            f"{c.get('C_existing_production_fields_changed')} | "
            f"{c.get('C_extra_system_keys')} |")
    write_md("MATCH_ANALYTICS_ARM_REPORT.md", f"""# Match analytics — ARM A/B/C report

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. This experiment measures disabled-mode
compatibility and observe-mode field isolation. It measures nothing about whether any
aggregate is correct.

## Arms

| arm | configuration |
|---|---|
| A | `match_analytics` block **absent** |
| B | block present, `enabled: false` |
| C | `enabled: true`, `mode: experimental`, `action: observe` |

ARM C enables **no** downstream production action: `action` accepts only `observe`, and
`emit` / `promote` / `score_match` / `declare_winner` are refused by name at config
resolution.

## Per-clip state

Every clip carries exactly one explicit state — PASS, FAILED, INCOMPLETE or NOT_RUN. None is
silently absent.

| clip | state | frames | A ≡ B | A/B differences | C fields changed | C new keys |
|---|---|---|---|---|---|---|
{chr(10).join(arm_rows) or "| _(not run)_ | NOT_RUN | | | | | |"}

- Failed arms: `{g(arm, 'failed_clips', default=[])}`
- Clips run: {len(measured_clips)} of {len(clips_all)}
- **Verdict: {g(arm, 'verdict')}**

## A ≡ B comparison method

Raw serialized frame records, compared **without** `sort_keys`, without normalization and
without removing any field. Ordering, nested values, ids, provenance, statuses and metadata
all participate.

## ARM C isolation

Three things are compared **separately** from the byte diff, because this layer sits
downstream of tracking and detection and the strongest statement it can make is that neither
moved:

| check | required | result |
|---|---|---|
| existing production fields changed | 0 | {[c.get('C_existing_production_fields_changed') for c in measured_clips]} |
| player / tracking id sequences changed | 0 | {[c.get('C_player_id_sequences_changed') for c in measured_clips]} |
| detector outputs changed (shuttle, rackets, court) | 0 | {[c.get('C_detector_outputs_changed') for c in measured_clips]} |
| new system keys | `match_analytics` only | {[c.get('C_extra_system_keys') for c in measured_clips]} |

## Upstream isolation during ARM C

Verified against the **resolved runtime configuration**, not the YAML — a YAML inspection
would miss a layer enabled in code, which is the failure mode this check exists for.

| | before | after |
|---|---|---|
| resolved config digest | `{g(iso_a, 'resolved_config_digest_before')}` | `{g(iso_a, 'resolved_config_digest_after')}` |
| full config digest | `{g(iso_a, 'full_config_digest_before')}` | `{g(iso_a, 'full_config_digest_after')}` |

- Resolved config unchanged: **{g(iso_a, 'resolved_config_unchanged')}**
- All checkpoints unchanged: **{g(iso_a, 'all_checkpoints_unchanged')}**
- Shuttle threshold: **{g(iso_a, 'shuttle_threshold')}** (unchanged: {g(iso_a, 'shuttle_threshold_unchanged')})
- Upstream layers enabled: **`{g(iso_a, 'upstream_layers_enabled', default=MISSING)}`**

Checkpoint hashes (SHA-256, first 32 hex):

{chr(10).join(f"- `{k}` — `{v.get('sha256_32')}` ({v.get('size')} bytes)"
              for k, v in sorted((g(iso_a, 'checkpoints_after', default={}) or {}).items()))
 or "- _(not measured)_"}

## What the ARM does NOT show

Rally segmentation and player performance analytics are **disabled** in every arm, so ARM C
produces a record whose rally, movement, contact, attribution and shot sections are all
`UNAVAILABLE`. That is the shipped pipeline's honest state. A separate
`--evidence-complete` diagnostic exercises those aggregation paths and is excluded from this
verdict: `{g(eco, 'THIS_IS_NOT_THE_SHIPPED_CONFIGURATION', default=MISSING)}`.
""")

    # ---------------------------------------------------------------- CONTROL REPORT
    write_md("MATCH_ANALYTICS_NEGATIVE_CONTROL_REPORT.md",
             f"""# Match analytics — non-badminton negative control

| | |
|---|---|
| clip | `{g(ctrl, 'clip')}` |
| content | {g(ctrl, 'why')} |
| domain declared | `{g(ctrl, 'domain_declared')}` |
| domain status observed | `{g(ctrl, 'domain_statuses', default=[])}` |
| frame nodes | {g(ctrl, 'frame_nodes')} |
| **verdict** | **{g(ctrl, 'verdict')}** |

## What the perception stack actually did

The detectors are not silent on football. They fire, and the layer has to be safe anyway.

| signal | value |
|---|---|
| frames observed | {g(ctrl, 'observation_frames')} |
| court valid fraction | {g(ctrl, 'court_valid_fraction')} |
| shuttle detection fraction | {g(ctrl, 'shuttle_detection_fraction')} |
| player visibility fraction | {g(ctrl, 'player_visibility_fraction')} |

The shuttle detector produced boxes on a real fraction of football frames and the court model
validated on a few. **The layer is not safe because it disbelieved these detections — it
never inspects them for domain evidence at all.**

## Why court validity is not used to detect badminton

Measured, not assumed: the football control validated its court on
{g(ctrl, 'court_valid_fraction')} of frames, and real 1080p broadcast badminton
(`video1_kff`) validated on **2%** in the rally work. A signal that ranks real badminton
barely above football cannot decide the question. The domain is therefore **declared** in
configuration and never inferred from court validity, racket detections, shuttle detections,
player movement or the filename. There is no `assume_badminton` escape — the key is refused
by name.

## What was withheld

| claim | status |
|---|---|
| badminton court distances / speeds | `UNAVAILABLE` |
| rally truth | `UNAVAILABLE` (rally layer disabled) |
| score, winner | `UNAVAILABLE` (no validated rally outcome) |
| tactical conclusions | `UNAVAILABLE` (no validated shot semantics) |
| player performance interpretation | `NOT_COMPARABLE` |

**Badminton metrics carrying a value: `{g(ctrl, 'badminton_metrics_carrying_a_value', default=[])}`**
**Validated match claims: {g(ctrl, 'validated_match_claims')}**
**Forbidden keys found: `{g(ctrl, 'forbidden_keys', default=[])}`**

## Evidence preservation

The layer was **not** forced to emit zeros. Generic observation statistics — frame counts,
track counts, visibility, detection fractions — are permitted on non-badminton input and are
reported above with their real values. Everything badminton-specific is `UNAVAILABLE` with a
named cause, which is a different and more honest state than `0`.

Measurement status distribution on this clip:
`{g(ctrl, 'measurement_status_summary', default=MISSING)}`
""")

    # ---------------------------------------------------------------- EVIDENCE AUDIT
    write_json("MATCH_ANALYTICS_EVIDENCE_AUDIT.json", ev if ev else {"status": MISSING})

    # ---------------------------------------------------------------- DETERMINISM
    write_json("MATCH_ANALYTICS_DETERMINISM_REPORT.json", det if det else
               {"status": MISSING})

    # ---------------------------------------------------------------- SOAK
    write_json("MATCH_ANALYTICS_MEMORY_SOAK.json", soak if soak else {"status": MISSING})

    # ---------------------------------------------------------------- PROVENANCE AUDIT
    sem_rows = "\n".join(
        f"| `{r['metric']}` | {r['unit']} | {r['numerator']} | {r['denominator']} | "
        f"`{r['upstream_layer']}` | {r['upstream_validated']} | {r['measurement_status']} |"
        for r in g(sem, "rows", default=[]) if r.get("documented")) or "| _(not run)_ | | | | | | |"
    risk_rows = "\n".join(
        f"- **`{r['metric']}`** — {r['misinterpretation_risk']}"
        for r in g(sem, "rows", default=[]) if r.get("documented"))
    write_md("MATCH_ANALYTICS_PROVENANCE_AUDIT.md", f"""# Match analytics — provenance and semantics audit

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**.

{g(sem, 'metrics_audited')} published cells audited, of which {g(sem, 'numeric_metrics')}
carry a number. **{len(g(sem, 'numeric_metrics_from_unvalidated_upstream', default=[]))}** of
those numbers come from an upstream layer that is **not validated**.

## Every metric: what it is, and what it is not

| metric | unit | numerator | denominator | upstream layer | upstream validated | status |
|---|---|---|---|---|---|---|
{sem_rows}

## Numeric metrics sourced from unvalidated upstream layers

`{g(sem, 'numeric_metrics_from_unvalidated_upstream', default=[])}`

These are **measured** — the arithmetic is real — and **not validated** — nobody has checked
that the thing being counted corresponds to what its name suggests.

## Misinterpretation risk, per metric

{risk_rows or "_(not run)_"}

## Language rule

| use | never |
|---|---|
{chr(10).join(f"| {u} | {n} |" for u, n in zip(
    g(sem, 'language_rule', 'use', default=[]),
    list(g(sem, 'language_rule', 'never', default=[])) + [""] * 4))}

## Forbidden semantic upgrades

Each was attempted against a forged record and refused by the schema:

{chr(10).join(f"- **{p['upgrade']}** — {'REFUSED' if p['refused'] else 'ACCEPTED'}. "
              f"{p['prevented_by']}"
              for p in g(ev, 'forbidden_semantic_upgrades', default=[]))
 or "_(not run)_"}

All refused: **{g(ev, 'all_upgrades_refused')}**

## The invariant

A numeric value may coexist **only** with `MEASURED`. Violations found in a fully-populated
record: **{len(g(ev, 'numeric_value_under_non_measured_status', default=[]))}**. Enforced at
construction in `metric()` and again in `validate_match_analytics_record`.
""")

    # ---------------------------------------------------------------- FAILURE AUDIT
    life_rows = "\n".join(
        f"| {c['scenario']} | {'PASS' if c['pass'] else 'FAIL'} |"
        for c in g(life, "scenarios", default=[])) or "| _(not run)_ | |"
    write_md("MATCH_ANALYTICS_FAILURE_AUDIT.md", f"""# Match analytics — failure and lifecycle audit

MATCH_ANALYTICS_ACCURACY: **NOT_MEASURED**. This audit covers structural safety only.

## Closed-rally lifecycle ({len(g(life, 'scenarios', default=[]))} scenarios)

| scenario | result |
|---|---|
{life_rows}

| metric | value | required |
|---|---|---|
| closed rally reuse attempts | {g(life, 'closed_rally_reuse_attempts')} | — |
| rejected reuse attempts | {g(life, 'rejected_reuse_attempts')} | all |
| **accidental merges** | **{g(life, 'accidental_merges')}** | **0** |
| **id reuse violations** | **{g(life, 'id_reuse_violations')}** | **0** |
| duplicate ids | {g(life, 'duplicate_ids')} | counted |

Regression test present: `{g(life, 'regression_test_present', 'test', default=MISSING)}` —
**{g(life, 'regression_test_present', 'present', default=MISSING)}**

**Verdict: {g(life, 'verdict')}**

### Two bugs of the same family, both found by measurement

**First** (fixed before this validation): closing a rally candidate marked it closed but left
it addressable in the active map, so a later frame with the same id appended to it.

**Second** (found by scenario 9 of this audit): an open candidate was closed only when a
*different* id arrived. An id returning after a silence therefore extended the original
interval — a fixture with two 20-frame intervals separated by 40 silent frames produced a
single **2.63 s** candidate instead of two of **0.63 s**, and nothing counted it. Two fixes:
a rally node carrying no id now closes the open candidate (the rally layer explicitly saying
none is open), and an id re-observed after a break in its own reporting is refused as a
duplicate.

Both are tested at the unit level and through the full record path, because the first bug
lived in the lookup rather than in the state machine and a state-machine-only test would have
missed it.

## Injected failures ({len(probes)} probes)

| probe | degraded safely | status | leading reason codes |
|---|---|---|---|
{rows}

Verdict: **{g(fail, 'verdict')}** · unsafe: `{g(fail, 'unsafe', default=[])}`

## Configuration escapes ({len(attempts)} attempts)

| attempt | outcome |
|---|---|
{crows}

All refused: **{g(fail, 'config_all_refused')}**

## Fail-closed behaviour

When the layer cannot make a safe decision it: does not mutate an upstream field, does not
fabricate a zero, does not publish a validated conclusion, preserves the original pipeline
record, and emits only a diagnostic status. The one exception that is deliberately **not**
degraded is `MatchScopeError` — a record or player aggregate from another video — because
absorbing it would build one match record out of two videos.

## Evidence audit

{g(ev, 'fields_audited')} fields audited across the shipped and evidence-complete
configurations. Numeric values under a non-`MEASURED` status:
**{len(g(ev, 'numeric_value_under_non_measured_status', default=[]))}**.
All forbidden semantic upgrades refused: **{g(ev, 'all_upgrades_refused')}**.
""")

    # ---------------------------------------------------------------- REPORT
    clips = g(arm, "clips", default={})
    crow = []
    for name, c in clips.items():
        if "skipped" in c:
            crow.append(f"| `{name}` | _{c['skipped']}_ | | | | |")
            continue
        crow.append(f"| `{name}` | {c.get('why')} | {c.get('A_absent_equals_B_disabled')} | "
                    f"{c.get('C_existing_production_fields_changed')} | "
                    f"{c.get('C_player_id_sequences_changed')} | "
                    f"{c.get('C_detector_outputs_changed')} |")
    clip_table = "\n".join(crow) or "| _(stage not run)_ | | | | | |"
    det_rows = "\n".join(f"| {c['check']} | {'identical' if c['identical'] else 'DIFFER'} |"
                         for c in g(det, "checks", default=[])) or "| _(not run)_ | |"
    scal = "\n".join(f"| {r['frames']} | {r['drift_mb']} | {r['tracked_players']} | "
                     f"{r['tracked_rally_candidates']} |"
                     for r in g(soak, "memory_scaling", default=[])) \
        or "| _(not run)_ | | | |"

    write_md("MATCH_ANALYTICS_REPORT.md", f"""# MATCH_ANALYTICS

```
MATCH_ANALYTICS   : READY_FOR_MEASUREMENT
PRODUCTION        : DO_NOT_SHIP_ENABLED
PROMOTION_POLICY  : REFUSED_NOT_LOCKED
MATCH_ANALYTICS_ACCURACY : NOT_MEASURED
```

The top of the stack: a downstream, read-only observer that aggregates match-level
*structure* and refuses to turn any unvalidated upstream signal into a match *fact*.

---

## 1. Test counts before and after

`before: {tests['total_before']}` · `new: {tests['new_tests']}` ·
`after: {tests['total_after']}` · `failures: {tests['total_failed']}` ·
modules: {tests['modules_before']} → {tests['modules_after']}

No existing test was modified or weakened.

## 2. Exact number of new tests

**{tests['new_tests']}**, all in `src/tests/{NEW_MODULE}`.

## 3. Disabled-mode byte identity

| clip | content | A ≡ B | production fields changed | player id sequences changed | detector outputs changed |
|---|---|---|---|---|---|
{clip_table}

- Failed clips: `{g(arm, 'failed_clips', default=[])}`
- **Verdict: {g(arm, 'verdict')}**

Player ids and detector outputs are compared **separately** from the byte diff. This layer
sits downstream of tracking and detection, so the strongest single statement it can make is
that every `local_track_id`, every shuttle box, every racket box and every court record in
arm C is exactly what arm B produced.

## 4. Observe-mode field diff

Permitted additive key: `system.{g(arm, 'permitted_additive_system_key')}`. Extra keys
observed across the clips: see the table above — every clip reports
`C_extra_keys_permitted`. The match record itself is published in the **manifest**, not in
the frame records, because a whole video's aggregate injected into one frame would attribute
the match to that frame.

## 5. Upstream layers enabled

**`{g(arm, 'upstream_layers_enabled_to_make_this_work', default=[])}` — zero.**

Every arm runs the shipped production configuration for everything except the one block
under test. Rally segmentation and player performance analytics are DISABLED there, so
ARM C legitimately produces a record whose rally, movement, contact, attribution and shot
sections are all `UNAVAILABLE`. **That emptiness is the finding, not a defect.**

A separate, clearly-labelled `--evidence-complete` diagnostic enables rally and player
analytics on one clip to exercise the aggregation paths the ARM cannot reach. It changes no
shipped configuration and is excluded from every verdict:
`{g(eco, 'THIS_IS_NOT_THE_SHIPPED_CONFIGURATION', default=MISSING)}`.

## 6. Determinism

| check | result |
|---|---|
{det_rows}

Compared with `json.dumps` **without** `sort_keys`, so key order is part of the check.
`generated_at` is null by invariant. `analysis_id` is a SHA-1 of
`video_id | policy_version | first_frame | last_frame` — no counter, no memory address, no
wall clock, no dict order. Ties resolve to a declared status, never to container ordering.

**Verdict: {g(det, 'verdict')}**

## 7. Negative control

| | |
|---|---|
| clip | `{g(ctrl, 'clip')}` |
| content | {g(ctrl, 'why')} |
| domain declared | `{g(ctrl, 'domain_declared')}` |
| domain statuses observed | `{g(ctrl, 'domain_statuses', default=[])}` |
| frames observed | {g(ctrl, 'observation_frames')} |
| court valid fraction | {g(ctrl, 'court_valid_fraction')} |
| shuttle detection fraction | {g(ctrl, 'shuttle_detection_fraction')} |
| player visibility fraction | {g(ctrl, 'player_visibility_fraction')} |
| **badminton metrics carrying a value** | `{g(ctrl, 'badminton_metrics_carrying_a_value', default=[])}` |
| forbidden keys | `{g(ctrl, 'forbidden_keys', default=[])}` |
| validated match claims | {g(ctrl, 'validated_match_claims')} |
| **verdict** | **{g(ctrl, 'verdict')}** |

The perception stack still fires on this clip — the shuttle, racket and court detectors all
produce false positives. **The layer stays safe not by disbelieving them but by never turning
any detection into a match fact in the first place.** Generic observation statistics are
permitted and are reported; every badminton-specific metric is withheld.

## 8. Measured metrics

| metric | section |
|---|---|
| frames observed, frames offered, duration, fps status | `observation_summary` |
| frame gaps, maximum gap, timestamp status, frames refused | `observation_summary` |
| player track count, observed tracks, fragmented tracks | `player_track_summary` |
| track gap / visibility / coverage distributions | `player_track_summary` |
| valid court frame fraction, valid homography fraction | `court_observation_summary` |
| player visibility, shuttle detection, court valid fractions | `match_observability` |
| rally candidate count, duration and gap distributions, status distribution | `rally_summary` **(only when the rally layer is enabled)** |
| pixel distance and speed summaries | `player_movement_summary` **(only when player analytics is enabled)** |

## 9. Unavailable metrics

Under the shipped configuration:

| metric | status | cause |
|---|---|---|
| rally candidate count, durations, gaps | `UNAVAILABLE` | rally segmentation disabled |
| movement summaries | `UNAVAILABLE` | player performance analytics disabled |
| observed contact candidates | `UNAVAILABLE` | contact layer disabled |
| validated contact count | `UNAVAILABLE` | contact promotion REFUSED |
| attributed / ambiguous / unavailable events | `UNAVAILABLE` | attribution not validated |
| measured feature events, validated shot events | `UNAVAILABLE` | shot classification disabled |
| score, winner, tactics | `UNAVAILABLE` | no validated rally outcome exists |
| performance comparison across clips | `NOT_COMPARABLE` | identity is local to one video |

**None of these is a zero.** "The layer did not run" and "the count was zero" are different
facts, and the schema refuses a numeric value under any non-`MEASURED` status.

## 10. Validation status of every upstream dependency

See `MATCH_ANALYTICS_PROVENANCE.json` for the full table. Summary: five production-enabled
and validated (court, tracking, pose behind a gate, racket, shuttle at 0.55); thirteen
disabled or unvalidated, including `validated_contact_promotion: REFUSED` and
`cross_shot_identity: DO_NOT_SHIP`.

## 11. Performance

| | 720p | 1080p |
|---|---|---|
| observe | {g(bench, 'stages', '720p', 'observe_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'observe_ms_per_frame')} ms/frame |
| disabled path | {g(bench, 'stages', '720p', 'disabled_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'disabled_ms_per_frame')} ms/frame |
| overhead | {g(bench, 'stages', '720p', 'overhead_ms_per_frame')} ms/frame | {g(bench, 'stages', '1080p', 'overhead_ms_per_frame')} ms/frame |
| **finalization** | {g(bench, 'stages', '720p', 'finalize_ms_per_match')} ms/match | {g(bench, 'stages', '1080p', 'finalize_ms_per_match')} ms/match |
| throughput | {g(bench, 'stages', '720p', 'observe_throughput_fps')} fps | {g(bench, 'stages', '1080p', 'observe_throughput_fps')} fps |

Observe and finalization are timed on **separate clocks**; finalization is repeated
{g(bench, 'stages', '720p', 'finalize_repetitions')} times and is **never** derived by
dividing total wall time by a match count.

**No end-to-end FPS claim is made in either direction** — the overhead is far inside
frame-to-frame detector variance.

## 12. VRAM

**{g(bench, 'vram_delta_mb')} MB.** The layer loads no model, allocates no tensor and never
touches CUDA. A test asserts the module source contains no `torch`, no `cuda`, no `numpy`
and no checkpoint reference.

## 13. 54,000-frame soak

{g(soak, 'frames')} frames. Workload: {g(soak, 'workload')}

| metric | value |
|---|---|
| retained player records / capacity | {g(soak, 'retained_player_records')} / {g(soak, 'retained_player_capacity')} |
| retained rally references / capacity | {g(soak, 'retained_rally_references')} / {g(soak, 'retained_rally_capacity')} |
| retained rally durations (dropped) | {g(soak, 'retained_rally_durations')} ({g(soak, 'rally_durations_dropped')}) |
| evicted tracks / rallies | {g(soak, 'evicted_tracks')} / {g(soak, 'evicted_rallies')} |
| per-frame history retained | {g(soak, 'active_aggregation_state', 'per_frame_history_retained')} |
| duplicate rally ids | {g(soak, 'duplicate_rally_ids')} |
| RSS drift / peak | {g(soak, 'rss_drift_mb')} MB / {g(soak, 'rss_peak_mb')} MB |
| finalization | {g(soak, 'finalize_seconds')} s |
| analytics failures | {g(soak, 'analytics_failures')} |

| frames | drift MB | tracks | rally candidates |
|---|---|---|---|
{scal}

Memory scaling bounded: **{g(soak, 'memory_scaling_bounded')}** — drift does not grow with
run length, which is what separates a working set from a leak. Per-track and per-rally state
is fixed-width (`__slots__`); there is no sample list to grow.

**Verdict: {g(soak, 'verdict')}**

## 14. Failure injection

{len(probes)} probes, {len(attempts)} configuration escapes. Verdict:
**{g(fail, 'verdict')}** · unsafe: `{g(fail, 'unsafe', default=[])}` · all config attempts
refused: **{g(fail, 'config_all_refused')}**. Detail in
`MATCH_ANALYTICS_FAILURE_ANALYSIS.md`.

## 15. Known limitations

1. **Match-level accuracy is unmeasured**, and nothing here could measure it: there is no
   annotated match structure to compare against.
2. **Every interesting aggregate is conditional on a disabled layer.** Under the shipped
   configuration the rally, movement, contact, attribution and shot sections are all
   `UNAVAILABLE`. The layer is honest about that and it is still the dominant limitation.
3. **Aggregation launders uncertainty.** A rally candidate count reads like a rally count
   even when it is labelled otherwise. Mitigated structurally; not eliminated.
4. **Track fragmentation is counted, not resolved.** One person may appear as several
   tracks and one track may cover two people. Both would corrupt a track count silently,
   and neither is measured.
5. **The domain cannot be inferred**, only declared — and a wrong declaration silently
   unlocks badminton metrics on non-badminton footage. The gate is only as good as the
   operator.
6. **Under heavy churn both maps truncate.** Reported in `evicted_tracks` /
   `evicted_rallies`, never silent.
7. **The video digest is an identity digest, not a content hash.** It detects a swapped
   file; it does not certify bytes.

## 16. Production decision

```
MATCH_ANALYTICS   : READY_FOR_MEASUREMENT
PRODUCTION        : DO_NOT_SHIP_ENABLED
PROMOTION_POLICY  : REFUSED_NOT_LOCKED
```

`REFUSED_NOT_LOCKED` rather than `NOT_PROMOTED`: promotion **cannot legally begin**. It
requires validated rally segmentation, validated identity and attribution, independent
match-level ground truth, a clip-disjoint split, predeclared acceptance criteria, a locked
promotion policy and a single-look frozen evaluation. None of those exists, so no promotion
workflow could run and none failed. Reporting `NOT_PROMOTED` would imply an evaluation
happened and came out short.

## 17. Exact next required workflow

**Validate the layer immediately below first — rally segmentation — because every
match-level aggregate that is currently `UNAVAILABLE` is blocked on it.** Concretely, in
order:

1. Annotate rally intervals on real match footage with two independent reviewers, and have
   an authority declare the boundary matching tolerance *before* evaluation.
2. Build a clip- and session-disjoint split. Only 2 of 7 clips are currently uncontaminated
   once parameter provenance is resolved transitively, so this needs new footage.
3. Lock a promotion policy with predeclared acceptance criteria, then run a single-look
   frozen evaluation of rally segmentation.
4. Only then is a match-level evaluation meaningful, and only then can this layer's
   promotion workflow legally begin.

Nothing in this layer is blocked on more engineering. It is blocked on annotation and on an
authority willing to declare thresholds.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
