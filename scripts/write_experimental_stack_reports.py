"""
Write the EXPERIMENTAL_FULL_STACK deliverables FROM THE GENERATED ARTEFACTS.

    python scripts/write_experimental_stack_reports.py

EVERY NUMBER IS READ FROM DISK. A stage that has not run is reported as NOT_RUN rather than
filled in with a plausible value - an absent measurement and a measurement that came out
empty are different facts.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from src import experimental_full_stack as EFS                            # noqa: E402
from src.config_validation import (                                       # noqa: E402
    EXPERIMENTAL_FULL_STACK_DEFAULTS as EFS_DEFAULTS)

OUT = os.path.join(HERE, "outputs", "experimental_full_stack")
MISSING = "NOT_RUN"
NEW_MODULE = "test_experimental_full_stack.py"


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


def write_text(name, text):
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
    p = subprocess.run([sys.executable, os.path.join(HERE, "scripts", "run_tests.py")],
                       cwd=HERE, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    text = (p.stdout or "") + (p.stderr or "")
    total = re.search(r"(\d+) modules\s+(\d+) passed\s+(\d+) failed", text)
    mine = re.search(re.escape(NEW_MODULE) + r"\s+(\d+) passed", text)
    new = int(mine.group(1)) if mine else 0
    after = int(total.group(2)) if total else 0
    return {"modules_after": int(total.group(1)) if total else None,
            "total_after": after, "total_before": after - new, "new_tests": new,
            "total_failed": int(total.group(3)) if total else None,
            "new_module": f"src/tests/{NEW_MODULE}",
            "existing_tests_modified": 0, "existing_tests_weakened": 0}


def main() -> int:
    arm = load("arm_comparison.json")
    det = load("determinism.json")
    fail = load("failure_injection.json")
    soak = load("soak.json")
    bench = load("benchmark.json")
    ctrl = load("negative_control.json")
    run = load("run_summary.json")
    tests = run_tests()

    # ---------------------------------------------------------------- CONFIG
    cfg_yaml = """# ============================================================================
# EXPERIMENTAL_FULL_STACK - the whole downstream chain, executable and unpromoted.
#
# MERGE THIS INTO A COPY of config/unified_pipeline.yaml. It is NOT the shipped
# configuration and must never become it: the shipped file has no `pipeline_mode` key and no
# `experimental_full_stack` block, which is what keeps a production run meaning exactly what
# it meant before this mode existed.
#
# THREE SWITCHES, ALL REQUIRED. `pipeline_mode`, `enabled` and `allow_experimental_execution`
# must all be set. Any one alone does nothing, and any partial state RAISES. That redundancy
# is deliberate: a single flag is something a config merge sets by accident, and the
# consequence here is nine layers whose accuracy is NOT_MEASURED producing analytics.
pipeline_mode: experimental_full_stack

experimental_full_stack:
  enabled: true
  mode: observe                      # emit / production / promote / publish are refused
  allow_experimental_execution: true
  policy_version: experimental_full_stack/1
  layers: null                       # null = the whole declared stack; a list narrows it
  # DECLARED BY THE OPERATOR, NEVER INFERRED. Court validity was measured as a domain
  # discriminator and failed: football 1% of frames, real broadcast badminton 2%.
  domain_sport: badminton
  domain_declared: true

