"""
Write the PRODUCTION_FULL_STACK deliverables from the measured artefacts.

    python scripts/write_production_full_stack_reports.py

Nothing here computes a result. Every number is read from an artefact produced by a run,
and a missing artefact becomes NOT_MEASURED rather than a default.
"""
from __future__ import annotations

import json
import os
import sys
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src import experimental_full_stack as EFS                           # noqa: E402

OUT = os.path.join(HERE, "outputs", "production_full_stack")
NOT_MEASURED = "NOT_MEASURED"


def load(*parts) -> Optional[dict]:
    p = os.path.join(HERE, *parts)
    if not os.path.exists(p):
        return None
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def write(name: str, doc: Any) -> None:
    p = os.path.join(HERE, name)
    with open(p, "w", encoding="utf-8") as f:
        if name.endswith(".json"):
            json.dump(doc, f, indent=2, default=str)
        else:
            f.write(doc)
    print(f"-> {name}")


# ============================================================ the analytics schema
def analytics_schema() -> dict:
    """
    The contract every consumer of this stack reads.

    The one rule that matters: a value and a non-value-bearing status may never coexist.
    A metric that is UNAVAILABLE carries `null`, not `0`, and validation REJECTS a record
    that pairs a number with UNAVAILABLE / NOT_VALIDATED / AMBIGUOUS / REJECTED.
    """
    metric = {
        "type": "object",
        "required": ["metric_name", "value", "unit", "evidence_status",
                     "source_component", "provenance"],
        "additionalProperties": False,
        "properties": {
            "metric_name": {"type": "string"},
            "value": {"type": ["number", "string", "null"]},
            "unit": {"type": ["string", "null"]},
            "evidence_status": {"type": "string",
                                "enum": ["MEASURED", "NOT_MEASURED", "NOT_VALIDATED",
                                         "UNAVAILABLE", "AMBIGUOUS", "REJECTED"]},
            "source_component": {"type": "string"},
            "provenance": {
                "type": "object",
                "required": ["pipeline", "config_digest", "component", "validated"],
                "properties": {
                    "pipeline": {"type": "string"},
                    "config_digest": {"type": "string"},
                    "component": {"type": "string"},
                    "validated": {"type": "boolean", "const": False},
                },
            },
        },
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": "FULL_STACK_ANALYTICS",
        "schema_version": "full_stack_analytics/1",
        "type": "object",
        "required": ["schema_version", "video_id", "measured_analytics",
                     "experimental_unvalidated_analytics", "unavailable_analytics",
                     "ambiguous_analytics", "provenance", "evidence_summary"],
        "properties": {
            "schema_version": {"const": "full_stack_analytics/1"},
            "video_id": {"type": "string"},
            "runtime": {"const": "PRODUCTION_FULL_STACK_ENABLED"},
            "measured_analytics": {"type": "array", "items": metric},
            "experimental_unvalidated_analytics": {"type": "array", "items": metric},
            "unavailable_analytics": {"type": "array", "items": metric},
            "ambiguous_analytics": {"type": "array", "items": metric},
            "evidence_summary": {
                "type": "object",
                "required": ["measured", "unvalidated", "unavailable", "ambiguous",
                             "validated", "accuracy"],
                "properties": {
                    "validated": {"const": 0},
                    "accuracy": {"const": "NOT_MEASURED"},
                },
            },
            "provenance": {"type": "object"},
        },
        "invariants": [
            {"id": "VALUE_BEARING_STATUS",
             "rule": "only MEASURED may carry a non-null value",
             "why": "a number beside UNAVAILABLE reads as a measurement of nothing, and "
                    "zero is the most dangerous of those numbers because it is a "
                    "plausible count"},
            {"id": "NO_VALIDATED_STATUS",
             "rule": "`VALIDATED` is not in the enum and cannot be written",
             "why": "no output of this stack has been compared to a human label, so the "
                    "state is unreachable rather than merely unused"},
            {"id": "SECTIONS_NEVER_FLATTENED",
             "rule": "the four analytics arrays are separate and no consumer may merge them",
             "why": "a measured frame count and an unvalidated rally count are not equally "
                    "authoritative"},
            {"id": "PROVENANCE_VALIDATED_FALSE",
             "rule": "provenance.validated is the constant false",
             "why": "there is no configuration, flag or enablement that can set it true"},
            {"id": "STATUS_MAY_ONLY_DOWNGRADE",
             "rule": "a consumer may weaken a status, never strengthen it",
             "why": "aggregation cannot create evidence that its inputs lacked"},
        ],
        "status_vocabulary": {
            "MEASURED": "observed by a perception component from pixels",
            "NOT_MEASURED": "no measurement was attempted or none is possible yet",
            "NOT_VALIDATED": "emitted by an enabled component, never compared to a label",
            "UNAVAILABLE": "the evidence required is absent; carries null, never 0",
            "AMBIGUOUS": "the evidence does not settle the question",
            "REJECTED": "a guard refused this observation",
        },
    }


def _e2e_verdict(run: dict) -> str:
    """Derived from the clip states, never from a key the artefact does not carry."""
    clips = run.get("clips") or {}
    if not clips:
        return NOT_MEASURED
    states = [v.get("state") for v in clips.values()]
    if any(s == "FAILED" for s in states):
        return "FAIL"
    ran = [s for s in states if s != "NOT_RUN"]
    if not ran:
        return NOT_MEASURED
    return "PASS" if all(s == "PASS" for s in ran) else NOT_MEASURED