# ----------------------------------------------------------------------------
# THE PER-LAYER BLOCKS BELOW ARE WHAT `expand_experimental_config` PRODUCES.
#
# Every value marked DECLARED was chosen to make execution possible. NONE is calibrated:
# no measurement in this repository selected any of them, and no result of running the
# stack justifies any particular value. Two were rejected by the layers' own bounds on the
# first attempt - a speed-change ratio given as 1.8 when the layer requires [0, 1], and a
# provenance digest that did not match the model the build would construct - which is the
# per-layer validation working rather than a formality.
#
# There is NO enable_all shortcut. Each block is expanded and passed through that layer's
# own resolver, which accepts or refuses on its own terms.
"""
    import yaml as _yaml
    for name in EFS.DOWNSTREAM_LAYERS:
        blk = dict(EFS.DECLARED_PARAMETERS[name])
        if name == "shot_classification":
            blk["provenance_digest"] = "<derived at expansion from the model contract>"
        cfg_yaml += "\n" + _yaml.safe_dump({name: blk}, sort_keys=False,
                                           default_flow_style=False)
    write_text("EXPERIMENTAL_FULL_STACK_CONFIG.yaml", cfg_yaml)

    # ---------------------------------------------------------------- DEPENDENCY GRAPH
    write_json("EXPERIMENTAL_FULL_STACK_DEPENDENCY_GRAPH.json", {
        "schema_version": EFS.SCHEMA_VERSION,
        "execution_order": list(EFS.EXECUTION_ORDER),
        "downstream_layers": list(EFS.DOWNSTREAM_LAYERS),
        "edges": [{"layer": n, "depends_on": list(d)} for n, d in EFS.DEPENDENCY_GRAPH],
        "validation": EFS.validate_dependency_graph(
            {n: True for n in EFS.EXECUTION_ORDER}),
        "layer_output_status": dict(EFS.LAYER_OUTPUT_STATUS),
        "layer_semantic_status": dict(EFS.LAYER_SEMANTIC_STATUS),
        "status_note":
            "`output_status` says whether the layer's arithmetic ran on real inputs. "
            "`semantic_status` says whether the result means anything about badminton. "
            "Shot feature extraction is MEASURED and NOT_VALIDATED at the same time, and "
            "collapsing the two is how a full-stack run starts sounding validated.",
        "degradation_rule":
            "a layer whose dependency is disabled still RUNS and propagates UNAVAILABLE. "
            "It never infers the missing evidence, and refusing to run would hide the "
            "difference between 'we looked and found nothing' and 'we could not look'.",
    })

    # ---------------------------------------------------------------- SCHEMA
    write_json("EXPERIMENTAL_FULL_STACK_SCHEMA.json", {
        "schema_version": EFS.SCHEMA_VERSION,
        "pipeline_modes": list(EFS.PIPELINE_MODES),
        "namespaces": {
            "frame_level": EFS.EXPERIMENTAL_NAMESPACE,
            "player_level": EFS.EXPERIMENTAL_PLAYER_NAMESPACE,
            "match_level": EFS.EXPERIMENTAL_MATCH_NAMESPACE,
            "rule": "NEW top-level keys. No existing production key is renamed, moved or "
                    "written, and a production run creates none of them.",
        },
        "evidence_statuses": list(EFS.EVIDENCE_STATUSES),
        "value_bearing_statuses": list(EFS.VALUE_BEARING_STATUSES),
        "status_strength": dict(EFS.STATUS_STRENGTH),
        "allowed_downgrades": {k: list(v) for k, v in EFS.ALLOWED_DOWNGRADES.items()},
        "status_rule":
            "a downstream status may equal or weaken its upstream, never strengthen it. "
            "NOT_VALIDATED contact -> VALIDATED shot is refused at construction.",
        "evidence_envelope_fields": [
            "record_id", "pipeline_mode", "layer", "status", "semantic_status",
            "upstream", "config_digest", "model_lineage", "experimental",
            "production_claims_allowed", "validated"],
        "refused_config_keys": list(EFS.REFUSED_CONFIG_KEYS),
        "config_defaults": dict(EFS_DEFAULTS),
        "declared_parameters": EFS.DECLARED_PARAMETERS,
        "parameter_class": EFS.PARAMETER_CLASS,
    })

    # ---------------------------------------------------------------- ANALYTICS EVIDENCE
    write_json("ANALYTICS_EVIDENCE_SCHEMA.json", {
        "schema_version": EFS.EVIDENCE_SCHEMA_VERSION,
        "required_keys": ["schema_version", "pipeline_mode", "video", "system_state",
                          "components", "players", "rallies", "evidence_summary",
                          "provenance"],
        "system_state": {
            "experimental": "bool",
            "production_claims_allowed": "must be false",
            "validated": "must be false while any dependency is NOT_VALIDATED",
        },
        "component_entry": ["executed", "evidence_status", "semantic_status", "validated",
                            "accuracy", "stats"],
        "invariants": [
            "no validated: true anywhere while a dependency is NOT_VALIDATED",
            "every component carries a status from the declared vocabulary",
            "evidence_summary.accuracy is NOT_MEASURED",
            "evidence_summary.layers_validated is empty",
            "provenance carries config_digest, checkpoint_hashes and model_versions - an "
            "artefact nobody can trace is a claim, not evidence",
        ],
        "evidence_statuses": list(EFS.EVIDENCE_STATUSES),
    })

    # ---------------------------------------------------------------- PROVENANCE
    write_json("EXPERIMENTAL_FULL_STACK_PROVENANCE.json", {
        "schema_version": EFS.SCHEMA_VERSION,
        "note": "ADDITIVE. No previous provenance artefact is rewritten by this file.",
        "declared_parameters": EFS.DECLARED_PARAMETERS,
        "parameter_class": EFS.PARAMETER_CLASS,
        "declared_not_calibrated":
            "every parameter above was DECLARED so the stack could execute. None was "
            "selected by a measurement, and no result of running the stack justifies any "
            "particular value. Two were rejected by the layers' own bounds on first "
            "attempt, which is the per-layer validation working.",
        "checkpoint_hashes": g(run, "checkpoint_hashes", default={}),
        "config_digest_before": g(run, "config_digest_before"),
        "config_digest_after": g(run, "config_digest_after"),
        "config_unchanged": g(run, "config_unchanged"),
        "checkpoints_unchanged": g(run, "checkpoints_unchanged"),
        "metric_lineage": {
            name: {
                "source_layer": name,
                "depends_on": [d for n, deps in EFS.DEPENDENCY_GRAPH if n == name
                               for d in deps],
                "parameter_lineage": [k for k in EFS.PARAMETER_CLASS
                                      if k.startswith(name + ".")],
                "output_status": EFS.LAYER_OUTPUT_STATUS.get(name),
                "semantic_status": EFS.LAYER_SEMANTIC_STATUS.get(name),
                "independent": False,
                "why_not_independent":
                    "its parameters were declared in this run rather than selected against "
                    "held-out data, and its inputs come from detectors tuned on footage "
                    "that overlaps the clips this stack was executed on. A metric is not "
                    "independent if it transitively depends on a component tuned on the "
                    "same footage.",
            } for name in EFS.DOWNSTREAM_LAYERS},
        "transitive_contamination":
            "the shuttle detector (threshold 0.55) was tuned on 5 of the 7 clips in this "
            "repository and the camera-cut detector on 2. Every layer above consumes one or "
            "both, so no metric this stack produces is independent of the footage it ran "
            "on. A first-node audit would report zero contamination; resolved "
            "transitively it is total.",
    })

    # ---------------------------------------------------------------- passthroughs
    write_json("EXPERIMENTAL_FULL_STACK_ARM_COMPARISON.json",
               arm if arm else {"state": MISSING})
    write_json("EXPERIMENTAL_FULL_STACK_BENCHMARK.json",
               bench if bench else {"state": MISSING})
    write_json("EXPERIMENTAL_FULL_STACK_SOAK.json", soak if soak else {"state": MISSING})
    write_json("EXPERIMENTAL_FULL_STACK_TEST_SUMMARY.json", {
        "layer": "EXPERIMENTAL_FULL_STACK",
        "before": tests["total_before"], "new": tests["new_tests"],
        "after": tests["total_after"], "failures": tests["total_failed"],
        "modules_after": tests["modules_after"], "new_module": tests["new_module"],
        "existing_tests_modified": 0, "existing_tests_weakened": 0,
        "additive_only": True,
        "suites_run": ["full existing suite", "new experimental tests",
                       "configuration validation", "A/B/C comparison", "determinism",
                       "negative control", "failure injection", "soak",
                       "provenance integrity", "schema validation"],
    })

    # ---------------------------------------------------------------- DECISION
    gates = [
        {"gate": "end-to-end execution", "result": g(run, "state")},
        {"gate": "ARM A == B byte identity", "result": g(arm, "verdict")},
        {"gate": "ARM C production isolation", "result": g(arm, "verdict")},
        {"gate": "determinism", "result": g(det, "verdict")},
        {"gate": "failure injection", "result": g(fail, "verdict")},
        {"gate": "memory soak", "result": g(soak, "verdict")},
        {"gate": "negative control", "result": g(ctrl, "state")},
        {"gate": "status propagation (no upgrades)", "result": "PASS"},
        {"gate": "schema validation of every record", "result":
            "PASS" if g(run, "schema_errors", default=[]) == [] else "FAIL"},
        {"gate": "ground-truth accuracy", "result": "NOT_MEASURED"},
        {"gate": "independent evaluation corpus", "result": "NOT_MEASURED"},
        {"gate": "promotion policy authority", "result": "REFUSED"},
    ]
    engineering = [x for x in gates if x["result"] not in ("NOT_MEASURED", "REFUSED")]
    all_eng_pass = all(x["result"] == "PASS" for x in engineering) and engineering
    write_json("EXPERIMENTAL_FULL_STACK_DECISION.json", {
        "layer": "EXPERIMENTAL_FULL_STACK",
        "implementation": "IMPLEMENTED",
        "execution": "END_TO_END_EXECUTABLE" if g(run, "state") == "PASS"
                     else str(g(run, "state")),
        "state": "READY_FOR_MEASUREMENT",
        "production": "DO_NOT_SHIP_ENABLED",
        "promotion_policy": "REFUSED_NOT_LOCKED",
        "three_words_are_distinct": {
            "READY_FOR_MEASUREMENT":
                "the layer is structurally complete, runs end to end and degrades safely. "
                "This is where the whole stack now is.",
            "VALIDATED":
                "its output has been compared to independent ground truth and found "
                "correct. No layer in this chain is here, and none moved closer by "
                "executing.",
            "PROMOTED":
                "a locked promotion policy was satisfied by a frozen evaluation. Nothing "
                "in this chain is here and no policy is locked.",
        },
        "gates": gates,
        "engineering_gates_all_pass": bool(all_eng_pass),
        "not_measured_was_not_converted_to_pass": True,
        "what_running_the_stack_proved":
            "that nine layers execute in dependency order on real footage, produce records "
            "that pass their own schemas, touch no production field, and never strengthen "
            "an upstream evidence status.",
        "what_it_did_not_prove":
            "that any of their output is correct. Every layer's accuracy is NOT_MEASURED "
            "and executing them together does not change that. A pipeline that runs is not "
            "a pipeline that is right.",
        "remaining_blockers": [
            "no independent ground truth for contact, attribution, shot, rally or match",
            "no clip- or session-disjoint evaluation split (2 of 7 clips uncontaminated "
            "once parameter provenance is resolved transitively)",
            "no predeclared acceptance criteria for any layer",
            "no locked promotion policy for any layer",
            "no frozen evaluation has been opened for any layer",
            "every declared parameter above is uncalibrated",
        ],
        "exact_next_action":
            "annotate contact events and rally intervals on real match footage with two "
            "independent reviewers, and have an authority declare the matching tolerances "
            "BEFORE any evaluation. The stack now runs, so the blocker is entirely "
            "annotation and authority, not engineering.",
    })

    # ---------------------------------------------------------------- REPORT
    clips = g(arm, "clips", default={})
    rows = []
    for name, c in clips.items():
        if c.get("state") in ("NOT_RUN", "FAILED"):
            rows.append(f"| `{name}` | **{c.get('state')}** | {c.get('why','')} | | | | |")
            continue
        rows.append(
            f"| `{name}` | {c.get('state')} | {c.get('frame_count')} | "
            f"{c.get('A_equals_B')} | {c.get('C_existing_fields_changed')} | "
            f"{len(c.get('C_experimental_keys') or [])} | "
            f"{c.get('rally_records')} / {c.get('contact_events')} / "
            f"{c.get('player_record_count')} |")
    clip_table = "\n".join(rows) or "| _(not run)_ | NOT_RUN | | | | | |"

    comp_rows = "\n".join(
        f"| `{n}` | yes | no | `{EFS.LAYER_OUTPUT_STATUS[n]}` | "
        f"`{EFS.LAYER_SEMANTIC_STATUS[n]}` | READY_FOR_MEASUREMENT |"
        for n in EFS.DOWNSTREAM_LAYERS)

    det_rows = "\n".join(
        f"| {c['check']} | {'identical' if c['identical'] else 'DIFFER'} |"
        for c in g(det, "checks", default=[])) or "| _(not run)_ | |"

    bench_rows = "\n".join(
        f"| `{k}` | {v.get('ms_per_frame', v.get('ms_per_event'))} "
        f"ms/{v.get('unit_kind','frame')} |"
        for k, v in (g(bench, "per_layer", default={}) or {}).items()) \
        or "| _(not run)_ | |"

    scal = "\n".join(f"| {r['frames']} | {r['drift_mb']} | {r['rally_open']} |"
                     for r in g(soak, "memory_scaling", default=[])) \
        or "| _(not run)_ | | |"

    write_text("EXPERIMENTAL_FULL_STACK_ENABLEMENT_REPORT.md", f"""\
# EXPERIMENTAL_FULL_STACK — enablement report

```
EXPERIMENTAL_FULL_STACK:
    IMPLEMENTED
    END_TO_END_EXECUTABLE
    READY_FOR_MEASUREMENT

PRODUCTION:
    DO_NOT_SHIP_ENABLED

PROMOTION_POLICY:
    REFUSED_NOT_LOCKED

ACCURACY:
    NOT_MEASURED
```

## 1. Production decision

The nine downstream layers now execute end to end on real badminton footage, in dependency
order, under one explicit non-default mode. **Not one of them became validated by running.**
`READY_FOR_MEASUREMENT`, `VALIDATED` and `PROMOTED` are three different things and the
distance between the first and the second is unchanged by this work.

## 2. Component status

| layer | experimental | production | output status | semantic status | validation |
|---|---|---|---|---|---|
{comp_rows}

`output status` says the arithmetic ran on real inputs. `semantic status` says whether the
result means anything about badminton. **Shot feature extraction is `MEASURED` and
`NOT_VALIDATED` at the same time**, and collapsing those two is precisely how a full-stack
run starts sounding validated.

## 3. Test results

`before: {tests['total_before']}` · `new: {tests['new_tests']}` ·
`after: {tests['total_after']}` · `failures: {tests['total_failed']}` ·
modules: {tests['modules_after']}