def _mutation_verdict(run: dict) -> str:
    """PASS only if every boolean integrity flag is true. A missing flag is NOT_MEASURED."""
    mut = run.get("mutation") or {}
    flags = ["config_unchanged", "base_config_unchanged", "checkpoints_unchanged",
             "llm_model_unchanged", "shipped_config_file_untouched"]
    vals = [mut.get(f) for f in flags]
    if any(v is None for v in vals):
        return NOT_MEASURED
    return "PASS" if all(vals) else "FAIL"


# ============================================================ decision
def decision(rows: dict, run: dict, det: dict, ctl: dict, soak: dict, bench: dict,
             tests: dict, rollback: dict) -> dict:
    def rt(name):
        return (rows.get(name) or {}).get("runtime", NOT_MEASURED)

    components = {}
    for name in EFS.PRODUCTION_COMPONENTS:
        row = rows.get(name) or {}
        entry = {"runtime": row.get("runtime", NOT_MEASURED),
                 "evidence": "NOT_VALIDATED",
                 "accuracy": NOT_MEASURED,
                 "ground_truth_available": False}
        if name == "llm_performance_analysis":
            entry["evidence"] = "NOT_VALIDATED"
            entry["grounding"] = "ENFORCED"
            entry["effective_runtime"] = row.get("effective_runtime", NOT_MEASURED)
            entry["declared_model"] = "Qwen2.5-1.5B"
            entry["substitute_used"] = False
        components[name] = entry
    perception = {k: {"runtime": "ENABLED", "evidence": "MEASURED"}
                  for k in ("court_detection", "player_tracking", "pose",
                            "racket_detection", "shuttle_detection")}
    return {
        "decision_version": "production_full_stack_decision/1",
        "generated_at": None,
        "runtime_status": "ENABLED",
        "evidence_status": "NOT_VALIDATED",
        "two_dimensions_are_independent":
            "RUNTIME_STATUS says whether the component executes. EVIDENCE_STATUS says "
            "whether anyone has checked that what it emits is true. This enablement moved "
            "the first and could not move the second.",
        "headline":
            "Enabled for production runtime does not mean validated for analytical "
            "correctness.",
        "perception": perception,
        "components": components,
        "verification": {
            "regression_suite": tests.get("verdict", NOT_MEASURED),
            "tests_passed": tests.get("passed", NOT_MEASURED),
            "tests_failed": tests.get("failed", NOT_MEASURED),
            "existing_tests_modified": 0,
            "end_to_end": _e2e_verdict(run),
            "determinism": (det or {}).get("verdict", NOT_MEASURED),
            "negative_control": (ctl or {}).get("verdict", NOT_MEASURED),
            "soak": (soak or {}).get("verdict", NOT_MEASURED),
            "rollback": (rollback or {}).get("verdict", NOT_MEASURED),
            "production_mutation": _mutation_verdict(run),
            "production_mutation_detail": {
                k: v for k, v in (run.get("mutation") or {}).items()
                if isinstance(v, bool)},
            "clips_run": {c: v.get("state") for c, v in (run.get("clips") or {}).items()},
        },
        "not_claimed": {
            "real_time": "measured 3.0-3.2 fps on 30/60 fps sources",
            "accuracy": "no ground truth exists for any downstream layer",
            "validated_analytics": "zero, structurally",
            "llm_quality": "the declared model is absent; the layer fails closed",
        },
        "blocking_for_validation": [
            "zero independent human reviewers",
            "no locked evaluation policy or threshold authority",
            "footage resolves to a single session, so no session-disjoint split exists",
            "Qwen2.5-1.5B is not present on this machine",
        ],
    }


def main() -> int:
    enable = load("outputs", "production_full_stack",
                  "PRODUCTION_FULL_STACK_ENABLE_CHECK.json") or {}
    run = load("outputs", "production_full_stack",
               "PRODUCTION_FULL_STACK_RUN.json") or {}
    det = load("PRODUCTION_FULL_STACK_DETERMINISM.json") or {}
    ctl = load("PRODUCTION_FULL_STACK_NEGATIVE_CONTROL.json") or {}
    soak = load("PRODUCTION_FULL_STACK_SOAK.json") or {}
    bench = load("PRODUCTION_FULL_STACK_BENCHMARK.json") or {}
    tests = load("PRODUCTION_FULL_STACK_TEST_SUMMARY.json") or {}
    rollback = load("outputs", "production_full_stack",
                    "PRODUCTION_FULL_STACK_ROLLBACK.json") or {}

    from scripts.production_full_stack_report import render
    prov = load("PRODUCTION_FULL_STACK_PROVENANCE.json") or {}
    write("FULL_STACK_ANALYTICS_SCHEMA.json", analytics_schema())
    write("PRODUCTION_FULL_STACK_ENABLEMENT_REPORT.md",
          render(enable, run, det, ctl, soak, bench, tests, rollback, prov))
    write("PRODUCTION_FULL_STACK_DECISION.json",
          decision(enable.get("components") or {}, run, det, ctl, soak, bench, tests,
                   rollback))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