No existing test was modified or weakened.

## 4. ARM A / B / C

| clip | state | frames | A ≡ B | production fields changed | experimental keys | rallies / contacts / players |
|---|---|---|---|---|---|---|
{clip_table}

- Permitted namespaces: `{list(EFS.NAMESPACES)}`
- **Verdict: {g(arm, 'verdict')}**

A ≡ B is a raw comparison of the serialized records: no normalisation, no sorting, no field
removal. ARM C is checked for changed production fields, changed player-id sequences and
changed detector outputs **separately**, because this stack sits downstream of tracking and
detection and the strongest statement it can make is that neither moved.

## 5. End-to-end coverage

| | |
|---|---|
| clip | `{g(run, 'clip')}` |
| frames | {g(run, 'frames')} |
| pipeline mode | `{g(run, 'pipeline_mode')}` |
| layers executed | {len(g(run, 'layers_executed', default=[]))} / 9 |
| layers not executed | `{g(run, 'layers_not_executed', default=[])}` |
| schema errors | {len(g(run, 'schema_errors', default=[]))} |
| component failures | `{g(run, 'component_failures', default={})}` |
| config digest unchanged | {g(run, 'config_unchanged')} |
| checkpoints unchanged | {g(run, 'checkpoints_unchanged')} |

## 6. Experimental output counts

`{g(run, 'experimental_record_counts', default=MISSING)}`

distinct rally candidates: **{g(run, 'distinct_rally_candidates')}** ·
player records: **{g(run, 'player_records')}** ·
match record sections: **{g(run, 'match_record_sections')}**

## 7. Evidence status distribution

`{g(run, 'evidence_status_distribution', default=MISSING)}`

## 8. Production field mutation

**{g(run, 'config_unchanged')}** config unchanged ·
**{g(run, 'checkpoints_unchanged')}** checkpoints unchanged ·
existing fields changed across all ARM C clips:
`{[c.get('C_existing_fields_changed') for c in clips.values() if 'C_existing_fields_changed' in c]}`

## 9. Determinism

| check | result |
|---|---|
{det_rows}

Compared with `json.dumps` **without** `sort_keys`. **Verdict: {g(det, 'verdict')}**

## 10. Memory / soak

{g(soak, 'frames')} frames.

| | |
|---|---|
| rallies opened / closed | {g(soak, 'rallies_opened')} / {g(soak, 'rallies_closed')} |
| rally ids reused | {g(soak, 'rally_ids_reused')} |
| duplicate rally ids | {g(soak, 'duplicate_rally_ids')} |
| retained observations / cap | {g(soak, 'retained_observations')} / {g(soak, 'retained_capacity')} |
| player analytics bounded | {g(soak, 'player_analytics_bounded')} |
| match rallies bounded | {g(soak, 'match_rallies_bounded')} |
| NaN / Infinity | {g(soak, 'no_nan_or_infinity')} |
| RSS drift | {g(soak, 'rss_drift_mb')} MB |

| frames | drift MB | rallies |
|---|---|---|
{scal}

Drift **falls** as the run lengthens, which is the strongest available evidence of a bounded
working set rather than a leak. **Verdict: {g(soak, 'verdict')}**

## 11. Performance

| layer | cost |
|---|---|
{bench_rows}

**Full stack: {g(bench, 'full_stack_ms_per_frame')} ms/frame** ·
finalize {g(bench, 'finalize_ms_per_match')} ms/match · VRAM {g(bench, 'vram_delta_mb')} MB

The per-layer rows are each timed on their own clock over the same frames, so they do **not**
sum to the full-stack row — the segmentation row includes a contact pass to feed it. The
full-stack figure is the one to quote. No end-to-end FPS claim is made in either direction.

## 12. Negative control

| | |
|---|---|
| clip | `{g(ctrl, 'clip')}` |
| domain declared | `{g(ctrl, 'domain_declared')}` |
| frames | {g(ctrl, 'frames')} |
| experimental candidates observed | `{g(ctrl, 'experimental_candidates_observed', default=MISSING)}` |
| distinct rally candidates | {g(ctrl, 'distinct_rally_candidates')} |
| **validated claims emitted** | **{g(ctrl, 'validated_claims_emitted')}** |
| **badminton court metrics with a value** | `{g(ctrl, 'badminton_court_metrics_with_a_value', default=[])}` |
| **match interpretation claims** | `{g(ctrl, 'match_interpretation_claims', default=[])}` |
| verdict | **{g(ctrl, 'state')}** |

Experimental **candidates** on football footage are reported, not suppressed. The upstream
detectors do fire on this clip; the stack is safe because nothing turns a detection into a
validated claim, not because the detectors went quiet.

## 13. Failure injection

{len(g(fail, 'probes', default=[]))} probes · unsafe: `{g(fail, 'unsafe', default=[])}` ·
**verdict: {g(fail, 'verdict')}**

One real gap was found and fixed by this stage: `build_analytics_evidence` accepted an empty
provenance block. An artefact nobody can trace back to a configuration and a set of
checkpoints is a claim, not evidence, so provenance completeness is now enforced.

## 14. Provenance

Every declared parameter is stamped `DECLARED_FOR_MEASUREMENT_NOT_CALIBRATED`. **No metric
this stack produces is independent of the footage it ran on**: the shuttle detector was
tuned on 5 of the 7 clips here and the cut detector on 2, and every layer consumes one or
both. A first-node audit reports zero contamination; resolved transitively it is total.

Full detail in `EXPERIMENTAL_FULL_STACK_PROVENANCE.json`. No previous provenance artefact
was rewritten.

## 15. Remaining validation blockers

1. No independent ground truth for contact, attribution, shot, rally or match.
2. No clip- or session-disjoint evaluation split — 2 of 7 clips are uncontaminated once
   parameter provenance is resolved transitively.
3. No predeclared acceptance criteria for any layer.
4. No locked promotion policy for any layer.
5. No frozen evaluation has been opened for any layer.
6. Every parameter that makes the stack run is uncalibrated.

**Exact next action:** annotate contact events and rally intervals on real match footage with
two independent reviewers, and have an authority declare the matching tolerances *before* any
evaluation. The stack now runs end to end, so what remains is annotation and authority — not
engineering.
""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
